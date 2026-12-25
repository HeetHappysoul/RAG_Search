"""Measure whether search finds the right text. Needs no API key.

Usage: python evaluation/run_retrieval.py
"""
import json
from datetime import date

import chromadb
from common import DOCUMENT, QUESTIONS, RESULTS, is_hit

import config
from backend import get_model
from chunking import semantic_chunks, window_chunks
from ingest import read_pdf, store_chunks
from retrieve import search

CUTOFFS = (1, 3, 5)


def main() -> None:
    text = read_pdf(str(DOCUMENT))
    model = get_model()
    client = chromadb.EphemeralClient()
    chunkers = {
        "semantic": semantic_chunks(text, model),
        "window": window_chunks(text, config.CHUNK_WORDS, config.CHUNK_OVERLAP),
    }
    rows = []
    for chunker, chunks in chunkers.items():
        collection = client.get_or_create_collection(f"eval_{chunker}")
        store_chunks(collection, model, chunks, DOCUMENT.name)
        for mode in ("keyword", "vector", "hybrid"):
            for wording in ("question", "reworded"):
                hits = dict.fromkeys(CUTOFFS, 0)
                words = 0
                for item in QUESTIONS["answerable"]:
                    found = search(collection, model, item[wording], 5, mode)
                    words += sum(len(c.split()) for c in found)
                    for k in CUTOFFS:
                        hits[k] += is_hit(found[:k], item["evidence"])
                row = {"chunks": chunker, "search": mode, "wording": wording}
                row |= {f"hit@{k}": hits[k] for k in CUTOFFS}
                row["words@5"] = round(words / len(QUESTIONS["answerable"]))
                rows.append(row)

    total = len(QUESTIONS["answerable"])
    print(f"Questions found out of {total}")
    print("| Chunks | Search | Wording | Hit@1 | Hit@3 | Hit@5 | Words sent at 5 |")
    print("|---|---|---|---|---|---|---|")
    for row in rows:
        print("| " + " | ".join(str(v) for v in row.values()) + " |")
    RESULTS.mkdir(exist_ok=True)
    report = {
        "date": date.today().isoformat(),
        "questions": total,
        "embedding_model": config.EMBEDDING_MODEL,
        "chunk_counts": {name: len(chunks) for name, chunks in chunkers.items()},
        "rows": rows,
    }
    (RESULTS / "retrieval.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
