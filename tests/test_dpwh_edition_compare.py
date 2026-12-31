"""Read-only comparison of disposable, sealed DPWH edition fixtures."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from release_bundle import (
    CASE_FIELDS, CASE_INDEX_NAME, CASE_INDEX_SCHEMA, DASHBOARD_PATH, MANIFEST_NAME,
    MODEL_INPUT_NAME, RELEASE_SCHEMA, VALIDATION_PATH,
    case_fingerprints, install_release, json_bytes, model_inputs, release_files, verify_release,
)
from tools.compare_dpwh_editions import _record, _usable, compare_dpwh_editions


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = "SYNTH-DPWH-01"
FIELDS = ("title", "status", "start_date", "target_end_date", "actual_end_date", "variance_days")


def project(contract=CONTRACT, **changes):
    return {
        "dpwh_contract_id": contract,
        "title": "Synthetic drainage contract",
        "status": "Ongoing",
        "start_date": "2026-01-02",
        "target_end_date": "2026-03-12",
        "actual_end_date": "2026-03-15",
        "variance_days": 3,
        **changes,
    }


class DpwhEditionComparisonTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix="synthetic-dpwh-editions-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.releases = self.root / "sealed"
        self.releases.mkdir()

    def seal(self, name, projects=None, *, legacy=None, historical_duplicate=False):
        stage = self.root / ("stage-" + name)
        folder = stage / "data"
        folder.mkdir(parents=True)
        (folder / "tagum_dpwh.csv").write_bytes(b"synthetic,fixture\n")
        descriptor = model_inputs(folder, ROOT)
        data = {"model_inputs": descriptor, "evidence_cases": []}
        if projects is not None:
            data["projects"] = projects
        if legacy is not None:
            data["dpwh"] = {"records": legacy}
        snapshot = sha256(json_bytes(data).rstrip(b"\n")).hexdigest()
        artifact = stage / DASHBOARD_PATH
        artifact.parent.mkdir()
        artifact.write_bytes(
            b'<html lang="en"><script id="dataset" type="application/json">'
            + json_bytes({**data, "snapshot_id": snapshot}) + b"</script></html>"
        )
        (stage / VALIDATION_PATH).write_bytes(json_bytes({"snapshot_id": snapshot}))
        (stage / MODEL_INPUT_NAME).write_bytes(json_bytes(descriptor))
        if historical_duplicate:
            # Build an authentic old-style last-wins index and manifest without
            # calling today's semantic installer/verification guard. The
            # embedded projects retain every duplicate row and exact amount.
            self.assertIsInstance(projects, list)
            self.assertIsNone(legacy)
            cases = {}
            for row in projects:
                key = row.get("dpwh_contract_id") if isinstance(row, dict) else None
                if isinstance(key, str) and key.strip():
                    observed = {field: row.get(field) for field in CASE_FIELDS["dpwh"]}
                    observed["curated_evidence"] = None
                    cases["dpwh:" + key] = sha256(json_bytes(observed)).hexdigest()
        else:
            cases = case_fingerprints(data)
        (stage / CASE_INDEX_NAME).write_bytes(json_bytes({"schema": CASE_INDEX_SCHEMA, "cases": cases}))
        model_id = sha256(json_bytes(descriptor)).hexdigest()
        if historical_duplicate:
            manifest = json_bytes({
                "schema": RELEASE_SCHEMA, "snapshot_id": snapshot,
                "model_input_id": model_id, "files": release_files(stage),
            })
            (stage / MANIFEST_NAME).write_bytes(manifest)
            release_id = sha256(manifest).hexdigest()
            packet = self.releases / "editions" / release_id
            packet.parent.mkdir(exist_ok=True)
            self.assertFalse(packet.exists())
            stage.rename(packet)
        else:
            release_id, packet = install_release(stage, self.releases, snapshot, model_id)
        return packet, {"release_id": release_id, "snapshot_id": snapshot}

    def tree(self):
        return {
            path.relative_to(self.root).as_posix(): path.read_bytes() if path.is_file() else None
            for path in self.root.rglob("*")
        }

    def compare(self, left, right, contract=CONTRACT):
        complete_before = self.tree()
        try:
            return compare_dpwh_editions(left, right, contract)
        finally:
            self.assertEqual(self.tree(), complete_before)
            self.assertFalse((self.releases / "active.json").exists())
            self.assertFalse(any(p.suffix in {".sqlite", ".sqlite3", ".db"} for p in self.root.rglob("*")))

    def test_exact_contract_reports_only_the_six_raw_fields_even_when_v1_fingerprints_agree(self):
        old = project()
        new = project(title="Synthetic amended drainage contract", status="Completed",
                      target_end_date="2026-03-20", actual_end_date="2026-03-22", variance_days=2)
        self.assertEqual(case_fingerprints({"projects": [old]}), case_fingerprints({"projects": [new]}))
        left, earlier = self.seal("left", [old, project("SYNTH-DPWH-010", title="Unrelated prior title")])
        right, current = self.seal("right", [project("SYNTH-DPWH-010", title="Unrelated changed title"), new])
        self.assertNotEqual(earlier["snapshot_id"], current["snapshot_id"])
        self.assertEqual(self.compare(left, right), {
            "case_key": "dpwh:" + CONTRACT,
            "left": earlier,
            "right": current,
            "same_snapshot": False,
            "comparison": "recorded_difference",
            "fields": {
                field: {"left": old[field], "right": new[field],
                        "comparison": "same" if old[field] == new[field] else "changed"}
                for field in FIELDS
            },
        })
        self.assertEqual(verify_release(left, earlier["release_id"])["snapshot_id"], earlier["snapshot_id"])
        self.assertEqual(verify_release(right, current["release_id"])["snapshot_id"], current["snapshot_id"])

    def test_all_six_known_equal_even_when_scored_values_and_nested_model_copy_differ(self):
        left, earlier = self.seal("left", [project(variance_days=0, variance_days_feat=0, planned_duration_days=50)])
        right, current = self.seal(
            "right",
            [project(variance_days=0, variance_days_feat=15, planned_duration_days=90, anomaly_score=.97)],
            legacy=[project(title="Scored copy only", status="Model label", variance_days=40)],
        )
        self.assertNotEqual(earlier["snapshot_id"], current["snapshot_id"])
        result = self.compare(left, right)
        self.assertEqual(result["comparison"], "same_selected_recorded_fields")
        self.assertEqual(set(result["fields"]), set(FIELDS))
        self.assertTrue(all(item["comparison"] == "same" for item in result["fields"].values()))
        self.assertEqual(result["fields"]["variance_days"], {"left": 0, "right": 0, "comparison": "same"})
        same = self.compare(left, left)
        self.assertTrue(same["same_snapshot"])
        self.assertEqual(same["comparison"], "same_selected_recorded_fields")

    def test_missing_null_and_wrong_raw_types_are_unknown_not_equal_to_observed_zero(self):
        left, _ = self.seal("left", [project(variance_days=0)])
        invalid = project(title="  ", status=42, start_date="2026-02-30",
                          target_end_date=None, variance_days=False)
        del invalid["actual_end_date"]
        right, _ = self.seal("right", [invalid])
        report = self.compare(left, right)
        self.assertEqual(report["comparison"], "comparison_unknown")
        self.assertEqual(set(report["fields"]), set(FIELDS))
        self.assertTrue(all(field["comparison"] == "unknown" for field in report["fields"].values()))
        self.assertTrue(all(field["right"] is None for field in report["fields"].values()))
        self.assertEqual(report["fields"]["variance_days"], {"left": 0, "right": None, "comparison": "unknown"})

        incomplete, _ = self.seal("single-gap", [project(variance_days=0, actual_end_date=None)])
        almost = self.compare(left, incomplete)
        self.assertEqual(almost["comparison"], "comparison_unknown")
        self.assertEqual(sum(item["comparison"] == "same" for item in almost["fields"].values()), 5)
        both_missing = self.compare(incomplete, incomplete)
        self.assertTrue(both_missing["same_snapshot"])
        self.assertEqual(both_missing["comparison"], "comparison_unknown")
        self.assertEqual(both_missing["fields"]["actual_end_date"],
                         {"left": None, "right": None, "comparison": "unknown"})

    def test_a_known_changed_value_still_counts_with_missing_other_fields(self):
        left, _ = self.seal("left", [project()])
        right, _ = self.seal("right", [project(status="Completed", actual_end_date=None, variance_days="3")])
        report = self.compare(left, right)
        self.assertEqual(report["comparison"], "recorded_difference")
        fields = report["fields"]
        self.assertEqual(fields["status"], {"left": "Ongoing", "right": "Completed", "comparison": "changed"})
        self.assertEqual(fields["actual_end_date"], {"left": "2026-03-15", "right": None, "comparison": "unknown"})
        self.assertEqual(fields["variance_days"], {"left": 3, "right": None, "comparison": "unknown"})

    def test_unknown_duplicate_or_damaged_seal_fails_without_writing(self):
        left, _ = self.seal("left", [project()])
        right, _ = self.seal("right", [project("SYNTH-DPWH-010")])
        with self.assertRaisesRegex(ValueError, "No exact DPWH contract in the right release"):
            self.compare(left, right)
        with self.assertRaisesRegex(ValueError, "No exact DPWH contract in the left release"):
            self.compare(left, left, CONTRACT.lower())
        nested_only, _ = self.seal("nested-only", legacy=[project()])
        with self.assertRaisesRegex(ValueError, "No canonical DPWH project list in the right release"):
            self.compare(left, nested_only)
        duplicate_rows = [project(), project(title="Duplicate fixture")]
        duplicate, duplicate_ids = self.seal("duplicate", duplicate_rows, historical_duplicate=True)
        with self.assertRaisesRegex(ValueError, "DPWH contract IDs must be unique"):
            verify_release(duplicate, duplicate_ids["release_id"])
        with self.assertRaisesRegex(ValueError, "Could not verify the right release"):
            self.compare(left, duplicate)
        # Retain the inner defensive selector test independently of the
        # stronger sealed-release refusal.
        with self.assertRaisesRegex(ValueError, "Duplicate exact DPWH contract in the right release"):
            _record({"projects": duplicate_rows}, CONTRACT, "right")
        damaged, _ = self.seal("damaged", [project(status="Completed")])
        with (damaged / DASHBOARD_PATH).open("ab") as artifact:
            artifact.write(b"\n<!-- fixture changed after sealing -->\n")
        with self.assertRaisesRegex(ValueError, "Could not verify the right release"):
            self.compare(left, damaged)

    def test_recorded_variance_must_be_an_integral_day_count(self):
        # Nonfinite JSON cannot be sealed, so exercise the raw boundary separately.
        for value in (float("nan"), float("inf"), float("-inf"), 0.5, True, False, "0"):
            with self.subTest(value=value):
                self.assertIsNone(_usable("variance_days", value))
        self.assertEqual(_usable("variance_days", 0), 0)
        self.assertEqual(_usable("variance_days", -3.0), -3.0)
        self.assertEqual(_usable("title", "  Exact title  "), "  Exact title  ")
