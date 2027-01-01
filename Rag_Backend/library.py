"""The PDFs that have been added: checked, saved on this computer and listed."""
import hashlib
import json
import re
from pathlib import Path

import config
import separate
from backend import get_collection
from ingest import process_pdf

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 300


class Rejected(Exception):
    """The message is shown to the person who added the file."""


def _folder() -> Path:
    folder = Path(config.UPLOADS_PATH)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def pdf_path(document: str) -> Path | None:
    """The saved PDF, or None. Only ids this module creates are accepted."""
    if not re.fullmatch(r"[0-9a-f]{16}", document):
        return None
    path = _folder() / f"{document}.pdf"
    return path if path.exists() else None


def listing() -> list[dict]:
    records = [json.loads(p.read_text("utf-8")) for p in _folder().glob("*.json")]
    # A document indexed with another embedding model would never be found.
    records = [r for r in records if r["index"] == config.COLLECTION_NAME]
    return sorted(records, key=lambda r: r["name"].lower())


def add(name: str, data: bytes) -> dict:
    if len(data) > MAX_BYTES:
        raise Rejected("That file is over 20 MB. Try a smaller PDF.")
    if not data.startswith(b"%PDF-"):
        raise Rejected("That file isn't a PDF.")

    document = hashlib.sha256(data).hexdigest()[:16]
    path = _folder() / f"{document}.pdf"
    path.write_bytes(data)
    try:
        try:
            read = separate.read(str(path), MAX_PAGES)
        except separate.TooSlow as e:
            raise Rejected("That PDF took too long to read, so it was stopped.") from e
        except separate.Unreadable as e:
            raise Rejected(
                "That PDF can't be opened. It may be damaged, locked or too heavy."
            ) from e
        sizes = read["sizes"]
        if len(sizes) > MAX_PAGES:
            raise Rejected(f"That PDF has {len(sizes)} pages. The limit is 300.")
        result = process_pdf(str(path), document, read["pages"])
        if result["status"] != "success":
            if "No readable text" in result["message"]:
                raise Rejected(
                    "That PDF has no text to search. Scanned pages don't work yet."
                )
            raise Rejected("That PDF couldn't be read.")
    except Rejected:
        path.unlink(missing_ok=True)
        raise

    record = {
        "id": document,
        "name": Path(name.replace("\\", "/")).name[:120] or "Untitled.pdf",
        "sizes": sizes,
        "unseen": read["unseen"],
        "checked": read["checked"],
        "index": config.COLLECTION_NAME,
    }
    path.with_suffix(".json").write_text(json.dumps(record), encoding="utf-8")
    return record


def remove(document: str) -> None:
    path = pdf_path(document)
    if path:
        get_collection().delete(where={"source": document})
        path.with_suffix(".json").unlink(missing_ok=True)
        path.unlink()
