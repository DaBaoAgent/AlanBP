"""Offline tests for P5: automatic issue ingestion workflow and URL hardening."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from resource_radar import cli
from resource_radar.catalog import Catalog
from resource_radar.feedback import (
    ingest_issue,
    is_form_issue,
    needs_ingest,
    normalize_url,
    parse_issue,
    render_comment,
)

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"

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


def _event(issue: dict, action: str = "opened") -> dict:
    return {"action": action, "issue": issue}


class UrlValidationTests(unittest.TestCase):
    def test_accepts_http_and_https_and_adds_scheme(self):
        self.assertEqual(normalize_url("https://example.com/a"), "https://example.com/a")
        self.assertEqual(normalize_url("http://example.com"), "http://example.com")
        self.assertEqual(normalize_url("example.com/path"), "https://example.com/path")
        self.assertEqual(normalize_url("  https://example.com/x  "), "https://example.com/x")

    def test_rejects_non_http_schemes(self):
        for bad in ["javascript:alert(1)", "ftp://example.com/x", "data:text/html,hi",
                    "file:///etc/passwd", "mailto:a@b.c"]:
            with self.assertRaises(ValueError, msg=bad):
                normalize_url(bad)

    def test_rejects_overlong_whitespace_and_userinfo(self):
        with self.assertRaises(ValueError):
            normalize_url("https://example.com/" + "a" * 2100)
        with self.assertRaises(ValueError):
            normalize_url("https://exa mple.com/")
        with self.assertRaises(ValueError):
            normalize_url("https://exa\nmple.com/")
        with self.assertRaises(ValueError):
            normalize_url("https://user:pass@example.com/")

    def test_rejects_broken_host_or_port(self):
        with self.assertRaises(ValueError):
            normalize_url("https://example.com:99999/")
        with self.assertRaises(ValueError):
            normalize_url("https:///nohost")
        with self.assertRaises(ValueError):
            normalize_url("https://[::1/")

    def test_parse_issue_rejects_bad_url_and_truncates_fields(self):
        body = SUBMIT_BODY.replace("https://nano-banana.example/api", "javascript:alert(1)")
        with self.assertRaises(ValueError):
            parse_issue({"title": "[提交资源] x", "body": body})
        long_body = SUBMIT_BODY.replace("免费的图像编辑 API，提供每日额度", "长" * 3000)
        parsed = parse_issue({"title": "[提交资源] x", "body": long_body})
        self.assertEqual(len(parsed["description"]), 1000)
        parsed = parse_issue({"title": "[提交资源] " + "T" * 500, "body": SUBMIT_BODY})
        self.assertLessEqual(len(parsed["raw_title"]), 200)
        self.assertLessEqual(len(parsed["title"]), 200)


class GateTests(unittest.TestCase):
    def test_form_detection(self):
        self.assertTrue(is_form_issue({"title": "x", "labels": [{"name": "submission"}]}))
        self.assertTrue(is_form_issue({"title": "x", "labels": ["broken"]}))
        self.assertTrue(is_form_issue({"title": "[提交资源] Ollama"}))
        self.assertTrue(is_form_issue({"title": "[失效反馈] Ollama"}))
        self.assertFalse(is_form_issue({"title": "普通 bug 反馈", "labels": ["bug"]}))

    def test_ingested_label_skips_until_forced(self):
        issue = {"title": "[提交资源] Nano", "body": SUBMIT_BODY,
                 "labels": [{"name": "submission"}, {"name": "ingested"}]}
        self.assertFalse(needs_ingest(issue))
        issue_no_label = {"title": "[提交资源] Nano", "body": SUBMIT_BODY,
                          "labels": [{"name": "submission"}]}
        self.assertTrue(needs_ingest(issue_no_label))


class IngestTests(unittest.TestCase):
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

    def test_submit_created_duplicate_and_comment(self):
        event = _event({"title": "[提交资源] Nano", "body": SUBMIT_BODY,
                        "labels": [{"name": "submission"}], "html_url": "https://github.com/x/y/issues/1"})
        first = ingest_issue(event, self.cat)
        self.assertEqual(first["action"], "created")
        self.assertIn("已自动入库", first["comment"])
        self.assertIn("https://nano-banana.example/api", first["comment"])
        second = ingest_issue(event, self.cat)
        self.assertEqual(second["action"], "duplicate")
        self.assertIn("没有重复写入", second["comment"])
        self.assertEqual(self.cat.db.execute("SELECT count(*) FROM feedback").fetchone()[0], 1)

    def test_broken_marked_and_comment_has_count(self):
        event = _event({"title": "[失效反馈] Ollama", "body": BROKEN_BODY,
                        "labels": [{"name": "broken"}]})
        result = ingest_issue(event, self.cat)
        self.assertEqual(result["action"], "marked_broken")
        self.assertEqual(result["broken_reports"], 1)
        self.assertIn("reported_broken", result["comment"])
        self.assertIn("累计失效报告 1 次", result["comment"])

    def test_not_indexed_and_error(self):
        missing = ingest_issue(_event({"title": "[失效反馈] x", "labels": ["broken"],
                                       "body": "### 资源链接\n\nhttps://missing.example/\n\n### 发生了什么\n\n超时"}),
                               self.cat)
        self.assertEqual(missing["action"], "not_indexed")
        self.assertIn("尚未收录", missing["comment"])
        bad = ingest_issue(_event({"title": "[提交资源] bad", "labels": ["submission"],
                                   "body": "### 资源名称\n\nbad\n\n### 资源链接\n\njavascript:alert(1)\n"}),
                           self.cat)
        self.assertEqual(bad["action"], "error")
        self.assertIn("自动入库失败", bad["comment"])
        self.assertIn("http/https", bad["comment"])
        self.assertEqual(self.cat.count(), 1)

    def test_ignored_and_force(self):
        plain = _event({"title": "普通 issue", "body": SUBMIT_BODY, "labels": ["question"]})
        self.assertEqual(ingest_issue(plain, self.cat)["action"], "ignored")
        done = _event({"title": "[提交资源] Nano", "body": SUBMIT_BODY,
                       "labels": ["submission", "ingested"]})
        self.assertEqual(ingest_issue(done, self.cat)["action"], "ignored")
        self.assertEqual(ingest_issue(done, self.cat, force=True)["action"], "created")

    def test_render_comment_updated_and_unknown(self):
        self.assertIn("community", render_comment({"action": "updated", "url": "https://a.example/"}))
        self.assertIn("反馈已处理", render_comment({"action": "whatever"}))

    def test_cli_ingest_command_writes_result_and_comment(self):
        event_file = Path(self.tmp.name) / "event.json"
        event_file.write_text(json.dumps(_event({
            "title": "[提交资源] Nano", "body": SUBMIT_BODY,
            "labels": [{"name": "submission"}]}), ensure_ascii=False), encoding="utf-8")
        result_file = Path(self.tmp.name) / "result.json"
        comment_file = Path(self.tmp.name) / "comment.md"
        out = io.StringIO()
        with mock.patch("resource_radar.catalog.DEFAULT_DB", self.db_path), \
                mock.patch("sys.argv", ["resource-radar", "ingest", "--issue-json", str(event_file),
                                        "--result-out", str(result_file),
                                        "--comment-out", str(comment_file)]), \
                contextlib.redirect_stdout(out):
            cli.main()
        result = json.loads(out.getvalue())
        self.assertEqual(result["action"], "created")
        self.assertNotIn("comment", result)
        self.assertEqual(json.loads(result_file.read_text(encoding="utf-8"))["action"], "created")
        self.assertIn("已自动入库", comment_file.read_text(encoding="utf-8"))

    def test_cli_feedback_reports_invalid_url_without_traceback(self):
        issue_file = Path(self.tmp.name) / "bad.json"
        issue_file.write_text(json.dumps({"title": "[提交资源] bad", "body": "### 资源链接\n\nftp://x.example/\n"}),
                              encoding="utf-8")
        err = io.StringIO()
        with mock.patch("resource_radar.catalog.DEFAULT_DB", self.db_path), \
                mock.patch("sys.argv", ["resource-radar", "feedback", "--issue-json", str(issue_file)]), \
                contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                cli.main()
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("http/https", err.getvalue())


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = WORKFLOWS / "feedback.yml"
        cls.raw = cls.path.read_text(encoding="utf-8")
        cls.doc = yaml.safe_load(cls.raw)

    def test_triggers_and_permissions(self):
        triggers = self.doc.get("on", self.doc.get(True))
        self.assertEqual(triggers["issues"]["types"], ["opened", "labeled"])
        self.assertIn("workflow_dispatch", triggers)
        self.assertEqual(self.doc["permissions"], {"contents": "read", "issues": "write", "actions": "write"})
        job = self.doc["jobs"]["ingest"]
        condition = job["if"]
        self.assertIn("ingested", condition)
        self.assertIn("submission", condition)
        self.assertIn("broken", condition)
        self.assertIn("pull_request == null", condition)

    def test_steps_order_and_cache_prefix(self):
        steps = self.doc["jobs"]["ingest"]["steps"]
        names = [step.get("name") or step.get("uses") for step in steps]

        def index(fragment):
            return next(i for i, name in enumerate(names) if fragment in (name or ""))
        self.assertLess(index("actions/checkout"), index("actions/setup-python"))
        self.assertLess(index("Install"), index("Restore index state"))
        self.assertLess(index("Restore index state"), index("Apply feedback"))
        self.assertLess(index("Apply feedback"), index("Save index state"))
        self.assertLess(index("Save index state"), index("Comment result on issue"))
        self.assertLess(index("Comment result on issue"), index("Label and close issue"))
        restore = next(s for s in steps if "cache/restore" in (s.get("uses") or ""))
        save = next(s for s in steps if "cache/save" in (s.get("uses") or ""))
        for step in (restore, save):
            self.assertEqual(step["with"]["path"], "${{ runner.temp }}/resource-radar")
            self.assertTrue(step["with"]["key"].startswith("resource-radar-db-"))
        self.assertEqual(restore["with"]["restore-keys"].strip(), "resource-radar-db-")

    def test_untrusted_issue_content_never_interpolated_in_shell(self):
        run_scripts = "\n".join(step.get("run", "") for step in self.doc["jobs"]["ingest"]["steps"])
        self.assertNotIn("github.event.issue.body", self.raw)
        self.assertNotIn("github.event.issue.title", run_scripts)
        self.assertNotIn("toJSON(", self.raw)
        self.assertIn("EVENT_PATH: ${{ github.event_path }}", self.raw)
        self.assertIn('cp "$EVENT_PATH" "$ISSUE_FILE"', run_scripts)
        self.assertIn("--body-file", run_scripts)
        self.assertIn("gh workflow run pages.yml", run_scripts)

    def test_existing_workflows_keep_cache_prefix(self):
        for name in ("sync.yml", "pages.yml"):
            doc = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
            steps = [step for job in doc["jobs"].values() for step in job.get("steps", [])]
            restore = next(s for s in steps if "cache/restore" in (s.get("uses") or ""))
            self.assertEqual(restore["with"]["restore-keys"].strip(), "resource-radar-db-")
            self.assertTrue(restore["with"]["key"].startswith("resource-radar-db-"))


if __name__ == "__main__":
    unittest.main()
