from datetime import date

import pytest

from tracker.finder import (
    Audit,
    Found,
    FoundList,
    Removal,
    find_promises,
    hints,
    numbers_in,
    supported,
)
from tracker.llm import Usage
from tracker.models import Role, Turn

SAID = date(2025, 8, 8)
TURNS = [
    Turn(n=1, page=2, speaker="Host", role=Role.MODERATOR, text="Welcome."),
    Turn(
        n=2,
        page=3,
        speaker="Boss",
        role=Role.MANAGEMENT,
        text="We are confi dent of annual turnover growth of 20% to 25% this year.",
    ),
    Turn(
        n=3,
        page=4,
        speaker="Asha",
        role=Role.ANALYST,
        text="So your order flow guidance for the full year is INR20,000 crores?",
    ),
    Turn(n=4, page=4, speaker="Boss", role=Role.MANAGEMENT, text="Yes, that is right."),
]


class Script:
    """Stands in for the AI: returns the answers it was given, in order."""

    def __init__(self, *answers):
        self.answers, self.asked, self.usage = list(answers), [], Usage()

    def ask(self, rules, content, shape):
        self.asked.append(content)
        return self.answers.pop(0)


def suggestion(**changes):
    values = {
        "turn": 2,
        "covers": "whole company",
        "whole_company": True,
        "quote": "annual turnover growth of 20% to 25%",
        "metric": "revenue_growth",
        "low": 20,
        "high": 25,
        "unit": "percent",
        "bound": "range",
        "due": "FY26",
    }
    return Found(**values | changes)


def find(*found, audit=None):
    ai = Script(FoundList(promises=list(found)), audit or Audit())
    return find_promises(ai, "Acme", "acme/q1", SAID, "Q1 FY26", TURNS)


def test_a_good_promise_keeps_its_speaker_and_page():
    [promise], dropped = find(suggestion())
    assert (promise.speaker, promise.page, dropped) == ("Boss", 3, [])


def test_a_stray_space_in_the_pdf_does_not_break_the_quote():
    kept, _ = find(
        suggestion(quote="We are confident of annual turnover growth of 20% to 25%")
    )
    assert len(kept) == 1


ORDERS = {
    "metric": "order_inflow",
    "low": 20000,
    "high": 20000,
    "unit": "inr_crore",
    "bound": "exact",
    "quote": "order flow guidance for the full year is INR20,000 crores",
}


def test_management_can_confirm_an_analysts_number():
    [promise], _ = find(suggestion(turn=4, asked_in=3, **ORDERS))
    assert (promise.speaker, promise.turn) == ("Boss", 3)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"quote": "annual turnover growth of 30% to 35%"}, "quote isn't in"),
        ({"high": 30}, "number isn't in the quote"),
        ({"low": 25, "high": 20}, "upside down"),
        ({"low": None, "high": None}, "no number"),
        ({"due": "medium term"}, "no clear deadline"),
        ({"due": "FY25"}, "already over"),
        ({"whole_company": False, "covers": "cables"}, "part of the company: cables"),
        ({"unit": "count"}, "wrong unit"),
        ({"turn": 99, "quote": "20% to 25%"}, "no such turn"),
        ({"turn": 3, **ORDERS}, "not said by management"),
    ],
)
def test_bad_suggestions_are_dropped_with_a_reason(changes, reason):
    kept, [bad] = find(suggestion(**changes))
    assert kept == []
    assert reason in bad.reason


def test_a_miscounted_turn_is_repaired():
    [promise], _ = find(suggestion(turn=4))
    assert promise.turn == 2


def test_the_same_promise_twice_in_a_call_counts_once():
    kept, _ = find(suggestion(), suggestion())
    assert len(kept) == 1


def test_numbers_survive_indian_commas_and_unit_changes():
    assert numbers_in("INR1, 100 crores and 1,02,345") == {1100, 102345}
    assert supported(439, "Rs 4.39 billion")
    assert not supported(440, "Rs 4.39 billion")


def test_the_second_pass_can_add_and_remove():
    orders = suggestion(turn=4, asked_in=3, **ORDERS)
    audit = Audit(add=[orders], remove=[Removal(entry=1, reason="only cables")])
    [promise], [gone] = find(suggestion(), audit=audit)
    assert promise.metric == "order_inflow"
    assert gone.reason == "second pass: only cables"


def test_what_the_second_pass_adds_is_checked_too():
    kept, [bad] = find(audit=Audit(add=[suggestion(high=99)]))
    assert kept == []
    assert "number isn't in the quote" in bad.reason


def test_the_second_pass_sees_a_question_with_its_answer():
    assert [t.n for t in hints(TURNS)] == [2, 3, 4]


def turn(n, role, text):
    return Turn(n=n, page=1, speaker=role.title(), role=role, text=text)


def test_the_second_pass_sees_a_short_answer_with_its_question():
    call = [
        turn(1, Role.ANALYST, "Hello. " * 3),
        turn(2, Role.ANALYST, "What would be your debt by the end of the year?"),
        turn(3, Role.MODERATOR, "Please go ahead."),
        turn(4, Role.MANAGEMENT, "Around INR5,000 crores."),
        turn(5, Role.MANAGEMENT, "We opened in 1998. " + "It was a good day. " * 20),
    ]
    assert [t.n for t in hints(call)] == [2, 4]


def test_the_second_pass_always_sees_the_turns_on_the_list():
    long = turn(1, Role.MANAGEMENT, "Fifteen percent, yes. " + "Thank you all. " * 30)
    assert hints([long]) == []
    assert hints([long], listed={1}) == [long]


def test_the_list_reaches_the_second_pass_with_its_turns():
    ai = Script(FoundList(promises=[suggestion()]), Audit())
    find_promises(ai, "Acme", "acme/q1", SAID, "Q1 FY26", TURNS)
    assert "[2] MANAGEMENT Boss" in ai.asked[1].split("PASSAGES")[1]
