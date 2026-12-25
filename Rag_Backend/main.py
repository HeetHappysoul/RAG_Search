from fastapi import FastAPI
from pydantic import BaseModel

from generate import generate_answer
from ingest import process_pdf
from retrieve import get_context

app = FastAPI(title="RAG_Search")


# --- THE BOUNCERS (Pydantic Models) ---
class UploadRequest(BaseModel):
    file_path: str


class QuestionRequest(BaseModel):
    query: str


# --- DOOR 1: THE UPLOAD ENDPOINT ---
@app.post("/upload")
def upload_document(request: UploadRequest):
    return process_pdf(file_path=request.file_path)


# --- DOOR 2: THE ASK ENDPOINT (The Manager) ---
@app.post("/ask")
def ask_question(request: QuestionRequest):
    search_result = get_context(request.query)
    if search_result["status"] == "error":
        return search_result  # Send the error back to the user
    return generate_answer(
        context=search_result["context"], user_query=request.query
    )
