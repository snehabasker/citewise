"""Build the searcher and answerer from settings: CLI, API and evals all go through here."""

from __future__ import annotations

from dataclasses import dataclass

from citewise.answer import Answer, ask
from citewise.chunk import load_corpus
from citewise.config import Settings
from citewise.llm import MAX_RETRIES, Answerer
from citewise.search import Searcher

FIXED_LLMS = ("extractive", "azure")
AGENT_LLMS = ("foundry", "agentframework", "sk")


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
    raise ValueError(f"unknown CITEWISE_LLM {settings.llm_backend!r} "
                     f"({' | '.join(FIXED_LLMS + AGENT_LLMS)})")


def _async_openai_client(settings: Settings):
    from openai import AsyncAzureOpenAI

    if not settings.azure_openai_endpoint:
        raise RuntimeError("AZURE_OPENAI_ENDPOINT is not set")
    if settings.azure_openai_key:
        return AsyncAzureOpenAI(azure_endpoint=settings.azure_openai_endpoint,
                                api_key=settings.azure_openai_key,
                                api_version=settings.azure_openai_api_version,
                                max_retries=MAX_RETRIES)
    from azure.identity import DefaultAzureCredential, get_bearer_token_provider

    from citewise.llm.azure_openai import COGNITIVE_SCOPE

    provider = get_bearer_token_provider(DefaultAzureCredential(), COGNITIVE_SCOPE)
    return AsyncAzureOpenAI(azure_endpoint=settings.azure_openai_endpoint,
                            azure_ad_token_provider=provider,
                            api_version=settings.azure_openai_api_version,
                            max_retries=MAX_RETRIES)


def build_runner(settings: Settings):
    """Agentic backends: the model calls `search_policies` itself (citewise.agentic)."""
    if settings.llm_backend == "foundry":
        from citewise.agentic.foundry import build_foundry_runner

        if not settings.foundry_project_endpoint:
            raise RuntimeError("FOUNDRY_PROJECT_ENDPOINT is not set")
        return build_foundry_runner(settings.foundry_project_endpoint,
                                    settings.foundry_agent_name)
    if settings.llm_backend == "agentframework":
        from citewise.agentic.agentframework import AgentFrameworkRunner

        return AgentFrameworkRunner(_async_openai_client(settings),
                                    settings.azure_openai_chat_deployment)
    if settings.llm_backend == "sk":
        from citewise.agentic.sk import SemanticKernelRunner

        return SemanticKernelRunner(_async_openai_client(settings),
                                    settings.azure_openai_chat_deployment)
    raise ValueError(f"{settings.llm_backend!r} is not an agentic backend")


@dataclass
class Pipeline:
    """What the CLI, the API and the eval all call: one place decides fixed vs agentic."""

    settings: Settings
    searcher: Searcher
    answerer: Answerer | None = None
    runner: object | None = None
    shields: object | None = None

    def ask(self, question: str, client: str | None = None) -> Answer:
        from citewise import telemetry

        s = self.settings
        with telemetry.ask_span(s.llm_backend) as span:
            if self.runner is not None:
                from citewise.agentic import ask_agentic

                answer = ask_agentic(question, self.runner, self.searcher, s.top_k,
                                     s.agent_min_coverage, shields=self.shields, client=client)
            else:
                answer = ask(question, self.searcher, self.answerer, s.top_k, s.min_coverage,
                             shields=self.shields, client=client)
            telemetry.record(span, answer)
        return answer


def build_pipeline(settings: Settings) -> Pipeline:
    searcher = build_searcher(settings)
    shields = build_shields(settings)
    if settings.llm_backend in AGENT_LLMS:
        return Pipeline(settings, searcher, runner=build_runner(settings), shields=shields)
    return Pipeline(settings, searcher, answerer=build_answerer(settings), shields=shields)


def build_shields(settings: Settings):
    """Prompt Shields when CITEWISE_PROMPT_SHIELDS=1, else None (offline runs and tests)."""
    if not settings.prompt_shields:
        return None
    if not settings.content_safety_endpoint:
        raise RuntimeError("CITEWISE_PROMPT_SHIELDS=1 needs CONTENT_SAFETY_ENDPOINT")
    from citewise.shields import make_shields

    return make_shields(settings.content_safety_endpoint)
