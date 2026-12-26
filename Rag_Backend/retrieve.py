import json

import config
from backend import get_collection, get_model, get_reranker
from search import combine, keyword_rank

CANDIDATES = 50
MODES = ("vector", "keyword", "hybrid", "rerank")
# BGE models expect this in front of a question, but not in front of a passage.
BGE_PREFIX = "Represent this sentence for searching relevant passages: "


def embed_query(model, query: str, model_name: str) -> list[float]:
    prefix = BGE_PREFIX if "/bge-" in model_name else ""
    return model.encode(prefix + query).tolist()


def rerank(reranker, query: str, ids: list[str], texts: dict[str, str]) -> list[str]:
    """Read the question and each chunk together, and put the best match first."""
    scores = reranker.predict([(query, texts[i]) for i in ids])
    order = sorted(range(len(ids)), key=lambda n: -scores[n])
    return [ids[n] for n in order]


def find(
    collection,
    model,
    query: str,
    top_k: int,
    mode: str,
    reranker=None,
    model_name: str = config.EMBEDDING_MODEL,
    source: str | None = None,
) -> list[dict]:
    """Return the top_k chunks for a query, each with its text and metadata.

    Searches every stored document, or only `source` if it is given.
    """
    if mode not in MODES:
        raise ValueError(f"Unknown SEARCH_MODE: {mode}")

    only = {"where": {"source": source}} if source else {}
    stored = collection.get(**only)
    texts = dict(zip(stored["ids"], stored["documents"], strict=True))
    details = dict(zip(stored["ids"], stored["metadatas"], strict=True))
    if not texts:
        return []

    rankings = []
    if mode != "keyword":
        result = collection.query(
            query_embeddings=[embed_query(model, query, model_name)],
            n_results=min(CANDIDATES, len(texts)),
            **only,
        )
        rankings.append(result["ids"][0])
    if mode in ("keyword", "hybrid"):
        ids = list(texts)
        ranked = keyword_rank(query, list(texts.values()))[:CANDIDATES]
        rankings.append([ids[i] for i in ranked])

    found = combine(*rankings)
    if mode == "rerank":
        pool = found[: max(config.RERANK_POOL, top_k)]
        found = rerank(reranker or get_reranker(), query, pool, texts)
    return [{"text": texts[i], **details[i]} for i in found[:top_k]]


def search(*args, **kwargs) -> list[str]:
    """Like find, but returns only the text of each chunk."""
    return [chunk["text"] for chunk in find(*args, **kwargs)]


def get_context(query: str, source: str | None = None):
    try:
        chunks = find(
            get_collection(),
            get_model(),
            query,
            config.TOP_K,
            config.SEARCH_MODE,
            source=source,
        )
        if not chunks:
            return {"status": "error", "message": "Upload a document first."}
        return {
            "status": "success",
            "context": "\n\n".join(c["text"] for c in chunks),
            "passages": [
                {"text": c["text"], "pages": json.loads(c.get("pages") or "[]")}
                for c in chunks
            ],
        }
    except Exception as e:  # noqa: BLE001 - the caller reports any failure as JSON
        return {"status": "error", "message": str(e)}
