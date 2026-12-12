from citewise.answer import ask
from citewise.llm import AnswerError, Draft
from citewise.llm.extractive import ExtractiveAnswerer
from citewise.search import Hit
from citewise.search.local import LocalBM25


class FixedAnswerer:
    def __init__(self, draft=None, error=False):
        self.draft_value, self.error, self.calls = draft, error, 0

    def draft(self, question, sources):
        self.calls += 1
        if self.error:
            raise AnswerError("boom")
        return self.draft_value


class StaticSearcher:
    def __init__(self, hits):
        self.hits = hits

    def search(self, query, k):
        return self.hits[:k]


def test_happy_path_returns_valid_citation(chunks):
    ans = ask("hotel rate Paris", LocalBM25(chunks), ExtractiveAnswerer())
    assert not ans.refused
    assert "180" in ans.text
    assert [c.chunk_id for c in ans.citations] == ["doc__hotels"]


def test_empty_question_refused_without_search(chunks):
    ans = ask("   ", LocalBM25(chunks), ExtractiveAnswerer())
    assert ans.refused and ans.reason == "empty_question"


def test_no_results_refused(chunks):
    answerer = FixedAnswerer(Draft("x", ["S1"]))
    ans = ask("football", LocalBM25(chunks), answerer)
    assert ans.refused and ans.reason == "no_results"
    assert answerer.calls == 0


def test_low_coverage_refused_before_calling_model(chunks):
    answerer = FixedAnswerer(Draft("x", ["S1"]))
    ans = ask("hotel budget for company cars in Tokyo", StaticSearcher([Hit(chunks[1], 1.0)]),
              answerer)
    assert ans.refused and ans.reason == "low_coverage"
    assert answerer.calls == 0


def test_model_error_becomes_refusal(chunks):
    ans = ask("hotel rate Paris", LocalBM25(chunks), FixedAnswerer(error=True))
    assert ans.refused and ans.reason == "model_error"


def test_invented_citations_are_dropped_and_answer_refused(chunks):
    ans = ask("hotel rate Paris", LocalBM25(chunks), FixedAnswerer(Draft("180 euro", ["S9"])))
    assert ans.refused and ans.reason == "ungrounded"
    assert ans.dropped_citations == ["S9"]


def test_uncited_answer_refused(chunks):
    ans = ask("hotel rate Paris", LocalBM25(chunks), FixedAnswerer(Draft("180 euro", [])))
    assert ans.refused and ans.reason == "ungrounded"


def test_model_says_not_answerable(chunks):
    ans = ask("hotel rate Paris", LocalBM25(chunks),
              FixedAnswerer(Draft("Not covered.", [], answerable=False)))
    assert ans.refused and ans.reason == "not_in_sources"


def test_bracketed_and_duplicate_citations_normalised(chunks):
    ans = ask("hotel rate Paris", LocalBM25(chunks),
              FixedAnswerer(Draft("180 euro [S1]", ["[S1]", "S1", "S7"])))
    assert not ans.refused
    assert [c.sid for c in ans.citations] == ["S1"]
    assert ans.dropped_citations == ["S7"]


def test_extractive_refuses_when_no_sentence_matches(chunks):
    draft = ExtractiveAnswerer().draft("pension contribution", [])
    assert not draft.answerable and draft.citations == []
