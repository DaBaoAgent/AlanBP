"""Pure source parsers and the unified category taxonomy; no network or database."""

from __future__ import annotations

import html
import io
import json
import re
import tarfile
from datetime import datetime, timezone
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit, urlunsplit

import yaml

LINK = re.compile(r"(?<!!)\[([^\]\n]{2,160})\]\((https?://[^\s)<>]+)(?:\s+\"[^\"]*\")?\)")
HTML_SUMMARY = re.compile(r'<summary[^>]*>\s*<a\s+href="(https?://[^"]+)">([^<]+)</a>(.*?)</summary>', re.I)
MARKUP = re.compile(r"[`*_~#>\[\]]")
TAGS = re.compile(r"<[^>]+>")
SKIP_HOSTS = {"localhost", "127.0.0.1", "::1"}
EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]+", flags=re.UNICODE)

TAXONOMY = (
    "ai-models", "api", "mcp", "domain", "hosting", "server", "cloud",
    "userscript", "software", "learning", "dev-tools", "selfhosted",
    "media", "security", "finance", "design", "productivity", "student", "other",
)

SOURCE_CATEGORY = {
    "awesome_userscripts": "userscript",
    "public_apis": "api",
    "awesome_mcp_servers": "mcp",
    "awesome_selfhosted": "selfhosted",
    "free_llm_apis": "ai-models",
    "freellm_apis": "ai-models",
    "chinese_indie_dev": "software",
    "free_api_cn": "api",
    "carrot": "ai-models",
    "student_resources": "student",
    "hellogithub": "software",
    "scriptcat": "userscript",
    "openuserjs": "userscript",
    "userscripts_xiu2": "userscript",
    "userscripts_hoothin": "userscript",
    "userscripts_ipcjs": "userscript",
    "userscripts_chinagodman": "userscript",
    "awesome_privacy": "security",
    "student_dev_discounts": "student",
    "free_domains": "domain",
    "free_programming_books": "learning",
}

CATEGORY_RULES = [
    (re.compile(r"domain|域名|\bdns\b", re.I), "domain"),
    (re.compile(r"\bvps\b|server|服务器|dedicated", re.I), "server"),
    (re.compile(r"hosting|host|paas|iaas|deploy|部署|托管", re.I), "hosting"),
    (re.compile(r"\bcloud\b|云服务|云平台|云服务器|\baws\b|\bazure\b|gcp", re.I), "cloud"),
    (re.compile(r"\bapi\b|\bapis\b|接口", re.I), "api"),
    (re.compile(r"userscript|油猴|脚本|tampermonkey|greasy|script", re.I), "userscript"),
    (re.compile(r"\bai\b|\bllm\b|models?|gpt|chatbot|machine learning|artificial intelligence|人工智能|大模型", re.I), "ai-models"),
    (re.compile(r"self[- ]?host|自托管|自建", re.I), "selfhosted"),
    (re.compile(r"\blearn|learning|course|book|books|tutorial|education|study|教程|学习|书籍|资料|教育", re.I), "learning"),
    (re.compile(r"finance|money|bank|stock|invest|payment|crypto|currency|金融|理财|货币", re.I), "finance"),
    (re.compile(r"security|privacy|\bvpn\b|password|安全|隐私", re.I), "security"),
    (re.compile(r"design|graphic|photo|image|icon|font|\bart\b|设计|图片|图像", re.I), "design"),
    (re.compile(r"media|video|audio|music|movie|stream|podcast|影视|音乐|视频|音频|影视", re.I), "media"),
    (re.compile(r"productivity|office|note|task|calendar|效率|办公|笔记|crm|erp|sales|marketing|human resources|customer|e-?commerce|project management|collaboration|communication|scheduling|booking|newsletter|email|analytics", re.I), "productivity"),
    (re.compile(r"\bdev\b|developer|programming|\bcode\b|\bgit\b|framework|library|tool|tools|editor|\bide\b|开发|编程|工具", re.I), "dev-tools"),
    (re.compile(r"software|\bapp\b|\bapps\b|windows|android|\bios\b|linux|\bmac\b|软件|应用", re.I), "software"),
]


