"""Lets an AI assistant that supports MCP read the saved results.

    python -m tracker.mcp_server

It can only read. It has no tool that calls the paid or rate-limited AI model, changes
the database or opens files.
"""

from functools import cache
from pathlib import Path

from dotenv import load_dotenv
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from tracker.export import row
from tracker.models import Verdict
from tracker.store import Store, searcher

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
server = MCPServer(
    "promise-checker",
    instructions=(
        "What Indian listed companies promised on earnings calls and what they later "
        "reported. Always give the quote, document and page with a verdict. "
        "'cant_tell' means no usable number was found, not that the promise was "
        "missed. This is not investment advice."
    ),
)


@cache
def models():
    from sentence_transformers import CrossEncoder, SentenceTransformer

    from tracker.__main__ import EMBEDDING, RERANKER

    return SentenceTransformer(EMBEDDING), CrossEncoder(RERANKER)


def known(store: Store, company: str) -> list[dict]:
    documents = store.documents(company)
    if not documents:
        names = ", ".join(sorted({d["company"] for d in store.documents()}))
        raise ToolError(f"Unknown company. Use one of: {names or 'none loaded yet'}")
    return documents


@server.tool()
def list_companies() -> list[dict]:
    """The companies in the database, with how many promises got each verdict."""
    with Store.open() as store:
        found: dict[str, dict] = {}
        for d in store.documents():
            found.setdefault(
                d["company"],
                {"company": d["company"], "name": d["name"], "sector": d["sector"]}
                | {v.value: 0 for v in Verdict},
            )
        for o in store.outcomes():
            found[o.promise.company][o.verdict.value] += 1
        return list(found.values())


@server.tool()
def get_promises(company: str, verdict: Verdict | None = None) -> list[dict]:
    """One company's promises, each with its verdict and both quotes."""
    with Store.open() as store:
        urls = {d["id"]: d["url"] for d in known(store, company)}
        rows = [row(o) for o in store.outcomes(company, verdict)]
        for r in rows:
            for part in (r["promise"], r["result"]):
                if part:
                    part["url"] = (
                        f"{urls.get(part['document'], '')}#page={part['page']}"
                    )
        return rows


@server.tool()
def search_filings(company: str, question: str) -> list[dict]:
    """The five passages in a company's filings that best match a question."""
    with Store.open() as store:
        first = min(d["said_on"] for d in known(store, company))
        found = searcher(store, company, first, *models())(question[:300])
        return [p.model_dump(exclude={"n"}) for p in found]


if __name__ == "__main__":
    server.run()
