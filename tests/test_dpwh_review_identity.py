"""Synthetic exact-ID consistency across DPWH dashboard publication and review startup."""
from contextlib import redirect_stdout, redirect_stderr
import copy
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import app
import dpwh_release_chronology_fixture as dpwh
import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_tender_closing_clock_audit as synthetic


ROOT = Path(__file__).resolve().parents[1]
ERROR = "DPWH contract IDs must be unique within each dashboard record list."
PRIVATE_A = "SYNTHETIC_DISTINCT_FIRST_RECORD"
PRIVATE_B = "SYNTHETIC_DISTINCT_SECOND_RECORD"
NOTE = "SYNTHETIC_PRIVATE_REVIEW_NOTE"


def project(key, title=None, amount=1000):
    return {
        "dpwh_contract_id": key,
        "project_name": "Fictional project " + key if title is None else title,
        "project_status": "Completed", "abc_php": amount, "contract_cost_php": amount - 10,
        "start_date": "2024-03-01", "actual_completion_date": "2024-02-29",
    }


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
            for p in root.rglob("*")}


def legacy_fingerprints(data):
    """Independent prior last-write / projects-or-legacy index for this fixture.

    No private reports or curated evidence cases are present. In particular,
    a malformed packet must not rely on the new identity guard to construct
    its manifest or index: an old index could mask two rows under one key.
    """
    assert data.get("evidence_cases", []) == []
    result = {}
    for kind, field in (("award", "record_id"), ("tender", "bid_reference"), ("dpwh", "dpwh_contract_id")):
        group = data.get(kind, {})
        records = group.get("records", []) if isinstance(group, dict) else []
        rows = (data.get("projects") or records) if kind == "dpwh" else records
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict) or not isinstance(row.get(field), str) or not row[field].strip():
                continue
            observed = {name: row.get(name) for name in bundle.CASE_FIELDS[kind]}
            observed["curated_evidence"] = None
            result[f"{kind}:{row[field]}"] = dpwh.sha(bundle.json_bytes(observed))
    return result


class DPWHReviewIdentityTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="synthetic-dpwh-review-identity-")
        self.addCleanup(tmp.cleanup)
        self.scratch = Path(tmp.name)
        self.data_dir = self.scratch / "curated-input"
        self.data_dir.mkdir()
        (self.data_dir / "tagum_dpwh.csv").write_bytes(
            dpwh.csv_bytes([dpwh.project("007"), dpwh.project("7")], fields=dpwh.PROJECTION_FIELDS)
        )
        self.first = project("007", PRIVATE_A, 1000)
        self.second = project("007", PRIVATE_B, 4000)
        self.distinct = [
            self.first, project("7"), project("Case"), project("case"),
            project(" 007"), project("007 "), project("old/id"),
        ]
        self.expected_keys = {"award:007", "tender:007"} | {
            "dpwh:" + row["dpwh_contract_id"] for row in self.distinct}

    def base(self, data_dir=None):
        return {
            "award": {"records": [{"record_id": "007", "notice_title": "Separate fictional Award"}]},
            "tender": {"records": [{"bid_reference": "007", "notice_title": "Separate fictional Tender"}]},
            "evidence_cases": [],
            "model_inputs": bundle.model_inputs(self.data_dir if data_dir is None else data_dir, ROOT),
        }

    def invalid_shapes(self):
        valid = self.distinct
        return {
            "modern-conflict": {"projects": [self.first, valid[1], self.second],
                                "dpwh": {"records": [valid[1]]}},
            "legacy-conflict-under-modern": {"projects": valid,
                                             "dpwh": {"records": [self.first, valid[1], self.second]}},
            "modern-identical": {"projects": [self.first, copy.deepcopy(self.first)],
                                 "dpwh": {"records": [valid[1]]}},
            "legacy-only-conflict": {"dpwh": {"records": [self.first, self.second]}},
            "legacy-identical-under-empty-modern": {
                "projects": [], "dpwh": {"records": [self.first, copy.deepcopy(self.first)]}},
        }

    def valid_shapes(self):
        return {
            "modern": {"projects": self.distinct, "dpwh": {"metrics": {"n_flags": 0}}},
            "legacy": {"dpwh": {"records": self.distinct}},
            "legacy-under-empty-modern": {"projects": [], "dpwh": {"records": self.distinct}},
            "legacy-subset-overlap": {"projects": self.distinct,
                                      "dpwh": {"records": [self.first, self.distinct[1]]}},
        }

    def dataset(self, shape, data_dir=None):
        return {**self.base(data_dir), **copy.deepcopy(shape)}

    @staticmethod
    def analysis():
        data = synthetic.analysis_fixture()
        data["award_rows"].at[0, "record_id"] = "007"
        data["tender"]["eval"].at[0, "bid_reference"] = "007"
        return data

    def run_cli(self, shape, *args):
        def assembled(analysis, data_dir):
            return self.dataset(shape, data_dir)
        with patch.object(sys, "argv", ["publish_dashboard.py", *map(str, args)]), \
                redirect_stdout(StringIO()), redirect_stderr(StringIO()), \
                patch.object(publisher, "analyze", side_effect=lambda _: self.analysis()), \
                patch.object(publisher, "dashboard_data", side_effect=assembled):
            publisher.main()

    def refuse(self, operation, error=ValueError):
        with self.assertRaises(error) as err:
            operation()
        self.assertIn(ERROR, str(err.exception))
        for private in (PRIVATE_A, PRIVATE_B, NOTE, "dpwh:007", str(self.scratch)):
            self.assertNotIn(private, str(err.exception))

    def write_page(self, path, dataset):
        snapshot = dpwh.sha(bundle.json_bytes(dataset).rstrip(b"\n"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'<html lang="en"><script id="dataset" type="application/json">'
                         + bundle.json_bytes({**dataset, "snapshot_id": snapshot}) + b"</script></html>")
        return snapshot

    def packet(self, folder, shape):
        """Assemble an old-style correctly hashed packet without install_release."""
        data_dir = folder / "data"
        data_dir.mkdir(parents=True)
        bundle.copy_release_data(self.data_dir, data_dir)
        data = self.dataset(shape, data_dir)
        snapshot = self.write_page(folder / bundle.DASHBOARD_PATH, data)
        descriptor = bundle.json_bytes(data["model_inputs"])
        (folder / bundle.MODEL_INPUT_NAME).write_bytes(descriptor)
        (folder / bundle.VALIDATION_PATH).write_bytes(bundle.json_bytes({"snapshot_id": snapshot}))
        (folder / bundle.CASE_INDEX_NAME).write_bytes(bundle.json_bytes({
            "schema": bundle.CASE_INDEX_SCHEMA, "cases": legacy_fingerprints(data),
        }))
        model_id = dpwh.sha(descriptor)
        manifest = bundle.json_bytes({
            "schema": bundle.RELEASE_SCHEMA, "snapshot_id": snapshot,
            "model_input_id": model_id, "files": bundle.release_files(folder),
        })
        (folder / bundle.MANIFEST_NAME).write_bytes(manifest)
        release_id = dpwh.sha(manifest)
        self.assertEqual(json.loads(manifest)["files"], bundle.release_files(folder))
        self.assertEqual(dpwh.sha((folder / bundle.MANIFEST_NAME).read_bytes()), release_id)
        self.assertEqual(synthetic.payload(folder / bundle.DASHBOARD_PATH)["snapshot_id"], snapshot)
        return release_id, snapshot, model_id

    def local(self, db, *, dashboard=None, release_root=""):
        return app.create_app(
            db_path=db, dashboard_path=dashboard, data_dir=self.data_dir,
            xai_engine=object(), review_mode="local", review_token="",
            trusted_hosts=["localhost"], trusted_proxy=False, release_root=release_root,
        ).test_client()

    def test_actual_direct_writer_and_default_cli_reject_before_any_artifact_write(self):
        prior = self.scratch / "prior-direct-review"
        good = self.valid_shapes()["modern"]
        # Produce the existing artifacts with the actual writer, not sentinel
        # files. A rejected rebuild must preserve every one of the seven.
        publisher.publish(self.analysis(), prior, self.data_dir, dataset=self.dataset(good))
        original = files(prior)
        self.assertEqual(len(original), 7)
        absent = self.scratch / "must-not-be-created"
        inputs = files(self.data_dir)
        for name, shape in self.invalid_shapes().items():
            with self.subTest(shape=name):
                doc = self.dataset(shape)
                self.refuse(lambda: bundle.validate_dpwh_review_identities(doc))
                self.refuse(lambda: bundle.case_fingerprints(doc))
                for output in (prior, absent):
                    self.refuse(lambda: publisher.publish(self.analysis(), output, self.data_dir, dataset=doc))
                    self.refuse(lambda: self.run_cli(shape, "--data", self.data_dir, "--output", output))
                    self.assertEqual(files(prior), original)
                    self.assertFalse(absent.exists())
                    self.assertEqual(files(self.data_dir), inputs)

    def test_private_opt_in_rejects_duplicate_view_even_with_valid_release_bound_original(self):
        source = self.scratch / "source archive"
        source.mkdir()
        row = dpwh.project("007")
        original = source / "synthetic.csv"
        original.write_bytes(dpwh.csv_bytes([row]))
        edition, rid = dpwh.seal(source, "source", [row], dpwh.sha(original.read_bytes()))
        release_root = edition.parents[1]
        data_dir = edition / "data"
        retained_source = files(source)
        output = self.scratch / "private-duplicate-review"
        for name in ("modern-conflict", "legacy-conflict-under-modern"):
            with self.subTest(shape=name):
                self.refuse(lambda: self.run_cli(
                    self.invalid_shapes()[name], "--data", data_dir, "--output", output,
                    "--include-dpwh-release-completion-chronology-audit",
                    "--dpwh-original", original, "--dpwh-source-release-root", release_root,
                    "--dpwh-source-release-id", rid,
                ))
                self.assertFalse(output.exists())
                self.assertEqual(files(source), retained_source)

    def test_preexisting_old_style_duplicate_seals_cannot_install_verify_or_activate(self):
        releases = self.scratch / "sealed-root"
        releases.mkdir()
        good_stage = self.scratch / "good-stage"
        good_id, good_snapshot, good_model = self.packet(good_stage, self.valid_shapes()["modern"])
        installed_id, good_edition = bundle.install_release(good_stage, releases, good_snapshot, good_model)
        self.assertEqual(installed_id, good_id)
        bundle.activate_release(releases, good_id)
        for name, shape in self.invalid_shapes().items():
            with self.subTest(shape=name):
                stage = self.scratch / ("bad-stage-" + name)
                rid, snapshot, model = self.packet(stage, shape)
                staged_before = files(stage)
                root_before = files(releases)
                # The synthetic manifest, snapshot and old case index are all
                # internally consistent. Rejection is the duplicate check, not
                # a corrupted seal or an installer shortcut.
                self.refuse(lambda: bundle.verify_release(stage, rid))
                self.refuse(lambda: bundle.install_release(stage, releases, snapshot, model))
                self.assertEqual(files(stage), staged_before)
                self.assertEqual(files(releases), root_before)
                self.assertFalse((releases / "editions" / rid).exists())
                # Independent already-installed historical packet. This does
                # not call install_release and reproduces the old index bytes.
                historical = releases / "editions" / rid
                shutil.copytree(stage, historical)
                old_bad = files(releases)
                self.refuse(lambda: bundle.verify_release(historical, rid))
                self.refuse(lambda: bundle.activate_release(releases, rid))
                self.assertEqual(files(releases), old_bad)
                self.assertEqual(bundle.active_release(releases)[:2], (good_edition, good_id))
        self.assertEqual(bundle.active_release(releases)[2]["snapshot_id"], good_snapshot)

    def test_actual_sealed_publisher_does_not_replace_active_release_or_install_duplicate(self):
        release_root = self.scratch / "published-releases"
        good = self.valid_shapes()["legacy-subset-overlap"]
        self.run_cli(good, "--data", self.data_dir, "--release-root", release_root, "--activate")
        before = files(release_root)
        active_id = bundle.active_release(release_root)[1]
        for name, shape in self.invalid_shapes().items():
            with self.subTest(shape=name):
                self.refuse(lambda: self.run_cli(
                    shape, "--data", self.data_dir, "--release-root", release_root, "--activate"))
                self.assertEqual(files(release_root), before)
                self.assertEqual(bundle.active_release(release_root)[1], active_id)

    def test_dashboard_and_historical_seal_rejected_before_any_review_db_init(self):
        good_page = self.scratch / "ordinary-valid.html"
        snapshot = self.write_page(good_page, self.dataset(self.valid_shapes()["modern"]))
        previous_db = self.scratch / "review.sqlite3"
        client = self.local(previous_db, dashboard=good_page)
        item = {
            "schema": app.REVIEW_SCHEMA, "snapshot_id": snapshot, "revision": 0, "source": "edit",
            "entries": [{"key": "dpwh:007", "status": "needs_documents", "reviewer": "Synthetic",
                         "evidence_url": "", "evidence_ref": "Fictional evidence", "notes": NOTE}],
        }
        saved = client.put("/api/reviews", json=item)
        self.assertEqual(saved.status_code, 200, saved.get_json())
        previous_state = saved.get_json()
        previous = previous_db.read_bytes()
        no_db = self.scratch / "no-db-parent" / "must-not-create.sqlite3"
        for name, shape in self.invalid_shapes().items():
            with self.subTest(shape=name):
                page = self.scratch / ("old-duplicate-" + name + ".html")
                self.write_page(page, self.dataset(shape))
                self.refuse(lambda: app.load_dashboard_snapshot(page), RuntimeError)
                # Simulate an old active pointer by assembling the packet and
                # pointer independently of the new installer/activation guard.
                historical_root = self.scratch / ("old-release-" + name)
                stage = self.scratch / ("old-packet-" + name)
                rid, _, _ = self.packet(stage, shape)
                shutil.copytree(stage, historical_root / "editions" / rid)
                (historical_root / "active.json").write_bytes(bundle.json_bytes({"release_id": rid}))
                historical_before = files(historical_root)
                for db in (previous_db, no_db):
                    with patch.object(app, "initialize_store",
                                      side_effect=AssertionError("Duplicate opened review DB")) as initialize:
                        self.refuse(lambda: self.local(db, dashboard=page), RuntimeError)
                        self.refuse(lambda: self.local(db, release_root=historical_root), RuntimeError)
                        initialize.assert_not_called()
                    self.assertEqual(previous_db.read_bytes(), previous)
                    self.assertFalse(no_db.parent.exists())
                    self.assertEqual(files(historical_root), historical_before)
                self.assertEqual(client.get("/api/reviews", query_string={"snapshot_id": snapshot}).get_json(),
                                 previous_state)

    def test_unique_literal_ids_legacy_and_cross_list_overlap_remain_supported(self):
        # Preserve all previously legal exact strings and independent typed
        # roles. Overlap between the modern cohort and a legacy scored subset
        # is not an intra-list duplicate.
        data = None
        for name, shape in self.valid_shapes().items():
            with self.subTest(shape=name):
                data = self.dataset(shape)
                self.assertIsNone(bundle.validate_dpwh_review_identities(data))
                self.assertEqual(bundle.case_fingerprints(data), legacy_fingerprints(data))
                self.assertEqual(set(bundle.case_fingerprints(data)), self.expected_keys)
                output = self.scratch / ("valid-output-" + name)
                path = publisher.publish(self.analysis(), output, self.data_dir, dataset=data)
                self.assertEqual(len(files(output)), 7)
                payload = synthetic.payload(path)
                snapshot = payload.pop("snapshot_id")
                self.assertEqual(payload, data)
                self.assertEqual(snapshot, synthetic.snapshot(data))
                loaded = app.load_dashboard_snapshot(path)
                self.assertEqual(loaded.snapshot_id, snapshot)
                self.assertEqual(loaded.keys, self.expected_keys)
                self.assertEqual(loaded.counts, {"awards": 1, "tenders": 1, "dpwh": len(self.distinct)})
                self.assertEqual(loaded.fingerprints, legacy_fingerprints(data))
                # The release reader still accepts older valid canonical data.
                folder = self.scratch / ("old-valid-packet-" + name)
                rid, _, _ = self.packet(folder, shape)
                self.assertEqual(bundle.verify_release(folder, rid)["snapshot_id"], snapshot)
        # On an actual local review store, leading zeros and same-number
        # Award/Tender do not alias the exact DPWH/typed review keys.
        page = self.scratch / "valid-local.html"
        snapshot = self.write_page(page, data)
        client = self.local(self.scratch / "valid-local.sqlite3", dashboard=page)
        keys = ["dpwh:007", "dpwh:7", "award:007", "tender:007"]
        for revision, key in enumerate(keys):
            res = client.put("/api/reviews", json={
                "schema": app.REVIEW_SCHEMA, "snapshot_id": snapshot, "revision": revision,
                "source": "edit", "entries": [{
                    "key": key, "status": "needs_documents", "reviewer": "Synthetic",
                    "evidence_url": "", "evidence_ref": "Fictional", "notes": "Distinct " + key,
                }],
            })
            self.assertEqual(res.status_code, 200, res.get_json())
        state = client.get("/api/reviews", query_string={"snapshot_id": snapshot}).get_json()
        self.assertEqual(state["revision"], len(keys))
        self.assertEqual({e["key"]: e["notes"] for e in state["entries"]},
                         {key: "Distinct " + key for key in keys})


if __name__ == "__main__":
    unittest.main()
