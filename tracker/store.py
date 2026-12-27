"""Everything that touches PostgreSQL."""

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from tracker.models import Outcome
from tracker.periods import clean, end_of

SCHEMA = Path(__file__).with_name("schema.sql")
CANDIDATES = 30
RRF = 60


class Document(BaseModel):
    id: str
    company: str
    name: str
    sector: str = ""
    kind: str
    period: str
    said_on: date
    url: str = ""
    sha256: str = ""


class Passage(BaseModel):
    document: str
    n: int
    page: int
    speaker: str = ""
    role: str = "unknown"
    body: str


# One query does both searches. Reciprocal rank fusion joins them: a passage near the
# top of either list scores well, and one near the top of both scores best.
SEARCH = """
WITH allowed AS (
    SELECT p.*, d.period, d.kind FROM passages p JOIN documents d ON d.id = p.document
    WHERE d.company = %(company)s AND d.said_on >= %(since)s
), meaning AS (
    SELECT id, row_number() OVER (ORDER BY embedding <=> %(vector)s::vector) AS place
    FROM allowed ORDER BY embedding <=> %(vector)s::vector LIMIT %(pool)s
), asked AS (
    SELECT to_tsquery('english', %(terms)s) AS q
), exact AS (
    SELECT id, row_number() OVER (ORDER BY ts_rank_cd(words, q, 1) DESC) AS place
    FROM allowed, asked WHERE words @@ q
    ORDER BY ts_rank_cd(words, q, 1) DESC LIMIT %(pool)s
)
SELECT a.document, a.n, a.page, a.speaker, a.role, a.body
FROM allowed a LEFT JOIN meaning m USING (id) LEFT JOIN exact e USING (id)
WHERE m.id IS NOT NULL OR e.id IS NOT NULL
ORDER BY coalesce(1.0 / (%(rrf)s + m.place), 0) + coalesce(1.0 / (%(rrf)s + e.place), 0)
    DESC, a.document, a.n
LIMIT %(pool)s
"""


def terms(query: str) -> str:
    """Any of the words may match. Only letters and digits reach the query parser."""
    found = "".join(c if c.isalnum() else " " for c in query).split()
    return " | ".join(dict.fromkeys(w.lower() for w in found)) or "nothing"


class Store:
    def __init__(self, connection: psycopg.Connection):
        self.db = connection

    @classmethod
    @contextmanager
    def open(cls, url: str | None = None, read_only: bool = False) -> Iterator["Store"]:
        """With `read_only`, PostgreSQL itself refuses every change."""
        url = url or os.getenv("DATABASE_URL")
        if not url:
            raise RuntimeError("DATABASE_URL is not set. See .env.example.")
        with psycopg.connect(url, autocommit=True, row_factory=dict_row) as db:
            if read_only:
                db.execute("SET default_transaction_read_only = on")
            else:
                db.execute(SCHEMA.read_text("utf-8"))
            register_vector(db)
            yield cls(db)

    def save(self, document: Document, passages: list[Passage], vectors) -> None:
        """Replace a document and its passages in one step, or change nothing."""
        row = document.model_dump() | {
            "period": clean(document.period),
            "period_end": end_of(document.period),
        }
        columns = ", ".join(row)
        with self.db.transaction():
            self.db.execute("DELETE FROM documents WHERE id = %s", [document.id])
            self.db.execute(
                f"INSERT INTO documents ({columns}) "
                f"VALUES ({', '.join(f'%({c})s' for c in row)})",
                row,
            )
            self.db.cursor().executemany(
                "INSERT INTO passages (document, n, page, speaker, role, body, embedding)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [
                    (p.document, p.n, p.page, p.speaker, p.role, p.body, v)
                    for p, v in zip(passages, vectors, strict=True)
                ],
            )

    def documents(self, company: str | None = None) -> list[dict]:
        return self.db.execute(
            "SELECT * FROM documents WHERE %(c)s::text IS NULL OR company = %(c)s"
            " ORDER BY company, said_on, kind",
            {"c": company},
        ).fetchall()

    def latest_day(self, company: str) -> date:
        """The last day that the company's filings cover."""
        row = self.db.execute(
            "SELECT max(period_end) AS day FROM documents WHERE company = %s", [company]
        ).fetchone()
        return row["day"]

    def search(self, company: str, query: str, vector, since: date) -> list[Passage]:
        rows = self.db.execute(
            SEARCH,
            {
                "company": company,
                "since": since,
                "vector": vector,
                "terms": terms(query),
                "pool": CANDIDATES,
                "rrf": RRF,
            },
        ).fetchall()
        return [Passage(**r) for r in rows]

    def save_outcomes(self, company: str, outcomes: list[Outcome]) -> None:
        with self.db.transaction():
            self.db.execute("DELETE FROM outcomes WHERE company = %s", [company])
            for o in outcomes:
                self.db.execute(
                    "INSERT INTO outcomes VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    [
                        o.promise.key,
                        company,
                        o.promise.document,
                        o.promise.metric,
                        o.promise.due,
                        o.verdict,
                        Jsonb(o.model_dump(mode="json")),
                    ],
                )

    def outcomes(self, company: str | None = None, verdict: str | None = None):
        rows = self.db.execute(
            "SELECT o.details FROM outcomes o JOIN documents d ON d.id = o.document"
            " WHERE (%(c)s::text IS NULL OR o.company = %(c)s)"
            " AND (%(v)s::text IS NULL OR o.verdict = %(v)s)"
            " ORDER BY o.company, d.said_on, o.metric, o.due",
            {"c": company, "v": verdict},
        ).fetchall()
        return [Outcome.model_validate(r["details"]) for r in rows]


Search = Callable[[str], list[Passage]]


def searcher(store: Store, company: str, since: date, model, reranker, keep: int = 5):
    """Hybrid search in the database, then the re-ranker reads the best 20."""
    prefix = "Represent this sentence for searching relevant passages: "

    def search(query: str) -> list[Passage]:
        vector = model.encode(prefix + query, normalize_embeddings=True)
        found = store.search(company, query, vector, since)[:20]
        if not found:
            return []
        scores = reranker.predict([(query, p.body) for p in found])
        order = sorted(range(len(found)), key=lambda i: -scores[i])
        return [found[i] for i in order[:keep]]

    return search
