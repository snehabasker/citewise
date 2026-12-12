"""citewise CLI: ask, eval, check, index-azure, serve."""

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
    return s


def cmd_ask(args: argparse.Namespace) -> int:
    from citewise.answer import ask
    from citewise.factory import build_answerer, build_searcher

    s = _settings(args)
    ans = ask(args.question, build_searcher(s), build_answerer(s), s.top_k, s.min_coverage)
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
    from citewise.factory import build_answerer, build_searcher

    s = _settings(args)
    cases = [c for c in load_cases(EVAL_PATH) if args.split == "all" or c.split == args.split]
    report = evaluate(cases, build_searcher(s), build_answerer(s), s.top_k, s.min_coverage)
    report["config"] = {"search": s.search_backend, "llm": s.llm_backend, "split": args.split,
                        "top_k": s.top_k, "min_coverage": s.min_coverage}
    print(json.dumps({"config": report["config"], "metrics": report["metrics"]}, indent=2))
    for f in report["failures"]:
        print(f"FAIL {f['id']} [{f['reason'] or 'answered'}] {f['question']}\n"
              f"     -> {f['answer'][:160]}\n     gold={f['gold']} retrieved={f['retrieved'][:3]}")
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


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


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("citewise.api:app", host=args.host, port=args.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="citewise")
    sub = p.add_subparsers(dest="cmd", required=True)

    def backends(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--search", choices=["local", "azure"])
        sp.add_argument("--llm", choices=["extractive", "azure"])

    a = sub.add_parser("ask", help="answer one question with citations")
    a.add_argument("question")
    a.add_argument("--json", action="store_true")
    backends(a)
    a.set_defaults(fn=cmd_ask)

    e = sub.add_parser("eval", help="run the eval set")
    e.add_argument("--split", choices=["dev", "test", "all"], default="test")
    e.add_argument("--out", help="write the full report (rows + failures) as JSON")
    backends(e)
    e.set_defaults(fn=cmd_eval)

    c = sub.add_parser("check", help="offline: gold ids exist in the corpus")
    c.set_defaults(fn=cmd_check)

    i = sub.add_parser("sync-azure",
                       help="make the Azure AI Search index match the local corpus")
    i.add_argument("--no-vectors", action="store_true", help="keyword index, no embeddings")
    i.set_defaults(fn=cmd_sync_azure)

    sv = sub.add_parser("serve", help="run the HTTP API")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)
    sv.set_defaults(fn=cmd_serve)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
