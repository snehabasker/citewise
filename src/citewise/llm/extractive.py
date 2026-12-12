"""Offline answerer: returns the best-matching source sentence verbatim.

It cannot paraphrase or combine sources, which makes it a floor for the LLM, and a
zero-cost fallback that can never hallucinate (every word is copied from a cited chunk).
"""

from __future__ import annotations

import re

from citewise.llm import Draft, Source
from citewise.text import coverage

_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


class ExtractiveAnswerer:
    def __init__(self, min_sentence_coverage: float = 0.34):
        self.min_sentence_coverage = min_sentence_coverage

    def draft(self, question: str, sources: list[Source]) -> Draft:
        best: tuple[float, int, str, str] | None = None
        for rank, src in enumerate(sources):
            for sentence in _SENTENCE.split(" ".join(src.chunk.text.split())):
                # Section heading counts as context for the sentence ("Hotels" + "180 euro").
                score = coverage(question, f"{src.chunk.section} {sentence}")
                key = (score, -rank)
                if best is None or key > (best[0], best[1]):
                    best = (score, -rank, sentence, src.sid)
        if best is None or best[0] < self.min_sentence_coverage:
            return Draft("The policy documents do not answer this question.", [], False)
        return Draft(f"{best[2]} [{best[3]}]", [best[3]], True)
