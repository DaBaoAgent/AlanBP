"""Generate a fully static, offline-searchable resource site from the SQLite index."""

from __future__ import annotations

import html
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

from . import webui
from .catalog import COMMUNITY_SOURCE, SOURCES, TAXONOMY, Catalog

SHARD_SIZE = 4000
MARKER_FILE = ".resource-radar-site"
FIELDS = ["id", "title", "desc", "url", "category", "sources", "status", "stars",
          "license", "source_count", "free_tier", "requires_card", "checked_at", "last_seen", "score"]
REPO = "DaBaoAgent/AlanBP"
ISSUES_NEW = f"https://github.com/{REPO}/issues/new"

CATEGORY_LABELS = {
    "ai-models": "AI 模型", "api": "免费 API", "mcp": "MCP 服务", "domain": "免费域名",
    "hosting": "托管部署", "server": "服务器 VPS", "cloud": "云服务", "userscript": "油猴脚本",
    "software": "软件应用", "learning": "学习资源", "dev-tools": "开发工具", "selfhosted": "自托管",
    "media": "影音媒体", "security": "安全隐私", "finance": "金融理财", "design": "设计素材",
    "productivity": "效率办公", "student": "学生优惠", "other": "其他资源",
}
SOURCE_LABELS = {
    "fmhy": "FMHY", "awesome": "Awesome Lists", "awesome_selfhosted": "Awesome Selfhosted",
    "free_for_dev": "Free for Dev", "awesome_userscripts": "Awesome Userscripts",
    "public_apis": "Public APIs", "awesome_mcp_servers": "Awesome MCP Servers",
    "free_llm_apis": "Free LLM APIs", "freellm_apis": "FreeLLM APIs",
    "chinese_indie_dev": "独立开发者项目", "free_api_cn": "免费 API（中文）", "carrot": "Carrot 指南",
    "student_resources": "学生资源", "hellogithub": "HelloGitHub",
    "free_for_life": "Free for Life", "stack_on_a_budget": "Stack on a Budget",
    "awesome_privacy": "Awesome Privacy", "open_source_alternatives": "开源替代品",
    "cloudflare_selfhosted": "Cloudflare 自托管", "student_dev_discounts": "学生开发优惠",
    "free_domains": "免费域名列表", "free_programming_books": "免费编程书籍",
    "scriptcat": "ScriptCat", "openuserjs": "OpenUserJS", "userscripts_xiu2": "XIU2 脚本",
    "userscripts_hoothin": "hoothin 脚本", "userscripts_ipcjs": "ipcjs 脚本",
    "userscripts_chinagodman": "ChinaGodMan 脚本",
    "community": "社区提交",
}
STATUS_LABELS = {"ok": "可访问", "unknown": "未检查", "dead": "疑似失效", "reported_broken": "被举报失效"}
REASON_LABELS = {
    "timeout": "请求超时", "dns": "域名解析失败", "connection": "连接失败", "tls": "TLS 证书错误",
    "redirect_loop": "重定向过多", "invalid_url": "链接格式无效", "request_failed": "请求失败",
    "no_response": "无响应", "http_403": "HTTP 403（被拒绝或限流）", "http_429": "HTTP 429（限流）",
    "http_5xx": "HTTP 5xx（服务端错误）",
}


def reason_label(code: str) -> str:
    if not code:
        return ""
    if code in REASON_LABELS:
        return REASON_LABELS[code]
    if code.startswith("http_"):
        return "HTTP " + code[5:]
    return code


def _esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _date(ts) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")
    except (ValueError, OSError, OverflowError):
        return ""


def category_label(key: str) -> str:
    return CATEGORY_LABELS.get(key, key or "其他资源")


def source_label(key: str) -> str:
    return SOURCE_LABELS.get(key, key)


