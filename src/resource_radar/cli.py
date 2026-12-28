"""Local command-line entry point for smoke tests, syncing, serving and site builds."""

import argparse
import json
import sys

from .catalog import Catalog, SOURCES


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
        run_http(mcp_host, args.mcp_port, args.mcp_path)
    finally:
        server.shutdown()
        server.server_close()


def main():
    # Windows consoles can use GBK; don't crash on Unicode characters from catalogs.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")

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
    mcp_http = sub.add_parser("mcp-http", help="单独启动 MCP streamable HTTP 服务")
    mcp_http.add_argument("--host", default="127.0.0.1")
    mcp_http.add_argument("--port", type=int, default=8000)
    mcp_http.add_argument("--path", default="/mcp")
    sub.add_parser("mcp", help="MCP stdio 模式（等同 python -m resource_radar.server）")
    build_site = sub.add_parser("build-site", help="从 SQLite 生成可离线搜索的静态站")
    build_site.add_argument("--out", default="dist")
    sub.add_parser("status")
    sync = sub.add_parser("sync")
    sync.add_argument("sources", nargs="*", choices=list(SOURCES))
    sync.add_argument("--enrich", type=int, default=0,
                      help="Bounded GitHub API enrichment requests for unenriched repo links")
    search = sub.add_parser("search")
    search.add_argument("query", nargs="?", default="")
    search.add_argument("--source", default="")
    search.add_argument("--category", default="")
    search.add_argument("--status", default="")
    search.add_argument("--sort", default="relevance", choices=["relevance", "stars", "sources", "recent", "title"])
    search.add_argument("--limit", type=int, default=10)
    check = sub.add_parser("check")
    check.add_argument("--limit", type=int, default=200)
    check.add_argument("--workers", type=int, default=8)
    check.add_argument("--timeout", type=float, default=8.0)
    check.add_argument("--delay", type=float, default=0.5, help="Minimum seconds between requests to the same host")
    check.add_argument("--source", default="")
    args = parser.parse_args()
    if args.command == "serve":
        _serve(args)
        return
    if args.command == "mcp-http":
        from .server import run_http
        run_http(args.host, args.port, args.path)
        return
    if args.command == "mcp":
        from .server import main as run_server
        run_server()
        return
    if args.command == "build-site":
        from .site import build_site
        result = build_site(None, args.out)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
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
        else:
            result = cat.status()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        cat.close()


if __name__ == "__main__":
    main()
