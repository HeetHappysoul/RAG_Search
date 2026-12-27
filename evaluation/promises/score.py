"""Compares a system's promises and verdicts with the answer key."""

import json
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel

HERE = Path(__file__).resolve().parent


class Claim(BaseModel):
    """One promise and its verdict, from the key or from a system."""

    call: str  # "afcons/q1fy26_call"
    metric: str
    due: str
    low: Decimal | None = None
    high: Decimal | None = None
    verdict: str
    unsure: bool = False


class Score(BaseModel):
    promises: int = 0  # in the answer key
    found: int = 0  # same call, metric, period and number
    extra: int = 0  # reported by the system but not in the key
    right: int = 0  # found, with the right verdict
    missed_in_key: int = 0
    missed_caught: int = 0
    called_missed: int = 0
    wrongly_missed: int = 0  # the worst mistake: a false public accusation
    sure: int = 0  # entries the key's writers did not mark as debatable
    sure_right: int = 0
    undecided: int = 0  # found, but "can't tell" when the key has an answer
    details: list[str] = []


def from_key(path: Path) -> list[Claim]:
    data = json.loads(path.read_text("utf-8"))
    fields = ("metric", "due", "low", "high", "verdict", "unsure")
    return [
        Claim(
            call=f"{data['company']}/{p['call']}",
            **{f: p[f] for f in fields if p.get(f) is not None},
        )
        for p in data["promises"]
    ]


def same_number(a: Claim, b: Claim) -> bool:
    """One end may be missing ("at least 15" against "15 to 17"), but not contradict."""
    pairs = [(a.low, b.low), (a.high, b.high)]
    known = [(x, y) for x, y in pairs if x is not None and y is not None]
    if not known:  # One says "at least 15" and the other "at most 15".
        return ({a.low, a.high} & {b.low, b.high}) - {None} != set()
    return all(abs(x - y) <= abs(y) * Decimal("0.01") for x, y in known)


def score(key: list[Claim], claims: list[Claim]) -> Score:
    result = Score(promises=len(key))
    left = list(claims)
    result.missed_in_key = sum(k.verdict == "missed" for k in key)
    result.sure = sum(not k.unsure for k in key)
    result.called_missed = sum(c.verdict == "missed" for c in claims)
    for k in key:
        name = f"{k.call} {k.metric} {k.due} {k.low}-{k.high}"
        place = [
            c for c in left if (c.call, c.metric, c.due) == (k.call, k.metric, k.due)
        ]
        match = next((c for c in place if same_number(k, c)), None)
        if match is None:
            result.details.append(f"not found: {name} ({k.verdict})")
            continue
        left.remove(match)
        result.found += 1
        if match.verdict == k.verdict:
            result.right += 1
            result.sure_right += not k.unsure
            result.missed_caught += k.verdict == "missed"
        else:
            result.details.append(f"{match.verdict}, should be {k.verdict}: {name}")
            result.undecided += match.verdict == "cant_tell"
            result.wrongly_missed += match.verdict == "missed"
    for c in left:
        name = f"{c.call} {c.metric} {c.due} {c.low}-{c.high} ({c.verdict})"
        result.details.append(f"extra: {name}")
        result.extra += 1
        # A "missed" for something that was never promised is a false accusation too.
        result.wrongly_missed += c.verdict == "missed"
    return result


def agreed(outcomes: list, path: Path) -> list:
    """The results whose promise is in the answer key too, with the same number."""
    left, kept = from_key(path), []
    for o in outcomes:
        p = o.promise
        claim = Claim(
            call=p.document,
            metric=p.metric,
            due=p.due,
            low=p.low,
            high=p.high,
            verdict=o.verdict,
        )
        for k in left:
            same = (k.call, k.metric, k.due) == (claim.call, claim.metric, claim.due)
            if same and same_number(k, claim):
                left.remove(k)
                if claim.verdict in (k.verdict, "cant_tell"):
                    kept.append(o)
                break
    return kept


def total(scores: list[Score]) -> Score:
    whole = Score()
    for s in scores:
        for field in Score.model_fields:
            setattr(whole, field, getattr(whole, field) + getattr(s, field))
    return whole
