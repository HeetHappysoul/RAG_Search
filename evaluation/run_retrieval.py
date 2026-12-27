"""Measure whether search finds the right text. Needs no API key.

Usage: python evaluation/run_retrieval.py
"""

import json
from datetime import date

import chromadb
from common import RESULTS, ROOT, is_hit, question_sets
from sentence_transformers import SentenceTransformer

import config
from backend import get_reranker
from chunking import semantic_chunks, window_chunks
from ingest import read_pdf, store_chunks
from retrieve import search

CUTOFFS = (1, 3, 5)
MINILM = "sentence-transformers/all-MiniLM-L6-v2"
BGE = "BAAI/bge-small-en-v1.5"
SETUPS = [
    # name, chunks, embedding model, search mode
    ("First version", "semantic", MINILM, "vector"),
    ("Keyword baseline", "window", BGE, "keyword"),
    ("Previous default: MiniLM hybrid", "window", MINILM, "hybrid"),
    ("BGE vector", "window", BGE, "vector"),
    ("BGE vector + re-ranker", "window", BGE, "rerank"),
]


def main() -> None:
    models = {name: SentenceTransformer(name) for name in (MINILM, BGE)}
    client = chromadb.EphemeralClient()
    rows = []
    for set_name, data in question_sets().items():
        text = read_pdf(str(ROOT / data["document"]))
        items = data["answerable"]
        chunks = {
            "semantic": semantic_chunks(text, models[MINILM]),
            "window": window_chunks(text, config.CHUNK_WORDS, config.CHUNK_OVERLAP),
        }
        for number, (setup, chunker, model_name, mode) in enumerate(SETUPS):
            model = models[model_name]
            collection = client.get_or_create_collection(f"eval_{set_name}_{number}")
            store_chunks(collection, model, chunks[chunker], "document")
            reranker = get_reranker() if mode == "rerank" else None
            for wording in ("question", "reworded"):
                hits = {k: [] for k in CUTOFFS}
                words = 0
                for item in items:
                    found = search(
                        collection, model, item[wording], 5, mode, reranker, model_name
                    )
                    words += sum(len(c.split()) for c in found)
                    for k in CUTOFFS:
                        if is_hit(found[:k], item["evidence"]):
                            hits[k].append(item["id"])
                row = {"set": set_name, "setup": setup, "wording": wording}
                row |= {f"hit@{k}": len(hits[k]) for k in CUTOFFS}
                row |= {"of": len(items), "words@5": round(words / len(items))}
                print("| " + " | ".join(str(v) for v in row.values()) + " |")
                found_ids = set(hits[5])
                row["missed@5"] = [i["id"] for i in items if i["id"] not in found_ids]
                rows.append(row)

    RESULTS.mkdir(exist_ok=True)
    report = {
        "date": date.today().isoformat(),
        "rerank_model": config.RERANK_MODEL,
        "rerank_pool": config.RERANK_POOL,
        "rows": rows,
    }
    (RESULTS / "retrieval.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
