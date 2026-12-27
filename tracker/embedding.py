"""The two small models that run on this computer, pinned to exact versions."""

from functools import cache

# A new upload under the same name could change every result, so the version is fixed.
EMBEDDING = ("BAAI/bge-small-en-v1.5", "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a")
RERANKER = (
    "cross-encoder/ms-marco-MiniLM-L6-v2",
    "233902d25c440f23af6f7d6e94d2946bac0bee0a",
)


@cache
def embedder():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(EMBEDDING[0], revision=EMBEDDING[1])


@cache
def reranker():
    from sentence_transformers import CrossEncoder

    return CrossEncoder(RERANKER[0], revision=RERANKER[1])
