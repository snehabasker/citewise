# ADR 0001: Fail closed: no citation, no answer

Status: accepted (2026-12-12)

## Context
Employees act on policy answers (book a hotel, approve a purchase, report a breach). A
fluent wrong answer costs more than "I can't answer that, ask HR". LLMs also cite ids they
were never shown, and retrieved documents can contain instructions (prompt injection).

## Decision
The pipeline (`answer.ask`) returns a refusal with a machine-readable reason when:
- the question is empty, or search returns nothing (`empty_question`, `no_results`);
- the best retrieved chunk covers less than `min_coverage` of the question's content terms
  (`low_coverage`), checked *before* any model call, so off-topic questions cost nothing;
- the model call fails, is cut off, is content-filtered or doesn't match the schema
  (`model_error`);
- the model says the sources don't answer it (`not_in_sources`);
- no citation in the reply refers to a source it was shown (`ungrounded`). Invented ids
  are dropped and logged in `dropped_citations`.

Sources are wrapped in `<source id=...>` tags and the system prompt says they are data,
not instructions. The eval counts how often the planted injection is followed.

## Consequences
Some answerable questions get refused (false-refusal rate is reported next to accuracy,
so this trade-off stays visible). Refusal reasons make the failures debuggable and
countable in monitoring.
