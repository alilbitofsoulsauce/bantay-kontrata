"""Test review API lifecycle against a disposable local, application-created database."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app import REVIEW_SCHEMA, create_app


CASE_KEY = "tender:99001001"
TOKEN = "synthetic-local-review-token"


class ReviewStoreLifecycleTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix="bantay-review-lifecycle-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.store = self.root / "disposable store" / "demo # 100% reviews.sqlite3"
        self.backup = self.root / "offline synthetic backup.sqlite3"
        self.page = self.root / "synthetic snapshot.html"
        payload = {
            "award": {"records": [{"record_id": "synthetic-award"}]},
            "tender": {"records": [{"bid_reference": "99001001", "notice_title": "Synthetic review fixture"}]},
            "evidence_cases": [],
        }
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        self.snapshot = sha256(raw.encode("utf-8")).hexdigest()
        self.page.write_text(
            '<html lang="en"><script id="dataset" type="application/json">'
            + json.dumps(dict(payload, snapshot_id=self.snapshot)) + "</script></html>", encoding="utf-8",
        )

    def client(self, mode="local"):
        app = create_app(
            db_path=self.store, dashboard_path=self.page, data_dir=self.root, xai_engine=object(),
            review_mode=mode, review_token=TOKEN if mode == "private" else "",
            trusted_hosts=["localhost"], trusted_proxy=False, release_root="",
        )
        return app.test_client()

    def edit(self, revision, note):
        return {
            "schema": REVIEW_SCHEMA, "snapshot_id": self.snapshot, "revision": revision, "source": "edit",
            "entries": [{"key": CASE_KEY, "status": "needs_documents", "reviewer": "Synthetic",
                         "evidence_url": "", "evidence_ref": "Local synthetic sheet", "notes": note}],
        }

    def reads(self):
        return [
            ("/api/reviews", {"snapshot_id": self.snapshot}),
            ("/api/reviews/history", {"snapshot_id": self.snapshot, "case_key": CASE_KEY}),
            ("/api/reviews/editions", {}),
            ("/api/reviews/case-history", {"case_key": CASE_KEY}),
        ]

    def assert_unavailable(self, response):
        self.assertEqual(response.status_code, 503, response.get_json())
        payload = response.get_json()
        self.assertEqual(payload, {
            "error": "Local review storage is unavailable. Try again or check the app console.",
        })
        self.assertNotIn(self.store.name, response.get_data(as_text=True))

    def test_removed_database_never_reappears_and_its_exact_restoration_resumes_revision_cas(self):
        self.assertFalse(self.store.parent.exists())
        client = self.client()
        self.assertTrue(self.store.is_file(), "Ordinary application startup creates the review store")
        reviews, history, editions, case_history = self.reads()
        def read(route):
            path, params = route
            response = client.get(path, query_string=params)
            self.assertEqual(response.status_code, 200, response.get_json())
            return response.get_json()

        self.assertEqual(read(reviews)["revision"], 0)
        seed = client.put("/api/reviews", json=self.edit(0, "Original synthetic edit."))
        self.assertEqual(seed.status_code, 200, seed.get_json())
        prior_state = seed.get_json()
        self.assertEqual(prior_state["revision"], 1)
        prior_history = read(history)
        self.assertEqual([row["revision"] for row in prior_history["history"]], [1])
        self.assertEqual(read(editions), {"active": self.snapshot, "editions": []})
        self.assertEqual(read(case_history), {"case_key": CASE_KEY, "edition_history": []})

        original_bytes = self.store.read_bytes()
        self.store.replace(self.backup)
        original_dir = set(self.store.parent.iterdir())
        for path, params in self.reads():
            with self.subTest(path=path):
                self.assert_unavailable(client.get(path, query_string=params))
                self.assertFalse(self.store.exists())
                self.assertEqual(set(self.store.parent.iterdir()), original_dir)
        put = client.put("/api/reviews", json=self.edit(1, "Must not save with missing store."))
        self.assert_unavailable(put)
        self.assertFalse(self.store.exists())
        self.assertEqual(set(self.store.parent.iterdir()), original_dir)
        self.assertEqual(self.backup.read_bytes(), original_bytes)

        self.backup.replace(self.store)
        self.assertEqual(self.store.read_bytes(), original_bytes)
        self.assertEqual(read(reviews), prior_state)
        self.assertEqual(read(history), prior_history)
        stale = client.put("/api/reviews", json=self.edit(0, "Stale fixture."))
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(read(reviews), prior_state)
        self.assertEqual(read(history), prior_history)
        changed = client.put("/api/reviews", json=self.edit(1, "Resumed synthetic edit."))
        self.assertEqual(changed.status_code, 200, changed.get_json())
        state = changed.get_json()
        self.assertEqual(state["revision"], 2)
        self.assertEqual(state["entries"][0]["notes"], "Resumed synthetic edit.")
        self.assertEqual(read(reviews), state)
        events = read(history)["history"]
        self.assertEqual([row["revision"] for row in events], [2, 1])
        self.assertEqual(events[1], prior_history["history"][0])

    def test_malformed_requests_preserve_existing_statuses_before_storage_open(self):
        client = self.client()
        self.store.replace(self.backup)
        other_snapshot = ("0" if self.snapshot[0] != "0" else "1") + self.snapshot[1:]
        with patch("app.sqlite3.connect", side_effect=AssertionError("Invalid request opened SQLite")):
            self.assertEqual(client.put("/api/reviews", json={}).status_code, 400)
            wrong = dict(self.edit(0, "Synthetic edit"), snapshot_id=other_snapshot)
            self.assertEqual(client.put("/api/reviews", json=wrong).status_code, 409)
            self.assertEqual(client.get("/api/reviews/history", query_string={
                "snapshot_id": self.snapshot, "limit": "-1",
            }).status_code, 400)
            self.assertEqual(client.get("/api/reviews").status_code, 409)
            self.assertEqual(client.get("/api/reviews", query_string={"snapshot_id": "bad"}).status_code, 409)
            self.assertEqual(client.get("/api/reviews/history", query_string={"snapshot_id": "bad"}).status_code, 409)
            self.assertEqual(client.get("/api/reviews/case-history", query_string={"case_key": "bad"}).status_code, 400)
        self.assertFalse(self.store.exists())

    def test_demo_and_private_authorization_do_not_touch_removed_store(self):
        private = self.client("private")
        self.store.replace(self.backup)
        with patch("app.sqlite3.connect", side_effect=AssertionError("Denied request opened SQLite")):
            demo = self.client("demo")
            for path, params in self.reads():
                with self.subTest(path=path):
                    self.assertEqual(private.get(path, query_string=params).status_code, 401)
                    self.assertEqual(demo.get(path, query_string=params).status_code, 200)
            edit = self.edit(0, "Sample denied edit.")
            self.assertEqual(private.put("/api/reviews", json=edit).status_code, 401)
            self.assertEqual(demo.put("/api/reviews", json=edit).status_code, 403)
        self.assertFalse(self.store.exists())
        headers = {"X-Review-Token": TOKEN}
        self.assert_unavailable(private.get("/api/reviews", headers=headers,
                                            query_string={"snapshot_id": self.snapshot}))
        self.assert_unavailable(private.put("/api/reviews", headers=headers, json=self.edit(0, "Authorized, missing.")))
        self.assertFalse(self.store.exists())


if __name__ == "__main__":
    unittest.main()
