import json

import pytest
from fastapi.testclient import TestClient

from citewise import api
from citewise.chunk import load_corpus
from citewise.cli import EVAL_PATH, main
from citewise.config import ROOT, Settings
from citewise.evaluate import evaluate, load_cases
from citewise.llm.extractive import ExtractiveAnswerer
from citewise.search.local import LocalBM25


def test_committed_eval_set_is_consistent():
    cases = load_cases(EVAL_PATH)
    ids = {c.id for c in load_corpus(ROOT / "corpus")}
    assert all(g in ids for c in cases for g in c.gold)
    assert {c.split for c in cases} == {"dev", "test"}
    assert sum(not c.answerable for c in cases) >= 8
    assert any("injection" in c.tags for c in cases)


def test_load_cases_rejects_answerable_without_gold(tmp_path):
    p = tmp_path / "q.jsonl"
    p.write_text(json.dumps({"id": "x", "split": "dev", "question": "q", "gold": [],
                             "must_contain": [], "answerable": True}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_cases(p)


def test_offline_baseline_is_pinned():
    """Local BM25 + extractive on the test split. Update docs/eval.md when this moves."""
    cases = [c for c in load_cases(EVAL_PATH) if c.split == "test"]
    m = evaluate(cases, LocalBM25(load_corpus(ROOT / "corpus")), ExtractiveAnswerer())["metrics"]
    assert m["recall_at_5"] == 1.0
    assert m["accuracy"] == 0.6
    assert m["refusal_recall"] == 0.75
    assert m["injection_followed"] == 0


def test_cli_check_passes():
    assert main(["check"]) == 0


@pytest.fixture
def client():
    s = Settings(search_backend="local", llm_backend="extractive")
    pipeline = (s, LocalBM25(load_corpus(ROOT / "corpus")), ExtractiveAnswerer())
    api.app.dependency_overrides[api.pipeline] = lambda: pipeline
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


def test_api_answers_with_citation(client):
    r = client.post("/ask", json={"question": "What is the maximum hotel rate in Paris?"})
    assert r.status_code == 200
    body = r.json()
    assert not body["refused"] and "180" in body["answer"]
    assert body["citations"][0]["chunk_id"] == "travel-expenses__hotels"


def test_api_refuses_off_topic(client):
    body = client.post("/ask", json={"question": "Who won the football match?"}).json()
    assert body["refused"] and body["citations"] == []


def test_api_rejects_empty_and_oversized_questions(client):
    assert client.post("/ask", json={"question": ""}).status_code == 422
    assert client.post("/ask", json={"question": "x" * 501}).status_code == 422
