from datetime import date
from decimal import Decimal as D

import pytest

from tracker.models import Actual, Bound, Metric, Promise, Verdict
from tracker.periods import BadPeriod, clean, end_of
from tracker.verdict import decide, growth

YEAR_END = date(2026, 3, 31)


def promise(metric=Metric.EBITDA_MARGIN, low="11", high=None, bound="exact", **more):
    values = {
        "company": "acme",
        "document": "acme/q1fy26_call",
        "said_on": date(2025, 8, 8),
        "turn": 1,
        "page": 1,
        "speaker": "A Person",
        "quote": "q",
        "metric": metric,
        "low": low,
        "high": high if high is not None else low,
        "unit": "percent",
        "bound": Bound(bound),
        "due": "FY26",
    }
    return Promise(**values | more)


def actual(value=None, unit="percent", **more):
    return Actual(value=value, unit=unit, document="d", page=1, quote="q", **more)


def verdict(p, a, latest=YEAR_END):
    return decide(p, a, latest)[0]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Q1FY2026", "Q1 FY26"),
        ("fy'26", "FY26"),
        ("FY 2025-26", "FY26"),
        ("FY2026", "FY26"),
        ("H2 FY26", "H2 FY26"),
        ("9MFY26", "9M FY26"),
    ],
)
def test_periods_are_cleaned(raw, expected):
    assert clean(raw) == expected


@pytest.mark.parametrize("raw", ["", "next year", "2026", "Q5 FY26", "medium term"])
def test_vague_periods_are_refused(raw):
    with pytest.raises(BadPeriod):
        clean(raw)


@pytest.mark.parametrize(
    ("period", "end"),
    [
        ("Q1 FY26", date(2025, 6, 30)),
        ("Q2 FY26", date(2025, 9, 30)),
        ("Q3 FY26", date(2025, 12, 31)),
        ("Q4 FY26", date(2026, 3, 31)),
        ("FY27", date(2027, 3, 31)),
    ],
)
def test_period_ends(period, end):
    assert end_of(period) == end


def test_afcons_growth_is_missed():
    p = promise(Metric.REVENUE_GROWTH, "20", "25", "range")
    assert growth(D(12322), D(13023)) == D("-5.4")
    assert verdict(p, actual(now="12322", before="13023")) is Verdict.MISSED


def test_beating_a_range_is_kept():
    assert verdict(promise(low="8", high="9", bound="range"), actual("9.6")) == "kept"


@pytest.mark.parametrize(
    ("bound", "value", "expected"),
    [
        ("exact", "10.6", "kept"),  # rounds to 11
        ("exact", "10.4", "missed"),
        ("about", "10.45", "kept"),
        ("about", "10.4", "missed"),
        ("at_least", "10.4", "missed"),
    ],
)
def test_how_much_slack_each_wording_gets(bound, value, expected):
    assert verdict(promise(bound=bound), actual(value)) == expected


def test_a_decimal_promise_gets_less_slack():
    assert verdict(promise(low="4.5"), actual("4.4")) is Verdict.MISSED


def test_a_ceiling_is_missed_from_above():
    p = promise(Metric.NET_DEBT, None, "500", "at_most", unit="inr_crore")
    assert verdict(p, actual("480", "inr_crore")) is Verdict.KEPT
    assert verdict(p, actual("620", "inr_crore")) is Verdict.MISSED


def test_spending_far_less_than_planned_is_missed():
    p = promise(Metric.CAPEX, "1100", bound="about", unit="inr_crore")
    assert verdict(p, actual("1010", "inr_crore")) is Verdict.KEPT
    assert verdict(p, actual("600", "inr_crore")) is Verdict.MISSED
    assert verdict(p, actual("1300", "inr_crore")) is Verdict.MISSED


def test_doubt_is_never_called_missed():
    assert verdict(promise(), None) is Verdict.CANT_TELL
    assert verdict(promise(), actual(None)) is Verdict.CANT_TELL
    assert verdict(promise(), actual("5", "inr_crore")) is Verdict.CANT_TELL
    assert verdict(promise(), actual("5", same_basis=False)) is Verdict.CANT_TELL


def test_a_future_promise_is_not_due_even_with_a_number():
    assert verdict(promise(due="FY27"), actual("2")) is Verdict.NOT_DUE
