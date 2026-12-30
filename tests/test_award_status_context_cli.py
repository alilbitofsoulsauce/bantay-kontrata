"""Run the private source-label context command against disposable, synthetic archives."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from refresh_official import BUYER, COLUMNS, date_from_source, number_id
from source_observations import write_observations


CLI = Path(__file__).resolve().parents[1] / "tools" / "audit_award_status_context.py"
A, B = "a" * 64, "b" * 64
STAMP = "2026-11-01T00:00:00Z"
PRIVATE = "UNRELATED_MERGED_OR_PRIVATE_CELL"


class AwardStatusContextCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="synthetic-award-status-")
        self.addCleanup(tmp.cleanup)
        self.stage = Path(tmp.name)
        self.official = self.stage / "official"
        self.official.mkdir()
        self.manifest = self.official / "provenance.json"
        self.archive = self.official / "source_observations.jsonl"

    def stage_editions(self, editions):
        files, rows = [], []
        for release, digest, records in editions:
            files.append({"release": release, "source_sha256": digest, "observed_at": STAMP,
                          "value_origin": "decoded_source_cells",
                          "count": {"national_records": 150, "tagum_line_item_rows": len(records)}})
            for number, award, bid, status, amount in records:
                cells = dict.fromkeys(COLUMNS.values(), "")
                cells.update(buyer=BUYER, award_reference=award, bid_reference=bid, award_notice_status=status,
                             contract_amount_php=amount, award_title=PRIVATE, approved_budget_php="100000.00")
                rows.append(dict(cells, source_record_number=number, source_release=release, source_sha256=digest))
        self.manifest.write_text(json.dumps({"evidence_schema_version": 1, "files": files}), encoding="utf-8")
        write_observations(self.archive, pd.DataFrame(rows), list(COLUMNS.values()), files, number_id, date_from_source)
        # No joined/merged or ranked record is read or attested to by this diagnostic.
        for name in ("tagum_philgeps_awards.csv", "tagum_philgeps_tenders.csv", "scoring_exclusions.json"):
            (self.official / name).write_text(PRIVATE, encoding="utf-8")

    def invoke(self, *args):
        def tree():
            return {p.relative_to(self.stage): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in self.stage.rglob("*")}
        initial = tree()
        run = subprocess.run([sys.executable, "-I", "-B", str(CLI), *map(str, args)], cwd=self.stage,
                             capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(initial, tree())
        self.assertNotIn(PRIVATE, run.stdout + run.stderr)
        return run

    def success(self):
        run = self.invoke("--stage-dir", self.stage)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        return json.loads(run.stdout)

    def invalid(self, *args, usage=False):
        run = self.invoke(*args)
        self.assertEqual((run.returncode, run.stdout), (2 if usage else 1, ""))
        self.assertEqual(json.loads(run.stderr), {"status": "error",
                         "error": "invalid_arguments" if usage else "invalid_or_incomplete_stage"})
        self.assertNotIn(str(self.stage), run.stderr)

    def test_same_bid_sibling_amount_is_not_attached_or_netted(self):
        self.stage_editions([("2026Q4", A, [("8", "00501", "000901", "Cancel", "80,000.00"),
                                            ("3", "502", "901", "Posted", "90000.00")])])
        r = self.success()
        self.assertNotIn("leads", r)
        self.assertEqual((r["schema_version"], r["status"]), (1, "assessed"))
        context, = r["contexts"]
        self.assertEqual(context, {
            "case_id": "philgeps:award:501", "award_reference": "501",
            "tender_case_id": "philgeps:tender:901", "bid_reference": "901", "status": "recorded_cancel_label",
            "observations": [{"source_release": "2026Q4", "source_sha256": A, "source_record_number": "8",
                              "observed_at": STAMP, "raw_award_reference": "00501", "raw_bid_reference": "000901",
                              "raw_contract_amount": "80,000.00", "raw_award_notice_status": "Cancel"}],
        })
        self.assertIn("does not verify inclusion", r["limitations"])
        self.assertIn("not an anomaly flag", r["limitations"])
        self.assertIn("original notices", r["reviewer_check"])

    def test_same_award_aliases_and_other_label_are_exact_without_replacement_inference(self):
        observation = [("8", "00501", "000901", "Cancel", "80,000.00")]
        self.stage_editions([("2026Q4", B, [("3", "501", "901", "Posted", "80000.00")]),
                             ("2026Q3", A, observation), ("2026Q2", A, observation)])
        r = self.success()
        c, = r["contexts"]
        self.assertEqual(c["case_id"], "philgeps:award:501")
        self.assertEqual(sorted((o["source_release"], o["source_sha256"], o["source_record_number"],
                                 o["raw_award_notice_status"], o["raw_contract_amount"])
                                for o in c["observations"]),
                         [("2026Q2", A, "8", "Cancel", "80,000.00"), ("2026Q3", A, "8", "Cancel", "80,000.00"),
                          ("2026Q4", B, "3", "Posted", "80000.00")])

    def test_opaque_spelling_and_split_partial_do_not_become_cancellation_context(self):
        self.stage_editions([("2026Q4", B, [("1", "501", "901", "Cancelled", "80000"),
                                           ("2", "502", "901", "Cancel", ""), ("3", "502", "901", "", "90000")])])
        r = self.success()
        self.assertEqual((r["status"], r["contexts"]), ("unavailable", []))
        self.stage_editions([("2026Q4", B, [("1", "501", "901", "Posted", "80000")])])
        r = self.success()
        self.assertEqual((r["status"], r["contexts"]), ("assessed", []))

    def test_legacy_unavailable_and_unexpected_or_missing_archive_invalid(self):
        self.manifest.write_text(json.dumps({"files": [{"release": "2026Q4", "source_sha256": B,
                                 "count": {"tagum_line_item_rows": 1}}]}), encoding="utf-8")
        r = self.success()
        self.assertEqual((r["status"], r["reason"], r["coverage"], r["contexts"]),
                         ("unavailable", "observation_archive_unavailable", None, []))
        self.archive.write_text("{}\n", encoding="utf-8")
        self.invalid("--stage-dir", self.stage)
        self.stage_editions([("2026Q4", A, [("8", "501", "901", "Cancel", "80000")])])
        self.archive.unlink()
        self.invalid("--stage-dir", self.stage)

    def test_damaged_stage_never_emits_partial_results_or_private_values(self):
        self.stage_editions([("2026Q4", A, [("8", "501", "901", "Cancel", "80000")])])
        row = json.loads(self.archive.read_bytes())
        row["case_ids"]["tender"] = "philgeps:tender:501"
        self.archive.write_text(json.dumps(row) + "\n", encoding="utf-8")
        self.invalid("--stage-dir", self.stage)
        self.archive.write_bytes(b" " * (2 * 1024 * 1024) + b"{}\n")
        self.invalid("--stage-dir", self.stage)
        self.manifest.write_text('{"evidence_schema_version":1,"files":[],"files":{}}', encoding="utf-8")
        self.invalid("--stage-dir", self.stage)

    def test_explicit_unique_local_stage_only(self):
        self.invalid("--stage-dir", self.stage)
        self.invalid("--stage-dir", self.stage / ".." / self.stage.name)
        self.invalid("--stage-dir", self.official)
        self.invalid("--stage-dir", "")
        self.invalid("--stage", self.stage, usage=True)
        self.invalid("--stage-dir", self.stage, "--stage-dir", self.stage, usage=True)
        self.invalid(usage=True)


if __name__ == "__main__":
    unittest.main()
