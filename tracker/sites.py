"""What a number of beds, stores or other sites really counts. Plain code, no AI.

"Four new hospitals", "185 beds" and "1,071 stores in total" are all just numbers. To
compare one with a promise, both have to count the same thing. When these rules aren't
sure, the answer is refused, and the promise ends as "can't tell".
"""

import re
from decimal import Decimal

# Each kind of site and the words for it. An outlet may be a shop or a restaurant.
KINDS = {
    "beds": r"beds?",
    "rooms": r"rooms|keys",
    "hospitals": r"hospitals?|clinics?",
    "hotels": r"hotels?|resorts?",
    "stores": r"stores?|outlets?|showrooms?|shops?|boutiques?|kiosks?|dealerships?",
    "restaurants": r"restaurants?|outlets?|caf[eé]s?|kitchens?",
    "branches": r"branch(?:es)?",
    "plants": r"plants?|factor(?:y|ies)",
    "warehouses": r"warehouses?",
    "centres": r"cent(?:re|er)s?|laborator(?:y|ies)|labs?",
    "screens": r"screens?",
    "cinemas": r"cinemas?|multiplex(?:es)?|theat(?:re|er)s?",
    "gyms": r"gyms?",
    "salons": r"salons?",
    "schools": r"schools?|campus(?:es)?",
}
SITE = re.compile(rf"\b(?:{'|'.join(KINDS.values())})\b", re.IGNORECASE)
# A company may give both beds and hospitals for a year. The finer number wins.
FINER = re.compile(r"\b(?:beds?|rooms?|keys|screens?)\b", re.IGNORECASE)
OPENING = re.compile(
    r"\b(?:open|add|commission|operationali|launch|inaugurat|roll(?:ing|ed)? out|"
    r"set(?:ting)? up|new\b|com(?:e|es|ing) (?:in|up)\b|expan)",
    re.IGNORECASE,
)
# Words that don't say which sites are meant, so they can differ freely.
GENERIC = set(
    re.findall(
        r"\w+",
        """
    a about above added adding addition additional all almost an and another any
    approximately are around as at be been bed beds by commission commissioned
    commissioning company consolidated each expansion for from further gross group
    had has have in incremental is its just more nearly net new newly next odd of on
    open opened opening openings operating operational operationalise
    operationalised operationalize operationalized organic other our over own owned
    plus remaining say some such that the their these this those to total up we were
    whole will with would year
""",
    )
)

UNITS = re.findall(
    r"\w+",
    """
    zero one two three four five six seven eight nine ten eleven twelve thirteen
    fourteen fifteen sixteen seventeen eighteen nineteen
""",
)
TENS = re.findall(
    r"\w+",
    """
    twenty thirty forty fifty sixty seventy eighty ninety
""",
)
VALUES = {word: n for n, word in enumerate(UNITS)} | {
    word: n * 10 for n, word in enumerate(TENS, start=2)
}
TIMES = {"dozen": 12, "hundred": 100, "thousand": 1000}
_WORD = "|".join([*VALUES, *TIMES])
SPELLED = re.compile(
    rf"\b(?:{_WORD})(?:(?:[\s-]+and)?[\s-]+(?:{_WORD}))*\b", re.IGNORECASE
)
DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")
HOW_MANY = re.compile(rf"\d|\b(?:{_WORD})\b", re.IGNORECASE)

# Numbers that count something else: periods, percentages, money, areas and weights.
OTHER = re.compile(
    r"\b(?:FY|Q|H)\s?['’]?\d+(?:\s?[-–/]\s?\d+)?"
    r"|(?:₹|\brs\.?|\binr|\$)\s?\d[\d,.]*"
    r"|\d[\d,.]*\s?(?:%|(?:percent|per cent|bps|basis points|crores?|cr|lakhs?|"
    r"million|mn|billion|bn|sq|square|tonnes|tons|mw|gw|"
    r"years?|quarters?|months?|weeks?|days?)\b)",
    re.IGNORECASE,
)
_YEAR = r"(?:FY\s?['’]?(?:20)?\d\d(?:\s?[-–/]\s?\d\d)?)"
PART = re.compile(
    rf"\b(?:(Q[1-4]|H[12]|9M)(?:\s?(?:of\s)?({_YEAR}))?|"
    r"(?:first|second|third|fourth|last|this|the)\s+(?:quarter|half)|"
    r"(?:nine|six|three)[\s-]months?)",
    re.IGNORECASE,
)
WHOLE = re.compile(
    rf"\b(?:{_YEAR}|full[\s-]year|(?:this|the|last) year)", re.IGNORECASE
)
# A total often shares a sentence with the openings: "after 40 openings, we now have 900".
CLAUSE = re.compile(
    r"(?<!\d),|,(?!\d)|[;.](?=\s|$)|\b(?:now|taking|bringing|reach(?:ed|ing)?|total(?:ling)?|"
    r"including|versus|compared|from|against)\b",
    re.IGNORECASE,
)


