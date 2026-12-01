"""Fuzzy string matching helpers (rapidfuzz with stdlib difflib fallback)."""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Iterable


def similarity_score(a: str, b: str) -> float:
    """Return a 0..100 similarity score between two strings."""
    left = a.strip().lower()
    right = b.strip().lower()
    if not left or not right:
        return 0.0
    if left == right:
        return 100.0

    try:
        from rapidfuzz import fuzz

        return float(fuzz.WRatio(left, right))
    except ImportError:
        return SequenceMatcher(None, left, right).ratio() * 100.0


def best_fuzzy_match(
    query: str,
    choices: Iterable[str],
    min_score: float = 65.0,
) -> tuple[str | None, float]:
    """Return (best_choice, score) from choices if score >= min_score."""
    best_item: str | None = None
    best_score = 0.0

    for item in choices:
        score = similarity_score(query, item)
        if score > best_score:
            best_score = score
            best_item = item

    if best_item is not None and best_score >= min_score:
        return best_item, best_score
    return None, best_score