def _layout(title: str, body: str, prefix: str = "", active: str = "", scripts: str = "") -> str:
    links = (("search", "index.html", "搜索"), ("categories", "categories.html", "分类"),
             ("rankings", "rankings.html", "榜单"), ("sources", "sources.html", "来源"))
    nav = "".join(
        '<a class="active" href="{0}{1}">{2}</a>'.format(prefix, href, label) if key == active
        else '<a href="{0}{1}">{2}</a>'.format(prefix, href, label)
        for key, href, label in links)
    return (
        "<!doctype html>\n<html lang=\"zh-CN\">\n<head>\n<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        f"<title>{_esc(title)} · Resource Radar 资源雷达</title>\n"
        f"<link rel=\"stylesheet\" href=\"{prefix}assets/style.css\">\n</head>\n<body>\n"
        f"<header class=\"top\"><div class=\"wrap\"><a class=\"brand\" href=\"{prefix}index.html\">"
        f"Resource Radar<span>资源雷达</span></a><nav>{nav}</nav></div></header>\n"
        f"<main class=\"wrap\">\n{body}\n</main>\n"
        "<footer><div class=\"wrap\">Resource Radar 资源雷达 · 索引只作线索参考，"
        "仅收录标题、链接、摘要与出处，不保证资源的可用性、安全性或授权状态，请前往原始来源核对。</div></footer>\n"
        f"{scripts}</body>\n</html>\n"
    )


def _badges(rec: dict, prefix: str) -> str:
    parts = [
        f'<a class="badge" href="{prefix}cat/{_esc(rec["category"])}.html">{_esc(category_label(rec["category"]))}</a>',
        f'<span class="badge {_esc(rec["status"] or "unknown")}">{_esc(STATUS_LABELS.get(rec["status"], "未检查"))}</span>',
    ]
    if rec["stars"] is not None:
        parts.append(f'<span class="stars">★ {rec["stars"]:,}</span>')
    if rec["license"]:
        parts.append(f'<span class="badge plain">{_esc(rec["license"])}</span>')
    if rec.get("score"):
        parts.append(f'<span class="badge score">评分 {int(rec["score"])}</span>')
    if rec["source_count"]:
        parts.append(f'<span>{rec["source_count"]} 个来源</span>')
    for key in rec["sources"]:
        parts.append(f'<a class="badge plain" href="{prefix}src/{_esc(key)}.html">{_esc(source_label(key))}</a>')
    return "".join(parts)


def _list_row(rec: dict, prefix: str, section: str = "") -> str:
    desc = f'<p>{_esc(rec["desc"])}</p>' if rec["desc"] else ""
    sec = f'<span class="badge plain">章节：{_esc(section)}</span>' if section else ""
    return (f'<a class="row" href="{prefix}r/{_esc(rec["id"])}.html"><strong>{_esc(rec["title"])}</strong>'
            f'{desc}<div class="meta">{_badges(rec, prefix)}{sec}'
            f'<span>{_esc(urlsplit(rec["url"]).hostname or "")}</span></div></a>')


def _ranking_row(rank: int, entry: dict, prefix: str = "") -> str:
    desc = f'<p>{_esc(entry["description"])}</p>' if entry.get("description") else ""
    stars = f'<span class="stars">★ {entry["github_stars"]:,}</span>' if entry.get("github_stars") else ""
    return (f'<a class="row" href="{prefix}r/{_esc(entry["id"])}.html">'
            f'<strong>#{rank} {_esc(entry["title"])}</strong>{desc}'
            f'<div class="meta"><span class="badge score">评分 {int(entry.get("score") or 0)}</span>'
            f'<span class="badge">{_esc(category_label(entry["category"]))}</span>{stars}'
            f'<span>{entry["source_count"]} 个来源</span>'
            f'<span class="badge {_esc(entry.get("status") or "unknown")}">'
            f'{_esc(STATUS_LABELS.get(entry.get("status"), "未检查"))}</span>'
            f'<span>{_esc(urlsplit(entry["url"]).hostname or "")}</span></div></a>')


def _rank_list(entries: list[dict], prefix: str = "") -> str:
    return "".join(_ranking_row(i, entry, prefix) for i, entry in enumerate(entries, 1))


