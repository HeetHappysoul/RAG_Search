"""Runs the whole check for one company."""

from pydantic import BaseModel

from tracker.checker import check_promises
from tracker.finder import Dropped, find_promises
from tracker.llm import AI
from tracker.models import Outcome
from tracker.store import Store, searcher
from tracker.transcript import read_call


class Report(BaseModel):
    company: str
    outcomes: list[Outcome]
    dropped: list[Dropped]


def run(store: Store, ai: AI, company: str, paths: dict, model, reranker) -> Report:
    """`paths` maps each document id to its PDF."""
    promises, dropped = [], []
    documents = store.documents(company)
    for d in documents:
        if d["kind"] != "call":
            continue
        turns = read_call(str(paths[d["id"]]))
        found, bad = find_promises(
            ai, d["name"], d["id"], d["said_on"], d["period"], turns
        )
        promises += found
        dropped += bad
    outcomes = check_promises(
        ai,
        documents[0]["name"],
        promises,
        store.latest_day(company),
        lambda since: searcher(store, company, since, model, reranker),
    )
    store.save_outcomes(company, outcomes)
    return Report(company=company, outcomes=outcomes, dropped=dropped)
