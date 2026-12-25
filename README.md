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
    Q --> K[Keyword search, BM25]
    DB --> V
    DB --> K
    V --> F[Combine rankings]
    K --> F
    F --> G[Top 5 chunks + question] --> L[Gemini] --> A[Answer]
```

| File in `Rag_Backend/` | Job |
|---|---|
| `main.py` | The two endpoints: `/upload` and `/ask` |
| `ingest.py`, `chunking.py` | Read the PDF, split it and store it |
| `retrieve.py`, `search.py` | Vector, keyword and hybrid search |
| `generate.py` | Builds the prompt. `ask_gemini` is the only function that calls Gemini |
| `config.py` | Model names, search mode and chunk settings |

## Search results

Run on 25 December 2026 with `python evaluation/run_retrieval.py`, on 20 questions about one 18-page transcript. A question counts as found only if all its evidence is in the top 5 chunks.

Each question was asked twice: once in words close to the document's, and once **reworded**, to test meaning instead of matching words.

| Setup | Original wording | Reworded |
|---|---|---|
| Earlier version: semantic chunks + vector search | 9/20 | 4/20 |
| Baseline: 80-word chunks + keyword search | **16/20** | 2/20 |
| 80-word chunks + vector search | 9/20 | **7/20** |
| **Current default: 80-word chunks + hybrid search** | 14/20 | 6/20 |

What this shows:

- Simple keyword search beats the embedding model when the question uses the document's words, but nearly fails when it is reworded.
- Hybrid is not the best in either column. It is the default because it has the best total (20 of 40) and no severe weak spot.
- Reworded questions are still a real weakness.
- The new chunks send more text to Gemini, about 400 words against 96, so part of the gain comes from more context.

Full numbers, including top 1 and top 3, are in [evaluation/results/retrieval.json](evaluation/results/retrieval.json).

**Answer accuracy: not run yet.** `evaluation/run_answers.py` checks that the expected numbers appear, and that 4 questions the document can't answer get "I do not know". An earlier version scored 3 out of 5 in a small test, described in [eval.md](legacy_streamlit_app/eval.md). That test hasn't been repeated.

## Setup

You need Git and Python 3.14. The first run downloads the embedding model (about 90 MB). In PowerShell:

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
| Hybrid search | Keywords find exact terms, and vectors help with rewording | Slightly worse than keywords alone on exact wording |
| One shared collection name in `config.py` | Upload and search once used different names, so every question failed. A test now covers this | None |
| Model name in `.env` | An earlier hard-coded model was retired by Google | A new model still needs re-testing |
| Number checks instead of an AI judge | Easy to repeat, and the AI doesn't mark its own work | Answers without numbers need a person to read them |

## Known limits

- One document and 20 questions is a small test. I also chose the settings using these questions, so expect lower scores on new documents.
- Text PDFs only. Scanned pages and tables are not handled.
- `/upload` reads a file path on the machine running the service, and there is no login. Run it on your own computer only.
- Keyword search reads every stored chunk for each question, which is fine for a few documents but not thousands.
- On Gemini's free tier, Google may use your content to improve its products. Don't use private documents.

## History

`legacy_streamlit_app/` holds the first three versions: a basic pipeline, a Streamlit app and a first evaluation. It is kept as a record and is not maintained.

I wrote those versions and the first FastAPI backend. Claude helped with this version's fixes, tests, evaluation and README.
