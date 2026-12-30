"""Process-level tests for the offline original-row verifier (synthetic files only)."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import test_refresh_official as staging
from source_observations import sha256


CLI = Path(__file__).resolve().parents[1] / "tools" / "verify_source_row.py"
PRIVATE = "CLI_VERIFIER_PRIVATE_NEVER_PRINT"
AWARD = "philgeps:award:9"


class VerifySourceRowCommandTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.root
        base = self.fx.fixture_base()
        self.legacy = base
        other = dict(staging.award_fields("17", "77", "1"), **{
            "Procuring Entity (PE)": "NOT THE TARGET BUYER", "Notice Title": PRIVATE + "\ntwo lines"})
        first = dict(staging.award_fields("00020", "0009", "150"), **{
            "Notice Title": PRIVATE, "Awardee Organization Name": PRIVATE})
        self.first = self.fx.source("first-" + PRIVATE + ".csv", other, first)
        self.second = self.fx.source("second.csv", staging.award_fields("100", "9", "160"))
        initial, _ = self.fx.stage(base, self.first, "first_stage")
        self.stage, _ = self.fx.stage(initial, self.second, "final_stage")
        self.file = self.root / "locator.json"
        self.locator = {
            "schema_version": 1, "source_system": "philgeps_quarterly", "audit": "award_bid_reference_audit",
            "selection_key": AWARD, "case_id": AWARD, "candidate_case_id": "philgeps:tender:20",
            "source_release": "2026Q4", "source_sha256": sha256(self.first), "source_record_number": "2",
            "fields": ["award_reference", "bid_reference"],
        }
        self.write_locator()

    def write_locator(self, **changes):
        self.file.write_text(json.dumps({**self.locator, **changes}), encoding="utf-8")

    def args(self, stage=None, source=None, locator=None):
        return ["--stage-dir", stage or self.stage, "--source-file", source or self.first,
                "--locator-file", locator or self.file]

    def invoke(self, *args):
        # No new files, source/stage/locator rewrites, or changes to any input mtimes.
        def footprint():
            return {p.relative_to(self.root): (p.lstat().st_mtime_ns, sha256(p) if p.is_file() and
                    not p.is_symlink() else None) for p in self.root.rglob("*")}
        before = footprint()
        run = subprocess.run([sys.executable, "-I", "-B", str(CLI), *map(str, args)], cwd=self.root,
                             capture_output=True, encoding="utf-8", timeout=45)
        self.assertEqual(before, footprint())
        output = run.stdout + run.stderr
        self.assertNotIn(PRIVATE, output)
        self.assertNotIn(str(self.root), output)
        self.assertNotIn("Traceback", output)
        return run

    def expect_status(self, status, *args):
        run = self.invoke(*args)
        self.assertEqual((run.returncode, run.stderr), (0 if status == "matched" else 1, ""))
        result = json.loads(run.stdout)
        self.assertEqual((result["schema_version"], result["status"]), (1, status))
        if status != "matched":
            self.assertNotIn("cells", result)
            self.assertNotIn('"0009"', run.stdout)
            self.assertNotIn('"00020"', run.stdout)
        return result

    def expect_error(self, *args, usage=False):
        run = self.invoke(*args)
        self.assertEqual((run.returncode, run.stdout), (2 if usage else 1, ""))
        self.assertEqual(json.loads(run.stderr), {"status": "error", "error":
                         "invalid_arguments" if usage else "invalid_or_incomplete_input"})

    def test_both_exact_candidates_and_renamed_original(self):
        # Target is the second national logical record, not physical line two
        # or the second retained buyer record. Snapshot is context, not proof.
        renamed = self.root / "renamed.csv"
        shutil.copyfile(self.first, renamed)
        self.write_locator(dashboard_snapshot_id="c" * 64)
        r = self.expect_status("matched", *self.args(source=renamed))
        self.assertEqual(r["cells"], {"award_reference": "0009", "bid_reference": "00020"})
        self.write_locator(candidate_case_id="philgeps:tender:100", source_sha256=sha256(self.second),
                           source_record_number="1")
        r = self.expect_status("matched", *self.args(source=self.second))
        self.assertEqual(r["cells"], {"award_reference": "9", "bid_reference": "100"})

    def test_other_file_or_other_exact_row_or_candidate_never_substituted(self):
        self.expect_status("mismatch", *self.args(source=self.second))
        for changes in ({"source_record_number": "1"}, {"candidate_case_id": "philgeps:tender:100"},
                        {"source_release": "2025Q1"}, {"source_sha256": "d" * 64}):
            with self.subTest(changes=changes):
                self.write_locator(**changes)
                self.expect_status("mismatch", *self.args())

    def test_legacy_unavailable_and_damaged_modern_stage_fail_without_disclosure(self):
        self.expect_status("unavailable", *self.args(stage=self.legacy))
        (self.stage / "official" / "source_observations.jsonl").write_text("{bad " + PRIVATE, encoding="utf-8")
        self.expect_error(*self.args())

    def test_malformed_or_oversized_locator_and_unrecognized_role_rejected(self):
        for changes in ({"schema_version": True}, {"raw_value": PRIVATE},
                        {"candidate_case_id": "philgeps:award:20"}, {"fields": ["awardee"]}):
            with self.subTest(changes=changes):
                self.write_locator(**changes)
                self.expect_error(*self.args())
        good = json.dumps(self.locator)
        for raw in (good[:-1] + ',"schema_version":1}', " " * 16384 + good, '{"n":NaN}'):
            with self.subTest(length=len(raw)):
                self.file.write_text(raw, encoding="utf-8")
                self.expect_error(*self.args())

    def test_requires_each_explicit_argument_once_without_abbreviations(self):
        self.expect_error(usage=True)
        for flag, value in zip(self.args()[::2], self.args()[1::2]):
            self.expect_error(*self.args(), flag, value, usage=True)
        self.expect_error("--stage", self.stage, "--source-file", self.first,
                          "--locator-file", self.file, usage=True)

    def test_path_checks_do_not_echo_or_follow_nonregular_input(self):
        self.expect_error(*self.args(source=self.stage))
        self.expect_error(*self.args(locator=self.file.parent / ".." / self.root.name / self.file.name))
        link = self.root / "linked-locator.json"
        try:
            link.symlink_to(self.file)
        except (NotImplementedError, OSError):
            return  # Windows accounts without symlink privilege still exercise both checks above.
        self.expect_error(*self.args(locator=link))


if __name__ == "__main__":
    unittest.main()
