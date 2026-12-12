"""Tokenization shared by the local index, the coverage gate and the extractive answerer."""

from __future__ import annotations

import re

_TOKEN = re.compile(r"[a-z0-9]+(?:[.,:][0-9]+)*")

# English function words plus words that appear in almost every question about this corpus
# and so carry no evidence ("policy", "company", "northwind", question words, modal verbs).
STOPWORDS = frozenset(
    """
    a about above after again all am an and any are as at be been before being below between
    both but by can could did do does doing down during each few for from further had has have
    having he her here hers him his how i if in into is it its itself just me more most my no
    nor not of off on once only or other our ours out over own same she should so some such
    than that the their theirs them then there these they this those through to too under until
    up very was we were what when where which while who whom why will with would you your yours
    much many get got need needs allowed allow use using must may per each every
    policy policies company northwind employee employees i'm someone
    """.split()
)


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def _stem(token: str) -> str:
    # A deliberately tiny stemmer: enough for plural/verb forms in policy text.
    for suffix in ("ing", "ies", "es", "ed", "s"):
        if len(token) > len(suffix) + 2 and token.endswith(suffix):
            return token[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return token


def terms(text: str) -> list[str]:
    """Content terms: tokens without stopwords, lightly stemmed."""
    return [_stem(t) for t in tokenize(text) if t not in STOPWORDS]


def coverage(query: str, text: str) -> float:
    """Share of the query's distinct content terms that occur in `text` (0..1)."""
    q = set(terms(query))
    if not q:
        return 0.0
    return len(q & set(terms(text))) / len(q)
