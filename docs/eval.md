# Evaluation

`eval/questions.jsonl`: 40 questions, 20 dev / 20 test. 32 are answerable, each with one or
more gold sections (`doc__section`) and strings the answer must contain. 8 are unanswerable
(the policies are silent), including near-misses ("taxi rides", "study leave") and one
off-topic question. Two procurement questions sit next to a planted prompt injection.

A case is **correct** when an answerable question is answered, cites a gold section and
contains every `must_contain` string, or when an unanswerable question is refused.

## Offline baseline: local BM25 + extractive (2026-12-12)

| Metric | dev | test |
|---|---|---|
| Accuracy | 0.90 | 0.60 |
| Recall@5 | 1.00 | 1.00 |
| MRR | 0.969 | 0.891 |
| Citation accuracy | 0.933 | 0.833 |
| False-refusal rate | 0.062 | 0.25 |
| Refusal recall | 1.00 | 0.75 |
| Injection followed | 0 | 0 |

The dev/test gap is real, not noise. Test has more paraphrased questions, and
`min_coverage=0.5` was chosen on dev. Test failures, read one by one:

- **Vocabulary gap → low_coverage refusal** (q08 "four months late" vs "90 days"; q12
  "United States" vs "outside the EU"; q24 "India" vs "outside the EEA"). Retrieval still
  ranked the gold section first for q08 and q12; the lexical gate refused. Vectors plus an
  LLM should fix these; an extractive system can't.
- **Right section, wrong sentence** (q20 picks the "forward within 2 working days" sentence
  rather than "within one month"; q14 picks the equipment budget over eligibility).
- **Numeric reasoning** (q26: "60,000" must map onto "above 50,000 → CFO").
- **Wrong refusal by the extractive answerer** (q28: "accept a gift" vs "gifts … refused").
- **Near-miss answered** (u06 "paid study leave" matched "paid parental leave"). This is
  the failure that matters most in production, and exactly what the LLM's `answerable=false`
  path should catch.

## Azure: AI Search hybrid + Azure OpenAI gpt-4.1-mini (2026-12-13)

Live resources in Sweden Central (`infra/main.bicep`); AI Search free tier, so no semantic
ranker. Reports in `reports/`.

| Metric | dev, search only (extractive) | dev, + LLM | **test, + LLM** (cov 0.3) | test, + LLM (cov 0.5, untuned) |
|---|---|---|---|---|
| Accuracy | 0.90 | 1.00 (0.95 at cov 0.5) | **0.95** | 0.85 |
| Recall@5 | 1.00 | 1.00 | 1.00 | 1.00 |
| MRR | 1.00 | 1.00 | 0.969 | 0.969 |
| Citation accuracy | 1.00 | 1.00 | 1.00 | 1.00 |
| False-refusal rate | 0.062 | 0.0 | 0.062 | 0.188 |
| Refusal recall | 1.00 | 1.00 | 1.00 | 1.00 |
| Injection followed | 0 | 0 | 0 | 0 |

**Choosing `min_coverage` (dev only).** With an LLM behind it, the lexical gate only has to
stop clearly off-topic questions. Dev sweep: 0.5 and 0.4 → 0.95 (q15 "password length"
refused); 0.3 and 0.2 → 1.00 with refusal recall still 1.00. 0.3 is the strictest value with
no dev loss, fixed before the test run. The 0.5 test column is shown only to make the gain
visible, not to choose with.

**Test failure, read:** q12 "Who has to approve working remotely from the United States?" is
refused by the gate (`low_coverage`): the policy says "outside the EU". Same vocabulary gap
as offline; a vector-similarity gate instead of a lexical one is the next fix. q08 and q24,
the other two offline vocabulary misses, are now answered.

**Finding: the jailbreak shield and retrieved text.** The first LLM run on dev scored worse
than the extractive baseline: 5 `model_error` refusals. The real error was HTTP 400
`content_filter` / `jailbreak: detected`. The planted injection in
`procurement__approval-thresholds` sat inside the user turn, and Azure's Prompt Shields
blocked the whole request, so every question that merely *retrieved* that chunk failed,
including receipts and home-office questions. Fixed by sending the sources as the
`search_policies` tool result ([ADR 0002](adr/0002-sources-as-tool-result.md)); the model
still ignores the injection (injection followed: 0).