# Keyword table applied (in order, first hit wins) to section + title + description
# for entries the regex rules above could not place. Keeps FMHY long-tail sections
# like "▷ Chess", "▷ Reading / 阅读" or "▷ Med School" out of "other".
CATEGORY_KEYWORDS = [
    ("media", (
        "game", "games", "gaming", "chess", "minecraft", "roblox", "pokemon", "emulator", "emulators",
        "rom", "roms", "arcade", "geoguessr", "tetris", "puzzle", "trivia", "rpg", "rts", "shooter",
        "moba", "steam", "itch.io", "visual novel", "sudoku", "wordle", "crossword", "tabletop",
        "multiplayer", "mods", "mod pack", "mod packs", "modded", "speedrun", "playstation", "xbox",
        "nintendo", "homebrew", "abandonware", "remakes", "decomp", "decomps", "fighting", "strategy",
        "incremental", "idle", "sport", "sports", "film", "films", "movie", "movies", "anime", "manga",
        "comic", "comics", "tv", "stream", "streaming", "radio", "podcast", "podcasts", "music", "audio",
        "soundtrack", "soundtracks", "video", "videos", "youtube", "torrent", "torrents", "subtitles",
        "concert", "concerts", "documentaries", "documentary", "magazine", "magazines", "newspaper",
        "newspapers", "news", "fanfiction", "sfx", "samples", "ambient", "relaxation", "cinema",
        "ripping", "dubbing", "lyrics", "dj", "twitch",
    )),
    ("learning", (
        "school", "education", "educational", "learn", "learning", "course", "courses", "tutorial",
        "tutorials", "book", "books", "reading", "literature", "light novel", "light novels", "academic",
        "papers", "paper", "science", "sciences", "math", "maths", "mathematics", "physics", "chemistry",
        "biology", "astronomy", "astrophysics", "spacecraft", "space", "rocketry", "aerospace",
        "engineering", "history", "historical", "language", "languages", "dictionary", "dictionaries",
        "thesaurus", "exam", "exams", "university", "med school", "medical", "philosophy", "research",
        "geography", "geology", "sociology", "psychology", "sign language", "sign languages", "english",
        "chinese", "japanese", "french", "korean", "turkish", "portuguese", "spanish", "translator",
        "translators", "constructed languages", "typing", "typing lessons", "world data", "datasets",
        "data science", "computer science", "algorithms", "poetry", "quotes", "mythology", "folklore",
        "religion", "manuals", "guides", "knowledge",
    )),
    ("design", (
        "design", "designs", "graphic", "drawing", "painting", "artist", "wallpaper", "wallpapers",
        "icon", "icons", "font", "fonts", "color", "colors", "palette", "palettes", "photo", "photos",
        "image", "images", "texture", "textures", "pattern", "patterns", "assets", "logo", "logos",
        "ui", "ux", "3d", "blender", "mockup", "mockups", "illustration", "vfx", "brushes",
    )),
    ("productivity", (
        "productivity", "office", "note", "notes", "task", "tasks", "calendar", "email", "mail",
        "temp mail", "job", "jobs", "career", "careers", "resume", "project management",
        "issue tracking", "forms", "chat", "forum", "forums", "discord", "telegram", "messenger",
        "messengers", "social", "maps", "map", "navigation", "travel", "transport", "flights",
        "weather", "climate", "recipe", "recipes", "food", "workout", "exercise", "health", "fitness",
        "mind mapping", "whiteboard", "remote desktop", "remote jobs", "hiring", "recruitment",
        "community", "events", "scheduling", "booking", "crm", "erp", "documents", "articles",
        "e-signatures", "startup", "business", "startups", "sms", "verification", "languages",
    )),
    ("security", (
        "security", "privacy", "vpn", "proxy", "proxies", "password", "passwords", "authentication",
        "authorization", "adblock", "adblocking", "tracker", "trackers", "tracking", "fingerprinting",
        "osint", "encryption", "encrypted", "tor", "darknet", "bypass", "drm", "cracking", "malware",
        "antivirus", "site info", "legitimacy", "removers",
    )),
    ("finance", (
        "finance", "financial", "money", "bank", "banking", "crypto", "cryptocurrency", "currency",
        "payment", "payments", "billing", "shopping", "coupon", "coupons", "deal", "deals", "discount",
        "discounts", "stock", "stocks", "invest", "investing", "economics", "trading", "tax", "taxes",
        "budget", "budgeting", "invoice", "invoicing", "free stuff", "freebies", "udemy coupons",
    )),
    ("ai-models", (
        "ai", "artificial intelligence", "machine learning", "llm", "llms", "gpt", "chatbot", "chatbots",
        "text to speech", "tts", "speech", "stable diffusion", "image generation", "prompt", "prompts",
        "neural", "deep learning", "voice removal", "separation",
    )),
    ("selfhosted", (
        "selfhosted", "self-hosted", "self hosted", "homelab", "docker", "kubernetes", "k8s",
        "container", "containers", "nas", "plex", "jellyfin", "nextcloud", "home server", "raspberry pi",
        "home assistant", "homelab",
    )),
    ("server", (
        "vps", "server", "servers", "dedicated", "ssh", "tunnel", "reverse proxy", "nginx", "caddy",
        "traefik",
    )),
    ("hosting", (
        "hosting", "host", "paas", "iaas", "deploy", "deployment", "vercel", "netlify", "pages",
        "static hosting", "website builders", "website builder", "baas", "serverless", "firebase",
        "supabase",
    )),
    ("cloud", (
        "cloud", "cloud storage", "object storage", "s3", "aws", "azure", "gcp", "google cloud",
        "file sync", "file backup", "file transfer", "p2p transfer", "file sharing", "upload",
        "managed data services", "online storage",
    )),
    ("domain", ("domain", "domains", "dns", "subdomain", "subdomains", "tld", "namecheap")),
    ("dev-tools", (
        "dev", "developer", "developers", "programming", "code", "coding", "framework", "frameworks",
        "library", "libraries", "git", "github", "gitlab", "database", "databases", "sql", "terminal",
        "shell", "cli", "web development", "front-end", "back-end", "testing", "monitoring",
        "observability", "analytics", "benchmarks", "benchmark", "reverse engineering", "launchers",
        "launcher", "customization", "tweaks", "window managers", "desktop", "linux", "unix", "bsd",
        "macos", "windows", "android", "ios", "apk", "apks", "extensions", "extension", "addons",
        "addon", "plugins", "plugin", "browser", "browsers", "startpages", "search engines",
        "custom search", "url shorteners", "url shortener", "file info", "metadata", "encoding",
        "processing", "harnesses", "ide", "editors", "root", "flash", "emulation", "virtual machines",
        "virtual machine", "system", "settings", "fixes", "web scraping", "crawling", "data structures",
        "html", "css", "javascript", "python", "react", "database", "artifact repos", "packages",
        "down site checkers", "down checker", "file managers", "file manager", "download managers",
        "download manager", "content removers", "screen recording", "interactive", "typing",
    )),
    ("software", (
        "software", "app", "apps", "application", "applications", "tool", "tools", "utility",
        "utilities", "freeware", "freeware sites", "open source", "open-source", "free w/ ads",
        "download", "downloads", "downloading", "download sites", "download games", "torrent clients",
        "torrent client", "indexes", "index", "aggregators", "aggregator", "useful sites",
        "curated recommendations", "special interest", "platforms",
        "pastebin", "pastebins", "discord", "telegram bots", "launchers",
    )),
    ("student", ("student", "students", "campus", "scholarship", "scholarships")),
    ("api", ("api", "apis", "interface", "graphql", "sdk")),
]


