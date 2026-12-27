"""Writes the results to one JSON file, so the public page needs no server or key."""

import json
from pathlib import Path

from tracker.models import LABELS, Outcome, Promise
from tracker.store import Store
from tracker.verdict import show


def said(p: Promise) -> str:
    """The promise in a few words: "20% to 25%" or "at least 11%"."""
    low = p.low is not None and show(p.low, p.unit)
    high = p.high is not None and show(p.high, p.unit)
    if low and high and low != high:
        return f"{low} to {high}"
    lead = {"about": "around ", "at_least": "at least ", "at_most": "at most "}
    return lead.get(p.bound, "") + (low or high or "")


def row(outcome: Outcome) -> dict:
    p, a = outcome.promise, outcome.actual
    return {
        "metric": LABELS[p.metric],
        "due": p.due,
        "promised": said(p),
        "basis": p.basis,
        "verdict": outcome.verdict,
        "reason": outcome.reason,
        "promise": {
            "document": p.document,
            "speaker": p.speaker,
            "page": p.page,
            "quote": p.quote,
        },
        "result": a
        and {
            "document": a.document,
            "page": a.page,
            "quote": a.quote,
            "before_quote": a.before_quote,
            "note": a.note,
        },
    }


def export(store: Store, path: Path) -> int:
    outcomes = store.outcomes()
    companies: dict[str, dict] = {}
    for d in store.documents():
        company = companies.setdefault(
            d["company"],
            {
                "slug": d["company"],
                "name": d["name"],
                "sector": d["sector"],
                "documents": {},
                "promises": [],
            },
        )
        company["documents"][d["id"]] = {
            "kind": d["kind"],
            "period": d["period"],
            "date": d["said_on"].isoformat(),
            "url": d["url"],
        }
    for outcome in outcomes:
        companies[outcome.promise.company]["promises"].append(row(outcome))
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"companies": list(companies.values())}
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")
    return len(outcomes)
