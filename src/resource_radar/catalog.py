"""SQLite catalog and bounded, allowlisted imports of public resource indexes."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import requests

from .feedback import LEDGER_FIELDS, load_ledger
from .score import is_blocked_for_ranking, score_resource
from .parsers import (
    TAXONOMY,
    canonicalize,
    classify,
    clean_section,
    parse_awesome_privacy_yaml,
    parse_carrot,
    parse_chinese_indie_dev,
    parse_cloudflare_selfhosted,
    parse_free_api_cn,
    parse_free_domains,
    parse_free_for_life,
    parse_free_llm_apis,
    parse_free_programming_books_tar,
    parse_freellm_apis,
    parse_hellogithub,
    parse_hellogithub_tar,
    parse_markdown,
    parse_mcp_servers,
    parse_open_source_alternatives,
    parse_openuserjs_html,
    parse_public_apis,
    parse_scriptcat_item,
    parse_selfhosted_tar,
    parse_stack_on_a_budget_tar,
    parse_student_dev_discounts,
    parse_student_resources,
)

DEFAULT_DB = Path(os.environ["RESOURCE_RADAR_DB"]) if os.environ.get("RESOURCE_RADAR_DB") else (Path(os.environ.get("LOCALAPPDATA") or os.environ.get("USERPROFILE") or os.getcwd()) / "ResourceRadar" / "index.sqlite3")
USER_AGENT = "ResourceRadar/0.1 (+https://github.com/DaBaoAgent/AlanBP; metadata indexing)"
SOURCES = {
    "fmhy": "https://fmhy.net/single-page.md",
    "awesome": "https://raw.githubusercontent.com/sindresorhus/awesome/main/readme.md",
    "awesome_selfhosted": "https://codeload.github.com/awesome-selfhosted/awesome-selfhosted-data/tar.gz/refs/heads/master",
    "free_for_dev": "https://raw.githubusercontent.com/ripienaar/free-for-dev/master/README.md",
    "awesome_userscripts": "https://raw.githubusercontent.com/awesome-scripts/awesome-userscripts/master/README.md",
    "public_apis": "https://raw.githubusercontent.com/public-apis/public-apis/master/README.md",
    "awesome_mcp_servers": "https://raw.githubusercontent.com/punkpeye/awesome-mcp-servers/main/README.md",
    "free_llm_apis": "https://raw.githubusercontent.com/mnfst/awesome-free-llm-apis/main/data.json",
    "freellm_apis": "https://raw.githubusercontent.com/open-free-llm-api/awesome-freellm-apis/main/status.json",
    "chinese_indie_dev": "https://raw.githubusercontent.com/1c7/chinese-independent-developer/master/README.md",
    "free_api_cn": "https://raw.githubusercontent.com/fangzesheng/free-api/master/README.md",
    "carrot": "https://raw.githubusercontent.com/xx025/carrot/main/README.md",
    "student_resources": "https://raw.githubusercontent.com/ivmm/Student-resources/master/README.md",
    "hellogithub": "https://codeload.github.com/521xueweihan/HelloGitHub/tar.gz/refs/heads/master",
    "free_for_life": "https://raw.githubusercontent.com/wdhdev/free-for-life/main/README.md",
    "stack_on_a_budget": "https://codeload.github.com/255kb/stack-on-a-budget/tar.gz/refs/heads/master",
    "awesome_privacy": "https://raw.githubusercontent.com/lissy93/awesome-privacy/main/awesome-privacy.yml",
    "open_source_alternatives": "https://raw.githubusercontent.com/piotrkulpinski/open-source-alternatives/main/README.md",
    "cloudflare_selfhosted": "https://raw.githubusercontent.com/theoephraim/awesome-cloudflare-selfhosted/main/README.md",
    "student_dev_discounts": "https://raw.githubusercontent.com/AchoArnold/discount-for-student-dev/master/README.md",
    "free_domains": "https://raw.githubusercontent.com/harys722/free-domains/main/README.md",
    "free_programming_books": "https://codeload.github.com/EbookFoundation/free-programming-books/tar.gz/refs/heads/main",
    "scriptcat": "https://scriptcat.org/api/v2/scripts?page=1&size=100",
    "openuserjs": "https://openuserjs.org/?p=1",
    "userscripts_xiu2": "https://github.com/XIU2/UserScript",
    "userscripts_hoothin": "https://github.com/hoothin/UserScripts",
    "userscripts_ipcjs": "https://github.com/ipcjs/oh-my-userscripts",
    "userscripts_chinagodman": "https://github.com/ChinaGodMan/UserScripts",
}
COMMUNITY_SOURCE = "community"
SOURCE_KINDS = {
    "fmhy": "markdown",
    "awesome": "markdown",
    "free_for_dev": "markdown",
    "awesome_userscripts": "markdown",
    "awesome_selfhosted": "selfhosted_tar",
    "public_apis": "public_apis",
    "awesome_mcp_servers": "mcp_servers",
    "free_llm_apis": "free_llm_json",
    "freellm_apis": "freellm_json",
    "chinese_indie_dev": "chinese_indie_dev_pages",
    "free_api_cn": "free_api_cn",
    "carrot": "carrot",
    "student_resources": "student_resources",
    "hellogithub": "hellogithub_tar",
    "free_for_life": "free_for_life",
    "stack_on_a_budget": "stack_on_a_budget_tar",
    "awesome_privacy": "awesome_privacy_yaml",
    "open_source_alternatives": "open_source_alternatives",
    "cloudflare_selfhosted": "cloudflare_selfhosted",
    "student_dev_discounts": "student_dev_discounts",
    "free_domains": "free_domains",
    "free_programming_books": "free_programming_books_tar",
    "scriptcat": "scriptcat",
    "openuserjs": "openuserjs",
    "userscripts_xiu2": "github_tree",
    "userscripts_hoothin": "github_tree",
    "userscripts_ipcjs": "github_tree",
    "userscripts_chinagodman": "github_tree",
}
USERSCRIPT_REPOS = {
    "userscripts_xiu2": ("XIU2/UserScript", "master"),
    "userscripts_hoothin": ("hoothin/UserScripts", "master"),
    "userscripts_ipcjs": ("ipcjs/oh-my-userscripts", "user.js"),
    "userscripts_chinagodman": ("ChinaGodMan/UserScripts", "main"),
}
SCRIPT_PAGES = 10
OPENUSERJS_PAGES = 5
PARSERS = {
    "public_apis": parse_public_apis,
    "mcp_servers": parse_mcp_servers,
    "free_llm_json": parse_free_llm_apis,
    "freellm_json": parse_freellm_apis,
    "chinese_indie_dev": parse_chinese_indie_dev,
    "free_api_cn": parse_free_api_cn,
    "carrot": parse_carrot,
    "student_resources": parse_student_resources,
    "free_for_life": parse_free_for_life,
    "awesome_privacy_yaml": parse_awesome_privacy_yaml,
    "open_source_alternatives": parse_open_source_alternatives,
    "cloudflare_selfhosted": parse_cloudflare_selfhosted,
    "student_dev_discounts": parse_student_dev_discounts,
    "free_domains": parse_free_domains,
}
CHINESE_INDIE_PAGES_PREFIX = "https://raw.githubusercontent.com/1c7/chinese-independent-developer/master/.github/pages/"
ALLOWED_PREFIXES = (
    "https://scriptcat.org/api/v2/scripts?",
    "https://openuserjs.org/?p=",
    "https://api.github.com/repos/",
)
MAX_DOWNLOAD = 40_000_000

RESOURCE_COLUMNS = {
    "free_tier": "TEXT NOT NULL DEFAULT ''",
    "requires_card": "INTEGER",
    "status": "TEXT NOT NULL DEFAULT 'unknown'",
    "checked_at": "INTEGER",
    "github_stars": "INTEGER",
    "license": "TEXT NOT NULL DEFAULT ''",
    "last_commit": "TEXT NOT NULL DEFAULT ''",
    "source_count": "INTEGER NOT NULL DEFAULT 0",
    "check_reason": "TEXT NOT NULL DEFAULT ''",
    "enriched_at": "INTEGER",
    "score": "REAL NOT NULL DEFAULT 0",
    "broken_reports": "INTEGER NOT NULL DEFAULT 0",
}
OCCURRENCE_COLUMNS = {
    "section": "TEXT NOT NULL DEFAULT ''",
    "raw_title": "TEXT NOT NULL DEFAULT ''",
}


def _allowed(url: str) -> bool:
    if url in SOURCES.values():
        return True
    if url.startswith(CHINESE_INDIE_PAGES_PREFIX):
        return url.endswith(".md")
    return url.startswith(ALLOWED_PREFIXES)


def fetch_bytes(url: str, max_bytes: int = MAX_DOWNLOAD, timeout: int = 40, attempts: int = 3) -> bytes:
    """Only fetch hardcoded catalog origins, not arbitrary user-provided URLs."""
    if not _allowed(url):
        raise ValueError("Catalog origin is not allowlisted")
    last_error = None
    for attempt in range(attempts):
        try:
            response = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT}, stream=True, allow_redirects=False)
            response.raise_for_status()
            size = 0
            chunks = []
            for chunk in response.iter_content(65536):
                size += len(chunk)
                if size > max_bytes:
                    raise ValueError("Catalog exceeds bounded download limit")
                chunks.append(chunk)
            return b"".join(chunks)
        except requests.RequestException as exc:
            last_error = exc
            if attempt < attempts - 1:
                time.sleep(1.5 * (attempt + 1))
    raise last_error


def fetch_text(url: str, max_bytes: int = MAX_DOWNLOAD, timeout: int = 40) -> str:
    return fetch_bytes(url, max_bytes=max_bytes, timeout=timeout).decode("utf-8-sig", errors="replace")


CHECK_UA = "Mozilla/5.0 (compatible; ResourceRadarBot/0.1; +https://github.com/DaBaoAgent/AlanBP; link health check)"
SYNONYMS = {
    "ollama": ("本地大模型", "local llm"),
    "本地大模型": ("ollama", "llm"),
    "大模型": ("llm", "gpt"),
    "llm": ("大模型",),
    "api": ("接口",),
    "接口": ("api",),
    "free": ("免费", "白嫖"),
    "免费": ("free", "白嫖"),
    "白嫖": ("free", "免费"),
    "vpn": ("代理", "proxy"),
    "代理": ("vpn", "proxy"),
    "proxy": ("vpn", "代理"),
    "domain": ("域名",),
    "域名": ("domain",),
    "userscript": ("油猴", "脚本"),
    "油猴": ("userscript",),
    "脚本": ("userscript",),
}


def classify_http_status(code) -> str:
    if code is None:
        return "unknown"
    if 200 <= code < 400:
        return "ok"
    if code in (404, 410, 451):
        return "dead"
    return "unknown"


def http_reason(code) -> str:
    if code is None:
        return "no_response"
    if 100 <= code < 600:
        return f"http_{code}"
    return "http_other"


def _exception_reason(exc: Exception) -> str:
    if isinstance(exc, requests.Timeout):
        return "timeout"
    if isinstance(exc, requests.exceptions.SSLError):
        return "tls"
    if isinstance(exc, requests.exceptions.TooManyRedirects):
        return "redirect_loop"
    if isinstance(exc, requests.exceptions.InvalidURL):
        return "invalid_url"
    if isinstance(exc, requests.ConnectionError):
        text = str(exc).lower()
        if any(word in text for word in ("name or service not known", "failed to resolve", "getaddrinfo", "nodename nor servname", "name resolution")):
            return "dns"
        return "connection"
    return "request_failed"


def probe_url(url: str, timeout: float = 8.0, session: requests.Session | None = None):
    """HEAD then GET probe. Returns (status, http_code, reason). Never raises."""
    sess = session or requests.Session()
    headers = {"User-Agent": CHECK_UA, "Accept": "*/*"}
    code = None
    reason = "no_response"
    try:
        response = sess.request("HEAD", url, timeout=timeout, headers=headers, allow_redirects=True)
        code = response.status_code
        response.close()
        if 200 <= code < 400:
            return "ok", code, http_reason(code)
    except requests.RequestException as exc:
        reason = _exception_reason(exc)
    try:
        response = sess.request("GET", url, timeout=timeout, headers=headers, allow_redirects=True, stream=True)
        code = response.status_code
        response.close()
    except requests.RequestException as exc:
        return "unknown", code, (_exception_reason(exc) if code is None else http_reason(code))
    status = classify_http_status(code)
    return status, code, http_reason(code)


def _query_terms(query: str) -> list[str]:
    """ASCII words plus Chinese bigrams for substring recall, with light synonym expansion."""
    terms: list[str] = []

    def add(term: str):
        if term and term not in terms:
            terms.append(term)

    for match in re.finditer(r"[a-z0-9][a-z0-9+#.\-]*|[\u4e00-\u9fff]+", query.lower()):
        part = match.group(0)
        if re.match(r"[\u4e00-\u9fff]", part):
            add(part)
            if len(part) >= 2:
                for i in range(len(part) - 1):
                    add(part[i:i + 2])
        else:
            add(part)
    for term in list(terms):
        for synonym in SYNONYMS.get(term, ()):
            add(synonym)
    return terms[:16]


class Catalog:
    def __init__(self, db_path: str | Path | None = None):
        self.path = Path(db_path) if db_path else DEFAULT_DB
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=15)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=15000")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS resources (
                id TEXT PRIMARY KEY, url TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT '',
                free_tier TEXT NOT NULL DEFAULT '', requires_card INTEGER,
                status TEXT NOT NULL DEFAULT 'unknown', checked_at INTEGER,
                github_stars INTEGER, license TEXT NOT NULL DEFAULT '',
                last_commit TEXT NOT NULL DEFAULT '', source_count INTEGER NOT NULL DEFAULT 0,
                first_seen INTEGER NOT NULL, last_seen INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS occurrences (
                resource_id TEXT NOT NULL, source TEXT NOT NULL,
                origin TEXT NOT NULL, section TEXT NOT NULL DEFAULT '',
                raw_title TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (resource_id, source),
                FOREIGN KEY(resource_id) REFERENCES resources(id)
            );
            CREATE TABLE IF NOT EXISTS source_runs (
                source TEXT PRIMARY KEY, updated INTEGER, imported INTEGER DEFAULT 0,
                error TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS cache_entries (
                key TEXT PRIMARY KEY, payload TEXT NOT NULL, cached_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS feedback (
                key TEXT PRIMARY KEY, kind TEXT NOT NULL, url TEXT NOT NULL,
                resource_id TEXT NOT NULL DEFAULT '', issue_ref TEXT NOT NULL DEFAULT '',
                payload TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS resources_url_idx ON resources(url);
            CREATE INDEX IF NOT EXISTS occurrences_source_idx ON occurrences(source);
        """)
        self._migrate()
        self.db.executescript("""
            CREATE TRIGGER IF NOT EXISTS rr_occ_ai AFTER INSERT ON occurrences BEGIN
                UPDATE resources SET source_count=(SELECT count(*) FROM occurrences WHERE resource_id=new.resource_id)
                WHERE id=new.resource_id;
            END;
            CREATE TRIGGER IF NOT EXISTS rr_occ_ad AFTER DELETE ON occurrences BEGIN
                UPDATE resources SET source_count=(SELECT count(*) FROM occurrences WHERE resource_id=old.resource_id)
                WHERE id=old.resource_id;
            END;
        """)
        self.fts = True
        try:
            self.db.executescript("""
                CREATE VIRTUAL TABLE IF NOT EXISTS resources_fts USING fts5(
                    title, description, category, content='resources', content_rowid='rowid',
                    tokenize='unicode61 remove_diacritics 2');
                CREATE TRIGGER IF NOT EXISTS rr_ai AFTER INSERT ON resources BEGIN
                    INSERT INTO resources_fts(rowid,title,description,category)
                    VALUES (new.rowid,new.title,new.description,new.category);
                END;
                CREATE TRIGGER IF NOT EXISTS rr_ad AFTER DELETE ON resources BEGIN
                    INSERT INTO resources_fts(resources_fts,rowid,title,description,category)
                    VALUES ('delete',old.rowid,old.title,old.description,old.category);
                END;
                CREATE TRIGGER IF NOT EXISTS rr_au AFTER UPDATE ON resources BEGIN
                    INSERT INTO resources_fts(resources_fts,rowid,title,description,category)
                    VALUES ('delete',old.rowid,old.title,old.description,old.category);
                    INSERT INTO resources_fts(rowid,title,description,category)
                    VALUES (new.rowid,new.title,new.description,new.category);
                END;
            """)
            # The rebuild is idempotent and covers databases created before triggers.
            if self.db.execute("SELECT count(*) FROM resources_fts").fetchone()[0] == 0:
                self.db.execute("INSERT INTO resources_fts(resources_fts) VALUES('rebuild')")
        except sqlite3.OperationalError:
            self.fts = False
        self.db.commit()

    def _migrate(self):
        resource_cols = {r["name"] for r in self.db.execute("PRAGMA table_info(resources)")}
        occurrence_cols = {r["name"] for r in self.db.execute("PRAGMA table_info(occurrences)")}
        upgraded = False
        for column, ddl in RESOURCE_COLUMNS.items():
            if column not in resource_cols:
                self.db.execute(f"ALTER TABLE resources ADD COLUMN {column} {ddl}")
                upgraded = True
        for column, ddl in OCCURRENCE_COLUMNS.items():
            if column not in occurrence_cols:
                self.db.execute(f"ALTER TABLE occurrences ADD COLUMN {column} {ddl}")
                upgraded = True
        if upgraded:
            # Legacy rows stored their raw source heading in resources.category.
            self.db.execute("""UPDATE occurrences SET section = COALESCE(
                (SELECT category FROM resources r WHERE r.id=occurrences.resource_id), '')
                WHERE section = ''""")
            self.db.execute("""UPDATE occurrences SET raw_title = COALESCE(
                (SELECT title FROM resources r WHERE r.id=occurrences.resource_id), '')
                WHERE raw_title = ''""")
            primary = {}
            for row in self.db.execute("SELECT resource_id, source FROM occurrences"):
                primary.setdefault(row["resource_id"], row["source"])
            rows = list(self.db.execute("SELECT id, category FROM resources"))
            for row in rows:
                if row["category"] in TAXONOMY:
                    continue
                new_category = classify(row["category"], primary.get(row["id"], ""))
                self.db.execute("UPDATE resources SET category=? WHERE id=?", (new_category, row["id"]))
            self.db.execute("""UPDATE resources SET source_count =
                (SELECT count(*) FROM occurrences o WHERE o.resource_id=resources.id)""")
            self.db.commit()

    def close(self):
        self.db.close()

    def add(self, item: dict, origin: str = "") -> bool:
        url = canonicalize(item.get("url", ""))
        if not url:
            return False
        stamp = int(time.time())
        rid = hashlib.sha256(url.encode()).hexdigest()[:24]
        source = (item.get("source") or "unknown")[:80]
        section = clean_section(item.get("section") or item.get("category") or "")[:160]
        title = (item.get("title") or "").strip()[:160] or urlsplit(url).hostname or url
        desc = (item.get("description") or "").strip()[:240]
        category = item.get("category") or classify(section, source, title, desc)
        free_tier = (item.get("free_tier") or "").strip()[:240]
        requires_card = item.get("requires_card")
        status = (item.get("status") or "unknown")[:16]
        check_reason = (item.get("check_reason") or "")[:40]
        checked_at = item.get("checked_at")
        stars = item.get("github_stars")
        license_name = (item.get("license") or "").strip()[:80]
        last_commit = (item.get("last_commit") or "").strip()[:20]
        raw_title = (item.get("raw_title") or title)[:160]
        self.db.execute("""INSERT INTO resources(
                id,url,title,description,category,free_tier,requires_card,status,checked_at,check_reason,
                github_stars,license,last_commit,source_count,first_seen,last_seen)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?)
            ON CONFLICT(url) DO UPDATE SET
                last_seen=excluded.last_seen,
                description=CASE WHEN length(resources.description)>length(excluded.description)
                    THEN resources.description ELSE excluded.description END,
                category=CASE WHEN resources.category IN ('','other') AND excluded.category NOT IN ('','other')
                    THEN excluded.category ELSE resources.category END,
                free_tier=CASE WHEN excluded.free_tier!='' THEN excluded.free_tier ELSE resources.free_tier END,
                requires_card=COALESCE(excluded.requires_card, resources.requires_card),
                status=CASE WHEN excluded.status!='unknown' THEN excluded.status ELSE resources.status END,
                checked_at=COALESCE(excluded.checked_at, resources.checked_at),
                check_reason=CASE WHEN excluded.status!='unknown' AND excluded.check_reason!=''
                    THEN excluded.check_reason ELSE resources.check_reason END,
                github_stars=COALESCE(excluded.github_stars, resources.github_stars),
                license=CASE WHEN excluded.license!='' THEN excluded.license ELSE resources.license END,
                last_commit=CASE WHEN excluded.last_commit!='' THEN excluded.last_commit ELSE resources.last_commit END""",
            (rid, url, title, desc, category, free_tier, requires_card, status, checked_at, check_reason,
             stars, license_name, last_commit, stamp, stamp))
        self.db.execute("""INSERT INTO occurrences(resource_id,source,origin,section,raw_title)
            VALUES(?,?,?,?,?)
            ON CONFLICT(resource_id,source) DO UPDATE SET
                origin=excluded.origin,
                section=CASE WHEN excluded.section!='' THEN excluded.section ELSE occurrences.section END,
                raw_title=CASE WHEN excluded.raw_title!='' THEN excluded.raw_title ELSE occurrences.raw_title END""",
            (rid, source, (origin or "")[:500], section, raw_title))
        return True

    def import_records(self, source: str, records, origin: str = "fixture") -> dict:
        if source not in SOURCES:
            raise ValueError("Unknown catalog source")
        # Treat a sync as a unit. Do not destroy the previous index after download failure.
        items = [record for record in records if record.get("url")]
        if not items:
            raise ValueError(f"No links parsed from {source}; preserving existing data")
        with self.db:
            for item in items:
                self.add(item, item.get("origin", origin))
            self.db.execute("""INSERT INTO source_runs(source,updated,imported,error) VALUES(?,?,?,'')
                ON CONFLICT(source) DO UPDATE SET updated=excluded.updated,imported=excluded.imported,error=''""",
                (source, int(time.time()), len(items)))
        return {"source": source, "parsed": len(items), "unique_total": self.count()}

    def import_markdown(self, source: str, text: str, origin: str = "fixture") -> dict:
        if source not in SOURCES:
            raise ValueError("Unknown catalog source")
        return self.import_records(source, list(parse_markdown(text, source)), origin)

    def _fetch_source(self, name: str):
        kind = SOURCE_KINDS[name]
        if kind == "selfhosted_tar":
            return list(parse_selfhosted_tar(fetch_bytes(SOURCES[name]), name))
        if kind == "hellogithub_tar":
            return list(parse_hellogithub_tar(fetch_bytes(SOURCES[name]), name))
        if kind == "stack_on_a_budget_tar":
            return list(parse_stack_on_a_budget_tar(fetch_bytes(SOURCES[name]), name))
        if kind == "free_programming_books_tar":
            return list(parse_free_programming_books_tar(fetch_bytes(SOURCES[name]), name))
        if kind == "chinese_indie_dev_pages":
            return self._fetch_chinese_indie_dev()
        if kind == "scriptcat":
            return self._fetch_scriptcat(name)
        if kind == "openuserjs":
            return self._fetch_openuserjs(name)
        if kind == "github_tree":
            return self._fetch_userscript_repo(name)
        text = fetch_text(SOURCES[name])
        if kind == "markdown":
            return list(parse_markdown(text, name))
        return list(PARSERS[kind](text, name))

    def _fetch_scriptcat(self, name: str):
        records = []
        for page in range(1, SCRIPT_PAGES + 1):
            url = f"https://scriptcat.org/api/v2/scripts?page={page}&size=100"
            try:
                payload = json.loads(fetch_text(url, timeout=25))
            except (requests.RequestException, ValueError, OSError):
                if records:
                    break
                raise
            data = payload.get("data") or {}
            items = data.get("list") or []
            if not items:
                break
            for item in items:
                record = parse_scriptcat_item(item, name)
                if record:
                    record["origin"] = url
                    records.append(record)
            total = data.get("total") or 0
            if total and page * 100 >= total:
                break
        if not records:
            raise ValueError("No scripts parsed from scriptcat; preserving existing data")
        return records

    def _fetch_openuserjs(self, name: str):
        records = []
        for page in range(1, OPENUSERJS_PAGES + 1):
            url = f"https://openuserjs.org/?p={page}"
            try:
                text = fetch_text(url, timeout=25)
            except (requests.RequestException, ValueError, OSError):
                if records:
                    break
                raise
            batch = list(parse_openuserjs_html(text, name))
            for record in batch:
                record["origin"] = url
            if not batch:
                break
            records.extend(batch)
        if not records:
            raise ValueError("No scripts parsed from openuserjs; preserving existing data")
        return records

    def _fetch_userscript_repo(self, name: str):
        repo, branch = USERSCRIPT_REPOS[name]
        url = f"https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1"
        headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
        token = os.environ.get("GITHUB_TOKEN", "")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        last_error = None
        for attempt in range(3):
            try:
                response = requests.get(url, timeout=30, headers=headers)
                response.raise_for_status()
                payload = response.json()
                break
            except (requests.RequestException, ValueError) as exc:
                last_error = exc
                time.sleep(1.5 * (attempt + 1))
        else:
            raise last_error
        records = []
        for entry in payload.get("tree") or []:
            path = entry.get("path") or ""
            if entry.get("type") != "blob" or not path.endswith(".user.js"):
                continue
            parts = path.split("/")
            stem = parts[-1][:-len(".user.js")].replace("_", " ").replace("-", " ").strip()
            if stem.lower() in {"", "main", "index", "user", "script"} and len(parts) > 1:
                stem = parts[-2]
            title = (stem or parts[-1])[:160]
            record = {
                "title": title,
                "url": f"https://github.com/{repo}/blob/{branch}/{path}",
                "description": "", "section": "Userscripts",
                "category": "userscript", "source": name,
                "origin": SOURCES[name],
            }
            records.append(record)
        if not records:
            raise ValueError(f"No user scripts found in {repo}; preserving existing data")
        return records

    def _fetch_chinese_indie_dev(self):
        readme = fetch_text(SOURCES["chinese_indie_dev"])
        pages = list(dict.fromkeys(re.findall(r"\.github/pages/(README-[A-Za-z0-9_-]+\.md)", readme)))
        records = []
        for record in parse_chinese_indie_dev(readme, "chinese_indie_dev"):
            record["origin"] = SOURCES["chinese_indie_dev"]
            records.append(record)
        for page in pages:
            url = CHINESE_INDIE_PAGES_PREFIX + page
            try:
                text = fetch_text(url)
            except (requests.RequestException, ValueError, OSError):
                continue
            for record in parse_chinese_indie_dev(text, "chinese_indie_dev"):
                record["origin"] = url
                records.append(record)
        if not records:
            raise ValueError("No projects parsed from chinese_indie_dev; preserving existing data")
        return records

    def sync(self, names: list[str] | None = None) -> list[dict]:
        names = names or list(SOURCES)
        result = []
        for name in names:
            if name not in SOURCES:
                result.append({"source": name, "error": "Unknown source"})
                continue
            try:
                records = self._fetch_source(name)
                result.append(self.import_records(name, records, SOURCES[name]))
            except (requests.RequestException, ValueError, OSError) as exc:
                error = f"{type(exc).__name__}: {str(exc)[:240]}"
                with self.db:
                    self.db.execute("""INSERT INTO source_runs(source,error) VALUES(?,?)
                        ON CONFLICT(source) DO UPDATE SET error=excluded.error""", (name, error))
                result.append({"source": name, "error": error, "preserved_existing": True})
        self.apply_ledger()
        self.reclassify()
        self.recompute_scores()
        return result

    NON_REPO_GITHUB_PATHS = {
        "topics", "search", "orgs", "users", "sponsors", "marketplace", "settings", "features",
        "explore", "collections", "trending", "apps", "enterprise", "login", "signup", "about",
        "pricing", "readme", "notifications", "new", "issues", "pulls", "codespaces", "copilot",
    }

    @classmethod
    def github_repo_of(cls, url: str) -> str:
        parts = [p for p in urlsplit(url).path.split("/") if p]
        if len(parts) < 2 or parts[0].lower() in cls.NON_REPO_GITHUB_PATHS:
            return ""
        repo = f"{parts[0]}/{parts[1].removesuffix('.git')}"
        if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo):
            return ""
        return repo

    def enrich_github(self, limit: int = 200, token: str | None = None, timeout: int = 15,
                      workers: int = 4) -> dict:
        """Batch-fill github_stars/license/last_commit for unenriched GitHub repo links.

        Incremental: only rows with github_stars IS NULL are considered, and rows sharing
        the same repository are resolved with a single API call. Bounded by `limit` API
        requests and resilient to rate limits (returns remaining quota / reset time).
        Rows are ordered by `enriched_at` so attempts rotate across runs and unresolved
        repos (404s etc.) do not block fresh ones.
        """
        limit = max(0, min(int(limit or 0), 5000))
        if not limit:
            return {"attempted": 0, "updated": 0, "note": "disabled"}
        token = os.environ.get("GITHUB_TOKEN", "") if token is None else token
        rows = self.db.execute(
            "SELECT id, url FROM resources WHERE github_stars IS NULL AND url LIKE 'https://github.com/%' "
            "ORDER BY COALESCE(enriched_at, 0) ASC, last_seen DESC").fetchall()
        repo_to_ids: dict[str, list[str]] = {}
        for row in rows:
            repo = self.github_repo_of(row["url"])
            if repo:
                repo_to_ids.setdefault(repo, []).append(row["id"])
            if len(repo_to_ids) >= limit:
                break
        repos = list(repo_to_ids)[:limit]
        if not repos:
            return {"attempted": 0, "updated": 0, "repos": 0, "rate_limited": False}
        headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        lock = threading.Lock()
        stop = threading.Event()
        state = {"remaining": None, "reset_at": None, "rate_limited": False, "failed": None}

        def fetch(repo: str):
            if stop.is_set():
                return None
            try:
                response = requests.get(f"https://api.github.com/repos/{repo}", timeout=timeout, headers=headers)
            except requests.RequestException as exc:
                with lock:
                    state["failed"] = f"{type(exc).__name__}: {str(exc)[:120]}"
                return None
            remaining = response.headers.get("x-ratelimit-remaining") if hasattr(response, "headers") else None
            reset = response.headers.get("x-ratelimit-reset") if hasattr(response, "headers") else None
            with lock:
                if remaining is not None:
                    try:
                        state["remaining"] = int(remaining)
                    except ValueError:
                        pass
                if reset is not None and reset != "":
                    try:
                        state["reset_at"] = int(reset)
                    except ValueError:
                        pass
                if response.status_code in (403, 429):
                    state["rate_limited"] = True
                    stop.set()
                    return None
            if response.status_code != 200:
                return repo, None
            try:
                data = response.json()
            except ValueError:
                return repo, None
            if not isinstance(data, dict):
                return repo, None
            stars = data.get("stargazers_count")
            license_name = ((data.get("license") or {}).get("spdx_id") or "").strip()
            if license_name == "NOASSERTION":
                license_name = ""
            pushed = (data.get("pushed_at") or "")[:10]
            return repo, (stars if isinstance(stars, int) else None, license_name, pushed)

        workers = max(1, min(int(workers or 1), 8))
        attempted = 0
        updated = 0
        resolved = 0
        stamp = int(time.time())
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for outcome in pool.map(fetch, repos):
                if outcome is None:
                    continue
                attempted += 1
                repo, meta = outcome
                ids = repo_to_ids.get(repo, [])
                if not meta:
                    with self.db:
                        for rid in ids:
                            self.db.execute("UPDATE resources SET enriched_at=? WHERE id=?", (stamp, rid))
                    continue
                stars, license_name, pushed = meta
                resolved += 1
                with self.db:
                    for rid in ids:
                        cursor = self.db.execute("""UPDATE resources SET github_stars=COALESCE(?, github_stars),
                            license=CASE WHEN ?!='' THEN ? ELSE license END,
                            last_commit=CASE WHEN ?!='' THEN ? ELSE last_commit END,
                            enriched_at=? WHERE id=?""",
                            (stars, license_name, license_name, pushed, pushed, stamp, rid))
                        updated += cursor.rowcount
        summary = {"attempted": attempted, "repos_requested": len(repos), "repos_resolved": resolved,
                   "updated": updated, "rate_limited": state["rate_limited"],
                   "auth": bool(token)}
        if state["remaining"] is not None:
            summary["rate_limit_remaining"] = state["remaining"]
        if state["reset_at"] is not None:
            summary["rate_limit_reset"] = state["reset_at"]
        if state["failed"]:
            summary["error"] = state["failed"]
        self.recompute_scores()
        return summary

    def reclassify(self) -> dict:
        """Re-run the keyword taxonomy over existing rows currently in 'other' (and legacy empties)."""
        rows = self.db.execute(
            "SELECT r.id, r.title, r.description, COALESCE((SELECT section FROM occurrences o "
            "WHERE o.resource_id=r.id AND o.section!='' ORDER BY o.source LIMIT 1),'') AS section, "
            "COALESCE((SELECT source FROM occurrences o WHERE o.resource_id=r.id ORDER BY o.source LIMIT 1),'') AS source "
            "FROM resources r WHERE r.category IN ('', 'other')").fetchall()
        before = len(rows)
        moved: dict[str, int] = {}
        with self.db:
            for row in rows:
                new_category = classify(row["section"], row["source"], row["title"], row["description"] or "")
                if new_category != "other":
                    self.db.execute("UPDATE resources SET category=? WHERE id=?", (new_category, row["id"]))
                    moved[new_category] = moved.get(new_category, 0) + 1
        return {"scanned": before, "moved": sum(moved.values()), "by_category": moved}

    def count(self) -> int:
        return self.db.execute("SELECT count(*) FROM resources").fetchone()[0]

    def check(self, limit: int = 200, workers: int = 8, timeout: float = 8.0,
              delay: float = 0.5, source: str = "") -> dict:
        """Probe resource URLs (HEAD then GET) and record status/checked_at."""
        limit = max(1, min(int(limit), 20000))
        workers = max(1, min(int(workers), 32))
        if source:
            rows = self.db.execute(
                "SELECT r.id, r.url FROM resources r WHERE r.id IN "
                "(SELECT resource_id FROM occurrences WHERE source=?) "
                "ORDER BY COALESCE(r.checked_at, 0) ASC, r.source_count DESC LIMIT ?",
                (source, limit)).fetchall()
        else:
            rows = self.db.execute(
                "SELECT id, url FROM resources ORDER BY COALESCE(checked_at, 0) ASC, source_count DESC LIMIT ?",
                (limit,)).fetchall()
        if not rows:
            return {"checked": 0, "ok": 0, "dead": 0, "unknown": 0, "elapsed_seconds": 0}
        lock = threading.Lock()
        next_slot: dict[str, float] = {}

        def worker(row):
            host = (urlsplit(row["url"]).hostname or "").lower()
            while True:
                with lock:
                    now = time.monotonic()
                    wait = next_slot.get(host, 0.0) - now
                    if wait <= 0:
                        next_slot[host] = now + delay
                        break
                time.sleep(min(wait, 0.25))
            probed = probe_url(row["url"], timeout=timeout)
            if len(probed) == 3:
                status, code, reason = probed
            else:
                status, code = probed[:2]
                reason = http_reason(code)
            return row["id"], status, code, reason

        started = time.time()
        results = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for result in pool.map(worker, rows):
                results.append(result)
        stamp = int(time.time())
        counts = {"ok": 0, "dead": 0, "unknown": 0}
        reasons: dict[str, int] = {}
        with self.db:
            for rid, status, code, reason in results:
                counts[status] = counts.get(status, 0) + 1
                reasons[reason] = reasons.get(reason, 0) + 1
                self.db.execute("UPDATE resources SET status=?, checked_at=?, check_reason=? WHERE id=?",
                                (status, stamp, reason, rid))
        self.recompute_scores()
        return {"checked": len(results), "ok": counts["ok"], "dead": counts["dead"],
                "unknown": counts["unknown"], "reasons": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
                "elapsed_seconds": round(time.time() - started, 1),
                "workers": workers, "timeout": timeout, "delay": delay}

    def cache_get(self, key: str):
        try:
            row = self.db.execute("SELECT payload, cached_at FROM cache_entries WHERE key=?", (key,)).fetchone()
        except sqlite3.OperationalError:
            return None
        if not row:
            return None
        try:
            return {"payload": json.loads(row["payload"]), "cached_at": row["cached_at"]}
        except ValueError:
            return None

    def cache_put(self, key: str, payload) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO cache_entries(key, payload, cached_at) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET payload=excluded.payload, cached_at=excluded.cached_at",
                (key, json.dumps(payload, ensure_ascii=False), int(time.time())))

    def recompute_scores(self, now: float | None = None) -> dict:
        """Recompute the stored 0-100 quality score for every resource."""
        stamp = time.time() if now is None else float(now)
        rows = self.db.execute(
            "SELECT id, title, description, category, free_tier, requires_card, status, checked_at, "
            "github_stars, license, last_commit, source_count, broken_reports FROM resources").fetchall()
        updates = []
        values = []
        for row in rows:
            score = score_resource(row, now=stamp)
            updates.append((score, row["id"]))
            values.append(score)
        if updates:
            with self.db:
                self.db.executemany("UPDATE resources SET score=? WHERE id=?", updates)
        return {"updated": len(updates), "scored": sum(1 for v in values if v > 0),
                "average": round(sum(values) / len(values), 1) if values else 0,
                "max": max(values) if values else 0}

    def rankings(self, limit: int = 50) -> dict:
        """Quality leaderboards over the stored score column (blocked content excluded)."""
        limit = max(1, min(int(limit), 200))
        rows = self.db.execute(
            "SELECT r.id, r.title, r.url, r.description, r.category, r.score, r.source_count, "
            "r.github_stars, r.status, r.check_reason, r.license, r.free_tier, r.requires_card, "
            "r.checked_at, r.first_seen, r.last_seen, r.last_commit, r.broken_reports, "
            "GROUP_CONCAT(o.source) AS sources FROM resources r "
            "JOIN occurrences o ON o.resource_id=r.id GROUP BY r.id").fetchall()

        def item(row):
            sources = sorted({s for s in (row["sources"] or "").split(",") if s})
            return {
                "id": row["id"], "title": row["title"], "url": row["url"],
                "description": row["description"] or "", "category": row["category"] or "other",
                "score": round(float(row["score"] or 0), 1), "source_count": row["source_count"],
                "github_stars": row["github_stars"], "status": row["status"] or "unknown",
                "license": row["license"] or "", "sources": sources,
                "first_seen": row["first_seen"], "last_seen": row["last_seen"],
                "broken_reports": row["broken_reports"] or 0,
            }

        eligible = [item(r) for r in rows
                    if not is_blocked_for_ranking(r["title"], r["description"] or "", r["category"] or "")]
        overall = sorted(eligible, key=lambda x: (-x["score"], -x["source_count"],
                                                   -(x["github_stars"] or -1), x["title"].lower()))[:limit]
        by_category: dict[str, list[dict]] = {}
        for entry in sorted(eligible, key=lambda x: (-x["score"], -x["source_count"],
                                                     x["title"].lower())):
            bucket = by_category.setdefault(entry["category"], [])
            if len(bucket) < 5:
                bucket.append(entry)
        most_sources = sorted(eligible, key=lambda x: (-x["source_count"], -x["score"],
                                                       -(x["github_stars"] or -1),
                                                       x["title"].lower()))[:20]
        newest = sorted(eligible, key=lambda x: (-(x["first_seen"] or 0), -x["score"],
                                                 x["title"].lower()))[:20]
        return {"overall": overall, "by_category": by_category,
                "most_sources": most_sources, "newest": newest, "eligible": len(eligible)}

    def feedback_record(self, key: str) -> dict | None:
        row = self.db.execute("SELECT * FROM feedback WHERE key=?", (key,)).fetchone()
        return dict(row) if row else None

    def apply_feedback(self, feedback: dict, recompute: bool = True) -> dict:
        """Apply one parsed issue form idempotently: submit -> community resource, broken -> flag."""
        kind = feedback.get("kind")
        url = canonicalize(feedback.get("url", ""))
        if kind not in ("submit", "broken"):
            raise ValueError("未知的反馈类型")
        if not url:
            raise ValueError("反馈缺少有效的资源链接")
        key = hashlib.sha256(f"{kind}|{url}".encode()).hexdigest()[:24]
        existing = self.feedback_record(key)
        if existing:
            return {"action": "duplicate", "kind": kind, "key": key, "url": url,
                    "resource_id": existing["resource_id"], "issue_ref": existing["issue_ref"]}
        issue_ref = (feedback.get("ref") or "")[:300]
        payload = json.dumps({k: v for k, v in feedback.items() if k != "ref"}, ensure_ascii=False)
        stamp = int(time.time())
        if kind == "submit":
            had = self.db.execute("SELECT id FROM resources WHERE url=?", (url,)).fetchone() is not None
            title = (feedback.get("title") or "").strip() or urlsplit(url).hostname or url
            description = (feedback.get("description") or feedback.get("symptom") or "").strip()
            category = (feedback.get("category") or "").strip()
            if category not in TAXONOMY:
                category = ""
            origin = (feedback.get("origin") or issue_ref or "GitHub Issue").strip()
            with self.db:
                self.add({
                    "title": title, "url": url, "description": description, "category": category,
                    "free_tier": feedback.get("free_tier") or "", "source": COMMUNITY_SOURCE,
                    "section": "社区提交", "origin": origin, "raw_title": title,
                }, origin=origin)
                rid = self.db.execute("SELECT id FROM resources WHERE url=?", (url,)).fetchone()[0]
                self.db.execute(
                    "INSERT INTO feedback(key, kind, url, resource_id, issue_ref, payload, created_at) "
                    "VALUES(?,?,?,?,?,?,?)", (key, kind, url, rid, issue_ref, payload, stamp))
            if recompute:
                self.recompute_scores()
            return {"action": "updated" if had else "created", "kind": kind, "key": key,
                    "url": url, "resource_id": rid, "title": title}
        row = self.db.execute("SELECT id, status, broken_reports FROM resources WHERE url=?", (url,)).fetchone()
        reports = 0
        with self.db:
            if row:
                new_status = row["status"] if row["status"] == "dead" else "reported_broken"
                self.db.execute(
                    "UPDATE resources SET broken_reports=COALESCE(broken_reports,0)+1, status=? WHERE id=?",
                    (new_status, row["id"]))
                rid = row["id"]
                reports = int(row["broken_reports"] or 0) + 1
                action = "marked_broken"
            else:
                rid = ""
                action = "not_indexed"
            self.db.execute(
                "INSERT INTO feedback(key, kind, url, resource_id, issue_ref, payload, created_at) "
                "VALUES(?,?,?,?,?,?,?)", (key, kind, url, rid, issue_ref, payload, stamp))
        if recompute:
            self.recompute_scores()
        return {"action": action, "kind": kind, "key": key, "url": url, "resource_id": rid,
                "symptom": feedback.get("symptom") or "", "broken_reports": reports}

    def _revert_feedback(self, row) -> None:
        """撤销一条不再存在于账本里的反馈（账本被删除的条目 / 清理测试数据）。"""
        rid = row["resource_id"] or ""
        with self.db:
            if row["kind"] == "submit" and rid:
                self.db.execute("DELETE FROM occurrences WHERE resource_id=? AND source=?",
                                (rid, COMMUNITY_SOURCE))
                remaining = self.db.execute(
                    "SELECT count(*) FROM occurrences WHERE resource_id=?", (rid,)).fetchone()[0]
                if remaining == 0:
                    self.db.execute("DELETE FROM resources WHERE id=?", (rid,))
                else:
                    self.db.execute("UPDATE resources SET source_count=? WHERE id=?", (remaining, rid))
            elif row["kind"] == "broken" and rid:
                res = self.db.execute("SELECT status, broken_reports FROM resources WHERE id=?",
                                      (rid,)).fetchone()
                if res:
                    reports = max(0, int(res["broken_reports"] or 0) - 1)
                    status = res["status"]
                    if status == "reported_broken" and reports == 0:
                        status = "unknown"
                    self.db.execute("UPDATE resources SET broken_reports=?, status=? WHERE id=?",
                                    (reports, status, rid))
            self.db.execute("DELETE FROM feedback WHERE key=?", (row["key"],))

    def apply_ledger(self, entries: list[dict] | None = None, prune: bool = True) -> dict:
        """以版本控制的 data/feedback.json 账本为准对齐 DB：补齐缺失条目，删除账本里已撤销的反馈。"""
        if entries is None:
            entries = load_ledger()
        keys = set()
        applied = 0
        for entry in entries:
            kind = entry.get("kind")
            url = canonicalize(entry.get("url") or "")
            if kind not in ("submit", "broken") or not url:
                continue
            key = hashlib.sha256(f"{kind}|{url}".encode()).hexdigest()[:24]
            keys.add(key)
            if self.feedback_record(key):
                continue
            payload = {name: entry.get(name) or "" for name in LEDGER_FIELDS}
            payload.update({"kind": kind, "url": url, "ref": entry.get("ref") or ""})
            try:
                self.apply_feedback(payload, recompute=False)
                applied += 1
            except ValueError:
                continue
        pruned = 0
        if prune:
            for row in self.db.execute("SELECT key, kind, resource_id FROM feedback").fetchall():
                if row["key"] not in keys:
                    self._revert_feedback(row)
                    pruned += 1
        if applied or pruned:
            self.recompute_scores()
        return {"applied": applied, "pruned": pruned, "entries": len(keys)}

    def search(self, query: str = "", source: str = "", limit: int = 10,
               category: str = "", status: str = "", sort: str = "relevance",
               offset: int = 0) -> list[dict]:
        ranked = self.search_ranked(query, source, category=category, status=status, sort=sort)
        limit = min(max(1, int(limit)), 100)
        offset = max(0, int(offset or 0))
        return ranked[offset:offset + limit]

    def search_page(self, query: str = "", source: str = "", limit: int = 20, offset: int = 0,
                    category: str = "", status: str = "", sort: str = "relevance") -> dict:
        """Paginated search that also reports the total match count."""
        ranked = self.search_ranked(query, source, category=category, status=status, sort=sort)
        limit = min(max(1, int(limit)), 100)
        offset = max(0, int(offset or 0))
        return {"total": len(ranked), "limit": limit, "offset": offset, "results": ranked[offset:offset + limit]}

    def search_ranked(self, query: str = "", source: str = "", category: str = "",
                      status: str = "", sort: str = "relevance") -> list[dict]:
        query = (query or "").strip()[:140]
        category = (category or "").strip()
        status = (status or "").strip()
        sort = (sort or "relevance").strip().lower()
        if not query and not (category or status or source):
            return []
        terms = _query_terms(query) if query else []
        fts_ids = []
        if self.fts and query:
            tokens = [t for t in terms if not re.search(r"[\u4e00-\u9fff]", t)][:8]
            if tokens:
                expr = " OR ".join('"' + t.replace('"', '') + '"' for t in tokens)
                try:
                    fts_ids = [r[0] for r in self.db.execute(
                        "SELECT resources.id FROM resources_fts JOIN resources ON resources.rowid=resources_fts.rowid WHERE resources_fts MATCH ? LIMIT 200", (expr,))]
                except sqlite3.OperationalError:
                    fts_ids = []
        rows = []
        if terms:
            conds = []
            params = []
            for term in terms:
                like = "%" + term.replace("%", "\\%").replace("_", "\\_") + "%"
                conds.append("(r.title LIKE ? ESCAPE '\\' OR r.description LIKE ? ESCAPE '\\' OR r.category LIKE ? ESCAPE '\\')")
                params.extend([like, like, like])
            sql = ("SELECT r.*, GROUP_CONCAT(o.source) AS sources "
                   "FROM resources AS r JOIN occurrences AS o ON o.resource_id=r.id "
                   "WHERE (" + " OR ".join(conds) + ") GROUP BY r.id LIMIT 3000")
            rows = self.db.execute(sql, params).fetchall()
        else:
            rows = self.db.execute(
                "SELECT r.*, GROUP_CONCAT(o.source) AS sources "
                "FROM resources AS r JOIN occurrences AS o ON o.resource_id=r.id GROUP BY r.id LIMIT 3000").fetchall()
        ids = {r["id"] for r in rows}
        if fts_ids:
            for step in range(0, len(fts_ids), 90):
                sub = fts_ids[step:step + 90]
                q = ",".join("?" * len(sub))
                more = self.db.execute(
                    f"SELECT r.*, GROUP_CONCAT(o.source) sources FROM resources r "
                    f"JOIN occurrences o ON o.resource_id=r.id WHERE r.id IN ({q}) GROUP BY r.id", sub).fetchall()
                for r in more:
                    if r["id"] not in ids:
                        rows.append(r)
                        ids.add(r["id"])
        lower_query = query.lower()
        found = []
        fields = ("title", "url", "description", "category", "status", "checked_at", "check_reason",
                  "github_stars", "license", "last_commit", "free_tier", "requires_card", "source_count", "last_seen",
                  "score", "broken_reports")
        for row in rows:
            sources = sorted(set(s for s in (row["sources"] or "").split(",") if s))
            if source and source not in sources:
                continue
            if category and row["category"] != category:
                continue
            if status and row["status"] != status:
                continue
            obj = {k: row[k] for k in fields}
            obj["sources"] = sources
            title_lower = row["title"].lower()
            target = (row["title"] + " " + row["description"] + " " + row["category"]).lower()
            url_lower = row["url"].lower()
            score = 0
            for term in terms:
                if term in title_lower:
                    score += 4
                elif term in target:
                    score += 1
                elif term in url_lower:
                    score += 1
            if lower_query and lower_query in title_lower:
                score += 8
            elif lower_query and lower_query in target:
                score += 3
            score += 2 * min(len(sources) - 1, 3)
            if row["status"] == "dead":
                score -= 6
            quality = score_resource(row)
            obj["score"] = quality
            obj["_score"] = score
            obj["_kw"] = score
            found.append(obj)
        if sort == "stars":
            found.sort(key=lambda x: (-(x["github_stars"] if x["github_stars"] is not None else -1), -x["_score"], x["title"].lower()))
        elif sort == "sources":
            found.sort(key=lambda x: (-x["source_count"], -x["_score"], x["title"].lower()))
        elif sort == "recent":
            found.sort(key=lambda x: (-x["last_seen"], -x["_score"], x["title"].lower()))
        elif sort == "title":
            found.sort(key=lambda x: (x["title"].lower(), -x["_score"]))
        elif sort == "score":
            found.sort(key=lambda x: (-x["score"], -x["_score"], x["title"].lower()))
        else:
            # Default relevance blends keyword relevance with the 0-100 quality score,
            # and always demotes dead links below live matches.
            found.sort(key=lambda x: (1 if x["status"] == "dead" else 0,
                                      -(x["_kw"] * 4 + x["score"]), x["title"].lower()))
        for row in found:
            row.pop("_score", None)
            row.pop("_kw", None)
        return found

    def inspect(self, identifier: str) -> dict:
        normalized = canonicalize(identifier)
        row = self.db.execute("SELECT * FROM resources WHERE url=?", (normalized,)).fetchone() if normalized else None
        if not row and identifier and "://" not in identifier and len(identifier) <= 64:
            row = self.db.execute("SELECT * FROM resources WHERE id=?", (identifier.strip(),)).fetchone()
        if not row:
            return {"found": False, "url": normalized or identifier, "note": "Not indexed; no safety or availability judgment"}
        sources = [dict(x) for x in self.db.execute(
            "SELECT source,origin,section,raw_title FROM occurrences WHERE resource_id=? ORDER BY source", (row['id'],))]
        return {
            "found": True, "id": row['id'], "title": row['title'], "url": row['url'], "description": row['description'],
            "category": row['category'], "free_tier": row['free_tier'], "requires_card": row['requires_card'],
            "status": row['status'], "checked_at": row['checked_at'], "check_reason": row['check_reason'],
            "github_stars": row['github_stars'],
            "license": row['license'], "last_commit": row['last_commit'], "source_count": row['source_count'],
            "score": score_resource(row), "broken_reports": row['broken_reports'] or 0,
            "first_seen": row['first_seen'], "last_seen": row['last_seen'],
            "provenance": sources, "verified_safe": None, "open_source": None, "reachable": None,
        }

    def status(self) -> dict:
        runs = {r['source']: dict(r) for r in self.db.execute("SELECT * FROM source_runs")}
        counts = {r['source']: r['c'] for r in self.db.execute("SELECT source, count(*) c FROM occurrences GROUP BY source")}
        return {"db": str(self.path), "resources": self.count(), "available_sources": list(SOURCES),
                "taxonomy": list(TAXONOMY), "sources": runs, "source_counts": counts,
                "notes": "Indexes are descriptive; no resource safety or copyright endorsement."}

    def stats(self) -> dict:
        categories = {r["category"]: r["c"] for r in self.db.execute(
            "SELECT category, count(*) c FROM resources GROUP BY category ORDER BY c DESC")}
        statuses = {r["status"]: r["c"] for r in self.db.execute(
            "SELECT status, count(*) c FROM resources GROUP BY status ORDER BY c DESC")}
        runs = [dict(r) for r in self.db.execute(
            "SELECT source, updated, imported, error FROM source_runs ORDER BY source")]
        occurrences = self.db.execute("SELECT count(*) FROM occurrences").fetchone()[0]
        checked = self.db.execute("SELECT count(*) FROM resources WHERE checked_at IS NOT NULL").fetchone()[0]
        last_checked = self.db.execute("SELECT max(checked_at) FROM resources").fetchone()[0]
        with_stars = self.db.execute("SELECT count(*) FROM resources WHERE github_stars IS NOT NULL").fetchone()[0]
        score_row = self.db.execute(
            "SELECT count(*) FILTER (WHERE score > 0) AS scored, avg(score) AS avg_score, "
            "max(score) AS max_score FROM resources").fetchone()
        reported = self.db.execute(
            "SELECT count(*) FROM feedback WHERE kind='broken'").fetchone()[0]
        broken_resources = self.db.execute(
            "SELECT count(*) FROM resources WHERE broken_reports > 0").fetchone()[0]
        last_sync = max((r["updated"] or 0 for r in runs), default=0)
        return {"resources": self.count(), "occurrences": occurrences, "sources": len(SOURCES),
                "categories": categories, "statuses": statuses, "checked": checked,
                "last_checked": last_checked, "with_stars": with_stars,
                "scored": score_row["scored"], "avg_score": round(score_row["avg_score"] or 0, 1),
                "max_score": round(score_row["max_score"] or 0, 1),
                "broken_reports": reported, "broken_resources": broken_resources,
                "last_sync": last_sync or None, "source_runs": runs,
                "notes": "Indexes are descriptive; no resource safety or copyright endorsement."}

    def sources_overview(self) -> list[dict]:
        counts = {r["source"]: r["c"] for r in self.db.execute(
            "SELECT source, count(*) c FROM occurrences GROUP BY source")}
        runs = {r["source"]: dict(r) for r in self.db.execute("SELECT * FROM source_runs")}
        rows = []
        for name in SOURCES:
            run = runs.get(name, {})
            rows.append({"source": name, "origin": SOURCES[name], "kind": SOURCE_KINDS.get(name, ""),
                         "resources": counts.get(name, 0), "updated": run.get("updated"),
                         "imported": run.get("imported", 0), "error": run.get("error", "")})
        return rows
