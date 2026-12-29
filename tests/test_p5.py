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
    add_to_ledger,
    ingest_issue,
    is_form_issue,
    load_ledger,
    needs_ingest,
    normalize_url,
    parse_issue,
    remove_from_ledger,
    render_comment,
    write_ledger,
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


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = Path(self.tmp.name) / "feedback.json"
        self.db_path = Path(self.tmp.name) / "index.sqlite3"
        self.cat = Catalog(self.db_path)
        self.cat.import_records("fmhy", [
            {"title": "Ollama", "url": "https://ollama.com/", "description": "local models",
             "section": "AI", "source": "fmhy"},
        ])

    def tearDown(self):
        self.cat.close()
        self.tmp.cleanup()

    def test_add_dedupes_and_remove(self):
        parsed = parse_issue({"title": "[提交资源] Nano", "body": SUBMIT_BODY})
        self.assertTrue(add_to_ledger(parsed, self.ledger))
        self.assertFalse(add_to_ledger(parsed, self.ledger))
        entries = load_ledger(self.ledger)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["kind"], "submit")
        self.assertEqual(entries[0]["title"], "Nano Banana API")
        self.assertEqual(entries[0]["url"], "https://nano-banana.example/api")
        self.assertEqual(remove_from_ledger("https://nano-banana.example/api/", path=self.ledger), 1)
        self.assertEqual(load_ledger(self.ledger), [])
        self.assertEqual(remove_from_ledger("https://nope.example/", path=self.ledger), 0)

    def test_apply_ledger_restores_missing_state_and_prunes(self):
        add_to_ledger(parse_issue({"title": "[提交资源] Nano", "body": SUBMIT_BODY}), self.ledger)
        add_to_ledger(parse_issue({"title": "[失效反馈] Ollama", "body": BROKEN_BODY}, form="broken"),
                      self.ledger)
        result = self.cat.apply_ledger(load_ledger(self.ledger))
        self.assertEqual(result["applied"], 2)
        self.assertTrue(self.cat.inspect("https://nano-banana.example/api")["found"])
        self.assertEqual(self.cat.inspect("https://ollama.com/")["status"], "reported_broken")
        again = self.cat.apply_ledger(load_ledger(self.ledger))
        self.assertEqual(again["applied"], 0)
        self.assertEqual(again["pruned"], 0)
        self.assertEqual(self.cat.inspect("https://ollama.com/")["broken_reports"], 1)
        remove_from_ledger("https://nano-banana.example/api", path=self.ledger)
        pruned = self.cat.apply_ledger(load_ledger(self.ledger))
        self.assertEqual(pruned["pruned"], 1)
        self.assertFalse(self.cat.inspect("https://nano-banana.example/api")["found"])
        self.assertEqual(self.cat.db.execute("SELECT count(*) FROM feedback").fetchone()[0], 1)

    def test_apply_ledger_prunes_unrecorded_feedback(self):
        self.cat.apply_feedback(parse_issue({"title": "[失效反馈] Ollama", "body": BROKEN_BODY}, form="broken"))
        self.assertEqual(self.cat.inspect("https://ollama.com/")["status"], "reported_broken")
        result = self.cat.apply_ledger([])
        self.assertEqual(result["pruned"], 1)
        info = self.cat.inspect("https://ollama.com/")
        self.assertEqual(info["status"], "unknown")
        self.assertEqual(info["broken_reports"], 0)
        self.assertEqual(self.cat.db.execute("SELECT count(*) FROM feedback").fetchone()[0], 0)

    def test_apply_ledger_prune_keeps_community_resource_with_other_sources(self):
        self.cat.apply_feedback(parse_issue({
            "title": "[提交资源] Ollama",
            "body": "### 资源名称\n\nOllama\n\n### 资源链接\n\nhttps://ollama.com/\n"}))
        self.assertIn("community", [p["source"] for p in self.cat.inspect("https://ollama.com/")["provenance"]])
        self.cat.apply_ledger([])
        info = self.cat.inspect("https://ollama.com/")
        self.assertTrue(info["found"])
        self.assertEqual([p["source"] for p in info["provenance"]], ["fmhy"])
        self.assertEqual(self.cat.count(), 1)

    def test_sync_applies_ledger(self):
        add_to_ledger(parse_issue({"title": "[提交资源] Nano", "body": SUBMIT_BODY}), self.ledger)
        with mock.patch("resource_radar.catalog.load_ledger", return_value=load_ledger(self.ledger)), \
                mock.patch.object(Catalog, "_fetch_source", return_value=[
                    {"title": "Sample", "url": "https://sample.example/", "description": "d",
                     "section": "AI"}]):
            self.cat.sync(["fmhy"])
        self.assertTrue(self.cat.inspect("https://nano-banana.example/api")["found"])
        self.assertTrue(self.cat.inspect("https://sample.example/")["found"])

    def test_cli_ingest_with_ledger_is_self_healing(self):
        add_to_ledger(parse_issue({"title": "[提交资源] Nano", "body": SUBMIT_BODY}), self.ledger)
        stale_db = Path(self.tmp.name) / "stale.sqlite3"  # 模拟缓存被覆盖、丢失 community 条目的 DB
        Catalog(stale_db).close()
        event_file = Path(self.tmp.name) / "event.json"
        event_file.write_text(json.dumps(_event({
            "title": "[失效反馈] Nano", "labels": [{"name": "broken"}],
            "body": "### 资源链接\n\nhttps://nano-banana.example/api\n\n### 发生了什么\n\n打不开\n"}),
            ensure_ascii=False), encoding="utf-8")
        result_file = Path(self.tmp.name) / "result.json"
        out = io.StringIO()
        with mock.patch("resource_radar.catalog.DEFAULT_DB", stale_db), \
                mock.patch("sys.argv", ["resource-radar", "ingest", "--issue-json", str(event_file),
                                        "--ledger", str(self.ledger), "--result-out", str(result_file)]), \
                contextlib.redirect_stdout(out):
            cli.main()
        result = json.loads(out.getvalue())
        self.assertEqual(result["action"], "marked_broken")
        self.assertTrue(result["ledger_changed"])
        self.assertEqual(len(load_ledger(self.ledger)), 2)
        self.assertEqual(json.loads(result_file.read_text(encoding="utf-8"))["action"], "marked_broken")

    def test_cli_ledger_list_and_remove(self):
        add_to_ledger(parse_issue({"title": "[提交资源] Nano", "body": SUBMIT_BODY}), self.ledger)
        out = io.StringIO()
        with mock.patch("resource_radar.catalog.DEFAULT_DB", self.db_path), \
                mock.patch("sys.argv", ["resource-radar", "ledger", "list", "--path", str(self.ledger)]), \
                contextlib.redirect_stdout(out):
            cli.main()
        self.assertEqual(json.loads(out.getvalue())["count"], 1)
        out = io.StringIO()
        with mock.patch("resource_radar.catalog.DEFAULT_DB", self.db_path), \
                mock.patch("sys.argv", ["resource-radar", "ledger", "remove", "--url",
                                        "https://nano-banana.example/api", "--path", str(self.ledger)]), \
                contextlib.redirect_stdout(out):
            cli.main()
        self.assertEqual(json.loads(out.getvalue())["removed"], 1)
        self.assertEqual(load_ledger(self.ledger), [])

    def test_ledger_file_is_valid_and_ignored_by_git_whitelist(self):
        repo_ledger = ROOT / "data" / "feedback.json"
        data = json.loads(repo_ledger.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], 1)
        self.assertIsInstance(data["entries"], list)
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("!data/feedback.json", gitignore)


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = WORKFLOWS / "feedback.yml"
        cls.raw = cls.path.read_text(encoding="utf-8")
        cls.doc = yaml.safe_load(cls.raw)

    def test_triggers_and_permissions(self):
        triggers = self.doc.get("on", self.doc.get(True))
        self.assertEqual(triggers["issues"]["types"], ["opened"])
        self.assertIn("workflow_dispatch", triggers)
        self.assertEqual(self.doc["permissions"],
                         {"contents": "write", "issues": "write", "actions": "write"})
        job = self.doc["jobs"]["ingest"]
        condition = job["if"]
        self.assertIn("ingested", condition)
        self.assertIn("submission", condition)
        self.assertIn("broken", condition)
        self.assertIn("pull_request == null", condition)

    def test_ledger_flow_never_writes_shared_cache(self):
        steps = self.doc["jobs"]["ingest"]["steps"]
        self.assertFalse(any("cache/save" in (step.get("uses") or "") for step in steps))
        restore = next(s for s in steps if "cache/restore" in (s.get("uses") or ""))
        self.assertEqual(restore["with"]["path"], "${{ runner.temp }}/resource-radar")
        self.assertTrue(restore["with"]["key"].startswith("resource-radar-db-"))
        self.assertEqual(restore["with"]["restore-keys"].strip(), "resource-radar-db-")
        self.assertNotEqual(self.doc["concurrency"]["group"], "resource-radar-db")

    def test_steps_order_and_ledger_commit(self):
        steps = self.doc["jobs"]["ingest"]["steps"]
        names = [step.get("name") or step.get("uses") for step in steps]

        def index(fragment):
            return next(i for i, name in enumerate(names) if fragment in (name or ""))
        self.assertLess(index("actions/checkout"), index("actions/setup-python"))
        self.assertLess(index("Install"), index("Restore index state"))
        self.assertLess(index("Restore index state"), index("Apply feedback"))
        self.assertLess(index("Apply feedback"), index("Commit feedback ledger"))
        self.assertLess(index("Commit feedback ledger"), index("Comment result on issue"))
        self.assertLess(index("Comment result on issue"), index("Label and close issue"))
        self.assertLess(index("Label and close issue"), index("Trigger site deploy"))
        apply_step = next(s for s in steps if s.get("name") == "Apply feedback")
        self.assertIn("--ledger", apply_step["run"])
        self.assertIn("data/feedback.json", apply_step["run"] + apply_step["env"]["LEDGER"])
        commit_step = next(s for s in steps if s.get("name") == "Commit feedback ledger")
        self.assertIn("git push origin HEAD:main", commit_step["run"])
        self.assertIn("data/feedback.json", commit_step["run"])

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
