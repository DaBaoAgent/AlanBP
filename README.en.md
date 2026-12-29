# Resource Radar

**Great tools are everywhere. Finding them shouldn't be a scavenger hunt.**

FMHY, Awesome Lists, self-hosted software, free developer services, userscript collections — some of the best finds live in curated directories that don't always surface in a normal web search.

**Resource Radar brings those directories into a searchable local index and exposes them to your AI agents through MCP.** One search, multiple sources, with links back to where every result came from.

[简体中文](README.md) · [Live site](https://dabaoagent.github.io/AlanBP/) · [Get started](#get-started) · [Connect your agent](#connect-your-agent)

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-333333)
![SQLite](https://img.shields.io/badge/Local_Index-SQLite-003B57?logo=sqlite&logoColor=white)

## What can it find?

| Looking for… | Where it looks |
| --- | --- |
| Useful free tools and lesser-known websites | **FMHY** |
| Curated collections of projects | **Awesome Lists** |
| Software you can run yourself | **Awesome Selfhosted** |
| Free APIs and developer services | **Free for Dev** |
| Browser-enhancing userscripts | **Awesome Userscripts**, plus a live **Greasy Fork** API attempt |

Ask your agent: *“Find a self-hosted AI knowledge base”*, *“Look for YouTube userscripts”*, or *“Show me free developer APIs.”* Resource Radar provides relevant starting points and provenance for further research.

## How it works

`Your idea → Curated directories → Local SQLite search & deduplication → Source links → MCP agent`

- **Local-first indexing** powered by SQLite FTS5, with substring fallback.
- **28 directory inputs** with URL deduplication, source filtering, link health checks, and sync history.
- **Eight MCP tools** for discovery, script lookups, comparisons, and index maintenance — over stdio or streamable HTTP.
- **Practical results:** the latest local sync on **2026-12-28 indexed 59,018 unique links** (60,819 source occurrences) across 28 curated directories; `other` is only 758 items (1.3%) of the 19 taxonomy categories. Counts vary as sources change.

Search for **Ollama** to see results attributed to both FMHY and Awesome Selfhosted. Search for **YouTube** inside `awesome_userscripts` to discover browser scripts in the local index.

## Get started

Python 3.11+ and Git are required. Example for Windows PowerShell:

```powershell
git clone https://github.com/DaBaoAgent/AlanBP.git
cd AlanBP

py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .

$env:RESOURCE_RADAR_DB = (Join-Path (Get-Location) 'data\index.sqlite3')
.\.venv\Scripts\resource-radar.exe sync
.\.venv\Scripts\resource-radar.exe search "Ollama"
.\.venv\Scripts\resource-radar.exe search "YouTube" --source awesome_userscripts
```

Check the index or run the test suite:

```powershell
.\.venv\Scripts\resource-radar.exe status
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Without `RESOURCE_RADAR_DB`, the database defaults to `ResourceRadar/index.sqlite3` under the user's local app-data directory (or the available local fallback). Run `sync` before your first search.

Data-quality maintenance commands (all incremental and repeatable):

```powershell
# Re-run keyword classification over `other` rows (also runs automatically after sync)
.\.venv\Scripts\resource-radar.exe reclassify
# Batch-fill GitHub stars / license / last commit (GITHUB_TOKEN raises the limit from 60/h to 5,000/h)
.\.venv\Scripts\resource-radar.exe enrich --limit 1500 --workers 4
# Rolling link checks; unknown rows store a check_reason (timeout / dns / connection / http_403 / http_5xx)
.\.venv\Scripts\resource-radar.exe check --limit 1500 --workers 12 --timeout 8
```

## Public delivery: static site, read-only API, remote MCP

```powershell
# Static, offline-searchable site (Chinese UI) -> dist/
.\.venv\Scripts\resource-radar.exe build-site --out dist
.\.venv\Scripts\python.exe -m http.server 8899 --bind 127.0.0.1 --directory dist

# Read-only JSON API on the standard library http.server
.\.venv\Scripts\resource-radar.exe serve --host 127.0.0.1 --port 8765

# MCP over streamable HTTP (same eight tools; stdio is unchanged)
.\.venv\Scripts\resource-radar.exe mcp-http --host 127.0.0.1 --port 8000
.\.venv\Scripts\resource-radar.exe serve --port 8765 --mcp --mcp-port 8766
```

- **Static site**: `index.html` search (Chinese keywords, category/source/status filters, sort by relevance/score/stars/sources/title), `rankings.html` quality leaderboards (top 50 overall, top 5 per category, most sources, newest), `cat/` and `src/` pages, one detail page per resource under `r/` (with score and "report broken" / "submit resource" issue links), chunked `data/shard-XX.json` index (including `score`), and a static JSON snapshot under `api/` (`stats.json`, `sources.json`, `categories.json`, `category/<slug>.json`, `rankings.json`).
- **Hosting**: live site <https://dabaoagent.github.io/AlanBP/> (repository `DaBaoAgent/AlanBP`). Push to `main` (or run the workflow manually) and `.github/workflows/pages.yml` runs tests → restores the index cache → `sync --enrich 1500` → rolling `check --limit 300` → `build-site` → saves the index cache → deploys to GitHub Pages once Settings → Pages uses GitHub Actions. `.github/workflows/sync.yml` runs daily restore → `sync --enrich 1000` → `check --limit 1500` → save, and uploads `sync-report / check-report / status-report` artifacts. Both workflows share one SQLite cache (`actions/cache`, key `resource-radar-db-<run_id>-<run_attempt>`, `restore-keys: resource-radar-db-`), so check results and GitHub metadata accumulate across runs and self-heal from an empty index if the cache is lost. The index is ~51 MB raw (~20 MB gzip), well under the 10 GB cache cap. Alternatively copy `dist/` to any static host.
- **Link status**: `dead` links are downranked in default search and badged in the UI; the hero shows the number of probed resources plus the latest check date, and cards/detail pages show the last check date and reason (`timeout`, `dns`, `http_403`, …).
- **JSON API**: `GET /api/search` (`q`, `source`, `category`, `status` = ok/dead/unknown/reported_broken, `sort` = relevance/score/stars/sources/recent/title, `limit`, `offset`), `GET /api/resource` (`url` or `id`), `GET /api/stats` (includes `scored / avg_score / max_score`), `GET /api/sources`, `GET /api/health`. CORS `*` and a per-IP sliding-window rate limit (120 requests/minute by default, 429 with `Retry-After`).
- **Remote MCP**: endpoint `http://127.0.0.1:8000/mcp` (stateless, JSON responses) and `GET /health` (always open for probes). Set `RESOURCE_RADAR_MCP_TOKEN` (or pass `--token` / `--mcp-token`) to require `Authorization: Bearer <token>` on every route except `/health`; missing or wrong tokens get `401` with `WWW-Authenticate: Bearer`. Without a token the server stays open for local use and logs a notice at startup. Example remote client: `{"mcpServers": {"resource-radar": {"url": "https://your-host/mcp", "headers": {"Authorization": "Bearer <token>"}}}}`. For public deployments always enable the token and put the service behind an HTTPS reverse proxy (Nginx / Caddy / Cloudflare Tunnel) that forwards the `Authorization` header.

## Quality score (0–100) and leaderboards

Every resource gets a `score` (implemented in `src/resource_radar/score.py`; the rules are also in its module docstring). Components are summed, penalties applied, then clamped to 0–100:

| Component | Max | Rule |
| --- | --- | --- |
| Base | 5 | Every indexed resource |
| GitHub Stars | 25 | 0 when unknown; otherwise `min(25, 5 × log10(stars + 1))` (log scale: ~5 at 10 stars, ~15 at 1k, ~25 at 100k) |
| Multi-source | 20 | `min(20, 4 × source_count)` |
| Link status | 15 | `ok` 15 / `unknown` 8 (neutral) / `reported_broken` 4 / `dead` 0 |
| Metadata | 20 | license +6, free-tier note +5, description ≥ 20 chars +4, requires_card known +2, last commit +3 |
| Activity | 15 | last commit ≤90d +9 / ≤365d +5 / ≤730d +2; last probe ≤90d +6 / ≤365d +3 |
| Penalties | — | `dead` −15, `reported_broken` −6, −2 per broken report (max −8) |

- Scores are recomputed and stored on `sync / check / enrich / feedback / score` and `build-site`; `resource-radar score` prints the top-N preview.
- Default search blends `keyword relevance × 4 + score` and always places `dead` links below live matches; `sort=score` (CLI / API / MCP / static site) sorts by quality directly.
- `rankings.html` lists top 50 overall, top 5 per category, top 20 by source count and top 20 newest, and `api/rankings.json` exposes the same data. `/api/stats` reports score coverage.
- Non-compliant topics (pirated streaming, gpt4free-style reverse-engineered APIs) are filtered out of the leaderboards by keyword.

## Crowdsourced submissions and broken-link reports

Two GitHub Issue Forms live in `.github/ISSUE_TEMPLATE/`: `submit-resource.yml` (name, URL, category, one-line description, free-tier note, optional origin) and `report-broken.yml` (URL, symptom). Every detail page links to prefilled issues (`issues/new?template=...&title=...&url=...&body=...`).

### Automatic ingestion (default)

`.github/workflows/feedback.yml` listens on `issues: [opened]` only (Issue Forms apply their `submission` / `broken` labels at creation time, and listening on `opened` avoids the `opened` + `labeled` double run racing on the same concurrency group) and only handles form issues labelled `submission` / `broken` (or titled with `[提交资源]` / `[失效反馈]`); plain issues are skipped and issues already carrying the `ingested` label are never processed. The job:

1. checks out the repo, runs `pip install -e .`, and restores the `resource-radar-db-` index cache read-only with `actions/cache/restore` — this workflow never writes the cache, so it no longer competes with `pages.yml` / `sync.yml` over writable state;
2. aligns the DB with the version-controlled feedback ledger `data/feedback.json` (replaying earlier submissions and broken flags), then parses the current issue;
3. reads the issue event JSON from `github.event_path` (never interpolating issue text into a shell) and runs `resource-radar ingest --issue-json <file> --ledger data/feedback.json`, which parses the form, writes the index idempotently, appends the feedback to the ledger and renders a reply comment;
4. commits and pushes `data/feedback.json` to `main` when the ledger changed, then comments the outcome (`created` / `updated` / `duplicate` / `marked_broken` / `not_indexed`, or an error hint on invalid input) and labels + closes processed issues;
5. runs `gh workflow run pages.yml` when the ledger changed (pushes made with `GITHUB_TOKEN` do not trigger push workflows); the pages run restores the cache, re-applies the ledger to the DB and rebuilds the site — even if the cache is overwritten, the ledger is re-applied on every `sync` / `build-site`.

**Why a ledger**: the index database only lives in the Actions cache, and concurrent workflows restoring/saving it overwrite each other (an older cache finishing later saves the newest key and wipes freshly ingested feedback). Keeping community submissions and broken reports in the repo-tracked `data/feedback.json` (`key / kind / url / created_at / ref` plus the form fields, de-duplicated by `sha256(kind|url)[:24]`) makes feedback traceable source-of-truth state: `resource-radar sync` and `build-site` call `Catalog.apply_ledger()`, which idempotently re-applies entries and reverts feedback removed from the ledger (to clean up a test entry, delete it from the ledger and the next sync rolls the DB back).

Permissions: `contents: write` (ledger commit), `issues: write` (comment/label/close) and `actions: write` (dispatch pages). Issue content is treated as untrusted input: links must be http/https, at most 2048 characters, with no whitespace or control characters, and all fields are truncated before storing. For a manual retry, run `Ingest feedback issues` via `workflow_dispatch` with an `issue_number` (passes `--force` to bypass the `ingested` gate).

Cleaning a test feedback entry:

```powershell
resource-radar ledger remove --url https://example.com/alanbp-smoke-test
resource-radar sync        # or wait for the next CI sync / pages run to revert the stale DB feedback
```

### Manual fallback (local)

Issues can still be exported and ingested locally (pass `--ledger` so the ledger is updated too, then commit `data/feedback.json`):

```powershell
gh issue view 123 --repo DaBaoAgent/AlanBP --json title,body,labels,url > issue.json
.\.venv\Scripts\resource-radar.exe feedback --issue-json issue.json --ledger data/feedback.json
```

- Submissions are added under the `community` source; replaying the same issue returns `duplicate` and creates nothing twice.
- Broken reports flip the resource to `reported_broken` and bump `broken_reports` once per issue (unknown URLs are only logged in the `feedback` table).
- All reports are stored in the `feedback` table; `--form submit|broken` forces the kind (auto-detected from title, labels or fields by default).

## Connect your agent

Example **generic MCP client** configuration for a Windows installation (adjust paths and merge into your existing MCP configuration):

```json
{
  "mcpServers": {
    "resource-radar": {
      "command": "D:\\AgentData\\10_Workspaces\\resource-radar\\.venv\\Scripts\\python.exe",
      "args": ["-m", "resource_radar.server"],
      "env": {
        "RESOURCE_RADAR_DB": "D:\\AgentData\\10_Workspaces\\resource-radar\\data\\index.sqlite3"
      }
    }
  }
}
```

The MCP server uses local stdio. WAC-specific automatic registration is planned, not yet completed.

### MCP tools

| Tool | What it does |
| --- | --- |
| `search_resources` | Search indexed resources; filter by source/category/status, sort by relevance/score/stars/sources/recent/title |
| `search_userscripts` | Query Greasy Fork (cached when blocked), with local userscript-index fallback |
| `inspect_resource` | Look up resource details and provenance |
| `inspect_script` | Review script metadata and basic static warning signals |
| `compare_resources` | Compare indexed candidates side by side |
| `sync_sources` | Refresh selected directories (reclassifies, optional GitHub enrichment) |
| `source_status` | Inspect index size, sync timestamps, and errors |
| `check_resources` | Probe indexed links and record ok/dead/unknown with a reason |

The Greasy Fork API may return HTTP 403 on some networks; Resource Radar then serves the last cached result with its age, and falls back to the local userscript index (ScriptCat, OpenUserJS, GitHub script repos, Awesome Userscripts).

## What's next?

- Broaden metadata coverage: keep running `enrich` in CI with `GITHUB_TOKEN`.
- Roll link health checks across the full index, separating timeouts from definitive failures.
- Better Chinese search, grouping, and result ranking.
- Verified WAC integration and end-to-end agent workflows.

**Tell your agent what you want to do. Let it help you find the tools that already exist.**

## Source credits

Every resource retains its original source information. Scripts are never installed or executed by the indexer. Third-party catalogs follow their own licenses and terms; downloaded index data stays on your machine and isn't committed to this repository.

---

**Know a great directory we should index next? Open an Issue.**
