"""Scores your own tool's answers against the answer key.

python evaluation/promises/score_mine.py blind2 my_answers.json

my_answers.json is a list with one entry for each promise your tool found:

[{"company": "afcons", "call": "q1fy26_call", "metric": "revenue_growth",
  "due": "FY26", "low": 20, "high": 25, "verdict": "missed"}]

Needs Python and pydantic. The same code scores the results in the README.
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]

from score import Claim, Score, from_key, score, total

from tracker.models import Metric, Verdict
from tracker.periods import BadPeriod, clean

CALLS = ("q1fy26_call", "q2fy26_call", "q3fy26_call", "q4fy26_call")


def read_answers(rows: list, companies: list[str]) -> tuple[list[Claim], list[str]]:
    """Your answers, and every problem found in them. A problem is never skipped."""
    claims, problems, seen = [], [], set()
    if not isinstance(rows, list):
        return [], ["the file must hold a list"]
    for n, row in enumerate(rows, start=1):
        try:
            company, call = row["company"], row["call"]
            claim = Claim(
                call=f"{company}/{call}",
                metric=Metric(row["metric"]).value,
                due=clean(row["due"]),
                low=row.get("low"),
                high=row.get("high"),
                verdict=Verdict(row["verdict"]).value,
            )
        except KeyError as error:
            problems.append(f"entry {n}: {error} is missing")
        except (BadPeriod, ValueError, TypeError, AttributeError) as error:
            problems.append(f"entry {n}: {str(error).splitlines()[0]}")
        else:
            same = (claim.call, claim.metric, claim.due, claim.low, claim.high)
            if company not in companies:
                problems.append(f"entry {n}: {company!r} isn't in this set")
            elif call not in CALLS:
                problems.append(f"entry {n}: {call!r} should be one of {CALLS}")
            elif claim.low is None and claim.high is None:
                problems.append(f"entry {n}: it needs a low or a high number")
            elif same in seen:
                problems.append(f"entry {n}: listed twice")
            seen.add(same)
            claims.append(claim)
    return claims, problems


def report(s: Score) -> str:
    return "\n".join(
        [
            f"Promises found:              {s.found} of {s.promises}",
            f"Found with the right verdict: {s.right} of {s.promises}",
            f"Extra promises:              {s.extra}",
            f'Wrongly called "missed":     {s.wrongly_missed}',
            f"Real misses caught:          {s.missed_caught} of {s.missed_in_key}",
            f"Right, without the debatable entries: {s.sure_right} of {s.sure}",
        ]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sets = sorted(p.name for p in (HERE / "keys").iterdir() if p.is_dir())
    parser.add_argument("set", choices=sets)
    parser.add_argument("answers", type=Path)
    parser.add_argument("--details", action="store_true", help="list every difference")
    options = parser.parse_args()

    keys = {p.stem: from_key(p) for p in (HERE / "keys" / options.set).glob("*.json")}
    rows = json.loads(options.answers.read_text("utf-8-sig"))
    claims, problems = read_answers(rows, sorted(keys))
    if problems:
        print("Please fix these first:\n  " + "\n  ".join(problems))
        return 1
    whole = total(
        [
            score(key, [c for c in claims if c.call.split("/")[0] == slug])
            for slug, key in sorted(keys.items())
        ]
    )
    print(report(whole))
    if options.details:
        print("\n" + "\n".join(whole.details))
    return 0


if __name__ == "__main__":
    sys.exit(main())
