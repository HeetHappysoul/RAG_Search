from datetime import date
from decimal import Decimal

from test_finder import Script
from test_verdict import promise

from tracker.checker import (
    MAX_ROUNDS,
    Answer,
    Review,
    Reviews,
    Step,
    check_promises,
    printed,
    wrong_sign,
)
from tracker.models import Metric
from tracker.store import Passage

YEAR_END = date(2026, 3, 31)
MARGIN = Passage(
    document="acme/results", n=1, page=2, body="EBITDA margin 11.7% 12.8% FY26 FY25"
)
INCOME = Passage(
    document="acme/results", n=2, page=3, body="Total income 12,322 13,023 FY26 FY25"
)


def good(**changes):
    values = {
        "question": 1,
        "value": "11.7",
        "unit": "percent",
        "passage": "P1",
        "quote": "EBITDA margin 11.7%",
    }
    return Answer(**values | changes)


def around(document, quote):
    return quote


def reviewed(sound, reason=""):
    return Reviews(reviews=[Review(case=1, sound=sound, reason=reason)])


def check(ai, *promises, passages=(MARGIN, INCOME), since=None):
    # Unless a test brings its own second check, it agrees with every verdict.
    cases = range(1, len(promises) + 1)
    ai.answers.append(
        Reviews(reviews=[Review(case=n, sound=True, reason="") for n in cases])
    )

    def search_after(day):
        if since is not None:
            since.append(day)
        return lambda query: list(passages)

    return check_promises(ai, "Acme", list(promises), YEAR_END, search_after, around)


def test_a_quoted_answer_becomes_a_verdict():
    [outcome] = check(Script(Step(answers=[good()])), promise())
    assert outcome.verdict == "kept"
    assert (outcome.actual.page, outcome.actual.document) == (2, "acme/results")


def test_growth_is_worked_out_by_code():
    answer = good(
        value=None,
        passage="P2",
        quote="Total income 12,322",
        now="12322",
        before="13023",
        before_quote="13,023",
    )
    p = promise(Metric.REVENUE_GROWTH, "20", "25", "range")
    [outcome] = check(Script(Step(answers=[answer]), reviewed(True)), p)
    assert outcome.verdict == "missed"
    assert "-5.4%" in outcome.reason


def test_an_invented_quote_is_sent_back_with_the_reason():
    ai = Script(
        Step(answers=[good(quote="EBITDA margin 14%", value="14")]),
        Step(answers=[good()]),
    )
    [outcome] = check(ai, promise())
    assert outcome.verdict == "kept"
    assert "the quote isn't in that passage" in ai.asked[1]


def test_a_value_that_is_not_in_the_quote_is_refused():
    wrong = Step(answers=[good(value="9")])
    [outcome] = check(Script(*[wrong] * MAX_ROUNDS), promise())
    assert outcome.verdict == "cant_tell"


def test_the_agent_can_ask_for_another_search():
    ai = Script(
        Step(answers=[Answer(question=1, searches=["operating margin FY26"])]),
        Step(answers=[good()]),
    )
    [outcome] = check(ai, promise())
    assert outcome.searches[-1] == "operating margin FY26"
    assert outcome.verdict == "kept"


def test_the_agent_stops_when_it_goes_round_in_circles():
    same = Step(answers=[Answer(question=1, searches=["again"])])
    ai = Script(*[same] * 10)
    [outcome] = check(ai, promise())
    assert outcome.verdict == "cant_tell"
    assert len(ai.asked) == 2


def test_the_agent_never_passes_its_limit():
    steps = [
        Step(answers=[Answer(question=1, searches=[f"try {i}"])]) for i in range(9)
    ]
    ai = Script(*steps)
    check(ai, promise())
    assert len(ai.asked) == MAX_ROUNDS


def test_future_promises_never_reach_the_ai():
    ai = Script()
    [outcome] = check(ai, promise(due="FY27"))
    assert outcome.verdict == "not_due"
    assert ai.asked == []


def test_only_filings_after_the_deadline_are_searched():
    since = []
    check(Script(Step(answers=[good()])), promise(), since=since)
    assert since == [date(2026, 4, 1)]


def test_two_calls_with_one_target_share_one_search():
    later = promise(document="acme/q2fy26_call", low="12")
    ai = Script(Step(answers=[good()]))
    assert [o.verdict for o in check(ai, promise(), later)] == ["kept", "kept"]
    assert len(ai.asked) == 2  # One search and one second check, for both promises.


CASH = Passage(
    document="acme/results", n=3, page=4, body="Cash flow from investing -402"
)


def test_cash_flow_is_not_accepted_as_capital_spending():
    answer = good(value="402", unit="inr_crore", quote="Cash flow from investing -402")
    p = promise(Metric.CAPEX, "1100", bound="about", unit="inr_crore")
    ai = Script(*[Step(answers=[answer])] * MAX_ROUNDS)
    [outcome] = check(ai, p, passages=[CASH])
    assert outcome.verdict == "cant_tell"
    assert "must include the words or row label" in ai.asked[1]


def test_a_doubtful_miss_becomes_cant_tell():
    ai = Script(
        Step(answers=[good()]), reviewed(False, "It is a quarter, not the year.")
    )
    [outcome] = check(ai, promise(low="15"))
    assert (outcome.verdict, outcome.reason) == (
        "cant_tell",
        "It is a quarter, not the year.",
    )


def test_a_miss_needs_the_second_check_to_answer():
    ai = Script(Step(answers=[good()]), Reviews(reviews=[]))
    assert check(ai, promise(low="15"))[0].verdict == "cant_tell"


TABLE = "Particulars Q4 FY26 FY26 FY25\nRevenue from Operations 2,614 11,948 12,548"


def test_a_table_row_may_be_quoted_without_the_columns_between():
    assert printed("Revenue from Operations 11,948", TABLE) == TABLE.splitlines()[1]
    assert printed("Revenue from Operations 11,949", TABLE) is None
    assert printed("11,948 Revenue from Operations", TABLE) is None


def test_a_wrong_label_is_repaired_only_for_a_long_real_quote():
    ai = Script(Step(answers=[good(passage="acme/results, page 2")]))
    assert check(ai, promise())[0].actual.page == 2
    short = Step(answers=[good(passage="P9", quote="11.7%")])
    [outcome] = check(Script(*[short] * MAX_ROUNDS), promise())
    assert outcome.verdict == "cant_tell"


def test_a_fall_is_not_read_as_growth():
    for quote in ("Total Income 12,322 -5.4%", "it declined by 5.4%", "(5.4)%"):
        assert wrong_sign(Decimal("5.4"), quote)
        assert not wrong_sign(Decimal("-5.4"), quote)
    for quote in ("revenue grew 5.4%", "Growth 5.4% -2.1%", "up 5.4%, costs lower"):
        assert not wrong_sign(Decimal("5.4"), quote)
        assert wrong_sign(Decimal("-5.4"), quote)


def test_a_doubtful_kept_becomes_cant_tell_too():
    ai = Script(Step(answers=[good()]), reviewed(False, "Only one segment."))
    [outcome] = check(ai, promise())
    assert (outcome.verdict, outcome.reason) == ("cant_tell", "Only one segment.")
