"""Two ways to split text into chunks. The evaluation compares them."""
import numpy as np


def semantic_chunks(text: str, model, threshold: float = 0.85) -> list[str]:
    """Join neighbouring sentences while their embeddings are similar (the V1-V3 method)."""
    sentences = [s for s in text.split(".") if s.strip()]
    if not sentences:
        return []
    vectors = model.encode(sentences)
    chunks = [sentences[0]]
    for i in range(1, len(sentences)):
        if np.dot(vectors[i - 1], vectors[i]) >= threshold:
            chunks[-1] += "." + sentences[i]
        else:
            chunks.append(sentences[i])
    return chunks


def window_chunks(text: str, size: int = 80, overlap: int = 20) -> list[str]:
    """Fixed windows of words. The overlap stops an answer being cut in half."""
    if not 0 <= overlap < size:
        raise ValueError("overlap must be at least 0 and smaller than size")
    words = text.split()
    last_start = max(1, len(words) - overlap)
    return [
        " ".join(words[i : i + size])
        for i in range(0, last_start, size - overlap)
        if words
    ]
