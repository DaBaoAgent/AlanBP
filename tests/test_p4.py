"""Offline tests for P4: feedback issue forms, quality score/rankings and MCP bearer auth."""

import contextlib
import io
import json
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

import yaml

from resource_radar import cli
from resource_radar.api import create_server
from resource_radar.catalog import Catalog
from resource_radar.feedback import parse_issue, parse_issue_body
from resource_radar.score import score_breakdown, score_resource
from resource_radar.server import build_http_app, resolve_token
from resource_radar.site import build_site

SUBMIT_BODY = """### 资源名称

Nano Banana API

### 资源链接

https://nano-banana.example/api

### 分类

api

### 一句话描述

免费的图像编辑 API，提供每日额度

### 免费额度说明

每天 100 次免费调用，无需信用卡

### 来源 / 出处（可选）

朋友推荐
"""

BROKEN_BODY = """### 资源链接

https://ollama.com/

### 发生了什么

返回 404，域名已过期
"""


def _http(url, method="GET", headers=None, data=None):
    request = urllib.request.Request(url, method=method, headers=headers or {}, data=data)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read().decode("utf-8")
            return response.status, (json.loads(raw) if raw else {}), dict(response.headers)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            body = {"raw": raw}
        return exc.code, body, dict(exc.headers)


class FeedbackParseTests(unittest.TestCase):
    def test_parse_submit_form(self):
        fields = parse_issue_body(SUBMIT_BODY)
        self.assertEqual(fields["title"], "Nano Banana API")
        self.assertEqual(fields["url"], "https://nano-banana.example/api")
        self.assertEqual(fields["category"], "api")
        issued = parse_issue({"title": "[提交资源] Nano Banana", "body": SUBMIT_BODY})
        self.assertEqual(issued["kind"], "submit")
        self.assertEqual(issued["title"], "Nano Banana API")
        self.assertEqual(issued["free_tier"], "每天 100 次免费调用，无需信用卡")
        self.assertEqual(issued["origin"], "朋友推荐")

    def test_parse_broken_form_and_no_response(self):
        issued = parse_issue({"title": "[失效反馈] Ollama", "body": BROKEN_BODY})
        self.assertEqual(issued["kind"], "broken")
        self.assertEqual(issued["url"], "https://ollama.com/")
        self.assertIn("404", issued["symptom"])
        body = "### 资源链接\n\nhttps://x.example/\n\n### 分类\n\n_No response_\n"
        fields = parse_issue_body(body)
        self.assertEqual(fields["category"], "")
        self.assertEqual(fields["url"], "https://x.example/")

    def test_parse_from_raw_json_and_labels_and_missing_url(self):
        raw = json.dumps({"title": "something", "body": SUBMIT_BODY, "labels": [{"name": "submission"}]})
        self.assertEqual(parse_issue(raw)["kind"], "submit")
        labelled = parse_issue({"title": "x", "body": BROKEN_BODY, "labels": ["broken"]})
        self.assertEqual(labelled["kind"], "broken")
        with self.assertRaises(ValueError):
            parse_issue({"title": "x", "body": "### 资源名称\n\nNo URL\n"})

    def test_issue_templates_are_valid_yaml(self):
        root = Path(__file__).resolve().parent.parent / ".github" / "ISSUE_TEMPLATE"
        submit = yaml.safe_load((root / "submit-resource.yml").read_text(encoding="utf-8"))
        broken = yaml.safe_load((root / "report-broken.yml").read_text(encoding="utf-8"))
        config = yaml.safe_load((root / "config.yml").read_text(encoding="utf-8"))
        submit_labels = [field["attributes"]["label"] for field in submit["body"] if field["type"] != "markdown"]
        broken_labels = [field["attributes"]["label"] for field in broken["body"] if field["type"] != "markdown"]
        self.assertIn("资源名称", submit_labels)
        self.assertIn("资源链接", broken_labels)
        self.assertIn("发生了什么", broken_labels)
        self.assertFalse(config["blank_issues_enabled"])


class FeedbackApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "index.sqlite3"
        self.cat = Catalog(self.db_path)
        self.cat.import_records("fmhy", [
            {"title": "Ollama", "url": "https://ollama.com/", "description": "local models",
             "section": "AI", "source": "fmhy"},
        ])

    def tearDown(self):
        self.cat.close()
        self.tmp.cleanup()

    def test_submit_feedback_is_idempotent(self):
        parsed = parse_issue({"title": "[提交资源] Nano Banana", "body": SUBMIT_BODY})
        first = self.cat.apply_feedback(parsed)
        self.assertEqual(first["action"], "created")
        self.assertTrue(first["resource_id"])
        second = self.cat.apply_feedback(parsed)
        self.assertEqual(second["action"], "duplicate")
        self.assertEqual(second["resource_id"], first["resource_id"])
        info = self.cat.inspect("https://nano-banana.example/api")
        self.assertTrue(info["found"])
        self.assertEqual(info["category"], "api")
        self.assertEqual(info["provenance"][0]["source"], "community")
        self.assertEqual(self.cat.count(), 2)
        self.assertEqual(self.cat.db.execute("SELECT count(*) FROM feedback").fetchone()[0], 1)

    def test_broken_feedback_marks_once_and_rerun_is_noop(self):
        parsed = parse_issue({"title": "[失效反馈] Ollama", "body": BROKEN_BODY}, form="broken")
        first = self.cat.apply_feedback(parsed)
        self.assertEqual(first["action"], "marked_broken")
        info = self.cat.inspect("https://ollama.com/")
        self.assertEqual(info["status"], "reported_broken")
        self.assertEqual(info["broken_reports"], 1)
        second = self.cat.apply_feedback(parsed)
        self.assertEqual(second["action"], "duplicate")
        info = self.cat.inspect("https://ollama.com/")
        self.assertEqual(info["broken_reports"], 1)
        missing = self.cat.apply_feedback(parse_issue(
            {"title": "[失效反馈] unknown", "body": "### 资源链接\n\nhttps://missing.example/\n\n### 发生了什么\n\n超时"},
            form="broken"))
        self.assertEqual(missing["action"], "not_indexed")

    def test_cli_feedback_command(self):
        issue_file = Path(self.tmp.name) / "issue.json"
        issue_file.write_text(json.dumps({"title": "[提交资源] Nano", "body": SUBMIT_BODY}, ensure_ascii=False),
                              encoding="utf-8")
        out = io.StringIO()
        with mock.patch("resource_radar.catalog.DEFAULT_DB", self.db_path), \
                mock.patch("sys.argv", ["resource-radar", "feedback", "--issue-json", str(issue_file)]), \
                contextlib.redirect_stdout(out):
            cli.main()
        result = json.loads(out.getvalue())
        self.assertEqual(result["action"], "created")
        self.assertEqual(result["kind"], "submit")


