"""Downloads the filings of the test set from the companies' own sites.

python evaluation/promises/get_filings.py blind2 --to filings

Needs only Python. Every file is checked against the SHA-256 in filings.json, so you know
that you have the same PDF the answer key was written from.
"""

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

LISTING = Path(__file__).resolve().parent / "filings.json"
BIGGEST = 60 * 1024 * 1024
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; filing-download)"}


def problem_with(data: bytes, sha256: str) -> str:
    if not data.startswith(b"%PDF"):
        return "not a PDF, so the link has probably moved"
    if sha256 and hashlib.sha256(data).hexdigest() != sha256:
        return "a different file from the one the key was written from"
    return ""


def get(url: str) -> bytes:
    if not url.startswith("https://"):
        raise ValueError("only https links are allowed")
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(BIGGEST + 1)
    if len(data) > BIGGEST:
        raise ValueError("the file is too big")
    return data


def main() -> int:
    listed = json.loads(LISTING.read_text("utf-8"))
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("set", choices=sorted({c["set"] for c in listed}))
    parser.add_argument("--to", type=Path, default=Path("filings"))
    parser.add_argument("--company", action="append", help="only this one")
    options = parser.parse_args()

    failed = 0
    for company in listed:
        slug = company["slug"]
        if company["set"] != options.set:
            continue
        if options.company and slug not in options.company:
            continue
        for d in company["documents"]:
            path = options.to / slug / f"{d['id']}.pdf"
            name = f"{slug}/{d['id']}"
            if path.exists():
                bad = problem_with(path.read_bytes(), d["sha256"])
                print(f"{name}: {bad or 'already here'}")
                failed += bool(bad)
                continue
            try:
                data = get(d["url"])
                bad = problem_with(data, d["sha256"])
            except (OSError, ValueError) as error:
                bad = str(error)
            if bad:
                print(f"{name}: FAILED, {bad}\n  {d['url']}")
                failed += 1
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            print(f"{name}: saved")
            time.sleep(1)  # These are small company sites, so go gently.
    print(f"\n{failed} problems" if failed else "\nAll files are here and match.")
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
