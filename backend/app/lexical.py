"""Stable lexical tokens and Qdrant sparse vector weights."""

import re
from collections import Counter
from hashlib import blake2s

from qdrant_client import models

TOKEN_PATTERN = re.compile(r"[^\W_]+(?:-[^\W_]+)*", re.UNICODE)
EQUIPMENT_PATTERN = re.compile(r"\b[A-Z]{1,8}-\d{2,12}[A-Z]{0,4}\b", re.IGNORECASE)
STOP = set(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "given",
        "had",
        "has",
        "how",
        "i",
        "in",
        "is",
        "it",
        "its",
        "me",
        "of",
        "on",
        "or",
        "should",
        "that",
        "the",
        "their",
        "there",
        "these",
        "this",
        "to",
        "use",
        "was",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "would",
        "you",
        "att",
        "av",
        "de",
        "den",
        "det",
        "då",
        "en",
        "ett",
        "för",
        "hur",
        "i",
        "inte",
        "med",
        "och",
        "om",
        "på",
        "som",
        "till",
        "under",
        "vad",
        "var",
        "vem",
        "vilken",
        "vilket",
        "är",
        "ska",
    ]
)


def tokenize(text: str) -> list[str]:
    return TOKEN_PATTERN.findall(text.casefold())


def sparse_vector(text: str, *, query: bool = False) -> models.SparseVector:
    counts = Counter(token for token in tokenize(text) if token not in STOP)
    weights: dict[int, float] = {}
    norm = 1.2 * (0.25 + 0.75 * sum(counts.values()) / 125)
    for token, count in counts.items():
        index = int.from_bytes(blake2s(token.encode(), digest_size=4).digest(), "big")
        weight = 1.0 if query else 2.2 * count / (count + norm)
        weights[index] = max(weight, weights.get(index, 0.0))
    indices = sorted(weights)
    return models.SparseVector(indices=indices, values=[weights[index] for index in indices])
