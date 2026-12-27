"""The checking agent: finds what was reported after a promise fell due.

It works in rounds. Each round the AI sees the open questions and the passages found so
far, and either answers with a quote or asks for another search. Code checks each quote
and sends a failed one back with the reason. After MAX_ROUNDS it has to stop.
"""

import re
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field

from tracker.finder import letters, supported
from tracker.llm import AI, Number
from tracker.models import (
    GROWTH,
    LABELS,
    UNITS,
    Actual,
    Metric,
    Outcome,
    Promise,
    Unit,
    Verdict,
)
from tracker.periods import end_of
from tracker.sites import mismatch
from tracker.store import Passage, Search
from tracker.verdict import decide

MAX_ROUNDS = 4
MAX_SEARCHES = 3  # for one question in one round

RULES = f"""You are checking what an Indian listed company finally REPORTED, using passages from its later filings and earnings calls.

You get open questions and numbered passages. Every question asks for one reported number for the WHOLE company and one exact period.

For each question do ONE of these:
1. Answer it, if a passage states the number.
   - value: the reported number, without symbols. unit: percent, inr_crore, usd_million or count. Convert billion, million and lakh rupees to crore (1 billion = 100 crore, 1 million = 0.1 crore).
   - passage: the passage label. quote: the exact words or table row copied from it that hold the number (up to 40 words). Always include the row label, so the quote says what is measured.
   - For growth, if no passage prints the yearly growth, leave value empty and give the two amounts: now and before, with quote for the first and before_quote for the second. Both must come from the same table row or sentence. Code works out the growth.
   - same_basis: false if the reported number measures something different from the promise in a way that could change the result (for example the promise includes L1 orders or excludes one-off costs, and the number doesn't). Say why in note, in under 25 words. Otherwise true, and leave note empty.
2. Ask for up to {MAX_SEARCHES} new searches, if the passages don't hold it. Use the words a filing would use. Don't repeat an earlier search.

Be strict about the period: a full year (FY26) is not a quarter (Q4 FY26) or nine months. Tables often print the quarter first and the full year in later columns. Be strict about scope: consolidated company numbers, not one segment or subsidiary. A target or guidance for the future is never a reported number. If you can't find the number, don't guess."""


class Answer(BaseModel):
    question: int
    value: Number = None
    unit: Unit | None = None
    passage: str = ""
    quote: str = ""
    now: Number = None
    before: Number = None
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
        if self.metric is Metric.UNITS_ADDED:
            line += (
                " Give only what opened or started working in that period. Capacity that"
                " may open later, and the running total, are different numbers. Count the"
                " same kind of site as the promise, for the whole company, and quote the"
                " words that name it and say it opened."
            )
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


# The quote has to name what it measures. Without this, "cash flow from investing" was
# once taken for capital spending, and a promise was wrongly called missed.
NAMES = {
    Metric.REVENUE_GROWTH: r"revenue|income|sales|turnover|top.?line|grew|growth",
    Metric.REVENUE: r"revenue|income|sales|turnover|top.?line",
    Metric.EBITDA_MARGIN: r"ebitda|operating (profit )?margin",
    Metric.EBIT_MARGIN: r"ebit\b|operating (profit )?margin",
    Metric.PAT_MARGIN: r"\bpat\b|net (profit )?margin|profit after tax",
    Metric.VOLUME_GROWTH: r"volume",
    Metric.ORDER_INFLOW: r"order|\btcv\b|deal wins|bookings",
    Metric.ORDER_BOOK: r"order",
    Metric.CAPEX: r"capex|capital expenditure|capital spend|purchase of (property|ppe)",
    Metric.NET_DEBT: r"debt|borrowing",
    Metric.UNITS_ADDED: r"",  # tracker/sites.py has much stricter rules for these.
}


def first_search(q: Question) -> str:
    whole = q.due.startswith("FY")
    kind = f"{q.basis} " if q.metric is Metric.UNITS_ADDED and q.basis else ""
    return f"{kind}{WORDING[q.metric]} {q.due} {'full year' if whole else 'quarter'}"


def printed(quote: str, body: str) -> str | None:
    """The quote as it stands in the passage, or None.

    In a table the AI often copies the row label and one number, and skips the columns
    between them. That is fine if one printed line holds all of it in that order, and
    then the whole line becomes the quote.
    """
    wanted = letters(quote)
    if len(wanted) < 4:
        return None
    lines = [line.strip() for line in body.splitlines()]
    for line in lines:
        if wanted in letters(line):
            return line if len(line.split()) <= 40 else quote
    if wanted in letters(body):
        return quote
    words = [letters(w) for w in quote.split() if letters(w)]
    for line in lines:
        rest = iter([letters(w) for w in line.split()])
        if all(word in rest for word in words):
            return line
    return None


def anchor(answer: Answer, passages: dict[str, Passage]) -> tuple[Passage, str] | None:
    """The passage that holds the quote. A wrong label is repaired if the quote is real."""
    named = passages.get(answer.passage.strip("[] "))
    for passage in [named] if named else []:
        if line := printed(answer.quote, passage.body):
            return passage, line
    if len(letters(answer.quote)) < 12:
        return None  # Too short to be sure which passage was meant.
    for passage in passages.values():
        if line := printed(answer.quote, passage.body):
            return passage, line
    return None


