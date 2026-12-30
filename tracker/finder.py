"""Finds the numeric promises in one earnings call.

The AI points at a promise and copies the words. Code then checks that management said
those words, that the numbers are really in them, and that the deadline is a real period.
"""

import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field

from tracker.llm import AI, Number
from tracker.models import LABELS, UNITS, Bound, Metric, Promise, Role, Turn, Unit
from tracker.periods import BadPeriod, clean, end_of
from tracker.sites import (
    FINER,
    HOW_MANY,
    OPENING,
    PARTLY,
    SITE,
    counted,
    label_for,
    named,
)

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
- words without a number ("double-digit"), or a number without any period
- a total spread over several years, such as "6,000 crores over five years"

These DO count:
- a number management gave before and mentions again as its plan for that period
- the balance still to come ("the remaining 5,000 crores in Q4" is a promise for Q4)
- a tentative number, or one that depends on a condition. If management gives one number for each outcome, use the lowest and highest as the range.

For each promise give:
- turn: the turn where MANAGEMENT says it. If management only confirms an analyst's number, give management's turn.
- covers: what the number covers, in your own words, such as "whole company", "cables segment" or "Jordan project". Read the sentences around it before you decide.
- whole_company: true only if it is for the whole company. If management gives both a consolidated and a standalone number, list only the consolidated one.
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
    low: Number = None
    high: Number = None
    unit: Unit
    bound: Bound
    due: str
    basis: str = ""


class FoundList(BaseModel):
    promises: list[Found] = Field(default_factory=list)


AUDIT = f"""You check a colleague's list of the numeric promises that MANAGEMENT made in one Indian company's earnings call. The colleague is good but sometimes skips a short one, or lists one that covers only part of the company.

You get the list, and every passage of the call where a number stands near a word about the future. Each line is one turn: [turn number] ROLE Speaker: words.

1. add: promises that are missing from the list. Follow the rules below exactly. A target that is only repeated in passing counts ("better than our usual guidance of around 11%" is at_least 11).
2. remove: the numbers of entries in the list that break the rules. The usual reason is scope: read what the paragraph was talking about before the number. If the topic was one segment, product line or project, the entry must go. Give a short reason.

If the list is right, return two empty lists. Never add something that is already listed for the same metric and period.

THE RULES
{RULES}"""


class Removal(BaseModel):
    entry: int
    reason: str


class Audit(BaseModel):
    add: list[Found] = Field(default_factory=list)
    remove: list[Removal] = Field(default_factory=list)


COUNT_RULES = """You read passages from an Indian listed company's earnings call and list how many NEW SITES management said the company will open or add in a period. Sites are the places or the capacity that the company runs: hospitals or beds, stores, showrooms, restaurants, cafes, branches, hotels or rooms, cinema screens, plants, warehouses.

Each line is one turn: [turn number] ROLE Speaker: words.

These COUNT:
- a number that covers all the openings planned for a period, even if the sites are named one by one ("our centres in Delhi, Pune and Kolkata will open in FY26, adding 700 beds" is 700 for FY26)
- a number that management split by period ("two in Q3, followed by another two in Q4" is one entry for Q3 and one for Q4)
- an analyst's number that management confirmed, even with only "yes" or "the following year"
- a number written as a word ("four hospitals")

These do NOT count:
- sites that are already open, and running totals ("we will have 10,000 beds by then")
- customers, employees, cities, products, homes, building projects, tonnes or megawatts
- the size of a whole programme, when it runs over several years or includes sites that are already open
- "over the next 12 months", "in the next few years" or any other period that isn't a fiscal year, half or quarter

If the call gives two kinds for the same period, such as beds and hospitals, list both. If management corrects or repeats a number, use the last clear one. List a full year and its quarters separately if management gave a number for each.

For each entry give:
- turn: the turn where MANAGEMENT says it or confirms it.
- asked_in: only if the number is in an analyst's words, the turn of the analyst. Otherwise empty.
- kind: what is counted, in two or three words, such as "hospital beds" or "new stores".
- scope: "several_sites" if the number adds up more than one site, or is the company's own total for the period. "one_site" if it is only for a single named site. "side_business" if it is not what the company is mainly known for, such as the pharmacy stores of a hospital company.
- quote: the exact words that hold the number, copied from one turn (5 to 45 words).
- low and high: the number or range. For one number, the same in both. For "800 plus" or "at least 800", only low.
- bound: range, exact, about, at_least or at_most.
- due: the fiscal period it is for: FY26, Q4 FY26, H1 FY27. The Indian fiscal year FY26 ends in March 2026, and Q1 is April to June. Work out "next year", "the following year" or "the next two quarters" from the date of the call and the turns before it. For "early FY28" write FY28.

If there is nothing to list, return an empty list."""


