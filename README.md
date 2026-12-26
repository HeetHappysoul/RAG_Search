# RAG_Search

Ask questions about a PDF and get answers based only on its text. Built for long financial documents such as earnings-call transcripts, where one exact number matters.

It is a small FastAPI service written without LangChain or another RAG framework, so each step can be read, tested and measured.

**Status: working prototype.** Upload and search are tested with the real database. The final answer step needs your own Gemini key, and its accuracy has **not been measured yet** in this version.

## Demo

> **Demo not recorded yet.** A short recording will go here once the answer step has been run with a key.

## Why I built it

RAG demos often look right, but it is hard to tell whether a wrong answer came from bad search or a bad AI reply. This project measures search on its own, so I can see which part fails.

## How it works

```mermaid
flowchart LR
    P[PDF] --> T[Extract text] --> C[80-word chunks, 20-word overlap]
    C --> E[Embeddings] --> DB[(ChromaDB)]
    Q[Question] --> V[Vector search]
    DB --> V
    V --> R[Re-ranker reads the question with each of 20 chunks]
    R --> G[Best 5 chunks + question] --> L[Gemini] --> A[Answer]
```

| File in `Rag_Backend/` | Job |
|---|---|
| `main.py` | The two endpoints: `/upload` and `/ask` |
| `ingest.py`, `chunking.py` | Read the PDF, split it and store it |
| `retrieve.py`, `search.py` | Vector search with re-ranking, plus keyword and hybrid search |
| `generate.py` | Builds the prompt. `ask_gemini` is the only function that calls Gemini |
| `config.py` | Model names, search mode and chunk settings |

## Search results

A question counts as found only if all its evidence is in the top 5 chunks. Each one is asked twice: in words close to the document's, and **reworded** the way someone who hasn't read it would ask.

**Unseen questions.** I chose the search method on 20 practice questions and locked it (tag `search-freeze-1`). Then I ran it once on 50 new questions, written by separate AI agents that never saw the code: 25 about the same transcript, and 25 about a new, made-up company's call.

| Search | Original wording | Reworded | Both |
|---|---|---|---|
| First version: semantic chunks + vector | 23/50 | 22/50 | 45/100 |
| Baseline: keyword search only | **50/50** | 24/50 | 74/100 |
| Previous default: MiniLM hybrid | 45/50 | 32/50 | 77/100 |
| BGE vector search, no re-ranker | 41/50 | 38/50 | 79/100 |
| **Current default: BGE vector + re-ranker** | 45/50 | **43/50** | **88/100** |

What this shows:

- Reworded questions were the main weakness. The right chunk was usually found but ranked 10th to 50th. A second model that reads the question and chunk together now moves it up.
- **Plain keyword search is still better when the question uses the document's own words.** It found all 50, and the current default missed 5.
- The new document wasn't harder: 44 of 50, against 44 of 50 on the old one.

**Practice questions.** These 20 were used to choose the method, so they don't prove anything on their own. They are also harder:

| Search | Original wording | Reworded |
|---|---|---|
| Baseline: keyword search only | **16/20** | 2/20 |
| Previous default: MiniLM hybrid | 14/20 | 6/20 |
| **Current default: BGE vector + re-ranker** | 15/20 | **12/20** |

All setups except the first version send Gemini the same amount of text, about 400 words. Every score, including top 1, top 3 and which questions were missed, is in [evaluation/results/retrieval.json](evaluation/results/retrieval.json).

**Answer accuracy: not run yet.** `evaluation/run_answers.py` checks that the expected numbers appear, and that 4 questions the document can't answer get "I do not know". An earlier version scored 3 out of 5 in a small test, described in [eval.md](legacy_streamlit_app/eval.md). That test hasn't been repeated.

## Setup

You need Git and Python 3.14. The first run downloads two small models (about 220 MB). In PowerShell:

```powershell
git clone https://github.com/HeetHappysoul/RAG_Search.git
cd RAG_Search
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
```

Create a key in [Google AI Studio](https://aistudio.google.com/apikey) and put it in `.env`. Then start the service:

```powershell
.venv\Scripts\python -m uvicorn main:app --app-dir Rag_Backend
```

Open http://127.0.0.1:8000/docs. Send `/upload` this path, then ask a question with `/ask`:

```json
{"file_path": "legacy_streamlit_app/Afcons_Concall_Q1FY2026.pdf"}
```

Run the checks, which need no key:

```powershell
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ruff check .
.venv\Scripts\python evaluation/run_retrieval.py
```

## Key decisions

| Decision | Why | Trade-off |
|---|---|---|
| Overlapping word windows instead of semantic chunks | The similarity method left most sentences alone, so chunks averaged 14 words and lost their context | Sends more text to Gemini |
| Re-rank 20 vector results and keep 5 | Fixes most reworded questions | Slower, and worse than keywords alone on exact wording |
| The small re-ranker | A larger one scored about the same in practice and was far too slow on my laptop | None seen |
| A separate collection for each embedding model | Vectors from two models can't be compared, and mixing them would give wrong results with no error | Changing the model means uploading again |
| One shared collection name in `config.py` | Upload and search once used different names, so every question failed. A test now covers this | None |
| Model name in `.env` | An earlier hard-coded model was retired by Google | A new model still needs re-testing |
| Number checks instead of an AI judge | Easy to repeat, and the AI doesn't mark its own work | Answers without numbers need a person to read them |

## Known limits

- The unseen test is still small: 50 questions on two transcripts. One is made up, and AI wrote both the document and the questions, so real documents may be harder.
- Text PDFs only. Scanned pages and tables are not handled.
- `/upload` reads a file path on the machine running the service, and there is no login. Run it on your own computer only.
- Search reads every stored chunk for each question, which is fine for a few documents but not thousands.
- On Gemini's free tier, Google may use your content to improve its products. Don't use private documents.

## History

`legacy_streamlit_app/` holds the first three versions: a basic pipeline, a Streamlit app and a first evaluation. It is kept as a record and is not maintained.

I wrote those versions and the first FastAPI backend. Claude helped with this version's fixes, tests, evaluation and README.
