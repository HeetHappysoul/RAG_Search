import pytest
from common import DOCUMENT, QUESTIONS, is_hit, normalize, numbers_match

from ingest import read_pdf


def test_every_evidence_phrase_is_in_the_document():
    text = normalize(read_pdf(str(DOCUMENT)))
    missing = [
        (item["id"], phrase)
        for item in QUESTIONS["answerable"]
        for phrase in item["evidence"]
        if normalize(phrase) not in text
    ]
    assert missing == []


def test_hit_needs_every_phrase():
    chunks = ["Debt is INR2,500 crores", "ratio is 0.46"]
    assert is_hit(chunks, ["inr2,500 CRORES", "0.46"])
    assert not is_hit(chunks, ["INR2,500 crores", "0.99"])
    assert not is_hit([], ["anything"])


@pytest.mark.parametrize(
    ("answer", "numbers", "expected"),
    [
        ("It was INR 3,419 crores.", ["3,419"], True),
        ("It was 3419.", ["3,419"], True),
        ("It was 113%.", ["13"], False),
        ("Between 20% and 25%.", ["20", "25"], True),
        ("About 20%.", ["20", "25"], False),
    ],
)
def test_numbers_match(answer, numbers, expected):
    assert numbers_match(answer, numbers) is expected
