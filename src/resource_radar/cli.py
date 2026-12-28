"""Local command-line entry point for smoke tests and syncing."""

import argparse
import json
import sys

from .catalog import Catalog, SOURCES


def main():
    # Windows consoles can use GBK; don't crash on Unicode characters from catalogs.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")

    parser = argparse.ArgumentParser(
        prog="resource-radar",
        description="Find better tools, faster — local resource discovery for AI agents",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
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
        from .server import main as run_server
        run_server()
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
