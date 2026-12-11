"""Command line: saathi serve | import DIR | crawl [URL ...] | ask "question" | status"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path


def _services():
    from .api import Services
    from .config import get_settings

    return Services(get_settings())


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="saathi", description="AU Saathi prototype")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the API, widget and admin console")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--workers", type=int, default=1, help="worker processes (use >1 for load)")
    i = sub.add_parser("import", help="index hand-saved HTML/PDF pages from a folder")
    i.add_argument("path", type=Path)
    c = sub.add_parser("crawl", help="crawl the configured sitemaps (or just the given URLs)")
    c.add_argument("urls", nargs="*")
    a = sub.add_parser("ask", help="ask one question from the terminal")
    a.add_argument("question")
    a.add_argument("--session", default="cli")
    a.add_argument("--json", action="store_true")
    sub.add_parser("status", help="show index and crawl status")
    sub.add_parser("llm-check", help="send one test request to the configured model (uses 1 request of your quota)")
    args = p.parse_args(argv)

    if args.cmd == "llm-check":
        from .config import get_settings
        from .llm import make_llm

        try:
            llm = make_llm(get_settings())
            if llm is None:
                print("SAATHI_LLM_PROVIDER is 'offline': no model is used, answers are extractive.")
                return 0
            out = llm.complete("Reply in one short line.", [{"role": "user", "content": "Say hello in Hindi."}],
                               max_tokens=40)
        except Exception as e:
            print(f"Model check failed: {e}")
            return 1
        print(f"{llm.name} ({getattr(llm, 'model', '')}) works: {out}")
        return 0

    if args.cmd == "serve":
        import uvicorn

        uvicorn.run("saathi.api:create_app", factory=True, host=args.host, port=args.port,
                    workers=args.workers, log_level="warning")
        return 0

    svc = _services()
    if args.cmd == "import":
        run_id = svc.pipeline.import_dir(args.path)
        print(json.dumps(svc.db.one("SELECT * FROM crawl_runs WHERE id=?", (run_id,)), indent=2))
    elif args.cmd == "crawl":
        run_id = asyncio.run(svc.pipeline.crawl(trigger="cli", urls=args.urls or None))
        print(json.dumps(svc.db.one("SELECT * FROM crawl_runs WHERE id=?", (run_id,)), indent=2))
        errs = svc.db.all("SELECT kind, COUNT(*) n FROM crawl_errors WHERE run_id=? GROUP BY kind", (run_id,))
        if errs:
            print("errors by kind:", {e["kind"]: e["n"] for e in errs})
    elif args.cmd == "ask":
        ans = svc.engine.answer(args.session, args.question)
        if args.json:
            print(json.dumps(ans.to_dict(), ensure_ascii=False, indent=2))
        else:
            print(ans.text)
            for cit in ans.citations:
                print(f"  [{cit.n}] {cit.title} - {cit.url}")
            print(f"  ({ans.intent}, {ans.outcome}, confidence {ans.confidence}, {ans.latency_ms} ms)")
    elif args.cmd == "status":
        db = svc.db
        print(json.dumps({
            "index_version": db.live_version(),
            "pages": db.one("SELECT COUNT(*) n FROM pages WHERE status='ok'")["n"],
            "last_run": db.one("SELECT * FROM crawl_runs ORDER BY id DESC LIMIT 1"),
        }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
