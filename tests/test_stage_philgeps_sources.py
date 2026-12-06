"""Focused invariants for the unscored, two-system source staging CLI."""
import csv
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from stage_philgeps_sources import assemble, LEGACY, LEGACY_OPTIONAL, MODERN_HEADER, ROOT, save, scan


def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path


LEGACY_HEAD = list(LEGACY.values()) + list(LEGACY_OPTIONAL.values())
CITY = "CITY OF TAGUM, DAVAO DEL NORTE"
MOD_CITY = "City of Tagum Davao del Norte"


def old(reference="876", buyer=CITY, **kw):
    values = {"buyer": buyer, "reference": reference, "title": "Training example", "published": "15/08/2026",
              "portal_close": "30/08/2026", "status": "Closed", "award_reference": "123", **kw}
    return [values.get(k, "") for k in LEGACY | LEGACY_OPTIONAL]


def modern(reference="876", buyer=MOD_CITY):
    row = ["NULL"] * len(MODERN_HEADER)
    for j, v in {0: buyer, 7: reference, 8: "Training example", 15: "15-Aug-2026",
                 16: "30-Aug-2026 02:00 PM", 21: "Tender side lot", 26: "Closed", 27: "123",
                 30: "Different award-side lot"}.items():
        row[j] = v
    return row


class TenderSourceStageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)

    def legacy(self, *rows, name="old.csv"):
        return write_csv(self.d / name, LEGACY_HEAD, rows)

    def modern(self, *rows, name="modern.csv"):
        return write_csv(self.d / name, MODERN_HEADER, rows)

    def test_same_reference_and_award_remain_separate_and_no_implied_modern_url(self):
        a, b = self.legacy(old()), self.modern(modern())
        r = assemble([("legacy", "2026Q3", a), ("modern", "2026Q3", b)])
        self.assertEqual(r["distinct_tenders"], 2)
        self.assertEqual(r["cross_system_same_reference_not_joined"]["876"], ["legacy:tender:876", "modern:tender:876"])
        legacy, mod = [e["observations"][0] for e in r["editions"]]
        self.assertEqual(legacy["award_pointer"], "legacy:award:123")
        self.assertEqual(mod["award_pointer"], "modern:award:123")
        self.assertTrue(legacy["official_notice_url"].endswith("?refid=876"))
        self.assertIsNone(mod["official_notice_url"])
        self.assertEqual(mod["raw"]["tender_item_lot_name"], "Tender side lot")
        self.assertEqual(mod["raw"]["award_item_lot_name"], "Different award-side lot")
        self.assertEqual(mod["raw"]["portal_close"], "30-Aug-2026 02:00 PM")
        self.assertNotIn("submission_deadline", mod["raw"])

    def test_separate_quarter_editions_exact_repeats_and_lots(self):
        a = self.legacy(old(line_item="1"), old(line_item="2"))
        b = self.legacy(old(line_item="1", item_name="edition B"), name="second.csv")
        x = ("legacy", "2026Q3", a)
        y = ("legacy", "2026Q3", b)
        one = assemble([x,y,x])
        self.assertEqual(one, assemble([y,x]))
        self.assertEqual(len(one["editions"]), 2)
        self.assertEqual(len(one["case_anchors"]["legacy:tender:876"]), 3)
        self.assertEqual(sum(e["projected_rows"] for e in one["editions"]), 3)

    def test_city_scope_excludes_province_school_water_district_and_gitagum(self):
        p = self.modern(*(modern(str(i+1), b) for i,b in enumerate([
            "PROVINCE OF DAVAO DEL NORTE", "TAGUM WATER DISTRICT", "MUNICIPALITY OF GITAGUM",
            "CITY OF TAGUM ELEMENTARY SCHOOL", "OFFICE IN TAGUM CITY"])))
        e = scan("modern", "2026Q3", p)
        self.assertEqual(e["projected_rows"], 0)
        self.assertEqual(e["counts"]["csv_records"], 5)
        self.assertEqual(e["coverage_status"], "no_configured_city_buyer_match")

    def test_malformed_city_rows_quarantined_no_silent_drop(self):
        p = self.legacy(old("invalid"), old("22")[:-1], old("", buyer="Province of Davao del Norte")[:-1])
        e = scan("legacy", "2026Q3", p)
        self.assertEqual(e["coverage_status"], "all_matched_city_rows_quarantined")
        self.assertEqual(e["rejections"], [{"record_number": 1, "reason": "missing_or_invalid_tender_reference"},
                                           {"record_number": 2, "reason": "invalid_row_width"}])
        self.assertEqual(e["counts"]["malformed_outside_city"], 1)

    def test_rejects_schema_drift_but_can_probe_ordered_headers_and_hash(self):
        bad = MODERN_HEADER[:]
        bad[21], bad[22] = bad[22], bad[21]
        path = write_csv(self.d/"drift.csv", bad, [])
        with self.assertRaisesRegex(ValueError, "schema mismatch"):
            scan("modern", "2026Q3", path)
        metadata = scan("modern", "2026Q3", path, probe=True)
        self.assertEqual(metadata["columns"], bad)
        self.assertEqual(len(metadata["sha256"]), 64)
        self.assertNotIn("observations", metadata)

    def test_reject_ambiguous_legacy_duplicates_wrong_source_and_html(self):
        p = write_csv(self.d/"dup.csv", LEGACY_HEAD + ["Notice Title"], [])
        with self.assertRaisesRegex(ValueError, "repeated"):
            scan("legacy", "2026Q3", p)
        with self.assertRaisesRegex(ValueError, "modern schema mismatch"):
            scan("modern", "2026Q3", self.legacy(old()))
        p.write_text("<html>Not the download</html>", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "HTML"):
            scan("legacy", "2026Q3", p, probe=True)

    def test_detect_same_bytes_relabel_and_known_edition_mismatch(self):
        a = self.legacy(old())
        with self.assertRaisesRegex(ValueError, "Identical input bytes"):
            assemble([("legacy", "2026Q2", a), ("legacy", "2026Q3", a)])
        with patch("stage_philgeps_sources.KNOWN_EDITIONS", {scan("legacy","2026Q3",a,True)["sha256"]: ("legacy","2026Q3")}):
            with self.assertRaisesRegex(ValueError, "digest"):
                scan("legacy", "2026Q2", a)

    def test_immutable_publication_and_checked_scratch_path(self):
        t = self.d / "test.json"
        self.assertEqual(save({"a":1}, t), "created")
        self.assertEqual(save({"a":1}, t), "identical")
        with self.assertRaisesRegex(ValueError, "different content"):
            save({"b":2}, t)
        with self.assertRaisesRegex(ValueError, "outside"):
            save({"a":1}, ROOT / "review" / "never-write-this.json")
        (self.d / "manifest.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "sealed"):
            save({"z":1}, self.d / "more" / "never-wrote.json")

    def test_cli_round_trip_and_fail_closed(self):
        a = self.legacy(old())
        b = self.modern(modern())
        report = self.d / "staged.json"
        cmd = [sys.executable, "-B", str(ROOT/"stage_philgeps_sources.py"), "--input", "legacy", "2026Q3", str(a),
               "--input", "modern", "2026Q3", str(b), "--output", str(report)]
        run = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('"distinct_tenders": 2', run.stdout)
        output = report.read_bytes()
        self.assertIn('"state": "identical"', subprocess.check_output(cmd, text=True))
        self.assertEqual(output, report.read_bytes())
        cmd[4] = "modern"
        failure = subprocess.run(cmd, capture_output=True, text=True)
        self.assertNotEqual(failure.returncode, 0)
        self.assertEqual(output, report.read_bytes())


if __name__ == "__main__":
    unittest.main()
