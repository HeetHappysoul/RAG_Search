"""Draws a PDF page and works out where a passage sits on it."""
import io
from ctypes import c_int
from functools import lru_cache
from threading import Lock

import pypdfium2 as pdfium
from pypdfium2 import raw

SCALE = 2  # Pixels per PDF point: sharp enough to read when zoomed.
MAX_SIDE = 4000  # A tiny PDF can claim a page 5 metres wide, which would fill the memory.
_lock = Lock()  # PDFium can only be used by one thread at a time.


@lru_cache(maxsize=32)
def page_png(path: str, number: int) -> bytes | None:
    """The page as an image, or None if there is no such page."""
    with _lock, pdfium.PdfDocument(path) as pdf:
        if not 1 <= number <= len(pdf):
            return None
        page = pdf[number - 1]
        scale = min(SCALE, MAX_SIDE / max(page.get_size()))
        image = page.render(scale=scale).to_pil()
    out = io.BytesIO()
    image.convert("RGB").save(out, "PNG")
    return out.getvalue()


def page_sizes(path: str) -> list[list[float]]:
    with _lock, pdfium.PdfDocument(path) as pdf:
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
    with _lock, pdfium.PdfDocument(path) as pdf:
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
