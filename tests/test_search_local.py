import pytest

from citewise.search.local import LocalBM25
from citewise.text import coverage, terms


def test_relevant_chunk_ranks_first(chunks):
    hits = LocalBM25(chunks).search("hotel rate in Paris", 3)
    assert hits[0].chunk.id == "doc__hotels"
    assert hits[0].score > 0


def test_no_matching_terms_returns_nothing(chunks):
    assert LocalBM25(chunks).search("football", 3) == []


def test_stopword_only_query_and_zero_k(chunks):
    index = LocalBM25(chunks)
    assert index.search("what is the", 3) == []
    assert index.search("hotel", 0) == []


def test_empty_corpus_rejected():
    with pytest.raises(ValueError):
        LocalBM25([])


def test_terms_keep_numbers_and_stem_plurals():
    assert terms("Hotels cost 0.23 euro") == ["hotel", "cost", "0.23", "euro"]


def test_coverage_bounds():
    assert coverage("hotel Paris", "hotel in Paris") == 1.0
    assert coverage("what is", "anything") == 0.0
