"""The checking agent: finds what was reported after a promise fell due.

It works in rounds. Each round the AI sees the open questions and the passages found so
far, and either answers with a quote or asks for another search. Code checks each quote
and sends a failed one back with the reason. After MAX_ROUNDS it has to stop.
"""

from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field

from tracker.finder import letters, supported
from tracker.llm import AI
from tracker.models import GROWTH, LABELS, UNITS, Actual, Metric, Outcome, Promise, Unit
from tracker.periods import end_of
from tracker.store import Passage, Search
from tracker.verdict import decide

MAX_ROUNDS = 4
MAX_SEARCHES = 3  # for one question in one round

RULES = f"""You are checking what an Indian listed company finally REPORTED, using passages from its later filings and earnings calls.

You get open questions and numbered passages. Every question asks for one reported number for the WHOLE company and one exact period.

For each question do ONE of these:
1. Answer it, if a passage states the number.
   - value: the reported number, without symbols. unit: percent, inr_crore, usd_million or count. Convert billion, million and lakh rupees to crore (1 billion = 100 crore, 1 million = 0.1 crore).
   - passage: the passage label. quote: the exact words or table row copied from it that hold the number (up to 40 words).
   - For growth, if no passage prints the yearly growth, leave value empty and give the two amounts: now and before, with quote for the first and before_quote for the second. Both must come from the same passage and measure the same thing. Code works out the growth.
   - same_basis: false if the reported number measures something different from the promise in a way that could change the result (for example the promise includes L1 orders or excludes one-off costs, and the number doesn't). Say why in note, in under 25 words. Otherwise true, and leave note empty.
2. Ask for up to {MAX_SEARCHES} new searches, if the passages don't hold it. Use the words a filing would use. Don't repeat an earlier search.

Be strict about the period: a full year (FY26) is not a quarter (Q4 FY26) or nine months. Tables often print the quarter first and the full year in later columns. Be strict about scope: consolidated company numbers, not one segment or subsidiary. A target or guidance for the future is never a reported number. If you can't find the number, don't guess."""


class Answer(BaseModel):
    question: int
    value: Decimal | None = None
    unit: Unit | None = None
    passage: str = ""
    quote: str = ""
    now: Decimal | None = None
    before: Decimal | None = None
    before_quote: str = ""
    same_basis: bool = True
    note: str = ""
    searches: list[str] = Field(default_factory=list)


class Step(BaseModel):
    answers: list[Answer]


class Question(BaseModel):
    """One number to find. Several promises can share it."""

    n: int
    metric: Metric
    due: str
    basis: str
    unit: Unit
    actual: Actual | None = None
    searches: list[str] = Field(default_factory=list)
    problem: str = ""

    def text(self) -> str:
        line = f"Q{self.n}. {LABELS[self.metric]} for {self.due}, in {self.unit}."
        if self.basis:
            line += f' The promise was worded: "{self.basis}".'
        if self.searches:
            line += f" Already searched: {'; '.join(self.searches)}."
        if self.problem:
            line += f" Your last answer was rejected: {self.problem}."
        return line


# The first search needs no AI: these are the words that filings use.
WORDING = {
    Metric.REVENUE_GROWTH: "revenue from operations total income year-on-year growth",
    Metric.REVENUE: "revenue from operations total income",
    Metric.EBITDA_MARGIN: "EBITDA margin",
    Metric.EBIT_MARGIN: "EBIT margin operating margin",
    Metric.PAT_MARGIN: "PAT margin net profit margin",
    Metric.VOLUME_GROWTH: "volume growth",
    Metric.ORDER_INFLOW: "order inflow new orders order intake",
    Metric.ORDER_BOOK: "order book executable orders",
    Metric.CAPEX: "capex capital expenditure spent",
    Metric.NET_DEBT: "net debt borrowings",
    Metric.UNITS_ADDED: "new stores beds outlets added opened",
}


def first_search(q: Question) -> str:
    whole = q.due.startswith("FY")
    return f"{WORDING[q.metric]} {q.due} {'full year' if whole else 'quarter'}"


