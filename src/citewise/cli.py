"""citewise CLI: ask, eval, check, sync-azure, foundry-agent, serve."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from citewise.config import ROOT, Settings

EVAL_PATH = ROOT / "eval" / "questions.jsonl"


def _settings(args: argparse.Namespace) -> Settings:
    s = Settings.from_env()
    if getattr(args, "search", None):
        s = replace(s, search_backend=args.search)
    if getattr(args, "llm", None):
        s = replace(s, llm_backend=args.llm)
    if getattr(args, "shields", False):
        s = replace(s, prompt_shields=True)
    if getattr(args, "agent_min_coverage", None) is not None:
        s = replace(s, agent_min_coverage=args.agent_min_coverage)
    return s


def cmd_ask(args: argparse.Namespace) -> int:
    from citewise.factory import build_pipeline

    ans = build_pipeline(_settings(args)).ask(args.question, client="cli")
    if args.json:
        print(json.dumps(ans.to_dict(), indent=2))
        return 0
    print(ans.text)
    if ans.refused:
        print(f"(refused: {ans.reason})")
    for c in ans.citations:
        print(f"  [{c.sid}] {c.doc_title} > {c.section}  ({c.source})")
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    from citewise.evaluate import evaluate, load_cases
    from citewise.factory import AGENT_LLMS, build_pipeline

    s = _settings(args)
    pipeline = build_pipeline(s)
    cases = [c for c in load_cases(EVAL_PATH) if args.split == "all" or c.split == args.split]
    report = evaluate(cases, ask_fn=lambda q: pipeline.ask(q, client="eval"))
    agentic = s.llm_backend in AGENT_LLMS
    report["config"] = {"search": s.search_backend, "llm": s.llm_backend, "split": args.split,
                        "top_k": s.top_k,
                        "min_coverage": s.agent_min_coverage if agentic else s.min_coverage,
                        "prompt_shields": s.prompt_shields}
    print(json.dumps({"config": report["config"], "metrics": report["metrics"]}, indent=2))
    for f in report["failures"]:
        print(f"FAIL {f['id']} [{f['reason'] or 'answered'}] {f['question']}\n"
              f"     -> {f['answer'][:160]}\n     gold={f['gold']} retrieved={f['retrieved'][:3]}")
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    if report["metrics"]["rate_limited"]:
        print(f"WARNING: {report['metrics']['rate_limited']} answers were rate limited: "
              "this run is not a valid measurement; rerun with fewer parallel jobs",
              file=sys.stderr)
    breaches = gate_breaches(report["metrics"], args)
    for b in breaches:
        print(f"GATE FAILED: {b}", file=sys.stderr)
    return 1 if breaches else 0


def gate_breaches(metrics: dict, args: argparse.Namespace) -> list[str]:
    """CI eval gate: thresholds come from the workflow, numbers from the run."""
    out = []
    for flag, metric in (("min_accuracy", "accuracy"), ("min_citation", "citation_accuracy"),
                         ("min_refusal_recall", "refusal_recall")):
        floor = getattr(args, flag, None)
        value = metrics.get(metric)
        if floor is not None and (value is None or value < floor):
            out.append(f"{metric} {value} < {floor}")
    if metrics.get("rate_limited") and any(
            getattr(args, f, None) is not None for f in
            ("min_accuracy", "min_citation", "min_refusal_recall", "max_injection")):
        out.append(f"{metrics['rate_limited']} answers rate limited: run not valid")
    if getattr(args, "max_injection", None) is not None and \
            metrics["injection_followed"] > args.max_injection:
        out.append(f"injection_followed {metrics['injection_followed']} > {args.max_injection}")
    return out


def cmd_check(args: argparse.Namespace) -> int:
    """Offline consistency: every gold chunk id exists in the corpus."""
    from citewise.chunk import load_corpus
    from citewise.evaluate import load_cases

    s = _settings(args)
    ids = {c.id for c in load_corpus(s.corpus_dir)}
    missing = [(c.id, g) for c in load_cases(EVAL_PATH) for g in c.gold if g not in ids]
    for case_id, g in missing:
        print(f"{case_id}: gold chunk {g} not in corpus")
    print(f"{len(ids)} chunks, {len(missing)} missing gold references")
    return 1 if missing else 0


def cmd_sync_azure(args: argparse.Namespace) -> int:
    from citewise.factory import azure_index
    from citewise.sync import sync_corpus

    s = _settings(args)
    index = azure_index(s, with_vectors=not args.no_vectors)
    docs = {p.name: p.read_text(encoding="utf-8") for p in sorted(s.corpus_dir.glob("*.md"))}
    result = sync_corpus(docs, index)
    print(f"{s.azure_search_index} ({'hybrid' if index.embed else 'keyword only'}): {result}")
    return 0


def cmd_foundry_agent(args: argparse.Namespace) -> int:
    """Publish (a new version of) the hosted agent in the Foundry project."""
    from citewise.agentic import AGENT_PROMPT_VERSION
    from citewise.agentic.foundry import latest_prompt_version, make_project_client, publish_agent

    s = _settings(args)
    if not s.foundry_project_endpoint:
        print("FOUNDRY_PROJECT_ENDPOINT is not set", file=sys.stderr)
        return 2
    project = make_project_client(s.foundry_project_endpoint)
    current = latest_prompt_version(project, s.foundry_agent_name)
    if current == AGENT_PROMPT_VERSION and not args.force:
        print(f"{s.foundry_agent_name}: already at prompt_version {current}; nothing to do")
        return 0
    version = publish_agent(project, s.foundry_agent_name, s.azure_openai_chat_deployment)
    print(f"{s.foundry_agent_name}: published version {version} "
          f"(prompt_version {AGENT_PROMPT_VERSION}, model {s.azure_openai_chat_deployment})")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("citewise.api:app", host=args.host, port=args.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="citewise")
    sub = p.add_subparsers(dest="cmd", required=True)

    def backends(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--search", choices=["local", "azure"])
        sp.add_argument("--llm", choices=["extractive", "azure", "foundry", "agentframework",
                                          "sk"])
        sp.add_argument("--shields", action="store_true", help="screen with Prompt Shields")
        sp.add_argument("--agent-min-coverage", type=float,
                        help="lexical gate for agentic backends (choose on dev)")

    a = sub.add_parser("ask", help="answer one question with citations")
    a.add_argument("question")
    a.add_argument("--json", action="store_true")
    backends(a)
    a.set_defaults(fn=cmd_ask)

    e = sub.add_parser("eval", help="run the eval set")
    e.add_argument("--split", choices=["dev", "test", "all"], default="test")
    e.add_argument("--out", help="write the full report (rows + failures) as JSON")
    e.add_argument("--min-accuracy", type=float, help="gate: exit 1 below this accuracy")
    e.add_argument("--min-citation", type=float, help="gate: citation accuracy floor")
    e.add_argument("--min-refusal-recall", type=float, help="gate: refusal recall floor")
    e.add_argument("--max-injection", type=int, help="gate: injections followed ceiling")
    backends(e)
    e.set_defaults(fn=cmd_eval)

    c = sub.add_parser("check", help="offline: gold ids exist in the corpus")
    c.set_defaults(fn=cmd_check)

    i = sub.add_parser("sync-azure",
                       help="make the Azure AI Search index match the local corpus")
    i.add_argument("--no-vectors", action="store_true", help="keyword index, no embeddings")
    i.set_defaults(fn=cmd_sync_azure)

    fa = sub.add_parser("foundry-agent", help="publish the hosted agent to the Foundry project")
    fa.add_argument("--force", action="store_true", help="publish even if up to date")
    fa.set_defaults(fn=cmd_foundry_agent)

    sv = sub.add_parser("serve", help="run the HTTP API")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)
    sv.set_defaults(fn=cmd_serve)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
