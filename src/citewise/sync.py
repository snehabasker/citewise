"""Make the search index match a set of documents: upsert every chunk, delete stale ones.

Shared by `citewise sync-azure` (local corpus) and the Azure Function (blob container).
Idempotent: running it twice changes nothing the second time except re-embedding.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import PurePosixPath
from typing import Protocol

from citewise.chunk import Chunk, chunk_markdown, slug


class SyncTarget(Protocol):
    def create_or_update_index(self) -> None: ...
    def upload(self, chunks: Iterable[Chunk]) -> int: ...
    def list_ids(self) -> set[str]: ...
    def delete(self, ids: Iterable[str]) -> int: ...


class EmptySourceError(RuntimeError):
    """Refuse to sync from an empty source: it would delete the whole index."""


def chunk_documents(docs: Mapping[str, str]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for name in sorted(docs):
        path = PurePosixPath(name)
        if path.suffix.lower() != ".md":
            continue
        chunks.extend(chunk_markdown(slug(path.stem), docs[name], path.name))
    return chunks


def sync_corpus(docs: Mapping[str, str], index: SyncTarget) -> dict[str, int]:
    chunks = chunk_documents(docs)
    if not chunks:
        raise EmptySourceError("no markdown documents found; refusing to empty the index")
    index.create_or_update_index()
    uploaded = index.upload(chunks)
    stale = index.list_ids() - {c.id for c in chunks}
    deleted = index.delete(stale) if stale else 0
    return {"documents": len({c.doc_id for c in chunks}), "uploaded": uploaded,
            "deleted": deleted}


def read_markdown_blobs(container) -> dict[str, str]:
    """`container` is an azure.storage.blob.ContainerClient (or anything shaped like one)."""
    docs: dict[str, str] = {}
    for blob in container.list_blobs():
        if blob.name.lower().endswith(".md"):
            docs[blob.name] = container.download_blob(blob.name).readall().decode("utf-8")
    return docs
