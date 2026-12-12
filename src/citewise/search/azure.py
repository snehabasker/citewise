"""Azure AI Search over its REST API: index schema, idempotent upload, hybrid query.

REST (not the SDK) keeps the wire format visible and lets unit tests run on
`httpx.MockTransport`. Auth is an api-key or an Entra ID bearer token (managed identity).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

import httpx

from citewise.chunk import Chunk
from citewise.search import Hit

API_VERSION = "2024-07-01"
SEARCH_SCOPE = "https://search.azure.com/.default"

AuthHeaders = Callable[[], dict[str, str]]
Embedder = Callable[[list[str]], list[list[float]]]

_SELECT = "id,doc_id,doc_title,section,text,source"


class AzureSearchError(RuntimeError):
    pass


def api_key_auth(key: str) -> AuthHeaders:
    return lambda: {"api-key": key}


def entra_auth(credential) -> AuthHeaders:  # azure.identity credential
    def headers() -> dict[str, str]:
        return {"Authorization": f"Bearer {credential.get_token(SEARCH_SCOPE).token}"}

    return headers


def index_schema(name: str, dims: int | None, semantic: bool = False) -> dict:
    fields: list[dict] = [
        {"name": "id", "type": "Edm.String", "key": True, "filterable": True, "sortable": True},
        {"name": "doc_id", "type": "Edm.String", "filterable": True, "facetable": True},
        {"name": "doc_title", "type": "Edm.String", "searchable": True},
        {"name": "section", "type": "Edm.String", "searchable": True},
        {"name": "text", "type": "Edm.String", "searchable": True, "analyzer": "en.microsoft"},
        {"name": "source", "type": "Edm.String", "searchable": False},
    ]
    schema: dict = {"name": name, "fields": fields}
    if dims:
        fields.append(
            {
                "name": "embedding",
                "type": "Collection(Edm.Single)",
                "searchable": True,
                "retrievable": False,
                "stored": False,
                "dimensions": dims,
                "vectorSearchProfile": "hnsw-profile",
            }
        )
        schema["vectorSearch"] = {
            "algorithms": [{"name": "hnsw", "kind": "hnsw"}],
            "profiles": [{"name": "hnsw-profile", "algorithm": "hnsw"}],
        }
    if semantic:
        schema["semantic"] = {
            "configurations": [
                {
                    "name": "default",
                    "prioritizedFields": {
                        "titleField": {"fieldName": "section"},
                        "prioritizedContentFields": [{"fieldName": "text"}],
                    },
                }
            ]
        }
    return schema


class AzureSearchIndex:
    def __init__(
        self,
        endpoint: str,
        index: str,
        auth: AuthHeaders,
        embed: Embedder | None = None,
        dims: int | None = None,
        semantic: bool = False,
        client: httpx.Client | None = None,
    ):
        if embed is not None and not dims:
            raise ValueError("vector search needs the embedding dimensions")
        self.endpoint = endpoint.rstrip("/")
        self.index = index
        self.auth = auth
        self.embed = embed
        self.dims = dims if embed is not None else None
        self.semantic = semantic
        self.http = client or httpx.Client(timeout=30)

    def _request(self, method: str, path: str, json: dict) -> dict:
        url = f"{self.endpoint}{path}"
        headers = {"Content-Type": "application/json", **self.auth()}
        resp = self.http.request(
            method, url, params={"api-version": API_VERSION}, json=json, headers=headers
        )
        if resp.status_code >= 400:
            raise AzureSearchError(f"{method} {path} -> {resp.status_code}: {resp.text[:300]}")
        return resp.json() if resp.content else {}

    def create_or_update_index(self) -> None:
        schema = index_schema(self.index, self.dims, self.semantic)
        self._request("PUT", f"/indexes/{self.index}", schema)

    def upload(self, chunks: Iterable[Chunk], batch_size: int = 100) -> int:
        """mergeOrUpload by key, so re-running never duplicates documents."""
        items = list(chunks)
        done = 0
        for start in range(0, len(items), batch_size):
            batch = items[start : start + batch_size]
            vectors = self.embed([c.indexed_text() for c in batch]) if self.embed else None
            docs = []
            for i, c in enumerate(batch):
                doc = {
                    "@search.action": "mergeOrUpload",
                    "id": c.id,
                    "doc_id": c.doc_id,
                    "doc_title": c.doc_title,
                    "section": c.section,
                    "text": c.text,
                    "source": c.source,
                }
                if vectors is not None:
                    doc["embedding"] = vectors[i]
                docs.append(doc)
            body = self._request("POST", f"/indexes/{self.index}/docs/index",
                                 {"value": docs})
            failed = [r for r in body.get("value", []) if not r.get("status", False)]
            if failed:
                raise AzureSearchError(f"{len(failed)} documents failed: {failed[:3]}")
            done += len(batch)
        return done

    def list_ids(self, page: int = 1000) -> set[str]:
        ids: set[str] = set()
        skip = 0
        while True:
            body = self._request("POST", f"/indexes/{self.index}/docs/search",
                                 {"search": "*", "select": "id", "top": page, "skip": skip,
                                  "orderby": "id"})
            rows = body.get("value", [])
            ids.update(r["id"] for r in rows)
            if len(rows) < page:
                return ids
            skip += page

    def delete(self, ids: Iterable[str], batch_size: int = 500) -> int:
        items = sorted(ids)
        for start in range(0, len(items), batch_size):
            docs = [{"@search.action": "delete", "id": i}
                    for i in items[start : start + batch_size]]
            body = self._request("POST", f"/indexes/{self.index}/docs/index", {"value": docs})
            failed = [r for r in body.get("value", []) if not r.get("status", False)]
            if failed:
                raise AzureSearchError(f"{len(failed)} deletes failed: {failed[:3]}")
        return len(items)

    def query_body(self, query: str, k: int) -> dict:
        body: dict = {"search": query, "top": k, "select": _SELECT}
        if self.embed is not None:
            body["vectorQueries"] = [
                {"kind": "vector", "vector": self.embed([query])[0], "fields": "embedding",
                 "k": max(k, 10)}
            ]
        if self.semantic:
            body["queryType"] = "semantic"
            body["semanticConfiguration"] = "default"
        return body

    def search(self, query: str, k: int) -> list[Hit]:
        if not query.strip() or k <= 0:
            return []
        body = self._request("POST", f"/indexes/{self.index}/docs/search",
                             self.query_body(query, k))
        hits = []
        for row in body.get("value", []):
            score = row.get("@search.rerankerScore") or row.get("@search.score") or 0.0
            chunk = Chunk(row["id"], row["doc_id"], row["doc_title"], row["section"],
                          row["text"], row.get("source", ""))
            hits.append(Hit(chunk, float(score)))
        return hits
