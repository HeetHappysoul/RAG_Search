"""Finds the numeric promises in one earnings call.

The AI points at a promise and copies the words. Code then checks that management said
those words, that the numbers are really in them, and that the deadline is a real period.
"""

import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from tracker.llm import AI
from tracker.models import LABELS, UNITS, Bound, Metric, Promise, Role, Turn, Unit
from tracker.periods import BadPeriod, clean, end_of

RULES = f"""You read the transcript of an Indian listed company's earnings call and list the numeric promises that MANAGEMENT made about the future of the WHOLE company.

Each line is one turn: [turn number] ROLE Speaker: words.

A promise is a target, guidance, expectation or plan, with a number, for a future or current period. Include it if management said it, repeated it, or clearly agreed to it ("Yes, that is right") when an analyst asked.

Only these metrics count. Ignore everything else:
{chr(10).join(f"- {m.value}: {label}" for m, label in LABELS.items())}

Do NOT list:
- results that already happened, including year-to-date numbers
- numbers for one segment, product, region, project or subsidiary
- an analyst's own estimate that management did not confirm
- industry or market forecasts
- vague wishes without a number, or a number without any period

For each promise give:
- turn: the turn where MANAGEMENT says it. If management only confirms an analyst's number, give management's turn.
- covers: what the number covers, in your own words, such as "whole company", "cables segment" or "Jordan project". Read the sentences around it before you decide.
- whole_company: true only if it is for the whole company.
- quote: the exact words, copied from that turn, long enough to hold the number (5 to 45 words). If the number is only in the analyst's question, copy the analyst's words and set asked_in to that turn.
- low and high: the number or range, without symbols. For "20% to 25%", 20 and 25. For one number, the same in both. For "at least 15%", only low. For "below 500", only high.
- unit: percent, inr_crore, usd_million or count. Convert lakh crore, billion and million rupees to crore.
- bound: range, exact, about ("around", "close to", "roughly"), at_least ("more than", "minimum", "upwards of") or at_most ("below", "within", "not more than").
- due: the fiscal period it is for: FY26, Q4 FY26, H2 FY26. The Indian fiscal year FY26 ends in March 2026. "This year" means the fiscal year of the call. A yearly number that already applies this year ("1,200 crores annually until FY30") is for the current fiscal year. Leave out "medium term", "long term" and "eventually".
- basis: a few words, only if the number has a special definition, such as "constant currency", "including L1 orders" or "excluding other income". Otherwise empty.

Work through the call from start to end, including every answer in the Q&A. Targets for orders, spending and margins are often given in one short sentence. List each metric and period once per call, using management's clearest statement. If there are no promises, return an empty list."""


class Found(BaseModel):
    turn: int
    asked_in: int | None = None
    covers: str
    whole_company: bool
    quote: str
    metric: Metric
    low: Decimal | None = None
    high: Decimal | None = None
    unit: Unit
    bound: Bound
    due: str
    basis: str = ""


class FoundList(BaseModel):
    promises: list[Found] = Field(default_factory=list)


class Dropped(BaseModel):
    """A suggestion that failed a check, kept so mistakes can be studied."""

    reason: str
    found: Found


def letters(text: str) -> str:
    """Only letters and digits, because PDF text has stray spaces and hyphens."""
    return "".join(c for c in text.casefold() if c.isalnum())


def numbers_in(text: str) -> set[Decimal]:
    return {
        Decimal(n.replace(",", ""))
        for n in re.findall(
            r"\d[\d,]*(?:\.\d+)?", re.sub(r"(?<=\d) ?, ?(?=\d)", "", text)
        )
    }


SCALES = [Decimal(n) for n in ("1", "100000", "1000", "100", "0.1", "10", "0.01")]


def supported(value: Decimal | None, text: str) -> bool:
    """Is the number in the text, as printed or after a unit change (1.2 lakh crore)?"""
    if value is None:
        return True
    return any(n * scale == value for n in numbers_in(text) for scale in SCALES)


def place(found: Found, turns: dict[int, Turn]) -> Found:
    """Put a quote back on its turn if the AI copied it well but miscounted."""
    quote = letters(found.quote)
    source = turns.get(found.asked_in or found.turn)
    if len(quote) < 20 or (source and quote in letters(source.text)):
        return found
    holders = [t for t in turns.values() if quote in letters(t.text)]
    if len(holders) != 1:
        return found
    if holders[0].role in (Role.MANAGEMENT, Role.UNKNOWN):
        return found.model_copy(update={"turn": holders[0].n, "asked_in": None})
    return found.model_copy(update={"asked_in": holders[0].n})


def check(found: Found, turns: dict[int, Turn], call_date: date) -> str | None:
    """The reason to reject a suggestion, or None if it passes."""
    turn = turns.get(found.turn)
    if turn is None:
        return "no such turn"
    if turn.role not in (Role.MANAGEMENT, Role.UNKNOWN):
        return "not said by management"
    source = turns.get(found.asked_in) if found.asked_in else turn
    if source is None or not 0 <= found.turn - source.n <= 4:
        return "the question is too far from the answer"
    quote = letters(found.quote)
    if len(quote) < 8 or quote not in letters(source.text):
        return "the quote isn't in that turn"
    if not found.whole_company:
        return f"only covers part of the company: {found.covers}"
    if found.unit not in UNITS[found.metric]:
        return "the wrong unit for this metric"
    if found.low is None and found.high is None:
        return "no number"
    if found.low is not None and found.high is not None and found.low > found.high:
        return "the range is upside down"
    if not (supported(found.low, found.quote) and supported(found.high, found.quote)):
        return "the number isn't in the quote"
    try:
        if end_of(found.due) < call_date:  # A call in May can't promise last year.
            return "the period was already over"
    except BadPeriod:
        return "no clear deadline"
    return None


def as_lines(turns: Iterable[Turn]) -> str:
    return "\n".join(f"[{t.n}] {t.role.upper()} {t.speaker}: {t.text}" for t in turns)


def find_promises(
    ai: AI, company: str, document: str, said_on: date, period: str, turns: list[Turn]
) -> tuple[list[Promise], list[Dropped]]:
    header = f"Company: {company}\nCall: {period} results, held on {said_on}\n\n"
    answer = ai.ask(RULES, header + as_lines(turns), FoundList)
    by_number = {t.n: t for t in turns}
    kept: dict[str, Promise] = {}
    dropped: list[Dropped] = []
    for suggested in answer.promises:
        found = place(suggested, by_number)
        problem = check(found, by_number, said_on)
        if problem:
            dropped.append(Dropped(reason=problem, found=found))
            continue
        source = by_number[found.asked_in or found.turn]
        promise = Promise(
            company=company,
            document=document,
            said_on=said_on,
            turn=source.n,
            page=source.page,
            speaker=by_number[found.turn].speaker,
            quote=found.quote,
            metric=found.metric,
            low=found.low,
            high=found.high,
            unit=found.unit,
            bound=found.bound,
            due=clean(found.due),
            basis=found.basis,
        )
        kept.setdefault(promise.key, promise)
    return list(kept.values()), dropped
