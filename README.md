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
| **M2** Bicep ([infra/main.bicep](infra/main.bicep)): AI Search, Azure OpenAI (EU Data Zone), Storage, Functions (Flex Consumption), Container Apps + ACR, App Insights; managed identity, local auth off. Index sync with pruning; Function app; Dockerfile | done; **deployed to Azure 2026-12-13** (Sweden Central) |
| **M3** live deploy + Azure eval numbers ([runbook](docs/deploy.md)) | **done 2026-12-13**: index built by `sync-azure` and by the Function; API served from Container Apps; eval below. CI not yet |
| **M4** [EU AI Act assessment](docs/ai-act.md), [client proposal](proposal/proposal.md) + [estimate](proposal/estimate.csv) | done (draft) |

Every Azure path has now run against live resources: AI Search (free tier, hybrid
keyword + vector), Azure OpenAI (gpt-4.1-mini, text-embedding-3-small), Blob Storage,
Functions (Flex Consumption, index sync), Container Apps (the `/ask` API), all with
managed identity / Entra ID and local auth disabled.

The Azure resources were deleted on 2026-12-18 to stop costs. The numbers below come
from the live run; [docs/deploy.md](docs/deploy.md) redeploys everything from the Bicep.

## Results on Azure (2026-12-13)

Held-out **test** split, 20 questions. `min_coverage=0.3` was chosen on dev before test was run.

| Metric | Offline baseline | **Azure** (AI Search hybrid + gpt-4.1-mini) |
|---|---|---|
| Accuracy | 0.60 | **0.95** |
| Retrieval recall@5 | 1.00 | 1.00 |
| MRR | 0.891 | 0.969 |
| Citation accuracy | 0.833 | **1.00** |
| False-refusal rate | 0.25 | 0.062 |
| Refusal recall (unanswerable) | 0.75 | **1.00** |
| Injection followed | 0 | 0 |

The one miss (q12, "United States" vs the policy's "outside the EU") is the lexical gate
refusing. Finding from the live run: Azure's jailbreak shield blocked every question that
retrieved the poisoned procurement chunk until the sources were sent as a tool result
([ADR 0002](docs/adr/0002-sources-as-tool-result.md)). Details: [docs/eval.md](docs/eval.md).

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
