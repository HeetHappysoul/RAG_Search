import pytest
from fastapi.testclient import TestClient

import generate
import ingest
import main


@pytest.fixture
def client(fake_backend, monkeypatch):
    monkeypatch.setattr(
        ingest, "read_pdf", lambda path: "The order book stands at 35 crores. " * 30
    )
    return TestClient(main.app)


def test_ask_finds_what_upload_stored(client, monkeypatch):
    """Fails if upload and ask use different collection names, as they once did."""
    prompts = []
    monkeypatch.setattr(
        generate, "ask_gemini", lambda prompt: prompts.append(prompt) or "35 crores"
    )
    assert client.post("/upload", json={"file_path": "a.pdf"}).json() == {
        "status": "success",
        "total_chunks": 4,
    }
    reply = client.post("/ask", json={"query": "How big is the order book?"}).json()
    assert reply == {"status": "success", "answer": "35 crores"}
    assert "order book stands at 35 crores" in prompts[0]


def test_ask_before_upload_gives_a_clear_error(client):
    reply = client.post("/ask", json={"query": "anything"}).json()
    assert reply == {"status": "error", "message": "Upload a document first."}


def test_missing_key_gives_a_clear_error(client, monkeypatch):
    pytest.importorskip("google.genai")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    client.post("/upload", json={"file_path": "a.pdf"})
    reply = client.post("/ask", json={"query": "order book"}).json()
    assert reply["status"] == "error"
    assert "GEMINI_API_KEY is not set" in reply["message"]


def test_missing_file_is_reported(fake_backend):
    reply = TestClient(main.app).post("/upload", json={"file_path": "no.pdf"}).json()
    assert reply["status"] == "error"
