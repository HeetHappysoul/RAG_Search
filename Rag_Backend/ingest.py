from pathlib import Path

from pypdf import PdfReader

import config
from backend import get_collection, get_model
from chunking import window_chunks


def read_pdf(file_path: str) -> str:
    return "\n".join(page.extract_text() or "" for page in PdfReader(file_path).pages)


def store_chunks(collection, model, chunks: list[str], source: str) -> None:
    """Replace whatever was stored for this source, so re-uploading is safe."""
    collection.delete(where={"source": source})
    collection.add(
        ids=[f"{source}-{i}" for i in range(len(chunks))],
        documents=chunks,
        embeddings=model.encode(chunks).tolist(),
        metadatas=[{"source": source} for _ in chunks],
    )


def process_pdf(file_path: str):
    try:
        chunks = window_chunks(
            read_pdf(file_path), config.CHUNK_WORDS, config.CHUNK_OVERLAP
        )
        if not chunks:
            return {"status": "error", "message": "No readable text in this PDF."}
        store_chunks(get_collection(), get_model(), chunks, Path(file_path).name)
        return {"status": "success", "total_chunks": len(chunks)}
    except Exception as e:  # noqa: BLE001 - the API reports any failure as JSON
        return {"status": "error", "message": str(e)}
