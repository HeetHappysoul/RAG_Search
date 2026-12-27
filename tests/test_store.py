"""These need PostgreSQL with pgvector. CI provides one; set DATABASE_URL to run them."""

import os
from datetime import date

import numpy as np
import psycopg
import pytest
from test_verdict import promise

from tracker.models import Outcome
from tracker.store import Document, Passage, Store, searcher, terms

pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"), reason="DATABASE_URL is not set"
)


def vector(position):
    v = np.zeros(384)
    v[position] = 1
    return v


def document(name="q4fy26_call", said="2026-05-19", company="zz-test"):
    return Document(
        id=f"{company}/{name}",
        company=company,
        name="Test Co",
        kind="call",
        period="Q4FY26",
        said_on=said,
    )


def passages(document, *bodies):
    return [
        Passage(document=document.id, n=n, page=n, body=b)
        for n, b in enumerate(bodies, 1)
    ]


@pytest.fixture
def store():
    with Store.open() as opened:
        yield opened
        opened.db.execute("DELETE FROM documents WHERE company LIKE 'zz-test%'")


def test_saving_twice_replaces_the_document(store):
    d = document()
    store.save(d, passages(d, "one", "two"), [vector(0), vector(1)])
    store.save(d, passages(d, "three"), [vector(2)])
    found = store.search(d.company, "three", vector(2), date(2026, 1, 1))
    assert [p.body for p in found] == ["three"]
    assert store.documents(d.company)[0]["period"] == "Q4 FY26"
    assert store.latest_day(d.company) == date(2026, 3, 31)


def test_words_and_meaning_both_count(store):
    d = document()
    bodies = ("EBITDA margin was 11.7%", "profitability improved", "the weather")
    store.save(d, passages(d, *bodies), [vector(5), vector(0), vector(9)])
    found = store.search(d.company, "EBITDA margin", vector(0), date(2026, 1, 1))
    assert {p.body for p in found[:2]} == set(bodies[:2])


def test_search_stays_with_one_company_and_later_filings(store):
    old, new = document("q1fy26_call", "2025-08-08"), document()
    other = document(company="zz-test-other")
    for d in (old, new, other):
        store.save(d, passages(d, "order inflow"), [vector(0)])
    found = store.search("zz-test", "order inflow", vector(0), date(2026, 4, 1))
    assert [p.document for p in found] == [new.id]


def test_the_reranker_has_the_last_word(store):
    d = document()
    store.save(d, passages(d, "alpha margin", "beta margin"), [vector(0), vector(1)])

    class Model:
        def encode(self, text, **_):
            return vector(0)

    class Reranker:
        def predict(self, pairs):
            return [body.startswith("beta") for _, body in pairs]

    search = searcher(store, d.company, date(2026, 1, 1), Model(), Reranker(), keep=1)
    assert [p.body for p in search("margin")] == ["beta margin"]


def test_outcomes_come_back_as_they_went_in(store):
    d = document()
    store.save(d, passages(d, "x"), [vector(0)])
    saved = Outcome(promise=promise(document=d.id), verdict="kept", reason="ok")
    store.save_outcomes(d.company, [saved])
    assert store.outcomes(d.company) == [saved]
    assert store.outcomes(d.company, "missed") == []


def test_odd_characters_cannot_break_the_word_search(store):
    assert terms("R&D: 20% | (x) !") == "r | d | 20 | x"
    assert store.search("zz-test", "'); --", vector(0), date(2026, 1, 1)) == []


def test_a_read_only_store_cannot_change_anything(store):
    with Store.open(read_only=True) as reader:
        reader.documents()
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            reader.save_outcomes("zz-test", [])