def verify(answer: Answer, q: Question, passages: dict[str, Passage]) -> str:
    """Why an answer can't be used, or an empty string if it can."""
    passage = passages.get(answer.passage.strip("[] "))
    if passage is None:
        return "that passage label doesn't exist"
    body = letters(passage.body)
    if len(letters(answer.quote)) < 4 or letters(answer.quote) not in body:
        return "the quote isn't in that passage word for word"
    if answer.unit not in UNITS[q.metric]:
        return f"the unit must be {q.unit}"
    if answer.value is not None:
        if not supported(abs(answer.value), answer.quote):
            return "the value isn't printed in the quote"
        return ""
    if q.metric not in GROWTH or answer.now is None or not answer.before:
        return "no value was given"
    if letters(answer.before_quote) not in body:
        return "the before_quote isn't in that passage word for word"
    pairs = ((answer.now, answer.quote), (answer.before, answer.before_quote))
    if not all(supported(number, quote) for number, quote in pairs):
        return "one of the two amounts isn't printed in its quote"
    return ""


def investigate(
    ai: AI, company: str, questions: list[Question], search: Search
) -> None:
    """Fill in `actual` for as many questions as the filings can answer."""
    passages: dict[str, Passage] = {}
    labels: dict[tuple[str, int], str] = {}

    def look(q: Question, query: str) -> None:
        if query in q.searches:
            return
        q.searches.append(query)
        for p in search(query):
            label = labels.setdefault((p.document, p.n), f"P{len(labels) + 1}")
            passages[label] = p

    for q in questions:
        look(q, first_search(q))

    for round_number in range(1, MAX_ROUNDS + 1):
        waiting = [q for q in questions if q.actual is None]
        if not waiting:
            return
        last = round_number == MAX_ROUNDS
        ask = "\n".join(q.text() for q in waiting)
        found = "\n\n".join(
            f"[{label}] {p.document}, page {p.page}"
            f"{f', {p.speaker} ({p.role})' if p.speaker else ''}:\n{p.body}"
            for label, p in passages.items()
        )
        end = (
            "\n\nThis is the last round. Searches are no longer possible."
            if last
            else ""
        )
        step = ai.ask(
            RULES,
            f"Company: {company}\n\nOPEN QUESTIONS\n{ask}{end}\n\nPASSAGES\n{found}",
            Step,
        )
        by_number = {q.n: q for q in waiting}
        moved = False
        for answer in step.answers:
            q = by_number.get(answer.question)
            if q is None or q.actual is not None:
                continue
            if answer.quote or answer.value is not None:
                q.problem = verify(answer, q, passages)
                moved = True
                if not q.problem:
                    p = passages[answer.passage.strip("[] ")]
                    q.actual = Actual(
                        value=answer.value,
                        unit=answer.unit,
                        document=p.document,
                        page=p.page,
                        quote=answer.quote,
                        now=answer.now,
                        before=answer.before,
                        before_quote=answer.before_quote,
                        same_basis=answer.same_basis,
                        note=answer.note,
                    )
                    continue
            for query in answer.searches[:MAX_SEARCHES]:
                before = len(q.searches)
                look(q, query)
                moved = moved or len(q.searches) > before
        if not moved:
            return  # Nothing new to read, so asking again would change nothing.


def check_promises(
    ai: AI,
    company: str,
    promises: list[Promise],
    latest: date,
    search_after: Callable[[date], Search],
) -> list[Outcome]:
    """One verdict for every promise. Future promises never reach the AI."""
    questions: dict[tuple, Question] = {}
    for p in promises:
        if end_of(p.due) <= latest:
            key = (p.metric, p.due, p.basis.lower(), p.unit)
            if key not in questions:
                questions[key] = Question(
                    n=len(questions) + 1,
                    metric=p.metric,
                    due=p.due,
                    basis=p.basis,
                    unit=p.unit,
                )
    by_due: dict[str, list[Question]] = {}
    for q in questions.values():
        by_due.setdefault(q.due, []).append(q)
    for due, group in by_due.items():
        search = search_after(end_of(due) + timedelta(days=1))
        investigate(ai, company, group, search)

    outcomes = []
    for p in promises:
        q = questions.get((p.metric, p.due, p.basis.lower(), p.unit))
        actual = q.actual if q else None
        verdict, reason = decide(p, actual, latest)
        outcomes.append(
            Outcome(
                promise=p,
                verdict=verdict,
                reason=reason,
                actual=actual,
                searches=q.searches if q else [],
            )
        )
    return outcomes
