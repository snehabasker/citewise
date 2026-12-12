"""Retrieval backends share one interface so the answer pipeline and evals don't fork."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from citewise.chunk import Chunk


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


class Searcher(Protocol):
    def search(self, query: str, k: int) -> list[Hit]: ...
