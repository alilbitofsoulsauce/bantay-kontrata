"""Offline CLI tests: use only temporary synthetic PhilGEPS stages."""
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
CLI = ROOT / "tools" / "audit_award_contract_periods.py"
DIGEST = "a" * 64
STAMP = "2026-11-01T00:00:00Z"
UNRELATED = "NON_PERIOD_CELL_MUST_STAY_PRIVATE"


class AwardContractPeriodCommandTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.stage = Path(folder.name)
        self.official = self.stage / "official"
        self.official.mkdir()
        self.manifest = self.official / "provenance.json"
        self.archive = self.official / "source_observations.jsonl"
        self.edition = {"release": "2026Q4", "source_sha256": DIGEST,
                        "count": {"tagum_line_item_rows": 1, "national_records": 30},
                        "value_origin": "decoded_source_cells", "observed_at": STAMP}

    def stage_row(self, first, last):
        self.manifest.write_text(json.dumps({"evidence_schema_version": 1, "files": [self.edition]}),
                                 encoding="utf-8")
        cells = dict.fromkeys(COLUMNS.values(), "")
        cells.update(buyer=BUYER, award_reference="00301", bid_reference="101",
                     contract_effectivity_date=first, contract_end_date=last, award_title=UNRELATED)
        row = dict(cells, source_record_number="19", source_release=self.edition["release"],
                   source_sha256=DIGEST)
        write_observations(self.archive, pd.DataFrame([row]), list(COLUMNS.values()),
                           [self.edition], number_id, date_from_source)
        # A contradictory and intentionally unusable merged table is not an alternate source.
        (self.official / "tagum_philgeps_awards.csv").write_text(UNRELATED, encoding="utf-8")

    def invoke(self, *args):
        def inputs():
            return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.official.iterdir()
                    if p.is_file()}
        before = inputs()
        run = subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)],
                             capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(inputs(), before)
        return run

    def test_exact_input_produces_one_same_record_citation_and_clean_assessed_control(self):
        self.stage_row("20/10/2026", "19/10/2026")
        run = self.invoke("--stage-dir", self.stage)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        report = json.loads(run.stdout)
        self.assertNotIn(UNRELATED, run.stdout)
        self.assertEqual((report["status"], report["coverage"]["assessed_awards"]), ("assessed", 1))
        lead, = report["leads"]
        self.assertEqual((lead["case_id"], lead["effectivity_date"], lead["end_date"]),
                         ("philgeps:award:301", "2026-10-20", "2026-10-19"))
        row, = lead["observations"]
        self.assertEqual((row["source_sha256"], row["source_record_number"],
                          row["raw_effectivity_date"], row["raw_end_date"]),
                         (DIGEST, "19", "20/10/2026", "19/10/2026"))
        self.stage_row("19/10/2026", "20/10/2026")
        run = self.invoke("--stage-dir", self.stage)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        report = json.loads(run.stdout)
        self.assertEqual((report["status"], report["coverage"]["assessed_awards"], report["leads"]),
                         ("assessed", 1, []))

    def test_legacy_archive_absence_is_unknown_not_assessed_zero(self):
        self.manifest.write_text(json.dumps({"files": [{
            "release": "2026Q4", "source_sha256": DIGEST, "count": {"tagum_line_item_rows": 1}
        }]}), encoding="utf-8")
        run = self.invoke("--stage-dir", self.stage)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        data = json.loads(run.stdout)
        self.assertEqual((data["status"], data["reason"], data["coverage"], data["leads"]),
                         ("unavailable", "observation_archive_unavailable", None, []))
        self.archive.write_text("{}\n", encoding="utf-8")
        self.assert_invalid(self.stage)

    def assert_invalid(self, supplied):
        run = self.invoke("--stage-dir", supplied)
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(run.stdout, "")
        self.assertEqual(json.loads(run.stderr), {"status": "error", "error": "invalid_or_incomplete_stage"})
        self.assertNotIn(UNRELATED, run.stderr)
        self.assertNotIn(str(self.stage), run.stderr)

    def test_invalid_modern_stage_does_not_fall_back_or_expose_input(self):
        self.stage_row("20/10/2026", "19/10/2026")
        self.archive.unlink()
        self.assert_invalid(self.stage)
        self.archive.write_text('{"bad_field":"' + UNRELATED + '"', encoding="utf-8")
        self.assert_invalid(self.stage)
        self.manifest.write_text('{"files":[],"files":[{}]}', encoding="utf-8")
        self.assert_invalid(self.stage)

    def test_directory_is_explicit_and_errors_do_not_echo_paths(self):
        self.stage_row("20/10/2026", "19/10/2026")
        self.assert_invalid(self.stage / ".." / self.stage.name)
        self.assert_invalid(self.official)
        self.assert_invalid(self.manifest)
        invalid_args = self.invoke("--stage", self.stage)
        self.assertEqual((invalid_args.returncode, invalid_args.stdout), (2, ""))
        self.assertEqual(json.loads(invalid_args.stderr), {"status": "error", "error": "invalid_arguments"})


if __name__ == "__main__":
    unittest.main()
