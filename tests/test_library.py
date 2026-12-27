import hashlib

import pytest

from tracker.library import WrongFile, check_file
from tracker.store import Document


def listed(data):
    return Document(
        id="acme/q1",
        company="acme",
        name="Acme",
        kind="call",
        period="Q1 FY26",
        said_on="2025-08-01",
        url="https://example.com/q1.pdf",
        sha256=hashlib.sha256(data).hexdigest(),
    )


def test_only_the_listed_file_is_accepted(tmp_path):
    path = tmp_path / "q1.pdf"
    with pytest.raises(WrongFile, match="missing. Download it from https"):
        check_file(listed(b"right"), path)
    path.write_bytes(b"right")
    check_file(listed(b"right"), path)
    path.write_bytes(b"another version")
    with pytest.raises(WrongFile, match="isn't the file in the list"):
        check_file(listed(b"right"), path)
