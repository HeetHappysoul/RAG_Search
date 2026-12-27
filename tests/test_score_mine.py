import json
from decimal import Decimal
from pathlib import Path

import pytest

from evaluation.promises.get_filings import get, problem_with
from evaluation.promises.score_mine import read_answers

GOOD = {
    "company": "dixon",
    "call": "q1fy26_call",
    "metric": "capex",
    "due": "FY2026",
    "low": 1150,
    "high": 1200,
    "verdict": "kept",
}
KEYS = Path(__file__).resolve().parents[1] / "evaluation" / "promises" / "keys"


def test_a_good_answer_is_read():
    [claim], problems = read_answers([GOOD], ["dixon"])
    assert problems == []
    assert (claim.call, claim.due) == ("dixon/q1fy26_call", "FY26")
    assert claim.low == Decimal(1150)


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"company": "nobody"}, "isn't in this set"),
        ({"call": "q9"}, "should be one of"),
        ({"metric": "happiness"}, "happiness"),
        ({"due": "soon"}, "Not a fiscal period"),
        ({"verdict": "yes"}, "yes"),
        ({"low": None, "high": None}, "needs a low or a high"),
        ({"low": "lots"}, "entry 1"),
    ],
)
def test_a_bad_answer_is_reported_not_skipped(change, why):
    _, [problem] = read_answers([GOOD | change], ["dixon"])
    assert why in problem


def test_missing_fields_and_repeats_are_reported():
    assert "missing" in read_answers([{}], ["dixon"])[1][0]
    assert "listed twice" in read_answers([GOOD, GOOD], ["dixon"])[1][0]


def test_the_key_scores_full_marks_against_itself():
    from evaluation.promises.score import from_key, score

    for path in KEYS.glob("*/*.json"):
        data = json.loads(path.read_text("utf-8"))
        rows = [p | {"company": data["company"]} for p in data["promises"]]
        claims, problems = read_answers(rows, [data["company"]])
        result = score(from_key(path), claims)
        assert problems == [], path
        assert (result.right, result.extra) == (len(rows), 0), path


def test_a_changed_or_moved_filing_is_noticed():
    assert "not a PDF" in problem_with(b"<html>", "")
    assert "different file" in problem_with(b"%PDF-1.7", "0" * 64)
    assert problem_with(b"%PDF-1.7", "") == ""
    with pytest.raises(ValueError):
        get("file:///etc/passwd")