def _compile_keyword_table(table):
    compiled = []
    for category, words in table:
        parts = []
        for word in words:
            escaped = re.escape(word)
            if re.match(r"^[a-z0-9]", word):
                escaped = r"(?<![a-z0-9])" + escaped
            if re.search(r"[a-z0-9]$", word):
                escaped = escaped + r"(?![a-z0-9])"
            parts.append(escaped)
        compiled.append((re.compile("|".join(parts), re.I), category))
    return tuple(compiled)


CATEGORY_KEYWORD_PATTERNS = _compile_keyword_table(CATEGORY_KEYWORDS)


def canonicalize(url: str) -> str:
    try:
        p = urlsplit(url.strip())
        host = (p.hostname or "").lower()
        if p.scheme.lower() not in {"http", "https"} or not host or host in SKIP_HOSTS:
            return ""
        if p.username or p.password or len(url) > 2048:
            return ""
        netloc = host + ((":" + str(p.port)) if p.port and p.port not in (80, 443) else "")
        noisy = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid"}
        params = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k.lower() not in noisy])
        return urlunsplit((p.scheme.lower(), netloc, p.path.rstrip("/") or "/", params, ""))
    except ValueError:
        return ""


def clean_text(value: str, limit: int = 240) -> str:
    value = TAGS.sub(" ", html.unescape(value or ""))
    value = EMOJI.sub(" ", value)
    value = MARKUP.sub("", value)
    value = re.sub(r"\s+", " ", value).strip(" \t-:：|")
    return value[:limit].strip()


def clean_section(value: str) -> str:
    value = re.sub(r'<a\s+[^>]*>|</a>', "", value or "", flags=re.I)
    value = clean_text(value, 160)
    return value


def classify(section: str, source: str = "", title: str = "", description: str = "") -> str:
    if source in SOURCE_CATEGORY:
        return SOURCE_CATEGORY[source]
    text = section or ""
    for pattern, category in CATEGORY_RULES:
        if pattern.search(text):
            return category
    haystack = " ".join(part for part in (text, title or "", description or "") if part)
    if haystack.strip():
        for pattern, category in CATEGORY_KEYWORD_PATTERNS:
            if pattern.search(haystack):
                return category
    return "other"


def infer_requires_card(text: str):
    lowered = (text or "").lower()
    if not lowered:
        return None
    if re.search(r"(no|without)\s+(credit|payment)?\s*card|无需[^。.]{0,6}(信用卡|绑卡)|不需要[^。.]{0,6}(信用卡|绑卡)|免绑卡", lowered):
        return 0
    if re.search(r"(requires?|needs?|with|verify|verifying|add)\s+(a\s+)?(credit|payment)\s*card|需[^。.]{0,6}(绑卡|信用卡)|绑卡", lowered):
        return 1
    return None


