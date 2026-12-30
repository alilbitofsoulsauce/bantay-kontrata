"""Exercise the actual award/tender chronology command on disposable synthetic stages."""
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
CLI = ROOT / "tools" / "audit_award_tender_chronology.py"
EDITION = "2026Q4"
DIGEST = "e" * 64
STAMP = "2026-11-01T00:00:00Z"
PRIVATE = "PRIVATE_MERGED_TABLE_SENTINEL"


class AwardTenderChronologyCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="synthetic-award-close-")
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
        for award, bid, number, award_date, closing in rows:
            cells = dict.fromkeys(COLUMNS.values(), "")
            cells.update(buyer=BUYER, award_reference=award, bid_reference=bid, award_date=award_date,
                         closing_date=closing, award_title=PRIVATE, award_published_date="01/01/1900",
                         published_date="01/01/1900", contract_effectivity_date="01/01/1900")
            staged.append(dict(cells, source_record_number=number, source_release=EDITION, source_sha256=DIGEST))
        write_observations(self.archive, pd.DataFrame(staged), list(COLUMNS.values()),
                           [edition], number_id, date_from_source)
        # Neither merged records nor day-based exclusions are source chronology evidence.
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

    def test_exact_award_and_tender_locators_on_the_same_decoded_row(self):
        early, late = "20/10/2026 09:00:05 AM", "20/10/2026 09:00:50 AM"
        self.stage_rows([("00081", "0007", "17", early, late), ("7", "81", "28", late, early),
                         ("83", "9", "41", "20/10/2026", late),
                         ("84", "10", "62", early, ""), ("84", "10", "63", "", late)])
        report = self.success()
        self.assertEqual((report["status"], report["schema_version"]), ("assessed", 1))
        self.assertEqual(report["coverage"]["bound_awards"], 4)
        self.assertEqual(report["coverage"]["assessed_awards"], 2)
        self.assertEqual(report["coverage"]["unassessed_awards"], 2)
        self.assertEqual(report["leads"], [{
            "case_id": "philgeps:award:81", "award_reference": "81",
            "tender_case_id": "philgeps:tender:7", "bid_reference": "7",
            "status": "recorded_award_before_closing", "observations": [{
                "source_release": EDITION, "source_sha256": DIGEST, "source_record_number": "17",
                "observed_at": STAMP, "raw_award_reference": "00081", "raw_bid_reference": "0007",
                "raw_award_date": early, "raw_closing_date": late,
            }],
        }])
        self.assertIn("award document", report["reviewer_check"])
        self.assertIn("actual award decision time", report["limitations"])
        self.assertIn("No lead is not clearance", report["limitations"])

    def test_assessed_zero_and_unresolved_are_distinct(self):
        before, after = "19/10/2026", "21/10/2026"
        self.stage_rows([("81", "7", "17", after, before)])
        r = self.success()
        self.assertEqual((r["status"], r["coverage"]["assessed_awards"], r["leads"]), ("assessed", 1, []))
        # A second closing date bound only to the BID blocks the apparent award lead.
        self.stage_rows([("81", "7", "17", before, after), ("", "7", "22", "", before)])
        r = self.success()
        self.assertEqual((r["status"], r["coverage"]["ambiguous_awards"],
                          r["coverage"]["assessed_awards"], r["leads"]), ("unavailable", 1, 0, []))

    def test_missing_legacy_archive_is_unknown_but_missing_modern_archive_is_invalid(self):
        legacy = {"release": EDITION, "source_sha256": DIGEST, "count": {"tagum_line_item_rows": 1}}
        self.manifest.write_text(json.dumps({"files": [legacy]}), encoding="utf-8")
        r = self.success()
        self.assertEqual((r["status"], r["reason"], r["coverage"], r["leads"]),
                         ("unavailable", "observation_archive_unavailable", None, []))
        self.archive.write_text("{}\n", encoding="utf-8")
        self.invalid("--stage-dir", self.stage)
        self.stage_rows([("81", "7", "17", "19/10/2026", "20/10/2026")])
        self.archive.unlink()
        self.invalid("--stage-dir", self.stage)

    def test_malformed_versioned_input_emits_only_sanitized_error(self):
        self.stage_rows([("81", "7", "17", "19/10/2026", "20/10/2026")])
        row = json.loads(self.archive.read_text(encoding="utf-8"))
        row["case_ids"]["award"] = "philgeps:award:7"
        self.archive.write_text(json.dumps(row) + "\n", encoding="utf-8")
        self.invalid("--stage-dir", self.stage)
        self.archive.write_bytes(b" " * (2 * 1024 * 1024) + b"{}\n")
        self.invalid("--stage-dir", self.stage)
        self.manifest.write_text('{"files":[],"files":[{}]}', encoding="utf-8")
        self.invalid("--stage-dir", self.stage)

    def test_explicit_local_stage_required_and_no_fallback(self):
        self.stage_rows([("81", "7", "17", "19/10/2026", "20/10/2026")])
        self.invalid("--stage-dir", self.stage / ".." / self.stage.name)
        self.invalid("--stage-dir", self.official)
        self.invalid("--stage-dir", "")
        self.invalid("--stage", self.stage, usage=True)
        self.invalid("--stage-dir", self.stage, "--stage-dir", self.stage, usage=True)
        self.invalid(usage=True)


if __name__ == "__main__":
    unittest.main()
