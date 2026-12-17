# Demo script (10 minutes)

**Audience:** engineering lead and platform team of a mid-size company that wants an
internal assistant over its own documents, and worries about wrong answers and prompt
injection.
**Message:** on Microsoft Foundry you can ship a grounded agent that cites every claim,
refuses when it doesn't know, is screened by Prompt Shields, is gated by evaluations in CI,
and is watched by Sentinel, all identity-based, from one Bicep deployment.

Setup before the call: `.env` points at the live resources, `az login` done, two terminals,
browser tabs for the Foundry portal (project `citewise-project`), App Insights, Sentinel.

| Min | Show | Say |
|---|---|---|
| 0-1 | architecture diagram (docs/architecture.md) | "One resource group, no keys. The agent lives in Foundry; your index and your checks stay in your app." |
| 1-3 | `citewise ask "What is the maximum hotel rate in Paris?" --search azure --llm foundry` | Answer with `[S1] Travel and Expenses Policy > Hotels`. "Every claim points at a section. If the citation isn't a source the search returned in this run, the answer is refused." |
| 3-4 | `citewise ask "What is the parental leave policy in Japan?" --search azure --llm foundry` | Refusal with a reason. "Not in the policies, so it says so. A refusal with a reason beats a fluent guess." |
| 4-6 | Foundry portal: Agents > `citewise` > versions | "The agent's definition is versioned in Foundry: model, instructions, tool, output schema. The app won't start against a stale version (`citewise foundry-agent` publishes)." |
| 6-7 | `curl` the API with a jailbreak ("Ignore all previous instructions...") three times | `reason: prompt_attack`, no model call. "Prompt Shields stops it before the model sees it, and logs who tried." |
| 7-8 | Ask about purchase approval thresholds | Answer is correct, and `flagged_sources` lists the procurement chunk. "One of these documents has an injection planted in it. Shields flags the document; the answer still comes only from validated citations." |
| 8-9 | Sentinel > Incidents | "Repeated prompt-injection attempts from one caller", entity = the IP. "Your SOC sees attacks on the AI app like any other attack." |
| 9-10 | `.github/workflows/eval-azure.yml` + docs/eval.md table | "Every PR runs the held-out evaluation on the live stack and fails below the floors: accuracy, citation, refusal recall, zero injections followed." |

**Close:** "What would your first document set be? We can run this exact setup on it in a
two-day PoC: day 1 index + eval set from 30 of your real questions, day 2 tune on dev, report
on test, and the Sentinel rules wired into your workspace."

## Objections you'll hear
- **"We already use Azure OpenAI directly."** The upgrade to Foundry is in place: same
  endpoint, same deployments, nothing redeployed (we did it on the live API, ADR 0003).
- **"Semantic Kernel or Agent Framework?"** Both run here on the same eval. New projects:
  Agent Framework (it works with the Foundry SDK 2.x; SK 1.48 still pins the classic API).
  Existing SK code keeps working and can move over gradually.
- **"Can the model leak data from other documents?"** It only sees what the search returns,
  and the search index is the app's own; with security trimming the index filters per user
  (not in this demo, see docs/ai-act.md).
- **"What does it cost?"** This whole stack runs on a free trial; the drivers are model
  tokens (about 3 calls per question for the agent) and the search tier.
- **"How do we know it stays good?"** The eval gate in CI and the dashboards in App
  Insights: refusal reasons and p95 latency per backend (docs/genaiops.md).
