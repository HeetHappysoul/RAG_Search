"""Indian fiscal periods: FY26 is April 2025 to March 2026, and Q1 FY26 ends in June."""

import re
from datetime import date, timedelta

PATTERN = re.compile(r"^(?:(Q[1-4]|H[12]|9M)\s+)?FY(\d{2})$")
# Months from the start of the fiscal year to the end of each part of it.
MONTHS = {"Q1": 3, "Q2": 6, "H1": 6, "Q3": 9, "9M": 9, "Q4": 12, "H2": 12, None: 12}


class BadPeriod(ValueError):
    pass


def clean(period: str) -> str:
    """Turn "Q1FY2026", "fy'26" or "FY 2025-26" into "Q1 FY26" or "FY26"."""
    text = re.sub(r"[’'`.]", "", period.upper())
    text = re.sub(r"FY\s*20\d\d\s*[-–/]\s*(?:20)?(\d\d)\b", r"FY\1", text)
    text = re.sub(r"FY\s*(?:20)?(\d\d)\b", r"FY\1", text)
    text = re.sub(r"^(Q[1-4]|H[12]|9M)\s*(?:OF\s+)?(?=FY)", r"\1 ", text.strip())
    if not PATTERN.match(text):
        raise BadPeriod(f"Not a fiscal period: {period!r}")
    return text


def end_of(period: str) -> date:
    """The last day of a period."""
    part, year = PATTERN.match(clean(period)).groups()
    month = 3 + MONTHS[part]
    year = 2000 + int(year) - 1 + (month > 12)
    month = month - 12 if month > 12 else month
    after = date(year + (month == 12), month % 12 + 1, 1)
    return after - timedelta(days=1)


def is_full_year(period: str) -> bool:
    return clean(period).startswith("FY")
