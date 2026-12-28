"""Read-only HTTP JSON API built on the standard library http.server."""

from __future__ import annotations

import json
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .catalog import Catalog

SORTS = ("relevance", "score", "stars", "sources", "recent", "title")
STATUSES = ("ok", "dead", "unknown", "reported_broken")
MAX_LIMIT = 100
DEFAULT_LIMIT = 20


class RateLimiter:
    """Sliding-window per-client request limiter."""

    def __init__(self, limit: int = 120, window: float = 60.0):
        self.limit = max(1, int(limit))
        self.window = float(window)
        self.lock = threading.Lock()
        self.hits: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str) -> tuple[bool, float]:
        now = time.monotonic()
        with self.lock:
            bucket = self.hits[key]
            while bucket and now - bucket[0] >= self.window:
                bucket.popleft()
            if len(bucket) >= self.limit:
                return False, self.window - (now - bucket[0])
            bucket.append(now)
            # Drop idle clients so the table stays bounded.
            if len(self.hits) > 4096:
                for stale in [k for k, v in self.hits.items() if not v]:
                    del self.hits[stale]
            return True, 0.0


def _param(query: dict, name: str, default: str = "") -> str:
    values = query.get(name) or []
    return (values[0] if values else default).strip()


def _int_param(query: dict, name: str, default: int, low: int, high: int) -> int:
    raw = _param(query, name)
    try:
        value = int(raw) if raw else default
    except ValueError:
        value = default
    return max(low, min(high, value))


def make_handler(db_path, limiter: RateLimiter, quiet: bool = True):
    class Handler(BaseHTTPRequestHandler):
        server_version = "ResourceRadarAPI/1.0"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # noqa: A003 - stdlib hook
            if not quiet:
                super().log_message(fmt, *args)

        def _send(self, status: int, payload, extra: dict | None = None):
            body = b"" if status == 204 else json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Type-Options", "nosniff")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Cache-Control", "no-store")
            for key, value in (extra or {}).items():
                self.send_header(key, str(value))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_OPTIONS(self):  # noqa: N802 - stdlib hook
            self._send(204, {})

        def do_HEAD(self):  # noqa: N802 - stdlib hook
            self.do_GET()

        def do_GET(self):  # noqa: N802 - stdlib hook
            parsed = urlsplit(self.path)
            route = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query, keep_blank_values=True)
            if route in ("/api/health", "/health", "/"):
                self._send(200, {"status": "ok", "service": "resource-radar", "routes": [
                    "/api/search", "/api/resource", "/api/stats", "/api/sources"]})
                return
            allowed, retry_after = limiter.allow(self.client_address[0])
            if not allowed:
                self._send(429, {"error": "请求过于频繁，请稍后再试", "retry_after_seconds": round(retry_after, 1)},
                           {"Retry-After": max(1, int(retry_after + 0.999))})
                return
            if route == "/api/search":
                self._search(query)
            elif route == "/api/resource":
                self._resource(query)
            elif route == "/api/stats":
                self._stats()
            elif route == "/api/sources":
                self._sources()
            else:
                self._send(404, {"error": "未知接口", "routes": [
                    "/api/search", "/api/resource", "/api/stats", "/api/sources"]})

        def _search(self, query: dict):
            q = _param(query, "q")[:140]
            source = _param(query, "source")[:80]
            category = _param(query, "category")[:40]
            status = _param(query, "status").lower()
            sort = _param(query, "sort", "relevance").lower() or "relevance"
            if not q and not (source or category or status):
                self._send(400, {"error": "需要 q 关键词，或 source / category / status 过滤条件"})
                return
            if sort not in SORTS:
                self._send(400, {"error": "不支持的 sort", "allowed": list(SORTS)})
                return
            if status and status not in STATUSES:
                self._send(400, {"error": "不支持的 status", "allowed": list(STATUSES)})
                return
            limit = _int_param(query, "limit", DEFAULT_LIMIT, 1, MAX_LIMIT)
            offset = _int_param(query, "offset", 0, 0, 100_000)
            catalog = Catalog(db_path)
            try:
                page = catalog.search_page(q, source, limit=limit, offset=offset,
                                           category=category, status=status, sort=sort)
                page.update({"query": q, "filters": {"source": source, "category": category,
                                                     "status": status, "sort": sort},
                             "total_indexed": catalog.count()})
                self._send(200, page)
            finally:
                catalog.close()

        def _resource(self, query: dict):
            ident = _param(query, "id") or _param(query, "url")
            if not ident:
                self._send(400, {"error": "需要 id 或 url 参数"})
                return
            catalog = Catalog(db_path)
            try:
                info = catalog.inspect(ident)
                self._send(200 if info.get("found") else 404, info)
            finally:
                catalog.close()

        def _stats(self):
            catalog = Catalog(db_path)
            try:
                self._send(200, catalog.stats())
            finally:
                catalog.close()

        def _sources(self):
            catalog = Catalog(db_path)
            try:
                rows = catalog.sources_overview()
                self._send(200, {"sources": rows, "total": len(rows)})
            finally:
                catalog.close()

    return Handler


def create_server(db_path=None, host: str = "127.0.0.1", port: int = 8765,
                  rate_limit: int = 120, rate_window: float = 60.0, quiet: bool = True) -> ThreadingHTTPServer:
    catalog = Catalog(db_path)
    catalog.close()
    limiter = RateLimiter(rate_limit, rate_window)
    handler = make_handler(catalog.path, limiter, quiet=quiet)
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    server.rate_limiter = limiter
    return server


def serve_http(db_path=None, host: str = "127.0.0.1", port: int = 8765,
               rate_limit: int = 120, quiet: bool = False) -> None:
    server = create_server(db_path, host, port, rate_limit, quiet=quiet)
    print(f"Resource Radar API 已启动: http://{host}:{server.server_address[1]}/api/stats", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
