"""Exercise the actual award/notice budget command on disposable synthetic stages."""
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
CLI = ROOT / "tools" / "audit_award_notice_budget.py"
EDITION = "2026Q4"
DIGEST = "e" * 64
STAMP = "2026-11-01T00:00:00Z"
PRIVATE = "PRIVATE_MERGED_TABLE_SENTINEL"


class AwardNoticeBudgetCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="synthetic-award-budget-")
        self.addCleanup(tmp.cleanup)
        self.stage = Path(tmp.name)
        self.official = self.stage / "official"
        self.official.mkdir()
        self.manifest = self.official / "provenance.json"
        self.archive = self.official / "source_observations.jsonl"

    def stage_rows(self, rows):
        edition = {"release": EDITION, "source_sha256": DIGEST, "observed_at": STAMP,
                   "value_origin": "decoded_source_cells",
                   "count": {"national_records": 150, "tagum_line_item_rows": len(rows)}}
        self.manifest.write_text(json.dumps({"evidence_schema_version": 1, "files": [edition]}), encoding="utf-8")
        staged = []
        for award, bid, number, contract, abc in rows:
            cells = dict.fromkeys(COLUMNS.values(), "")
            cells.update(buyer=BUYER, award_reference=award, bid_reference=bid, contract_amount_php=contract,
                         approved_budget_php=abc, item_budget_php="0.01", award_title=PRIVATE)
            staged.append(dict(cells, source_record_number=number, source_release=EDITION, source_sha256=DIGEST))
        write_observations(self.archive, pd.DataFrame(staged), list(COLUMNS.values()),
                           [edition], number_id, date_from_source)
        # Neither merged records nor exclusions can establish the recorded amount pair.
        for name in ("tagum_philgeps_tenders.csv", "tagum_philgeps_awards.csv", "scoring_exclusions.json"):
            (self.official / name).write_text(PRIVATE, encoding="utf-8")

    def invoke(self, *args):
        def tree():
            return {p.relative_to(self.stage): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in self.stage.rglob("*")}
        before = tree()
        run = subprocess.run([sys.executable, "-I", "-B", str(CLI), *map(str, args)], cwd=self.stage,
                             capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(before, tree())
        self.assertNotIn(PRIVATE, run.stdout + run.stderr)
        return run

    def success(self):
        run = self.invoke("--stage-dir", self.stage)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        return json.loads(run.stdout)

    def invalid(self, *args, usage=False):
        run = self.invoke(*args)
        self.assertEqual((run.returncode, run.stdout), (2 if usage else 1, ""))
        self.assertEqual(json.loads(run.stderr), {
            "status": "error", "error": "invalid_arguments" if usage else "invalid_or_incomplete_stage",
        })
        self.assertNotIn(str(self.stage), run.stderr)

    def test_joint_row_exact_roles_cent_strings_and_source_locator(self):
        contract, abc = " ₱ 9,007,199,254,740,992.01 ", "9007199254740992.00"
        self.stage_rows([("00081", "0007", "17", contract, abc),
                         ("7", "81", "28", "5", "5"),  # Same digits, opposite roles; item budget smaller.
                         ("83", "9", "30", "10.01", ""), ("83", "9", "33", "", "10.00")])
        r = self.success()
        self.assertEqual((r["status"], r["schema_version"]), ("assessed", 1))
        self.assertEqual([r["coverage"][k] for k in ("bound_awards", "assessed_awards", "unassessed_awards")],
                         [3, 2, 1])
        self.assertEqual(r["leads"], [{
            "case_id": "philgeps:award:81", "award_reference": "81",
            "tender_case_id": "philgeps:tender:7", "bid_reference": "7",
            "status": "recorded_award_above_notice_budget", "contract_amount_centavos": "900719925474099201",
            "approved_budget_centavos": "900719925474099200", "difference_centavos": "1",
            "observations": [{
                "source_release": EDITION, "source_sha256": DIGEST, "source_record_number": "17",
                "observed_at": STAMP, "raw_award_reference": "00081", "raw_bid_reference": "0007",
                "raw_contract_amount": contract, "raw_approved_budget": abc,
            }],
        }])
        self.assertIn("dated supplements", r["reviewer_check"])
        self.assertIn("lot or contract scope", r["limitations"])
        self.assertIn("amounts actually paid", r["limitations"])
        self.assertIn("No lead is not clearance", r["limitations"])

    def test_unresolved_malformed_and_assessed_zero_are_distinct(self):
        self.stage_rows([("81", "7", "17", "9", "10")])
        r = self.success()
        self.assertEqual((r["status"], r["coverage"]["assessed_awards"], r["leads"]), ("assessed", 1, []))
        # A dubious budget spelling on a bid-only row is not resolved by trusting
        # the ordinary spelling on the row with the award. Don't silently parse it.
        self.stage_rows([("81", "7", "17", "10.01", "10"), ("", "7", "22", "", "1,0")])
        r = self.success()
        self.assertEqual((r["status"], r["coverage"]["ambiguous_awards"],
                          r["coverage"]["assessed_awards"], r["leads"]), ("unavailable", 1, 0, []))

    def test_arithmetic_is_exact_beyond_decimal_context(self):
        base = "9" * 60
        self.stage_rows([("81", "7", "17", "1" + "0" * 60 + ".00", base + ".99")])
        lead, = self.success()["leads"]
        self.assertEqual((lead["contract_amount_centavos"], lead["approved_budget_centavos"],
                          lead["difference_centavos"]), ("1" + "0" * 62, base + "99", "1"))

    def test_missing_legacy_archive_is_unknown_but_missing_modern_archive_is_invalid(self):
        legacy = {"release": EDITION, "source_sha256": DIGEST, "count": {"tagum_line_item_rows": 1}}
        self.manifest.write_text(json.dumps({"files": [legacy]}), encoding="utf-8")
        r = self.success()
        self.assertEqual((r["status"], r["reason"], r["coverage"], r["leads"]),
                         ("unavailable", "observation_archive_unavailable", None, []))
        self.archive.write_text("{}\n", encoding="utf-8")
        self.invalid("--stage-dir", self.stage)
        self.stage_rows([("81", "7", "17", "101.05", "100")])
        self.archive.unlink()
        self.invalid("--stage-dir", self.stage)

    def test_malformed_versioned_input_emits_only_sanitized_error(self):
        self.stage_rows([("81", "7", "17", "101.05", "100")])
        row = json.loads(self.archive.read_text(encoding="utf-8"))
        row["case_ids"]["award"] = "philgeps:award:7"
        self.archive.write_text(json.dumps(row) + "\n", encoding="utf-8")
        self.invalid("--stage-dir", self.stage)
        self.archive.write_bytes(b" " * (2 * 1024 * 1024) + b"{}\n")
        self.invalid("--stage-dir", self.stage)
        self.manifest.write_text('{"files":[],"files":[{}]}', encoding="utf-8")
        self.invalid("--stage-dir", self.stage)

    def test_explicit_local_stage_required_and_no_fallback(self):
        self.stage_rows([("81", "7", "17", "101.05", "100")])
        self.invalid("--stage-dir", self.stage / ".." / self.stage.name)
        self.invalid("--stage-dir", self.official)
        self.invalid("--stage-dir", "")
        self.invalid("--stage", self.stage, usage=True)
        self.invalid("--stage-dir", self.stage, "--stage-dir", self.stage, usage=True)
        self.invalid(usage=True)


if __name__ == "__main__":
    unittest.main()
