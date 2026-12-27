"""Command line: python -m tracker load | check | export

load   reads the PDFs into PostgreSQL. No AI, no key.
check  finds the promises and checks them. Needs GEMINI_API_KEY.
export writes the saved results to site/data.json for the public page.
"""

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from evaluation.promises.score import agreed
from tracker.embedding import embedder, reranker
from tracker.export import export
from tracker.library import WrongFile, load, read_list
from tracker.llm import AIError, Gemini, LimitReached
from tracker.pipeline import NotLoaded, run
from tracker.store import Store

ROOT = Path(__file__).resolve().parents[1]


def reviewed(outcomes: list) -> list:
    """Only results that agree with the answer key, for companies that have one."""
    keys = {p.stem: p for p in (ROOT / "evaluation/promises/keys").glob("*/*.json")}
    kept = []
    for company in dict.fromkeys(o.promise.document.split("/")[0] for o in outcomes):
        own = [o for o in outcomes if o.promise.document.startswith(f"{company}/")]
        kept += agreed(own, keys[company]) if company in keys else own
    return kept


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
            folder = ROOT / "evaluation/promises/results"
            results = [folder / "blind2.json", folder / "blind.json"]
            written, left_out = export(store, out, results, reviewed)
            print(f"{written} promises written to {out}")
            print(
                f"{left_out} left out, because the answer key doesn't agree with them"
            )
            return

        if options.job == "load":
            for document, path in chosen:
                try:
                    count = load(store, embedder(), document, path)
                except WrongFile as error:
                    sys.exit(str(error))
                print(document.id, count, "passages")
            return

        ai, failed = Gemini(), []
        for company in sorted(wanted):
            paths = {d.id: p for d, p in chosen if d.company == company}
            try:
                report = run(store, ai, company, paths, embedder(), reranker())
            except LimitReached as error:
                sys.exit(str(error))
            except (AIError, NotLoaded) as error:
                # Its old results stay, and the other companies still get checked.
                failed.append(company)
                print(f"\n{company}: failed. {error}")
                continue
            print(f"\n{company}: {len(report.outcomes)} promises")
            for o in report.outcomes:
                p = o.promise
                print(f"  {o.verdict:9} {p.document} {p.metric} {p.due}: {o.reason}")
        print(f"\nAI use: {ai.usage}")
        if failed:
            sys.exit(f"Not finished: {', '.join(failed)}. Run the same command again.")


if __name__ == "__main__":
    main()
