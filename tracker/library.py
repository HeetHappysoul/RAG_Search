"""Turns PDFs into passages and stores them."""

import hashlib
import json
import re
from pathlib import Path

from tracker.models import Turn
from tracker.store import Document, Passage, Store
from tracker.transcript import read_pages, read_turns

SIZE, OVERLAP = 120, 30


def windows(text: str, size: int = SIZE, overlap: int = OVERLAP) -> list[str]:
    words = text.split()
    last = max(1, len(words) - overlap)
    return [" ".join(words[i : i + size]) for i in range(0, last, size - overlap)]


def call_passages(document: str, turns: list[Turn]) -> list[Passage]:
    """Never mixes two speakers, so a passage always has one person to name."""
    parts = [(t, w) for t in turns for w in windows(t.text) if len(w.split()) > 5]
    return [
        Passage(
            document=document, n=n, page=t.page, speaker=t.speaker, role=t.role, body=w
        )
        for n, (t, w) in enumerate(parts, start=1)
    ]


def results_passages(document: str, pages: list[str]) -> list[Passage]:
    """Results are tables and slides, so keep the lines and stay on one page."""
    found = []
    for number, page in enumerate(pages, start=1):
        text = re.sub(r"[ \t]+", " ", page)
        lines = [x.strip() for x in text.splitlines() if x.strip()]
        block: list[str] = []
        for line in [*lines, None]:
            size = sum(len(x.split()) for x in block)
            if block and (line is None or size + len(line.split()) > SIZE):
                if size > 5:
                    found.append((number, "\n".join(block)))
                block = block[-2:] if line else []  # Keep the row labels nearby.
            if line:
                block.append(line)
    return [
        Passage(document=document, n=n, page=page, body=body)
        for n, (page, body) in enumerate(found, start=1)
    ]


def read_list(listing: Path, folder: Path) -> list[tuple[Document, Path]]:
    """Every filing in the list, and where its PDF is kept on this computer."""
    listed = json.loads(listing.read_text("utf-8"))
    return [
        (
            Document(
                id=f"{c['slug']}/{d['id']}",
                company=c["slug"],
                name=c["company"],
                sector=c.get("sector", ""),
                kind=d["kind"],
                period=d["period"],
                said_on=d["date"],
                url=d.get("url", ""),
                sha256=d.get("sha256", ""),
            ),
            folder / c["slug"] / f"{d['id']}.pdf",
        )
        for c in listed
        for d in c["documents"]
    ]


class WrongFile(ValueError):
    pass


def check_file(document: Document, path: Path) -> None:
    """The quotes link to page numbers, so it has to be the very file in the list."""
    if not path.exists():
        raise WrongFile(f"{path} is missing. Download it from {document.url}")
    found = hashlib.sha256(path.read_bytes()).hexdigest()
    if document.sha256 and found != document.sha256:
        raise WrongFile(
            f"{path} isn't the file in the list. Get it from {document.url}"
        )


def load(store: Store, model, document: Document, path: Path) -> int:
    check_file(document, path)
    pages = read_pages(str(path))
    if document.kind == "call":
        passages = call_passages(document.id, read_turns(pages))
    else:
        passages = results_passages(document.id, pages)
    if not passages:
        raise ValueError(f"No readable text in {path}")
    vectors = model.encode([p.body for p in passages], normalize_embeddings=True)
    store.save(document, passages, vectors)
    return len(passages)
