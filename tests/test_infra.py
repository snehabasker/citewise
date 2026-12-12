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
