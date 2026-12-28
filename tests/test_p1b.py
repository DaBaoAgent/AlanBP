"""Offline tests for P1b: static site build, read-only HTTP API and MCP over streamable HTTP."""

import contextlib
import io
import json
import socket
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from resource_radar import cli
from resource_radar.api import create_server
from resource_radar.catalog import SOURCES, Catalog
from resource_radar.site import build_site

FMHY_SAMPLE = (
    "# AI models\n"
    "- [Ollama](https://ollama.com/) - local AI models\n"
    "## Free APIs\n"
    "- [免费 API 示例](https://example.com/free-api) - 免费接口与配额\n"
)
AWESOME_SAMPLE = (
    "# Local LLM\n"
    "- [Ollama](https://ollama.com/) - run models locally\n"
)


def _seed(db_path: Path) -> Catalog:
    catalog = Catalog(db_path)
    catalog.import_markdown("fmhy", FMHY_SAMPLE)
    catalog.import_markdown("awesome", AWESOME_SAMPLE)
    with catalog.db:
        catalog.db.execute("UPDATE resources SET github_stars=12345, license='MIT', status='ok', "
                           "checked_at=1700000000 WHERE url='https://ollama.com/'")
    return catalog


def _http(url: str, method: str = "GET"):
    request = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read().decode("utf-8")
            return response.status, (json.loads(raw) if raw else {}), dict(response.headers)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, (json.loads(raw) if raw else {}), dict(exc.headers)


class SiteBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "index.sqlite3"
        self.catalog = _seed(self.db_path)
        self.ollama_id = self.catalog.inspect("https://ollama.com/")["id"]
        self.catalog.close()
        self.out = self.root / "dist"

    def tearDown(self):
        self.tmp.cleanup()

    def test_build_site_outputs(self):
        result = build_site(self.db_path, self.out)
        self.assertEqual(result["resources"], 2)
        self.assertEqual(result["detail_pages"], 2)
        self.assertEqual(result["shards"], 1)
        expected = [
            "index.html", "categories.html", "sources.html", "assets/style.css", "assets/app.js",
            "data/meta.json", "data/shard-00.json", "api/stats.json", "api/sources.json",
            "api/categories.json", "api/category/ai-models.json", "cat/ai-models.html",
            "src/fmhy.html", "src/awesome.html", f"r/{self.ollama_id}.html",
        ]
        for name in expected:
            self.assertTrue((self.out / name).is_file(), name)

        index = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn("资源雷达", index)
        self.assertIn("assets/app.js", index)
        detail = (self.out / f"r/{self.ollama_id}.html").read_text(encoding="utf-8")
        self.assertIn("Ollama", detail)
        self.assertIn("https://ollama.com/", detail)
        self.assertIn("12,345", detail)
        self.assertIn("AI models", detail)
        self.assertIn("FMHY", detail)
        self.assertIn("Awesome Lists", detail)
        self.assertIn("MIT", detail)

        meta = json.loads((self.out / "data/meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["resources"], 2)
        self.assertEqual(meta["shards"], ["shard-00.json"])
        self.assertEqual(len(meta["sources"]), len(SOURCES))
        shard = json.loads((self.out / "data/shard-00.json").read_text(encoding="utf-8"))
        self.assertEqual(len(shard["rows"]), 2)
        titles = {row[1] for row in shard["rows"]}
        self.assertEqual(titles, {"Ollama", "免费 API 示例"})

        stats = json.loads((self.out / "api/stats.json").read_text(encoding="utf-8"))
        self.assertEqual(stats["resources"], 2)
        api_sources = json.loads((self.out / "api/sources.json").read_text(encoding="utf-8"))
        self.assertEqual(api_sources["total"], len(SOURCES))
        category = json.loads((self.out / "api/category/ai-models.json").read_text(encoding="utf-8"))
        self.assertEqual(category["count"], 1)
        self.assertEqual(category["rows"][0][1], "Ollama")

        # Rebuilding over a marked site directory is allowed and clean.
        again = build_site(self.db_path, self.out)
        self.assertEqual(again["resources"], 2)

    def test_refuses_foreign_non_empty_directory(self):
        foreign = self.root / "foreign"
        foreign.mkdir()
        (foreign / "keep.txt").write_text("user data", encoding="utf-8")
        with self.assertRaises(ValueError):
            build_site(self.db_path, foreign)
        self.assertTrue((foreign / "keep.txt").is_file())

    def test_refuses_empty_index(self):
        empty_db = self.root / "empty.sqlite3"
        Catalog(empty_db).close()
        with self.assertRaises(ValueError):
            build_site(empty_db, self.root / "empty-dist")
        self.assertFalse((self.root / "empty-dist").exists())


class CliParserTests(unittest.TestCase):
    def test_sync_without_positional_sources_parses(self):
        parser = cli.build_parser()
        args = parser.parse_args(["sync", "--enrich", "0"])
        self.assertEqual(args.command, "sync")
        self.assertEqual(args.sources, [])
        self.assertEqual(args.enrich, 0)

    def test_unknown_source_is_reported(self):
        parser = cli.build_parser()
        args = parser.parse_args(["sync", "fmhy", "bogus"])
        self.assertEqual(args.sources, ["fmhy", "bogus"])
        self.assertEqual(cli.unknown_sources(args.sources), ["bogus"])
        with unittest.mock.patch("sys.argv", ["resource-radar", "sync", "bogus"]):
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as ctx:
                    cli.main()
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("bogus", stderr.getvalue())


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "index.sqlite3"
        catalog = _seed(self.db_path)
        self.ollama_id = catalog.inspect("https://ollama.com/")["id"]
        catalog.close()
        self.server = create_server(self.db_path, "127.0.0.1", 0, rate_limit=1000, quiet=True)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()

    def test_health_and_search(self):
        status, body, headers = _http(self.base + "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")

        query = urllib.parse.quote("Ollama")
        status, body, _ = _http(self.base + f"/api/search?q={query}&limit=1")
        self.assertEqual(status, 200)
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["results"][0]["title"], "Ollama")
        self.assertEqual(body["results"][0]["github_stars"], 12345)
        self.assertEqual(body["results"][0]["sources"], ["awesome", "fmhy"])
        self.assertEqual(body["total_indexed"], 2)

        chinese = urllib.parse.quote("免费接口")
        status, body, _ = _http(self.base + f"/api/search?q={chinese}")
        self.assertEqual(status, 200)
        self.assertEqual(body["results"][0]["title"], "免费 API 示例")

        status, body, _ = _http(self.base + f"/api/search?q={query}&source=awesome&limit=1&offset=1")
        self.assertEqual(status, 200)
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["results"], [])

        status, body, _ = _http(self.base + "/api/search")
        self.assertEqual(status, 400)
        status, body, _ = _http(self.base + "/api/search?q=x&sort=bogus")
        self.assertEqual(status, 400)

    def test_resource_stats_sources_and_options(self):
        status, body, _ = _http(self.base + "/api/resource?url=" + urllib.parse.quote("https://ollama.com/"))
        self.assertEqual(status, 200)
        self.assertTrue(body["found"])
        self.assertEqual(len(body["provenance"]), 2)
        self.assertEqual(body["github_stars"], 12345)

        status, body, _ = _http(self.base + f"/api/resource?id={self.ollama_id}")
        self.assertEqual(status, 200)
        self.assertEqual(body["title"], "Ollama")

        status, body, _ = _http(self.base + "/api/resource?id=missing-id")
        self.assertEqual(status, 404)
        self.assertFalse(body["found"])

        status, body, _ = _http(self.base + "/api/stats")
        self.assertEqual(status, 200)
        self.assertEqual(body["resources"], 2)
        self.assertEqual(body["statuses"].get("ok"), 1)
        self.assertIn("ai-models", body["categories"])

        status, body, _ = _http(self.base + "/api/sources")
        self.assertEqual(status, 200)
        self.assertEqual(body["total"], len(SOURCES))
        fmhy = next(row for row in body["sources"] if row["source"] == "fmhy")
        self.assertEqual(fmhy["resources"], 2)

        status, body, _ = _http(self.base + "/api/unknown")
        self.assertEqual(status, 404)
        status, _, headers = _http(self.base + "/api/search?q=x", method="OPTIONS")
        self.assertEqual(status, 204)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")


