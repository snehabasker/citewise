# citewise: working agreement

## Commands (Windows; venv at .venv)
- Test: `.\.venv\Scripts\python.exe -m pytest`; lint: `.\.venv\Scripts\python.exe -m ruff check .`
- Eval: `.\.venv\Scripts\citewise.exe eval --split <dev|test|all> [--search azure] [--llm azure]`
- Consistency: `citewise check` (every gold chunk id exists in the corpus)

## Rules
- Tune thresholds (`min_coverage`, extractive `min_sentence_coverage`, top_k) on `dev` only;
  report `test`. Never edit `eval/questions.jsonl` to make a number go up.
- Any change to `text.py`, `search/`, `llm/` or `answer.py` is followed by `citewise eval`
  on both splits; report deltas and read the listed failures. `test_offline_baseline_is_pinned`
  pins the offline numbers: update docs/eval.md and the README table when it moves.
- Changing `SYSTEM_PROMPT` or `ANSWER_SCHEMA` means bumping `PROMPT_VERSION` (a test enforces it).
- Fail closed (ADR 0001): anything the pipeline can't ground becomes a refusal with a reason.
- Unit tests never hit the network; Azure clients are tested on `httpx.MockTransport`.
- No secrets in code; `.env` only (see `.env.example`). Prefer Entra ID / managed identity
  over keys in deployed environments.
- Don't claim anything ran on Azure until it has; the README status table is the source of truth.
- Every bug fixed gets a regression test that fails without the fix.
- Changing a recorded decision means a new ADR in `docs/adr/` that supersedes the old one.
- Commits: no Co-Authored-By Claude trailer.
