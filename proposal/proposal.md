# Proposal: Policy assistant for Northwind Logistics

*Sample proposal for a fictional client, written to show how this kind of engagement is
scoped and estimated. Prices are illustrative.*

## 1. The problem
HR, Finance and IT answer the same policy questions every week: hotel limits, carry-over
leave, who approves a purchase, how fast to report a lost laptop. The answers are in six
policy documents on SharePoint, but people don't find them, or they find an old version.

**Goal:** employees get a correct answer with the policy section it comes from, in under
10 seconds, inside Teams. When the policies don't cover something, the assistant says so
and points to the right team instead of guessing.

## 2. Success criteria (agreed in discovery, measured in the pilot)
| Measure | Target |
|---|---|
| Correct, cited answers on the held-out question set | ≥ 85% |
| Unanswerable questions correctly refused | ≥ 90% |
| Answers following an instruction planted in a document | 0 |
| Median response time | < 5 s |
| Pilot users who'd keep using it | ≥ 70% |

The question set is written with the policy owners, so the numbers mean something to them.
The prototype's baseline is in `docs/eval.md`.

## 3. Options
| | A. Custom RAG on Azure (recommended) | B. Microsoft 365 Copilot / Copilot Studio over SharePoint | C. Improve the intranet FAQ |
|---|---|---|---|
| Build effort | ~48 person-days | ~10–15 person-days | ~5 person-days |
| Run cost | ~$150–200 / month (see §6) | per-user Copilot licences, if not already owned | none |
| Answer quality control | full: own eval set, refusal rules, citations enforced | limited: tuning knobs, harder to evaluate systematically | n/a |
| Data residency | EU Data Zone inference, own tenant | Microsoft 365 EU Data Boundary | n/a |
| Fit | best when answers must be auditable and the scope may grow | best if Copilot licences already exist and "good enough" is fine | best if the questions are few and stable |

**Recommendation: A.** The client wants auditable answers with citations and a measured
refusal rate, and expects to add HR systems later. If M365 Copilot licences are already
owned, run a two-week B trial on the same eval set first. The eval set is reusable either
way.

## 4. Scope
**In:** the six policy documents (SharePoint or Blob), nightly sync, a Teams/web chat
front end, Entra ID sign-in, an eval set of 80–100 questions, IaC (Bicep), monitoring, the
AI Act and GDPR documentation, AI-literacy training for policy owners, and a 4-week pilot
with 50 users.

**Out:** actions (approving leave or expenses), personal data lookups ("how many days do
*I* have left?", which needs an HR-system integration and is phase 2), languages other
than English and Dutch, and SLA-backed 24/7 support.

## 5. Plan and estimate
Three-point estimate per workstream (optimistic / most likely / pessimistic, in person-days),
combined with PERT. Details: [estimate.csv](estimate.csv).

| Workstream | O | M | P | Expected |
|---|---|---|---|---|
| Discovery and requirements | 2 | 3 | 5 | 3.2 |
| Azure foundation and IaC | 3 | 5 | 8 | 5.2 |
| Ingestion and indexing | 4 | 6 | 10 | 6.3 |
| Retrieval and answer pipeline | 5 | 8 | 12 | 8.2 |
| Evaluation set and harness | 3 | 5 | 8 | 5.2 |
| Chat UI integration (Teams or web) | 3 | 5 | 9 | 5.3 |
| Security, privacy and AI Act | 2 | 4 | 6 | 4.0 |
| Pilot support and iteration | 4 | 6 | 10 | 6.3 |
| Project management and handover | 3 | 4 | 6 | 4.2 |
| **Total** | 29 | 46 | 74 | **47.8** |

**Quote: 50 person-days.** That is the expected value plus a margin to the ~80th
percentile (σ ≈ 2.6 days, treating workstreams as independent). Workstreams are not
fully independent, though: a slow discovery delays everything. So any overrun beyond
50 days goes through change control, not silent absorption.

**Timeline (~10 weeks, 1.2 FTE blended team: AI engineer, part-time data engineer,
architect and PM):**
- Weeks 1–2: discovery, eval set first draft, Azure foundation.
- Weeks 3–5: MVP. Ingestion, retrieval, answers with citations; eval gate in CI.
- Week 6: hardening, security review, AI Act / DPIA input, Teams UI.
- Weeks 7–10: pilot with 50 users; weekly review of refusals and wrong answers; handover.

**Go / no-go after week 5:** if the MVP is below 75% on the held-out set, stop or re-scope
before the pilot. It costs about 25 days to find out.

## 6. Azure run cost (production, ~1,000 employees)
Assumptions: 13,000 questions a month (three per employee per week), ~2,000 input and
~250 output tokens per question.

| Item | Monthly (USD, list) |
|---|---|
| Azure OpenAI gpt-4.1-mini (26M in, 3.3M out tokens) | ~$16 |
| Embeddings (re-index of six documents nightly) | < $1 |
| AI Search Basic (free tier is too small for production) | ~$75 |
| Semantic ranker (~13k queries) | ~$12 |
| Container Apps (API, scales to zero at night) | ~$10–30 |
| Functions Flex Consumption, Storage, ACR Basic | ~$10 |
| Log Analytics / Application Insights | ~$10–20 |
| **Total** | **~$135–175** |

Prices change and differ by region: confirm in the Azure Pricing Calculator before signing.
Model cost is small. Search tier and logging dominate, so they are where to optimise.

## 7. Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Policies contradict each other or are out of date | High | Discovery inventory; the assistant cites sources, so contradictions surface fast; a named owner per document. |
| Scope creep into decisions (leave approval) changes the AI Act class | Medium | Out of scope in this proposal; any change triggers re-assessment (docs/ai-act.md §3). |
| Model quota in the EU Data Zone | Medium | Check quota in week 1; fall back to a Global deployment only with the DPO's agreement. |
| Low adoption | Medium | Teams, not a new portal; the pilot measures intent to keep using it. |
| Prompt injection through an edited policy | Low | Write access limited to owners; injection case in the eval; answers must cite. |

## 8. Assumptions
The client provides a named owner per policy, an Azure subscription with Owner rights
for setup, and Teams admin approval for the app. Pilot users are available for a
15-minute feedback session.
