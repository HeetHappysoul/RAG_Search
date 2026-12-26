"""Loads the embedding model and the database once, the first time they are needed."""
from functools import lru_cache

import config


@lru_cache(maxsize=1)
def get_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(config.EMBEDDING_MODEL)


@lru_cache(maxsize=1)
def get_reranker():
    from sentence_transformers import CrossEncoder

    return CrossEncoder(config.RERANK_MODEL)


@lru_cache(maxsize=1)
def get_client():
    import chromadb
    from chromadb.config import Settings

    return chromadb.PersistentClient(
        path=config.CHROMA_PATH, settings=Settings(anonymized_telemetry=False)
    )


def get_collection():
    """The one collection that both ingest and retrieve use."""
    return get_client().get_or_create_collection(name=config.COLLECTION_NAME)
