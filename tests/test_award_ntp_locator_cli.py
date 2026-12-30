"""Process-boundary contract for v1 award/notice-to-proceed chronology locators."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_refresh_official as staging
from source_observations import sha256


TOOLS = Path(__file__).resolve().parents[1] / "tools"
SINGLE, BATCH = TOOLS / "verify_source_row.py", TOOLS / "verify_source_rows.py"
CASE = "philgeps:award:610"
FIELDS = ["award_reference", "award_date", "notice_to_proceed_date"]
HIDDEN = "PRIVATE_UNSELECTED_FILENAME_AND_TITLE"
BAD = {"status": "error", "error": "invalid_or_incomplete_input"}


class AwardNtpLocatorCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.root = fx.root
        cls.base = fx.fixture_base()

        def record(bid, award, amount, awardee, day, ntp):
            return {**staging.award_fields(bid, award, amount),
                    "Award Title": HIDDEN, "Awardee Organization Name": awardee,
                    "Award Date": day, "Notice to Proceed Date": ntp}

        cls.a = fx.source(HIDDEN + ".csv",
                          staging.source_fields("1", **{"Procuring Entity (PE)": "OTHER BUYER",
                                                        "Notice Title": "unrelated\nmultiline"}),
                          record("610", " 00610 ", "450", "North", "21/10/2026 8:05 AM", " 20/10/2026 "))
        cls.b = fx.source("edition-b.csv", record("711", "610", "451", "South", "21/10/2026", "20/10/2026"))
        a, _ = fx.stage(cls.base, cls.a, "a")
        cls.stage, _ = fx.stage(a, cls.b, "b")
        cls.loc = {"schema_version": 1, "source_system": "philgeps_quarterly",
                   "audit": "award_ntp_chronology_audit", "case_id": CASE, "selection_key": CASE,
                   "fields": FIELDS, "source_release": "2026Q4",
                   "source_sha256": sha256(cls.a), "source_record_number": "2"}
        cls.raw = dict(zip(FIELDS, [" 00610 ", "21/10/2026 8:05 AM", " 20/10/2026 "], strict=True))

    def locator(self, filename, loc):
        path = self.root / filename
        path.write_bytes(json.dumps(loc).encode("utf-8"))
        return path

    def cli(self, script, *args):
        def fingerprint():
            return {p.relative_to(self.root): (sha256(p), p.stat().st_mtime_ns)
                    for p in self.root.rglob("*") if p.is_file()}
        before = fingerprint()
        run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(script), *map(str, args)],
                             cwd=self.root, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(fingerprint(), before)
        for secret in (HIDDEN, "OTHER BUYER", "unrelated", str(self.root), "Traceback"):
            self.assertNotIn(secret, run.stdout + run.stderr)
        return run

    def single(self, loc, src, stage=None):
        return self.cli(SINGLE, "--stage-dir", self.stage if stage is None else stage,
                        "--source-file", src, "--locator-file", loc)

    def batch(self, *pairs):
        return self.cli(BATCH, "--stage-dir", self.stage,
                        *(arg for loc, src in pairs for arg in ("--pair", loc, src)))

    def test_single_preserves_only_three_literal_cells_and_discloses_none_if_not_matched(self):
        meta = {**self.loc, "dashboard_snapshot_id": "a" * 64}
        path = self.locator("exact.json", meta)
        renamed = self.root / "explicit-original.dat"
        renamed.write_bytes(self.a.read_bytes())
        for src, stage, code, expected in [
                (renamed, self.stage, 0, {"schema_version": 1, "status": "matched", "cells": self.raw}),
                (self.b, self.stage, 1, {"schema_version": 1, "status": "mismatch"}),
                (self.root / "missing", self.stage, 1, {"schema_version": 1, "status": "unavailable"}),
                (renamed, self.base, 1, {"schema_version": 1, "status": "unavailable"})]:
            with self.subTest(expected=expected["status"], src=src.name):
                r = self.single(path, src, stage)
                self.assertEqual((r.returncode, r.stdout, r.stderr),
                                 (code, json.dumps(expected, indent=2) + "\n", ""))

    def test_mixed_batch_keeps_exact_wire_shapes_for_all_four_audits(self):
        money = {**self.loc, "audit": "source_amount_conflict_audit", "field": "contract_amount_php",
                 "selection_key": CASE + "|contract_amount_php", "fields": ["award_reference", "contract_amount_php"]}
        name = {**self.loc, "audit": "awardee_name_conflict_audit", "field": "awardee",
                "fields": ["award_reference", "awardee"]}
        bid = {**self.loc, "audit": "award_bid_reference_audit", "candidate_case_id": "philgeps:tender:610",
               "fields": ["award_reference", "bid_reference"]}
        valid = [self.loc, money, bid, name]
        files = [self.locator(f"mixed-{i}.json", loc) for i, loc in enumerate(valid)]
        literal = " 00610 "
        cells = [self.raw, {"award_reference": literal, "contract_amount_php": "450"},
                 {"award_reference": literal, "bid_reference": "610"}, {"award_reference": literal, "awardee": "North"}]
        invalid = self.locator("stray.json", {**self.loc, "field": "award_date"})
        expected = [{"index": i, "status": "matched", "locator": loc, "cells": c}
                    for i, (loc, c) in enumerate(zip(valid, cells, strict=True), 1)]
        expected += [{"index": 5, "status": "mismatch", "locator": self.loc}, {"index": 6, "status": "error"}]
        r = self.batch(*[(f, self.a) for f in files], (files[0], self.b), (invalid, self.a))
        self.assertEqual((r.returncode, r.stdout, r.stderr),
                         (1, json.dumps({"schema_version": 1, "results": expected}, indent=2) + "\n", ""))

    def test_metadata_byte_cap_and_pair_limit_apply_to_chronology(self):
        path = self.locator("bounded.json", self.loc)
        path.write_bytes((b"\xef\xbb\xbf" + path.read_bytes()).ljust(16384, b" "))
        over = self.root / "over.json"
        over.write_bytes(path.read_bytes() + b" ")
        r = self.single(over, self.a)
        self.assertEqual((r.returncode, r.stdout, json.loads(r.stderr)), (1, "", BAD))
        invalid = [self.locator(f"wrong-{i}.json", {**self.loc, **extra}) for i, extra in enumerate([
            {"candidate_case_id": "philgeps:tender:610"}, {"fields": FIELDS[::-1]}, {"raw_award_date": HIDDEN},
            {"case_id": "philgeps:tender:610", "selection_key": "philgeps:tender:610"},
            {"dashboard_snapshot_id": "A" * 64}])]
        # Exactly 16 pairs with only the last valid (BOM plus whitespace counts toward 16 KiB).
        bad = [over, *invalid] * 2 + [over] * 3
        r = self.batch(*[(f, self.a) for f in bad], (path, self.a))
        expected = [{"index": i, "status": "error"} for i in range(1, 16)]
        expected.append({"index": 16, "status": "matched", "locator": self.loc, "cells": self.raw})
        self.assertEqual((r.returncode, json.loads(r.stdout), r.stderr),
                         (1, {"schema_version": 1, "results": expected}, ""))
        for n in (0, 17):
            with self.subTest(pair_count=n):
                r = self.batch(*[(path, self.a)] * n)
                self.assertEqual((r.returncode, r.stdout, json.loads(r.stderr)),
                                 (2, "", {"status": "error", "error": "invalid_arguments"}))

    def test_help_names_chronology_for_both_commands(self):
        for cmd in (SINGLE, BATCH):
            with self.subTest(cmd=cmd.name):
                r = self.cli(cmd, "--help")
                self.assertEqual((r.returncode, r.stderr), (0, ""))
                self.assertIn("award/NTP chronology", " ".join(r.stdout.split()))


if __name__ == "__main__":
    unittest.main()
