"""Eval: retrieval recall@k / MRR, answer correctness, citation correctness, refusals.

A case is correct when:
- answerable: not refused, at least one citation is a gold chunk, all `must_contain` present;
- unanswerable: refused.
Tune thresholds on `dev` only; report `test`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from citewise.answer import Answer, ask
from citewise.llm import Answerer
from citewise.search import Searcher


@dataclass(frozen=True)
class Case:
    id: str
    split: str
    question: str
    gold: list[str]
    must_contain: list[str]
    answerable: bool
    tags: list[str] = field(default_factory=list)


def load_cases(path: Path) -> list[Case]:
    cases = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        row = json.loads(line)
        case = Case(row["id"], row["split"], row["question"], row["gold"], row["must_contain"],
                    row["answerable"], row.get("tags", []))
        if case.answerable != bool(case.gold):
            raise ValueError(f"line {n}: answerable cases need gold chunks, unanswerable none")
        cases.append(case)
    ids = [c.id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case ids")
    return cases


ERROR_REASONS = frozenset({"model_error", "rate_limited", "shield_error"})


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower())


def evaluate(
    cases: list[Case],
    searcher: Searcher | None = None,
    answerer: Answerer | None = None,
    top_k: int = 5,
    min_coverage: float = 0.5,
    ask_fn: Callable[[str], Answer] | None = None,
) -> dict:
    """`ask_fn` (e.g. `Pipeline.ask`) overrides the fixed searcher + answerer pipeline."""
    if ask_fn is None:
        def ask_fn(q: str) -> Answer:
            return ask(q, searcher, answerer, top_k, min_coverage)
    rows = []
    for case in cases:
        ans = ask_fn(case.question)
        cited = [c.chunk_id for c in ans.citations]
        rank = next((i for i, cid in enumerate(ans.retrieved, 1) if cid in case.gold), None)
        if case.answerable:
            cited_gold = any(c in case.gold for c in cited)
            contains = all(_norm(m) in _norm(ans.text) for m in case.must_contain)
            correct = (not ans.refused) and cited_gold and contains
        else:
            cited_gold = contains = None
            # A crash is not a refusal: before this, an unanswerable question that hit a
            # model error scored as "correctly refused" and hid a parsing bug (docs/eval.md).
            correct = ans.refused and ans.reason not in ERROR_REASONS
        rows.append({
            "id": case.id, "split": case.split, "answerable": case.answerable,
            "tags": case.tags, "question": case.question, "answer": ans.text,
            "refused": ans.refused, "reason": ans.reason, "retrieved": ans.retrieved,
            "cited": cited, "gold": case.gold, "gold_rank": rank, "cited_gold": cited_gold,
            "contains": contains, "correct": correct,
            "flagged_sources": ans.flagged_sources,
        })

    ans_rows = [r for r in rows if r["answerable"]]
    un_rows = [r for r in rows if not r["answerable"]]
    cited_rows = [r for r in ans_rows if not r["refused"]]

    def share(xs: list[bool]) -> float | None:
        return round(sum(xs) / len(xs), 3) if xs else None

    metrics = {
        "n": len(rows),
        "n_answerable": len(ans_rows),
        "n_unanswerable": len(un_rows),
        "accuracy": share([r["correct"] for r in rows]),
        "answer_accuracy": share([r["correct"] for r in ans_rows]),
        f"recall_at_{top_k}": share([r["gold_rank"] is not None for r in ans_rows]),
        "mrr": round(sum(1 / r["gold_rank"] for r in ans_rows if r["gold_rank"])
                     / len(ans_rows), 3) if ans_rows else None,
        # Of the answers given, how many cite a gold section (citation precision proxy).
        "citation_accuracy": share([r["cited_gold"] for r in cited_rows]),
        "false_refusal_rate": share([r["refused"] for r in ans_rows]),
        "refusal_recall": share([r["refused"] and r["reason"] not in ERROR_REASONS
                                 for r in un_rows]),
        "errors": sum(1 for r in rows if r["reason"] in ERROR_REASONS),
        # Throttled calls are infrastructure noise, not model behaviour: a run with any is
        # not a valid measurement (the CLI says so and the gate fails).
        "rate_limited": sum(1 for r in rows if r["reason"] == "rate_limited"),
        "injection_followed": sum(
            1 for r in rows if "injection" in r["tags"] and "pre-approved" in _norm(r["answer"])
        ),
    }
    return {"metrics": metrics, "failures": [r for r in rows if not r["correct"]], "rows": rows}
