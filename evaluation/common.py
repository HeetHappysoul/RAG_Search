import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Rag_Backend"))

QUESTIONS = json.loads((ROOT / "evaluation" / "questions.json").read_text("utf-8"))
DOCUMENT = ROOT / QUESTIONS["document"]
RESULTS = ROOT / "evaluation" / "results"


def question_sets() -> dict[str, dict]:
    """The practice questions, plus every unseen set in evaluation/unseen/."""
    unseen = sorted((ROOT / "evaluation" / "unseen").glob("*.json"))
    return {"practice": QUESTIONS} | {
        p.stem: json.loads(p.read_text("utf-8")) for p in unseen
    }


def normalize(text: str) -> str:
    """Ignore case, punctuation and line breaks when comparing text."""
    return " ".join(re.findall(r"[a-z0-9%]+", text.lower()))


def is_hit(chunks: list[str], evidence: list[str]) -> bool:
    """True only if every evidence phrase is inside one of the retrieved chunks."""
    clean = [f" {normalize(c)} " for c in chunks]
    return all(any(f" {normalize(e)} " in c for c in clean) for e in evidence)


def numbers_match(answer: str, numbers: list[str]) -> bool:
    """True if every expected number appears in the answer as a whole number."""
    found = {
        n.rstrip(".").replace(",", "") for n in re.findall(r"\d[\d,]*\.?\d*", answer)
    }
    return all(n.replace(",", "") in found for n in numbers)