class RateLimitTests(unittest.TestCase):
    def test_rate_limit_returns_429(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "index.sqlite3"
            _seed(db_path).close()
            server = create_server(db_path, "127.0.0.1", 0, rate_limit=2, quiet=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_address[1]}"
            try:
                self.assertEqual(_http(base + "/api/stats")[0], 200)
                self.assertEqual(_http(base + "/api/stats")[0], 200)
                status, body, headers = _http(base + "/api/stats")
                self.assertEqual(status, 429)
                self.assertIn("Retry-After", headers)
                self.assertIn("error", body)
                # Health checks stay outside the limiter.
                self.assertEqual(_http(base + "/api/health")[0], 200)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


class McpHttpTests(unittest.TestCase):
    def test_health_and_tool_listing_over_streamable_http(self):
        try:
            import uvicorn
        except ImportError:  # pragma: no cover - uvicorn ships with mcp
            self.skipTest("uvicorn not installed")
        from resource_radar.server import mcp

        app = mcp.streamable_http_app(streamable_http_path="/mcp", stateless_http=True, json_response=True)
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            deadline = time.time() + 15
            while not server.started and time.time() < deadline:
                time.sleep(0.05)
            self.assertTrue(server.started, "uvicorn did not start")
            base = f"http://127.0.0.1:{port}"
            status, body, _ = _http(base + "/health")
            self.assertEqual(status, 200)
            self.assertEqual(body["status"], "ok")

            def rpc(payload):
                request = urllib.request.Request(
                    base + "/mcp", data=json.dumps(payload).encode("utf-8"), method="POST",
                    headers={"Content-Type": "application/json",
                             "Accept": "application/json, text/event-stream"})
                with urllib.request.urlopen(request, timeout=20) as response:
                    return json.loads(response.read().decode("utf-8"))

            init = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                   "clientInfo": {"name": "unittest", "version": "1"}}})
            self.assertIn("serverInfo", init["result"])
            listing = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            names = {tool["name"] for tool in listing["result"]["tools"]}
            self.assertTrue({"search_resources", "inspect_resource", "source_status"}.issubset(names))
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    unittest.main()