# "12 stores in Dubai" says nothing about the whole company.
PLACE = re.compile(
    r"\b(?:in|at|across)\s+(?:the\s+)?"
    r"(?!FY|Q\d|H\d|India\b|Fiscal|Financial|"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec))([A-Z][a-z]\w*)"
)


# "Expansion: a network of 900 stores" is a running total, although it says "expansion".
RUNNING = re.compile(
    r"\b(?:network|footprint|base|portfolio|count|tally|operates?|operating|as (?:of|on|at)|"
    r"stands? at|stood at|(?:took|takes|brings?|brought) \w+)\b",
    re.IGNORECASE,
)
# A results filing also repeats plans. A plan isn't something that opened.
PLANNED = re.compile(
    r"\b(?:plan(?:s|ned|ning)?|will|would|target(?:s|ed|ing)?|expect(?:s|ed|ing)?|aims?|"
    r"intends?|propos\w+|pipeline|guid\w+|going to|to be|to (?:open|add|launch|commission)|"
    r"under (?:construction|development)|upcoming|on track)\b",
    re.IGNORECASE,
)


# "1,500 beds. We expect to open half of this next year": 1,500 isn't next year's number.
PARTLY = re.compile(
    r"\b(?:half|part|most|some|rest|majority) of (?:this|these|that|those|it|them|the \d)"
    r"(?! (?:\w+ )?(?:year|fiscal|quarter))|\bin phases\b|\bphased\b|"
    r"\bthis year (?:to|and) (?:the )?next\b|"
    r"\bover the next (?:\d|two|three|four|five|few|couple of) years\b",
    re.IGNORECASE,
)


def spelled(text: str) -> int:
    """ "Two hundred and fifty" is 250, and "twenty five" is 25."""
    total = 0
    for word in re.findall(r"[a-z]+", text.casefold()):
        if word in TIMES:
            total = max(total, 1) * TIMES[word]
        else:
            total += VALUES.get(word, 0)
    return total


def tidy(text: str) -> str:
    """PDF text often splits a number: "1, 071" is 1,071."""
    return re.sub(r"(?<=\d) ?, ?(?=\d{3}(?!\d))", ",", text)


def without_others(text: str) -> str:
    """The same text, equally long, with every number that isn't a count blanked out."""
    return OTHER.sub(lambda m: " " * len(m[0]), text)


def places(value: Decimal, text: str) -> list[tuple[int, int]]:
    """Where the tidied text gives this count, in digits or in words."""
    plain = without_others(tidy(text))
    found = [
        m.span()
        for m in DIGITS.finditer(plain)
        if Decimal(m[0].replace(",", "")) == value
    ]
    return found + [m.span() for m in SPELLED.finditer(plain) if spelled(m[0]) == value]


def counted(value: Decimal | None, text: str) -> bool:
    """Is this count in the text? The 26 in "FY26" and the 15 in "15%" aren't counts."""
    return value is None or bool(places(value, text))


def kinds(word: str) -> set[str]:
    return {k for k, words in KINDS.items() if re.fullmatch(words, word, re.IGNORECASE)}


def named(text: str) -> tuple[set[str], set[str]]:
    """The kind of site in a short description, and the words that narrow it down.

    "New Tanishq stores" gives stores and {"tanishq"}. In "hospital beds" only the beds
    are counted.
    """
    sites = list(SITE.finditer(text))
    if not sites:
        return set(), set()
    site = next((m for m in sites if FINER.fullmatch(m[0])), sites[-1])
    return kinds(site[0]), narrow(text[: site.start()])


def narrow(text: str) -> set[str]:
    words = re.findall(r"[^\W\d_]+", text.casefold())
    return {
        w
        for w in words
        if len(w) > 1 and w not in GENERIC and w not in VALUES and not SITE.fullmatch(w)
    }