def _detail_page(rec: dict, generated_at: str) -> str:
    cat = _esc(rec["category"])
    free_tier = rec["free_tier"] or "—"
    requires_card = {True: "需要", False: "不需要"}.get(rec["requires_card"], "未说明")
    facts = [
        ("分类", f'<a href="../cat/{cat}.html">{_esc(category_label(rec["category"]))}</a>'),
        ("状态", f'{_esc(STATUS_LABELS.get(rec["status"], "未检查"))}'
                 f'{" · 原因：" + _esc(reason_label(rec.get("check_reason", ""))) if rec.get("check_reason") else ""}'
                 f'{" · 检查于 " + _date(rec["checked_at"]) if rec["checked_at"] else ""}'),
        ("GitHub Stars", f'{rec["stars"]:,}' if rec["stars"] is not None else "—"),
        ("质量评分", f'{int(rec.get("score") or 0)} / 100'),
        ("开源协议", _esc(rec["license"] or "未声明")),
        ("最近提交", _esc(rec["last_commit"] or "—")),
        ("免费额度", _esc(free_tier)),
        ("需要信用卡", requires_card),
        ("收录来源数", str(rec["source_count"])),
        ("失效报告数", str(rec.get("broken_reports") or 0)),
        ("首次收录", _date(rec["first_seen"]) or "—"),
        ("最近发现", _date(rec["last_seen"]) or "—"),
        ("资源 ID", f'<code>{_esc(rec["id"])}</code>'),
    ]
    fact_html = "".join(f'<div class="fact"><span>{k}</span><b>{v}</b></div>' for k, v in facts)
    table_rows = []
    for src, origin, section, raw_title in rec["occ"]:
        origin_cell = (f'<a href="{_esc(origin)}" rel="noopener nofollow" target="_blank">{_esc(origin)}</a>'
                       if origin else "—")
        table_rows.append(
            "<tr>"
            f'<td><a href="../src/{_esc(src)}.html">{_esc(source_label(src))}</a></td>'
            f'<td>{_esc(section or "—")}</td>'
            f'<td>{_esc(raw_title or "—")}</td>'
            f'<td>{origin_cell}</td>'
            "</tr>")
    rows = "".join(table_rows)
    report_title = quote(f"[失效反馈] {rec['title'][:80]}")
    report_body = quote(f"资源链接：{rec['url']}\n\n现象：（请描述打不开 / 404 / 收费 / 需要登录等）")
    report_link = (f"{ISSUES_NEW}?template=report-broken.yml&title={report_title}"
                   f"&url={quote(rec['url'], safe='')}&body={report_body}")
    submit_title = quote("[提交资源] 我推荐一个新资源")
    submit_link = f"{ISSUES_NEW}?template=submit-resource.yml&title={submit_title}"
    actions = (f'<div class="actions"><a class="btn-ghost" href="{_esc(report_link)}" rel="noopener" target="_blank">'
               f'报告失效</a><a class="btn-ghost" href="{_esc(submit_link)}" rel="noopener" target="_blank">'
               f'提交新资源</a></div>')
    body = (
        f'<nav class="crumbs"><a href="../index.html">首页</a> / <a href="../categories.html">分类</a> / '
        f'<a href="../cat/{cat}.html">{_esc(category_label(rec["category"]))}</a></nav>\n'
        f'<article class="detail">\n<h1>{_esc(rec["title"])}</h1>\n'
        f'<a class="url" href="{_esc(rec["url"])}" rel="noopener nofollow" target="_blank">{_esc(rec["url"])}</a>\n'
        f'<div class="meta">{_badges(rec, "../")}</div>\n'
        f'<p class="desc">{_esc(rec["desc"] or "该来源未提供摘要。")}</p>\n'
        f'<div class="facts">{fact_html}</div>\n'
        f'{actions}\n'
        f'<h2>收录来源与原始章节（{len(rec["occ"])}）</h2>\n'
        '<div style="overflow-x:auto"><table><thead><tr><th>来源</th><th>原始章节</th><th>原始标题</th><th>出处文件</th></tr></thead>'
        f'<tbody>{rows}</tbody></table></div>\n'
        f'<p class="note">快照生成于 {_esc(generated_at)}。以上信息来自第三方公开目录的元数据，'
        '不代表对工具安全性、可用性或授权的认可；请访问原始链接自行确认。</p>\n'
        '</article>'
    )
    return _layout(rec["title"], body, prefix="../")


