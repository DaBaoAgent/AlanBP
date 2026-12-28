"""Offline tests for P1a: link checks, new sources, script sources and search upgrades."""

import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from resource_radar import catalog as catalog_mod
from resource_radar import userscripts as userscripts_mod
from resource_radar.catalog import Catalog
from resource_radar.parsers import (
    parse_awesome_privacy_yaml,
    parse_cloudflare_selfhosted,
    parse_free_domains,
    parse_free_for_life,
    parse_free_programming_books_tar,
    parse_open_source_alternatives,
    parse_openuserjs_html,
    parse_scriptcat_item,
    parse_stack_on_a_budget_tar,
    parse_student_dev_discounts,
)


class NewParserTests(unittest.TestCase):
    def test_free_for_life(self):
        text = "# Free For Life\n## APIs, Data and ML\n| Website | Description |\n|:-:|-|\n" \
               "| [Abstract API](https://www.abstractapi.com) | API suite for validation. |\n" \
               "| [BadRow](https://example.com/x) | no trailing pipe |\n"
        rows = list(parse_free_for_life(text))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["title"], "Abstract API")
        self.assertEqual(rows[0]["section"], "APIs, Data and ML")
        self.assertEqual(rows[0]["category"], "api")
        self.assertEqual(rows[0]["description"], "API suite for validation.")

    def test_open_source_alternatives(self):
        text = "## Sponsors\n- [Sponsor](https://sponsor.example) - paid\n## Developer Tools\n" \
               "- **[Cayu](https://openalternative.co/cayu)** - Agent framework `Apache-2.0` `⭐ 974`\n" \
               "- [Agno](https://openalternative.co/agno) - Agents `MIT` `⭐ 2.6K`\n"
        rows = list(parse_open_source_alternatives(text))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["title"], "Cayu")
        self.assertEqual(rows[0]["github_stars"], 974)
        self.assertEqual(rows[0]["license"], "Apache-2.0")
        self.assertEqual(rows[0]["description"], "Agent framework")
        self.assertEqual(rows[1]["github_stars"], 2600)

    def test_cloudflare_selfhosted(self):
        text = "## Analytics\n| Project | Description |\n|---|---|\n" \
               "| **[Counterscale](https://github.com/benvinegar/counterscale)**<br>" \
               '<img alt="stars" src="https://img.shields.io/github/stars/x?style=flat">' \
               '<img alt="MIT" src="https://img.shields.io/badge/MIT-lightgrey"> | ' \
               "Google Analytics alternative.<br>R2 + Workers |\n"
        rows = list(parse_cloudflare_selfhosted(text))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Counterscale")
        self.assertEqual(rows[0]["license"], "MIT")
        self.assertEqual(rows[0]["category"], "selfhosted")
        self.assertIn("Google Analytics alternative", rows[0]["description"])

    def test_student_dev_discounts(self):
        text = "## Source Code Repos\n  * [GitHub](https://education.github.com/pack) [FREE] - Student pack.\n"
        rows = list(parse_student_dev_discounts(text))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "GitHub")
        self.assertEqual(rows[0]["description"], "Student pack.")
        self.assertEqual(rows[0]["category"], "student")

    def test_free_domains(self):
        text = " | Domain | About | Repository | Availability | \n|---|---|---|---|\n" \
               " | [is-a.dev](https://www.is-a.dev/) | Free subdomain. | [is-a-dev/register](https://github.com/is-a-dev/register) | ✅ | \n" \
               " | [dead.dev](https://dead.dev/) | Gone. | — | ❌ | \n"
        rows = list(parse_free_domains(text))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "is-a.dev")
        self.assertEqual(rows[0]["repo_url"], "https://github.com/is-a-dev/register")
        self.assertEqual(rows[0]["category"], "domain")

    def test_awesome_privacy_yaml(self):
        text = "categories:\n- name: Essentials\n  sections:\n  - name: Password Managers\n    services:\n" \
               "    - name: Bitwarden\n      url: https://bitwarden.com\n      openSource: true\n" \
               "      description: |\n        Open source manager.\n        Cloud sync.\n"
        rows = list(parse_awesome_privacy_yaml(text))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Bitwarden")
        self.assertEqual(rows[0]["category"], "security")
        self.assertEqual(rows[0]["section"], "Essentials / Password Managers")
        self.assertIn("Open source manager.", rows[0]["description"])
        self.assertTrue(rows[0]["description"].endswith("[开源]"))

    def test_stack_on_a_budget_tar(self):
        page = "# App hosting\n\n## Alwaysdata\n\n[Pricing page](https://alwaysdata.com/)\n\n" \
               "* *Free tier*: up to 100MB overall\n* *Credit card required*: No\n"
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
            data = page.encode()
            info = tarfile.TarInfo("stack-master/pages/app-hosting.md")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        rows = list(parse_stack_on_a_budget_tar(buffer.getvalue()))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Alwaysdata")
        self.assertEqual(rows[0]["url"], "https://alwaysdata.com/")
        self.assertEqual(rows[0]["section"], "App hosting")
        self.assertEqual(rows[0]["requires_card"], 0)
        self.assertIn("Free tier", rows[0]["description"])

    def test_free_programming_books_tar(self):
        book = "### Introduction\n* [A Book](https://example.com/book) - Jane Doe (PDF)\n" \
               "* [Same Book](https://example.com/book) - duplicate\n"
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
            data = book.encode()
            info = tarfile.TarInfo("fpb-main/books/free-programming-books-zh.md")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        rows = list(parse_free_programming_books_tar(buffer.getvalue()))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["category"], "learning")
        self.assertIn("zh", rows[0]["section"])

    def test_scriptcat_item(self):
        item = {"id": 367, "name": "OCS 网课助手", "description": "网课工具", "username": "demo",
                "updatetime": 1798436706}
        row = parse_scriptcat_item(item)
        self.assertEqual(row["url"], "https://scriptcat.org/zh-CN/script-show-page/367")
        self.assertEqual(row["category"], "userscript")
        self.assertEqual(row["last_commit"], "2026-12-28")

    def test_openuserjs_html(self):
        text = '<table><tbody><tr class="tr-link"><td><span class="x"></span>' \
               '<a href="/scripts/author/My_Script" class="tr-link-a"><b>My Script</b></a>' \
               '<span class="script-version">1.0</span><p>Helps with things.</p></td>' \
               '<td class="text-center td-fit"><p>12345</p></td></tr></tbody></table>'
        rows = list(parse_openuserjs_html(text))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "My Script")
        self.assertEqual(rows[0]["url"], "https://openuserjs.org/scripts/author/My_Script")
        self.assertEqual(rows[0]["description"], "Helps with things.")


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "db.sqlite3"
        self.cat = Catalog(self.db_path)
        self.cat.import_records("fmhy", [
            {"title": "Ollama", "url": "https://ollama.com/", "description": "本地大模型运行工具",
             "section": "AI models", "source": "fmhy", "github_stars": 90000},
            {"title": "Ollama Mirror", "url": "https://mirror.example/ollama", "description": "本地大模型镜像",
             "section": "AI models", "source": "fmhy", "github_stars": 10},
            {"title": "中文 独立 开发", "url": "https://indie.example/", "description": "开发者项目列表",
             "section": "Projects", "source": "fmhy"},
            {"title": "Free API", "url": "https://freeapi.example/", "description": "免费 接口 服务",
             "section": "APIs", "source": "fmhy"},
        ])
        self.cat.import_records("awesome", [
            {"title": "Ollama", "url": "https://ollama.com/", "description": "llm",
             "section": "Software", "source": "awesome"},
        ])

    def tearDown(self):
        self.cat.close()
        self.tmp.cleanup()

    def test_chinese_bigram_recall(self):
        titles = [r["title"] for r in self.cat.search("本地大模型")]
        self.assertIn("Ollama", titles)
        titles = [r["title"] for r in self.cat.search("大模型", limit=10)]
        self.assertIn("Ollama", titles)
        titles = [r["title"] for r in self.cat.search("独立开发", limit=10)]
        self.assertIn("中文 独立 开发", titles)

    def test_synonyms(self):
        titles = [r["title"] for r in self.cat.search("接口", limit=10)]
        self.assertIn("Free API", titles)
        titles = [r["title"] for r in self.cat.search("ollama 本地", limit=10)]
        self.assertIn("Ollama", titles)

    def test_filters_and_sorting(self):
        api_hits = self.cat.search("工具", category="ai-models")
        self.assertTrue(api_hits)
        self.assertTrue(all(r["category"] == "ai-models" for r in api_hits))
        self.assertEqual(self.cat.search("", category="ai-models")[0]["title"], "Ollama")
        self.assertEqual(self.cat.search("Free", source="awesome"), [])
        stars = self.cat.search("本地大模型", sort="stars")
        self.assertEqual(stars[0]["title"], "Ollama")
        sources = self.cat.search("本地大模型", sort="sources")
        self.assertEqual(sources[0]["source_count"], 2)

    def test_multi_source_boost_and_dead_downrank(self):
        hits = self.cat.search("Ollama", limit=5)
        self.assertEqual(hits[0]["source_count"], 2)
        self.cat.db.execute("UPDATE resources SET status='dead' WHERE title='Ollama'")
        self.cat.db.commit()
        hits = self.cat.search("Ollama", limit=5)
        self.assertEqual(hits[0]["title"], "Ollama Mirror")
        self.assertEqual(hits[1]["title"], "Ollama")
        self.assertEqual(hits[1]["status"], "dead")
        self.assertEqual(self.cat.search("本地大模型", status="ok"), [])
        unknown_only = [r["title"] for r in self.cat.search("本地大模型", status="unknown")]
        self.assertIn("Ollama Mirror", unknown_only)
        dead_only = [r["title"] for r in self.cat.search("本地大模型", status="dead")]
        self.assertEqual(dead_only, ["Ollama"])

    def test_check_updates_status(self):
        calls = []

        def fake_probe(url, timeout=8.0, session=None):
            calls.append(url)
            if "ollama.com" in url:
                return "ok", 200, "http_200"
            if "mirror.example" in url:
                return "dead", 404, "http_404"
            return "unknown", None, "timeout"

        with mock.patch.object(catalog_mod, "probe_url", side_effect=fake_probe):
            summary = self.cat.check(limit=10, workers=2, delay=0.0)
        self.assertEqual(summary["checked"], 4)
        self.assertEqual(summary["ok"], 1)
        self.assertEqual(summary["dead"], 1)
        self.assertEqual(summary["unknown"], 2)
        self.assertEqual(summary["reasons"]["timeout"], 2)
        self.assertEqual(self.cat.inspect("https://ollama.com/")["status"], "ok")
        self.assertEqual(self.cat.inspect("https://mirror.example/ollama")["status"], "dead")
        self.assertEqual(self.cat.inspect("https://mirror.example/ollama")["check_reason"], "http_404")
        self.assertEqual(self.cat.inspect("https://ollama.com/")["check_reason"], "http_200")
        self.assertEqual(len(calls), 4)
        self.assertIsNotNone(self.cat.inspect("https://ollama.com/")["checked_at"])


class UserscriptCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "db.sqlite3"

    def tearDown(self):
        self.tmp.cleanup()

    def test_greasyfork_cache_used_when_blocked(self):
        payload = [{"id": 1, "name": "Demo Script", "url": "https://greasyfork.org/en/scripts/1-demo",
                    "description": "d", "code_url": "https://greasyfork.org/scripts/1/code/demo.user.js"}]
        ok_response = mock.Mock(status_code=200, json=lambda: payload)
        ok_response.raise_for_status.return_value = None
        with mock.patch.object(userscripts_mod, "Catalog", lambda: Catalog(self.db_path)), \
                mock.patch.object(userscripts_mod.requests, "get", return_value=ok_response):
            live = userscripts_mod.search_userscripts("demo")
        self.assertTrue(live["accessed_live"])
        self.assertEqual(live["results"][0]["name"], "Demo Script")

        blocked = mock.Mock(status_code=403)
        with mock.patch.object(userscripts_mod, "Catalog", lambda: Catalog(self.db_path)), \
                mock.patch.object(userscripts_mod.requests, "get", return_value=blocked):
            cached = userscripts_mod.search_userscripts("demo")
        self.assertFalse(cached["accessed_live"])
        self.assertTrue(cached["cached"])
        self.assertEqual(cached["results"][0]["name"], "Demo Script")
        self.assertIn("缓存", cached["degraded"])


if __name__ == "__main__":
    unittest.main()
