"""Scores the three systems against the answer key.

python evaluation/promises/run.py practice
python evaluation/promises/run.py blind
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE)]

from baselines import keyword_system, old_rag_system
from score import Claim, from_key, score, total

from tracker import llm
from tracker.library import load, read_list
from tracker.pipeline import run as run_tracker
from tracker.store import Store

LISTING = HERE / "filings.json"
LATEST = date(2026, 3, 31)
SYSTEMS = ("keywords", "old_rag", "tracker")


def claims(outcomes) -> list[Claim]:
    return [
        Claim(
            call=o.promise.document,
            metric=o.promise.metric,
            due=o.promise.due,
            low=o.promise.low,
            high=o.promise.high,
            verdict=o.verdict,
        )
        for o in outcomes
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("set", choices=("practice", "blind"))
    parser.add_argument("--filings", type=Path, default=ROOT / "filings")
    parser.add_argument("--keys", type=Path, default=HERE / "keys")
    parser.add_argument("--system", choices=SYSTEMS, action="append")
    parser.add_argument("--company", action="append")
    parser.add_argument("--reload", action="store_true")
    parser.add_argument("--save", action="store_true")
    options = parser.parse_args()

    listed = json.loads(LISTING.read_text("utf-8"))
    companies = [c["slug"] for c in listed if c["set"] == options.set]
    if options.company:
        companies = [c for c in companies if c in options.company]
    documents = read_list(LISTING, options.filings)

    from sentence_transformers import CrossEncoder, SentenceTransformer

    model = SentenceTransformer("BAAI/bge-small-en-v1.5")
    reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L6-v2")
    report = {"set": options.set, "model": llm.MODEL, "systems": {}}
    with Store.open() as store:
        stored = {d["id"] for d in store.documents()}
        for name in options.system or SYSTEMS:
            ai = llm.Gemini()
            scores, everything = [], {}
            for company in companies:
                own = [(d, p) for d, p in documents if d.company == company]
                if name == "keywords":
                    outcomes = keyword_system(own, LATEST)
                elif name == "old_rag":
                    outcomes = old_rag_system(own, LATEST, ai, model, reranker)
                else:
                    for d, p in own:
                        if options.reload or d.id not in stored:
                            load(store, model, d, p)
                    paths = {d.id: p for d, p in own}
                    done = run_tracker(store, ai, company, paths, model, reranker)
                    outcomes = done.outcomes
                everything[company] = [o.model_dump(mode="json") for o in outcomes]
                key = from_key(options.keys / options.set / f"{company}.json")
                scores.append(score(key, claims(outcomes)))
            whole = total(scores)
            report["systems"][name] = {
                "score": whole.model_dump(),
                "by_company": {
                    c: s.model_dump(exclude={"details"})
                    for c, s in zip(companies, scores, strict=True)
                },
                "usage": ai.usage.model_dump(),
                "outcomes": everything,
            }
            print(f"\n{name}: {whole.model_dump(exclude={'details'})}")
            print(f"  usage: {ai.usage}")
            print("  " + "\n  ".join(whole.details))
    if options.save:
        out = HERE / "results" / f"{options.set}.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(report, indent=1, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    main()
