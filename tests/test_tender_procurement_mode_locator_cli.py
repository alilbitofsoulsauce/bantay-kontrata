"""Process-boundary checks for exact Tender procurement-mode source locators."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_refresh_official as staging
from source_observations import sha256


TOOLS = Path(__file__).resolve().parents[1] / "tools"
SINGLE, BATCH = TOOLS / "verify_source_row.py", TOOLS / "verify_source_rows.py"
FIELDS = ["bid_reference", "procurement_mode", "applicable_procurement_rules", "funding_source",
          "funding_instrument", "notice_title", "classification", "solicitation_number",
          "business_category", "procurement_category"]
CASE = "philgeps:tender:610"
MODES = ("Public Bidding", "Direct Contracting")
CONTEXT = ("Implementing Rules and Regulations", "Government of the Philippines (GOP)",
           "Budget for the Contract Approved by the Sanggunian", "  Pumps &lt;lot&gt;  ",
           "Goods", "", "Office Equipment", "Goods")
PRIVATE = "UNREQUESTED_PRIVATE_TITLE_AND_FILENAME"
BAD_INPUT = {"status": "error", "error": "invalid_or_incomplete_input"}


class TenderModeLocatorCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.root, cls.base = fx.root, fx.fixture_base()

        def row(ref, mode, **override):
            headers = ("Applicable Procurement Rules", "Funding Source", "Funding Instrument",
                       "Notice Title", "Classification", "Solicitation No.", "Business Category",
                       "Procurement Category")
            return staging.source_fields(ref, **{**dict(zip(headers, CONTEXT, strict=True)),
                "Procurement Mode": mode, "Award Title": PRIVATE, **override})

        cls.a = fx.source(PRIVATE + ".csv",
            staging.source_fields("1", **{"Procuring Entity (PE)": "OTHER BUYER",
                                         "Notice Title": "outside\nmultiline"}),
            row(" 00610 ", MODES[0]), row("0610", MODES[0]),
            staging.award_fields("990", " 00610 ", "500") |
                {"Notice to Proceed Date": " 20/10/2026 ", "Award Title": PRIVATE})
        cls.b = fx.source("other.csv", row("610", MODES[1]))
        first, _ = fx.stage(cls.base, cls.a, "first")
        second, _ = fx.stage(first, cls.b, "second")
        cls.stage, _ = fx.stage(second, cls.a, "alias", "2027Q1")
        # An additional bound row without matching context vetoes the whole bid.
        third = fx.source("third.csv", row("610", MODES[0], **{"Applicable Procurement Rules": ""}))
        cls.ineligible, _ = fx.stage(cls.stage, third, "new-context", "2027Q2")
        cls.loc = {"schema_version": 1, "source_system": "philgeps_quarterly",
                   "audit": "tender_procurement_mode_audit", "case_id": CASE, "selection_key": CASE,
                   "fields": FIELDS, "source_release": "2026Q4", "source_sha256": sha256(cls.a),
                   "source_record_number": "2"}

    def locator(self, name, doc):
        path = self.root / name
        path.write_bytes(json.dumps(doc).encode("utf-8"))
        return path

    def cli(self, tool, *args):
        def fingerprint():
            return {p.relative_to(self.root): (sha256(p), p.stat().st_mtime_ns)
                    for p in self.root.rglob("*") if p.is_file()}
        before = fingerprint()
        run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(tool), *map(str,args)],
                             cwd=self.root, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(before, fingerprint())
        for secret in (PRIVATE, "OTHER BUYER", "outside", str(self.root), "Traceback"):
            self.assertNotIn(secret, run.stdout + run.stderr)
        return run

    def single(self, path, source, stage):
        return self.cli(SINGLE, "--stage-dir", stage, "--source-file", source, "--locator-file", path)

    def batch(self, *pairs):
        return self.cli(BATCH, "--stage-dir", self.stage,
                        *(x for loc, src in pairs for x in ("--pair", loc, src)))

    def cells(self, ref, mode):
        return dict(zip(FIELDS, (ref, mode, *CONTEXT), strict=True))

    def test_single_requires_current_membership_and_exact_original(self):
        loc = self.locator("current.json", {**self.loc, "dashboard_snapshot_id": "e" * 64})
        renamed = self.root / "explicit-copy.dat"
        renamed.write_bytes(self.a.read_bytes())
        for stage, src, expected in [
                (self.stage, renamed, {"status":"matched", "cells": self.cells(" 00610 ", MODES[0])}),
                (self.stage, self.b, {"status":"mismatch"}),
                (self.ineligible, renamed, {"status":"mismatch"}),
                (self.base, renamed, {"status":"unavailable"})]:
            with self.subTest(case=expected["status"], src=src.name, stage=stage.name):
                run = self.single(loc, src, stage)
                self.assertEqual((run.returncode, json.loads(run.stdout), run.stderr),
                                 (int(expected["status"] != "matched"), {"schema_version":1, **expected}, ""))

    def test_mixed_batch_replays_each_row_and_does_not_cross_typed_case(self):
        award = {**self.loc, "audit": "award_ntp_chronology_audit",
                 "case_id": "philgeps:award:610", "selection_key": "philgeps:award:610",
                 "source_record_number": "4", "fields": ["award_reference","award_date","notice_to_proceed_date"]}
        sequence = [
            ({**self.loc, "source_record_number": "3", "source_release":"2027Q1"},
             self.a, self.cells("0610", MODES[0])),
            ({**self.loc, "source_sha256": sha256(self.b), "source_record_number":"1"},
             self.b, self.cells("610", MODES[1])),
            (award, self.a, {"award_reference":" 00610 ", "award_date":"21/10/2026",
                             "notice_to_proceed_date":" 20/10/2026 "}),
            (self.loc, self.a, self.cells(" 00610 ", MODES[0])),
            ({**self.loc, "source_record_number":"4"}, self.a, None)]
        pairs = [(self.locator(f"mixed-{i}.json", doc), src)
                 for i,(doc, src, _) in enumerate(sequence)]
        run = self.batch(*pairs)
        want = [{"index":i, "status": "mismatch" if cells is None else "matched", "locator":loc,
                 **({} if cells is None else {"cells": cells})}
                for i,(loc, _, cells) in enumerate(sequence,1)]
        self.assertEqual((run.returncode, json.loads(run.stdout), run.stderr),
                         (1, {"schema_version":1, "results":want}, ""))

    def test_pair_and_locator_byte_limits_and_schema_remain_strict(self):
        cap = self.locator("at-limit.json", self.loc)
        cap.write_bytes((b"\xef\xbb\xbf" + cap.read_bytes()).ljust(16384, b" "))
        over = self.root / "oversize.json"
        over.write_bytes(cap.read_bytes() + b" ")
        malformed = self.root / "duplicate-key.json"
        malformed.write_bytes(b'{"audit":"bad",' + json.dumps(self.loc).encode()[1:])
        bad = [malformed, over, *(self.locator(f"bad-{i}.json", {**self.loc, **extra})
                 for i,extra in enumerate([{"field":"procurement_mode"},{"candidate_case_id":CASE},
                     {"fields":FIELDS[::-1]}, {"case_id":"philgeps:award:610"},
                     {"raw_notice_title":PRIVATE}]))]
        run = self.single(over, self.a, self.stage)
        self.assertEqual((run.returncode,run.stdout,json.loads(run.stderr)), (1,"",BAD_INPUT))
        run = self.batch(*[(p,self.a) for p in (bad*2 + [over,cap])])
        expected = [{"index":i,"status":"error"} for i in range(1,16)]
        expected.append({"index":16,"status":"matched","locator":self.loc,"cells":self.cells(" 00610 ",MODES[0])})
        self.assertEqual((run.returncode,json.loads(run.stdout),run.stderr),
                         (1,{"schema_version":1,"results":expected},""))
        for n in (0,17):
            run = self.batch(*[(cap,self.a)]*n)
            self.assertEqual((run.returncode,run.stdout,json.loads(run.stderr)),
                             (2,"",{"status":"error","error":"invalid_arguments"}))

    def test_both_help_pages_name_mode_locators(self):
        for tool in (SINGLE,BATCH):
            run = self.cli(tool,"--help")
            self.assertEqual((run.returncode,run.stderr),(0,""))
            self.assertIn("Tender procurement-mode", " ".join(run.stdout.split()))


if __name__ == "__main__":
    unittest.main()
