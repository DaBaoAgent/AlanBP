"""Offline tests for P3: cross-run state accumulation (check / enrich / sync preservation)."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from resource_radar import catalog as catalog_mod
from resource_radar.catalog import Catalog
from resource_radar.site import build_site


def _rows():
    return [
        {"title": f"Site {i}", "url": f"https://site{i}.example/", "description": "d",
         "section": "▷ Random", "source": "fmhy"}
        for i in range(6)
    ]


class CrossRunCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "run1" / "index.sqlite3"
        self.cat = Catalog(self.db_path)
        self.cat.import_records("fmhy", _rows())
        self.cat.close()

    def tearDown(self):
        self.tmp.cleanup()

    def _probe(self, results):
        def fake(url, timeout=8.0, session=None):
            status, code, reason = results[url]
            return status, code, reason
        return fake

    def test_check_batches_accumulate_across_restored_db(self):
        results = {f"https://site{i}.example/": ("ok", 200, "http_200") for i in range(6)}
        # Run 1: check the first 3 rows, then "save" the sqlite file as the CI cache would.
        cat1 = Catalog(self.db_path)
        with mock.patch.object(catalog_mod, "probe_url", side_effect=self._probe(results)):
            summary1 = cat1.check(limit=3, workers=1)
        cat1.close()
        self.assertEqual(summary1["checked"], 3)
        self.assertEqual(cat2_status(self.db_path)["checked"], 3)
        run1_snapshot = {url: cat3_row(self.db_path, url) for url in results}

        saved = Path(self.tmp.name) / "cache" / "index.sqlite3"
        saved.parent.mkdir(parents=True)
        shutil.copy2(self.db_path, saved)

        # Run 2: restore the saved file and check another batch. New rows are picked
        # first, while run 1 statuses stay intact.
        cat2 = Catalog(saved)
        with mock.patch.object(catalog_mod, "probe_url", side_effect=self._probe(results)):
            summary2 = cat2.check(limit=3, workers=1)
        cat2.close()
        self.assertEqual(summary2["checked"], 3)
        stats = cat2_status(saved)
        self.assertEqual(stats["checked"], 6)
        self.assertEqual(stats["statuses"].get("ok"), 6)
        for url, snapshot in run1_snapshot.items():
            if snapshot[1] is not None:
                self.assertEqual(cat3_row(saved, url), snapshot)

        # Run 3: the oldest checked row rotates back to the front and gets refreshed.
        cat3 = Catalog(saved)
        cat3.db.execute("UPDATE resources SET checked_at=50 WHERE url='https://site1.example/'")
        cat3.db.execute("UPDATE resources SET checked_at=100 WHERE url='https://site0.example/'")
        cat3.db.commit()
        results["https://site1.example/"] = ("dead", 404, "http_404")
        with mock.patch.object(catalog_mod, "probe_url", side_effect=self._probe(results)):
            summary3 = cat3.check(limit=1, workers=1)
        cat3.close()
        self.assertEqual(summary3["checked"], 1)
        self.assertEqual(summary3["dead"], 1)
        refreshed = cat3_row(saved, "https://site1.example/")
        self.assertEqual(refreshed[0], "dead")
        self.assertGreater(refreshed[1], 100)
        self.assertEqual(cat3_row(saved, "https://site0.example/"), ("ok", 100))

    def test_second_rotation_targets_oldest(self):
        cat = Catalog(self.db_path)
        cat.db.execute("UPDATE resources SET checked_at=100 + rowid, status='ok'")
        cat.db.execute("UPDATE resources SET checked_at=10, status='ok' WHERE url='https://site4.example/'")
        cat.db.execute("UPDATE resources SET checked_at=20, status='dead' WHERE url='https://site2.example/'")
        cat.db.commit()
        results = {f"https://site{i}.example/": ("ok", 200, "http_200") for i in range(6)}
        with mock.patch.object(catalog_mod, "probe_url", side_effect=self._probe(results)):
            summary = cat.check(limit=1, workers=1)
        cat.close()
        self.assertEqual(summary["checked"], 1)
        self.assertEqual(cat2_status(self.db_path)["checked"], 6)
        refreshed = cat3_row(self.db_path, "https://site4.example/")
        self.assertEqual(refreshed[0], "ok")
        self.assertGreater(refreshed[1], 20)
        self.assertEqual(cat3_row(self.db_path, "https://site2.example/"), ("dead", 20))


class SyncPreservationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "index.sqlite3"
        self.cat = Catalog(self.db_path)

    def tearDown(self):
        self.cat.close()
        self.tmp.cleanup()

    def test_resync_keeps_check_and_enrich_state(self):
        records = [
            {"title": "Widget", "url": "https://github.com/acme/widget", "section": "Dev", "source": "fmhy"},
            {"title": "Site", "url": "https://site1.example/", "section": "▷ Random", "source": "fmhy"},
        ]
        self.cat.import_records("fmhy", records)
        self.cat.db.execute(
            "UPDATE resources SET status='ok', checked_at=1700000000, check_reason='http_200' "
            "WHERE url='https://site1.example/'")
        self.cat.db.execute(
            "UPDATE resources SET github_stars=42, license='MIT', last_commit='2026-12-01', enriched_at=1700000000 "
            "WHERE url='https://github.com/acme/widget'")
        self.cat.db.commit()
        self.cat.close()

        # Simulate run 2 restoring the cache and syncing again with fresh upstream data.
        self.cat = Catalog(self.db_path)
        self.cat.import_records("fmhy", [
            {"title": "Widget renamed", "url": "https://github.com/acme/widget", "section": "Dev", "source": "fmhy"},
            {"title": "Site", "url": "https://site1.example/", "section": "▷ Random", "source": "fmhy"},
            {"title": "New", "url": "https://new.example/", "section": "▷ Random", "source": "fmhy"},
        ])
        site = self.cat.inspect("https://site1.example/")
        self.assertEqual(site["status"], "ok")
        self.assertEqual(site["checked_at"], 1700000000)
        self.assertEqual(site["check_reason"], "http_200")
        widget = self.cat.inspect("https://github.com/acme/widget")
        self.assertEqual(widget["github_stars"], 42)
        self.assertEqual(widget["license"], "MIT")
        self.assertEqual(widget["last_commit"], "2026-12-01")
        self.assertEqual(self.cat.stats()["checked"], 1)
        self.assertEqual(self.cat.stats()["with_stars"], 1)

    def test_empty_index_recovers_from_cache_loss(self):
        loss_path = Path(self.tmp.name) / "fresh" / "index.sqlite3"
        cat = Catalog(loss_path)
        cat.import_records("fmhy", _rows())
        with mock.patch.object(catalog_mod, "probe_url",
                               return_value=("ok", 200, "http_200")):
            summary = cat.check(limit=6, workers=1)
        stats = cat.stats()
        cat.close()
        self.assertEqual(summary["checked"], 6)
        self.assertEqual(stats["checked"], 6)


class EnrichRotationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cat = Catalog(Path(self.tmp.name) / "db.sqlite3")
        self.cat.import_records("fmhy", [
            {"title": "A", "url": "https://github.com/acme/a", "section": "Dev", "source": "fmhy"},
            {"title": "B", "url": "https://github.com/acme/b", "section": "Dev", "source": "fmhy"},
            {"title": "C", "url": "https://github.com/acme/c", "section": "Dev", "source": "fmhy"},
        ])

    def tearDown(self):
        self.cat.close()
        self.tmp.cleanup()

    def _response(self, status, payload=None):
        response = mock.Mock(status_code=status)
        response.headers = {"x-ratelimit-remaining": "40", "x-ratelimit-reset": "1800000000"}
        response.json.return_value = payload
        return response

    def test_unresolved_repo_rotates_behind_fresh_ones(self):
        called = []

        def fake_get(url, timeout=15, headers=None):
            called.append(url.rsplit("/", 1)[-1])
            if url.endswith("/acme/a"):
                return self._response(404, {})
            return self._response(200, {"stargazers_count": 7, "license": {"spdx_id": "MIT"},
                                        "pushed_at": "2026-12-01T00:00:00Z"})

        with mock.patch.object(catalog_mod.requests, "get", side_effect=fake_get):
            first = self.cat.enrich_github(limit=1, token="", workers=1)
            second = self.cat.enrich_github(limit=1, token="", workers=1)
        self.assertEqual(first["attempted"], 1)
        self.assertEqual(second["repos_resolved"], 1)
        self.assertNotEqual(called[0], called[1])
        self.assertEqual(called[0], "a")
        row_a = self.cat.db.execute(
            "SELECT github_stars, enriched_at FROM resources WHERE url='https://github.com/acme/a'").fetchone()
        self.assertIsNone(row_a["github_stars"])
        self.assertIsNotNone(row_a["enriched_at"])
        refreshed = self.cat.db.execute(
            "SELECT count(*) c FROM resources WHERE github_stars IS NOT NULL").fetchone()["c"]
        self.assertEqual(refreshed, 1)


class SiteCheckedStatsTests(unittest.TestCase):
    def test_meta_and_detail_report_checked_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "db.sqlite3"
            cat = Catalog(db_path)
            cat.import_records("fmhy", _rows()[:2])
            cat.db.execute("UPDATE resources SET status='ok', checked_at=1700000000, check_reason='http_200'")
            cat.db.commit()
            first_id = cat.db.execute("SELECT id FROM resources ORDER BY url LIMIT 1").fetchone()["id"]
            cat.close()
            out = Path(tmp) / "site"
            build_site(db_path, out)
            meta = json.loads((out / "data" / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["checked"], 2)
            self.assertEqual(meta["last_checked"], 1700000000)
            stats = json.loads((out / "api" / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats["checked"], 2)
            self.assertEqual(stats["last_checked"], 1700000000)
            app_js = (out / "assets" / "app.js").read_text(encoding="utf-8")
            self.assertIn("已探活", app_js)
            self.assertIn("检查于", app_js)
            detail = (out / "r" / f"{first_id}.html").read_text(encoding="utf-8")
            self.assertIn("检查于 2023-11-14", detail)


def cat2_status(db_path):
    cat = Catalog(db_path)
    try:
        return cat.stats()
    finally:
        cat.close()


def cat3_row(db_path, url):
    cat = Catalog(db_path)
    try:
        row = cat.db.execute("SELECT status, checked_at FROM resources WHERE url=?", (url,)).fetchone()
        return row["status"], row["checked_at"]
    finally:
        cat.close()


if __name__ == "__main__":
    unittest.main()
