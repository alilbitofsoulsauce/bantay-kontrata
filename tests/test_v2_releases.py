"""Synthetic-only tests for release activation, edition-aware reviews and mode isolation."""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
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

    def edition(self, name, amount, *, reference="101", projects=None):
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
        if projects is not None:
            data["projects"] = projects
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

    def release_tree(self):
        """Compare all synthetic packet bytes and directory entries across app startup."""
        return {
            item.relative_to(self.releases).as_posix(): item.read_bytes() if item.is_file() else None
            for item in self.releases.rglob("*")
        }

    def test_writable_review_database_inside_selected_release_root_is_rejected_without_writes(self):
        release, _, edition = self.edition("contained-review", 10)
        activate_release(self.releases, release)
        before = self.release_tree()
        nested_db = edition / "private-notes" / "reviews.sqlite3"

        for mode, path, explicit_root in (
            ("local", nested_db, self.releases),
            ("local", self.releases / "reviews.sqlite3", self.releases),
            ("local", self.releases, self.releases),
            ("private", nested_db, self.releases),
            ("local", nested_db, None),  # inherit the configured root
        ):
            with self.subTest(mode=mode, db=path, root=explicit_root), patch.dict(
                "app.os.environ", {"BANTAY_RELEASE_ROOT": str(self.releases)},
            ):
                with patch("app.initialize_store") as initialize:
                    with self.assertRaisesRegex(
                        RuntimeError,
                        r"Review database must be outside the selected release root\. Choose another review database path\.",
                    ):
                        create_app(
                            db_path=path, release_root=explicit_root, review_mode=mode,
                            review_token="synthetic-only" if mode == "private" else "",
                            xai_engine=FakeEngine(),
                        )
                    initialize.assert_not_called()
                self.assertEqual(self.release_tree(), before)
                self.assertFalse(nested_db.parent.exists())

        self.assertEqual(active_release(self.releases)[1], release)

    def test_review_database_sibling_with_shared_prefix_remains_writable_and_seal_is_exact(self):
        release, snapshot, _ = self.edition("sibling-review", 10)
        activate_release(self.releases, release)
        before = self.release_tree()
        sibling_db = self.root / "releases-reviews" / "synthetic.sqlite3"
        client = create_app(
            db_path=sibling_db, release_root=self.releases,
            review_mode="local", review_token="", xai_engine=FakeEngine(),
        ).test_client()

        self.assertTrue(sibling_db.is_file())
        health = client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertIs(health.json["db_ready"], True)
        self.assertEqual(health.json["release"]["release_id"], release)
        current = client.get("/api/reviews", query_string={"snapshot_id": snapshot})
        self.assertEqual(current.status_code, 200)
        self.assertEqual(current.json, {
            "schema": REVIEW_SCHEMA, "snapshot_id": snapshot, "revision": 0, "entries": [],
        })
        self.assertEqual(self.release_tree(), before)
        self.assertEqual(active_release(self.releases)[1], release)

    def test_demo_ignores_contained_database_path_and_keeps_seal_exact(self):
        release, snapshot, edition = self.edition("contained-demo", 10)
        activate_release(self.releases, release)
        before = self.release_tree()
        unused_db = edition / "must-not-create" / "unused.sqlite3"

        with patch("app.initialize_store", side_effect=AssertionError("Demo tried to initialize reviews")), \
                patch("app.check_database_ready", side_effect=AssertionError("Demo checked the review database")):
            client = create_app(
                db_path=unused_db, release_root=self.releases,
                review_mode="demo", review_token="", xai_engine=FakeEngine(),
            ).test_client()
            health = client.get("/api/health")
            self.assertEqual(health.status_code, 200)
            self.assertIs(health.json["db_ready"], False)
            self.assertEqual(health.json["release"]["release_id"], release)
            reviews = client.get("/api/reviews", query_string={"snapshot_id": snapshot})
            self.assertEqual(reviews.status_code, 200)
            self.assertEqual(reviews.json["entries"], [])

        self.assertFalse(unused_db.parent.exists())
        self.assertEqual(self.release_tree(), before)
        self.assertEqual(active_release(self.releases)[1], release)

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

    def test_dpwh_equal_v1_archive_fingerprints_do_not_claim_same_evidence(self):
        def project(contract, **changes):
            return {
                "dpwh_contract_id": contract, "title": "Synthetic drainage work",
                "status": "Ongoing", "barangay": "Synthetic Fixture", "infra_year": 2026,
                "abc_php": 1000, "start_date": "2026-01-01", "target_end_date": "2026-03-12",
                "actual_end_date": "2026-03-15", "variance_days": 3,
                **changes,
            }

        original = [
            project("V1-EQUAL"), project("V1-ABC"), project("V1-REMOVED"), project("V1-NO-OLD"),
        ]
        revised = [
            project("V1-EQUAL", title="Synthetic revised drainage record", status="Completed",
                    target_end_date="2026-03-20", actual_end_date="2026-03-22", variance_days=2),
            project("V1-ABC", abc_php=1400),
            project("V1-NO-OLD", abc_php=1600),
        ]
        first, before_id, before_packet = self.edition("dpwh-v1-old", 10, projects=original)
        second, after_id, after_packet = self.edition("dpwh-v1-current", 10, projects=revised)
        self.assertNotEqual(before_id, after_id)
        before_index = json.loads((before_packet / CASE_INDEX_NAME).read_bytes())
        after_index = json.loads((after_packet / CASE_INDEX_NAME).read_bytes())
        self.assertEqual(before_index["schema"], CASE_INDEX_SCHEMA)
        self.assertEqual(after_index["schema"], CASE_INDEX_SCHEMA)
        equal = "dpwh:V1-EQUAL"
        old_missing = "dpwh:V1-NO-OLD"
        self.assertEqual(before_index["cases"][equal], after_index["cases"][equal])
        self.assertNotEqual(original[0], revised[0])
        self.assertNotEqual(before_index["cases"]["dpwh:V1-ABC"], after_index["cases"]["dpwh:V1-ABC"])

        activate_release(self.releases, first)
        old_client = self.client(review_mode="local", review_token="")
        keys = [f"dpwh:{row['dpwh_contract_id']}" for row in original] + ["award:archive-a", "tender:101"]
        for revision, key in enumerate(keys):
            payload = self.review(before_id, key)
            payload["revision"] = revision
            payload["entries"][0]["notes"] = "Synthetic archived note for " + key
            saved = old_client.put("/api/reviews", json=payload)
            self.assertEqual(saved.status_code, 200, saved.json)
            self.assertEqual(saved.json["revision"], revision + 1)
        archived = old_client.get("/api/reviews", query_string={"snapshot_id": before_id}).json
        archived_entries = {entry["key"]: entry for entry in archived["entries"]}

        with closing(sqlite3.connect(self.db)) as db, db:
            # Rehearse an older synthetic review that had no stored case version.
            db.execute("DELETE FROM review_case_versions WHERE snapshot_id = ? AND case_key = ?",
                       (before_id, old_missing))

        def ledger(snapshot_id):
            with closing(sqlite3.connect(self.db)) as db:
                fingerprints = dict(db.execute(
                    "SELECT case_key, evidence_fingerprint FROM review_case_versions WHERE snapshot_id = ?",
                    (snapshot_id,),
                ))
                schema = db.execute("SELECT name, sql FROM sqlite_master ORDER BY name").fetchall()
                version = db.execute("PRAGMA user_version").fetchone()
            return fingerprints, schema, version

        old_digests, old_schema, old_version = ledger(before_id)
        self.assertEqual(old_digests, {
            key: digest for key, digest in before_index["cases"].items() if key != old_missing
        })
        activate_release(self.releases, second)
        client = self.client(review_mode="local", review_token="")
        self.assertEqual(ledger(before_id), (old_digests, old_schema, old_version))
        self.assertEqual(ledger(after_id), (after_index["cases"], old_schema, old_version))
        stored_db = self.db.read_bytes()
        sealed_tree = self.release_tree()

        expected = {
            equal: "comparison_unknown",
            "dpwh:V1-ABC": "needs_re_review",
            "dpwh:V1-REMOVED": "not_in_current_queue",
            old_missing: "comparison_unknown",
            "award:archive-a": "same_evidence_fields",
            "tender:101": "same_evidence_fields",
        }
        for key, comparison in expected.items():
            with self.subTest(key=key):
                history = client.get("/api/reviews/case-history", query_string={"case_key": key})
                self.assertEqual(history.status_code, 200, history.json)
                self.assertEqual(history.json, {"case_key": key, "edition_history": [{
                    "snapshot_id": before_id, "comparison": comparison, "entry": archived_entries[key],
                }]})
        self.assertEqual(client.get("/api/reviews", query_string={"snapshot_id": before_id}).json, archived)
        active = client.get("/api/reviews", query_string={"snapshot_id": after_id}).json
        self.assertEqual((active["revision"], active["entries"]), (0, []))
        self.assertEqual(self.db.read_bytes(), stored_db)
        self.assertEqual(self.release_tree(), sealed_tree)
        self.assertEqual(active_release(self.releases)[1], second)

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
