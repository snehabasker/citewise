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

Azure runs (hybrid, hybrid + semantic ranker, with Azure OpenAI) are added here in M2.
