"""Local command-line entry point for smoke tests, syncing, serving and site builds."""

import argparse
import json
import sys

from .catalog import Catalog, SOURCES
from .feedback import (
    add_to_ledger,
    default_ledger_path,
    ingest_issue,
    load_ledger,
    parse_issue,
    remove_from_ledger,
)

LEDGER_ACTIONS = ("created", "updated", "duplicate", "marked_broken", "not_indexed")


def _write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _serve(args) -> None:
    from .api import create_server

    server = create_server(None, args.host, args.port, args.rate_limit, quiet=False)
    print(f"Resource Radar JSON API: http://{args.host}:{server.server_address[1]}/api/stats", flush=True)
    if not args.mcp:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return

    import threading

    from .server import run_http

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    mcp_host = args.mcp_host or args.host
    print(f"Resource Radar MCP (streamable HTTP): http://{mcp_host}:{args.mcp_port}{args.mcp_path}", flush=True)
    try:
        run_http(mcp_host, args.mcp_port, args.mcp_path, token=getattr(args, "mcp_token", None))
    finally:
        server.shutdown()
        server.server_close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resource-radar",
        description="Find better tools, faster — local resource discovery for AI agents",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="只读 JSON API（/api/search 等），加 --mcp 同时提供远程 MCP")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--rate-limit", type=int, default=120, help="每 IP 每分钟最多请求数")
    serve.add_argument("--mcp", action="store_true", help="同时启动 MCP streamable HTTP 服务")
    serve.add_argument("--mcp-host", default="")
    serve.add_argument("--mcp-port", type=int, default=8766)
    serve.add_argument("--mcp-path", default="/mcp")
    serve.add_argument("--mcp-token", default=None, help="MCP Bearer token（默认读取环境变量 RESOURCE_RADAR_MCP_TOKEN）")
    mcp_http = sub.add_parser("mcp-http", help="单独启动 MCP streamable HTTP 服务")
    mcp_http.add_argument("--host", default="127.0.0.1")
    mcp_http.add_argument("--port", type=int, default=8000)
    mcp_http.add_argument("--path", default="/mcp")
    mcp_http.add_argument("--token", default=None, help="Bearer token（默认读取环境变量 RESOURCE_RADAR_MCP_TOKEN）")
    sub.add_parser("mcp", help="MCP stdio 模式（等同 python -m resource_radar.server）")
    build_site = sub.add_parser("build-site", help="从 SQLite 生成可离线搜索的静态站")
    build_site.add_argument("--out", default="dist")
    sub.add_parser("status")
    sync = sub.add_parser("sync")
    sync.add_argument("sources", nargs="*", help="可选：只同步指定来源，留空同步全部 28 个来源")
    sync.add_argument("--enrich", type=int, default=0,
                      help="Bounded GitHub API enrichment requests for unenriched repo links")
    enrich = sub.add_parser("enrich", help="批量补全 GitHub Stars / 协议 / 最近提交（可增量、带限速与 GITHUB_TOKEN）")
    enrich.add_argument("--limit", type=int, default=500, help="最多请求多少个 GitHub 仓库（去重后）")
    enrich.add_argument("--workers", type=int, default=4, help="并发请求数（1-8）")
    sub.add_parser("reclassify", help="按最新关键词规则重分类现有 other 条目")
    search = sub.add_parser("search")
    search.add_argument("query", nargs="?", default="")
    search.add_argument("--source", default="")
    search.add_argument("--category", default="")
    search.add_argument("--status", default="")
    search.add_argument("--sort", default="relevance",
                        choices=["relevance", "score", "stars", "sources", "recent", "title"])
    search.add_argument("--limit", type=int, default=10)
    check = sub.add_parser("check")
    check.add_argument("--limit", type=int, default=200)
    check.add_argument("--workers", type=int, default=8)
    check.add_argument("--timeout", type=float, default=8.0)
    check.add_argument("--delay", type=float, default=0.5, help="Minimum seconds between requests to the same host")
    check.add_argument("--source", default="")
    feedback = sub.add_parser("feedback", help="处理 GitHub Issue 表单（提交资源 / 失效反馈），幂等写入索引")
    feedback.add_argument("--issue-json", required=True,
                          help="GitHub issue JSON 文件（也可为仅含 body 的 JSON 或 Markdown 正文；- 表示标准输入）")
    feedback.add_argument("--form", default="auto", choices=["auto", "submit", "broken"])
    feedback.add_argument("--ledger", default="", help="反馈账本 JSON 路径（提供时先按账本对齐 DB，再把本次反馈记入账本）")
    ingest = sub.add_parser("ingest", help="自动入库：解析 GitHub issue 事件/JSON，幂等写库并生成评论（workflow 用）")
    ingest.add_argument("--issue-json", required=True,
                        help="GitHub issue 事件 JSON（含 issue 字段）或 issue JSON 文件；- 表示标准输入")
    ingest.add_argument("--form", default="auto", choices=["auto", "submit", "broken"])
    ingest.add_argument("--force", action="store_true", help="忽略 ingested 标签与表单闸门，强制处理")
    ingest.add_argument("--ledger", default="", help="反馈账本 JSON 路径（先按账本对齐 DB，再把本次反馈记入账本）")
    ingest.add_argument("--result-out", default="", help="把处理结果 JSON 写到该文件")
    ingest.add_argument("--comment-out", default="", help="把回复 issue 的评论 Markdown 写到该文件")
    ledger = sub.add_parser("ledger", help="查看或清理反馈账本（data/feedback.json）")
    ledger.add_argument("action", choices=["list", "remove"])
    ledger.add_argument("--url", default="", help="remove 时要清理的资源链接")
    ledger.add_argument("--kind", default="", choices=["", "submit", "broken"])
    ledger.add_argument("--path", default="", help="账本路径，默认 data/feedback.json（或 RESOURCE_RADAR_LEDGER）")
    score = sub.add_parser("score", help="重算全部资源的 0–100 质量评分")
    score.add_argument("--rank", type=int, default=10, help="输出前 N 条高分榜预览")
    return parser


