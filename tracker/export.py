"""Writes the results to one JSON file, so the public page needs no server or key."""

import json
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

from tracker.models import LABELS, Actual, Outcome, Promise
from tracker.store import Store
from tracker.verdict import reported, show

Review = Callable[[list[Outcome]], list[Outcome]]


def said(p: Promise) -> str:
    """The promise in a few words: "20% to 25%" or "at least 11%"."""
    low = p.low is not None and show(p.low, p.unit)
    high = p.high is not None and show(p.high, p.unit)
    if low and high and low != high:
        return f"{low} to {high}"
    lead = {"about": "around ", "at_least": "at least ", "at_most": "at most "}
    return lead.get(p.bound, "") + (low or high or "")


def worked_out(a: Actual) -> str:
    """The two amounts behind a growth number, if it wasn't printed as such."""
    if a.value is not None or a.now is None or a.before is None:
        return ""
    return f"{a.now:,} and {a.before:,}"


def plain(value: Decimal | None) -> float | None:
    """A number for the page's charts. The text next to it stays exact."""
    return None if value is None else round(float(value), 2)


def row(outcome: Outcome) -> dict:
    p, a = outcome.promise, outcome.actual
    value = a and reported(a, p)
    return {
        "metric": LABELS[p.metric],
        "due": p.due,
        "unit": p.unit,
        "low": plain(p.low),
        "high": plain(p.high),
        "value": plain(value) if value is not None and a.unit == p.unit else None,
        "promised": said(p),
        "basis": p.basis,
        "reported": show(round(value, 1), a.unit) if value is not None else "",
        "worked_out": worked_out(a) if a else "",
        "verdict": outcome.verdict,
        "reason": outcome.reason,
        "promise": {
            "document": p.document,
            "speaker": p.speaker,
            "confirmed": p.confirmed,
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


def test_summary(results: Path) -> dict | None:
    """The scores of one test run, or None if it isn't finished."""
    if not results.exists():
        return None
    systems = json.loads(results.read_text("utf-8"))["systems"]
    if "tracker" not in systems:
        return None
    return {
        "set": results.stem,
        "companies": len(systems["tracker"]["by_company"]),
        "systems": {
            name: {k: v for k, v in s["score"].items() if k != "details"}
            for name, s in systems.items()
        },
    }


def export(
    store: Store, path: Path, results: list[Path], review: Review | None = None
) -> tuple[int, int]:
    """Returns how many results were written and how many the review left out.

    These are public claims about real companies, so `review` can hold back the ones
    that a second, independent reading didn't agree with.
    """
    everything = store.outcomes()
    outcomes = review(everything) if review else everything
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
        companies[outcome.promise.document.split("/")[0]]["promises"].append(
            row(outcome)
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    left_out = len(everything) - len(outcomes)
    data = {
        "companies": list(companies.values()),
        "left_out": left_out,
        "tests": [t for r in results if (t := test_summary(r))],
    }
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")
    return len(outcomes), left_out
