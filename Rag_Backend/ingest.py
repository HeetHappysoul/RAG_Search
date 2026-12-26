import json
from pathlib import Path

from pypdf import PdfReader

import config
from backend import get_collection, get_model
from chunking import window_chunks


def read_pages(file_path: str) -> list[str]:
    return [page.extract_text() or "" for page in PdfReader(file_path).pages]


def read_pdf(file_path: str) -> str:
    return "\n".join(read_pages(file_path))


def chunk_pages(pages: list[str], size: int, overlap: int) -> list[list[list[int]]]:
    """For each chunk, list the pages it covers as [page number, words on that page]."""
    page_of_word = [n for n, text in enumerate(pages, start=1) for _ in text.split()]
    spans = []
    last_start = max(1, len(page_of_word) - overlap)
    for start in range(0, last_start, size - overlap):
        window = page_of_word[start : start + size]
        if window:
            spans.append([[n, window.count(n)] for n in sorted(set(window))])
    return spans


def store_chunks(
    collection, model, chunks: list[str], source: str, spans: list | None = None
) -> None:
    """Replace whatever was stored for this source, so re-uploading is safe."""
    spans = spans or [[] for _ in chunks]
    collection.delete(where={"source": source})
    collection.add(
        ids=[f"{source}-{i}" for i in range(len(chunks))],
        documents=chunks,
        embeddings=model.encode(chunks).tolist(),
        metadatas=[{"source": source, "pages": json.dumps(s)} for s in spans],
    )


def process_pdf(file_path: str, source: str | None = None):
    try:
        size, overlap = config.CHUNK_WORDS, config.CHUNK_OVERLAP
        pages = read_pages(file_path)
        chunks = window_chunks("\n".join(pages), size, overlap)
        if not chunks:
            return {"status": "error", "message": "No readable text in this PDF."}
        store_chunks(
            get_collection(),
            get_model(),
            chunks,
            source or Path(file_path).name,
            chunk_pages(pages, size, overlap),
        )
        return {"status": "success", "total_chunks": len(chunks)}
    except Exception as e:  # noqa: BLE001 - the caller reports any failure as JSON
        return {"status": "error", "message": str(e)}
