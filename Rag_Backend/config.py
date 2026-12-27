"""All settings in one place. Each can be changed in .env without editing code."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent

CHROMA_PATH = os.getenv("CHROMA_PATH", str(BASE_DIR / "chroma_db"))
UPLOADS_PATH = os.getenv("UPLOADS_PATH", str(BASE_DIR / "uploads"))
EMBEDDING_MODEL = os.getenv(
    "EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5"
)
# The exact version of each model. A new upload under the same name could change every
# result, or worse. Another model from .env has no pin, so its latest version is used.
REVISIONS = {
    "BAAI/bge-small-en-v1.5": "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
    "cross-encoder/ms-marco-MiniLM-L6-v2": "233902d25c440f23af6f7d6e94d2946bac0bee0a",
}
# Ingest and retrieve must use the same name, so it is defined only here. It includes
# the model because vectors from two models can't be compared.
COLLECTION_NAME = "rag_" + EMBEDDING_MODEL.replace("/", "-")
RERANK_MODEL = os.getenv("RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L6-v2")
RERANK_POOL = 20  # How many chunks vector search hands to the re-ranker.
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
SEARCH_MODE = os.getenv("SEARCH_MODE", "rerank")
TOP_K = int(os.getenv("TOP_K", "5"))
CHUNK_WORDS = 80
CHUNK_OVERLAP = 20
