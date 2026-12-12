"""Markdown policy documents -> section chunks with stable, Azure-safe ids."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# Azure AI Search document keys allow letters, digits, '_', '-' and '='.
KEY_PATTERN = re.compile(r"^[A-Za-z0-9_\-=]+$")


@dataclass(frozen=True)
class Chunk:
    id: str
    doc_id: str
    doc_title: str
    section: str
    text: str
    source: str

    def indexed_text(self) -> str:
        return f"{self.doc_title}\n{self.section}\n{self.text}"


def slug(value: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return s or "section"


def _split_long(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    parts: list[str] = []
    current = ""
    for para in re.split(r"\n\s*\n", text):
        if current and len(current) + len(para) + 2 > max_chars:
            parts.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        parts.append(current)
    return parts


def chunk_markdown(doc_id: str, markdown: str, source: str, max_chars: int = 1200) -> list[Chunk]:
    """Split on `## ` headings. Text before the first heading becomes the `overview` chunk."""
    if not KEY_PATTERN.match(doc_id):
        raise ValueError(f"doc id {doc_id!r} is not a valid search key")
    title = doc_id
    sections: list[tuple[str, list[str]]] = [("Overview", [])]
    for line in markdown.splitlines():
        if line.startswith("# ") and title == doc_id:
            title = line[2:].strip()
        elif line.startswith("## "):
            sections.append((line[3:].strip(), []))
        else:
            sections[-1][1].append(line)

    chunks: list[Chunk] = []
    seen: dict[str, int] = {}
    for heading, lines in sections:
        body = "\n".join(lines).strip()
        if not body:
            continue
        base = slug(heading)
        seen[base] = seen.get(base, 0) + 1
        if seen[base] > 1:
            base = f"{base}-{seen[base]}"
        pieces = _split_long(body, max_chars)
        for i, piece in enumerate(pieces, start=1):
            cid = f"{doc_id}__{base}" if len(pieces) == 1 else f"{doc_id}__{base}-p{i}"
            chunks.append(Chunk(cid, doc_id, title, heading, piece, source))
    return chunks


def load_corpus(corpus_dir: Path) -> list[Chunk]:
    files = sorted(corpus_dir.glob("*.md"))
    if not files:
        raise FileNotFoundError(f"no .md documents in {corpus_dir}")
    chunks: list[Chunk] = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        chunks.extend(chunk_markdown(slug(path.stem), text, path.name))
    return chunks
