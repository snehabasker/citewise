import pytest

from citewise.chunk import KEY_PATTERN, chunk_markdown, load_corpus
from citewise.config import ROOT

DOC = """# Travel Policy

Intro line.

## Hotels

Max 180 euro.

## Hotels

Second hotels section.

## Empty
"""


def test_sections_become_chunks_with_overview_and_title():
    chunks = chunk_markdown("travel", DOC, "travel.md")
    assert [c.id for c in chunks] == ["travel__overview", "travel__hotels", "travel__hotels-2"]
    assert all(c.doc_title == "Travel Policy" for c in chunks)
    assert chunks[1].text == "Max 180 euro."


def test_empty_sections_are_dropped():
    assert "travel__empty" not in {c.id for c in chunk_markdown("travel", DOC, "t.md")}


def test_long_sections_split_on_paragraphs():
    body = "\n\n".join(f"Paragraph {i} " + "x" * 80 for i in range(10))
    chunks = chunk_markdown("d", f"# T\n\n## Long\n\n{body}", "d.md", max_chars=300)
    long = [c for c in chunks if c.section == "Long"]
    assert len(long) > 1
    assert long[0].id == "d__long-p1"
    assert all(len(c.text) <= 300 for c in long)


def test_invalid_doc_id_rejected():
    with pytest.raises(ValueError):
        chunk_markdown("bad id#1", DOC, "x.md")


def test_committed_corpus_ids_are_valid_azure_keys_and_unique():
    chunks = load_corpus(ROOT / "corpus")
    ids = [c.id for c in chunks]
    assert len(ids) == len(set(ids))
    assert all(KEY_PATTERN.match(i) for i in ids)


def test_empty_corpus_dir_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_corpus(tmp_path)
