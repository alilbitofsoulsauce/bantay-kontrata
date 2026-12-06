"""Synthetic-only tests for release activation, edition-aware reviews and mode isolation."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app import ROOT, REVIEW_SCHEMA, create_app
from release_bundle import (
    CASE_INDEX_NAME, CASE_INDEX_SCHEMA, DASHBOARD_PATH, MODEL_INPUT_NAME, VALIDATION_PATH,
    activate_release, active_release, case_fingerprints, install_release, json_bytes, model_inputs,
)


class FakeEngine:
    def get_meta(self):
        return {"presets": []}


class VersionedReleaseTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.releases = self.root / "releases"
        self.releases.mkdir()
        self.db = self.root / "synthetic-reviews.sqlite3"

    def edition(self, name, amount, *, reference="101"):
        stage = self.root / f"stage-{name}"
        data_dir = stage / "data"
        data_dir.mkdir(parents=True)
        (data_dir / "tagum_dpwh.csv").write_bytes(b"synthetic,fixture\n")
        descriptor = model_inputs(data_dir, ROOT)
        data = {
            "award": {"records": [{"record_id": "archive-a"}]},
            "tender": {"records": [{"bid_reference": reference, "notice_title": "Synthetic",
                                    "approved_budget_php": amount}]},
            "model_inputs": descriptor, "evidence_cases": [],
        }
        canonical = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"), sort_keys=True)
        snapshot = sha256(canonical.encode()).hexdigest()
        payload = json.dumps({**data, "snapshot_id": snapshot}, allow_nan=False)
        path = stage / DASHBOARD_PATH
        path.parent.mkdir()
        path.write_text('<html lang="en"><script id="dataset" type="application/json">'
                        + payload + "</script></html>", encoding="utf-8")
        (stage / VALIDATION_PATH).write_bytes(json_bytes({"snapshot_id": snapshot}))
        (stage / MODEL_INPUT_NAME).write_bytes(json_bytes(descriptor))
        (stage / CASE_INDEX_NAME).write_bytes(json_bytes({
            "schema": CASE_INDEX_SCHEMA, "cases": case_fingerprints(data),
        }))
        release_id, destination = install_release(stage, self.releases, snapshot, sha256(json_bytes(descriptor)).hexdigest())
        return release_id, snapshot, destination

    def client(self, **kwargs):
        return create_app(db_path=self.db, release_root=self.releases, xai_engine=FakeEngine(), **kwargs).test_client()

    def review(self, snapshot, case_key="tender:101"):
        return {"schema": REVIEW_SCHEMA, "snapshot_id": snapshot, "revision": 0, "source": "edit", "entries": [{
            "key": case_key, "status": "needs_documents", "reviewer": "Synthetic",
            "evidence_url": "", "evidence_ref": "Fixture 1", "notes": "Do not copy this across editions.",
        }]}

    def test_failed_build_leaves_previous_edition_active(self):
        first_release, snapshot, _ = self.edition("first", 10)
        activate_release(self.releases, first_release)
        from publish_dashboard import publish_release
        source = self.root / "synthetic-source"
        source.mkdir()
        (source / "tagum_dpwh.csv").write_bytes(b"local,input\n")
        with patch("publish_dashboard.analyze", side_effect=ValueError("fixture build failure")):
            with self.assertRaisesRegex(ValueError, "fixture build failure"):
                publish_release(source, self.releases, activate=True)
        self.assertEqual(active_release(self.releases)[1], first_release)
        self.assertEqual(self.client().get("/api/health").json["snapshot_id"], snapshot)
        self.assertEqual(len(list((self.releases / "editions").iterdir())), 1)

    def test_bad_edition_cannot_replace_good_pointer(self):
        first_release, _, _ = self.edition("first", 10)
        activate_release(self.releases, first_release)
        other_release, _, directory = self.edition("second", 12)
        (directory / "data" / "tagum_dpwh.csv").write_bytes(b"altered\n")
        with self.assertRaisesRegex(ValueError, "integrity"):
            activate_release(self.releases, other_release)
        self.assertEqual(active_release(self.releases)[1], first_release)

    def test_history_stays_on_exact_edition_without_automatic_migration(self):
        first_release, first_snapshot, _ = self.edition("first", 10)
        activate_release(self.releases, first_release)
        response = self.client().put("/api/reviews", json=self.review(first_snapshot))
        self.assertEqual(response.status_code, 200, response.json)
        second_release, second_snapshot, _ = self.edition("second", 12)
        activate_release(self.releases, second_release)
        client = self.client()
        self.assertEqual(client.get("/api/reviews", query_string={"snapshot_id": second_snapshot}).json["entries"], [])
        self.assertEqual(client.get("/api/reviews/editions").json["editions"], [first_snapshot])
        older = client.get("/api/reviews", query_string={"snapshot_id": first_snapshot}).json
        self.assertEqual(older["entries"][0]["evidence_ref"], "Fixture 1")
        old_log = client.get("/api/reviews/history", query_string={"snapshot_id": first_snapshot}).json
        self.assertEqual(old_log["history"][0]["revision"], 1)
        self.assertEqual(client.put("/api/reviews", json=self.review(first_snapshot)).status_code, 409)
        exact = client.get("/api/reviews/case-history", query_string={"case_key": "tender:101"}).json
        self.assertEqual(exact["edition_history"][0]["comparison"], "needs_re_review")
        self.assertEqual(exact["edition_history"][0]["snapshot_id"], first_snapshot)
        unrelated = client.get("/api/reviews/case-history", query_string={"case_key": "tender:102"}).json
        self.assertEqual(unrelated["edition_history"], [])
        activate_release(self.releases, first_release)
        self.assertEqual(self.client().get("/api/health").json["snapshot_id"], first_snapshot)

    def test_private_mode_requires_token_for_old_and_current_reads(self):
        release, snapshot, _ = self.edition("first", 10)
        activate_release(self.releases, release)
        client = self.client(review_token="test-team")
        paths = [
            f"/api/reviews?snapshot_id={snapshot}", f"/api/reviews/history?snapshot_id={snapshot}",
            "/api/reviews/editions", "/api/reviews/case-history?case_key=tender:101",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(client.get(path).status_code, 401)
                self.assertEqual(client.get(path, headers={"X-Review-Token": "test-team"}).status_code, 200)

    def test_demo_never_opens_a_configured_db_or_exposes_archives(self):
        release, snapshot, _ = self.edition("first", 10)
        activate_release(self.releases, release)
        # If demo attempted to open SQLite, this ordinary file would fail.
        self.db.write_bytes(b"not a database or real notes")
        client = self.client(trusted_hosts="*", trusted_proxy=True)
        self.assertIn(b'data-review-mode="demo"', client.get("/").data)
        self.assertEqual(client.get("/api/reviews", query_string={"snapshot_id": snapshot}).json["entries"], [])
        self.assertEqual(client.get("/api/reviews/history", query_string={"snapshot_id": snapshot}).json["history"], [])
        self.assertEqual(client.get("/api/reviews/editions").json["editions"], [])
        self.assertEqual(client.put("/api/reviews", json=self.review(snapshot)).status_code, 403)
        self.assertEqual(self.db.read_bytes(), b"not a database or real notes")

    def test_guard_disables_live_scoring_without_hiding_verified_dashboard(self):
        release, snapshot, destination = self.edition("first", 10)
        activate_release(self.releases, release)
        healthy = self.client().get("/api/xai/meta")
        self.assertEqual(healthy.status_code, 200)
        self.assertEqual(healthy.headers["X-Bantay-Release"], release)
        self.assertEqual(healthy.headers["X-Bantay-Snapshot"], snapshot)
        self.assertEqual(healthy.headers["X-Bantay-Verification"], "verified")
        alternate = self.root / "alternate-data"
        alternate.mkdir()
        (alternate / "tagum_dpwh.csv").write_bytes(b"different,input\n")
        mismatched = create_app(db_path=self.db, dashboard_path=destination / DASHBOARD_PATH,
                                data_dir=alternate, xai_engine=FakeEngine()).test_client()
        self.assertEqual(mismatched.get("/").status_code, 200)
        self.assertEqual(mismatched.get("/api/xai/meta").status_code, 503)
        self.assertEqual(mismatched.get("/api/health").json["release"]["verification"], "mismatch")


if __name__ == "__main__":
    unittest.main()
