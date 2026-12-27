"""Loads the models and the database once, the first time they are needed."""
from functools import wraps
from threading import RLock

import config

_lock = RLock()


def once(load):
    """Load on first use. A second thread waits for the first instead of loading too."""
    loaded = []

    @wraps(load)
    def get():
        with _lock:
            if not loaded:
                loaded.append(load())
            return loaded[0]

    get.cache_clear = loaded.clear
    return get


@once
def get_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(
        config.EMBEDDING_MODEL, revision=config.REVISIONS.get(config.EMBEDDING_MODEL)
    )


@once
def get_reranker():
    from sentence_transformers import CrossEncoder

    return CrossEncoder(
        config.RERANK_MODEL, revision=config.REVISIONS.get(config.RERANK_MODEL)
    )


@once
def get_client():
    import chromadb
    from chromadb.config import Settings

    return chromadb.PersistentClient(
        path=config.CHROMA_PATH, settings=Settings(anonymized_telemetry=False)
    )


def get_collection():
    """The one collection that both ingest and retrieve use."""
    return get_client().get_or_create_collection(name=config.COLLECTION_NAME)
