"""Offline tests for P2: keyword taxonomy, reclassify, batched GitHub enrichment and probe reasons."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

from resource_radar import catalog as catalog_mod
from resource_radar.catalog import Catalog, probe_url
from resource_radar.parsers import classify


class KeywordTaxonomyTests(unittest.TestCase):
    def test_long_tail_sections(self):
        self.assertEqual(classify("▷ Chess"), "media")
        self.assertEqual(classify("▷ Live Sports"), "media")
        self.assertEqual(classify("▷ Minecraft Mods"), "media")
        self.assertEqual(classify("▷ Reading / 阅读"), "learning")
        self.assertEqual(classify("▷ Academic Papers"), "learning")
        self.assertEqual(classify("▷ Med School"), "learning")
        self.assertEqual(classify("▷ Wallpapers"), "design")
        self.assertEqual(classify("▷ Temp Mail"), "productivity")
        self.assertEqual(classify("Monitoring", "free_for_dev"), "dev-tools")
        self.assertEqual(classify("Misc"), "other")
        self.assertEqual(classify("Interesting things"), "other")

    def test_title_and_description_fallback(self):
        self.assertEqual(classify("", "fmhy", "Awesome Chess Engine", ""), "media")
        self.assertEqual(classify("▷ Random", "fmhy", "SomeTool", "a free privacy focused password manager"), "security")
        self.assertEqual(classify("▷ Random", "fmhy", "SomeTool", "aaaaaaaaaaaaaaaaaaaa"), "other")

    def test_source_override_still_wins(self):
        self.assertEqual(classify("▷ Chess", "public_apis", "Chess API", ""), "api")


class ReclassifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cat = Catalog(Path(self.tmp.name) / "db.sqlite3")

    def tearDown(self):
        self.cat.close()
        self.tmp.cleanup()

    def test_reclassify_backfills_other(self):
        self.cat.import_records("fmhy", [
            {"title": "Chessable", "url": "https://chess.example/", "description": "Play chess online",
             "section": "▷ Chess", "source": "fmhy", "category": "other"},
            {"title": "Poetry Archive", "url": "https://poetry.example/", "description": "Poems",
             "section": "▷ Quotes / Poetry", "source": "fmhy", "category": "other"},
            {"title": "Mystery", "url": "https://mystery.example/", "description": "qqq",
             "section": "▷ Random", "source": "fmhy", "category": "other"},
        ])
        summary = self.cat.reclassify()
        self.assertEqual(summary["scanned"], 3)
        self.assertEqual(summary["moved"], 2)
        self.assertEqual(self.cat.inspect("https://chess.example/")["category"], "media")
        self.assertEqual(self.cat.inspect("https://poetry.example/")["category"], "learning")
        self.assertEqual(self.cat.inspect("https://mystery.example/")["category"], "other")

    def test_new_import_uses_keywords(self):
        self.cat.import_records("fmhy", [
            {"title": "Mario Kart", "url": "https://mario.example/", "description": "Browser game",
             "section": "▷ Browser Games", "source": "fmhy"},
        ])
        self.assertEqual(self.cat.inspect("https://mario.example/")["category"], "media")


class EnrichTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cat = Catalog(Path(self.tmp.name) / "db.sqlite3")
        self.cat.import_records("fmhy", [
            {"title": "Widget", "url": "https://github.com/acme/widget", "section": "Dev", "source": "fmhy"},
            {"title": "Widget Docs", "url": "https://github.com/acme/widget/tree/main/docs", "section": "Dev", "source": "fmhy"},
            {"title": "Thing", "url": "https://github.com/other/thing", "section": "Dev", "source": "fmhy"},
            {"title": "GitHub Topics", "url": "https://github.com/topics/ai", "section": "Dev", "source": "fmhy"},
        ])

    def tearDown(self):
        self.cat.close()
        self.tmp.cleanup()

    def _response(self, status, payload=None, remaining="40"):
        response = mock.Mock(status_code=status)
        response.headers = {"x-ratelimit-remaining": remaining, "x-ratelimit-reset": "1800000000"}
        response.json.return_value = payload
        return response

    def test_enrich_dedupes_repos_and_updates_rows(self):
        def fake_get(url, timeout=15, headers=None):
            if url.endswith("/acme/widget"):
                return self._response(200, {"stargazers_count": 4321, "license": {"spdx_id": "MIT"},
                                            "pushed_at": "2026-12-01T10:00:00Z"})
            if url.endswith("/other/thing"):
                return self._response(200, {"stargazers_count": 7, "license": {"spdx_id": "NOASSERTION"},
                                            "pushed_at": "2026-11-02T10:00:00Z"}, remaining="39")
            return self._response(404, {}, remaining="38")

        with mock.patch.object(catalog_mod.requests, "get", side_effect=fake_get) as mock_get:
            summary = self.cat.enrich_github(limit=50, token="", workers=1)
        self.assertEqual(mock_get.call_count, 2)
        self.assertEqual(summary["repos_requested"], 2)
        self.assertEqual(summary["repos_resolved"], 2)
        self.assertEqual(summary["updated"], 3)
        self.assertFalse(summary["rate_limited"])
        widget = self.cat.inspect("https://github.com/acme/widget")
        self.assertEqual(widget["github_stars"], 4321)
        self.assertEqual(widget["license"], "MIT")
        self.assertEqual(widget["last_commit"], "2026-12-01")
        docs = self.cat.inspect("https://github.com/acme/widget/tree/main/docs")
        self.assertEqual(docs["github_stars"], 4321)
        thing = self.cat.inspect("https://github.com/other/thing")
        self.assertEqual(thing["github_stars"], 7)
        self.assertEqual(thing["license"], "")

    def test_enrich_stops_on_rate_limit(self):
        def fake_get(url, timeout=15, headers=None):
            return self._response(403, {}, remaining="0")

        with mock.patch.object(catalog_mod.requests, "get", side_effect=fake_get):
            summary = self.cat.enrich_github(limit=50, token="", workers=1)
        self.assertTrue(summary["rate_limited"])
        self.assertEqual(summary["updated"], 0)
        self.assertEqual(summary["rate_limit_remaining"], 0)
        self.assertEqual(summary["rate_limit_reset"], 1800000000)

    def test_enrich_zero_disabled(self):
        summary = self.cat.enrich_github(0)
        self.assertEqual(summary["attempted"], 0)


class ProbeReasonTests(unittest.TestCase):
    def test_timeout_reason(self):
        session = mock.Mock()
        session.request.side_effect = requests.Timeout("read timed out")
        self.assertEqual(probe_url("https://slow.example/", session=session), ("unknown", None, "timeout"))

    def test_http_404_reason(self):
        head = mock.Mock(status_code=404)
        get = mock.Mock(status_code=404)
        session = mock.Mock()
        session.request.side_effect = [head, get]
        self.assertEqual(probe_url("https://gone.example/", session=session), ("dead", 404, "http_404"))

    def test_http_reason_helper(self):
        self.assertEqual(catalog_mod.http_reason(503), "http_503")
        self.assertEqual(catalog_mod.http_reason(None), "no_response")

    def test_site_detail_shows_check_reason_and_dead_badge(self):
        from resource_radar.site import build_site

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "db.sqlite3"
            cat = Catalog(db_path)
            cat.import_records("fmhy", [
                {"title": "Gone Site", "url": "https://gone.example/", "description": "d",
                 "section": "▷ Random", "source": "fmhy"},
                {"title": "Slow Site", "url": "https://slow.example/", "description": "d",
                 "section": "▷ Random", "source": "fmhy"},
            ])
            cat.db.execute("UPDATE resources SET status='dead', checked_at=1700000000, check_reason='http_404' WHERE url='https://gone.example/'")
            cat.db.execute("UPDATE resources SET status='unknown', checked_at=1700000000, check_reason='timeout' WHERE url='https://slow.example/'")
            cat.db.commit()
            gone_id = cat.inspect("https://gone.example/")["id"]
            slow_id = cat.inspect("https://slow.example/")["id"]
            cat.close()
            out = Path(tmp) / "site"
            build_site(db_path, out)
            gone = (out / "r" / f"{gone_id}.html").read_text(encoding="utf-8")
            slow = (out / "r" / f"{slow_id}.html").read_text(encoding="utf-8")
            self.assertIn("疑似失效", gone)
            self.assertIn("HTTP 404", gone)
            self.assertIn("请求超时", slow)
            self.assertIn("dead", (out / "assets" / "app.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
