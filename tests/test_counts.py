"""New beds, stores and other sites, which get their own question."""

from decimal import Decimal

import pytest
from test_checker import check, good
from test_finder import SAID, Script
from test_verdict import promise

from tracker.checker import Question, Step, first_search
from tracker.finder import (
    Audit,
    Count,
    CountList,
    FoundList,
    counted,
    find_promises,
    openings,
)
from tracker.models import Metric, Role, Turn, Unit
from tracker.store import Passage


def said(n, role, text):
    return Turn(n=n, page=n, speaker=role.title(), role=role, text=text)


CALL = [
    said(1, Role.MODERATOR, "Welcome."),
    said(2, Role.MANAGEMENT, "Pune and Delhi open in FY26, adding 700 beds."),
    said(3, Role.MANAGEMENT, "These four hospitals come in FY26 itself."),
    said(4, Role.ANALYST, "And when would the next 800 plus beds open?"),
    said(5, Role.MANAGEMENT, "The following year."),
    said(6, Role.MANAGEMENT, "Margins were good."),
    said(7, Role.MANAGEMENT, "Thank you."),
    said(8, Role.MANAGEMENT, "Goodbye."),
]


def count(**changes):
    values = {
        "turn": 2,
        "kind": "hospital beds",
        "scope": "several_sites",
        "quote": "open in FY26, adding 700 beds",
        "low": 700,
        "high": 700,
        "bound": "exact",
        "due": "FY26",
    }
    return Count(**values | changes)


def find(*counts, turns=CALL):
    ai = Script(FoundList(), Audit(), CountList(counts=list(counts)))
    found = find_promises(ai, "Acme", "acme/q1", SAID, "Q1 FY26", turns)
    return *found, ai


def test_a_bed_count_becomes_a_promise():
    [p], dropped, _ = find(count())
    assert (p.metric, p.low, p.unit, p.basis) == (
        "units_added",
        700,
        "count",
        "hospital beds",
    )
    assert dropped == []


def test_a_count_in_words_is_accepted():
    hospitals = count(
        turn=3,
        kind="new hospitals",
        quote="These four hospitals come in",
        low=4,
        high=4,
    )
    [p], _, _ = find(hospitals)
    assert p.low == 4


def test_beds_win_over_hospitals_for_the_same_year():
    hospitals = count(
        turn=3,
        kind="new hospitals",
        quote="These four hospitals come in",
        low=4,
        high=4,
    )
    [p], _, _ = find(hospitals, count())
    assert p.low == 700


def test_management_can_confirm_an_analysts_count():
    asked = count(
        turn=5,
        asked_in=4,
        quote="when would the next 800 plus beds open",
        low=800,
        high=None,
        bound="at_least",
        due="FY27",
    )
    [p], _, _ = find(asked)
    assert (p.confirmed, p.due, p.high) == (True, "FY27", None)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"scope": "one_site"}, "part of the company"),
        ({"scope": "side_business"}, "part of the company"),
        ({"kind": "washing machine capacity"}, "not a number of sites"),
        ({"low": 26, "high": 26}, "number isn't in the quote"),
        ({"due": "next 12 months"}, "no clear deadline"),
    ],
)
def test_bad_counts_are_dropped_with_a_reason(changes, reason):
    kept, [bad], _ = find(count(**changes))
    assert kept == []
    assert reason in bad.reason


def test_a_call_without_openings_costs_no_extra_request():
    _, _, ai = find(turns=CALL[5:])
    assert len(ai.asked) == 2


def test_the_question_and_its_replies_stay_together():
    assert [t.n for t in openings(CALL)] == [2, 3, 4, 5, 6, 7]


def test_a_count_has_to_be_that_exact_number():
    assert counted(Decimal(4), "these FOUR hospitals")
    assert counted(Decimal(1500), "1,500 beds")
    assert not counted(Decimal(26), "four hospitals in FY26")
    assert not counted(Decimal(3), "four hospitals in Q3 FY26")
    assert not counted(Decimal(70), "700 beds")


OPENED = Passage(
    document="acme/results",
    n=1,
    page=17,
    body="Of the total 855-beds, 185 beds have been operationalized",
)


def test_too_few_new_beds_is_a_missed_promise():
    answer = good(value="185", unit="count", quote="185 beds have been operationalized")
    p = promise(Metric.UNITS_ADDED, "700", "700", "exact", unit=Unit.COUNT)
    ai = Script(Step(answers=[answer]))
    [outcome] = check(ai, p, passages=(OPENED,))
    assert outcome.verdict == "missed"
    assert "running total" in ai.asked[0]


def test_the_search_uses_the_kind_of_site():
    q = Question(
        n=1,
        metric=Metric.UNITS_ADDED,
        due="FY26",
        basis="hotel rooms",
        unit=Unit.COUNT,
    )
    assert first_search(q).startswith("hotel rooms ")
