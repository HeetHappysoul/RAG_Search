"""All settings in one place. Each can be changed in .env without editing code."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent

# Ingest and retrieve must use the same name, so it is defined only here.
COLLECTION_NAME = "my_first_rag"
CHROMA_PATH = os.getenv("CHROMA_PATH", str(BASE_DIR / "chroma_db"))
EMBEDDING_MODEL = os.getenv(
    "EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"
)
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
SEARCH_MODE = os.getenv("SEARCH_MODE", "hybrid")
TOP_K = int(os.getenv("TOP_K", "5"))
CHUNK_WORDS = 80
CHUNK_OVERLAP = 20
