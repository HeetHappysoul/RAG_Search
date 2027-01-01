import io

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import generate
import library
import main

PDF = {"Content-Type": "application/pdf"}
QUESTION = "What is the average cost of borrowing?"


@pytest.fixture
def client(fake_backend, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    return TestClient(main.app)


@pytest.fixture
def sample(client):
    return client.post("/api/sample").json()


def blank_pdf(pages: int = 1) -> bytes:
    pdf = pdfium.PdfDocument.new()
    for _ in range(pages):
        pdf.new_page(200, 200)
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue()


def test_the_page_is_served(client):
    reply = client.get("/")
    assert "Ask a PDF a question" in reply.text
    assert "default-src 'self'" in reply.headers["content-security-policy"]


def test_ask_uses_what_was_added(client, sample, monkeypatch):
    """Fails if adding and asking use different collections, as they once did."""
    prompts = []
    monkeypatch.setattr(
        generate, "ask_gemini", lambda prompt: prompts.append(prompt) or "8.35%"
    )
    data = {"query": QUESTION, "document": sample["id"]}
    assert client.post("/api/ask", json=data).json() == {
        "answer": "8.35%",
        "found": True,
    }
    assert "Our average cost of borrowing is 8.35%" in prompts[0]


def test_search_works_without_a_key_and_shows_the_place(client, sample):
    assert client.get("/api/status").json()["answers"] is False
    data = {"query": QUESTION, "document": sample["id"]}
    passages = client.post("/api/search", json=data).json()["passages"]
    assert len(passages) == 5
    for passage in passages:
        for spot in passage["places"]:
            assert 1 <= spot["page"] <= 10
            assert spot["marks"]


def test_a_question_only_searches_the_chosen_document(client, sample, monkeypatch):
    monkeypatch.setattr(
        library, "process_pdf", lambda path, name, pages: {"status": "success"}
    )
    other = client.post("/api/documents?name=b.pdf", content=blank_pdf(), headers=PDF)
    data = {"query": QUESTION, "document": other.json()["id"]}
    assert client.post("/api/search", json=data).status_code == 500


def test_not_found_is_reported(client, sample, monkeypatch):
    monkeypatch.setattr(generate, "ask_gemini", lambda prompt: generate.NOT_FOUND)
    data = {"query": "Who won the cup?", "document": sample["id"]}
    assert client.post("/api/ask", json=data).json()["found"] is False


def test_a_gemini_error_is_not_shown_to_the_visitor(client, sample, monkeypatch):
    def fail(prompt):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(generate, "ask_gemini", fail)
    data = {"query": QUESTION, "document": sample["id"]}
    reply = client.post("/api/ask", json=data)
    assert reply.status_code == 502
    assert "secret detail" not in reply.text


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"hello", "isn't a PDF"),
        (b"%PDF-1.4 broken", "can't be opened"),
        (blank_pdf(), "no text to search"),
        (blank_pdf(301), "301 pages"),
    ],
)
def test_bad_files_are_refused_and_not_kept(client, tmp_path, data, message):
    reply = client.post("/api/documents?name=a.pdf", content=data, headers=PDF)
    assert reply.status_code == 422
    assert message in reply.json()["detail"]
    assert list(tmp_path.glob("uploads/*")) == []


def test_a_large_file_is_refused(client, monkeypatch):
    monkeypatch.setattr(library, "MAX_BYTES", 10)
    reply = client.post("/api/documents", content=b"%PDF-" + b"0" * 20, headers=PDF)
    assert reply.status_code == 413


def test_the_file_name_cannot_choose_a_folder(client):
    data = main.SAMPLE.read_bytes()
    name = "..%2F..%5Cevil.pdf"
    reply = client.post(f"/api/documents?name={name}", content=data, headers=PDF)
    assert reply.json()["name"] == "evil.pdf"


def test_page_images(client, sample):
    url = f"/api/documents/{sample['id']}/pages"
    image = Image.open(io.BytesIO(client.get(f"{url}/1.png").content))
    assert image.width / image.height == pytest.approx(595 / 842, abs=0.01)
    assert client.get(f"{url}/0.png").status_code == 404
    assert client.get(f"{url}/11.png").status_code == 404
    assert client.get("/api/documents/unknown/pages/1.png").status_code == 404


def test_removing_a_document_removes_its_file_and_text(client, sample, tmp_path):
    assert client.delete(f"/api/documents/{sample['id']}").status_code == 204
    assert client.get("/api/status").json()["documents"] == []
    assert list(tmp_path.glob("uploads/*")) == []
    data = {"query": QUESTION, "document": sample["id"]}
    assert client.post("/api/search", json=data).status_code == 404


def test_other_websites_cannot_use_it(client):
    assert (
        client.get("/api/status", headers={"Host": "evil.example"}).status_code == 400
    )


def test_another_website_cannot_use_the_app(client):
    other = {"Sec-Fetch-Site": "cross-site"}
    assert client.post("/api/sample", headers=other).status_code == 403
    assert client.get("/api/status", headers=other).status_code == 200
    own = {"Sec-Fetch-Site": "same-origin"}
    assert client.post("/api/sample", headers=own).status_code == 200