FALL = re.compile(
    r"declin|decreas|\bfell\b|\bfall|drop|de-?gr[eo]w|\blower|\bdown\b|contract|reduc",
    re.IGNORECASE,
)
RISE = re.compile(r"\bgr[eo]w|increas|\bup\b|\brose\b|higher", re.IGNORECASE)


def wrong_sign(value: Decimal, quote: str) -> bool:
    """True if the quote prints a fall and the answer says growth, or the reverse."""
    number = re.escape(f"{abs(value).normalize():f}")
    signs = re.findall(rf"(?:^|\s)([-−–(]?)\s?{number}(?![\d.])", quote)
    plain = re.sub(r"de-?gr[eo]w\w*", "", quote, flags=re.IGNORECASE)
    in_words = bool(FALL.search(quote)) and not RISE.search(plain)
    falls = in_words or (bool(signs) and all(signs))
    return value != 0 and falls != (value < 0)


def verify(answer: Answer, q: Question, place: tuple[Passage, str] | None) -> str:
    """Why an answer can't be used, or an empty string if it can."""
    if place is None:
        return "the quote isn't in that passage word for word"
    passage, quote = place
    if answer.unit is not None and answer.unit not in UNITS[q.metric]:
        return f"the unit must be {q.unit}"
    if not re.search(NAMES[q.metric], quote, re.IGNORECASE):
        name = LABELS[q.metric].lower()
        return f"the quote must include the words or row label that say it is {name}"
    if answer.value is not None:
        if q.metric is Metric.UNITS_ADDED:
            return mismatch(answer.value, quote, q.basis, q.due)
        if not supported(abs(answer.value), quote):
            return "the value isn't printed in the quote"
        if q.metric in GROWTH and wrong_sign(answer.value, quote):
            return "the quote and the value disagree on whether it rose or fell"
        return ""
    if q.metric not in GROWTH or answer.now is None or not answer.before:
        return "no value was given"
    earlier = printed(answer.before_quote, passage.body) or quote
    pairs = ((answer.now, quote), (answer.before, earlier))
    if not all(supported(number, text) for number, text in pairs):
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
            if answer.quote or answer.value is not None or answer.now is not None:
                place = anchor(answer, passages)
                q.problem = verify(answer, q, place)
                moved = True
                if not q.problem:
                    q.actual = Actual(
                        value=answer.value,
                        unit=answer.unit or q.unit,
                        document=place[0].document,
                        page=place[0].page,
                        quote=place[1],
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


REVIEW = """You are a careful reviewer. A tool is about to say publicly that a company KEPT or MISSED a promise. Both are serious claims, so look for any mistake.

For each case you get the promise with the words around it, and the reported number with the passage around it. Set sound to false if ANY of these is true:
- the reported number is not that metric (cash flow is not capital spending, order book is not new orders)
- it is for a different period than the promise (a quarter instead of the year, or the previous year)
- it is for a segment, a subsidiary or standalone accounts while the promise is for the whole group
- the number is read from the wrong column, or this year and last year are swapped
- the promise and the result are defined differently in a way that could change the answer
- the promise depended on a condition that management named and that did not happen
- the words are not really a promise about that period
Otherwise set sound to true. Give the reason in under 25 plain words."""


class Review(BaseModel):
    case: int
    sound: bool
    reason: str


class Reviews(BaseModel):
    reviews: list[Review]


Around = Callable[[str, str], str]  # (document, quote) -> the text around the quote


def review_verdicts(
    ai: AI, company: str, outcomes: list[Outcome], around: Around
) -> None:
    """A second look at every "kept" and "missed". Any doubt turns it into "can't tell"."""
    cases = [o for o in outcomes if o.verdict in (Verdict.KEPT, Verdict.MISSED)]
    if not cases:
        return
    text = "\n\n".join(
        f"CASE {n}. {LABELS[o.promise.metric]} for {o.promise.due}\n"
        f"Promise, said on {o.promise.said_on}: "
        f"...{around(o.promise.document, o.promise.quote)}...\n"
        f"The tool says {o.verdict.upper()}, from {o.actual.document}: {o.reason}\n"
        f'Quote: "{o.actual.quote}"\n'
        f"Passage: ...{around(o.actual.document, o.actual.quote)}..."
        for n, o in enumerate(cases, start=1)
    )
    answer = ai.ask(REVIEW, f"Company: {company}\n\n{text}", Reviews)
    by_case = {r.case: r for r in answer.reviews}
    for n, outcome in enumerate(cases, start=1):
        review = by_case.get(n)
        if review is None or not review.sound:
            outcome.verdict = Verdict.CANT_TELL
            outcome.reason = (
                review.reason if review else "The second check gave no answer."
            )


def check_promises(
    ai: AI,
    company: str,
    promises: list[Promise],
    latest: date,
    search_after: Callable[[date], Search],
    around: Around,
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
    review_verdicts(ai, company, outcomes, around)
    return outcomes
