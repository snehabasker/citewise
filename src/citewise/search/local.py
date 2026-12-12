"""In-memory BM25 over chunks: the offline baseline Azure AI Search has to beat."""

from __future__ import annotations

import math
from collections import Counter

from citewise.chunk import Chunk
from citewise.search import Hit
from citewise.text import terms


class LocalBM25:
    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75):
        if not chunks:
            raise ValueError("cannot index an empty corpus")
        self.chunks = chunks
        self.k1, self.b = k1, b
        self._tf = [Counter(terms(c.indexed_text())) for c in chunks]
        self._len = [sum(tf.values()) for tf in self._tf]
        self._avg = sum(self._len) / len(self._len)
        df: Counter[str] = Counter()
        for tf in self._tf:
            df.update(tf.keys())
        n = len(chunks)
        self._idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, query: str, k: int) -> list[Hit]:
        q = set(terms(query))
        if not q or k <= 0:
            return []
        scored: list[tuple[float, int]] = []
        for i, tf in enumerate(self._tf):
            s = 0.0
            norm = self.k1 * (1 - self.b + self.b * self._len[i] / self._avg)
            for t in q:
                f = tf.get(t)
                if f:
                    s += self._idf[t] * f * (self.k1 + 1) / (f + norm)
            if s > 0:
                scored.append((s, i))
        scored.sort(key=lambda x: (-x[0], self.chunks[x[1]].id))
        return [Hit(self.chunks[i], s) for s, i in scored[:k]]
