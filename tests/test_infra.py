"""Static checks on infra/main.bicep (it's compiled with `az bicep build` in docs/deploy.md)."""

import re

from citewise.config import ROOT

BICEP = (ROOT / "infra" / "main.bicep").read_text(encoding="utf-8")
CODE = "\n".join(
    p.read_text(encoding="utf-8")
    for p in [*(ROOT / "src").rglob("*.py"), ROOT / "functions" / "function_app.py"]
)


def test_every_app_setting_is_read_by_the_code():
    names = set(re.findall(r"name: '([A-Z][A-Z0-9]*_[A-Z0-9_]+)'", BICEP))
    platform = {"AZURE_CLIENT_ID", "APPLICATIONINSIGHTS_CONNECTION_STRING",
                "APPLICATIONINSIGHTS_AUTHENTICATION_STRING"}
    unread = {n for n in names - platform if f'"{n}"' not in CODE}
    assert not unread, f"bicep sets settings the code never reads: {unread}"


def test_key_based_auth_is_disabled():
    assert BICEP.count("disableLocalAuth: true") == 2  # search + openai
    assert "allowSharedKeyAccess: false" in BICEP
    assert "adminUserEnabled: false" in BICEP
    assert "DisableLocalAuth: true" in BICEP  # application insights


def test_no_secrets_in_outputs():
    outputs = [line for line in BICEP.splitlines() if line.startswith("output ")]
    assert outputs
    assert not any(re.search(r"key|secret|password|connection", o, re.I) for o in outputs)


def test_estimate_totals_add_up():
    import csv
    import math

    rows = list(csv.DictReader((ROOT / "proposal" / "estimate.csv").open(encoding="utf-8")))
    *items, total = rows
    for r in items:
        o, m, p = (float(r[k]) for k in ("optimistic_pd", "most_likely_pd", "pessimistic_pd"))
        assert o <= m <= p
        assert round((o + 4 * m + p) / 6, 1) == float(r["pert_expected_pd"])
    for col in ("optimistic_pd", "most_likely_pd", "pessimistic_pd"):
        assert sum(float(r[col]) for r in items) == float(total[col])
    sd = math.sqrt(sum(((float(r["pessimistic_pd"]) - float(r["optimistic_pd"])) / 6) ** 2
                       for r in items))
    assert round(sd, 2) == float(total["pert_sd_pd"])


def test_openai_account_is_a_foundry_resource_with_a_project():
    # Upgraded in place (ADR 0003): same resource name, so the endpoint and deployments stay.
    assert "kind: 'AIServices'" in BICEP
    assert "kind: 'OpenAI'" not in BICEP
    assert "allowProjectManagement: true" in BICEP
    assert "Microsoft.CognitiveServices/accounts/projects@" in BICEP


def test_app_identity_can_run_agents_and_prompt_shields():
    block = BICEP.split("resource idFoundry", 1)[1].split("\nresource ", 1)[0]
    assert "roles.azureAiUser" in block and "roles.cognitiveServicesUser" in block
    assert "scope: openai" in block


def test_trial_params_keep_the_live_settings():
    params = (ROOT / "infra" / "trial.bicepparam").read_text(encoding="utf-8")
    assert "using 'main.bicep'" in params
    assert "chatSku = 'GlobalStandard'" in params
    # No object ids or image digests baked into the public repo.
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", params)


def test_deployed_api_defaults_to_the_foundry_agent_with_shields():
    assert "param llmBackend string = 'foundry'" in BICEP
    assert "param promptShields bool = true" in BICEP
    assert "{ name: 'CITEWISE_LLM', value: llmBackend }" in BICEP
