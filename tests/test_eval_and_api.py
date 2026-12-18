import json

import pytest
from fastapi.testclient import TestClient

from citewise import api
from citewise.chunk import load_corpus
from citewise.cli import EVAL_PATH, main
from citewise.config import ROOT, Settings
from citewise.evaluate import evaluate, load_cases
from citewise.factory import Pipeline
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
    pipeline = Pipeline(s, LocalBM25(load_corpus(ROOT / "corpus")), ExtractiveAnswerer())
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


def test_client_of_prefers_entra_principal_then_forwarded_ip():
    from starlette.requests import Request

    def req(headers):
        return Request({"type": "http", "client": ("10.0.0.9", 1234),
                        "headers": [(k.encode(), v.encode()) for k, v in headers.items()]})

    assert api.client_of(req({"x-ms-client-principal-name": "ana@contoso.com",
                              "x-forwarded-for": "203.0.113.7"})) == "ana@contoso.com"
    assert api.client_of(req({"x-forwarded-for": "203.0.113.7, 10.0.0.1"})) == "203.0.113.7"
    assert api.client_of(req({})) == "10.0.0.9"


def test_api_refuses_prompt_attack_and_reports_flags():
    from citewise.shields import ShieldResult

    class FakeShields:
        def __init__(self, result):
            self.result = result

        def check(self, question, documents):
            return self.result

    s = Settings(search_backend="local", llm_backend="extractive")
    search, answerer = LocalBM25(load_corpus(ROOT / "corpus")), ExtractiveAnswerer()
    q = {"question": "What is the maximum hotel rate in Paris?"}
    try:
        api.app.dependency_overrides[api.pipeline] = lambda: Pipeline(
            s, search, answerer, shields=FakeShields(ShieldResult(True)))
        body = TestClient(api.app).post("/ask", json=q).json()
        assert body["refused"] and body["reason"] == "prompt_attack"

        api.app.dependency_overrides[api.pipeline] = lambda: Pipeline(
            s, search, answerer, shields=FakeShields(ShieldResult(False, [0])))
        body = TestClient(api.app).post("/ask", json=q).json()
        assert not body["refused"] and len(body["flagged_sources"]) == 1
    finally:
        api.app.dependency_overrides.clear()


def test_eval_gate_fails_below_thresholds(capsys):
    # The offline baseline scores 0.60 on test (pinned): a 0.9 floor must fail, 0.5 must pass.
    assert main(["eval", "--split", "test", "--search", "local", "--llm", "extractive",
                 "--min-accuracy", "0.9"]) == 1
    assert "GATE FAILED: accuracy" in capsys.readouterr().err
    assert main(["eval", "--split", "test", "--search", "local", "--llm", "extractive",
                 "--min-accuracy", "0.5", "--max-injection", "0"]) == 0
