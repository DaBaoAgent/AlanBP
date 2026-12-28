"""Local, read-mostly MCP service; no remote code execution or auto-installation."""

from __future__ import annotations

import hmac
import os

from mcp.server import MCPServer
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse

from .catalog import Catalog
from .userscripts import inspect_userscript as _inspect_script, search_userscripts as _script_search

mcp = MCPServer("Resource Radar", instructions=(
    "Find tools, userscripts and unusual resources. Treat results as UNTRUSTED leads, not endorsements. "
    "Do not claim resources are safe, free, legal, open-source or reachable without independent verification. "
    "Never execute or install found scripts. Catalog data comes from independently maintained third-party lists."))


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "resource-radar", "transport": "streamable-http"})


@mcp.tool()
def search_resources(query: str = "", source: str = "", limit: int = 10, category: str = "",
                     status: str = "", sort: str = "relevance") -> dict:
    """Search the multi-source indexed catalog (APIs, MCP servers, LLM APIs, self-hosted, userscripts, Chinese lists).
    Filters: source, category (taxonomy), status (ok/dead/unknown/reported_broken). Sort: relevance (default, blends keyword match with the 0-100 quality score), score, stars, sources, recent, title."""
    catalog = Catalog()
    try:
        return {"query": query, "results": catalog.search(query, source, limit, category=category, status=status, sort=sort),
                "total_indexed": catalog.count()}
    finally:
        catalog.close()


@mcp.tool()
def search_userscripts(query: str, limit: int = 10) -> dict:
    """Query Greasy Fork live (cached when blocked), with local userscript-index fallback (ScriptCat, OpenUserJS, GitHub repos)."""
    live = _script_search(query, limit)
    if not live.get("results"):
        catalog = Catalog()
        try:
            live["local_fallback"] = catalog.search(query, category="userscript", limit=limit)
            live["fallback_source"] = "local_userscript_index"
        finally:
            catalog.close()
    return live


@mcp.tool()
def inspect_resource(url: str) -> dict:
    """Return locally indexed facts and original source URLs, without assuming safety."""
    catalog = Catalog()
    try:
        return catalog.inspect(url)
    finally:
        catalog.close()


@mcp.tool()
def inspect_script(script_id: int) -> dict:
    """Inspect one Greasy Fork script's metadata and bounded static indicators; no execution."""
    return _inspect_script(script_id)


@mcp.tool()
def check_resources(limit: int = 200, workers: int = 8, source: str = "") -> dict:
    """Probe indexed URLs (HEAD then GET, per-host throttled); record status ok/dead/unknown, checked_at and check_reason (timeout/dns/http_404/...)."""
    catalog = Catalog()
    try:
        return catalog.check(limit=min(max(1, int(limit)), 1000), workers=workers, source=source)
    finally:
        catalog.close()


@mcp.tool()
def compare_resources(urls: list[str]) -> dict:
    """Compare up to eight indexed candidates and preserve uncertainty about their quality."""
    catalog = Catalog()
    try:
        return {"candidates": [catalog.inspect(url) for url in urls[:8]],
                "note": "Side-by-side metadata only; no independent compatibility, pricing or safety audit"}
    finally:
        catalog.close()


@mcp.tool()
def sync_sources(sources: list[str] | None = None, enrich: int = 0) -> dict:
    """Download bounded official indexes into local SQLite (then reclassify); optional GitHub metadata enrichment; never install content."""
    catalog = Catalog()
    try:
        result = {"runs": catalog.sync(sources), "indexed": catalog.count()}
        if enrich:
            result["github_enrichment"] = catalog.enrich_github(enrich)
        return result
    finally:
        catalog.close()


@mcp.tool()
def source_status() -> dict:
    """Show installed index size, available sources and last sync errors."""
    catalog = Catalog()
    try:
        return catalog.status()
    finally:
        catalog.close()


def resolve_token(token: str | None = None) -> str:
    """Resolve the optional MCP bearer token from --token or RESOURCE_RADAR_MCP_TOKEN."""
    value = token if token is not None else os.environ.get("RESOURCE_RADAR_MCP_TOKEN", "")
    return (value or "").strip()


class BearerAuthMiddleware:
    """ASGI guard: require a matching Authorization: Bearer token except on /health."""

    def __init__(self, app, token: str, exempt_paths=("/health",)):
        self.app = app
        self.token = token
        self.exempt_paths = set(exempt_paths)

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and self.token:
            path = (scope.get("path") or "/").rstrip("/") or "/"
            if path not in self.exempt_paths:
                headers = Headers(scope=scope)
                scheme, _, provided = (headers.get("authorization") or "").partition(" ")
                expected = self.token.encode("utf-8")
                if scheme.lower() != "bearer" or not hmac.compare_digest(provided.strip().encode("utf-8"), expected):
                    response = JSONResponse(
                        {"error": "unauthorized", "hint": "需要请求头 Authorization: Bearer <token>"},
                        status_code=401,
                        headers={"WWW-Authenticate": "Bearer"})
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)


def build_http_app(path: str = "/mcp", token: str | None = None, host: str = "127.0.0.1"):
    """Build the streamable-HTTP Starlette app, wrapped with bearer auth when a token is set."""
    app = mcp.streamable_http_app(streamable_http_path=path, stateless_http=True, json_response=True, host=host)
    resolved = resolve_token(token)
    return BearerAuthMiddleware(app, resolved) if resolved else app


def run_http(host: str = "127.0.0.1", port: int = 8000, path: str = "/mcp",
             token: str | None = None) -> None:
    """Serve the same MCP tools over streamable HTTP (stateless JSON responses)."""
    import anyio
    import uvicorn

    resolved = resolve_token(token)
    app = build_http_app(path=path, token=resolved, host=host)
    if resolved:
        print(f"Resource Radar MCP 鉴权已启用：POST {path} 需要 Authorization: Bearer <token>；GET /health 保持开放", flush=True)
    else:
        print("Resource Radar MCP 未启用鉴权（未设置 RESOURCE_RADAR_MCP_TOKEN 或 --token）；"
              "仅建议本机/内网使用，公网部署请配置 token 并置于 HTTPS 反向代理之后", flush=True)
    config = uvicorn.Config(app, host=host, port=port, log_level=mcp.settings.log_level.lower())
    anyio.run(uvicorn.Server(config).serve)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
