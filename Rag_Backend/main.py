import os
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Thread

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import library
import separate
from backend import get_model, get_reranker
from generate import NOT_FOUND, generate_answer
from pages import split_by_page
from retrieve import get_context

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "evaluation" / "unseen" / "fictional_company_call.pdf"
SAMPLE_NAME = "Made-up hospital company, quarterly call.pdf"


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Load the models in the background, so the first question isn't slow."""
    Thread(target=lambda: (get_model(), get_reranker()), daemon=True).start()
    yield


app = FastAPI(title="RAG_Search", lifespan=lifespan)
# There is no login, so other websites must not reach it under another name.
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    # Browsers say when another website sent the request. Without this, any page open in
    # the same browser could add documents or use up the Gemini limit.
    if request.method not in ("GET", "HEAD") and request.headers.get(
        "sec-fetch-site", "same-origin"
    ) not in ("same-origin", "none"):
        return JSONResponse({"detail": "Use the app's own page."}, 403)
    response = await call_next(request)
    if not request.url.path.startswith("/docs"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


class Question(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    document: str


def saved_pdf(document: str) -> str:
    path = library.pdf_path(document)
    if not path:
        raise HTTPException(404, "That document isn't here any more.")
    return str(path)


def add(name: str, data: bytes) -> dict:
    try:
        return library.add(name, data)
    except library.Rejected as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/status")
def status():
    return {
        "documents": library.listing(),
        "answers": bool(os.getenv("GEMINI_API_KEY")),
    }


@app.post("/api/documents")
async def add_document(request: Request, name: str = "Untitled.pdf"):
    if request.headers.get("content-type") != "application/pdf":
        raise HTTPException(415, "Only PDF files work here.")
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > library.MAX_BYTES:
            raise HTTPException(413, "That file is over 20 MB. Try a smaller PDF.")
    return await run_in_threadpool(add, name, bytes(data))


@app.post("/api/sample")
def add_sample():
    return add(SAMPLE_NAME, SAMPLE.read_bytes())


@app.delete("/api/documents/{document}", status_code=204)
def remove_document(document: str):
    library.remove(document)


@app.get("/api/documents/{document}/pages/{number}.png")
def page_image(document: str, number: int):
    path = saved_pdf(document)
    try:
        image = separate.page_png(path, number)
    except (separate.TooSlow, separate.Unreadable) as e:
        raise HTTPException(500, "That page can't be drawn.") from e
    if not image:
        raise HTTPException(404, "That page doesn't exist.")
    return Response(image, media_type="image/png")


@app.post("/api/search")
def search(question: Question):
    """The passages closest to the question, and where each one is on its page."""
    path = saved_pdf(question.document)
    result = get_context(question.query, question.document)
    if result["status"] != "success":
        raise HTTPException(500, "The search failed. Try again.")
    places = [split_by_page(p["text"], p["pages"]) for p in result["passages"]]
    parts = [part for spot in places for part in spot]
    try:
        marks = iter(separate.marks(path, parts))
    except (separate.TooSlow, separate.Unreadable):
        marks = iter([[]] * len(parts))  # The passages are still useful without marks.
    return {
        "passages": [
            {
                "text": p["text"],
                "places": [{"page": n, "marks": next(marks)} for n, _ in spot],
            }
            for p, spot in zip(result["passages"], places, strict=True)
        ]
    }


@app.post("/api/ask")
def ask(question: Question):
    """Gemini's answer, written only from the passages that search finds."""
    saved_pdf(question.document)
    found = get_context(question.query, question.document)
    if found["status"] != "success":
        raise HTTPException(500, "The search failed. Try again.")
    result = generate_answer(found["context"], question.query)
    if result["status"] != "success":
        raise HTTPException(502, "Gemini didn't answer. Its free limit may be used up.")
    answer = (result["answer"] or "").strip()
    return {
        "answer": answer,
        "found": NOT_FOUND.rstrip(".").lower() not in answer.lower(),
    }


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
