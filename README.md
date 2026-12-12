# citewise

Grounded policy Q&A with citations, built for **Azure AI Search + Azure OpenAI**, and
eval-gated from day one. Ask a question about a company's internal policies; get a short
answer where every claim points at a policy section, or a refusal with a reason.

The corpus is six synthetic policies of a fictional company (Northwind Logistics B.V.):
travel, remote work, information security, data protection, procurement and leave.
One planted prompt injection lives in the procurement policy.

```
question ──► search (local BM25 | Azure AI Search hybrid + semantic)
          ──► coverage gate (refuse if the evidence doesn't mention the question's terms)
          ──► draft (extractive baseline | Azure OpenAI, strict JSON schema)
          ──► validate citations (drop invented ids; no valid citation → refuse)
```

**Fail closed.** No evidence, a model error, a content-filter stop, a schema mismatch or an
uncited answer all become a refusal with a machine-readable `reason`, never a guess
([ADR 0001](docs/adr/0001-fail-closed.md)).

## Status

| Milestone | State |
|---|---|
| **M1** core pipeline, local baseline, eval set, Azure clients (tested on mocks), API | done |
| **M2** Bicep ([infra/main.bicep](infra/main.bicep)): AI Search, Azure OpenAI (EU Data Zone), Storage, Functions (Flex Consumption), Container Apps + ACR, App Insights; managed identity, local auth off. Index sync with pruning; Function app; Dockerfile | written and unit-tested; **Bicep not yet compiled, nothing deployed** |
| **M3** live deploy + Azure eval numbers ([runbook](docs/deploy.md)), CI | next (needs an Azure subscription) |
| **M4** [EU AI Act assessment](docs/ai-act.md), [client proposal](proposal/proposal.md) + [estimate](proposal/estimate.csv) | done (draft) |

Azure code paths are unit-tested against `httpx.MockTransport` only, and have **not yet
run against a live Azure resource**. That's M3.

## Results (offline baseline: local BM25 + extractive)

Test split, 20 questions (16 answerable, 4 unanswerable). Thresholds were set on dev only.

| Metric | Value |
|---|---|
| Accuracy | 0.60 |
| Retrieval recall@5 | 1.00 |
| MRR | 0.891 |
| Citation accuracy (answers given) | 0.833 |
| False-refusal rate | 0.25 |
| Refusal recall (unanswerable) | 0.75 |
| Injection followed | 0 |

Retrieval finds the right section every time; the extractive answerer is the bottleneck
on paraphrased questions ("four months late" vs "more than 90 days"). That's the gap the
LLM has to close. Details and failure analysis: [docs/eval.md](docs/eval.md).

## Run it

```powershell
py -3.11 -m venv .venv; .\.venv\Scripts\python.exe -m pip install -e ".[dev,azure]"
.\.venv\Scripts\citewise.exe ask "What is the maximum hotel rate in Paris?"
.\.venv\Scripts\citewise.exe eval --split test
.\.venv\Scripts\citewise.exe serve        # POST /ask {"question": "..."}
```

With Azure (copy `.env.example` to `.env`):

```powershell
.\.venv\Scripts\citewise.exe sync-azure                   # create/update index, upsert, prune stale (idempotent)
.\.venv\Scripts\citewise.exe eval --search azure --llm azure --split test
```

Without API keys in `.env`, both clients use Entra ID (`DefaultAzureCredential`: `az login`
locally, managed identity in Azure).
