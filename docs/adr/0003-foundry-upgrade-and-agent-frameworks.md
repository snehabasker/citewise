# ADR 0003: Upgrade the Azure OpenAI account to Foundry in place; Agent Framework first, Semantic Kernel alongside

Status: accepted (2026-12-17).

## Context
v2 adds a hosted agent, evaluations, tracing and Prompt Shields. All of them need a
Microsoft Foundry resource with a project; v1 had a plain Azure OpenAI account
(`kind: OpenAI`) with two deployments that the live API and the index sync use.

Two choices had to be made.

**Where the Foundry project lives.**
1. A second, new Foundry resource next to the Azure OpenAI account. Rejected: a second
   gpt-4.1-mini deployment on a free-trial quota, two endpoints to configure, and the
   embedding index tied to the old account.
2. **Upgrade the existing account in place** (`kind: AIServices`,
   `allowProjectManagement: true`), then add a project. Chosen. Microsoft documents this
   path: the endpoint, deployments, RBAC and network settings stay; it can be rolled back.
   This is also the migration most existing Azure OpenAI customers face, so it is worth
   having done once for real.

**Which agent framework.**
`semantic-kernel` 1.48 (latest at the time) pins `azure-ai-projects<2.0`, the classic
Foundry API, so it can't share an environment with Foundry SDK 2.x (`agents.create_version`,
the Responses API). Microsoft Agent Framework 1.28 is GA, is positioned as the successor
of Semantic Kernel and AutoGen, and resolves with `azure-ai-projects` 2.12.

## Decision
- Foundry SDK 2.x and Agent Framework are in the main `foundry` extra; that's the path a
  new customer project should take.
- Semantic Kernel lives in its own `sk` extra, installed in a separate venv (`.venv-sk`).
  It implements the same `search_policies` plugin and runs the same eval, so the two
  frameworks are compared on the same test split rather than by reputation.
- All three agentic backends (`foundry`, `agentframework`, `sk`) end in the same
  citation validation as v1 (ADR 0001): a citation counts only if it points at a source
  that the search tool returned in that run.

## Consequences
- CI has two jobs: the main environment, and an `sk` job.
- When Semantic Kernel moves to `azure-ai-projects` 2.x, or is retired in favour of
  Agent Framework, the `sk` extra is merged or dropped. Re-check this on each SK release.
- Rollback of the Foundry upgrade: see docs/deploy.md.
