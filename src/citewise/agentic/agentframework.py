"""Microsoft Agent Framework: `Agent` + `@tool`, on the Foundry resource's chat deployment.

The `search_policies` tool is a closure over the run's `SourceLedger`, so each question gets
its own numbering and search budget. Agent Framework runs the tool-call loop itself.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from pydantic import BaseModel, ConfigDict

from citewise.agentic import (
    AGENT_INSTRUCTIONS,
    SEARCH_TOOL_DESCRIPTION,
    SEARCH_TOOL_NAME,
    SourceLedger,
    parse_draft,
)
from citewise.llm import AnswerError, Draft


class GroundedAnswer(BaseModel):
    """Mirror of ANSWER_SCHEMA (tests check they agree)."""

    model_config = ConfigDict(extra="forbid")
    answerable: bool
    answer: str
    citations: list[str]


class AgentFrameworkRunner:
    def __init__(self, async_client, deployment: str):
        from agent_framework.openai import OpenAIChatCompletionClient

        self.chat = OpenAIChatCompletionClient(model=deployment, async_client=async_client)

    async def _run(self, question: str, ledger: SourceLedger) -> str:
        from agent_framework import Agent, tool

        @tool(name=SEARCH_TOOL_NAME, description=SEARCH_TOOL_DESCRIPTION)
        def search_policies(query: Annotated[str, "What to look for"]) -> str:
            return ledger.search(query)

        agent = Agent(self.chat, AGENT_INSTRUCTIONS, name="citewise", tools=[search_policies],
                      default_options={"temperature": 0, "response_format": GroundedAnswer})
        response = await agent.run(f"Question: {question}")
        return response.text

    def run(self, question: str, ledger: SourceLedger) -> Draft:
        try:
            text = asyncio.run(self._run(question, ledger))
        except AnswerError:
            raise
        except Exception as exc:
            raise AnswerError(f"Agent Framework run failed: {type(exc).__name__}: {exc}") from exc
        return parse_draft(text)
