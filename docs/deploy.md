# Deploy to Azure (runbook)

Everything is in one resource group, so teardown is one command. Region: **Sweden Central**
(EU, broad model availability). Inference uses the EU Data Zone SKU by default.

> Status: **run end to end on 2026-12-13** on a new free-trial subscription. What actually
> happened, and what differed from the plan:
> - `az bicep build` was clean on the first compile.
> - Resource providers had to be registered first (`az provider register -n Microsoft.CognitiveServices`,
>   `Microsoft.Search`, `Microsoft.App`, `Microsoft.Web`, `Microsoft.ContainerRegistry`, ...); before that the
>   quota list is empty.
> - Quota: `DataZoneStandard` gpt-4.1-mini = 0 on the trial, so chat runs as `GlobalStandard`
>   (`-p chatSku=GlobalStandard`). text-embedding-3-small has no regional `Standard` SKU in Sweden
>   Central; it runs as `DataZoneStandard` (new `embedSku` parameter).
> - `az acr build` is refused on free-trial subscriptions (`TasksOperationsNotAllowed`): build
>   locally and push instead (step 3).
> - Setting the jailbreak filter to annotate-only through a custom `raiPolicies` resource was
>   accepted but not enforced on this subscription; the fix is in the code instead (ADR 0002).

## 0. Prerequisites
```powershell
winget install Microsoft.AzureCLI          # then open a new terminal
az login
az bicep install
az bicep build --file infra/main.bicep     # compile + lint; must be clean
```
On a free-trial subscription, check model quota first. If DataZoneStandard has no quota,
deploy with `-p chatSku=GlobalStandard` and note in docs/ai-act.md that inference is then
not pinned to the EU.
```powershell
az cognitiveservices usage list -l swedencentral -o table | Select-String "gpt-4.1-mini|embedding-3-small"
```

## 1. Infrastructure
```powershell
az group create -n rg-citewise -l swedencentral
$me = az ad signed-in-user show --query id -o tsv
az deployment group create -g rg-citewise -f infra/main.bicep -p deployerPrincipalId=$me `
   --query properties.outputs
```
Copy `searchEndpoint`, `openaiEndpoint` and the deployment names into `.env`. Leave the
keys empty: local auth is disabled, and `az login` is the credential.

## 2. Index and evaluate (from the laptop)
```powershell
.\.venv\Scripts\citewise.exe sync-azure                     # create index, embed, upload, prune
.\.venv\Scripts\citewise.exe eval --search azure --split dev --out reports/azure-search-dev.json
.\.venv\Scripts\citewise.exe eval --search azure --llm azure --split dev
.\.venv\Scripts\citewise.exe eval --search azure --llm azure --split test --out reports/azure-full-test.json
```
Tune `CITEWISE_MIN_COVERAGE` / `CITEWISE_TOP_K` on dev only. Add the numbers to docs/eval.md.

## 3. API on Container Apps
```powershell
$acr = az deployment group show -g rg-citewise -n main --query properties.outputs.registryLoginServer.value -o tsv
# az acr build -r $acr.Split('.')[0] -t citewise-api:0.1.0 .   # refused on free trials; instead:
docker build -t "$acr/citewise-api:0.1.0" .
az acr login -n $acr.Split('.')[0]
docker push "$acr/citewise-api:0.1.0"
az deployment group create -g rg-citewise -f infra/main.bicep `
   -p deployerPrincipalId=$me apiImage="$acr/citewise-api:0.1.0"
$url = az deployment group show -g rg-citewise -n main --query properties.outputs.apiUrl.value -o tsv
Invoke-RestMethod "$url/ask" -Method Post -ContentType application/json `
   -Body '{"question":"What is the maximum hotel rate in Paris?"}'
```

## 4. Index sync on Functions
```powershell
$st = (az deployment group show -g rg-citewise -n main --query properties.outputs.storageBlobEndpoint.value -o tsv).Split('/')[2].Split('.')[0]
az storage blob upload-batch --account-name $st -d corpus -s corpus --auth-mode login
.\.venv\Scripts\python.exe scripts/package_function.py
$func = az deployment group show -g rg-citewise -n main --query properties.outputs.functionAppName.value -o tsv
az functionapp deployment source config-zip -g rg-citewise -n $func --src dist/function.zip --build-remote true
# on-demand run (function key from the portal or `az functionapp keys list`)
```

## 5. Tear down (do this when done)
```powershell
az group delete -n rg-citewise --yes --no-wait
az cognitiveservices account list-deleted -o table   # OpenAI accounts are soft-deleted
az cognitiveservices account purge -l swedencentral -g rg-citewise -n <openai-name>
```

## Cost while it runs (list prices; check the Azure pricing calculator)
- AI Search **free** tier: no charge (one per subscription; 50 MB; no semantic ranker).
- Azure OpenAI: pay per token. The full 40-question eval is roughly 100k tokens, which
  costs cents.
- Container Apps (scale to zero) and Functions Flex Consumption: inside the monthly
  free grants at this volume.
- Container Registry Basic: a few dollars a month. Log Analytics and Storage: cents.
