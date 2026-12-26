import sys
import types

import pytest
from conftest import FakeReranker

import config
import generate
from chunking import semantic_chunks, window_chunks
from ingest import store_chunks
from retrieve import BGE_PREFIX, embed_query, search
from search import combine, keyword_rank

DOCS = ["net debt is low", "order book is large", "rail project is delayed"]


def test_window_chunks_overlap_and_keep_every_word():
    words = [str(i) for i in range(200)]
    chunks = window_chunks(" ".join(words), size=80, overlap=20)
    assert chunks[0].split()[-20:] == chunks[1].split()[:20]
    assert {w for c in chunks for w in c.split()} == set(words)


def test_window_chunks_edge_cases():
    assert window_chunks("") == []
    assert window_chunks("one two") == ["one two"]
    with pytest.raises(ValueError):
        window_chunks("text", size=10, overlap=10)


def test_semantic_chunks_join_similar_and_keep_the_last_sentence(model):
    assert semantic_chunks("debt is low.debt is low.rail delayed", model) == [
        "debt is low.debt is low",
        "rail delayed",
    ]


def test_keyword_rank_puts_the_matching_document_first():
    assert keyword_rank("order book", DOCS)[0] == 1
    assert keyword_rank("anything", []) == []


def test_combine_rewards_items_ranked_well_in_both_lists():
    assert combine(["a", "b", "c"], ["b", "c", "a"])[0] == "b"
    assert combine(["x", "y"]) == ["x", "y"]


@pytest.mark.parametrize("mode", ["vector", "keyword", "hybrid"])
def test_search_modes(fake_backend, model, mode):
    collection = fake_backend.get_or_create_collection("docs")
    store_chunks(collection, model, DOCS, "a.pdf")
    assert search(collection, model, "rail project", 1, mode) == [DOCS[2]]


def test_rerank_reorders_what_vector_search_found(fake_backend, model):
    collection = fake_backend.get_or_create_collection("docs")
    store_chunks(collection, model, DOCS, "a.pdf")
    reranker = FakeReranker()
    found = search(collection, model, "order book is large", 2, "rerank", reranker)
    assert found[0] == DOCS[1]
    assert len(found) == 2
    assert sorted(reranker.seen) == sorted(DOCS)


def test_rerank_only_reads_the_pool(fake_backend, model, monkeypatch):
    monkeypatch.setattr(config, "RERANK_POOL", 2)
    collection = fake_backend.get_or_create_collection("docs")
    store_chunks(collection, model, DOCS, "a.pdf")
    reranker = FakeReranker()
    search(collection, model, "rail project", 1, "rerank", reranker)
    assert len(reranker.seen) == 2


def test_only_bge_questions_get_the_prefix(model):
    plain = model.encode("net debt").tolist()
    assert embed_query(model, "net debt", "sentence-transformers/x") == plain
    prefixed = model.encode(BGE_PREFIX + "net debt").tolist()
    assert embed_query(model, "net debt", "BAAI/bge-small-en-v1.5") == prefixed


def test_each_embedding_model_has_its_own_collection():
    """Two models can have equal vector sizes, so mixing them would fail silently."""
    assert config.EMBEDDING_MODEL.replace("/", "-") in config.COLLECTION_NAME


def test_unknown_search_mode_is_rejected(fake_backend, model):
    with pytest.raises(ValueError, match="SEARCH_MODE"):
        search(fake_backend.get_or_create_collection("d"), model, "q", 1, "magic")


def test_reupload_replaces_and_second_file_is_kept(fake_backend, model):
    collection = fake_backend.get_or_create_collection("docs")
    store_chunks(collection, model, ["old one", "old two"], "a.pdf")
    store_chunks(collection, model, ["other file"], "b.pdf")
    store_chunks(collection, model, ["new"], "a.pdf")
    assert sorted(collection.get()["documents"]) == ["new", "other file"]


def test_gemini_call_uses_the_configured_model_and_output_text(monkeypatch):
    calls = []

    class Client:
        def __init__(self, api_key):
            self.interactions = self

        def create(self, **kwargs):
            calls.append(kwargs)
            return types.SimpleNamespace(output_text="answer")

    fake = types.ModuleType("google.genai")
    fake.Client = Client
    google = types.ModuleType("google")
    google.genai = fake
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", fake)
    monkeypatch.setenv("GEMINI_API_KEY", "test-value")
    monkeypatch.setattr(config, "GEMINI_MODEL", "some-model")
    assert generate.ask_gemini("hello") == "answer"
    assert calls == [{"model": "some-model", "input": "hello", "store": False}]


def test_real_chroma_round_trip(model):
    """Runs only where ChromaDB is installed."""
    chromadb = pytest.importorskip("chromadb", exc_type=ImportError)
    collection = chromadb.EphemeralClient().get_or_create_collection("round_trip")
    store_chunks(collection, model, DOCS, "a.pdf")
    assert search(collection, model, "rail project", 1, "hybrid") == [DOCS[2]]
