"""The highlight must sit on the passage's own words, not just near them."""

import io
from difflib import SequenceMatcher

import pypdfium2 as pdfium
import pytest
from common import DOCUMENT, ROOT, normalize
from PIL import Image

from chunking import window_chunks
from ingest import chunk_pages, read_pages
from pages import MAX_SIDE, locate, marks, page_png, split_by_page

FILES = [
    ROOT / "evaluation" / "unseen" / "fictional_company_call.pdf",  # A4
    DOCUMENT,  # US Letter, then A4
]


def letters(text):
    return normalize(text).replace(" ", "")


def test_locate_ignores_spaces_and_punctuation():
    assert locate("Net  debt:\nwas 0.46", "netdebt was 046") == (0, 18)
    assert locate("Net debt", "gross debt") is None
    assert locate("Net debt", "") is None


@pytest.mark.parametrize("file", FILES, ids=lambda f: f.stem)
def test_marks_cover_the_words_of_the_passage(file):
    pages = read_pages(str(file))
    chunks = window_chunks("\n".join(pages), 80, 20)
    spans = chunk_pages(pages, 80, 20)
    assert len(chunks) == len(spans)
    pdf = pdfium.PdfDocument(file)
    for chunk, span in list(zip(chunks, spans, strict=True))[::12]:
        for number, part in split_by_page(chunk, span):
            page = pdf[number - 1]
            width, height = page.get_size()
            text = page.get_textpage()
            under = "".join(
                text.get_text_bounded(
                    left * width - 0.5,
                    height - (top + h) * height - 0.5,
                    (left + w) * width + 0.5,
                    height - top * height + 0.5,
                )
                for left, top, w, h in marks(str(file), number, part)
            )
            # Reading back can catch the edge of one neighbouring letter.
            assert SequenceMatcher(None, letters(under), letters(part)).ratio() > 0.99


def test_a_giant_page_is_drawn_small(tmp_path):
    """A 553-byte PDF once asked for a 3.3 GB image."""
    pdf = pdfium.PdfDocument.new()
    pdf.new_page(14400, 14400)
    path = tmp_path / "giant.pdf"
    pdf.save(path)
    image = Image.open(io.BytesIO(page_png(str(path), 1)))
    assert max(image.size) <= MAX_SIDE + 1
