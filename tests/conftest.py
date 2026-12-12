import pytest

from citewise.chunk import Chunk


def make_chunk(cid: str, text: str, section: str = "Section", doc: str = "doc") -> Chunk:
    return Chunk(cid, doc, "Doc Title", section, text, f"{doc}.md")


@pytest.fixture
def chunks() -> list[Chunk]:
    return [
        make_chunk("doc__hotels", "The maximum hotel rate is 180 euro per night in Paris.",
                   "Hotels"),
        make_chunk("doc__meals", "The daily meal allowance is 55 euro.", "Meals"),
        make_chunk("doc__leave", "Employees get 25 days of annual leave.", "Annual leave"),
    ]
