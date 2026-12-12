"""Settings from the environment (and `.env`). No secrets in code."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


def _get(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or default


@dataclass(frozen=True)
class Settings:
    corpus_dir: Path = ROOT / "corpus"
    search_backend: str = "local"  # local | azure
    llm_backend: str = "extractive"  # extractive | azure
    top_k: int = 5
    min_coverage: float = 0.5
    azure_search_endpoint: str | None = None
    azure_search_key: str | None = None
    azure_search_index: str = "citewise-chunks"
    azure_search_semantic: bool = False
    azure_openai_endpoint: str | None = None
    azure_openai_key: str | None = None
    azure_openai_api_version: str = "2024-10-21"
    azure_openai_chat_deployment: str = "gpt-4.1-mini"
    azure_openai_embed_deployment: str = "text-embedding-3-small"
    embed_dims: int = 1536

    @classmethod
    def from_env(cls, load_file: bool = True) -> Settings:
        if load_file:
            load_dotenv(ROOT / ".env", override=False)
        d = cls()
        return cls(
            corpus_dir=Path(_get("CITEWISE_CORPUS_DIR", str(d.corpus_dir))),
            search_backend=_get("CITEWISE_SEARCH", d.search_backend),
            llm_backend=_get("CITEWISE_LLM", d.llm_backend),
            top_k=int(_get("CITEWISE_TOP_K", str(d.top_k))),
            min_coverage=float(_get("CITEWISE_MIN_COVERAGE", str(d.min_coverage))),
            azure_search_endpoint=_get("AZURE_SEARCH_ENDPOINT"),
            azure_search_key=_get("AZURE_SEARCH_KEY"),
            azure_search_index=_get("AZURE_SEARCH_INDEX", d.azure_search_index),
            azure_search_semantic=_get("AZURE_SEARCH_SEMANTIC", "0") == "1",
            azure_openai_endpoint=_get("AZURE_OPENAI_ENDPOINT"),
            azure_openai_key=_get("AZURE_OPENAI_KEY"),
            azure_openai_api_version=_get(
                "AZURE_OPENAI_API_VERSION", d.azure_openai_api_version
            ),
            azure_openai_chat_deployment=_get(
                "AZURE_OPENAI_CHAT_DEPLOYMENT", d.azure_openai_chat_deployment
            ),
            azure_openai_embed_deployment=_get(
                "AZURE_OPENAI_EMBED_DEPLOYMENT", d.azure_openai_embed_deployment
            ),
            embed_dims=int(_get("AZURE_OPENAI_EMBED_DIMS", str(d.embed_dims))),
        )
