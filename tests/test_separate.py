"""PDFs from outside: slow, broken, or not showing what they store."""

import io
import subprocess
import sys
import time

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdfium2 import raw

import library
import main
import separate
from pages import unseen

HEADERS = {"Content-Type": "application/pdf"}


def pdf_with(objects: list[bytes]) -> bytes:
    """A small, valid PDF. The first object must be the catalog."""
    out, starts = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        starts.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table = b"".join(b"%010d 00000 n \n" % start for start in starts)
    size = len(objects) + 1
    return out + (
        b"xref\n0 %d\n0000000000 65535 f \n%strailer\n<< /Size %d /Root 1 0 R >>\n"
        b"startxref\n%d\n%%%%EOF" % (size, table, size, len(out))
    )


def nested_pdf(levels: int, pages: int = 1) -> bytes:
    """Each form draws the next one ten times, so 9 levels ask for a billion words."""
    kids = b" ".join(b"%d 0 R" % (5 + levels + n) for n in range(pages))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, pages),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length 5 >>\nstream\n/X Do\nendstream",
    ]
    for level in range(levels):
        last = level == levels - 1
        body = b"BT /F 9 Tf (word) Tj ET " if last else b"/X Do " * 10
        next_one = b"" if last else b" /XObject << /X %d 0 R >>" % (6 + level)
        objects.append(
            b"<< /Type /XObject /Subtype /Form /BBox [0 0 200 200] /Resources"
            b" << /Font << /F 3 0 R >>%s >> /Length %d >>\nstream\n%s\nendstream"
            % (next_one, len(body), body)
        )
    page = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R"
        b" /Resources << /XObject << /X 5 0 R >> >> >>"
    )
    return pdf_with(objects + [page] * pages)


HEAVY = nested_pdf(levels=9)  # Fills the memory in seconds.
SLOW = nested_pdf(levels=5, pages=300)  # Takes minutes, a little memory at a time.


def covered_pdf(path, cover: bool, text: str = "Net debt was 0.46 crores") -> str:
    """One line of text, with or without a white picture pasted over the number."""
    pdf = pdfium.PdfDocument.new()
    page = pdf.new_page(300, 100)
    font = raw.FPDFText_LoadStandardFont(pdf, b"Helvetica")
    line = raw.FPDFPageObj_CreateTextObj(pdf, font, 12)
    letters = (text + "\0").encode("utf-16-le")
    raw.FPDFText_SetText(
        line, (raw.FPDF_WCHAR * (len(text) + 1)).from_buffer_copy(letters)
    )
    raw.FPDFPageObj_Transform(line, 1, 0, 0, 1, 20, 50)
    raw.FPDFPage_InsertObject(page, line)
    if cover:
        picture = pdfium.PdfImage.new(pdf)
        picture.set_bitmap(
            pdfium.PdfBitmap.from_pil(Image.new("RGB", (30, 20), "white"))
        )
        picture.set_matrix(pdfium.PdfMatrix().scale(26, 18).translate(94, 46))
        page.insert_obj(picture)
    page.gen_content()
    pdf.save(path)
    return str(path)


@pytest.fixture
def client(fake_backend):
    return TestClient(main.app)


def test_a_slow_file_is_stopped_and_not_kept(client, tmp_path, monkeypatch):
    monkeypatch.setattr(separate, "READ_SECONDS", 4)
    start = time.monotonic()
    reply = client.post("/api/documents", content=SLOW, headers=HEADERS)
    assert time.monotonic() - start < 9
    assert reply.status_code == 422
    assert "took too long" in reply.json()["detail"]
    assert list(tmp_path.glob("uploads/*")) == []


def test_a_file_that_fills_the_memory_is_stopped(client, tmp_path):
    """This file crashed Windows twice when the reader only had a time limit."""
    reply = client.post("/api/documents", content=HEAVY, headers=HEADERS)
    assert reply.status_code == 422
    assert "too heavy" in reply.json()["detail"]
    assert list(tmp_path.glob("uploads/*")) == []


def test_the_reader_cannot_go_past_its_memory():
    """Small numbers, so a broken limit fails this test and not the computer."""
    code = (
        "import separate; separate.limit_memory(300 * 1024**2);"
        "bytearray(20 * 1024**2); print('small'); bytearray(400 * 1024**2); print('big')"
    )
    done = subprocess.run(
        [sys.executable, "-c", code],
        cwd=main.ROOT / "Rag_Backend",
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.stdout.split() == ["small"]
    assert "MemoryError" in done.stderr


def test_the_same_kind_of_file_can_be_read_when_it_is_small(tmp_path):
    """So the tests above are stopped by the limits, not by a mistake in the file."""
    path = tmp_path / "small.pdf"
    path.write_bytes(nested_pdf(levels=2, pages=2))
    pages = separate.read(str(path), 300)["pages"]
    assert [text.count("word") for text in pages] == [10, 10]


def test_a_reader_that_crashes_is_reported(client, tmp_path, monkeypatch):
    crash = subprocess.CompletedProcess([], returncode=3221225477, stdout=b"")
    monkeypatch.setattr(separate.subprocess, "run", lambda *a, **k: crash)
    reply = client.post("/api/documents", content=nested_pdf(2), headers=HEADERS)
    assert reply.status_code == 422
    assert "can't be opened" in reply.json()["detail"]


def test_the_reader_never_gets_the_key(monkeypatch):
    seen = {}

    def run(*_, env, **__):
        seen.update(env)
        return subprocess.CompletedProcess([], returncode=0, stdout=b"[]")

    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(separate.subprocess, "run", run)
    separate.marks("a.pdf", [])
    assert seen
    assert "GEMINI_API_KEY" not in seen


def test_a_page_that_is_slow_to_draw_is_an_error_not_a_hang(client, monkeypatch):
    document = client.post("/api/sample").json()["id"]
    monkeypatch.setattr(separate, "PAGE_SECONDS", 0.001)
    assert client.get(f"/api/documents/{document}/pages/3.png").status_code == 500
    data = {"query": "What is the average cost of borrowing?", "document": document}
    reply = client.post("/api/search", json=data)  # Still answers, without the marks.
    assert len(reply.json()["passages"]) == 5


def test_text_under_a_picture_is_reported(tmp_path):
    covered = covered_pdf(tmp_path / "covered.pdf", cover=True)
    assert unseen(covered) == ([{"page": 1, "text": "0.46"}], 1)
    assert unseen(covered_pdf(tmp_path / "plain.pdf", cover=False)) == ([], 1)


def test_the_warning_reaches_the_app(client, tmp_path):
    path = covered_pdf(tmp_path / "covered.pdf", cover=True)
    with open(path, "rb") as file:
        added = client.post("/api/documents", content=file.read(), headers=HEADERS)
    assert added.json()["unseen"] == [{"page": 1, "text": "0.46"}]
    listed = client.get("/api/status").json()["documents"]
    assert listed[0]["checked"] == 1


def test_an_unfinished_check_says_how_far_it_came(tmp_path):
    pdf = pdfium.PdfDocument.new()
    for _ in range(3):
        pdf.new_page(200, 200)
    out = io.BytesIO()
    pdf.save(out)
    path = tmp_path / "three.pdf"
    path.write_bytes(out.getvalue())
    assert unseen(str(path), seconds=-1) == ([], 0)
    assert unseen(str(path)) == ([], 3)


def test_the_limits_are_the_ones_the_page_promises():
    page = (main.ROOT / "web" / "index.html").read_text("utf-8")
    assert f"{library.MAX_PAGES} pages" in page
