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


MAX_RETRIES = 5  # OpenAI client retries (exponential backoff, honours Retry-After) on 429/5xx


def error_reason(exc: Exception) -> str:
    """Refusal reason for a failed model call. Throttling is kept apart from model errors so
    an eval run that was rate limited can't pass for a model result (docs/eval.md)."""
    text = str(exc)
    if "RateLimitError" in text or "Error code: 429" in text or "rate limit" in text.lower():
        return "rate_limited"
    return "model_error"


class Answerer(Protocol):
    def draft(self, question: str, sources: list[Source]) -> Draft: ...
