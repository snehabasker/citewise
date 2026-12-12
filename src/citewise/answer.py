"""The grounded-answer pipeline: retrieve -> gate -> draft -> validate citations.

Fail closed: no evidence, an unusable model reply, or an answer without a valid citation all
become a refusal with a machine-readable reason, never an uncited answer.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from citewise.llm import Answerer, AnswerError, Source
from citewise.search import Searcher
from citewise.text import coverage

REFUSAL_TEXT = "I can't answer that from the policy documents."


@dataclass(frozen=True)
class Citation:
    sid: str
    chunk_id: str
    doc_title: str
    section: str
    source: str


@dataclass
class Answer:
    question: str
    text: str
    refused: bool
    reason: str | None = None
    citations: list[Citation] = field(default_factory=list)
    retrieved: list[str] = field(default_factory=list)
    dropped_citations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def ask(
    question: str,
    searcher: Searcher,
    answerer: Answerer,
    top_k: int = 5,
    min_coverage: float = 0.5,
) -> Answer:
    question = question.strip()
    if not question:
        return Answer(question, REFUSAL_TEXT, True, "empty_question")
    hits = searcher.search(question, top_k)
    retrieved = [h.chunk.id for h in hits]
    if not hits:
        return Answer(question, REFUSAL_TEXT, True, "no_results", retrieved=retrieved)
    best = max(coverage(question, h.chunk.indexed_text()) for h in hits)
    if best < min_coverage:
        return Answer(question, REFUSAL_TEXT, True, "low_coverage", retrieved=retrieved)

    sources = [Source(f"S{i}", h.chunk) for i, h in enumerate(hits, start=1)]
    by_sid = {s.sid: s for s in sources}
    try:
        draft = answerer.draft(question, sources)
    except AnswerError:
        return Answer(question, REFUSAL_TEXT, True, "model_error", retrieved=retrieved)

    valid: list[str] = []
    dropped: list[str] = []
    for sid in draft.citations:
        sid = sid.strip().strip("[]")
        if sid in by_sid and sid not in valid:
            valid.append(sid)
        elif sid not in by_sid:
            dropped.append(sid)

    if not draft.answerable:
        return Answer(question, draft.answer or REFUSAL_TEXT, True, "not_in_sources",
                      retrieved=retrieved, dropped_citations=dropped)
    if not valid:
        return Answer(question, REFUSAL_TEXT, True, "ungrounded", retrieved=retrieved,
                      dropped_citations=dropped)
    citations = [
        Citation(sid, by_sid[sid].chunk.id, by_sid[sid].chunk.doc_title, by_sid[sid].chunk.section,
                 by_sid[sid].chunk.source)
        for sid in valid
    ]
    return Answer(question, draft.answer, False, None, citations, retrieved, dropped)
