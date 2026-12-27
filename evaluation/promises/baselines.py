"""Two simpler systems to beat. Both get the same verdict maths as the real one."""

import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "Rag_Backend")]

from tracker.checker import NAMES, WORDING
from tracker.finder import Found, FoundList
from tracker.llm import Number
from tracker.models import (
    LABELS,
    UNITS,
    Actual,
    Bound,
    Metric,
    Outcome,
    Promise,
    Unit,
)
from tracker.periods import BadPeriod, clean, end_of
from tracker.transcript import read_pages
from tracker.verdict import decide

FUTURE = re.compile(
    r"guid|target|expect|confident|aim|plan|will be|hope", re.IGNORECASE
)
PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent)")
CRORE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*crore")


def promise(document, metric, low, high, unit, due, quote, bound="range") -> Promise:
    return Promise(
        company=document.company,
        document=document.id,
        said_on=document.said_on,
        turn=0,
        page=0,
        speaker="",
        quote=quote,
        metric=metric,
        low=low,
        high=high,
        unit=unit,
        bound=bound,
        due=due,
    )


# --- 1. Keyword rules: no AI at all ---


def numbers(sentence: str, metric: Metric) -> list[Decimal]:
    pattern = PERCENT if UNITS[metric] == {Unit.PERCENT} else CRORE
    return [Decimal(n.replace(",", "")) for n in pattern.findall(sentence)]


def keyword_system(documents, latest: date) -> list[Outcome]:
    results = {}
    for document, path in documents:
        if document.kind != "results":
            continue
        for line in "\n".join(read_pages(str(path))).splitlines():
            for metric in Metric:
                if (
                    metric not in results
                    and re.search(NAMES[metric], line, re.IGNORECASE)
                    and (found := numbers(line, metric))
                ):
                    results[metric] = (found[0], document.id, line)

    outcomes = {}
    for document, path in documents:
        if document.kind != "call":
            continue
        text = " ".join(" ".join(read_pages(str(path))).split())
        for sentence in re.split(r"(?<=[.?!])\s+", text):
            if not FUTURE.search(sentence):
                continue
            named = re.search(r"FY\s*['’]?\s*(?:20)?(\d\d)\b", sentence)
            due = f"FY{named[1]}" if named else f"FY{clean(document.period)[-2:]}"
            for metric in Metric:
                if metric in (Metric.UNITS_ADDED, Metric.REVENUE):
                    continue
                if not re.search(NAMES[metric], sentence, re.IGNORECASE):
                    continue
                found = numbers(sentence, metric)
                if not found or end_of(due) < document.said_on:
                    continue
                unit = (
                    Unit.PERCENT if UNITS[metric] == {Unit.PERCENT} else Unit.INR_CRORE
                )
                p = promise(
                    document,
                    metric,
                    min(found[:2]),
                    max(found[:2]),
                    unit,
                    due,
                    sentence,
                )
                got = results.get(metric)
                actual = got and Actual(
                    value=got[0], unit=unit, document=got[1], page=0, quote=got[2]
                )
                verdict, reason = decide(p, actual, latest)
                outcomes.setdefault(
                    p.key,
                    Outcome(promise=p, verdict=verdict, reason=reason, actual=actual),
                )
    return list(outcomes.values())


# --- 2. The old RAG_Search: one document at a time, top 5 passages for each question ---

ASK_PROMISES = """From these passages of one Indian company's earnings call, list the numeric promises (guidance, targets, plans) that management made for the whole company and a future or current fiscal period. Answer using ONLY the passages. Use only the metric in each question's heading. List each metric and period once. Set turn to 0. FY26 ends in March 2026, and "this year" is the fiscal year of the call. Give due as FY26 or Q4 FY26. Convert billion and million rupees to crore. If a passage holds no promise, list nothing for it."""

ASK_RESULTS = """From these passages of one Indian company's results document, give the number it reported for each metric and the period FY26 (the full year to March 2026). Answer using ONLY the passages. Convert billion and million rupees to crore. Growth is year on year. If the passages don't hold the number, leave value empty."""


class Reported(BaseModel):
    metric: Metric
    value: Number = None
    unit: Unit
    quote: str = ""


class ReportedList(BaseModel):
    results: list[Reported] = Field(default_factory=list)


def old_rag_system(documents, latest: date, ai, model, reranker) -> list[Outcome]:
    import chromadb

    from chunking import window_chunks
    from ingest import store_chunks
    from retrieve import search

    company = documents[0][0]
    collection = chromadb.EphemeralClient().get_or_create_collection(
        f"old-{company.company}"
    )
    for document, path in documents:
        chunks = window_chunks("\n".join(read_pages(str(path))))
        store_chunks(collection, model, chunks, document.id)

    def passages(document, question):
        blocks = []
        for metric in Metric:
            found = search(
                collection,
                model,
                question.format(name=LABELS[metric], words=WORDING[metric]),
                5,
                "rerank",
                reranker=reranker,
                source=document.id,
            )
            blocks.append(f"## {metric}: {LABELS[metric]}\n" + "\n---\n".join(found))
        return (
            f"Company: {document.name}, {document.period}, {document.said_on}\n\n"
            + ("\n\n".join(blocks))
        )

    results = {}
    for document, _ in documents:
        if document.kind == "results":
            content = passages(document, "What was {name} for the full year FY26?")
            for r in ai.ask(ASK_RESULTS, content, ReportedList).results:
                if r.value is not None:
                    results[r.metric] = Actual(
                        value=r.value,
                        unit=r.unit,
                        document=document.id,
                        page=0,
                        quote=r.quote,
                    )

    calls = [d for d, _ in documents if d.kind == "call"]
    question = "What guidance did management give for {name}?"
    contents = [passages(d, question) for d in calls]
    with ThreadPoolExecutor(4) as pool:
        answers = pool.map(lambda c: ai.ask(ASK_PROMISES, c, FoundList), contents)

    outcomes = {}
    for document, answer in zip(calls, answers, strict=True):
        for f in answer.promises:
            p = usable(document, f)
            if p is None:
                continue
            actual = results.get(p.metric) if p.due == "FY26" else None
            verdict, reason = decide(p, actual, latest)
            outcomes.setdefault(
                p.key, Outcome(promise=p, verdict=verdict, reason=reason, actual=actual)
            )
    return list(outcomes.values())


def usable(document, f: Found) -> Promise | None:
    try:
        due = clean(f.due)
    except BadPeriod:
        return None
    if end_of(due) < document.said_on or not f.whole_company:
        return None
    if f.low is None and f.high is None:
        return None
    return promise(
        document, f.metric, f.low, f.high, f.unit, due, f.quote, Bound(f.bound)
    )
