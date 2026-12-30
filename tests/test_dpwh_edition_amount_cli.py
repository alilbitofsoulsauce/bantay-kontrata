"""Real CLI boundary for a read-only comparison of two disposable sealed editions."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from release_bundle import (
    CASE_INDEX_NAME, CASE_INDEX_SCHEMA, DASHBOARD_PATH, MODEL_INPUT_NAME,
    VALIDATION_PATH, case_fingerprints, install_release, json_bytes, model_inputs,
)

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools" / "audit_dpwh_edition_amounts.py"
ORIGINAL = ROOT / "tools" / "compare_dpwh_editions.py"
HIDDEN = "UNRELATED_SYNTHETIC_TEXT_NOT_FOR_AMOUNT_REPORT"


def project(identifier, abc, cost):
    return {
        "dpwh_contract_id": identifier, "title": HIDDEN, "status": "Completed",
        "start_date": "2026-01-01", "target_end_date": "2026-02-01",
        "actual_end_date": "2026-02-03", "variance_days": 2,
        "abc_php": abc, "contract_cost_php": cost,
    }


class DpwhEditionAmountCliTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="synthetic-dpwh-amount-cli-")
        self.addCleanup(temp.cleanup)
        self.scratch = Path(temp.name)
        self.root = self.scratch / "sealed"
        self.root.mkdir()

    def seal(self, name, rows):
        stage = self.scratch / name
        data_dir = stage / "data"
        data_dir.mkdir(parents=True)
        (data_dir / "tagum_dpwh.csv").write_bytes(b"synthetic,fixture\n")
        model = model_inputs(data_dir, ROOT)
        payload = {"model_inputs": model, "evidence_cases": [], "dpwh": {"records": []}}
        if rows is not None:
            payload["projects"] = rows
        snapshot = sha256(json_bytes(payload).rstrip(b"\n")).hexdigest()
        artifact = stage / DASHBOARD_PATH
        artifact.parent.mkdir()
        artifact.write_bytes(b'<script id="dataset" type="application/json">'
                             + json_bytes({**payload, "snapshot_id": snapshot}) + b"</script>")
        (stage / VALIDATION_PATH).write_bytes(json_bytes({"snapshot_id": snapshot}))
        (stage / MODEL_INPUT_NAME).write_bytes(json_bytes(model))
        (stage / CASE_INDEX_NAME).write_bytes(json_bytes({
            "schema": CASE_INDEX_SCHEMA, "cases": case_fingerprints(payload),
        }))
        release, path = install_release(stage, self.root, snapshot, sha256(json_bytes(model)).hexdigest())
        return path, {"release_id": release, "snapshot_id": snapshot}

    def tree(self):
        return {p.relative_to(self.scratch): (
            p.lstat().st_mtime_ns,
            str(p.readlink()) if p.is_symlink() else p.read_bytes() if p.is_file() else None,
        ) for p in self.scratch.rglob("*")}

    def invoke(self, *args, cli=CLI):
        before = self.tree()
        # The comparison must run without installed ML/app packages or a review store.
        env = {k: v for k, v in os.environ.items() if not k.startswith("BANTAY_")}
        env.update(BANTAY_DB_PATH=str(self.scratch / "unused-reviews.sqlite3"),
                   BANTAY_RELEASE_ROOT=str(self.root))
        run = subprocess.run([sys.executable, "-I", "-B", "-S", str(cli), *map(str, args)],
                             cwd=self.scratch, env=env, capture_output=True, timeout=30)
        self.assertEqual(self.tree(), before)
        self.assertNotIn(b"Traceback", run.stdout + run.stderr)
        return run

    def assert_input_error(self, *args, code=1):
        run = self.invoke(*args)
        self.assertEqual((run.returncode, run.stdout), (code, b""))
        self.assertTrue(run.stderr.strip())
        self.assertNotIn(os.fsencode(self.scratch), run.stderr)
        self.assertNotIn(HIDDEN.encode(), run.stderr)

    def test_two_explicit_editions_report_exact_roles_without_changing_the_six_field_command(self):
        left, lid = self.seal("l", [project("SYN-ABC", 100000, 80000), project("SYN-ABC-1", 120000, 95000)])
        right, rid = self.seal("r", [project("SYN-ABC-1", 120000.01, 95000), project("SYN-ABC", 100000, 95000)])
        (self.root / "active.json").write_bytes(json_bytes({"release_id": lid["release_id"]}))
        args = ("--left", left, "--right", right)
        run = self.invoke(*args)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        self.assertNotIn(HIDDEN.encode(), run.stdout)
        self.assertEqual(run.stdout, self.invoke(*args).stdout)
        report = json.loads(run.stdout)
        self.assertEqual((report["schema"], report["left"], report["right"], report["same_snapshot"]),
                         ("dpwh-edition-amounts/v1", lid, rid, False))
        self.assertEqual(report["leads"], [
            {"case_key": "dpwh:SYN-ABC", "field": "contract_cost_php", "left": "80000.00", "right": "95000.00"},
            {"case_key": "dpwh:SYN-ABC-1", "field": "abc_php", "left": "120000.00", "right": "120000.01"},
        ])
        for limitation in ("not an established chronology", "not an independent observation",
                           "do not establish an approved amendment, payment, or wrongdoing"):
            self.assertIn(limitation, report["limitations"])
        self.assertEqual(report["coverage"]["matched_ids"], 2)
        self.assertEqual(report["coverage"]["fields"], {
            key: {"same": 1, "changed": 1, "unknown": 0} for key in ("abc_php", "contract_cost_php")
        })
        old = self.invoke(*args, "--contract", "SYN-ABC", cli=ORIGINAL)
        self.assertEqual((old.returncode, old.stderr), (0, b""))
        old_doc = json.loads(old.stdout)
        self.assertEqual(old_doc["comparison"], "same_selected_recorded_fields")
        self.assertEqual(set(old_doc["fields"]), {"title", "status", "start_date", "target_end_date",
                                                "actual_end_date", "variance_days"})

    def test_explicit_directories_are_required_even_with_a_valid_active_pointer(self):
        path, identity = self.seal("one", [project("SYN", 0, 0)])
        (self.root / "active.json").write_bytes(json_bytes({"release_id": identity["release_id"]}))
        for args in ((), ("--left", path), ("--right", path),
                     ("--lef", path, "--right", path),
                     ("--left", path, "--left", path, "--right", path),
                     ("--left", path, "--right", path, "--right", path),
                     ("--left", path, "--right", path, "--unknown", HIDDEN)):
            with self.subTest(args=args):
                self.assert_input_error(*args, code=2)
        for wrong in (self.root, self.root / "active.json", self.scratch / HIDDEN / ("0" * 64)):
            with self.subTest(wrong=wrong):
                self.assert_input_error("--left", path, "--right", wrong)

    def test_missing_canonical_projects_and_damaged_artifacts_have_no_partial_report(self):
        good, _ = self.seal("good", [project("SYN", 3, 1)])
        nested_only, _ = self.seal("nested", None)
        self.assert_input_error("--left", good, "--right", nested_only)
        bad, _ = self.seal("bad", [project("SYN", 3, 2)])
        with (bad / DASHBOARD_PATH).open("ab") as file:
            file.write(HIDDEN.encode())
        self.assert_input_error("--left", good, "--right", bad)
        self.assert_input_error("--left", bad, "--right", good)

    def test_selected_edition_cannot_be_a_symlink(self):
        good, identity = self.seal("good", [project("SYN", 3, 1)])
        alt = self.scratch / "links" / identity["release_id"]
        alt.parent.mkdir()
        try:
            alt.symlink_to(good, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Making a fixture symlink is unavailable on this host.")
        self.assert_input_error("--left", good, "--right", alt)


if __name__ == "__main__":
    unittest.main()