def following(text: str, end: int) -> str:
    """The words after a number, up to its site: "new hospital beds" in "185 new hospital
    beds opened". Empty if no site follows closely."""
    after = re.split(r"\d|[,;:()|]|\.\s", text[end:].lstrip(" -"))[0]
    words = after.split()[:6]
    for i, word in enumerate(words):
        if SITE.match(word):
            while i + 1 < len(words) and SITE.match(words[i + 1]):
                i += 1
            return " ".join(words[: i + 1])
    return ""


# After a table's number, or in "stores opened: 40 in FY26", no noun follows. But in
# "stores in 4 cities" the 4 counts cities.
LINKS = set(
    re.findall(
        r"\w+",
        """
    and as at by compared during for in last on this versus vs was were
""",
    )
)


def beside(text: str, start: int, end: int) -> str:
    """The words that say what the number at this place counts."""
    if words := following(text, end):
        return words
    plain = without_others(text)
    after = re.match(r"\s*([^\W\d_]+)", plain[end:])
    if after and after[1].casefold() not in LINKS:
        return ""
    before = re.split(r"[;|]|\.\s|(?<!\d),|,(?!\d)", plain[:start])[-1]
    return " ".join(re.split(r"\d", before)[0].split()[-6:])


def label_for(value: Decimal | None, text: str) -> str:
    """What a promise's own quote says the number counts, or an empty string."""
    text = tidy(text)
    found = places(value, text) if value is not None else []
    return next((words for _, end in found if (words := following(text, end))), "")


def period_problem(text: str, place: tuple[int, int], due: str) -> str:
    """The period given for the number has to be the promised one.

    That is the period right after it ("40 stores in Q4"), if no other number or clause
    comes first. Otherwise it is the last one before it, then the next one after it.
    """
    start, end = place
    parts = list(PART.finditer(text))
    years = [
        m
        for m in WHOLE.finditer(text)
        if not any(p.start() <= m.start() < p.end() for p in parts)
    ]
    named_periods = sorted(parts + years, key=lambda m: m.start())
    if not named_periods:
        return ""  # Nothing is named, so the reviewer has to read around the quote.
    before = [m for m in named_periods if m.end() <= start]
    after = [m for m in named_periods if m.start() >= end]
    between = without_others(text)[end : after[0].start()] if after else ""
    direct = after and not HOW_MANY.search(between) and not CLAUSE.search(between)
    period = after[0] if direct or not before else before[-1]

    if period in parts:
        name, year = period[1], period[2]
        if due.startswith("FY"):
            return "the number is for part of the year, not the full year"
        if name and name.upper() != due.split()[0]:
            return f"the number is for {name}, not {due}"
    else:
        name, year = None, period[0]
        # "Q4: 40 stores in FY26" is unclear, so it is refused too.
        if not due.startswith("FY"):
            return f"the number is for a year, not {due}"
    digits = re.findall(r"\d\d", year or "")
    if digits and digits[-1] != due[-2:]:
        return f"the number is for another year, not {due}"
    return ""


def mismatch(value: Decimal, quote: str, basis: str, due: str) -> str:
    """Why this number can't be compared with the promise, or an empty string."""
    quote = tidy(quote)
    found = places(value, quote)
    if not found:
        return "the value isn't printed in the quote as a count"
    problems = [_mismatch(place, quote, basis, due) for place in found]
    return "" if "" in problems else problems[0]


def _mismatch(place: tuple[int, int], quote: str, basis: str, due: str) -> str:
    start, end = place
    wanted, wanted_words = named(basis)
    label = beside(quote, start, end)
    got, got_words = named(label)
    if not wanted:
        return "the promise doesn't say what it counts"
    if not got & wanted:
        return f"the number has to count {' or '.join(sorted(wanted))}"
    if wanted_words != got_words:
        return f'the promise is about "{basis}", but the quote says "{label.strip()}"'
    place_name = PLACE.search(quote, end)
    if place_name and place_name[1].casefold() not in basis.casefold():
        return f"the number is only for {place_name[1]}"
    if ("net" in words_of(quote)) != ("net" in words_of(basis)):
        return "one number is net of closures and the other isn't"
    cuts = [m.span() for m in CLAUSE.finditer(quote)]
    left = max((b for a, b in cuts if b <= start), default=0)
    right = min((a for a, b in cuts if a >= end), default=len(quote))
    clause = quote[left:right]
    if PLANNED.search(clause):
        return "this is a plan, not what opened"
    up_to = re.search(r"\bto\s*$", quote[:start], re.IGNORECASE)
    if up_to or RUNNING.search(clause) or not OPENING.search(clause):
        return "the quote must say these opened or were added, not the running total"
    return period_problem(quote, place, due)


def words_of(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", text.casefold()))
