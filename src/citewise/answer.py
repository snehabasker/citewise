"""The grounded-answer pipeline: retrieve -> gate -> draft -> validate citations.

Fail closed: no evidence, an unusable model reply, or an answer without a valid citation all
become a refusal with a machine-readable reason, never an uncited answer.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field

from citewise import events
from citewise.llm import Answerer, AnswerError, Draft, Source, error_reason
from citewise.search import Searcher
from citewise.shields import PromptShields, ShieldError
from citewise.text import coverage

REFUSAL_TEXT = "I can't answer that from the policy documents."
log = logging.getLogger("citewise.answer")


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
    flagged_sources: list[str] = field(default_factory=list)  # Prompt Shields document attacks

    def to_dict(self) -> dict:
        return asdict(self)


def ask(
    question: str,
    searcher: Searcher,
    answerer: Answerer,
    top_k: int = 5,
    min_coverage: float = 0.5,
    shields: PromptShields | None = None,
    client: str | None = None,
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

    flagged: list[str] = []
    if shields is not None:
        try:
            shield = shields.check(question, [s.chunk.text for s in sources])
        except ShieldError as exc:
            events.security_event(events.SHIELD_ERROR, client=client, error=str(exc))
            return Answer(question, REFUSAL_TEXT, True, "shield_error", retrieved=retrieved)
        if shield.prompt_attack:
            events.security_event(events.PROMPT_ATTACK, client=client, question=question[:200])
            return Answer(question, REFUSAL_TEXT, True, "prompt_attack", retrieved=retrieved)
        for i in shield.document_attacks:
            if 0 <= i < len(sources):
                flagged.append(sources[i].chunk.id)
                events.security_event(events.DOCUMENT_ATTACK, client=client,
                                      chunk_id=sources[i].chunk.id)

    try:
        draft = answerer.draft(question, sources)
    except AnswerError as exc:
        log.warning("answer failed (%s): %s", error_reason(exc), exc)
        if "content_filter" in str(exc):
            events.security_event(events.CONTENT_FILTER, client=client)
        return Answer(question, REFUSAL_TEXT, True, error_reason(exc), retrieved=retrieved,
                      flagged_sources=flagged)

    return finalize(question, draft, by_sid, retrieved, flagged)


def finalize(question: str, draft: Draft, by_sid: dict[str, Source], retrieved: list[str],
             flagged: list[str]) -> Answer:
    """Citation validation shared by the fixed pipeline and the agentic backends: a citation
    counts only if it names a source the search actually returned in this run."""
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
                      retrieved=retrieved, dropped_citations=dropped, flagged_sources=flagged)
    if not valid:
        return Answer(question, REFUSAL_TEXT, True, "ungrounded", retrieved=retrieved,
                      dropped_citations=dropped, flagged_sources=flagged)
    citations = [
        Citation(sid, by_sid[sid].chunk.id, by_sid[sid].chunk.doc_title, by_sid[sid].chunk.section,
                 by_sid[sid].chunk.source)
        for sid in valid
    ]
    return Answer(question, draft.answer, False, None, citations, retrieved, dropped, flagged)