class ScoreTests(unittest.TestCase):
    NOW = 1767000000  # fixed reference time for deterministic activity scoring

    def _row(self, **overrides):
        row = {"title": "Demo", "description": "一个用于测试的描述文本，长度超过二十个字。", "category": "api",
               "free_tier": "每月免费", "requires_card": 0, "status": "unknown", "checked_at": None,
               "github_stars": None, "license": "", "last_commit": "", "source_count": 1,
               "broken_reports": 0}
        row.update(overrides)
        return row

    def test_score_components_and_clamp(self):
        minimal = score_breakdown(self._row(), now=self.NOW)
        self.assertEqual(minimal["sources"], 4.0)
        self.assertEqual(minimal["status"], 8.0)
        self.assertEqual(minimal["metadata"], 11.0)

        rich = score_breakdown(self._row(
            github_stars=120000, source_count=6, status="ok", license="MIT",
            last_commit="2025-12-20T00:00:00Z", checked_at=self.NOW - 86400), now=self.NOW)
        self.assertEqual(rich["stars"], 25.0)
        self.assertEqual(rich["sources"], 20.0)
        self.assertEqual(rich["metadata"], 20.0)
        self.assertEqual(rich["activity"], 15.0)
        self.assertEqual(rich["score"], 100)
        self.assertGreater(rich["score"], minimal["score"])

        strong = dict(source_count=6, github_stars=120000, license="MIT",
                      last_commit="2025-12-20T00:00:00Z", checked_at=self.NOW - 86400)
        healthy = score_breakdown(self._row(status="ok", **strong), now=self.NOW)
        dead = score_breakdown(self._row(status="dead", **strong), now=self.NOW)
        broken = score_breakdown(self._row(status="reported_broken", broken_reports=2, **strong), now=self.NOW)
        self.assertLess(dead["score"], broken["score"])
        self.assertLess(broken["score"], healthy["score"])

        stars_small = score_breakdown(self._row(github_stars=10), now=self.NOW)["stars"]
        stars_big = score_breakdown(self._row(github_stars=10000), now=self.NOW)["stars"]
        self.assertAlmostEqual(stars_small, 5 * 1.041, places=1)
        self.assertGreater(stars_big, stars_small)

    def test_search_sort_score_and_default_blend(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "db.sqlite3"
            cat = Catalog(db_path)
            try:
                cat.import_records("fmhy", [
                    {"title": "Alpha Tool", "url": "https://alpha.example/", "description": "alpha",
                     "section": "API", "source": "fmhy"},
                    {"title": "Alpha Pro", "url": "https://alpha-pro.example/", "description": "alpha pro",
                     "section": "API", "source": "fmhy"},
                ])
                cat.import_records("awesome", [
                    {"title": "Alpha Pro", "url": "https://alpha-pro.example/", "description": "alpha pro",
                     "section": "API", "source": "awesome"},
                ])
                with cat.db:
                    cat.db.execute("UPDATE resources SET github_stars=5000, license='MIT', status='ok', "
                                   "last_commit='2026-12-01T00:00:00Z', checked_at=? WHERE url='https://alpha-pro.example/'",
                                   (int(time.time()),))
                cat.recompute_scores()
                results = cat.search("Alpha", sort="score")
                self.assertEqual(results[0]["title"], "Alpha Pro")
                self.assertGreater(results[0]["score"], results[1]["score"])
                self.assertNotIn("_kw", results[0])
                stats = cat.stats()
                self.assertEqual(stats["scored"], 2)
                self.assertGreater(stats["avg_score"], 0)

                # Dead links are downranked in default relevance ordering as well.
                with cat.db:
                    cat.db.execute("UPDATE resources SET status='dead' WHERE url='https://alpha-pro.example/'")
                default = cat.search("Alpha")
                self.assertEqual(default[0]["title"], "Alpha Tool")
                self.assertEqual(default[1]["title"], "Alpha Pro")
                by_score = cat.search("Alpha", sort="score")
                self.assertEqual({r["title"] for r in by_score}, {"Alpha Tool", "Alpha Pro"})
                self.assertLess(by_score[0]["score"], results[0]["score"])
            finally:
                cat.close()


class RankingSiteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "index.sqlite3"
        self.cat = Catalog(self.db_path)
        self.cat.import_records("fmhy", [
            {"title": "Good API", "url": "https://good.example/", "description": "非常好用的免费 API 服务，提供稳定额度",
             "section": "API", "source": "fmhy"},
            {"title": "Popular LLM", "url": "https://llm.example/", "description": "开源大模型本地运行工具",
             "section": "AI", "source": "fmhy"},
            {"title": "Movie gpt4free hack", "url": "https://evil.example/", "description": "影视追剧 gpt4free 逆向 API",
             "section": "AI", "source": "fmhy"},
            {"title": "Broken Link", "url": "https://broken.example/", "description": "无法访问的链接",
             "section": "API", "source": "fmhy"},
        ])
        self.cat.import_records("awesome", [
            {"title": "Popular LLM", "url": "https://llm.example/", "description": "开源大模型本地运行工具",
             "section": "AI", "source": "awesome"},
        ])
        with self.cat.db:
            self.cat.db.execute("UPDATE resources SET github_stars=20000, license='MIT', status='ok', "
                                "last_commit='2026-12-01T00:00:00Z', checked_at=? WHERE url='https://llm.example/'",
                                (int(time.time()),))
            self.cat.db.execute("UPDATE resources SET status='dead' WHERE url='https://broken.example/'")
            self.cat.db.execute("UPDATE resources SET status='ok', free_tier='每天免费', license='Apache-2.0', "
                                "checked_at=? WHERE url='https://good.example/'", (int(time.time()),))
        self.good_id = self.cat.inspect("https://good.example/")["id"]
        self.cat.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_rankings_site_and_json(self):
        out = Path(self.tmp.name) / "dist"
        build_site(self.db_path, out)
        page = (out / "rankings.html").read_text(encoding="utf-8")
        self.assertIn("资源质量榜单", page)
        self.assertIn("Popular LLM", page)
        self.assertIn("综合高分榜", page)
        self.assertIn("来源数最多", page)
        self.assertNotIn("Movie gpt4free hack", page)
        rankings = json.loads((out / "api/rankings.json").read_text(encoding="utf-8"))
        self.assertEqual(rankings["overall"][0]["title"], "Popular LLM")
        titles = [item["title"] for item in rankings["overall"]]
        self.assertNotIn("Movie gpt4free hack", titles)
        self.assertIn("api", rankings["by_category"])
        self.assertEqual(rankings["most_sources"][0]["title"], "Popular LLM")
        self.assertIn("score_rule", rankings)

        index = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn("rankings.html", index)
        meta = json.loads((out / "data/meta.json").read_text(encoding="utf-8"))
        self.assertIn("score", meta["fields"])
        shard = json.loads((out / "data/shard-00.json").read_text(encoding="utf-8"))
        self.assertEqual(len(shard["rows"][0]), len(meta["fields"]))
        self.assertGreaterEqual(meta["scored"], 3)
        self.assertGreater(meta["avg_score"], 0)

    def test_detail_page_has_feedback_links_and_score(self):
        out = Path(self.tmp.name) / "dist"
        build_site(self.db_path, out)
        detail = (out / "r" / f"{self.good_id}.html").read_text(encoding="utf-8")
        self.assertIn("报告失效", detail)
        self.assertIn("提交新资源", detail)
        self.assertIn("issues/new?template=report-broken.yml", detail)
        self.assertIn("issues/new?template=submit-resource.yml", detail)
        self.assertIn("DaBaoAgent/AlanBP", detail)
        self.assertIn("质量评分", detail)

    def test_api_score_sort_and_stats(self):
        self.cat = Catalog(self.db_path)
        self.cat.recompute_scores()
        self.cat.close()
        server = create_server(self.db_path, "127.0.0.1", 0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            query = urllib.parse.quote("Popular LLM")
            status, body, _ = _http(base + f"/api/search?q={query}&sort=score&limit=5")
            self.assertEqual(status, 200)
            self.assertEqual(body["results"][0]["title"], "Popular LLM")
            self.assertIn("score", body["results"][0])
            status, body, _ = _http(base + "/api/search?q=movie&status=reported_broken")
            self.assertEqual(status, 200)
            self.assertEqual(body["results"], [])
            status, body, _ = _http(base + "/api/stats")
            self.assertEqual(status, 200)
            self.assertEqual(body["scored"], 3)
            self.assertIn("avg_score", body)
            status, body, _ = _http(base + f"/api/resource?id={self.good_id}")
            self.assertEqual(status, 200)
            self.assertIn("score", body)
            self.assertIn("broken_reports", body)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


class McpAuthTests(unittest.TestCase):
    def test_resolve_token_prefers_argument_then_env(self):
        with mock.patch.dict("os.environ", {"RESOURCE_RADAR_MCP_TOKEN": "env-secret"}):
            self.assertEqual(resolve_token(None), "env-secret")
            self.assertEqual(resolve_token("cli-secret"), "cli-secret")
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(resolve_token(None), "")

    def test_bearer_token_401_and_200(self):
        try:
            import uvicorn
        except ImportError:  # pragma: no cover
            self.skipTest("uvicorn not installed")
        app = build_http_app("/mcp", token="s3cret")
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            deadline = time.time() + 15
            while not server.started and time.time() < deadline:
                time.sleep(0.05)
            self.assertTrue(server.started)
            base = f"http://127.0.0.1:{port}"

            status, body, _ = _http(base + "/health")
            self.assertEqual(status, 200)
            self.assertEqual(body["status"], "ok")

            payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                  "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                             "clientInfo": {"name": "unittest", "version": "1"}}}).encode("utf-8")
            base_headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}

            status, body, headers = _http(base + "/mcp", method="POST", headers=base_headers, data=payload)
            self.assertEqual(status, 401)
            lower_headers = {k.lower(): v for k, v in headers.items()}
            self.assertIn("Bearer", lower_headers.get("www-authenticate", ""))
            self.assertEqual(body["error"], "unauthorized")

            wrong = dict(base_headers, Authorization="Bearer nope")
            status, _, _ = _http(base + "/mcp", method="POST", headers=wrong, data=payload)
            self.assertEqual(status, 401)

            good = dict(base_headers, Authorization="Bearer s3cret")
            status, body, _ = _http(base + "/mcp", method="POST", headers=good, data=payload)
            self.assertEqual(status, 200)
            self.assertIn("serverInfo", body["result"])
        finally:
            server.should_exit = True
            thread.join(timeout=10)

    def test_open_app_has_no_middleware_when_token_unset(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            app = build_http_app("/mcp", token=None)
        self.assertEqual(type(app).__name__, "Starlette")
        guarded = build_http_app("/mcp", token="t")
        self.assertEqual(type(guarded).__name__, "BearerAuthMiddleware")


if __name__ == "__main__":
    unittest.main()