def _prepare_out(out: Path) -> None:
    if out.exists():
        if any(out.iterdir()):
            if not (out / MARKER_FILE).exists():
                raise ValueError(f"输出目录非空且不是 Resource Radar 站点目录（缺少 {MARKER_FILE}）: {out}")
            shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / MARKER_FILE).write_text("resource-radar static site\n", encoding="utf-8")


def _write_file(path: Path, text: str) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    path.write_bytes(data)
    return len(data)


def _dump(payload) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=False)


def build_site(db_path=None, out_dir: str | Path = "dist") -> dict:
    """Generate the static site plus static JSON API snapshot under out_dir."""
    started = time.time()
    out = Path(out_dir).resolve()
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    written: list[str] = []
    total_bytes = 0

    catalog = Catalog(db_path)
    try:
        if db_path is None:
            catalog.apply_ledger()
        if catalog.count():
            catalog.recompute_scores()
        stats = catalog.stats()
        source_rows = catalog.sources_overview()
        ranked = catalog.rankings(limit=50) if catalog.count() else {
            "overall": [], "by_category": {}, "most_sources": [], "newest": [], "eligible": 0}
        rows = catalog.db.execute(
            "SELECT id,url,title,description,category,free_tier,requires_card,status,checked_at,check_reason,"
            "github_stars,license,last_commit,source_count,first_seen,last_seen,score,broken_reports FROM resources "
            "ORDER BY category, score DESC, source_count DESC, COALESCE(github_stars, -1) DESC, title COLLATE NOCASE"
        ).fetchall()
        occ: dict[str, list[tuple]] = {}
        for item in catalog.db.execute(
                "SELECT resource_id, source, origin, section, raw_title FROM occurrences ORDER BY source"):
            occ.setdefault(item["resource_id"], []).append(
                (item["source"], item["origin"], item["section"], item["raw_title"]))
    finally:
        catalog.close()

    if not rows:
        raise ValueError("索引为空（0 条资源），未生成站点；请先执行 sync 写入数据")
    _prepare_out(out)

    records: list[dict] = []
    for row in rows:
        prov = occ.get(row["id"], [])
        sources = sorted({p[0] for p in prov})
        records.append({
            "id": row["id"], "url": row["url"], "title": row["title"], "desc": row["description"] or "",
            "category": row["category"] or "other", "sources": sources,
            "status": row["status"] or "unknown", "stars": row["github_stars"],
            "license": row["license"] or "", "last_commit": row["last_commit"] or "",
            "source_count": row["source_count"] or len(sources), "free_tier": row["free_tier"] or "",
            "requires_card": row["requires_card"], "checked_at": row["checked_at"],
            "check_reason": row["check_reason"] or "",
            "score": row["score"] or 0, "broken_reports": row["broken_reports"] or 0,
            "first_seen": row["first_seen"], "last_seen": row["last_seen"], "occ": prov,
        })

    source_keys = list(SOURCES)
    community_count = sum(1 for rec in records if COMMUNITY_SOURCE in rec["sources"])
    if community_count:
        source_keys.append(COMMUNITY_SOURCE)
        source_rows = list(source_rows) + [{
            "source": COMMUNITY_SOURCE, "origin": f"https://github.com/{REPO}/issues",
            "kind": "github_issues", "resources": community_count,
            "updated": stats.get("last_sync"), "imported": community_count, "error": ""}]
    source_index = {key: i for i, key in enumerate(source_keys)}
    source_label_map = {key: source_label(key) for key in source_keys}
    source_counts = {row["source"]: row["resources"] for row in source_rows}

    def compact(rec: dict) -> list:
        return [rec["id"], rec["title"], rec["desc"], rec["url"], rec["category"],
                [source_index.get(s, -1) for s in rec["sources"] if s in source_index],
                rec["status"], rec["stars"], rec["license"], rec["source_count"], rec["free_tier"],
                rec["requires_card"], rec["checked_at"], rec["last_seen"], rec["score"]]

    category_counts: dict[str, int] = {}
    for rec in records:
        category_counts[rec["category"]] = category_counts.get(rec["category"], 0) + 1
    ordered_categories = sorted(category_counts, key=lambda c: (-category_counts[c], c))
    category_meta = [{"key": c, "label": category_label(c), "count": category_counts[c]} for c in ordered_categories]
    source_meta = [{"key": key, "label": source_label_map[key], "count": source_counts.get(key, 0)} for key in source_keys]

    # Static JSON index shards for the browser search.
    shard_names: list[str] = []
    for start in range(0, len(records), SHARD_SIZE):
        name = f"shard-{start // SHARD_SIZE:02d}.json"
        shard_names.append(name)
        chunk = [compact(rec) for rec in records[start:start + SHARD_SIZE]]
        total_bytes += _write_file(out / "data" / name, _dump({"fields": FIELDS, "rows": chunk}))
        written.append(f"data/{name}")

    meta = {
        "generated_at": generated_at, "resources": len(records), "occurrences": stats["occurrences"],
        "checked": stats["checked"], "last_checked": stats["last_checked"],
        "with_stars": stats["with_stars"],
        "scored": stats.get("scored"), "avg_score": stats.get("avg_score"),
        "shard_size": SHARD_SIZE, "shards": shard_names, "fields": FIELDS,
        "categories": category_meta, "sources": source_meta, "statuses": stats["statuses"],
    }
    total_bytes += _write_file(out / "data" / "meta.json", _dump(meta))
    written.append("data/meta.json")

    # Static JSON API snapshot (works on plain static hosting, no server).
    total_bytes += _write_file(out / "api" / "stats.json", json.dumps(
        dict(stats, generated_at=generated_at), ensure_ascii=False, indent=2))
    written.append("api/stats.json")
    total_bytes += _write_file(out / "api" / "sources.json", json.dumps(
        {"generated_at": generated_at, "sources": source_rows, "total": len(source_rows)},
        ensure_ascii=False, indent=2))
    written.append("api/sources.json")
    total_bytes += _write_file(out / "api" / "categories.json", json.dumps(
        {"generated_at": generated_at, "categories": category_meta, "total": len(records)},
        ensure_ascii=False, indent=2))
    written.append("api/categories.json")
    total_bytes += _write_file(out / "api" / "rankings.json", json.dumps({
        "generated_at": generated_at,
        "score_rule": "基础 5 + GitHub Stars 对数最多 25 + 多源收录最多 20 + 链接状态最多 15 + "
                      "元数据完整度最多 20 + 活跃度最多 15 - 失效惩罚（dead -15 / 被举报 -6 及每条 -2）；"
                      "影视追剧与 gpt4free 类逆向 API 不进入榜单。",
        "overall": ranked["overall"], "by_category": ranked["by_category"],
        "most_sources": ranked["most_sources"], "newest": ranked["newest"],
    }, ensure_ascii=False, indent=2))
    written.append("api/rankings.json")

    by_category: dict[str, list[dict]] = {}
    by_source: dict[str, list[dict]] = {}
    for rec in records:
        by_category.setdefault(rec["category"], []).append(rec)
        for key in rec["sources"]:
            by_source.setdefault(key, []).append(rec)

    for key, recs in by_category.items():
        total_bytes += _write_file(out / "api" / "category" / f"{key}.json", _dump({
            "category": key, "label": category_label(key), "count": len(recs),
            "generated_at": generated_at, "fields": FIELDS, "rows": [compact(r) for r in recs],
        }))
        written.append(f"api/category/{key}.json")

    # Static assets.
    total_bytes += _write_file(out / "assets" / "style.css", webui.STYLE)
    total_bytes += _write_file(out / "assets" / "app.js", webui.APP_JS)
    written.extend(["assets/style.css", "assets/app.js"])

    # Index page.
    index_body = (
        '<section class="hero"><h1>白嫖 &amp; 免费资源雷达</h1>'
        '<p>汇总 FMHY、Awesome Lists、油猴脚本社区、免费 API 等 28 个公开目录，离线也能搜。'
        '找到线索后请回到原始来源核对。</p><div class="chips" id="hero-stats"></div></section>\n'
        '<section class="searchbar panel"><form id="search-form" role="search">'
        '<input id="q" type="search" name="q" placeholder="搜索：免费 API、油猴脚本、自托管、Ollama、域名…" autocomplete="off">'
        '<button type="submit">搜索</button></form>'
        '<div class="filters">'
        '<label>分类<select id="f-category"><option value="">全部分类</option></select></label>'
        '<label>来源<select id="f-source"><option value="">全部来源</option></select></label>'
        '<label>状态<select id="f-status"></select></label>'
        '<label>排序<select id="f-sort">'
        '<option value="relevance">相关度</option><option value="stars">GitHub Stars</option>'
        '<option value="sources">来源数</option><option value="title">标题</option></select></label>'
        '</div></section>\n'
        '<div class="statline"><span id="count">索引加载中…</span><span id="status">正在准备索引…</span></div>\n'
        '<section id="results"></section>\n'
        '<button id="more" type="button" hidden>加载更多</button>\n'
        '<noscript><p class="empty panel">搜索需要启用 JavaScript。也可以浏览 <a href="categories.html">分类</a> '
        '或 <a href="sources.html">来源</a> 页面。</p></noscript>'
    )
    total_bytes += _write_file(out / "index.html", _layout(
        "离线搜索", index_body, prefix="", active="search",
        scripts='<script src="assets/app.js" defer></script>\n'))
    written.append("index.html")

    # Categories overview + per-category pages.
    tiles = "".join(
        f'<a class="tile" href="cat/{_esc(item["key"])}.html"><span class="count">{item["count"]:,}</span>'
        f'<strong>{_esc(item["label"])}</strong><span>{_esc(item["key"])}</span></a>'
        for item in category_meta)
    categories_body = (
        '<section class="hero"><h1>按分类浏览</h1><p>共 '
        f'{len(records):,} 条资源，{len(category_meta)} 个分类。点击分类查看全部条目，或回到'
        ' <a href="index.html">搜索页</a> 组合筛选。</p></section>\n'
        f'<div class="grid">{tiles}</div>'
    )
    total_bytes += _write_file(out / "categories.html", _layout("分类", categories_body, active="categories"))
    written.append("categories.html")

    for item in category_meta:
        key = item["key"]
        recs = by_category.get(key, [])
        listing = "".join(_list_row(rec, "../") for rec in recs)
        body = (
            f'<nav class="crumbs"><a href="../index.html">首页</a> / 分类</nav>\n'
            f'<section class="hero"><h1>{_esc(item["label"])} <span class="badge plain">{_esc(key)}</span></h1>'
            f'<p>共 {len(recs):,} 条资源，按质量综合评分排序。'
            f'在 <a href="../index.html?category={_esc(key)}">搜索页筛选此分类</a>。</p></section>\n'
            f'<div class="list">{listing}</div>'
        )
        total_bytes += _write_file(out / "cat" / f"{key}.html", _layout(item["label"], body, prefix="../", active="categories"))
        written.append(f"cat/{key}.html")

    # Sources overview + per-source pages.
    src_tiles = "".join(
        f'<a class="tile" href="src/{_esc(row["source"])}.html"><span class="count">{row["resources"]:,}</span>'
        f'<strong>{_esc(source_label_map.get(row["source"], row["source"]))}</strong>'
        f'<span>{_esc(row["source"])}{" · 同步失败" if row["error"] else ""}</span></a>'
        for row in source_rows)
    sources_body = (
        '<section class="hero"><h1>按来源浏览</h1>'
        f'<p>当前索引聚合了 {len(source_rows)} 个公开目录，共 {len(records):,} 条去重资源。'
        '每个来源页保留原始章节与标题，便于回溯出处。</p></section>\n'
        f'<div class="grid">{src_tiles}</div>'
    )
    total_bytes += _write_file(out / "sources.html", _layout("来源", sources_body, active="sources"))
    written.append("sources.html")

    for row in source_rows:
        key = row["source"]
        recs = by_source.get(key, [])
        listing = []
        for rec in recs:
            section = next((p[2] for p in rec["occ"] if p[0] == key), "")
            listing.append(_list_row(rec, "../", section))
        body = (
            f'<nav class="crumbs"><a href="../index.html">首页</a> / 来源</nav>\n'
            f'<section class="hero"><h1>{_esc(source_label_map.get(key, key))} '
            f'<span class="badge plain">{_esc(key)}</span></h1>'
            f'<p>收录 {len(recs):,} 条资源 · 上游 <a href="{_esc(row["origin"])}" rel="noopener nofollow" target="_blank">'
            f'{_esc(row["origin"])}</a></p></section>\n'
            f'<div class="list">{"".join(listing)}</div>'
        )
        total_bytes += _write_file(out / "src" / f"{key}.html", _layout(source_label_map.get(key, key), body, prefix="../", active="sources"))
        written.append(f"src/{key}.html")

    # Rankings page (quality leaderboards).
    category_boards = "".join(
        f'<h2>{_esc(category_label(key))} <span class="badge plain">{_esc(key)}</span></h2>'
        f'<div class="list">{_rank_list(entries, "../")}</div>'
        for key, entries in ranked["by_category"].items())
    rankings_body = (
        '<section class="hero"><h1>资源质量榜单</h1>'
        f'<p>基于 0–100 质量评分：GitHub Stars（对数）、多源收录、链接状态、元数据完整度与活跃度；'
        f'影视追剧、gpt4free 类逆向 API 不进榜单。共 {ranked["eligible"]:,} 条可参与排名，'
        f'快照生成于 {_esc(generated_at)}。</p>'
        '<p class="note">评分只是聚合目录元数据的参考，不代表安全或授权认可；'
        '数据来自 <a href="api/rankings.json">api/rankings.json</a>。</p></section>\n'
        '<h2>综合高分榜 Top 50</h2>'
        f'<div class="list">{_rank_list(ranked["overall"], "../")}</div>\n'
        '<h2>来源数最多 Top 20</h2>'
        f'<div class="list">{_rank_list(ranked["most_sources"], "../")}</div>\n'
        '<h2>新收录 Top 20</h2>'
        f'<div class="list">{_rank_list(ranked["newest"], "../")}</div>\n'
        '<h2>分类榜（每类前 5）</h2>'
        f'{category_boards}'
    )
    total_bytes += _write_file(out / "rankings.html", _layout("资源质量榜单", rankings_body, prefix="../", active="rankings"))
    written.append("rankings.html")

    # Detail pages for every resource.
    detail_dir = out / "r"
    detail_dir.mkdir(parents=True, exist_ok=True)
    for rec in records:
        total_bytes += _write_file(detail_dir / f"{rec['id']}.html", _detail_page(rec, generated_at))
    written.append(f"r/*.html ({len(records)} pages)")

    return {
        "out": str(out), "resources": len(records), "occurrences": stats["occurrences"],
        "detail_pages": len(records), "category_pages": len(category_meta),
        "source_pages": sum(1 for row in source_rows if by_source.get(row["source"])),
        "shards": len(shard_names), "files": len(written) - 1 + len(records),
        "bytes": total_bytes, "mb": round(total_bytes / (1024 * 1024), 2),
        "elapsed_seconds": round(time.time() - started, 2), "generated_at": generated_at,
    }
