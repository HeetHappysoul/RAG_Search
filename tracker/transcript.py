"""Splits an earnings call into turns, and works out who is speaking.

Who speaks matters: analysts repeat the company's targets in their questions, and a
question is not a promise.
"""

import re
from collections.abc import Sequence
from difflib import SequenceMatcher
from functools import lru_cache

from pypdf import PdfReader

from tracker.models import Role, Turn

# "Ramesh Jha:" at the start of a line. Titles such as "Mr." are allowed inside.
SPEAKER = re.compile(r"^\s*([A-Z][\w.'’&()/\- ]{1,48}?)\s*[:：]\s*(.*)$")
NOT_NAMES = {
    "note", "email", "tel", "fax", "website", "symbol", "scrip code", "sub", "subject",
    "ref", "date", "disclaimer", "management", "analyst", "cin", "phone",
    "regd office", "registered office", "encl", "dear sir", "contact", "isin", "e",
}  # fmt: skip
TITLES = {"mr", "ms", "mrs", "dr", "shri", "smt", "md", "ceo", "cfo"}
# How a broker's host introduces the company. A company's own host says "I am the CFO".
BROKER = re.compile(
    r"management (?:\w+ ){0,3}(?:represented|team of)|on behalf of|we have with us|"
    r"(?:thank|hand (?:it |the call |the floor )?over to) the management|"
    r"(?:have|joined by) the (?:senior )?management",
    re.IGNORECASE,
)
INTRODUCED = re.compile(
    r"(?:line of|question (?:is |comes )?from|from the line of|follow-up (?:question )?"
    r"from|participant)\s+(?:the line of\s+)?(?:(?:Mr|Ms|Mrs|Dr)\.?\s+)?"
    r"([A-Z][\w.'’\-]*(?:\s+[A-Z][\w.'’\-]*){0,3})"
)
OPERATORS = {"moderator", "operator", "coordinator"}


@lru_cache(maxsize=64)  # Reading a PDF takes seconds, and several steps need the text.
def read_pages(path: str) -> tuple[str, ...]:
    return tuple(page.extract_text() or "" for page in PdfReader(path).pages)


def words(name: str) -> set[str]:
    """The parts of a name that identify a person, without titles and initials."""
    parts = re.findall(r"[a-z]+", name.lower())
    return {p for p in parts if len(p) > 1 and p not in TITLES}


def same_person(a: str, b: str) -> bool:
    """Transcripts write one person several ways, so share a surname or first name."""
    first, second = words(a), words(b)
    if not first or not second:
        return False
    if first <= second or second <= first:
        return True
    # "Nattasha Jain" and "Natasha Jain" are one person.
    spelled = (" ".join(sorted(first)), " ".join(sorted(second)))
    return SequenceMatcher(None, *spelled).ratio() > 0.88


def furniture(pages: list[str]) -> set[str]:
    """Headers and footers: the same line, ignoring digits, on most pages."""
    seen: dict[str, int] = {}
    for page in pages:
        lines = {re.sub(r"\d+", "#", x.strip()) for x in page.splitlines()}
        for line in lines - {""}:
            seen[line] = seen.get(line, 0) + 1
    return {line for line, n in seen.items() if n > max(3, len(pages) * 0.6)}


def looks_like_name(text: str) -> bool:
    """ "Our priorities remain very clear:" also ends in a colon, but isn't a person."""
    parts = text.split()
    return len(parts) <= 6 and bool(words(text)) and all(p[0].isupper() for p in parts)


def speakers_in(pages: list[str]) -> set[str]:
    """Every name that starts a line and is followed by a colon."""
    found = (SPEAKER.match(line) for page in pages for line in page.splitlines())
    names = {f[1].strip() for f in found if f}
    return {
        name
        for name in names - {n for n in names if n.lower().strip(". ") in NOT_NAMES}
        if name.lower() in OPERATORS or looks_like_name(name)
    }


def read_turns(pages: Sequence[str]) -> list[Turn]:
    noise = furniture(pages)
    names = speakers_in(pages)
    turns: list[Turn] = []
    speaker = ""
    lines: list[str] = []
    started = 1

    def close():
        text = re.sub(r"\s+", " ", " ".join(lines)).strip()
        if text and speaker:
            turn = Turn(
                n=len(turns) + 1,
                page=started,
                speaker=speaker,
                role=Role.UNKNOWN,
                text=text,
            )
            turns.append(turn)

    for number, page in enumerate(pages, start=1):
        for line in page.splitlines():
            if re.sub(r"\d+", "#", line.strip()) in noise:
                continue
            found = SPEAKER.match(line)
            if found and found[1].strip() in names:
                close()
                speaker, lines, started = found[1].strip(), [found[2]], number
            else:
                lines.append(line)
    close()
    return assign_roles(*split_cover(turns, pages))


def split_cover(turns: list[Turn], pages: list[str]) -> tuple[list[Turn], str]:
    """Drop the letter and cover page, but keep the list of company speakers."""
    for i, turn in enumerate(turns):
        if turn.speaker.lower() in OPERATORS and len(turn.text.split()) > 15:
            call = [t.model_copy(update={"n": n}) for n, t in enumerate(turns[i:], 1)]
            cover = " ".join(" ".join(pages[: turn.page]).split())
            break
    else:
        return turns, ""
    listed = re.search(r"MANAGEMENT\s*(?:TEAM)?\s*:?(.{10,900}?)(?:MODERATOR|$)", cover)
    return call, listed[1].lower() if listed else ""


def assign_roles(turns: list[Turn], listed: str = "") -> list[Turn]:
    """The operator introduces each analyst by name. Everyone else is management."""
    analysts: list[str] = []
    for turn in turns:
        if turn.speaker.lower() in OPERATORS:
            turn.role = Role.MODERATOR
            analysts += INTRODUCED.findall(turn.text)
    if not any(t.role is Role.MODERATOR for t in turns):
        return turns  # No operator, so there is no safe way to tell.

    company_words = set(re.findall(r"[a-z]+", listed))
    others = [t for t in turns if t.role is not Role.MODERATOR]
    # A broker's host opens the call, welcomes everyone and hands over to the company.
    host = others[0].speaker if others else ""
    if not others or not BROKER.search(others[0].text):
        host = ""

    for turn in others:
        on_cover = words(turn.speaker) and words(turn.speaker) <= company_words
        asks = turn.speaker == host or any(
            same_person(turn.speaker, a) for a in analysts
        )
        unnamed = turn.speaker.lower().startswith(("analyst", "participant"))
        analyst = unnamed or (asks and not on_cover)
        turn.role = Role.ANALYST if analyst else Role.MANAGEMENT
    return turns


def read_call(path: str) -> list[Turn]:
    return read_turns(read_pages(path))
