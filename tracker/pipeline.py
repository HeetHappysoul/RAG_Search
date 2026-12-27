"""Runs the whole check for one company."""

from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel

from tracker.checker import check_promises
from tracker.finder import Dropped, find_promises, letters
from tracker.llm import AI
from tracker.models import Outcome, Promise
from tracker.store import Store, searcher
from tracker.transcript import read_pages, read_turns


class Report(BaseModel):
    company: str
    outcomes: list[Outcome]
    dropped: list[Dropped]


class NotLoaded(RuntimeError):
    pass


def text_around(text: str, quote: str, reach: int = 700) -> str:
    """The quote with the words before and after it, ignoring stray PDF spaces."""
    kept = [(i, c) for i, c in enumerate(text) if c.isalnum()]
    folded = "".join(letters(c)[:1] or " " for _, c in kept)
    at = folded.find(letters(quote))
    if at < 0:
        return quote
    first, last = kept[at][0], kept[min(at + len(letters(quote)), len(kept)) - 1][0]
    return " ".join(text[max(0, first - reach) : last + reach].split())


def run(store: Store, ai: AI, company: str, paths: dict, model, reranker) -> Report:
    """`paths` maps each document id to its PDF."""
    documents = store.documents(company)
    if missing := set(paths) - {d["id"] for d in documents}:
        names = ", ".join(sorted(missing))
        raise NotLoaded(f"Run `python -m tracker load {company}` first: {names}")
    pages = {d["id"]: read_pages(str(paths[d["id"]])) for d in documents}

    def read(d: dict) -> tuple[list[Promise], list[Dropped]]:
        turns = read_turns(pages[d["id"]])
        return find_promises(ai, d["name"], d["id"], d["said_on"], d["period"], turns)

    with ThreadPoolExecutor(4) as pool:
        calls = list(pool.map(read, [d for d in documents if d["kind"] == "call"]))
    promises = [p for found, _ in calls for p in found]
    dropped = [x for _, bad in calls for x in bad]
    outcomes = check_promises(
        ai,
        documents[0]["name"],
        promises,
        store.latest_day(company),
        lambda since: searcher(store, company, since, model, reranker),
        lambda document, quote: text_around("\n".join(pages[document]), quote),
    )
    store.save_outcomes(company, outcomes)
    return Report(company=company, outcomes=outcomes, dropped=dropped)
