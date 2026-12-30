"""The sheet must not give the key's verdicts away, and nobody else may fill it in."""

import json

import pytest

from evaluation.promises.human_check import HERE, SEEN, draw, entries, score, sheet

EVERY = entries()
COMPANIES = {
    c["slug"]: c for c in json.loads((HERE / "filings.json").read_text("utf-8"))
}


def test_the_draw_is_fixed_and_leaves_out_what_was_already_shown():
    names = draw(EVERY)
    assert names == draw(EVERY)
    assert len(set(names)) == 20
    assert sum(EVERY[n]["verdict"] == "missed" for n in names) == 8
    assert not SEEN & set(names)
    assert set(EVERY) >= SEEN  # A typing mistake here would let one through.
    assert len(EVERY) == 137


def test_the_sheet_is_the_same_whatever_the_key_says():
    names = draw(EVERY)
    changed = {
        n: p | {"verdict": "x", "why": "x", "unsure": "x", "reported": "x"}
        for n, p in EVERY.items()
    }
    page = sheet(names, EVERY, COMPANIES)
    assert page == sheet(names, changed, COMPANIES)
    assert not any(EVERY[n]["why"] in page for n in names)


def test_an_unfinished_sheet_is_not_scored():
    answers = {n: {"verdict": "kept"} for n in draw(EVERY)}
    answers[draw(EVERY)[0]]["verdict"] = ""
    with pytest.raises(ValueError, match="1 of 20"):
        score(answers, EVERY)


def test_agreement_is_counted_for_each_group():
    names = draw(EVERY)
    answers = {n: {"verdict": "missed"} for n in names}
    result = score(answers, EVERY)
    assert result["all"] == {"entries": 20, "agree": 8}
    assert result["key_says_missed"] == {"entries": 8, "agree": 8}
    assert len(result["disagreements"]) == 12
