"""SQLite catalog and bounded, allowlisted imports of public resource indexes."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests

from .parsers import (
    TAXONOMY,
    canonicalize,
    classify,
    clean_section,
    parse_carrot,
    parse_chinese_indie_dev,
    parse_free_api_cn,
    parse_free_llm_apis,
    parse_freellm_apis,
    parse_hellogithub,
    parse_hellogithub_tar,
    parse_markdown,
    parse_mcp_servers,
    parse_public_apis,
    parse_selfhosted_tar,
    parse_student_resources,
)

DEFAULT_DB = Path(os.environ["RESOURCE_RADAR_DB"]) if os.environ.get("RESOURCE_RADAR_DB") else (Path(os.environ.get("LOCALAPPDATA") or os.environ.get("USERPROFILE") or os.getcwd()) / "ResourceRadar" / "index.sqlite3")
USER_AGENT = "ResourceRadar/0.1 (+https://github.com/lite-milkfrog/resource-radar; metadata indexing)"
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
}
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
}
PARSERS = {
    "public_apis": parse_public_apis,
    "mcp_servers": parse_mcp_servers,
    "free_llm_json": parse_free_llm_apis,
    "freellm_json": parse_freellm_apis,
    "chinese_indie_dev": parse_chinese_indie_dev,
    "free_api_cn": parse_free_api_cn,
    "carrot": parse_carrot,
    "student_resources": parse_student_resources,
}
CHINESE_INDIE_PAGES_PREFIX = "https://raw.githubusercontent.com/1c7/chinese-independent-developer/master/.github/pages/"
ALLOWED_PREFIXES = (CHINESE_INDIE_PAGES_PREFIX,)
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
}
OCCURRENCE_COLUMNS = {
    "section": "TEXT NOT NULL DEFAULT ''",
    "raw_title": "TEXT NOT NULL DEFAULT ''",
}


def _allowed(url: str) -> bool:
    if url in SOURCES.values():
        return True
    return url.startswith(ALLOWED_PREFIXES) and url.endswith(".md")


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
        category = item.get("category") or classify(section, source)
        title = (item.get("title") or "").strip()[:160] or urlsplit(url).hostname or url
        desc = (item.get("description") or "").strip()[:240]
        free_tier = (item.get("free_tier") or "").strip()[:240]
        requires_card = item.get("requires_card")
        status = (item.get("status") or "unknown")[:16]
        checked_at = item.get("checked_at")
        stars = item.get("github_stars")
        license_name = (item.get("license") or "").strip()[:80]
        last_commit = (item.get("last_commit") or "").strip()[:20]
        raw_title = (item.get("raw_title") or title)[:160]
        self.db.execute("""INSERT INTO resources(
                id,url,title,description,category,free_tier,requires_card,status,checked_at,
                github_stars,license,last_commit,source_count,first_seen,last_seen)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,0,?,?)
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
                github_stars=COALESCE(excluded.github_stars, resources.github_stars),
                license=CASE WHEN excluded.license!='' THEN excluded.license ELSE resources.license END,
                last_commit=CASE WHEN excluded.last_commit!='' THEN excluded.last_commit ELSE resources.last_commit END""",
            (rid, url, title, desc, category, free_tier, requires_card, status, checked_at,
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
        if kind == "chinese_indie_dev_pages":
            return self._fetch_chinese_indie_dev()
        text = fetch_text(SOURCES[name])
        if kind == "markdown":
            return list(parse_markdown(text, name))
        return list(PARSERS[kind](text, name))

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
        return result

    def enrich_github(self, limit: int = 200, token: str | None = None, timeout: int = 15) -> dict:
        """Fill github_stars/license/last_commit for unenriched GitHub repo links (bounded)."""
        limit = max(0, min(int(limit or 0), 5000))
        if not limit:
            return {"attempted": 0, "updated": 0, "note": "disabled"}
        token = os.environ.get("GITHUB_TOKEN", "") if token is None else token
        rows = self.db.execute(
            "SELECT id, url FROM resources WHERE github_stars IS NULL AND url LIKE 'https://github.com/%' "
            "ORDER BY last_seen DESC LIMIT ?", (limit,)).fetchall()
        headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        attempted = updated = 0
        rate_limited = False
        with self.db:
            for row in rows:
                parts = [p for p in urlsplit(row["url"]).path.split("/") if p]
                if len(parts) < 2 or parts[0].lower() in {"topics", "search", "orgs", "users", "sponsors", "marketplace"}:
                    continue
                repo = f"{parts[0]}/{parts[1].removesuffix('.git')}"
                attempted += 1
                try:
                    response = requests.get(f"https://api.github.com/repos/{repo}", timeout=timeout, headers=headers)
                except requests.RequestException as exc:
                    return {"attempted": attempted, "updated": updated, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
                if response.status_code in (403, 429):
                    rate_limited = True
                    break
                if response.status_code != 200:
                    continue
                try:
                    data = response.json()
                except ValueError:
                    continue
                if not isinstance(data, dict):
                    continue
                stars = data.get("stargazers_count")
                license_name = ((data.get("license") or {}).get("spdx_id") or "").strip()
                if license_name == "NOASSERTION":
                    license_name = ""
                pushed = (data.get("pushed_at") or "")[:10]
                self.db.execute("""UPDATE resources SET github_stars=COALESCE(?, github_stars),
                    license=CASE WHEN ?!='' THEN ? ELSE license END,
                    last_commit=CASE WHEN ?!='' THEN ? ELSE last_commit END WHERE id=?""",
                    (stars if isinstance(stars, int) else None, license_name, license_name,
                     pushed, pushed, row["id"]))
                updated += 1
        return {"attempted": attempted, "updated": updated, "rate_limited": rate_limited}

    def count(self) -> int:
        return self.db.execute("SELECT count(*) FROM resources").fetchone()[0]

    def search(self, query: str, source: str = "", limit: int = 10) -> list[dict]:
        query = query.strip()[:140]
        if not query:
            return []
        limit = min(max(1, int(limit)), 30)
        # FTS tokenization is poor for multi-character Chinese substring queries;
        # LIKE fallback is intentionally always included and de-duplicates URLs.
        fts_ids = []
        if self.fts:
            tokens = re.findall(r"[^\W_]+", query, flags=re.UNICODE)[:8]
            if tokens:
                expr = " OR ".join('"' + t.replace('"', '') + '"' for t in tokens)
                try:
                    fts_ids = [r[0] for r in self.db.execute(
                        "SELECT resources.id FROM resources_fts JOIN resources ON resources.rowid=resources_fts.rowid WHERE resources_fts MATCH ? LIMIT 120", (expr,))]
                except sqlite3.OperationalError:
                    fts_ids = []
        where = "%" + query.replace("%", "\\%").replace("_", "\\_") + "%"
        # Never interpolate SQL query content, only place-holders.
        sql = ("SELECT r.*, GROUP_CONCAT(o.source) AS sources "
               "FROM resources AS r JOIN occurrences AS o ON o.resource_id=r.id "
               "WHERE r.title LIKE ? OR r.description LIKE ? OR r.category LIKE ? "
               "GROUP BY r.id LIMIT 2000")
        rows = self.db.execute(sql, (where, where, where)).fetchall()
        ids = {r['id'] for r in rows}
        if fts_ids:
            for step in range(0, len(fts_ids), 90):
                sub = fts_ids[step:step + 90]
                q = ','.join('?' * len(sub))
                more = self.db.execute(f"SELECT r.*, GROUP_CONCAT(o.source) sources FROM resources r JOIN occurrences o ON o.resource_id=r.id WHERE r.id IN ({q}) GROUP BY r.id", sub).fetchall()
                for r in more:
                    if r['id'] not in ids:
                        rows.append(r)
                        ids.add(r['id'])
        words = [w.lower() for w in re.findall(r"[^\W_]+", query)][:8]
        found = []
        fields = ('title', 'url', 'description', 'category', 'status', 'github_stars', 'license',
                  'last_commit', 'free_tier', 'requires_card', 'source_count', 'last_seen')
        for row in rows:
            sources = sorted(set(row['sources'].split(',')))
            if source and source not in sources:
                continue
            obj = {k: row[k] for k in fields}
            obj['sources'] = sources
            target = (row['title'] + ' ' + row['description'] + ' ' + row['category']).lower()
            score = sum(4 if w in row['title'].lower() else 1 if w in target else 0 for w in words)
            if query.lower() in row['title'].lower():
                score += 6
            score += min(len(sources) - 1, 3)
            obj['_score'] = score
            found.append(obj)
        found.sort(key=lambda x: (-x['_score'], x['title'].lower()))
        for row in found[:limit]:
            row.pop('_score', None)
        return found[:limit]

    def inspect(self, url: str) -> dict:
        normalized = canonicalize(url)
        row = self.db.execute("SELECT * FROM resources WHERE url=?", (normalized,)).fetchone()
        if not row:
            return {"found": False, "url": normalized, "note": "Not indexed; no safety or availability judgment"}
        sources = [dict(x) for x in self.db.execute(
            "SELECT source,origin,section,raw_title FROM occurrences WHERE resource_id=? ORDER BY source", (row['id'],))]
        return {
            "found": True, "title": row['title'], "url": row['url'], "description": row['description'],
            "category": row['category'], "free_tier": row['free_tier'], "requires_card": row['requires_card'],
            "status": row['status'], "checked_at": row['checked_at'], "github_stars": row['github_stars'],
            "license": row['license'], "last_commit": row['last_commit'], "source_count": row['source_count'],
            "first_seen": row['first_seen'], "last_seen": row['last_seen'],
            "provenance": sources, "verified_safe": None, "open_source": None, "reachable": None,
        }

    def status(self) -> dict:
        runs = {r['source']: dict(r) for r in self.db.execute("SELECT * FROM source_runs")}
        counts = {r['source']: r['c'] for r in self.db.execute("SELECT source, count(*) c FROM occurrences GROUP BY source")}
        return {"db": str(self.path), "resources": self.count(), "available_sources": list(SOURCES),
                "taxonomy": list(TAXONOMY), "sources": runs, "source_counts": counts,
                "notes": "Indexes are descriptive; no resource safety or copyright endorsement."}
