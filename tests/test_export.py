import json
from datetime import date
from decimal import Decimal

from evaluation.promises.score import agreed
from tracker.export import export, said
from tracker.models import Actual, Metric, Outcome, Promise, Verdict


def outcome():
    promise = Promise(
        company="Acme Limited",
        document="acme/q1",
        said_on=date(2025, 8, 1),
        turn=2,
        page=3,
        speaker="A Person",
        quote="growth of 20% to 25% this year",
        metric=Metric.REVENUE_GROWTH,
        low=Decimal(20),
        high=Decimal(25),
        unit="percent",
        bound="range",
        due="FY26",
    )
    actual = Actual(
        value=None,
        unit="percent",
        document="acme/results",
        page=9,
        quote="Revenue 11,948 12,548",
        now=Decimal(11948),
        before=Decimal(12548),
    )
    return Outcome(
        promise=promise, verdict=Verdict.MISSED, reason="below", actual=actual
    )


class OneCompany:
    def documents(self):
        base = {"company": "acme", "name": "Acme Limited", "sector": "", "url": ""}
        day = date(2025, 8, 1)
        return [
            base | {"id": i, "kind": k, "period": "Q1 FY26", "said_on": day}
            for i, k in (("acme/q1", "call"), ("acme/results", "results"))
        ]

    def outcomes(self):
        return [outcome()]


def test_the_page_gets_both_quotes_and_the_worked_out_growth(tmp_path):
    out = tmp_path / "site" / "data.json"
    assert export(OneCompany(), out, [tmp_path / "none.json"]) == (1, 0)
    data = json.loads(out.read_text("utf-8"))
    [company] = data["companies"]
    [row] = company["promises"]
    assert row["promised"] == "20% to 25%"
    assert row["reported"] == "-4.8%"
    assert row["worked_out"] == "11,948 and 12,548"
    assert row["promise"]["page"] == 3
    assert row["result"]["document"] in company["documents"]
    assert (row["low"], row["high"], row["value"]) == (20, 25, -4.8)
    assert data["tests"] == []


def test_how_a_promise_is_worded():
    p = outcome().promise
    assert said(p.model_copy(update={"high": None, "bound": "at_least"})) == (
        "at least 20%"
    )
    assert said(p.model_copy(update={"high": p.low, "bound": "about"})) == "around 20%"


def test_a_result_that_the_key_disagrees_with_is_left_out(tmp_path):
    entry = {"call": "q1", "metric": "revenue_growth", "due": "FY26", "low": 20}
    key = tmp_path / "acme.json"

    def results(**changes):
        promises = [entry | {"high": 25, "verdict": "missed"} | changes]
        key.write_text(json.dumps({"company": "acme", "promises": promises}), "utf-8")
        return len(agreed([outcome()], key))

    assert results() == 1
    assert results(low=5, high=5) == 0
    assert results(verdict="kept") == 0
    assert results(due="FY27") == 0
