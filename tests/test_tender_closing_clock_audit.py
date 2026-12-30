"""Synthetic source-edition tests; no procurement downloads or review database."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from refresh_official import COLUMNS, date_from_source, number_id
from source_observations import SOURCE_FIELDS, write_observations
from tender_closing_clock_audit import audit_closing_clocks

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools" / "audit_tender_closing_clocks.py"
A, B, C = "a" * 64, "b" * 64, "c" * 64
DAY = "19/10/2026"
STAMP = "2026-11-02T10:15:00Z"
DECODED = "decoded_source_cells"
LEGACY = "legacy_csv_projection"
SENTINEL = "UNRELATED-SYNTHETIC-CELL"


def edition(digest, count=1, release="2026Q4", origin=DECODED):
    return {"release": release, "source_sha256": digest,
            "count": {"tagum_line_item_rows": count},
            "observed_at": STAMP if origin == DECODED else None, "value_origin": origin}


def event(meta, clock, bid="101", row="1", day=DAY):
    raw = f"{day} {clock}" if clock else day
    cells = dict.fromkeys(COLUMNS.values(), "")
    cells.update(bid_reference=bid, closing_date=raw, notice_title=SENTINEL)
    return {"source_release": meta["release"], "source_sha256": meta["source_sha256"],
            "source_record_number": row, "observed_at": meta["observed_at"],
            "value_origin": meta["value_origin"], "values": cells,
            "case_ids": {"tender": f"philgeps:tender:{int(bid)}"},
            "publication_dates": {"published_date": None, "award_published_date": None}}


def pair(first, second):
    a, b = edition(A), edition(B)
    return audit_closing_clocks([event(a, first), event(b, second)], [a, b])


class TenderClosingClockTests(unittest.TestCase):
    def test_anchored_conflict_survives_existing_calendar_projection_and_is_order_independent(self):
        a, b = edition(A, 2), edition(B)
        # Distinct editions of one quarter. Repeated same-clock rows within one file
        # are distinct locators, not distinct leads. Row numbers are logical CSV records.
        rows = [event(a, "9:00 AM", bid="00101", row="12"),
                event(a, "09:00", row="91"), event(b, "03:00 PM", row="8")]
        self.assertEqual({date_from_source(r["values"]["closing_date"]) for r in rows}, {"2026-10-19"})
        report = audit_closing_clocks(rows, [a, b])
        self.assertEqual(report, audit_closing_clocks(rows[::-1], [b, a]))
        self.assertEqual(report["status"], "assessed")
        self.assertEqual(report["coverage"]["comparable_tender_days"], 1)
        lead, = report["leads"]
        self.assertEqual((lead["case_id"], lead["bid_reference"], lead["closing_date"], lead["status"]),
                         ("philgeps:tender:101", "101", "2026-10-19", "unresolved_clock_difference"))
        self.assertCountEqual([(r["source_release"], r["source_sha256"], r["source_record_number"],
                                r["raw_value"], r["observed_at"]) for r in lead["observations"]],
                              [(r["source_release"], r["source_sha256"], r["source_record_number"],
                                r["values"]["closing_date"], r["observed_at"]) for r in rows])
        self.assertNotIn(SENTINEL, json.dumps(report))

    def test_local_clock_precision_and_12_hour_boundaries(self):
        for first, second, conflict in [
            ("09:00 AM", "9:00", False), ("12:00 AM", "00:00", False),
            ("12:00 PM", "12:00", False), ("09:00", "09:00:59", False),
            ("9:00:18 am", "09:00:18", False), ("09:00:04", "09:00:05", True),
            ("9:00:59 AM", "9:01", True), ("12:00 am", "12:00 pm", True),
        ]:
            with self.subTest(first=first, second=second):
                report = pair(first, second)
                self.assertEqual(report["status"], "assessed")
                self.assertEqual(report["coverage"]["comparable_tender_days"], 1)
                self.assertEqual(len(report["leads"]), int(conflict))

    def test_unsupported_or_date_only_does_not_become_midnight_or_prove_agreement(self):
        for unsupported in ["", "09:00+08:00", "09:00 UTC", "23:99", "24:00", "00:12 AM",
                            "09:00:60", "9:00 AM later", "09:00:00.7"]:
            with self.subTest(unsupported=unsupported):
                report = pair(unsupported, "15:00")
                self.assertEqual(report["status"], "unavailable")
                self.assertEqual(report["leads"], [])
                self.assertEqual(report["coverage"]["comparable_tender_days"], 0)
        a, b = edition(A), edition(B)
        for day in ["31/02/2026", "10/19/2026", "2026-10-19", "2026-10-19T"]:
            with self.subTest(day=day):
                report = audit_closing_clocks([event(a, "09:00", day=day), event(b, "15:00", day=day)], [a, b])
                self.assertEqual((report["status"], report["leads"]), ("unavailable", []))

    def test_bid_days_and_distinct_digests_do_not_cross(self):
        a, b = edition(A), edition(B)
        for other in [event(b, "15:00", bid="102"), event(b, "15:00", day="20/10/2026")]:
            report = audit_closing_clocks([event(a, "09:00"), other], [a, b])
            self.assertEqual((report["status"], report["leads"]), ("unavailable", []))
        copied = edition(A, release="2026Q3")
        rows = [event(copied, "09:00"), event(a, "09:00")]
        self.assertEqual(audit_closing_clocks(rows, [copied, a])["status"], "unavailable")
        # Even if mislabeled as two releases, the same file bytes and row
        # cannot identify two different observations.
        with self.assertRaises(ValueError):
            audit_closing_clocks([rows[0], event(a, "15:00")], [copied, a])

    def test_ambiguous_edition_cannot_manufacture_a_comparison(self):
        a, b, c = edition(A, 2), edition(B), edition(C)
        rows = [event(a, "09:00", row="1"), event(a, "10:00", row="2"), event(b, "15:00")]
        report = audit_closing_clocks(rows, [a, b])
        self.assertEqual((report["status"], report["leads"]), ("unavailable", []))
        self.assertEqual(report["coverage"]["ambiguous_digest_groups"], 1)
        # Two other independent, individually consistent editions still support their own lead.
        report = audit_closing_clocks(rows + [event(c, "16:00")], [a, b, c])
        lead, = report["leads"]
        self.assertEqual({r["source_sha256"] for r in lead["observations"]}, {B, C})
        # Minute-only with one exact compatible second in A narrows A's range;
        # it is not an internally contradictory edition.
        report = audit_closing_clocks([event(a, "09:00", row="1"), event(a, "09:00:17", row="2"),
                                      event(b, "09:00:18")], [a, b])
        self.assertEqual((len(report["leads"]), report["coverage"]["ambiguous_digest_groups"]), (1, 0))

    def test_mixed_coverage_counts_uncertain_rows_without_promoting_unrelated_fields(self):
        a, b = edition(A, 4), edition(B, 2)
        rows = [event(a, "09:00"), event(b, "15:00"), event(a, "", row="2", bid="102"),
                event(a, "12:00 UTC", row="3", bid="103"), event(a, "13:00", row="4", bid="104"),
                event(b, "15:00", row="2", bid="103")]
        # An award-only observation cannot be matched using its award ID as a tender ID.
        rows[4]["values"].update(bid_reference="", award_reference="101")
        rows[4]["case_ids"] = {"award": "philgeps:award:101"}
        report = audit_closing_clocks(rows, [a, b])
        self.assertEqual([item["bid_reference"] for item in report["leads"]], ["101"])
        coverage = report["coverage"]
        self.assertEqual([coverage[k] for k in ("source_rows", "decoded_rows", "explicit_clock_rows",
                                               "unusable_bid_rows", "date_only_rows",
                                               "unusable_clock_rows", "comparable_tender_days")],
                         [6, 6, 3, 1, 1, 1, 1])

    def test_legacy_rows_never_supply_a_source_clock(self):
        for origins in [(LEGACY, LEGACY), (LEGACY, DECODED)]:
            a, b = edition(A, origin=origins[0]), edition(B, origin=origins[1])
            report = audit_closing_clocks([event(a, "09:00"), event(b, "15:00")], [a, b])
            self.assertEqual((report["status"], report["leads"]), ("unavailable", []))
            self.assertEqual(report["coverage"]["legacy_rows"], origins.count(LEGACY))

    def test_national_logical_row_bound_rejects_impossible_locators_when_available(self):
        a, b = edition(A), edition(B)
        b["count"]["national_records"] = 2
        valid = audit_closing_clocks([event(a, "09:00"), event(b, "15:00", row="2")], [a, b])
        self.assertEqual(len(valid["leads"]), 1)
        for bound, source_row in [(2, "9999"), (0, "1"), ("2", "2"), (True, "1")]:
            with self.subTest(bound=bound, source_row=source_row):
                b["count"]["national_records"] = bound
                with self.assertRaises(ValueError):
                    audit_closing_clocks([event(a, "09:00"), event(b, "15:00", row=source_row)], [a, b])

    def test_identity_origin_and_manifest_counts_fail_closed(self):
        a, b = edition(A), edition(B)
        for key, bad in [("source_record_number", ""), ("source_record_number", 1),
                         ("source_record_number", "0"), ("source_release", "2021Q4"),
                         ("source_sha256", C), ("case_ids", {"tender": "philgeps:tender:102"}),
                         ("value_origin", LEGACY), ("observed_at", "2026-11-05T10:15:00Z")]:
            with self.subTest(key=key, bad=bad):
                row = event(b, "15:00")
                row[key] = bad
                with self.assertRaises(ValueError):
                    audit_closing_clocks([event(a, "09:00"), row], [a, b])
        with self.assertRaises(ValueError):
            audit_closing_clocks([event(a, "09:00")], [a, b])
        with self.assertRaises(ValueError):
            audit_closing_clocks([event(a, "09:00"), event(a, "09:00")], [edition(A, 2)])


class TenderClockOperatorTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.stage = Path(folder.name)
        self.official = self.stage / "official"
        self.official.mkdir()
        self.manifest = self.official / "provenance.json"
        self.archive = self.official / "source_observations.jsonl"

    def write_stage(self, a, b):
        self.manifest.write_text(json.dumps({"files": [a, b], "evidence_schema_version": 1}),
                                 encoding="utf-8")
        # Use the real staging serializer and its actual full column schema so
        # subprocess tests verify the importer/operator boundary, not just hand-written JSONL.
        events = [event(a, "09:00"), event(b, "15:00")]
        rows = pd.DataFrame([{**{field: ev[field] for field in SOURCE_FIELDS}, **ev["values"]}
                             for ev in events])
        write_observations(self.archive, rows, list(COLUMNS.values()), [a, b], number_id, date_from_source)

    def invoke(self, requested_stage=None):
        before = {p.name: p.read_bytes() for p in self.official.iterdir()}
        result = subprocess.run([sys.executable, "-B", str(CLI), "--stage-dir", str(requested_stage or self.stage)],
                                capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.official.iterdir()})
        return result

    def test_command_retains_one_anchored_lead_without_copying_unrelated_cells(self):
        self.write_stage(edition(A), edition(B))
        result = self.invoke()
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "assessed")
        self.assertEqual(len(report["leads"]), 1)
        self.assertEqual(report["leads"][0]["bid_reference"], "101")
        self.assertNotIn(SENTINEL, result.stdout)

    def test_parent_components_are_not_silently_normalized(self):
        self.write_stage(edition(A), edition(B))
        result = self.invoke(self.stage / ".." / self.stage.name)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIsInstance(json.loads(result.stderr), dict)
        self.assertNotIn(str(self.stage), result.stderr)

    def test_legacy_only_without_archive_reports_unavailability_not_zero_assessed(self):
        a = edition(A, origin=LEGACY)
        for field in ["observed_at", "value_origin"]:
            a.pop(field)
        self.manifest.write_text(json.dumps({"files": [a]}), encoding="utf-8")
        result = self.invoke()
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "unavailable")
        self.assertIsNone(report["coverage"])
        self.assertEqual(report["leads"], [])

    def test_missing_or_malformed_modern_inputs_emit_sanitized_error_only(self):
        def invalid():
            result = self.invoke()
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertIsInstance(json.loads(result.stderr), dict)
            self.assertNotIn(str(self.stage), result.stderr)
            self.assertNotIn(SENTINEL, result.stderr)
        invalid()  # No manifest.
        self.write_stage(edition(A), edition(B))
        self.archive.unlink()
        invalid()  # A modern manifest without its expected archive is incomplete.
        self.archive.write_text("{bad " + SENTINEL, encoding="utf-8")
        invalid()


if __name__ == "__main__":
    unittest.main()
