from fastapi import FastAPI
from pydantic import BaseModel

# Import our worker functions!
from ingest import process_pdf
from retrieve import get_context
from generate import generate_answer

app = FastAPI()

# --- THE BOUNCERS (Pydantic Models) ---
class UploadRequest(BaseModel):
    file_path: str

class QuestionRequest(BaseModel):
    query: str

# --- DOOR 1: THE UPLOAD ENDPOINT ---
@app.post("/upload")
def upload_document(request: UploadRequest):
    # Call the ingest worker
    result = process_pdf(file_path=request.file_path)
    return result

# --- DOOR 2: THE ASK ENDPOINT (The Manager) ---
@app.post("/ask")
def ask_question(request: QuestionRequest):
    
    # 1. Call your get_context function using request.query
    # search_result = ???
    search_result = get_context(request.query)
    
    if search_result["status"] == "error":
        return search_result # Send the error back to the user
        
    found_context = search_result["context"]
    
    # 2. Call your generate_answer function passing found_context and request.query
    # llm_result = ???
    llm_result = generate_answer(context = found_context,user_query = request.query)
    
    return llm_result
