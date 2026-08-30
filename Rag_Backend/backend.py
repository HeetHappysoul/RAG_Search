from sentence_transformers import SentenceTransformer
import chromadb

# 1. Load the AI model once
model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

# 2. Create the database connection (saving it to a folder on your computer)
chroma_client = chromadb.PersistentClient(path="./chroma_db")