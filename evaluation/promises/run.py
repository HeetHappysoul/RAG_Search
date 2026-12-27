"""Scores the three systems against the answer key.

python evaluation/promises/run.py practice
python evaluation/promises/run.py blind
python evaluation/promises/run.py blind2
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

from tracker import embedding, llm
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
    parser.add_argument("set", choices=("practice", "blind", "blind2"))
    parser.add_argument("--filings", type=Path, default=ROOT / "filings")
    parser.add_argument("--keys", type=Path, default=HERE / "keys")
    parser.add_argument("--system", choices=SYSTEMS, action="append")
    parser.add_argument("--company", action="append")
    parser.add_argument("--reload", action="store_true")
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--name", help="file name for --save, if not the set's name")
    options = parser.parse_args()
    if options.save and options.company:
        parser.error("--save needs every company in the set")

    listed = json.loads(LISTING.read_text("utf-8"))
    companies = [c["slug"] for c in listed if c["set"] == options.set]
    if options.company:
        companies = [c for c in companies if c in options.company]
    documents = read_list(LISTING, options.filings)

    model, reranker = embedding.embedder(), embedding.reranker()
    out = HERE / "results" / f"{options.name or options.set}.json"
    report = {"set": options.set, "model": llm.MODEL, "systems": {}}
    if options.save and out.exists():
        report = json.loads(out.read_text("utf-8"))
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
            if options.save:  # After each system, so a failure can't lose the others.
                out.parent.mkdir(exist_ok=True)
                text = json.dumps(report, indent=1, ensure_ascii=False)
                out.write_text(text, "utf-8")


if __name__ == "__main__":
    main()
