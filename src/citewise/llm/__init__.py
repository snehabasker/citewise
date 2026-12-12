"""Answer generators: they draft an answer from numbered sources; the pipeline validates it."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from citewise.chunk import Chunk


@dataclass(frozen=True)
class Source:
    sid: str  # "S1", "S2", ... as shown to the model
    chunk: Chunk


@dataclass
class Draft:
    answer: str
    citations: list[str] = field(default_factory=list)
    answerable: bool = True


class AnswerError(RuntimeError):
    """The generator failed or returned something unusable. The pipeline refuses, never guesses."""


class Answerer(Protocol):
    def draft(self, question: str, sources: list[Source]) -> Draft: ...
