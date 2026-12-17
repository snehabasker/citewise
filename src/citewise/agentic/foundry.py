"""Foundry Agent Service: a hosted prompt agent (Foundry SDK 2.x), called through the Responses API.

The agent's definition (model, instructions, the `search_policies` function tool, the answer
schema) is versioned in the Foundry project by `publish_agent` (`citewise foundry-agent`).
At run time the tool executes here, against our own search index: Foundry asks for a
function call, we run the search through the `SourceLedger`, and send the result back with
`previous_response_id` until the agent returns its JSON answer.

A stale hosted agent is an error, not a surprise: `FoundryRunner` checks that the latest
version carries this code's AGENT_PROMPT_VERSION.
"""

from __future__ import annotations

import json

from citewise.agentic import (
    AGENT_INSTRUCTIONS,
    AGENT_PROMPT_VERSION,
    MAX_SEARCHES,
    SEARCH_TOOL_DESCRIPTION,
    SEARCH_TOOL_NAME,
    SEARCH_TOOL_PARAMETERS,
    SourceLedger,
    parse_draft,
)
from citewise.llm import MAX_RETRIES, AnswerError, Draft
from citewise.llm.azure_openai import ANSWER_SCHEMA


def agent_definition(model: str):
    from azure.ai.projects.models import (
        FunctionTool,
        PromptAgentDefinition,
        PromptAgentDefinitionTextOptions,
        TextResponseFormatJsonSchema,
    )

    return PromptAgentDefinition(
        model=model,
        instructions=AGENT_INSTRUCTIONS,
        temperature=0,
        tools=[FunctionTool(name=SEARCH_TOOL_NAME, description=SEARCH_TOOL_DESCRIPTION,
                            parameters=SEARCH_TOOL_PARAMETERS, strict=True)],
        text=PromptAgentDefinitionTextOptions(format=TextResponseFormatJsonSchema(
            name="grounded_answer", schema=ANSWER_SCHEMA, strict=True)),
    )


def publish_agent(project, name: str, model: str) -> str:
    """Create a new version of the hosted agent. Returns the version id."""
    details = project.agents.create_version(
        agent_name=name,
        definition=agent_definition(model),
        description="Grounded policy Q&A with citations (citewise)",
        metadata={"prompt_version": AGENT_PROMPT_VERSION},
    )
    return str(details.version)


def latest_prompt_version(project, name: str) -> str | None:
    versions = list(project.agents.list_versions(agent_name=name))
    if not versions:
        return None
    latest = max(versions, key=lambda v: int(v.version) if str(v.version).isdigit() else 0)
    return (latest.metadata or {}).get("prompt_version")


class FoundryRunner:
    def __init__(self, openai_client, agent_name: str, max_rounds: int = MAX_SEARCHES + 1):
        self.client = openai_client
        self.agent_name = agent_name
        self.max_rounds = max_rounds

    def _create(self, **kwargs):
        try:
            return self.client.responses.create(
                extra_body={"agent_reference": {"name": self.agent_name,
                                                "type": "agent_reference"}},
                **kwargs,
            )
        except Exception as exc:
            raise AnswerError(f"Foundry agent call failed: {type(exc).__name__}: {exc}") from exc

    def run(self, question: str, ledger: SourceLedger) -> Draft:
        resp = self._create(input=[{"role": "user", "content": f"Question: {question}"}])
        for _ in range(self.max_rounds):
            if getattr(resp, "status", "completed") not in ("completed", None):
                raise AnswerError(f"agent response {resp.status}: "
                                  f"{getattr(resp, 'incomplete_details', None)}")
            calls = [item for item in resp.output if item.type == "function_call"]
            if not calls:
                # The last message is the final answer; earlier ones in the same response
                # are provisional answers the agent gave before searching again.
                messages = [item for item in resp.output if item.type == "message"]
                if not messages:
                    raise AnswerError("agent finished without a message")
                text = "".join(getattr(c, "text", "") for c in messages[-1].content)
                return parse_draft(text)
            outputs = []
            for call in calls:
                if call.name != SEARCH_TOOL_NAME:
                    result = f"Unknown tool {call.name!r}."
                else:
                    try:
                        query = str(json.loads(call.arguments or "{}").get("query", ""))
                    except ValueError:
                        query = ""
                    result = ledger.search(query) if query else "Empty query."
                outputs.append({"type": "function_call_output", "call_id": call.call_id,
                                "output": result})
            resp = self._create(input=outputs, previous_response_id=resp.id)
        raise AnswerError("agent did not finish within the tool-call budget")


def make_project_client(endpoint: str):
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential

    return AIProjectClient(endpoint=endpoint, credential=DefaultAzureCredential())


def build_foundry_runner(endpoint: str, agent_name: str, check_version: bool = True):
    project = make_project_client(endpoint)
    if check_version:
        found = latest_prompt_version(project, agent_name)
        if found != AGENT_PROMPT_VERSION:
            raise RuntimeError(
                f"hosted agent {agent_name!r} has prompt_version {found!r}, code has "
                f"{AGENT_PROMPT_VERSION!r}: run `citewise foundry-agent` to publish it")
    return FoundryRunner(project.get_openai_client(max_retries=MAX_RETRIES), agent_name)
