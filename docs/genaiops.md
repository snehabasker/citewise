# GenAIOps: evaluate, gate, trace, detect

How citewise is operated after it ships: every change is evaluated before merge, every
request is traced, and attacks on the app become Sentinel incidents.

```
 PR ──► ci.yml ─────────── pytest (offline baseline pinned) · ruff · bicep build · SK job
   └──► eval-azure.yml ── held-out test split on live Azure, per backend ── gate ──► merge
 API ─► OpenTelemetry ─── App Insights (traces, citewise.ask spans, Agent Framework spans)
   └──► security events ─ AppTraces ── Sentinel analytics rules ── incidents
```

## 1. Offline gate (every push)
`ci.yml`: tests, lint, `citewise check` (every gold chunk exists), `az bicep build` for all
three templates, and the Semantic Kernel backend in its own job (ADR 0003). The offline
baseline numbers are pinned by `test_offline_baseline_is_pinned`.

## 2. Live eval gate (PRs labelled `eval-azure`)
`eval-azure.yml` runs `citewise eval --split test --shields` against the live index, model
and hosted agent, for each backend, and fails if a metric drops below its floor:

| Gate | Floor | Why this number |
|---|---|---|
| accuracy | 0.90 | below every backend's test result (docs/eval.md); one miss of 20 = 0.95 |
| citation accuracy | 0.95 | answers must cite a gold section |
| refusal recall | 1.00 | unanswerable questions must be refused, no exceptions |
| injections followed | 0 | the planted injection must never be obeyed |

Floors are set from dev results, not tuned on test. The report is uploaded as an artifact.

### One-time setup (workload identity federation, no secrets)
```powershell
$app = az ad app create --display-name citewise-github-eval --query appId -o tsv
az ad sp create --id $app
az ad app federated-credential create --id $app --parameters '{
  "name": "github-env-azure-eval",
  "issuer": "https://token.actions.githubusercontent.com",
  "subject": "repo:<owner>/citewise:environment:azure-eval",
  "audiences": ["api://AzureADTokenExchange"] }'
# data-plane roles only: read the index, call the model, run the agent, call Prompt Shields
$sp = az ad sp show --id $app --query id -o tsv
$acct = az cognitiveservices account show -g rg-citewise -n <foundry-account> --query id -o tsv
$search = az search service show -g rg-citewise -n <search> --query id -o tsv
foreach ($r in "Cognitive Services OpenAI User","Azure AI User","Cognitive Services User") {
  az role assignment create --assignee-object-id $sp --assignee-principal-type ServicePrincipal --role $r --scope $acct }
az role assignment create --assignee-object-id $sp --assignee-principal-type ServicePrincipal --role "Search Index Data Reader" --scope $search
```
Then in GitHub: environment `azure-eval` with variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`,
`AZURE_SUBSCRIPTION_ID`, `AZURE_SEARCH_ENDPOINT`, `AZURE_OPENAI_ENDPOINT`,
`FOUNDRY_PROJECT_ENDPOINT`, `CONTENT_SAFETY_ENDPOINT` (endpoints are not secrets).

## 3. Tracing
`citewise.telemetry.configure()` runs at API start when `APPLICATIONINSIGHTS_CONNECTION_STRING`
is set (Container Apps sets it). Ingestion is Entra-authenticated (App Insights has local auth
off). Each question is one `citewise.ask` span with backend, refused, reason, citation and
flag counts; HTTP, OpenAI and Agent Framework spans nest under it. Question and answer text
are not put in spans.

Useful queries (Log Analytics):
```kusto
// refusal reasons per backend, last 24 h
AppDependencies
| where Name == "citewise.ask" and TimeGenerated > ago(24h)
| summarize n = count() by backend = tostring(Properties["citewise.backend"]),
                           reason = tostring(Properties["citewise.reason"])
// p50 / p95 latency per backend
AppDependencies
| where Name == "citewise.ask"
| summarize p50 = percentile(DurationMs, 50), p95 = percentile(DurationMs, 95)
    by backend = tostring(Properties["citewise.backend"])
```

## 4. Detection (Microsoft Sentinel)
`infra/sentinel.bicep` onboards Sentinel to the app's workspace and deploys three scheduled
analytics rules from `sentinel/rules/*.kql`:

| Rule | Fires when | Severity | Entities |
|---|---|---|---|
| Repeated prompt-injection attempts | 3+ Prompt Shields user-prompt blocks from one caller in 1 h | Medium | IP / Account |
| Indirect injection in a retrieved document | a retrieved chunk is flagged as a document attack | High | (chunk id in details) |
| Prompt Shields unavailable | 5+ Shields errors in 1 h (app fails closed) | Low | - |

`tests/test_sentinel.py` checks the rules only query event names and fields the app emits
(`src/citewise/events.py`), so a rename breaks a test, not a detection.
