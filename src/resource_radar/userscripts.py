"""Greasy Fork read-only API; gracefully report upstream bot protections."""

from __future__ import annotations

import re
import time
from urllib.parse import urlsplit

import requests

from .catalog import USER_AGENT, Catalog

API = "https://greasyfork.org/en/scripts.json"
CACHE_PREFIX = "greasyfork:"


def _cache_key(query: str) -> str:
    return CACHE_PREFIX + query.lower()


def _cached_result(query: str, limit: int, reason: str, browse: str = "") -> dict:
    """Serve the last successful live result when Greasy Fork blocks or fails."""
    try:
        catalog = Catalog()
    except Exception:
        catalog = None
    cached = None
    if catalog is not None:
        try:
            cached = catalog.cache_get(_cache_key(query))
        finally:
            catalog.close()
    result = {"results": [], "source": "greasyfork", "error": reason, "accessed_live": False}
    if browse:
        result["browse"] = browse
    if cached and isinstance(cached.get("payload"), list):
        age = max(0, int(time.time()) - int(cached.get("cached_at") or 0))
        result["results"] = cached["payload"][:limit]
        result["cached"] = True
        result["cache_age_seconds"] = age
        result["degraded"] = f"Greasy Fork 实时接口不可用（{reason}）；以下为 {age} 秒前缓存的本地结果"
        result.pop("error", None)
    elif not reason:
        result["error"] = "No live result and no local cache available"
    return result


def _store_cache(query: str, results: list) -> None:
    try:
        catalog = Catalog()
    except Exception:
        return
    try:
        catalog.cache_put(_cache_key(query), results)
    finally:
        catalog.close()


def search_userscripts(query: str, limit: int = 10) -> dict:
    query = query.strip()[:120]
    if not query:
        return {"results": [], "error": "Query required"}
    limit = min(max(1, int(limit)), 30)
    browse = "https://greasyfork.org/en/scripts?q=" + requests.utils.quote(query)
    try:
        response = requests.get(API, params={"q": query}, timeout=15,
                                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                                allow_redirects=False)
        if response.status_code in (401, 403, 429, 503):
            return _cached_result(query, limit, f"Upstream denied access (HTTP {response.status_code}); no bypass attempted", browse)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            return _cached_result(query, limit, "Unexpected API response", browse)
        results = []
        for x in payload[:30]:
            if not isinstance(x, dict):
                continue
            url = x.get("url", "")
            if urlsplit(url).hostname not in {"greasyfork.org", "www.greasyfork.org"}:
                continue
            results.append({"id": x.get("id"), "name": x.get("name"), "url": url,
                            "description": x.get("description"), "code_url": x.get("code_url"),
                            "daily_installs": x.get("daily_installs"), "total_installs": x.get("total_installs"),
                            "updated_at": x.get("code_updated_at") or x.get("created_at"),
                            "source": "greasyfork", "verified_safe": None})
        _store_cache(query, results)
        return {"results": results[:limit], "source": "greasyfork", "accessed_live": True}
    except (requests.RequestException, ValueError) as exc:
        return _cached_result(query, limit, f"{type(exc).__name__}: {str(exc)[:150]}", browse)


def inspect_userscript(script_id: int) -> dict:
    """Read metadata and optionally the first bounded segment of source. Never execute JS."""
    if not 1 <= int(script_id) <= 99_999_999:
        return {"error": "Invalid script ID"}
    url = f"https://greasyfork.org/en/scripts/{int(script_id)}.json"
    try:
        r = requests.get(url, timeout=15, headers={"User-Agent": USER_AGENT}, allow_redirects=False)
        if r.status_code in (401,403,429,503):
            return {"id": int(script_id), "error": f"Greasy Fork blocked metadata access (HTTP {r.status_code})"}
        r.raise_for_status()
        info = r.json()
        if not isinstance(info,dict):
            return {"error": "Unexpected API metadata response"}
        result = {"id":int(script_id), "name":info.get("name"), "url":info.get("url"),
                  "description":info.get("description"), "code_url":info.get("code_url"),
                  "verified_safe": None, "code_executed": False}
        code_url = info.get("code_url") or ""
        if urlsplit(code_url).hostname not in {"greasyfork.org", "www.greasyfork.org"}:
            result["code_note"] = "Source URL unavailable or outside Greasy Fork"
            return result
        code = requests.get(code_url, timeout=15, headers={"User-Agent": USER_AGENT}, allow_redirects=False)
        if code.status_code != 200 or len(code.content) > 300_000:
            result["code_note"] = f"Source not inspected (HTTP {code.status_code} or size limit)"
            return result
        js = code.text
        grants = re.findall(r"^\s*//\s*@grant\s+(\S+)", js, re.M)
        matches = re.findall(r"^\s*//\s*@(?:match|include)\s+(\S+)", js, re.M)
        requires = re.findall(r"^\s*//\s*@require\s+(\S+)", js, re.M)
        result["static_review"] = {"grants":grants[:100], "page_patterns":matches[:100],
                                   "remote_dependencies":requires[:30],
                                   "uses_eval":bool(re.search(r"\beval\s*\(", js)),
                                   "uses_cross_domain_api":bool(re.search(r"GM_xmlhttpRequest|GM\.xmlHttpRequest", js)),
                                   "limitations":"Heuristic static indicators only; NOT a safety certification"}
        return result
    except (requests.RequestException, ValueError) as exc:
        return {"id":int(script_id), "error": f"{type(exc).__name__}: {str(exc)[:150]}"}
