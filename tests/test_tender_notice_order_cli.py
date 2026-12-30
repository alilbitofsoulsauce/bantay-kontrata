"""Exercise the actual tender chronology command on disposable synthetic stages."""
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
CLI = ROOT / "tools" / "audit_tender_notice_order.py"
EDITION = "2026Q4"
DIGEST = "e" * 64
STAMP = "2026-11-01T00:00:00Z"
PRIVATE = "OFF_SCOPE_TENDER_TITLE"


class TenderNoticeOrderCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="synthetic-tender-order-")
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
        for bid, number, published, closing in rows:
            cells = dict.fromkeys(COLUMNS.values(), "")
            cells.update(buyer=BUYER, bid_reference=bid, published_date=published, closing_date=closing,
                         notice_title=PRIVATE, award_reference=bid, award_published_date="01/01/1900")
            staged.append(dict(cells, source_record_number=number, source_release=EDITION, source_sha256=DIGEST))
        write_observations(self.archive, pd.DataFrame(staged), list(COLUMNS.values()),
                           [edition], number_id, date_from_source)
        # Neither merged records nor day-based exclusions are source chronology evidence.
        for name in ("tagum_philgeps_tenders.csv", "scoring_exclusions.json"):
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

    def test_only_strict_same_row_order_becomes_a_lead(self):
        pub, close = "20/10/2026 03:00 PM", "20/10/2026 09:00:11 AM"
        self.stage_rows([("00081", "17", pub, close),
                         ("82", "28", close, pub),
                         ("83", "41", "20/10/2026", close),
                         ("84", "56", "20/10/2026 09:00", close),
                         ("85", "64", pub, ""), ("85", "65", "", close)])
        report = self.success()
        self.assertEqual((report["status"], report["schema_version"]), ("assessed", 1))
        self.assertEqual(report["coverage"], {
            "source_rows": 6, "decoded_rows": 6, "legacy_rows": 0, "unusable_bid_rows": 0,
            "incomplete_rows": 2, "indeterminate_rows": 2, "comparable_rows": 2,
            "ambiguous_tenders": 0, "assessed_tenders": 2, "bound_tenders": 5, "unassessed_tenders": 3,
        })
        self.assertEqual(report["leads"], [{
            "case_id": "philgeps:tender:81", "bid_reference": "81",
            "status": "recorded_closing_before_publication", "observations": [{
                "source_release": EDITION, "source_sha256": DIGEST, "source_record_number": "17",
                "observed_at": STAMP, "raw_published_date": pub, "raw_closing_date": close,
            }],
        }])
        self.assertIn("original notice", report["reviewer_check"])
        self.assertIn("Import time is not posting time", report["limitations"])

    def test_forward_assessed_zero_differs_from_unavailable_and_competing_rows(self):
        morning, evening = "20/10/2026 09:00", "20/10/2026 15:00"
        self.stage_rows([("81", "17", morning, evening)])
        report = self.success()
        self.assertEqual((report["status"], report["coverage"]["assessed_tenders"], report["leads"]),
                         ("assessed", 1, []))
        self.stage_rows([("81", "17", evening, morning), ("81", "18", morning, evening),
                         ("82", "31", "20/10/2026", morning)])
        report = self.success()
        self.assertEqual((report["status"], report["coverage"]["ambiguous_tenders"],
                          report["coverage"]["assessed_tenders"], report["leads"]),
                         ("unavailable", 1, 0, []))

    def test_legacy_absence_unknown_and_unverifiable_modern_inputs_fail_closed(self):
        legacy = {"release": EDITION, "source_sha256": DIGEST, "count": {"tagum_line_item_rows": 1}}
        self.manifest.write_text(json.dumps({"files": [legacy]}), encoding="utf-8")
        report = self.success()
        self.assertEqual((report["status"], report["reason"], report["coverage"], report["leads"]),
                         ("unavailable", "observation_archive_unavailable", None, []))
        self.archive.write_text("{}\n", encoding="utf-8")
        self.invalid("--stage-dir", self.stage)
        self.stage_rows([("81", "17", "21/10/2026", "20/10/2026")])
        self.archive.unlink()
        self.invalid("--stage-dir", self.stage)
        self.archive.write_bytes(b" " * (2 * 1024 * 1024) + b"{}\n")
        self.invalid("--stage-dir", self.stage)
        self.manifest.write_text('{"files":[],"files":[{}]}', encoding="utf-8")
        self.invalid("--stage-dir", self.stage)

    def test_exact_local_staging_root_required_without_echoing_paths(self):
        self.stage_rows([("81", "17", "21/10/2026", "20/10/2026")])
        self.invalid("--stage-dir", self.stage / ".." / self.stage.name)
        self.invalid("--stage-dir", self.official)
        self.invalid("--stage-dir", "")
        self.invalid("--stage", self.stage, usage=True)
        self.invalid("--stage-dir", self.stage, "--stage-dir", self.stage, usage=True)
        self.invalid(usage=True)


if __name__ == "__main__":
    unittest.main()
