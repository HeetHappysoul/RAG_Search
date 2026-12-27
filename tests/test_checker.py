from datetime import date

from test_finder import Script
from test_verdict import promise

from tracker.checker import MAX_ROUNDS, Answer, Step, check_promises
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


def check(ai, *promises, passages=(MARGIN, INCOME), since=None):
    def search_after(day):
        if since is not None:
            since.append(day)
        return lambda query: list(passages)

    return check_promises(ai, "Acme", list(promises), YEAR_END, search_after)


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
    [outcome] = check(Script(Step(answers=[answer])), p)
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
    assert len(ai.asked) == 1
