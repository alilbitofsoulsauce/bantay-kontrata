"""Exercise the amount-syntax CLI on temporary synthetic stages, never production data."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from refresh_official import BUYER, COLUMNS, date_from_source, number_id
from source_observations import write_observations


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools" / "audit_source_amount_syntax.py"
STAMP = "2026-11-01T00:00:00Z"
PRIVATE = "UNRELATED_AWARD_TITLE_NOT_FOR_AMOUNT_REPORT"


class SourceAmountSyntaxCommandTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.stage = Path(folder.name)
        self.official = self.stage / "official"
        self.official.mkdir()
        self.manifest = self.official / "provenance.json"
        self.archive = self.official / "source_observations.jsonl"

    def write_manifest(self, value):
        self.manifest.write_text(json.dumps(value), encoding="utf-8")

    def stage_amounts(self, first="1,25", second="125"):
        editions, rows = [], []
        for q, digest, amount, n in ((1, "a" * 64, first, "3"), (2, "b" * 64, second, "7")):
            release = f"2026Q{q}"
            editions.append({"release": release, "source_sha256": digest, "observed_at": STAMP,
                             "value_origin": "decoded_source_cells",
                             "count": {"national_records": 20, "tagum_line_item_rows": 1}})
            cells = dict.fromkeys(COLUMNS.values(), "")
            cells.update(buyer=BUYER, award_reference="00021", bid_reference="21",
                         award_title=PRIVATE, notice_title=PRIVATE,
                         contract_amount_php=amount, approved_budget_php="1,250.00")
            rows.append(dict(cells, source_record_number=n, source_release=release, source_sha256=digest))
        self.write_manifest({"evidence_schema_version": 1, "files": editions})
        write_observations(self.archive, pd.DataFrame(rows), list(COLUMNS.values()),
                           editions, number_id, date_from_source)
        # This deliberately contradictory file is outside the two-file diagnostic contract.
        (self.official / "tagum_philgeps_awards.csv").write_text(PRIVATE, encoding="utf-8")
        return editions

    def invoke(self, *args):
        def tree():
            return {p.relative_to(self.stage): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in self.stage.rglob("*")}
        before = tree()
        run = subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)],
                             cwd=self.stage, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(before, tree(), "The diagnostic must not mutate the selected stage.")
        self.assertNotIn(PRIVATE, run.stdout + run.stderr)
        return run

    def success(self):
        run = self.invoke("--stage-dir", self.stage)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        return json.loads(run.stdout)

    def assert_invalid(self, *args, usage=False):
        run = self.invoke(*args)
        self.assertEqual((run.returncode, run.stdout), (2 if usage else 1, ""))
        self.assertEqual(json.loads(run.stderr), {
            "status": "error", "error": "invalid_arguments" if usage else "invalid_or_incomplete_stage",
        })
        self.assertNotIn(str(self.stage), run.stderr)

    def test_real_stage_writer_to_cli_role_exact_rows_and_parser_limitation(self):
        self.stage_amounts()
        doc = self.success()
        self.assertEqual((doc["schema_version"], doc["status"], doc["coverage"]["assessed_case_fields"]),
                         (1, "assessed", 2))
        lead, = doc["leads"]
        self.assertEqual((lead["case_id"], lead["field"], lead["status"], lead["normalized_value"]),
                         ("philgeps:award:21", "contract_amount_php", "apparent_normalization_agreement", "125.00"))
        self.assertCountEqual(
            [(row["source_release"], row["source_sha256"], row["source_record_number"], row["observed_at"],
              row["raw_value"], row["syntax"]) for row in lead["observations"]],
            [("2026Q1", "a"*64, "3", STAMP, "1,25", "ambiguous_punctuation"),
             ("2026Q2", "b"*64, "7", STAMP, "125", "ordinary")],
        )
        self.assertIn("parser output, not a confirmed price", doc["limitations"])
        self.assertIn("No lead is not clearance", doc["limitations"])

    def test_ordinary_amounts_are_not_leads(self):
        self.stage_amounts("125.00", "125")
        doc = self.success()
        self.assertEqual((doc["status"], doc["coverage"]["assessed_case_fields"], doc["leads"]),
                         ("assessed", 2, []))

    def test_legacy_without_archive_is_unavailable_not_zero(self):
        edition = {"release": "2026Q1", "source_sha256": "a"*64, "count": {"tagum_line_item_rows": 1}}
        self.write_manifest({"files": [edition]})
        doc = self.success()
        self.assertEqual((doc["status"], doc["reason"], doc["coverage"], doc["leads"]),
                         ("unavailable", "observation_archive_unavailable", None, []))
        edition["count"]["national_records"] = 0
        self.write_manifest({"files": [edition]})
        self.assert_invalid("--stage-dir", self.stage)
        edition["count"]["national_records"] = 1
        self.write_manifest({"files": [edition]})
        self.archive.write_text("{}\n", encoding="utf-8")
        self.assert_invalid("--stage-dir", self.stage)

    def test_modern_missing_inconsistent_or_over_limit_archive_fails_closed(self):
        files = self.stage_amounts()
        files[0]["count"]["tagum_line_item_rows"] = 0
        self.write_manifest({"evidence_schema_version": 1, "files": files})
        self.assert_invalid("--stage-dir", self.stage)
        files[0]["count"]["tagum_line_item_rows"] = 1
        self.write_manifest({"evidence_schema_version": 1, "files": files})
        self.archive.unlink()
        self.assert_invalid("--stage-dir", self.stage)
        self.archive.write_bytes(b" " * (2 * 1024 * 1024) + b"{}\n")
        self.assert_invalid("--stage-dir", self.stage)
        self.manifest.write_text('{"files":[],"files":[{}]}', encoding="utf-8")
        self.assert_invalid("--stage-dir", self.stage)

    def test_root_and_exact_cli_arguments_required(self):
        self.stage_amounts()
        self.assert_invalid("--stage-dir", self.stage / ".." / self.stage.name)
        self.assert_invalid("--stage-dir", self.official)
        self.assert_invalid("--stage-dir", "")
        self.assert_invalid("--stage", self.stage, usage=True)
        self.assert_invalid("--stage-dir", self.stage, "--stage-dir", self.stage, usage=True)
        self.assert_invalid(usage=True)


if __name__ == "__main__":
    unittest.main()
