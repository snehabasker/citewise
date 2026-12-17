# EU AI Act assessment: citewise policy assistant

This is a worked assessment for a fictional client (Northwind Logistics B.V., Netherlands).
It shows the reasoning a delivery team would document. It is not legal advice; the client's
legal and privacy officers sign off. Last reviewed 2026-12-12.

## 1. The system
An internal assistant that answers employees' questions about company policies (travel,
leave, security, procurement, data protection). It cites the policy section behind each
answer and refuses when the policies don't cover the question. It takes no decisions and
triggers no actions. Built on Azure OpenAI (a general-purpose AI model) and Azure AI Search.

## 2. Is it an "AI system", and who is who?
- **AI system (Art. 3(1)):** yes. It infers its outputs (answers) from inputs using an LLM.
- **Provider:** Northwind, if it puts the system into service under its own name for its
  own staff (Art. 3(3)). A consultancy that builds it for Northwind is normally a supplier
  to the provider. The contract should say so explicitly.
- **Deployer:** Northwind (Art. 3(4)).
- **GPAI model provider:** OpenAI / Microsoft, for the underlying model. The GPAI duties
  (Chapter V, from 2 Aug 2025) sit with them, not with Northwind. Northwind relies on their
  documentation.

## 3. Risk classification
| Tier | Applies? | Why |
|---|---|---|
| Prohibited (Art. 5) | No | No manipulation, social scoring, emotion recognition at work, or biometrics. |
| High-risk, Annex III §4 (employment) | **No, as scoped** | §4 covers AI used for recruitment, decisions on promotion or termination, task allocation based on behaviour or traits, and monitoring or evaluating workers. The assistant explains policy; it decides nothing about anyone. |
| Transparency (Art. 50) | **Yes** | It interacts directly with people, who must be told they are talking to an AI system. |
| Minimal risk | Remaining | — |

**Scope drift is the main risk.** The classification holds only while the assistant stays
informational. Each of these would trigger a fresh assessment, because it moves toward
Annex III §4:
- using question logs to evaluate or monitor individual employees;
- letting it approve leave, expenses or purchases;
- ranking or screening candidates or employees.

The design blocks the obvious paths. The agent has no action tools ([ADR 0001](adr/0001-fail-closed.md)
covers refusals), and ordinary question logs are not linked to identities (see §5). The one
exception since v2 is security events (blocked attacks), described in §5.

## 4. Obligations and how the build meets them
| Obligation | Applies from | Control in this repo / delivery |
|---|---|---|
| AI literacy (Art. 4) | 2 Feb 2025 | Short training for HR, Finance and IT owners: what it can and can't do, and refusal reasons. Included in the proposal's handover. |
| Inform users they're talking to AI (Art. 50(1)) | 2 Aug 2026* | The UI banner states that it's an AI assistant, may be wrong, and links each answer to its policy source. |
| Machine-readable marking of generated content (Art. 50(2)) | 2 Aug 2026* | Answers are internal and never published. Confirm with counsel whether the API should add a marker field anyway; it's cheap (`"generated_by": "citewise"`). |
| Use according to the model provider's instructions | ongoing | Azure OpenAI terms and code of conduct; content filters left on. A filtered reply becomes a refusal (`model_error`). |

\* The Commission's 2025 "digital omnibus" proposal would move some application dates.
Check the dates that are in force before the client relies on this table.

Voluntary good practice for a non-high-risk system is cheap here, and it helps if the
scope ever grows:
- **Accuracy and robustness:** a held-out eval (`docs/eval.md`) with refusal recall and a
  planted prompt-injection case, re-run on every prompt or retrieval change
  (`PROMPT_VERSION` is enforced by a test).
- **Traceability:** every answer carries its citations and a machine-readable refusal reason.
- **Human oversight:** policy owners review a weekly sample of refusals and answers during
  the pilot.

## 5. Related law the AI Act doesn't replace
- **GDPR.** The policies hold no personal data, but questions can ("my sick leave after
  surgery…"). So:
  - log question text only with a short retention period, or not at all;
  - keep no user identity in the eval or analytics logs. Traces (`citewise.ask` spans) carry
    backend, outcome and counts, not question text and not the caller;
  - **security events are the exception (v2).** When Prompt Shields blocks a question as an
    attack, the event records the caller (Entra principal, or IP) and the first 200
    characters of the question, so Sentinel can raise an incident on repeated attempts.
    Purpose: security of the system (GDPR art. 6(1)(f), legitimate interest; NIS2). Scope:
    blocked attacks only, never ordinary questions. Retention: 30 days (workspace setting).
    Access: the security team. This must go into the processing register and the
    works-council agreement below; the DPIA question should cover it explicitly;
  - pin inference to the EU (Azure OpenAI Data Zone deployment, Sweden Central). **Gap in
    the demo deployment:** the free trial has no DataZoneStandard quota for gpt-4.1-mini, so
    chat runs as GlobalStandard and prompts may be processed outside the EU. Embeddings are
    DataZoneStandard. A production deployment must get Data Zone quota before real questions
    are sent;
  - record the system in the processing register;
  - the DPO decides whether a DPIA is needed.
- **Works council (Dutch WOR art. 27).** A system that can monitor employees needs the
  works council's consent. Not logging identities on ordinary questions keeps the assistant
  outside that; the v2 security events (attack attempts, with the caller) are closer to the
  line and should be agreed with the council explicitly, with the purpose limitation that they
  are used for security incidents only, never for performance or conduct reviews.
- **Security / NIS2.** Prompt injection via documents is tested (eval tag `injection`) and
  screened at run time by Prompt Shields (document attacks are flagged and raise a Sentinel
  incident, docs/genaiops.md). Write access to the corpus container is limited to policy
  owners.

## 6. Open questions for the client
1. Will anyone want to use the logs to "see what employees are worried about"? If so,
   only aggregated and anonymised, with works council agreement.
2. Who owns each policy document, and who approves a change to the corpus?
3. Should Art. 50(2) marking be added now, for consistency with other generative tools?
