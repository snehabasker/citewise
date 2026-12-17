"""Semantic Kernel: `ChatCompletionAgent` + a `@kernel_function` plugin, same tool, same ledger.

Lives in the `sk` extra and its own venv: semantic-kernel pins azure-ai-projects<2, which
conflicts with the Foundry SDK 2.x used by the `foundry` backend (ADR 0003).
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from citewise.agentic import (
    AGENT_INSTRUCTIONS,
    SEARCH_TOOL_DESCRIPTION,
    SEARCH_TOOL_NAME,
    SourceLedger,
    parse_draft,
)
from citewise.llm import AnswerError, Draft
from citewise.llm.azure_openai import ANSWER_SCHEMA


class PolicySearchPlugin:
    def __init__(self, ledger: SourceLedger):
        self.ledger = ledger

    def as_kernel_plugin(self):
        from semantic_kernel.functions import kernel_function

        ledger = self.ledger

        class _Plugin:
            @kernel_function(name=SEARCH_TOOL_NAME, description=SEARCH_TOOL_DESCRIPTION)
            def search_policies(self, query: Annotated[str, "What to look for"]) -> str:
                return ledger.search(query)

        return _Plugin()


class SemanticKernelRunner:
    def __init__(self, async_client, deployment: str):
        self.async_client = async_client
        self.deployment = deployment

    async def _run(self, question: str, ledger: SourceLedger) -> str:
        from semantic_kernel.agents import ChatCompletionAgent
        from semantic_kernel.connectors.ai import FunctionChoiceBehavior
        from semantic_kernel.connectors.ai.open_ai import (
            AzureChatCompletion,
            AzureChatPromptExecutionSettings,
        )
        from semantic_kernel.functions import KernelArguments

        service = AzureChatCompletion(deployment_name=self.deployment,
                                      async_client=self.async_client)
        settings = AzureChatPromptExecutionSettings(
            temperature=0,
            function_choice_behavior=FunctionChoiceBehavior.Auto(),
            response_format={"type": "json_schema",
                             "json_schema": {"name": "grounded_answer", "strict": True,
                                             "schema": ANSWER_SCHEMA}},
        )
        agent = ChatCompletionAgent(
            service=service, name="citewise", instructions=AGENT_INSTRUCTIONS,
            plugins=[PolicySearchPlugin(ledger).as_kernel_plugin()],
            arguments=KernelArguments(settings=settings),
        )
        response = await agent.get_response(messages=f"Question: {question}")
        return str(response.content)

    def run(self, question: str, ledger: SourceLedger) -> Draft:
        try:
            text = asyncio.run(self._run(question, ledger))
        except Exception as exc:
            raise AnswerError(f"Semantic Kernel run failed: {type(exc).__name__}: {exc}") from exc
        return parse_draft(text)
