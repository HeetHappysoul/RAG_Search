"""New beds, stores and other sites, which get their own question."""

from decimal import Decimal

import pytest
from test_checker import YEAR_END, check, good
from test_finder import SAID, Script
from test_verdict import promise

from tracker.checker import (
    Question,
    Review,
    Reviews,
    Step,
    check_promises,
    first_search,
)
from tracker.finder import (
    Audit,
    Count,
    CountList,
    Found,
    FoundList,
    find_promises,
    openings,
)
from tracker.models import Metric, Role, Turn, Unit
from tracker.sites import counted, mismatch, named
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


def beds(number="700", basis="hospital beds"):
    more = {"unit": Unit.COUNT, "basis": basis}
    return promise(Metric.UNITS_ADDED, number, number, "exact", **more)


def test_too_few_new_beds_is_a_missed_promise():
    answer = good(value="185", unit="count", quote="185 beds have been operationalized")
    p = beds()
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


# --- Only the same thing may be compared ---

FAIR = [
    (185, "185 beds have been operationalized", "hospital beds"),
    (4, "# Commissioned 4 New Hospitals in FY26", "new hospitals"),
    (4, "Commissioned four new hospitals during the year", "new hospitals"),
    (40, "New stores opened 40 35", "new stores"),
    (40, "New stores added in FY26: 40", "new stores"),
    (200, "Opened 40 stores in Q4 FY26 and 200 stores in FY26", "new stores"),
    (1071, "We opened 1, 071 stores in FY26", "new stores"),
    (25, "We opened twenty-five Tanishq stores in FY26", "new Tanishq stores"),
    (150, "Net addition of 150 stores in FY26", "net new stores"),
    (12, "Launched 12 cafes in FY26", "new cafes"),
    (30, "Opened 30 stores in India in FY26", "new stores"),
    (40, "In FY26 we opened 40 stores against 35 in FY25", "new stores"),
]
UNFAIR = [
    (4, "Commissioned 4 new hospitals in FY26", "hospital beds", "count beds"),
    (185, "Added 185 beds in FY26", "new hospitals", "count hospitals"),
    (4, "4 hospitals with 185 beds opened", "hospital beds", "count beds"),
    (40, "Opened 40 new stores in Q4 FY26", "new stores", "part of the year"),
    (40, "Opened 40 new stores in the fourth quarter", "new stores", "part of the"),
    (150, "Opened 150 new stores in nine months", "new stores", "part of the year"),
    (40, "In Q4 we opened 40 stores, and FY26 was strong", "new stores", "part of"),
    (
        35,
        "In FY26 we opened 40 stores against 35 in FY25",
        "new stores",
        "count stores",
    ),
    (40, "Opened 40 new stores in FY25", "new stores", "another year"),
    (150, "Net addition of 150 stores in FY26", "new stores", "net of closures"),
    (150, "Opened 150 stores in FY26", "net new stores", "net of closures"),
    (1071, "Total store count of 1,071 stores", "new stores", "running total"),
    (1071, "After opening 40 stores we now have 1,071 stores", "new stores", "running"),
    (12, "Opened 12 new eyewear stores in FY26", "jewellery stores", "is about"),
    (12, "Opened 12 new eyewear stores in FY26", "new stores", "is about"),
    (12, "Opened 12 stores in FY26", "Tanishq stores", "is about"),
    (12, "Opened 12 stores in the Middle East", "new stores", "only for Middle"),
    (500, "The company plans to add 500 beds in FY26", "hospital beds", "a plan"),
    (700, "700 new beds under construction for FY26", "hospital beds", "a plan"),
    (30, "Expansion: network of 30 stores in FY26", "new stores", "running total"),
    (90, "New openings took us to 90 stores in FY26", "new stores", "running total"),
    (90, "With new openings we operate 90 stores", "new stores", "running total"),
    (15, "New stores grew 15% in FY26", "new stores", "as a count"),
    (26, "Opened new stores in FY26", "new stores", "as a count"),
    (90, "New stores added revenue of Rs. 90 crore", "new stores", "as a count"),
    (4, "Opened new stores in 4 cities", "new stores", "count"),
]


@pytest.mark.parametrize(("value", "quote", "basis"), FAIR)
def test_a_fair_comparison_is_allowed(value, quote, basis):
    assert mismatch(Decimal(value), quote, basis, "FY26") == ""


@pytest.mark.parametrize(("value", "quote", "basis", "why"), UNFAIR)
def test_an_unfair_comparison_is_refused(value, quote, basis, why):
    assert why in mismatch(Decimal(value), quote, basis, "FY26")