def unknown_sources(names) -> list[str]:
    return [name for name in (names or []) if name not in SOURCES]


def main():
    # Windows consoles can use GBK; don't crash on Unicode characters from catalogs.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")

    parser = build_parser()
    args = parser.parse_args()
    if args.command == "serve":
        _serve(args)
        return
    if args.command == "mcp-http":
        from .server import run_http
        run_http(args.host, args.port, args.path, token=args.token)
        return
    if args.command == "mcp":
        from .server import main as run_server
        run_server()
        return
    if args.command == "build-site":
        from .site import build_site
        try:
            result = build_site(None, args.out)
        except ValueError as exc:
            print(f"构建静态站失败：{exc}", file=sys.stderr)
            raise SystemExit(1)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    if args.command == "sync":
        bad = unknown_sources(args.sources)
        if bad:
            print(f"未知来源：{', '.join(bad)}；可用来源：{', '.join(SOURCES)}", file=sys.stderr)
            raise SystemExit(2)
    cat = Catalog()
    try:
        if args.command == "sync":
            runs = cat.sync(args.sources)
            result = {"runs": runs, "indexed": cat.count()}
            if args.enrich:
                result["github_enrichment"] = cat.enrich_github(args.enrich)
        elif args.command == "search":
            result = cat.search(args.query, args.source, args.limit, category=args.category,
                                status=args.status, sort=args.sort)
        elif args.command == "check":
            result = cat.check(args.limit, args.workers, args.timeout, args.delay, args.source)
        elif args.command == "enrich":
            result = cat.enrich_github(args.limit, workers=args.workers)
        elif args.command == "reclassify":
            result = cat.reclassify()
        elif args.command == "feedback":
            if args.issue_json == "-":
                raw = sys.stdin.read()
            else:
                with open(args.issue_json, encoding="utf-8") as handle:
                    raw = handle.read()
            try:
                parsed = parse_issue(raw, form=args.form)
                if args.ledger:
                    try:
                        cat.apply_ledger(load_ledger(args.ledger), prune=False)
                    except ValueError as exc:
                        print(f"警告：忽略无效账本：{exc}", file=sys.stderr)
                result = cat.apply_feedback(parsed)
            except ValueError as exc:
                print(f"处理 feedback 失败：{exc}", file=sys.stderr)
                raise SystemExit(1)
            result["parsed"] = parsed
            ledger_changed = False
            if args.ledger and result.get("action") in LEDGER_ACTIONS:
                ledger_changed = add_to_ledger(parsed, args.ledger)
            result["ledger_changed"] = ledger_changed
        elif args.command == "ingest":
            if args.issue_json == "-":
                raw = sys.stdin.read()
            else:
                with open(args.issue_json, encoding="utf-8") as handle:
                    raw = handle.read()
            if args.ledger:
                try:
                    cat.apply_ledger(load_ledger(args.ledger), prune=False)
                except ValueError as exc:
                    print(f"警告：忽略无效账本：{exc}", file=sys.stderr)
            result = ingest_issue(raw, cat, form=args.form, force=args.force)
            comment = result.pop("comment", "")
            ledger_changed = False
            if args.ledger and result.get("action") in LEDGER_ACTIONS and isinstance(result.get("parsed"), dict):
                ledger_changed = add_to_ledger(result["parsed"], args.ledger)
            result["ledger_changed"] = ledger_changed
            if args.result_out:
                _write_text(args.result_out, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
            if args.comment_out and comment:
                _write_text(args.comment_out, comment)
        elif args.command == "ledger":
            ledger_path = args.path or default_ledger_path()
            if args.action == "remove":
                if not args.url:
                    raise SystemExit("请用 --url 指定要清理的资源链接")
                removed = remove_from_ledger(args.url, args.kind, ledger_path)
                result = {"removed": removed, "ledger": ledger_path}
            else:
                entries = load_ledger(ledger_path)
                result = {"count": len(entries), "ledger": ledger_path, "entries": entries}
        elif args.command == "score":
            result = cat.recompute_scores()
            result["top"] = [{"title": r["title"], "score": r["score"], "category": r["category"],
                              "source_count": r["source_count"], "github_stars": r["github_stars"],
                              "status": r["status"]}
                             for r in cat.rankings(limit=args.rank)["overall"]]
        else:
            result = cat.status()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        cat.close()


if __name__ == "__main__":
    main()
