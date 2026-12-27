"""The shapes of the data. Everything the AI returns has to fit one of these."""

from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field


class Metric(StrEnum):
    REVENUE_GROWTH = "revenue_growth"
    REVENUE = "revenue"
    EBITDA_MARGIN = "ebitda_margin"
    EBIT_MARGIN = "ebit_margin"
    PAT_MARGIN = "pat_margin"
    VOLUME_GROWTH = "volume_growth"
    ORDER_INFLOW = "order_inflow"
    ORDER_BOOK = "order_book"
    CAPEX = "capex"
    NET_DEBT = "net_debt"
    UNITS_ADDED = "units_added"


LABELS = {
    Metric.REVENUE_GROWTH: "Revenue growth",
    Metric.REVENUE: "Revenue",
    Metric.EBITDA_MARGIN: "EBITDA margin",
    Metric.EBIT_MARGIN: "EBIT margin",
    Metric.PAT_MARGIN: "Net profit margin",
    Metric.VOLUME_GROWTH: "Volume growth",
    Metric.ORDER_INFLOW: "New orders",
    Metric.ORDER_BOOK: "Order book",
    Metric.CAPEX: "Capital spending",
    Metric.NET_DEBT: "Net debt",
    Metric.UNITS_ADDED: "New stores or sites",
}
GROWTH = {Metric.REVENUE_GROWTH, Metric.VOLUME_GROWTH}
# For these, spending or owing the planned amount is the promise, not beating it.
PLANS = {Metric.CAPEX, Metric.NET_DEBT}


class Unit(StrEnum):
    PERCENT = "percent"
    INR_CRORE = "inr_crore"
    USD_MILLION = "usd_million"
    COUNT = "count"


_MONEY = {Unit.INR_CRORE, Unit.USD_MILLION}
UNITS = {m: {Unit.PERCENT} for m in Metric} | {
    Metric.REVENUE: _MONEY,
    Metric.ORDER_INFLOW: _MONEY,
    Metric.ORDER_BOOK: _MONEY,
    Metric.CAPEX: _MONEY,
    Metric.NET_DEBT: _MONEY,
    Metric.UNITS_ADDED: {Unit.COUNT},
}


class Bound(StrEnum):
    """How the number was worded."""

    RANGE = "range"  # "20% to 25%"
    EXACT = "exact"  # "20%"
    ABOUT = "about"  # "around 20%"
    AT_LEAST = "at_least"  # "more than 20%"
    AT_MOST = "at_most"  # "below 500 crores"


class Role(StrEnum):
    MANAGEMENT = "management"
    ANALYST = "analyst"
    MODERATOR = "moderator"
    UNKNOWN = "unknown"


class Turn(BaseModel):
    """One person speaking, until someone else does."""

    n: int
    page: int
    speaker: str
    role: Role
    text: str


class Promise(BaseModel):
    """One number that management said the whole company would reach."""

    company: str
    document: str
    said_on: date
    turn: int
    page: int
    speaker: str
    quote: str
    confirmed: bool = False  # An analyst said these words and management agreed.
    metric: Metric
    low: Decimal | None = None
    high: Decimal | None = None
    unit: Unit
    bound: Bound
    due: str
    basis: str = ""

    @property
    def key(self) -> str:
        return f"{self.document}#{self.metric}#{self.due}"


class Actual(BaseModel):
    """The number that was later reported, and where it is printed."""

    value: Decimal | None = None
    unit: Unit
    document: str
    page: int
    quote: str
    # Only when growth has to be worked out from two amounts.
    now: Decimal | None = None
    before: Decimal | None = None
    before_quote: str = ""
    same_basis: bool = True
    note: str = ""


class Verdict(StrEnum):
    KEPT = "kept"
    MISSED = "missed"
    NOT_DUE = "not_due"
    CANT_TELL = "cant_tell"


class Outcome(BaseModel):
    promise: Promise
    verdict: Verdict
    reason: str
    actual: Actual | None = None
    searches: list[str] = Field(default_factory=list)
