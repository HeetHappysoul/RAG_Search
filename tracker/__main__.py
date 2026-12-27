"""Command line: python -m tracker load | check | export

load   reads the PDFs into PostgreSQL. No AI, no key.
check  finds the promises and checks them. Needs GEMINI_API_KEY.
export writes the saved results to site/data.json for the public page.
"""

import argparse
from pathlib import Path

from dotenv import load_dotenv

from tracker.export import export
from tracker.library import load, read_list
from tracker.llm import Gemini
from tracker.pipeline import run
from tracker.store import Store

ROOT = Path(__file__).resolve().parents[1]
EMBEDDING = "BAAI/bge-small-en-v1.5"
RERANKER = "cross-encoder/ms-marco-MiniLM-L6-v2"


def main() -> None:
    parser = argparse.ArgumentParser(prog="tracker", description=__doc__)
    parser.add_argument("job", choices=("load", "check", "export"))
    parser.add_argument("companies", nargs="*", help="leave empty for all of them")
    parser.add_argument("--filings", type=Path, default=ROOT / "filings")
    parser.add_argument(
        "--list", type=Path, default=ROOT / "evaluation/promises/filings.json"
    )
    options = parser.parse_args()
    load_dotenv(ROOT / ".env")

    documents = read_list(options.list, options.filings)
    known = {d.company for d, _ in documents}
    wanted = set(options.companies) or known
    if unknown := wanted - known:
        parser.error(f"not in the list of filings: {', '.join(sorted(unknown))}")
    chosen = [(d, p) for d, p in documents if d.company in wanted]

    with Store.open() as store:
        if options.job == "export":
            out = ROOT / "site" / "data.json"
            print(f"{export(store, out)} promises written to {out}")
            return

        from sentence_transformers import CrossEncoder, SentenceTransformer

        model = SentenceTransformer(EMBEDDING)
        if options.job == "load":
            for document, path in chosen:
                print(document.id, load(store, model, document, path), "passages")
            return

        reranker, ai = CrossEncoder(RERANKER), Gemini()
        for company in sorted(wanted):
            paths = {d.id: p for d, p in chosen if d.company == company}
            report = run(store, ai, company, paths, model, reranker)
            print(f"\n{company}: {len(report.outcomes)} promises")
            for o in report.outcomes:
                p = o.promise
                print(f"  {o.verdict:9} {p.document} {p.metric} {p.due}: {o.reason}")
        print(f"\nAI use: {ai.usage}")


if __name__ == "__main__":
    main()
