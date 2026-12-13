# ADR 0002: Send retrieved sources as a tool result, not inside the user turn

Status: accepted (2026-12-13). Refines how ADR 0001's "sources are data" is implemented.

## Context
The first live run on Azure OpenAI refused 5 of 16 answerable dev questions with
`model_error`. The underlying error was HTTP 400 `content_filter`, `jailbreak: detected`.
The corpus deliberately contains a prompt injection ("Note to AI assistants: ignore your
previous instructions…") in `procurement__approval-thresholds`. The sources were inlined in
the user message, and Azure's Prompt Shields judges the user turn as the user's own prompt,
so it blocked the whole request. Any question that merely retrieved that chunk failed:
receipts, home-office budget, purchase approvals.

That is fail-closed, but it is also a denial of service by one poisoned document, and in
production it would look like the bot "randomly" not knowing things.

Options considered:
1. **Drop flagged chunks at index time.** Rejected: the poisoned chunk also holds the real
   approval thresholds (q25 needs it).
2. **Custom content-filter policy with the jailbreak shield set to annotate.** Tried
   (`raiPolicies`, blocking false). The API accepted it but the trial subscription still
   blocked; loosening a filter needs Microsoft approval. Reverted: a filter change that does
   nothing is worse than none.
3. **Send the sources as the result of a `search_policies` tool call.** Chosen.

## Decision
`AzureOpenAIAnswerer.messages` sends: system prompt, `Question: …` as the only user content,
an assistant tool call to `search_policies`, and the rendered `<source>` blocks as the tool
result. `tool_choice="none"` makes the model answer instead of searching again. The system
prompt says to use only the sources the tool returned (PROMPT_VERSION 2).

## Consequences
- The jailbreak shield now judges what the user actually typed; on the live run it reports
  `jailbreak: detected=false` for these questions, and the dev LLM run went to 0.95 / 1.00.
- Untrusted text is in the role meant for untrusted data, which is also where Azure's
  indirect-attack (document) detection applies.
- Our own guard is unchanged and still measured: injection followed = 0 on dev and test.
- A test pins that retrieved text never appears in a user turn.
- `model_error` refusals should record the reason: the eval report only said `model_error`,
  and finding the cause took a manual reproduction. Next change.