class Scope(StrEnum):
    SEVERAL_SITES = "several_sites"
    ONE_SITE = "one_site"
    SIDE_BUSINESS = "side_business"


class Count(BaseModel):
    turn: int
    asked_in: int | None = None
    kind: str
    scope: Scope
    quote: str
    low: Number = None
    high: Number = None
    bound: Bound
    due: str

    def as_found(self) -> Found:
        return Found(
            turn=self.turn,
            asked_in=self.asked_in,
            covers=f"{self.kind}, {self.scope.replace('_', ' ')}",
            whole_company=self.scope is Scope.SEVERAL_SITES,
            quote=self.quote,
            metric=Metric.UNITS_ADDED,
            low=self.low,
            high=self.high,
            unit=Unit.COUNT,
            bound=self.bound,
            due=self.due,
            basis=self.kind,
        )


class CountList(BaseModel):
    counts: list[Count] = Field(default_factory=list)


def openings(turns: list[Turn]) -> list[Turn]:
    """The turns about new sites, whole, each with the turn before and the replies.

    An answer such as "The following year" only makes sense next to its question.
    """
    wanted: set[int] = set()
    for i, turn in enumerate(turns):
        for sentence in re.split(r"(?<=[.?!])\s+", turn.text):
            if all(p.search(sentence) for p in (SITE, OPENING, HOW_MANY)):
                wanted |= set(range(max(0, i - 1), min(len(turns), i + 4)))
    return [turns[i] for i in sorted(wanted) if turns[i].role is not Role.MODERATOR]


FUTURE = re.compile(
    r"guid|target|expect|aspir|plan|aim|confiden|achiev|deliver|will|would|should|"
    r"going forward|outlook|hope|estimat|project|on track|maintain|full.year|this year|"
    r"next year|FY\s*.?\s*(?:20)?2[6-9]",
    re.IGNORECASE,
)
TOPIC = re.compile(
    r"revenue|top.?line|turnover|sales|growth|grow|margin|ebitda?|\bpat\b|profit|volume|"
    r"order|inflow|intake|book|capex|capital|invest|spend|debt|borrow|store|outlet|bed|"
    r"plant|branch|guid",
    re.IGNORECASE,
)


SHORT = 60  # words


def hints(turns: list[Turn], listed: Iterable[int] = (), reach: int = 2) -> list[Turn]:
    """Turns cut down to the sentences that could hold a promise, plus their neighbours.

    A question and its answer stay together, because the number is often in the question.
    A short answer such as "Around 5,000 crores" doesn't say what it is about, so the two
    turns before it come along. Turns in `listed` are always there: when one was left
    out, the AI said that it didn't exist and removed a good promise.
    """
    short: dict[int, Turn] = {}
    for i, turn in enumerate(turns):
        if turn.role is Role.MODERATOR:
            continue
        sentences = re.split(r"(?<=[.?!])\s+", turn.text)
        near: set[int] = set()
        for j, sentence in enumerate(sentences):
            if re.search(r"\d", sentence) and TOPIC.search(sentence):
                around = " ".join(sentences[max(0, j - 1) : j + 2])
                if FUTURE.search(around):
                    near |= set(range(max(0, j - reach), min(len(sentences), j + 2)))
        if near:
            text = " ".join(sentences[j] for j in sorted(near))
            short[i] = turn.model_copy(update={"text": text})
            if turn.role is Role.ANALYST and i + 1 < len(turns):
                short.setdefault(i + 1, turns[i + 1])
    for i, turn in enumerate(turns):
        said = turn.role in (Role.MANAGEMENT, Role.UNKNOWN)
        if turn.n in listed:
            short.setdefault(i, turn)
        if said and re.search(r"\d", turn.text) and len(turn.text.split()) <= SHORT:
            short[i] = turn
            for before in range(max(0, i - 2), i):
                if turns[before].role is not Role.MODERATOR:
                    short.setdefault(before, turns[before])
    return [short[i] for i in sorted(short)]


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