def test_a_quarter_needs_its_own_number():
    q3, year = "Opened 40 stores in Q3 FY26", "Opened 200 stores in FY26"
    assert mismatch(Decimal(40), q3, "new stores", "Q3 FY26") == ""
    assert "Q3, not Q4" in mismatch(Decimal(40), q3, "new stores", "Q4 FY26")
    assert "for a year" in mismatch(Decimal(200), year, "new stores", "Q3 FY26")


class Agrees(Script):
    """The worst case: an AI that insists on one answer, and a reviewer who agrees."""

    def ask(self, rules, content, shape):
        self.asked.append(content)
        if shape is Step:
            return Step(answers=[self.answers[0]])
        return Reviews(reviews=[Review(case=1, sound=True, reason="")])


@pytest.mark.parametrize(("value", "quote", "basis", "why"), UNFAIR)
def test_a_wrong_answer_never_becomes_a_verdict(value, quote, basis, why):
    body = Passage(document="acme/results", n=1, page=1, body=quote)
    ai = Agrees(good(value=str(value), unit="count", quote=quote))
    [outcome] = check_promises(
        ai,
        "Acme",
        [beds("700", basis)],
        YEAR_END,
        lambda day: lambda query: [body],
        lambda document, text: text,
    )
    assert outcome.verdict == "cant_tell"
    assert why in ai.asked[1]  # The AI was told what was wrong with its answer.


# --- The finder ---


def in_general_list(text, quote, low, **more):
    turns = [CALL[0], said(2, Role.MANAGEMENT, text)]
    values = {
        "turn": 2,
        "covers": "whole company",
        "whole_company": True,
        "quote": quote,
        "metric": "units_added",
        "low": low,
        "high": low,
        "unit": "count",
        "bound": "exact",
        "due": "FY26",
    }
    ai = Script(FoundList(promises=[Found(**values | more)]), Audit(), CountList())
    return find_promises(ai, "Acme", "acme/q1", SAID, "Q1 FY26", turns)


def test_the_general_list_can_still_find_new_stores():
    text = "We will open 50 new stores in FY26."
    [p], dropped = in_general_list(text, "open 50 new stores in FY26", 50)
    assert (p.low, p.basis, dropped) == (50, "new stores", [])


def test_the_general_list_needs_something_that_is_a_site():
    text = "We will add 50 new dealers in FY26."
    kept, [bad] = in_general_list(text, "add 50 new dealers in FY26", 50)
    assert kept == [] and "not a number of sites" in bad.reason


def test_a_brand_in_the_quote_is_kept_with_the_promise():
    turns = [CALL[0], said(2, Role.MANAGEMENT, "We will open 50 Tanishq stores.")]
    [p], _, _ = find(
        count(kind="new stores", quote="open 50 Tanishq stores", low=50, high=50),
        turns=turns,
    )
    assert p.basis == "Tanishq stores"


@pytest.mark.parametrize(
    ("words", "number", "kind"),
    [
        ("fifteen new stores", 15, "new stores"),
        ("twenty five new stores", 25, "new stores"),
        ("two hundred and fifty new stores", 250, "new stores"),
        ("a dozen new hotels", 12, "new hotels"),
        ("60 new cafes", 60, "new cafes"),
        ("100 screens", 100, "cinema screens"),
    ],
)
def test_more_ways_to_say_how_many_and_what(words, number, kind):
    turns = [CALL[0], said(2, Role.MANAGEMENT, f"We will open {words} in FY26.")]
    quote = f"open {words} in FY26"
    [p], _, _ = find(
        count(kind=kind, quote=quote, low=number, high=number), turns=turns
    )
    assert p.low == number


@pytest.mark.parametrize(
    "words",
    [
        "We will add 1,500 beds and expect to open half of this capacity next year",
        "We are adding 1,500 beds this year to next year",
        "We will add 1,500 beds over the next three years",
    ],
)
def test_a_number_for_several_periods_is_not_one_years_promise(words):
    turns = [CALL[0], said(2, Role.MANAGEMENT, words)]
    kept, [bad], _ = find(
        count(kind="new beds", quote=words, low=1500, high=1500), turns=turns
    )
    assert kept == [] and "only part" in bad.reason


def test_the_first_half_of_the_year_is_still_one_period():
    words = "We will open 40 new stores in the first half of this year"
    turns = [CALL[0], said(2, Role.MANAGEMENT, words)]
    [p], _, _ = find(
        count(kind="new stores", quote=words, low=40, high=40), turns=turns
    )
    assert p.low == 40


def test_twenty_five_is_not_also_twenty_or_five():
    assert not counted(Decimal(20), "twenty five stores")
    assert not counted(Decimal(5), "twenty five stores")


def test_only_words_that_narrow_it_down_matter():
    assert named("new hospital beds") == ({"beds"}, set())
    assert named("our new Tanishq stores") == ({"stores"}, {"tanishq"})
