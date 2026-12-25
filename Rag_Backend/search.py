"""Keyword search (BM25) and a way to combine two rankings. No extra libraries."""
import math
import re
from collections import Counter, defaultdict

K1 = 1.5
B = 0.75
RRF_K = 60


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9%]+", text.lower())


def keyword_rank(query: str, documents: list[str]) -> list[int]:
    """Return document positions, best BM25 match first."""
    if not documents:
        return []
    docs = [Counter(tokenize(d)) for d in documents]
    lengths = [sum(d.values()) for d in docs]
    average = sum(lengths) / len(docs) or 1
    containing = Counter(word for d in docs for word in d)
    scores = []
    for doc, length in zip(docs, lengths, strict=True):
        score = 0.0
        for word in tokenize(query):
            n = containing[word]
            idf = math.log(1 + (len(docs) - n + 0.5) / (n + 0.5))
            tf = doc[word]
            score += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * length / average))
        scores.append(score)
    return sorted(range(len(docs)), key=lambda i: -scores[i])


def combine(*rankings: list) -> list:
    """Reciprocal rank fusion: items near the top of any list score highest."""
    scores = defaultdict(float)
    for ranking in rankings:
        for position, item in enumerate(ranking, start=1):
            scores[item] += 1 / (RRF_K + position)
    return sorted(scores, key=lambda item: -scores[item])
