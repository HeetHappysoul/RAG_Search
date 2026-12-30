"""Reads and draws PDF pages, and works out where a passage sits on one.

The app calls these through separate.py, never directly.
"""
import io
import time
from ctypes import c_int

import numpy as np
import pypdfium2 as pdfium
from pypdf import PdfReader
from pypdfium2 import raw

SCALE = 2  # Pixels per PDF point: sharp enough to read when zoomed.
MAX_SIDE = 4000  # A tiny PDF can claim a page 5 metres wide, which would fill the memory.
LOOK_SCALE = 1.5
LOOK_SECONDS = 30
FAINT = 40  # Out of 255. Less change than this can't be seen.


def read_pages(path: str) -> list[str]:
    return [page.extract_text() or "" for page in PdfReader(path).pages]


def page_png(path: str, number: int) -> bytes | None:
    """The page as an image, or None if there is no such page."""
    with pdfium.PdfDocument(path) as pdf:
        if not 1 <= number <= len(pdf):
            return None
        page = pdf[number - 1]
        scale = min(SCALE, MAX_SIDE / max(page.get_size()))
        image = page.render(scale=scale).to_pil()
    out = io.BytesIO()
    image.convert("RGB").save(out, "PNG")
    return out.getvalue()


def page_sizes(path: str) -> list[list[float]]:
    with pdfium.PdfDocument(path) as pdf:
        return [[round(n, 1) for n in page.get_size()] for page in pdf]


def split_by_page(text: str, pages: list[list[int]]) -> list[tuple[int, str]]:
    """Cut a passage into the part that sits on each page."""
    words = text.split()
    parts, start = [], 0
    for number, count in pages:
        parts.append((number, " ".join(words[start : start + count])))
        start += count
    return parts


def _letters(text: str) -> list[tuple[int, str]]:
    return [
        (i, folded)
        for i, char in enumerate(text)
        for folded in char.casefold()
        if folded.isalnum()
    ]


def locate(page_text: str, passage: str) -> tuple[int, int] | None:
    """Find a passage on a page by its letters and digits only.

    Two PDF readers rarely agree on spaces and line breaks, but agree on letters.
    """
    letters = _letters(page_text)
    haystack = "".join(c for _, c in letters)
    needle = "".join(c for _, c in _letters(passage))
    at = haystack.find(needle) if needle else -1
    if at < 0:
        return None
    return letters[at][0], letters[at + len(needle) - 1][0]


def _fractions(page, box: tuple[float, ...]) -> tuple[float, float, float, float]:
    """Turn PDF coordinates into left, top, right, bottom as fractions of the image.

    PDFium does the conversion, because it knows about cropped and rotated pages.
    """
    grid = 100_000
    left, bottom, right, top = box
    corners = []
    for x, y in ((left, top), (right, bottom)):
        dx, dy = c_int(), c_int()
        raw.FPDF_PageToDevice(page, 0, 0, grid, grid, 0, x, y, dx, dy)
        corners.append((dx.value / grid, dy.value / grid))
    (x0, y0), (x1, y1) = corners
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def marks(path: str, number: int, passage: str) -> list[list[float]]:
    """One [left, top, width, height] box per line, as fractions of the page."""
    with pdfium.PdfDocument(path) as pdf:
        page = pdf[number - 1]
        text = page.get_textpage()
        # One character per index, so positions match get_charbox.
        chars = [chr(raw.FPDFText_GetUnicode(text, i)) for i in range(text.count_chars())]
        found = locate("".join(chars), passage)
        if not found:
            return []
        lines: list[list[float]] = []
        for i in range(found[0], found[1] + 1):
            if chars[i].isspace():
                continue
            box = _fractions(page, text.get_charbox(i, loose=True))
            left, top, right, bottom = box
            line = lines[-1] if lines else None
            if line and line[1] < (top + bottom) / 2 < line[3] and left >= line[0]:
                line[1], line[2] = min(line[1], top), max(line[2], right)
                line[3] = max(line[3], bottom)
            else:
                lines.append(list(box))
    return [
        [round(n, 4) for n in (left, top, right - left, bottom - top)]
        for left, top, right, bottom in lines
    ]


def unseen(path: str, seconds: float = LOOK_SECONDS) -> tuple[list[dict], int]:
    """Stored words that can't be seen on their page, and how many pages were checked.

    Each page is drawn twice, with and without its text. Where the two pictures are the
    same, the text there is covered, transparent or the colour of the paper.
    """
    found, stop = [], time.monotonic() + seconds
    with pdfium.PdfDocument(path) as pdf:
        for number, page in enumerate(pdf, start=1):
            if time.monotonic() > stop:
                return found, number - 1
            words = _unseen_words(page)
            if words:
                found.append({"page": number, "text": " ".join(words)[:200]})
        return found, len(pdf)


def _unseen_words(page) -> list[str]:
    text = page.get_textpage()
    count = text.count_chars()
    if not count:
        return []
    scale = min(LOOK_SCALE, MAX_SIDE / 2 / max(page.get_size()))
    drawn = page.render(scale=scale)
    place = drawn.get_posconv(page)
    before = drawn.to_numpy().astype(int)
    for thing in page.get_objects(max_depth=15):
        if thing.type == raw.FPDF_PAGEOBJ_TEXT:
            raw.FPDFPageObj_SetIsActive(thing, False)
    after = page.render(scale=scale).to_numpy().astype(int)
    change = np.abs(before - after).max(axis=2)

    words, word, hidden = [], "", []
    for i in range(count + 1):
        char = chr(raw.FPDFText_GetUnicode(text, i)) if i < count else " "
        if not char.isspace():
            word += char
            if char.isalnum():
                left, bottom, right, top = text.get_charbox(i)
                corners = place.to_bitmap(left, top), place.to_bitmap(right, bottom)
                (x0, x1), (y0, y1) = map(sorted, zip(*corners, strict=True))
                spot = change[max(0, y0) : max(0, y1 + 1), max(0, x0) : max(0, x1 + 1)]
                hidden.append(not spot.size or spot.max() < FAINT)
            continue
        # One covered digit changes a number. One covered letter is often just a logo.
        number = any(c.isdigit() for c in word)
        if hidden and (any(hidden) if number else all(hidden)):
            words.append(word)
        word, hidden = "", []
    return words
