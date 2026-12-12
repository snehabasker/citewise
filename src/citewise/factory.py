"""Build the searcher and answerer from settings: CLI, API and evals all go through here."""

from __future__ import annotations

from citewise.chunk import load_corpus
from citewise.config import Settings
from citewise.llm import Answerer
from citewise.search import Searcher


def _openai_client(settings: Settings):
    from citewise.llm.azure_openai import make_client

    if not settings.azure_openai_endpoint:
        raise RuntimeError("AZURE_OPENAI_ENDPOINT is not set")
    return make_client(settings.azure_openai_endpoint, settings.azure_openai_api_version,
                       settings.azure_openai_key)


def azure_index(settings: Settings, with_vectors: bool = True):
    from citewise.search.azure import AzureSearchIndex, api_key_auth, entra_auth

    if not settings.azure_search_endpoint:
        raise RuntimeError("AZURE_SEARCH_ENDPOINT is not set")
    if settings.azure_search_key:
        auth = api_key_auth(settings.azure_search_key)
    else:
        from azure.identity import DefaultAzureCredential

        auth = entra_auth(DefaultAzureCredential())
    embed = None
    if with_vectors and settings.azure_openai_endpoint:
        from citewise.llm.azure_openai import make_embedder

        embed = make_embedder(_openai_client(settings), settings.azure_openai_embed_deployment,
                              settings.embed_dims)
    return AzureSearchIndex(settings.azure_search_endpoint, settings.azure_search_index, auth,
                            embed=embed, dims=settings.embed_dims if embed else None,
                            semantic=settings.azure_search_semantic)


def build_searcher(settings: Settings) -> Searcher:
    if settings.search_backend == "local":
        from citewise.search.local import LocalBM25

        return LocalBM25(load_corpus(settings.corpus_dir))
    if settings.search_backend == "azure":
        return azure_index(settings)
    raise ValueError(f"unknown CITEWISE_SEARCH {settings.search_backend!r} (local | azure)")


def build_answerer(settings: Settings) -> Answerer:
    if settings.llm_backend == "extractive":
        from citewise.llm.extractive import ExtractiveAnswerer

        return ExtractiveAnswerer()
    if settings.llm_backend == "azure":
        from citewise.llm.azure_openai import AzureOpenAIAnswerer

        return AzureOpenAIAnswerer(_openai_client(settings), settings.azure_openai_chat_deployment)
    raise ValueError(f"unknown CITEWISE_LLM {settings.llm_backend!r} (extractive | azure)")