def _parse_date(value: str):
    try:
        return int(datetime.strptime(str(value)[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
    except (ValueError, TypeError):
        return None


def parse_markdown(text: str, source: str):
    """Parse links, remembering nearest section; do not treat an index as an endorsement."""
    section = "Userscripts" if source == "awesome_userscripts" else "General"
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") and not stripped.startswith("##!") and "<" not in stripped:
            section = clean_section(stripped) or section
        if not stripped or stripped.startswith("<!--"):
            continue
        for m in LINK.finditer(line):
            title, raw_url = m.groups()
            url = canonicalize(raw_url)
            if not url:
                continue
            title = MARKUP.sub("", title).strip()
            if title.lower() in {"link", "website", "source", "github", "here", "readme", "docs"}:
                continue
            surrounding = (line[:m.start()] + " " + line[m.end():]).strip(" *-|:>\t")
            desc = clean_text(surrounding)
            yield {"title": title[:160], "url": url, "description": desc, "section": section, "source": source}
        # Some curated README catalogs (notably Awesome Userscripts) use
        # HTML <summary><a> entries rather than Markdown links.
        for m in HTML_SUMMARY.finditer(line):
            url = canonicalize(html.unescape(m.group(1)))
            title = html.unescape(m.group(2)).strip()[:160]
            desc = re.sub(r"<[^>]+>", "", html.unescape(m.group(3))).strip(" -:\t")[:240]
            if url and title:
                yield {"title": title, "url": url, "description": desc, "section": section, "source": source}


def parse_public_apis(text: str, source: str = "public_apis"):
    section = "General"
    in_table = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("### ") or stripped.startswith("## "):
            section = clean_section(stripped.lstrip("# ")) or section
        if re.match(r"^\|?\s*API\s*\|\s*Description\s*\|\s*Auth\s*\|\s*HTTPS\s*\|\s*CORS\s*\|", stripped, re.I):
            in_table = True
            continue
        if not in_table:
            continue
        if not stripped.startswith("|"):
            in_table = False
            continue
        if re.match(r"^\|\s*:?-{2,}", stripped):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 5:
            continue
        m = LINK.search(cells[0])
        if not m:
            continue
        title, raw_url = m.group(1), m.group(2)
        url = canonicalize(raw_url)
        if not url:
            continue
        auth = clean_text(cells[2], 40)
        https = clean_text(cells[3], 20)
        cors = clean_text(cells[4], 20)
        desc = clean_text(cells[1], 240)
        meta = "; ".join(x for x in (f"Auth: {auth}" if auth else "", f"HTTPS: {https}" if https else "", f"CORS: {cors}" if cors else "") if x)
        if meta:
            desc = (desc + " (" + meta + ")")[:240] if desc else meta[:240]
        yield {"title": clean_text(title, 160), "url": url, "description": desc,
               "section": section, "category": "api", "source": source}


def parse_mcp_servers(text: str, source: str = "awesome_mcp_servers"):
    section = "General"
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("##") and " " in line:
            section = clean_section(line.lstrip("# ")) or section
        if not (line.startswith("- ") or line.startswith("* ")):
            continue
        m = LINK.search(line)
        if not m or m.start() > 6:
            continue
        url = canonicalize(m.group(2))
        if not url:
            continue
        title = clean_text(m.group(1), 160)
        rest = line[m.end():]
        rest = re.sub(r"\[!\[[^\]]*\]\([^)]*\)\]\([^)]*\)", " ", rest)
        rest = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", rest)
        desc = rest.rsplit(" - ", 1)[-1] if " - " in rest else rest
        desc = clean_text(desc, 240)
        if not title:
            continue
        yield {"title": title, "url": url, "description": desc, "section": section,
               "category": "mcp", "source": source}


def parse_selfhosted_tar(data: bytes, source: str = "awesome_selfhosted"):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive.getmembers():
            parts = member.name.split("/")
            if not member.isfile() or len(parts) < 3 or parts[1] != "software":
                continue
            if not parts[-1].endswith((".yml", ".yaml")):
                continue
            handle = archive.extractfile(member)
            if handle is None:
                continue
            try:
                doc = yaml.safe_load(handle.read().decode("utf-8", errors="replace")) or {}
            except yaml.YAMLError:
                continue
            if not isinstance(doc, dict):
                continue
            website = canonicalize(str(doc.get("website_url") or ""))
            code = canonicalize(str(doc.get("source_code_url") or ""))
            url = website or code
            if not url:
                continue
            licenses = doc.get("licenses") or []
            if not isinstance(licenses, list):
                licenses = [licenses]
            tags = doc.get("tags") or []
            if not isinstance(tags, list):
                tags = [tags]
            platforms = doc.get("platforms") or []
            if not isinstance(platforms, list):
                platforms = [platforms]
            title = clean_text(str(doc.get("name") or ""), 160)
            if not title:
                continue
            desc = clean_text(str(doc.get("description") or ""), 240)
            if platforms:
                desc = (desc + " [" + ", ".join(str(p) for p in platforms[:6]) + "]")[:240]
            record = {
                "title": title, "url": url, "description": desc,
                "section": clean_text(", ".join(str(t) for t in tags[:2]) or "Self-hosted", 160),
                "category": "selfhosted", "source": source,
                "license": ", ".join(str(x) for x in licenses)[:80],
                "github_stars": int(doc["stargazers_count"]) if isinstance(doc.get("stargazers_count"), int) else None,
                "last_commit": str(doc.get("updated_at") or "")[:10],
            }
            if code and code != url:
                record["repo_url"] = code
            yield record


def parse_free_llm_apis(text: str, source: str = "free_llm_apis"):
    payload = json.loads(text)
    for provider in payload.get("providers", []):
        if not isinstance(provider, dict):
            continue
        url = canonicalize(str(provider.get("url") or provider.get("baseUrl") or ""))
        title = clean_text(str(provider.get("name") or ""), 160)
        if not url or not title:
            continue
        desc = clean_text(str(provider.get("description") or ""), 240)
        yield {
            "title": title, "url": url, "description": desc,
            "section": clean_text(str(provider.get("category") or "LLM API providers"), 160),
            "category": "ai-models", "source": source,
            "free_tier": desc, "requires_card": infer_requires_card(desc),
            "status": "unknown",
        }


FREELM_STATUS = {"operational": "ok", "degraded": "ok", "offline": "dead", "down": "dead", "unverified": "unknown"}


def parse_freellm_apis(text: str, source: str = "freellm_apis"):
    payload = json.loads(text)
    checked = _parse_date(payload.get("generated_at") or payload.get("catalog_updated_at") or "")
    for provider in payload.get("providers", []):
        if not isinstance(provider, dict):
            continue
        url = canonicalize(str(provider.get("api_key_url") or provider.get("base_url") or ""))
        title = clean_text(str(provider.get("provider") or ""), 160)
        if not url or not title:
            continue
        tagline = clean_text(str(provider.get("tagline") or ""), 240)
        raw_status = str(provider.get("status") or "").strip().lower()
        status = FREELM_STATUS.get(raw_status, "unknown")
        yield {
            "title": title, "url": url, "description": tagline,
            "section": "LLM API providers", "category": "ai-models", "source": source,
            "free_tier": tagline, "requires_card": infer_requires_card(tagline),
            "status": status, "checked_at": checked,
        }


def parse_chinese_indie_dev(text: str, source: str = "chinese_indie_dev"):
    section = "Projects"
    in_list = "## 项目列表" not in text
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            in_list = "项目列表" in line or "## 项目列表" not in text
            continue
        if not in_list:
            continue
        if line.startswith("### "):
            section = clean_section(line.lstrip("# ")) or section
            continue
        if line.startswith("#### "):
            continue
        if not line.startswith("* "):
            continue
        m = LINK.search(line)
        if not m:
            continue
        url = canonicalize(m.group(2))
        if not url:
            continue
        title = clean_text(m.group(1), 160)
        rest = line[m.end():]
        rest = re.sub(r"\]\((https?://[^)]+)\)", "", rest)
        rest = re.sub(r"\[([^\]]+)\]", r"\1", rest)
        desc = clean_text(rest, 240).lstrip(":：")
        if not title:
            continue
        yield {"title": title, "url": url, "description": desc, "section": section,
               "category": "software", "source": source}


def parse_free_api_cn(text: str, source: str = "free_api_cn"):
    section = "General"
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("# "):
            section = clean_section(line.lstrip("# ")) or section
            continue
        if "[接口地址](" not in line:
            continue
        m = re.search(r"\[接口地址\]\((https?://[^\s)<>]+)\)", line)
        if not m:
            continue
        url = canonicalize(m.group(1))
        if not url:
            continue
        title_m = re.search(r"<a[^>]*>([^<]+)", line)
        if title_m:
            title = clean_text(title_m.group(1), 160)
            after = line[title_m.end():]
        else:
            title_m = re.search(r"\*\*([^:*]+)", line)
            title = clean_text(title_m.group(1), 160) if title_m else ""
            after = line[title_m.end():] if title_m else line
        if not title:
            continue
        desc = after.split("[接口地址]")[0]
        desc = re.sub(r"^[^\s:：]*\)?\s*[:：]\s*\*?\*?\s*", "", desc)
        desc = clean_text(desc, 240)
        yield {"title": title, "url": url, "description": desc, "section": section,
               "category": "api", "source": source}


def parse_carrot(text: str, source: str = "carrot"):
    section = "AI Tools"
    heading_iter = list(re.finditer(r"<h2[^>]*>(.*?)</h2>", text, re.S))
    rows = list(re.finditer(r"<tr[^>]*>(.*?)</tr>", text, re.S))
    if not rows:
        return
    for row in rows:
        heading = "AI Tools"
        for h in heading_iter:
            if h.start() < row.start():
                heading = clean_section(re.sub(r"<sub>.*?</sub>", "", h.group(1), flags=re.S)) or heading
            else:
                break
        body = row.group(1)
        link = re.search(r'<a\s+href="(https?://[^"]+)"[^>]*>(.*?)</a>', body, re.S | re.I)
        if not link:
            continue
        url = canonicalize(html.unescape(link.group(1)))
        title = clean_text(link.group(2), 160)
        if not url or not title:
            continue
        cells = re.findall(r"<td[^>]*>(.*?)</td>", body, re.S | re.I)
        desc = ""
        for cell in reversed(cells):
            text_part = re.sub(r'<a\s+[^>]*>.*?</a>', "", cell, flags=re.S | re.I)
            cleaned = clean_text(text_part, 240)
            if cleaned:
                desc = cleaned
                break
        yield {"title": title, "url": url, "description": desc, "section": heading,
               "category": "ai-models", "source": source}


def parse_student_resources(text: str, source: str = "student_resources"):
    section = "General"
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            section = clean_section(line.lstrip("# ")) or section
            continue
        if not line.startswith("|") or "http" not in line:
            continue
        if re.match(r"^\|\s*:?-{2,}", line):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells:
            continue
        m = LINK.search(cells[0])
        if not m or not canonicalize(m.group(2)):
            continue
        title = clean_text(m.group(1), 160)
        if not title or title == "项目":
            continue
        desc_cells = [clean_text(c, 240) for c in cells[1:]]
        desc = " ｜ ".join(c for c in desc_cells if c)[:240]
        yield {"title": title, "url": canonicalize(m.group(2)), "description": desc,
               "section": section, "category": "student", "source": source}


def unwrap_redirect(url: str) -> str:
    try:
        parts = urlsplit(url)
        if parts.hostname and parts.hostname.endswith("hellogithub.com") and "statistics/click" in parts.path:
            target = parse_qs(parts.query).get("target")
            if target:
                return target[0]
        return url
    except ValueError:
        return url


def parse_hellogithub(text: str, issue: int, source: str = "hellogithub"):
    section = "Projects"
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("### "):
            section = clean_section(line.lstrip("# ")) or section
            continue
        if not re.match(r"^\d+[、.．]\s*\[", line):
            continue
        m = LINK.search(line)
        if not m:
            continue
        url = canonicalize(unwrap_redirect(m.group(2)))
        if not url:
            continue
        title = clean_text(m.group(1), 160)
        rest = line[m.end():]
        rest = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", lambda x: x.group(1), rest)
        desc = clean_text(rest, 240).lstrip(":：")
        if not title:
            continue
        yield {"title": title, "url": url, "description": desc, "section": section,
               "category": "software", "source": source, "raw_title": f"{title} · 第{issue}期"}


def parse_hellogithub_tar(data: bytes, source: str = "hellogithub"):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive.getmembers():
            match = re.search(r"content/HelloGitHub(\d+)\.md$", member.name)
            if not member.isfile() or not match:
                continue
            handle = archive.extractfile(member)
            if handle is None:
                continue
            issue = int(match.group(1))
            origin = f"https://github.com/521xueweihan/HelloGitHub/blob/master/content/HelloGitHub{issue}.md"
            text = handle.read().decode("utf-8", errors="replace")
            for record in parse_hellogithub(text, issue, source):
                record["origin"] = origin
                yield record


def _pipe_cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_free_for_life(text: str, source: str = "free_for_life"):
    section = "General"
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("# ") and not line.startswith("##"):
            section = clean_section(line.lstrip("# ")) or section
            continue
        if line.startswith("## "):
            section = clean_section(line.lstrip("# ")) or section
            continue
        if not line.startswith("|") or "[[" in line:
            continue
        cells = _pipe_cells(line)
        if len(cells) < 2:
            continue
        m = LINK.search(cells[0])
        if not m:
            continue
        url = canonicalize(m.group(2))
        title = clean_text(m.group(1), 160)
        if not url or not title:
            continue
        desc = clean_text(" ".join(cells[1:]), 240)
        yield {"title": title, "url": url, "description": desc, "section": section,
               "category": classify(section, source), "source": source}


def parse_stack_on_a_budget_tar(data: bytes, source: str = "stack_on_a_budget"):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive.getmembers():
            if not member.isfile() or "/pages/" not in member.name or not member.name.endswith(".md"):
                continue
            handle = archive.extractfile(member)
            if handle is None:
                continue
            text = handle.read().decode("utf-8", errors="replace")
            page = ""
            current = None
            for raw in text.splitlines():
                line = raw.strip()
                if line.startswith("# ") and not line.startswith("##"):
                    page = clean_section(line.lstrip("# "))
                    continue
                if line.startswith("## "):
                    if current:
                        record = _stack_record(current, page, source)
                        if record:
                            yield record
                    current = {"name": clean_section(line.lstrip("# ")), "url": "", "free": "", "card": "", "desc": ""}
                    continue
                if current is None:
                    continue
                if not current["url"]:
                    link = LINK.search(line)
                    if link and canonicalize(link.group(2)):
                        current["url"] = canonicalize(link.group(2))
                        continue
                lower = line.lower()
                if "free tier" in lower or "免费" in line:
                    current["free"] = clean_text(line.lstrip("*- "), 200)
                elif "credit card required" in lower:
                    current["card"] = line.lstrip("*- ")
                elif current["free"] and not current["desc"] and line.startswith("*"):
                    current["desc"] = clean_text(line.lstrip("*- "), 120)
            if current:
                record = _stack_record(current, page, source)
                if record:
                    yield record


def _stack_record(section: dict, page: str, source: str):
    url = canonicalize(section.get("url") or "")
    title = section.get("name") or ""
    if not url or not title:
        return None
    desc = "; ".join(x for x in (section.get("free", ""), section.get("desc", "")) if x)
    card = (section.get("card") or "").split(":", 1)[-1].strip().lower()
    if re.search(r"\b(yes|required|true)\b", card):
        requires_card = 1
    elif re.search(r"\bno\b", card):
        requires_card = 0
    else:
        requires_card = infer_requires_card(card)
    return {"title": title[:160], "url": url, "description": desc[:240],
            "section": clean_text(page or "Free tier", 160), "source": source,
            "free_tier": desc[:240], "requires_card": requires_card}


def parse_awesome_privacy_yaml(text: str, source: str = "awesome_privacy"):
    payload = yaml.safe_load(text) or {}
    for category in payload.get("categories") or []:
        if not isinstance(category, dict):
            continue
        cat_name = clean_text(str(category.get("name") or ""), 80)
        for section in category.get("sections") or []:
            if not isinstance(section, dict):
                continue
            sec_name = clean_text(str(section.get("name") or ""), 80)
            for service in section.get("services") or []:
                if not isinstance(service, dict):
                    continue
                url = canonicalize(str(service.get("url") or ""))
                name = clean_text(str(service.get("name") or ""), 160)
                if not url or not name:
                    continue
                desc = clean_text(str(service.get("description") or ""), 240)
                if service.get("openSource"):
                    desc = (desc + " [开源]")[:240]
                yield {"title": name, "url": url, "description": desc,
                       "section": clean_text(" / ".join(x for x in (cat_name, sec_name) if x), 160),
                       "category": "security", "source": source}


_STARS_RE = re.compile(r"⭐\s*([\d.]+)\s*([KkMm]?)")
_LICENSE_TICK = re.compile(r"`([^`]{1,30})`")


def parse_open_source_alternatives(text: str, source: str = "open_source_alternatives"):
    section = "General"
    skip_sections = {"sponsors", "contents", "contributing", "footnotes"}
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("#"):
            heading = clean_section(line.lstrip("# "))
            if heading:
                section = heading
            continue
        if section.lower() in skip_sections or not line.startswith(("- ", "* ")):
            continue
        m = LINK.search(line)
        if not m or m.start() > 4:
            continue
        url = canonicalize(m.group(2))
        title = clean_text(m.group(1), 160)
        if not url or not title:
            continue
        rest = line[m.end():]
        stars = None
        star = _STARS_RE.search(rest)
        if star:
            value = float(star.group(1))
            unit = star.group(2).lower()
            stars = int(value * (1_000_000 if unit == "m" else 1_000 if unit == "k" else 1))
            rest = rest.replace(star.group(0), " ")
        license_name = ""
        ticks = [x.strip() for x in _LICENSE_TICK.findall(rest) if re.match(r"[A-Za-z0-9]", x.strip())]
        if ticks:
            license_name = ticks[-1][:80]
            rest = _LICENSE_TICK.sub(" ", rest)
        desc = clean_text(rest.lstrip(" -:："), 240)
        yield {"title": title, "url": url, "description": desc, "section": section,
               "category": classify(section, source), "source": source,
               "github_stars": stars, "license": license_name}


def parse_cloudflare_selfhosted(text: str, source: str = "cloudflare_selfhosted"):
    section = "General"
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            section = clean_section(line.lstrip("# ")) or section
            continue
        if not line.startswith("|") or "http" not in line:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 2:
            continue
        m = re.search(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", cells[0])
        if not m:
            continue
        url = canonicalize(html.unescape(m.group(2)))
        title = clean_text(m.group(1), 160)
        if not url or not title:
            continue
        license_name = ""
        lic = re.search(r'alt="([A-Za-z0-9.+-]{1,30})"\s+src="https://img\.shields\.io/badge/', cells[0])
        if lic:
            license_name = lic.group(1)
        if not license_name:
            lic2 = re.search(r"img\.shields\.io/badge/([A-Za-z0-9.+-]{1,30})-", cells[0])
            if lic2:
                license_name = lic2.group(1)
        desc = clean_text(cells[1].replace("<br>", " ").replace("<br/>", " "), 240)
        yield {"title": title, "url": url, "description": desc, "section": section,
               "category": "selfhosted", "source": source, "license": license_name}


def parse_student_dev_discounts(text: str, source: str = "student_dev_discounts"):
    section = "General"
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            section = clean_section(line.lstrip("# ")) or section
            continue
        if not line.startswith(("* [", "- [")):
            continue
        m = LINK.search(line)
        if not m:
            continue
        url = canonicalize(m.group(2))
        title = clean_text(m.group(1), 160)
        if not url or not title:
            continue
        desc = clean_text(line[m.end():], 240).lstrip("-:： ")
        desc = re.sub(r"^(?:\[FREE\]|FREE)[\s\-–:：]*", "", desc).strip()
        yield {"title": title, "url": url, "description": desc, "section": section,
               "category": "student", "source": source}


def parse_free_domains(text: str, source: str = "free_domains"):
    for raw in text.splitlines():
        line = raw.strip()
        if not line.startswith("|") or "http" not in line or "✅" not in line:
            continue
        cells = _pipe_cells(line)
        if len(cells) < 3:
            continue
        m = LINK.search(cells[0])
        if not m:
            continue
        url = canonicalize(m.group(2))
        title = clean_text(m.group(1), 160)
        if not url or not title:
            continue
        desc = clean_text(cells[1], 200)
        repo = ""
        repo_m = LINK.search(cells[2])
        if repo_m:
            repo = canonicalize(repo_m.group(2))
        record = {"title": title, "url": url, "description": desc, "section": "Free domains",
                  "category": "domain", "source": source}
        if repo and repo != url:
            record["repo_url"] = repo
        yield record


def _book_language(filename: str) -> str:
    match = re.search(r"-([a-z]{2}(?:-[a-z]{2})?)\.md$", filename)
    return match.group(1) if match else "en"


def parse_free_programming_books_tar(data: bytes, source: str = "free_programming_books"):
    seen = set()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive.getmembers():
            parts = member.name.split("/")
            if not member.isfile() or len(parts) < 3 or parts[1] not in {"books", "courses"}:
                continue
            if not member.name.endswith(".md"):
                continue
            handle = archive.extractfile(member)
            if handle is None:
                continue
            text = handle.read().decode("utf-8-sig", errors="replace")
            lang = _book_language(parts[-1])
            kind = "课程" if parts[1] == "courses" else "书籍"
            section = f"{kind} · {lang}"
            for raw_line in text.splitlines():
                line = raw_line.strip()
                if line.startswith("#") and not line.startswith("##"):
                    section = f"{clean_section(line.lstrip('# '))} · {lang}"
                    continue
                if line.startswith("### "):
                    section = f"{clean_section(line.lstrip('# '))} · {lang}"
                    continue
                if not line.startswith(("- ", "* ")):
                    continue
                m = LINK.search(line)
                if not m:
                    continue
                url = canonicalize(m.group(2))
                title = clean_text(m.group(1), 160)
                if not url or not title or url in seen:
                    continue
                seen.add(url)
                rest = clean_text(line[m.end():], 200).lstrip("-–·, ")
                yield {"title": title, "url": url, "description": rest[:240], "section": section[:160],
                       "category": "learning", "source": source}


def parse_scriptcat_item(item: dict, source: str = "scriptcat"):
    if not isinstance(item, dict):
        return None
    script_id = item.get("id")
    name = clean_text(str(item.get("name") or ""), 160)
    if not script_id or not name:
        return None
    desc = clean_text(str(item.get("description") or ""), 240)
    url = f"https://scriptcat.org/zh-CN/script-show-page/{script_id}"
    updated = item.get("updatetime")
    return {"title": name, "url": url, "description": desc, "section": "ScriptCat",
            "category": "userscript", "source": source, "raw_title": f"{name} · @{item.get('username') or ''}",
            "last_commit": datetime.fromtimestamp(updated, tz=timezone.utc).strftime("%Y-%m-%d") if isinstance(updated, (int, float)) and updated > 0 else ""}


_OPENUSERJS_ROW = re.compile(r'<tr class="tr-link">(.*?)</tr>', re.S)


def parse_openuserjs_html(text: str, source: str = "openuserjs"):
    for row in _OPENUSERJS_ROW.finditer(text):
        body = row.group(1)
        link = re.search(r'href="(/scripts/[^"]+)"[^>]*class="tr-link-a"[^>]*>\s*(?:<b>)?(.*?)(?:</b>)?\s*</a>', body, re.S)
        if not link:
            continue
        url = canonicalize("https://openuserjs.org" + html.unescape(link.group(1)))
        title = clean_text(link.group(2), 160)
        if not url or not title:
            continue
        desc_m = re.search(r"<p>(.*?)</p>", body, re.S)
        desc = clean_text(desc_m.group(1), 240) if desc_m else ""
        yield {"title": title, "url": url, "description": desc, "section": "OpenUserJS",
               "category": "userscript", "source": source}
