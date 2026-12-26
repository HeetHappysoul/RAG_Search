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


def rerank(reranker, query: str, chunks: list[str]) -> list[str]:
    """Read the question and each chunk together, and put the best match first."""
    scores = reranker.predict([(query, chunk) for chunk in chunks])
    order = sorted(range(len(chunks)), key=lambda i: -scores[i])
    return [chunks[i] for i in order]


def search(
    collection,
    model,
    query: str,
    top_k: int,
    mode: str,
    reranker=None,
    model_name: str = config.EMBEDDING_MODEL,
) -> list[str]:
    """Return the top_k chunks for a query using one of MODES."""
    if mode not in MODES:
        raise ValueError(f"Unknown SEARCH_MODE: {mode}")

    stored = collection.get()
    texts = dict(zip(stored["ids"], stored["documents"], strict=True))
    if not texts:
        return []

    rankings = []
    if mode != "keyword":
        result = collection.query(
            query_embeddings=[embed_query(model, query, model_name)],
            n_results=min(CANDIDATES, len(texts)),
        )
        rankings.append(result["ids"][0])
    if mode in ("keyword", "hybrid"):
        ids = list(texts)
        ranked = keyword_rank(query, list(texts.values()))[:CANDIDATES]
        rankings.append([ids[i] for i in ranked])

    found = [texts[i] for i in combine(*rankings)]
    if mode == "rerank":
        pool = found[: max(config.RERANK_POOL, top_k)]
        found = rerank(reranker or get_reranker(), query, pool)
    return found[:top_k]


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
