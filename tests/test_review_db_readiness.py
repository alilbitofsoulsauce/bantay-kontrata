"""Local synthetic SQLite lifecycle tests for the review health endpoint."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app import REVIEW_SCHEMA, create_app


class ReviewDatabaseReadinessTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix="bantay-health-test-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.db = self.root / "review store with spaces" / "test # 100% reviews.sqlite3"
        self.dashboard, self.snapshot = self.dashboard_for("active")

    def dashboard_for(self, edition):
        data = {
            "award": {"records": [{"record_id": "synthetic-award"}]},
            "tender": {"records": [{"bid_reference": "99001001", "notice_title": edition}]},
            "evidence_cases": [],
        }
        canonical = json.dumps(data, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        digest = sha256(canonical.encode("utf-8")).hexdigest()
        path = self.root / f"fixture-{edition}.html"
        path.write_text(
            '<html lang="en"><script id="dataset" type="application/json">'
            + json.dumps({**data, "snapshot_id": digest}) + "</script></html>", encoding="utf-8",
        )
        return path, digest

    def client(self, *, db=None, dashboard=None, mode="local"):
        return create_app(
            db_path=self.db if db is None else db,
            dashboard_path=self.dashboard if dashboard is None else dashboard,
            data_dir=self.root, xai_engine=object(), review_mode=mode, review_token="",
            trusted_hosts=["localhost"], trusted_proxy=False, release_root="",
        ).test_client()

    def health(self, client, code, *, mode="local"):
        response = client.get("/api/health")
        self.assertEqual(response.status_code, code, response.get_json())
        status = response.get_json()
        self.assertEqual(status["status"], "ok" if code == 200 else "degraded")
        self.assertEqual(status["snapshot_id"], self.snapshot)
        self.assertEqual(status["review_mode"], mode)
        self.assertIs(status["db_ready"], code == 200 and mode != "demo")
        self.assertEqual(status["counts"], {"awards": 1, "tenders": 1, "dpwh": 0})
        self.assertIs(status["live_xai_available"], True)
        self.assertIs(status["live_xai_warmed"], True)
        self.assertIs(status["review_token_required"], False)
        self.assertEqual(status["release"]["snapshot_id"], self.snapshot)
        self.assertNotIn(self.db.name, response.get_data(as_text=True))
        return status

    def untouched_probe(self, client, expected):
        before = self.db.read_bytes()
        files = set(self.db.parent.iterdir())
        self.health(client, expected)
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual(set(self.db.parent.iterdir()), files)

    def test_ordinary_store_initialized_once_keeps_api_status_and_contents_at_portable_filename(self):
        client = self.client()
        self.assertTrue(self.db.is_file())
        self.untouched_probe(client, 200)
        got = client.get("/api/reviews", query_string={"snapshot_id": self.snapshot})
        self.assertEqual(got.status_code, 200)
        self.assertEqual(got.get_json(), {
            "schema": REVIEW_SCHEMA, "snapshot_id": self.snapshot, "revision": 0, "entries": [],
        })

    def test_removed_store_remains_missing_during_health_poll_and_can_be_restored(self):
        client = self.client()
        self.health(client, 200)
        backup = self.root / "disposable-backup.sqlite3"
        self.db.replace(backup)
        state = set(self.db.parent.iterdir())
        for _ in range(2):
            self.health(client, 503)
            self.assertFalse(self.db.exists(), "Readiness must not recreate a missing review DB")
            self.assertEqual(set(self.db.parent.iterdir()), state)
        self.assertEqual(client.get("/").status_code, 200)
        backup.replace(self.db)
        self.untouched_probe(client, 200)

    def test_empty_and_wrong_schema_are_degraded_without_opening_as_history_or_repairing(self):
        client = self.client()
        self.db.unlink()
        self.db.write_bytes(b"")
        self.untouched_probe(client, 503)

        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE unrelated_fixture (line TEXT)")
            db.execute("INSERT INTO unrelated_fixture VALUES ('synthetic')")
        self.untouched_probe(client, 503)

    def test_names_alone_are_not_enough_if_a_review_table_lacks_required_columns(self):
        client = self.client()
        self.untouched_probe(client, 200)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DROP TABLE review_changes")
            db.execute("CREATE TABLE review_changes (snapshot_id TEXT, revision INTEGER, recorded_at TEXT, source TEXT)")
        self.untouched_probe(client, 503)

    def test_healthy_sqlite_for_another_snapshot_is_not_ready_for_the_active_one(self):
        active = self.client()
        older_dashboard, older_snapshot = self.dashboard_for("older")
        older_db = self.root / "older store.sqlite3"
        older = self.client(db=older_db, dashboard=older_dashboard)
        old_health = older.get("/api/health")
        self.assertEqual(old_health.status_code, 200)
        self.assertEqual(old_health.get_json()["snapshot_id"], older_snapshot)
        self.assertNotEqual(older_snapshot, self.snapshot)
        # Update only the isolated path, not the Flask active snapshot binding.
        older_db.replace(self.db)
        self.untouched_probe(active, 503)

    def test_demo_returns_healthy_without_connecting_or_touching_db_path(self):
        with patch("app.sqlite3.connect", side_effect=AssertionError("Demo opened SQLite")):
            demo = self.client(mode="demo")
            self.health(demo, 200, mode="demo")
            self.assertFalse(self.db.parent.exists())
            reviews = demo.get("/api/reviews", query_string={"snapshot_id": self.snapshot})
            self.assertEqual(reviews.status_code, 200)
            self.assertEqual(reviews.get_json()["entries"], [])
            self.assertFalse(self.db.exists())

            self.db.parent.mkdir()
            self.db.write_bytes(b"plain synthetic fixture, not SQLite")
            self.health(demo, 200, mode="demo")
            self.assertEqual(self.db.read_bytes(), b"plain synthetic fixture, not SQLite")


if __name__ == "__main__":
    unittest.main()
