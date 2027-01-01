# Promise checker (RAG_Search)

On earnings calls, managers of listed companies give targets such as "20% to 25% growth this year". A few quarters later, hardly anyone goes back to check. This project reads the calls, finds each promise with a number, looks up what the company reported later, and shows both quotes side by side.

**[See the results](https://heethappysoul.github.io/RAG_Search/)**

![The results page: a list of promises, and Afcons Infrastructure's growth target next to what it reported](docs/promises.jpg)

**Status: working prototype, tested on 20 Indian companies for the year to March 2026.** A program writes the results, so read the two quotes before you rely on one. It is not investment advice.

## Test results

Two blind tests. Each time I locked the code with a tag first, then ran it on companies it had never seen, against an answer key written by separate AI agents that never saw the code.

**Second blind test: 10 companies, 62 promises** (code locked as `promises-freeze-2`)

| System | Promises found | Found, with the right verdict | Extra promises | Wrongly called "missed" |
|---|---|---|---|---|
| Keyword rules, no AI | 2 of 62 | 2 of 62 | 47 | 12 |
| Earlier version: search one PDF, then ask | 18 of 62 | 14 of 62 | 15 | 2 |
| **This version** | **38 of 62** | **29 of 62** | 12 | **1** |

**First blind test: 7 companies, 46 promises** (code locked as `promises-freeze-1`)

| System | Promises found | Found, with the right verdict | Extra promises | Wrongly called "missed" |
|---|---|---|---|---|
| Keyword rules, no AI | 10 of 46 | 7 of 46 | 49 | 21 |
| Earlier version: search one PDF, then ask | 24 of 46 | 22 of 46 | 13 | 4 |
| **That version** | **33 of 46** | **28 of 46** | 7 | **0** |

What this shows:

- **It gets about half of the promises right, and the second set was harder:** 47% right against 61%. The earlier version fell from 48% to 23%.
- **It wrongly called one promise "missed".** UltraTech's manager promised 10% volume growth and gave the base, 135.8 million tonnes. On that base growth was 13.6%. The company later restated the base and printed 8.6%, and the checker used the printed number. The key marks this entry as debatable, but it counts as a mistake.
- **It called one real miss "kept".** KEC's results show two debt totals. The checker took the smaller one, and the promise fits the larger one.
- **It leaves most real misses undecided or doesn't find them.** It caught 4 of 15, and the earlier version caught 6. Being careful has a price.
- **Debt is its weakest number:** it found 2 of 8 debt promises. New beds and stores, the weak spot of the first test, went from none of 8 found to 13 of 15.
- It costs more: about 15 AI requests per company, and 2.7 times the tokens of the earlier version.

The two tables above won't change. Any later fix is scored as "not blind".

<details>
<summary>What changed after the second test (this score is not blind)</summary>

I looked at the 11 real misses it didn't catch. The most common cause was that the promise was never found. A short answer such as "around 5,000 crores" doesn't say what it is about, so it was left out of the second reading. Now such answers are read together with the two turns before them.

| Same 10 companies | Blind | After the fix, not blind |
|---|---|---|
| Promises found | 38 of 62 | 42 of 62 |
| Found, with the right verdict | 29 of 62 | 31 of 62 |
| **Wrongly called "missed"** | **1** | **1** (the same one) |
| Real misses caught | 4 of 15 | **3 of 15** |
| Real misses called "kept" | 1 | 2 |

**It finds more promises, but it did not get better at catching misses.** One that it caught before is now "can't tell": the AI copied fewer words of the promise, and the second look doubted it. One newly found debt promise is called "kept", because the checker still takes the smaller of the company's two debt totals. Some of these changes are within the promise or two that a score moves by itself. [Every verdict of this run](evaluation/promises/results/blind2_short_answers_not_blind.json) is saved.

</details>

The results page only shows results that also match the answer key, because it makes public claims about real companies. That makes the page look better than the program is.

**How far to trust this:**

- AI agents wrote the answer keys by reading the PDFs, and others checked them. **No person has checked them yet.**
- 27 of the 62 entries, and 15 of the 46, are marked as debatable. Counting only the rest, the checker got 22 of 35 and 26 of 31 right.
- Both runs stopped several times because the free AI model was overloaded, or my internet dropped, and continued from saved answers. In the first run I changed how it retries and how it reads numbers such as "1,100" in between. In the second run the code stayed the same.
- While I looked for the second set of companies, search results showed a few of their yearly headlines. The agents who wrote the key worked only from the PDFs.
- It is one financial year and 17 companies. The AI also doesn't always answer the same way twice, so a score can move by a promise or two.
- The verdict maths is the same code in all three systems. The earlier version and this one use the same AI model.

<details>
<summary>What changed between the two tests (these scores are not blind)</summary>

- After the first test I fixed two weaknesses that I had found by reading the code: a fall could be read as growth, and only "missed" got a second look. On the same 7 companies it still got 28 of 46, with no wrong "missed".
- Then counts of new beds and stores got their own question, because the checker had found almost none of Apollo's. Code now works out what each number counts. If a promise is about 700 beds and the filing says "4 new hospitals", the answer is "can't tell" and never "missed". That took the same 7 companies to 31 of 46.
- An earlier run of those fixes got 33. The AI then gave Apollo's whole 1,500 beds to one year, and code dropped the number. I kept the lower score. Both runs are saved: [31](evaluation/promises/results/blind_fair_counts.json) and [33](evaluation/promises/results/blind_with_counts.json).
- On the 3 practice companies the score is 23 of 29, with one "missed" that the key disagrees with.

</details>

Every quote and verdict from the tests is saved: [second test](evaluation/promises/results/blind2.json), [first test](evaluation/promises/results/blind.json).

**Test your own tool.** The [test set](evaluation/promises/README.md) has the answer keys for all 20 companies, links to the filings and a scoring script.

## How it works

```mermaid
flowchart LR
    C[Earnings call PDFs] --> T[Turns: who is speaking?] --> F[AI lists the promises]
    F --> A[Second pass adds and removes] --> K{Code checks each quote}
    K --> S
    R[Later calls and results] --> DB[(PostgreSQL + pgvector)] --> S[AI searches for the reported number]
    S -->|up to 4 rounds| S
    S --> V[Code works out the verdict] --> M[Second look at every kept and missed]
```

The AI reads and points. Code decides:

- **Every quote is checked against the PDF.** If the words or the number aren't there, the answer is thrown away.
- **Who is speaking matters.** Analysts repeat targets in their questions, so an analyst's number only counts if management confirms it.
- **The AI never does the maths.** Growth, ranges and rounding are worked out in [verdict.py](tracker/verdict.py).
- **The agent has a limit.** It gets 4 rounds and 3 new searches per question each round, then it stops.
- **Doubt means "can't tell".** Before anything is called kept or missed, a second check looks for a wrong period, a wrong definition or a condition that wasn't met.

| File in `tracker/` | Job |
|---|---|
| `transcript.py` | Splits a call into turns and works out who is management |
| `finder.py` | Finds the promises, asks about new beds and stores separately, then checks them all |
| `sites.py` | Works out what a number of beds or stores counts, and refuses unfair comparisons |
| `store.py`, `schema.sql` | PostgreSQL: vector and keyword search in one query, then a re-ranker |
| `checker.py` | The agent that looks for the reported number |
| `verdict.py` | Kept, missed, not due or can't tell |
| `llm.py` | The only file that calls an AI model |
| `export.py`, `site/` | The results page. It is static, so it needs no server or key |
| `mcp_server.py` | Lets an AI assistant read the results |

## Setup

You need Git, Python 3.14 and Docker (for PostgreSQL). The first run downloads two small models, about 220 MB. In PowerShell:

```powershell
git clone https://github.com/HeetHappysoul/RAG_Search.git
cd RAG_Search
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
```

**Just look at the results.** This needs no key and no database. Open http://127.0.0.1:8010 after:

```powershell
.venv\Scripts\python -m http.server 8010 --bind 127.0.0.1 --directory site
```

**Run the checker.** Put a key from [Google AI Studio](https://aistudio.google.com/apikey) in `.env`. The PDFs belong to the companies, so they aren't in this repo. The first command downloads one set of them from the companies' own links. Then:

```powershell
.venv\Scripts\python evaluation/promises/get_filings.py practice --to filings
docker compose up -d
.venv\Scripts\python -m tracker load afcons
.venv\Scripts\python -m tracker check afcons
.venv\Scripts\python -m tracker export
```

**Run the tests.** They need no key. The last one covers the results page and needs Node.js 20 or newer. The database tests are skipped unless `DATABASE_URL` is set, and CI runs them against a real PostgreSQL.

```powershell
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ruff check .
node --test tests/site.test.mjs
```

**Use it from an AI assistant.** `python -m tracker.mcp_server` starts an MCP server with three read-only tools: `list_companies`, `get_promises` and `search_filings`.

## Ask one PDF a question

The project began as a question page for a single PDF, and that page still works. It finds the passages that answer your question and highlights them on the page they came from. A Gemini key is optional and adds a written answer.

PDFs are opened in a separate process that is stopped after 60 seconds or at 1 GB of memory, so a broken or hostile file can't take the app down. The page also warns you when a PDF stores text that you can't see, for example under a pasted picture.

![A question about a made-up hospital company, with the passage that answers it highlighted on page 3 of the PDF](docs/screenshot.jpg)

```powershell
.venv\Scripts\python -m uvicorn main:app --app-dir Rag_Backend
```

It searches with a small embedding model and a re-ranker, the same two models that the promise checker uses. It keeps its data in ChromaDB. A question counts as found only if all its evidence is in the top 5 chunks.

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

The accuracy of its written answers has **not been measured**. `evaluation/run_answers.py` is ready for that.

## Key decisions

| Decision | Why | Trade-off |
|---|---|---|
| "Can't tell" instead of a guess | Wrongly saying that a company missed a promise is the worst mistake here | Some real misses are left undecided |
| Read the whole call to find promises, and search only for the results | A promise can be one short answer that search ranks too low | More tokens per call |
| PostgreSQL for text, vectors and results | One database, and one query can filter by company and date before it ranks | Heavier to set up than ChromaDB |
| No agent framework | The loop is one function with a fixed limit, so it can be read and tested | I had to write the retry and rate-limit code |
| A small, cheap model with strict checks | Free to run, and code catches the wrong quotes | It misses some promises that a bigger model may find |
| A static results page | Nothing to host, no key to leak, no bill | It only changes when I export again and copy `site/` to the `gh-pages` branch |
| Overlapping word windows instead of semantic chunks | The similarity method left most sentences alone, so chunks averaged 14 words and lost their context | Sends more text to Gemini |
| Re-rank 20 vector results and keep 5 | Fixes most reworded questions | Slower, and worse than keywords alone on exact wording |
| The small re-ranker | A larger one scored about the same in practice and was far too slow on my laptop | None seen |
| A separate collection for each embedding model | Vectors from two models can't be compared, and mixing them would give wrong results with no error | Changing the model means uploading again |
| One shared collection name in `config.py` | Upload and search once used different names, so every question failed. A test now covers this | None |
| Show the passages first, then the answer | Search takes under a second and Gemini takes longer, and the proof matters more than the wording | Two requests for each question |
| Open every PDF in a separate process | A 3 KB file can fill the memory of a laptop. Only that process is stopped, not the app | Each page picture takes a moment longer |
| Highlight by matching letters and digits only | Two PDF readers disagree about spaces and line breaks, but agree on the letters | A passage with unusual symbols may not be highlighted |
| Model name in `.env` | An earlier hard-coded model was retired by Google | A new model still needs re-testing |
| Number checks instead of an AI judge | Easy to repeat, and the AI doesn't mark its own work | Answers without numbers need a person to read them |

## Known limits

- English calls of Indian companies with a March year end, in PDFs that contain text. No scans.
- Only 11 numbers are followed, such as revenue growth, margins, new orders and capital spending. Bank measures like loan growth are not.
- Some companies report a number in more than one way: debt with and without supplier credit, or growth on a restated base. The checker can pick the wrong one.
- The rules for counts of new stores and beds are strict, so some fair numbers end as "can't tell".
- Targets for one segment, or "in the medium term", are left out on purpose.
- Special definitions, such as constant currency, are shown but not adjusted for.
- The warning about unseen text covers text that is hidden, transparent or the colour of the paper. It doesn't read pictures, so it can't tell you what a picture says instead. On 98 real filings it marked 109 of 2,117 pages. I looked at nine of those, and most were harmless, such as page numbers behind a design.
- The promise checker itself reads the filings you give it without these limits or that warning. Only use PDFs from the companies' own sites.
- The question page has no login. It only answers on your own computer, so don't put it on a public server.
- On Gemini's free tier, Google may use your content to improve its products. Don't use private documents.

## Licence

- **Code:** [MIT](LICENSE).
- **Answer keys** in `evaluation/promises/keys/`: [CC BY 4.0](evaluation/promises/keys/LICENSE). You can use and change them if you credit this project.
- The short quotes in the keys, and the filings they come from, belong to the companies. Neither licence covers them.
- The page's icons are from [Lucide](site/lucide-LICENSE.txt), and its font is [Schibsted Grotesk](site/schibsted-grotesk-LICENSE.txt). Each has its own licence.

## History

Version 5 turned a question page for one PDF into the promise checker. `legacy_streamlit_app/` holds the first three versions. It is kept as a record and is not maintained.

I wrote those versions and the first FastAPI backend.
