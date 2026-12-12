import json

import httpx
import pytest

from citewise.search.azure import (
    API_VERSION,
    AzureSearchError,
    AzureSearchIndex,
    api_key_auth,
    index_schema,
)


class Recorder:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responses.pop(0)


def make_index(recorder, embed=None, dims=None, semantic=False):
    client = httpx.Client(transport=httpx.MockTransport(recorder))
    return AzureSearchIndex("https://svc.search.windows.net/", "chunks", api_key_auth("k"),
                            embed=embed, dims=dims, semantic=semantic, client=client)


def fake_embed(texts):
    return [[0.1, 0.2, 0.3] for _ in texts]


def test_schema_has_key_vector_and_semantic_config():
    schema = index_schema("chunks", 3, semantic=True)
    fields = {f["name"]: f for f in schema["fields"]}
    assert fields["id"]["key"] is True
    assert fields["embedding"]["dimensions"] == 3
    assert fields["embedding"]["vectorSearchProfile"] == "hnsw-profile"
    assert schema["semantic"]["configurations"][0]["name"] == "default"


def test_keyword_only_schema_has_no_vector_field():
    schema = index_schema("chunks", None)
    assert "embedding" not in {f["name"] for f in schema["fields"]}
    assert "vectorSearch" not in schema


def test_create_index_is_idempotent_put_with_api_key():
    rec = Recorder([httpx.Response(201, json={})])
    make_index(rec, fake_embed, 3).create_or_update_index()
    req = rec.requests[0]
    assert req.method == "PUT"
    assert req.url.path == "/indexes/chunks"
    assert req.url.params["api-version"] == API_VERSION
    assert req.headers["api-key"] == "k"


def test_upload_uses_merge_or_upload_in_batches(chunks):
    ok = {"value": [{"key": "x", "status": True}]}
    rec = Recorder([httpx.Response(200, json=ok), httpx.Response(200, json=ok)])
    n = make_index(rec, fake_embed, 3).upload(chunks, batch_size=2)
    assert n == 3 and len(rec.requests) == 2
    docs = json.loads(rec.requests[0].content)["value"]
    assert {d["@search.action"] for d in docs} == {"mergeOrUpload"}
    assert docs[0]["embedding"] == [0.1, 0.2, 0.3]


def test_upload_raises_on_per_document_failure(chunks):
    bad = {"value": [{"key": "doc__hotels", "status": False, "errorMessage": "x"}]}
    rec = Recorder([httpx.Response(207, json=bad)])
    with pytest.raises(AzureSearchError, match="failed"):
        make_index(rec).upload(chunks)


def test_hybrid_query_and_response_parsing():
    row = {"@search.score": 0.03, "@search.rerankerScore": 2.7, "id": "doc__hotels",
           "doc_id": "doc", "doc_title": "T", "section": "Hotels", "text": "180", "source": "d.md"}
    rec = Recorder([httpx.Response(200, json={"value": [row]})])
    hits = make_index(rec, fake_embed, 3, semantic=True).search("hotel Paris", 5)
    body = json.loads(rec.requests[0].content)
    assert body["search"] == "hotel Paris" and body["top"] == 5
    assert body["vectorQueries"][0]["kind"] == "vector"
    assert body["queryType"] == "semantic"
    assert hits[0].chunk.id == "doc__hotels" and hits[0].score == 2.7


def test_http_error_raises_with_status():
    rec = Recorder([httpx.Response(403, text="Forbidden")])
    with pytest.raises(AzureSearchError, match="403"):
        make_index(rec).search("hotel", 5)


def test_blank_query_makes_no_request():
    rec = Recorder([])
    assert make_index(rec).search("  ", 5) == []
    assert rec.requests == []


def test_vectors_need_dimensions():
    with pytest.raises(ValueError):
        AzureSearchIndex("https://x", "i", api_key_auth("k"), embed=fake_embed, dims=None)
