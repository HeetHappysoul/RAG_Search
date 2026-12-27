"""Stand-ins for the database and the embedding model, so tests need neither."""

import numpy as np
import pytest

import backend
import config
from search import tokenize


class FakeModel:
    """Turns text into a normalized count of hashed words."""

    def encode(self, texts):
        if isinstance(texts, str):
            return self._one(texts)
        return np.array([self._one(t) for t in texts])

    def _one(self, text):
        vector = np.zeros(256)
        for word in tokenize(text):
            vector[sum(map(ord, word)) % 256] += 1
        return vector / (np.linalg.norm(vector) or 1)


class FakeReranker:
    """Prefers the chunk with the most words from the question."""

    def __init__(self):
        self.seen = []

    def predict(self, pairs):
        self.seen = [chunk for _, chunk in pairs]
        return [len(set(q.split()) & set(c.split())) for q, c in pairs]


class FakeCollection:
    def __init__(self):
        self.rows = {}

    def add(self, ids, documents, embeddings, metadatas):
        for i, doc, vector, meta in zip(
            ids, documents, embeddings, metadatas, strict=True
        ):
            self.rows.setdefault(i, (doc, vector, meta))

    def delete(self, where):
        self.rows = {
            i: r for i, r in self.rows.items() if r[2]["source"] != where["source"]
        }

    def _matching(self, where):
        return {
            i: r
            for i, r in self.rows.items()
            if not where or r[2]["source"] == where["source"]
        }

    def get(self, where=None):
        rows = self._matching(where)
        return {
            "ids": list(rows),
            "documents": [r[0] for r in rows.values()],
            "metadatas": [r[2] for r in rows.values()],
        }

    def query(self, query_embeddings, n_results, where=None):
        rows = self._matching(where)
        ranked = sorted(rows, key=lambda i: -np.dot(rows[i][1], query_embeddings[0]))
        return {"ids": [ranked[:n_results]]}


class FakeClient:
    """Like Chroma, names are case-sensitive and a missing name is an error."""

    def __init__(self):
        self.collections = {}

    def get_or_create_collection(self, name):
        return self.collections.setdefault(name, FakeCollection())

    def get_collection(self, name):
        if name not in self.collections:
            raise ValueError(f"Collection [{name}] does not exist")
        return self.collections[name]


@pytest.fixture
def model():
    return FakeModel()


@pytest.fixture
def fake_backend(monkeypatch, model, tmp_path):
    monkeypatch.setattr(config, "UPLOADS_PATH", str(tmp_path / "uploads"))
    client = FakeClient()
    for cached in (backend.get_client, backend.get_model):
        cached.cache_clear()
    monkeypatch.setattr(backend, "get_client", lambda: client)
    monkeypatch.setattr("ingest.get_model", lambda: model)
    monkeypatch.setattr("retrieve.get_model", lambda: model)
    monkeypatch.setattr("retrieve.get_reranker", FakeReranker)
    return client
