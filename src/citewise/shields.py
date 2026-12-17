"""Azure AI Content Safety Prompt Shields: screen the question and the retrieved sources.

- A user-prompt attack (jailbreak) is refused before the model sees it: reason "prompt_attack".
- A document attack (an indirect injection inside a retrieved chunk) is *flagged*, not
  dropped: the planted injection sits in a chunk that also holds real approval thresholds
  (ADR 0001/0002), and the model already receives sources as lower-trust tool output.
  Flags are returned with the answer and logged as security events (Sentinel picks them up).
- A Shields outage fails closed for the question check (reason "shield_error") and open
  for document flags (nothing flagged, logged): a refusal is safe, a silent pass is not.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import httpx

API_VERSION = "2024-09-01"
COGNITIVE_SCOPE = "https://cognitiveservices.azure.com/.default"
MAX_DOC_CHARS = 10_000  # service limit per document


class ShieldError(RuntimeError):
    pass


@dataclass(frozen=True)
class ShieldResult:
    prompt_attack: bool
    document_attacks: list[int] = field(default_factory=list)  # indexes into the documents


class PromptShields:
    def __init__(self, endpoint: str, token_provider=None, api_key: str | None = None,
                 http_client: httpx.Client | None = None, timeout: float = 10.0):
        if not token_provider and not api_key:
            raise ValueError("Prompt Shields needs Entra ID (token_provider) or an api key")
        self.url = endpoint.rstrip("/") + "/contentsafety/text:shieldPrompt"
        self.token_provider = token_provider
        self.api_key = api_key
        self.http = http_client or httpx.Client(timeout=timeout)

    def _headers(self) -> dict[str, str]:
        if self.api_key:
            return {"Ocp-Apim-Subscription-Key": self.api_key}
        return {"Authorization": f"Bearer {self.token_provider()}"}

    def check(self, question: str, documents: list[str]) -> ShieldResult:
        body = {"userPrompt": question, "documents": [d[:MAX_DOC_CHARS] for d in documents]}
        try:
            resp = self.http.post(self.url, params={"api-version": API_VERSION},
                                  headers=self._headers(), json=body)
        except httpx.HTTPError as exc:
            raise ShieldError(f"Prompt Shields unreachable: {type(exc).__name__}") from exc
        if resp.status_code != 200:
            raise ShieldError(f"Prompt Shields HTTP {resp.status_code}")
        try:
            data = resp.json()
            prompt = bool(data["userPromptAnalysis"]["attackDetected"])
            docs = [i for i, d in enumerate(data.get("documentsAnalysis") or [])
                    if d.get("attackDetected")]
        except (ValueError, KeyError, TypeError) as exc:
            raise ShieldError("Prompt Shields reply does not match the schema") from exc
        return ShieldResult(prompt, docs)


def make_shields(endpoint: str, api_key: str | None = None) -> PromptShields:
    if api_key:
        return PromptShields(endpoint, api_key=api_key)
    from azure.identity import DefaultAzureCredential, get_bearer_token_provider

    provider = get_bearer_token_provider(DefaultAzureCredential(), COGNITIVE_SCOPE)
    return PromptShields(endpoint, token_provider=provider)
