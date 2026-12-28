"""Offline tests: deterministic fixtures, no live calls, no script execution."""

import io
import json
import sqlite3
import tarfile
import tempfile
import unittest
from pathlib import Path

from resource_radar.catalog import Catalog, canonicalize
from resource_radar.parsers import (
    classify,
    parse_carrot,
    parse_chinese_indie_dev,
    parse_free_api_cn,
    parse_free_llm_apis,
    parse_freellm_apis,
    parse_hellogithub,
    parse_markdown,
    parse_mcp_servers,
    parse_public_apis,
    parse_selfhosted_tar,
    parse_student_resources,
)

SAMPLE = """# Video tools
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) - download videos
- [Example](https://example.com/?utm_source=spam) - utility
## AI models
- [Ollama](https://ollama.com/) - local AI models
"""


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "db.sqlite3"
        self.cat = Catalog(self.db_path)

    def tearDown(self):
        self.cat.close()
        self.tmp.cleanup()

    def test_parsing_and_normalization(self):
        rows = list(parse_markdown(SAMPLE, "fmhy"))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1]["url"], "https://example.com/")
        self.assertEqual(rows[2]["section"], "AI models")
        self.assertEqual(canonicalize("http://localhost/x"), "")
        self.assertEqual(canonicalize("file:///etc/passwd"), "")

    def test_import_search_inspect_dedup(self):
        self.cat.import_markdown("fmhy", SAMPLE)
        self.assertEqual(self.cat.count(), 3)
        self.assertEqual(self.cat.search("Ollama")[0]["title"], "Ollama")
        self.assertEqual(self.cat.search("local AI")[0]["title"], "Ollama")
        self.cat.import_markdown("awesome", "# Software\n[Ollama](https://ollama.com/) - another description")
        self.assertEqual(self.cat.count(), 3)
        info = self.cat.inspect("https://ollama.com/")
        self.assertEqual(info["provenance"][0]["source"], "awesome")
        self.assertEqual(len(info["provenance"]), 2)
        self.assertEqual(info["source_count"], 2)
        self.assertEqual(info["category"], "ai-models")
        sections = {p["source"]: p["section"] for p in info["provenance"]}
        self.assertEqual(sections["awesome"], "Software")
        self.assertEqual(sections["fmhy"], "AI models")
        hits = self.cat.search("Ollama", source="awesome")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["source_count"], 2)
        self.assertEqual(hits[0]["sources"], ["awesome", "fmhy"])
        self.assertFalse(self.cat.inspect("https://missing.invalid")["found"])

    def test_unknown_source_and_invalid_empty_data(self):
        with self.assertRaises(ValueError):
            self.cat.import_markdown("unknown", SAMPLE)
        with self.assertRaises(ValueError):
            self.cat.import_markdown("fmhy", "no links")
        self.assertEqual(self.cat.count(), 0)

    def test_source_filter(self):
        self.cat.import_markdown("fmhy", SAMPLE)
        self.assertEqual(self.cat.search("Ollama", source="awesome"), [])

    def test_userscript_html_summary_import(self):
        text = '# Extensions\n<summary><a href="https://github.com/example/userscript/#readme">YouTube Helper</a> - Enhance the page.</summary><br>'
        self.cat.import_markdown("awesome_userscripts", text)
        hits = self.cat.search("YouTube", source="awesome_userscripts")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["description"], "Enhance the page.")
        self.assertEqual(hits[0]["url"], "https://github.com/example/userscript")
        self.assertEqual(hits[0]["section"] if "section" in hits[0] else "Extensions", "Extensions")
        info = self.cat.inspect("https://github.com/example/userscript")
        self.assertEqual(info["provenance"][0]["section"], "Extensions")
        self.assertEqual(info["category"], "userscript")

    def test_metadata_fields_and_taxonomy(self):
        records = list(parse_mcp_servers("- [GitHub](https://github.com/github/github-mcp-server) 📇 ☁️ - Repos, issues, PRs, code search.\n"))
        self.cat.import_records("awesome_mcp_servers", records)
        info = self.cat.inspect("https://github.com/github/github-mcp-server")
        self.assertTrue(info["found"])
        self.assertEqual(info["category"], "mcp")
        self.assertEqual(info["description"], "Repos, issues, PRs, code search.")
        self.assertEqual(info["status"], "unknown")
        self.assertEqual(info["source_count"], 1)

    def test_migration_from_legacy_schema(self):
        legacy = Path(self.tmp.name) / "legacy.sqlite3"
        db = sqlite3.connect(legacy)
        db.executescript("""
            CREATE TABLE resources (id TEXT PRIMARY KEY, url TEXT UNIQUE NOT NULL, title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT '',
                first_seen INTEGER NOT NULL, last_seen INTEGER NOT NULL);
            CREATE TABLE occurrences (resource_id TEXT NOT NULL, source TEXT NOT NULL,
                origin TEXT NOT NULL, PRIMARY KEY (resource_id, source));
            CREATE TABLE source_runs (source TEXT PRIMARY KEY, updated INTEGER, imported INTEGER DEFAULT 0,
                error TEXT NOT NULL DEFAULT '');
        """)
        db.execute("INSERT INTO resources VALUES('r1','https://ollama.com/','Ollama','local AI','AI models',1,1)")
        db.execute("INSERT INTO occurrences VALUES('r1','fmhy','https://fmhy.net/single-page.md')")
        db.commit()
        db.close()
        migrated = Catalog(legacy)
        try:
            info = migrated.inspect("https://ollama.com/")
            self.assertEqual(info["category"], "ai-models")
            self.assertEqual(info["source_count"], 1)
            self.assertEqual(info["status"], "unknown")
            self.assertEqual(info["provenance"][0]["section"], "AI models")
            self.assertEqual(info["provenance"][0]["raw_title"], "Ollama")
        finally:
            migrated.close()


