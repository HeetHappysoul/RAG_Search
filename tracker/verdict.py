"""Decides kept, missed, not due or can't tell. Plain arithmetic, no AI."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from tracker.models import GROWTH, PLANS, Actual, Bound, Promise, Unit, Verdict
from tracker.periods import end_of

ABOUT = Decimal("0.05")  # "Around 11%" is kept from 10.45%.
PLAN = Decimal("0.10")  # A spending plan is kept within 10% either way.


def growth(now: Decimal, before: Decimal) -> Decimal:
    if before <= 0:
        raise ValueError("Growth needs a positive earlier amount")
    change = (now - before) / before * 100
    return change.quantize(Decimal("0.1"), ROUND_HALF_UP)


def rounding(value: Decimal) -> Decimal:
    """Half of the last printed digit: 20 allows 0.5, and 4.5 allows 0.05."""
    return Decimal(1).scaleb(min(0, value.as_tuple().exponent)) / 2


def slack(value: Decimal, promise: Promise) -> Decimal:
    part = Decimal(0)
    if promise.metric in PLANS and promise.bound is not Bound.AT_MOST:
        part = PLAN
    elif promise.bound is Bound.ABOUT:
        part = ABOUT
    return max(rounding(value), abs(value) * part)


def show(value: Decimal, unit: Unit) -> str:
    number = f"{value.normalize():,f}"
    return {
        Unit.PERCENT: f"{number}%",
        Unit.INR_CRORE: f"₹{number} crore",
        Unit.USD_MILLION: f"${number} million",
        Unit.COUNT: number,
    }[unit]


def reported(actual: Actual, promise: Promise) -> Decimal | None:
    """The reported number. Growth is worked out here if only amounts were found."""
    if actual.value is not None:
        return actual.value
    if promise.metric in GROWTH and actual.now is not None and actual.before:
        return growth(actual.now, actual.before)
    return None


def decide(
    promise: Promise, actual: Actual | None, latest: date
) -> tuple[Verdict, str]:
    """`latest` is the last day covered by the documents we have."""
    if end_of(promise.due) > latest:
        return Verdict.NOT_DUE, f"{promise.due} isn't over in the filings we have."
    if actual is None:
        return Verdict.CANT_TELL, "No reported number was found in the later filings."
    value = reported(actual, promise)
    if value is None:
        return Verdict.CANT_TELL, "The later filings don't give a usable number."
    if actual.unit is not promise.unit:
        return Verdict.CANT_TELL, "The promise and the result use different units."
    if not actual.same_basis:
        why = actual.note or "The two numbers don't measure the same thing."
        return Verdict.CANT_TELL, why

    low, high = promise.low, promise.high
    got = show(value, actual.unit)
    if low is not None and value < low - slack(low, promise):
        return Verdict.MISSED, f"{got} is below the promised {show(low, promise.unit)}."
    capped = promise.bound is Bound.AT_MOST or promise.metric in PLANS
    if capped and high is not None and value > high + slack(high, promise):
        return (
            Verdict.MISSED,
            f"{got} is above the promised {show(high, promise.unit)}.",
        )
    if low is None and high is None:
        return Verdict.CANT_TELL, "The promise has no usable number."
    return Verdict.KEPT, f"{got} meets the promise."
