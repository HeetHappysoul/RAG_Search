import config
from backend import get_collection, get_model
from search import combine, keyword_rank

CANDIDATES = 50


def search(collection, model, query: str, top_k: int, mode: str) -> list[str]:
    """Return the top_k chunks for a query using vector, keyword or hybrid search."""
    if mode not in ("vector", "keyword", "hybrid"):
        raise ValueError(f"Unknown SEARCH_MODE: {mode}")

    stored = collection.get()
    texts = dict(zip(stored["ids"], stored["documents"], strict=True))
    if not texts:
        return []

    rankings = []
    if mode in ("vector", "hybrid"):
        result = collection.query(
            query_embeddings=[model.encode(query).tolist()],
            n_results=min(CANDIDATES, len(texts)),
        )
        rankings.append(result["ids"][0])
    if mode in ("keyword", "hybrid"):
        ids = list(texts)
        ranked = keyword_rank(query, list(texts.values()))[:CANDIDATES]
        rankings.append([ids[i] for i in ranked])

    return [texts[i] for i in combine(*rankings)[:top_k]]


def get_context(query: str):
    try:
        chunks = search(
            get_collection(), get_model(), query, config.TOP_K, config.SEARCH_MODE
        )
        if not chunks:
            return {"status": "error", "message": "Upload a document first."}
        return {"status": "success", "context": "\n\n".join(chunks)}
    except Exception as e:  # noqa: BLE001 - the API reports any failure as JSON
        return {"status": "error", "message": str(e)}