class ParserTests(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(classify("AI models"), "ai-models")
        self.assertEqual(classify("Video tools"), "media")
        self.assertEqual(classify("Free hosting"), "hosting")
        self.assertEqual(classify("域名注册"), "domain")
        self.assertEqual(classify("Misc"), "other")
        self.assertEqual(classify("Misc", "public_apis"), "api")

    def test_public_apis(self):
        text = """### Animals
| API | Description | Auth | HTTPS | CORS |
|---|:---|:---|:---|:---|
| [Cat Facts](https://catfact.ninja/) | Daily cat facts | No | Yes | Yes |
| [Dog API](https://dog.ceo/dog-api/) | Dog facts | `apiKey` | Yes | Unknown |
"""
        rows = list(parse_public_apis(text))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["title"], "Cat Facts")
        self.assertEqual(rows[0]["section"], "Animals")
        self.assertEqual(rows[0]["category"], "api")
        self.assertIn("CORS: Yes", rows[0]["description"])

    def test_mcp_servers(self):
        text = """## Server Implementations
### 🔗 <a name="aggregators"></a>Aggregators
- [GitHub](https://github.com/github/github-mcp-server) [![badge](https://glama.ai/x.svg)](https://glama.ai/x) 📇 ☁️ - Repos, issues, PRs, code search.
"""
        rows = list(parse_mcp_servers(text))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "GitHub")
        self.assertEqual(rows[0]["url"], "https://github.com/github/github-mcp-server")
        self.assertEqual(rows[0]["description"], "Repos, issues, PRs, code search.")
        self.assertEqual(rows[0]["section"], "Aggregators")

    def test_selfhosted_yaml_tar(self):
        yaml_doc = """name: Ollama
website_url: https://ollama.com/
source_code_url: https://github.com/ollama/ollama
description: Run large language models locally.
licenses:
  - MIT
platforms:
  - Docker
tags:
  - Generative Artificial Intelligence (GenAI)
stargazers_count: 191527
updated_at: '2026-12-26'
"""
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
            data = yaml_doc.encode()
            info = tarfile.TarInfo("repo-master/software/ollama.yml")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        rows = list(parse_selfhosted_tar(buffer.getvalue()))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Ollama")
        self.assertEqual(rows[0]["license"], "MIT")
        self.assertEqual(rows[0]["github_stars"], 191527)
        self.assertEqual(rows[0]["last_commit"], "2026-12-26")
        self.assertEqual(rows[0]["category"], "selfhosted")

    def test_free_llm_apis(self):
        payload = {"providers": [{"name": "Aion", "category": "provider_api", "url": "https://aion.example/keys",
                                   "description": "Free tier; requires a payment card."}]}
        rows = list(parse_free_llm_apis(json.dumps(payload)))
        self.assertEqual(rows[0]["title"], "Aion")
        self.assertEqual(rows[0]["requires_card"], 1)
        self.assertEqual(rows[0]["category"], "ai-models")

    def test_freellm_apis(self):
        payload = {"generated_at": "2026-12-27", "providers": [
            {"provider": "Groq", "api_key_url": "https://groq.com/keys", "status": "Operational",
             "tagline": "Fast inference, no credit card."},
            {"provider": "Old", "api_key_url": "https://old.example", "status": "Offline", "tagline": "down"}]}
        rows = list(parse_freellm_apis(json.dumps(payload)))
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(rows[0]["requires_card"], 0)
        self.assertEqual(rows[1]["status"], "dead")
        self.assertIsNotNone(rows[0]["checked_at"])

    def test_chinese_indie_dev(self):
        text = """## 说明
- [ignored](https://example.com/ignored)
## 项目列表
### 2026 年 12 月 28 号添加
#### Zevin - [GitHub](https://github.com/ZEVIN17)
* :white_check_mark: [DoodleShift](https://example.com/doodle)：网页涂鸦创作工具 - [开源仓库](https://github.com/ZEVIN17/DoodleShift)
"""
        rows = list(parse_chinese_indie_dev(text))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "DoodleShift")
        self.assertEqual(rows[0]["section"], "2026 年 12 月 28 号添加")
        self.assertIn("网页涂鸦创作工具", rows[0]["description"])

    def test_free_api_cn(self):
        text = """# 2026-11-28
* **<a id="685">随机jk图片</a>(可在线调用):** 免费API提供随机图片 [接口地址](https://www.free-api.com/doc/685)
* **<a id="386">Bilibili 封面<a/>(可在线调用):** 获取B站封面 [接口地址](https://www.free-api.com/doc/386)
"""
        rows = list(parse_free_api_cn(text))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["title"], "随机jk图片")
        self.assertIn("免费API提供随机图片", rows[0]["description"])
        self.assertEqual(rows[1]["title"], "Bilibili 封面")

    def test_carrot(self):
        text = """<h2>热门 <sub>(2)</sub></h2>
<table><tbody>
<tr><td><img src="x.png"/></td><td><a href="https://www.deepseek.com/">DeepSeek</a></td><td>热门的国产AI 大模型</td></tr>
<tr><td><img src="y.png"/></td><td><a href="https://doubao.com/">豆包</a></td><td>字节跳动旗下AI 智能助手</td></tr>
</tbody></table>
"""
        rows = list(parse_carrot(text))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["title"], "DeepSeek")
        self.assertEqual(rows[0]["description"], "热门的国产AI 大模型")
        self.assertEqual(rows[0]["section"], "热门")

    def test_student_resources(self):
        text = """## 🎒 学生包
| 项目 | 适用地区 | 认证方式 | 核心权益与说明 |
| :--- | :--- | :--- | :--- |
| **[GitHub 学生包](https://education.github.com/pack)** | 全球 | 学校邮箱 | 高质量开发者工具集合 |
"""
        rows = list(parse_student_resources(text))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "GitHub 学生包")
        self.assertEqual(rows[0]["section"], "学生包")
        self.assertEqual(rows[0]["category"], "student")

    def test_hellogithub(self):
        text = """### C 项目
1、[iotop](https://hellogithub.com/periodical/statistics/click?target=https://github.com/Tomas-M/iotop)：终端下的 IO 资源监控工具。
"""
        rows = list(parse_hellogithub(text, 115))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://github.com/Tomas-M/iotop")
        self.assertEqual(rows[0]["section"], "C 项目")
        self.assertIn("IO 资源监控工具", rows[0]["description"])


if __name__ == "__main__":
    unittest.main()