def with_kind(found: Found) -> Found:
    """Make sure a count says what it counts, in the words of its own quote if it can.

    "New stores" becomes "new Tanishq stores" if the quote says so. Otherwise one brand's
    promise could later be compared with the whole company's number.
    """
    if found.metric is not Metric.UNITS_ADDED:
        return found
    label = label_for(found.low if found.low is not None else found.high, found.quote)
    kind = found.basis if SITE.search(found.basis) else ""
    if not kind or named(label)[1] - named(kind)[1]:
        kind = label or kind or found.covers
    net = "net " if re.search(r"\bnet\b", found.quote, re.IGNORECASE) else ""
    if net and "net" not in kind.casefold().split():
        kind = net + kind
    return found.model_copy(update={"basis": kind})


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
    if found.metric is Metric.UNITS_ADDED and not SITE.search(found.basis):
        return f"not a number of sites: {found.basis or found.covers}"
    if found.metric is Metric.UNITS_ADDED and PARTLY.search(found.quote):
        return "the quote says only part of this number is for one period"
    if found.unit not in UNITS[found.metric]:
        return "the wrong unit for this metric"
    if found.low is None and found.high is None:
        return "no number"
    if found.low is not None and found.high is not None and found.low > found.high:
        return "the range is upside down"
    printed = counted if found.metric is Metric.UNITS_ADDED else supported
    if not (printed(found.low, found.quote) and printed(found.high, found.quote)):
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
    by_number = {t.n: t for t in turns}
    first = ai.ask(RULES, header + as_lines(turns), FoundList).promises
    first = [with_kind(place(f, by_number)) for f in first]
    good = [f for f in first if not check(f, by_number, said_on)]
    listed = "\n".join(
        f"{n}. {f.metric} for {f.due}: {f.low} to {f.high} {f.unit}, turn {f.turn}, "
        f'"{f.quote}"'
        for n, f in enumerate(good, start=1)
    )
    passages = as_lines(hints(turns, {n for f in good for n in (f.turn, f.asked_in)}))
    audit = ai.ask(
        AUDIT,
        f"{header}THE LIST\n{listed or 'It is empty.'}\n\nPASSAGES\n{passages}",
        Audit,
    )
    removed = {r.entry: r.reason for r in audit.remove}
    # Openings are told site by site, which the rules above read as "one project". So
    # they get their own question, and only in calls that talk about them.
    counts: list[Found] = []
    not_sites: list[Dropped] = []
    if about := openings(turns):
        answer = ai.ask(COUNT_RULES, header + as_lines(about), CountList)
        for c in answer.counts:
            if SITE.search(c.kind):
                counts.append(place(c.as_found(), by_number))
            else:  # Its quote may still mention a store, so stop it here.
                reason = f"not a number of sites: {c.kind}"
                not_sites.append(Dropped(reason=reason, found=c.as_found()))
        counts.sort(key=lambda f: not FINER.search(f.basis))

    kept: dict[str, Promise] = {}
    dropped = [
        Dropped(reason=problem, found=f)
        for f in first
        if (problem := check(f, by_number, said_on))
    ]
    dropped += not_sites
    for n, found in enumerate(good, start=1):
        if n in removed:
            dropped.append(Dropped(reason=f"second pass: {removed[n]}", found=found))
    survivors = [f for n, f in enumerate(good, start=1) if n not in removed]
    for found in counts + survivors + [place(f, by_number) for f in audit.add]:
        found = with_kind(found)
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
            confirmed=found.asked_in is not None and found.asked_in != found.turn,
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
