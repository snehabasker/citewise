# Architecture

One resource group, identity-based end to end (no keys anywhere), EU region (Sweden Central).

```mermaid
flowchart LR
  user([Employee / app]) -->|POST /ask| api

  subgraph aca[Container Apps]
    api[citewise API<br/>FastAPI]
  end

  subgraph foundry[Microsoft Foundry resource]
    shields[Content Safety<br/>Prompt Shields]
    agent[Hosted agent 'citewise'<br/>prompt agent, versioned]
    models[(gpt-4.1-mini<br/>text-embedding-3-small)]
  end

  search[(Azure AI Search<br/>hybrid: BM25 + vector)]

  api -->|1 screen question| shields
  api -->|2 Responses API| agent
  agent -->|3 function call: search_policies| api
  api -->|4 hybrid query| search
  api -->|5 tool output: numbered sources| agent
  agent --> models
  api -->|6 screen sources| shields
  api -->|7 validate citations<br/>fail closed| user

  subgraph ingest[Event-driven indexing]
    blob[(Blob Storage<br/>corpus/*.md)] -->|BlobCreated / BlobDeleted| eg[Event Grid<br/>system topic]
    eg --> fn[Function<br/>sync + prune]
  end
  fn --> search

  subgraph ops[GenAIOps + security]
    ai[App Insights<br/>OpenTelemetry]
    law[(Log Analytics)]
    sentinel[Microsoft Sentinel<br/>3 analytics rules]
  end
  api -.->|spans, security events| ai --> law --> sentinel
  sentinel -.->|incident| soc([Security team])
```

## Request path
1. **Prompt Shields** screens the question. A jailbreak is refused before any model call and
   logged as a `prompt_attack` security event (with the caller's IP or Entra principal).
2. The API calls the **hosted Foundry agent** through the Responses API (`agent_reference`).
   The agent's definition (model, instructions, tool, answer schema) is versioned in the
   Foundry project; the API refuses to start against a stale version.
3. The agent decides what to search and calls `search_policies` (up to 3 times).
4. The tool runs in the API against **Azure AI Search** (hybrid keyword + vector).
5. Results go back as numbered sources (S1, S2, ...) in a function-call output: retrieved
   text is lower-trust tool data, never part of the user turn (ADR 0002).
6. **Prompt Shields** screens the retrieved sources; an injected document is flagged in the
   response and raises a `document_attack` event (not dropped: ADR 0001).
7. **Citation validation**: a claim counts only if it cites a source the tool actually returned
   in this run. No valid citation, a schema mismatch, a content-filter stop or a timeout all
   become a refusal with a machine-readable reason.

## Choices worth explaining to a customer
| Decision | Why | Record |
|---|---|---|
| Upgrade Azure OpenAI to Foundry **in place** | same endpoint and deployments; zero downtime (the live API answered before and after) | ADR 0003 |
| Agent Framework first, Semantic Kernel alongside | SK 1.48 pins the classic Foundry API; Agent Framework is its successor and works with Foundry SDK 2.x | ADR 0003 |
| Tool runs in the app, not in Foundry | the index, the ledger of what was retrieved and the citation check stay under the app's control | - |
| Sources as tool output | a poisoned document can't make Prompt Shields block every question that retrieves it | ADR 0002 |
| Fail closed | a refusal with a reason beats a fluent guess in a policy assistant | ADR 0001 |
| Managed identity everywhere, local auth off | no keys to leak or rotate | `infra/main.bicep` |
| EU Data Zone where quota allows | GDPR; the free trial had no DataZone quota for chat, so chat is GlobalStandard (documented) | docs/ai-act.md |

## Backends (same eval, same validation)
| `CITEWISE_LLM` | What runs | Where the loop runs |
|---|---|---|
| `extractive` | offline baseline, no model | - |
| `azure` | v1 fixed pipeline: retrieve, gate, one chat call | API |
| `foundry` | hosted Foundry agent (Foundry SDK 2.x) | Foundry Agent Service; tool in API |
| `agentframework` | Microsoft Agent Framework `Agent` + `@tool` | API |
| `sk` | Semantic Kernel `ChatCompletionAgent` + plugin | API (separate env) |
