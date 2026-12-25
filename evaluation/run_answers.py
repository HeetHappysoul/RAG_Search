"""Check Gemini's answers. Needs GEMINI_API_KEY in .env and uses about 28 requests.

Usage: python evaluation/run_answers.py

Two checks that do not ask an AI to mark its own work:
- answerable questions with numbers: every expected number must be in the answer
- unanswerable questions: the answer must be the "I do not know" sentence
Questions without numbers are saved for a person to read.
"""
import json
import os
import sys
import time
from datetime import date

from common import DOCUMENT, QUESTIONS, RESULTS, numbers_match

import config
from generate import NOT_FOUND, generate_answer
from ingest import process_pdf
from retrieve import get_context

PAUSE_SECONDS = 7  # Stay under free-tier request limits.


def ask(question: str) -> str:
    context = get_context(question)
    if context["status"] != "success":
        sys.exit(f"Search failed: {context['message']}")
    result = generate_answer(context["context"], question)
    if result["status"] != "success":
        sys.exit(f"Gemini failed: {result['message']}")
    time.sleep(PAUSE_SECONDS)
    return result["answer"]


def main() -> None:
    if not os.getenv("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY is not set. Copy .env.example to .env and add it.")
    uploaded = process_pdf(str(DOCUMENT))
    if uploaded["status"] != "success":
        sys.exit(f"Upload failed: {uploaded['message']}")

    rows = []
    for item in QUESTIONS["answerable"]:
        answer = ask(item["question"])
        correct = numbers_match(answer, item["numbers"]) if item["numbers"] else None
        rows.append({"id": item["id"], "answer": answer, "correct": correct})
    for item in QUESTIONS["unanswerable"]:
        answer = ask(item["question"])
        correct = NOT_FOUND.rstrip(".").lower() in answer.lower()
        rows.append({"id": item["id"], "answer": answer, "correct": correct})

    for group, prefix in (("With numbers", "q"), ("Unanswerable", "u")):
        marked = [
            r for r in rows if r["id"].startswith(prefix) and r["correct"] is not None
        ]
        print(f"{group}: {sum(r['correct'] for r in marked)}/{len(marked)}")
    print("Read by hand:", [r["id"] for r in rows if r["correct"] is None])

    RESULTS.mkdir(exist_ok=True)
    report = {
        "date": date.today().isoformat(),
        "model": config.GEMINI_MODEL,
        "search": config.SEARCH_MODE,
        "top_k": config.TOP_K,
        "rows": rows,
    }
    (RESULTS / "answers.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
