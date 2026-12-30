"""Process-boundary and mixed-protocol tests for private awardee-name row locators."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_refresh_official as staging
from source_observations import sha256


TOOLS = Path(__file__).resolve().parents[1] / "tools"
SINGLE = TOOLS / "verify_source_row.py"
BATCH = TOOLS / "verify_source_rows.py"
HIDDEN = "UNRELATED_PRIVATE_TITLE_OR_PATH"
CASE = "philgeps:award:610"
LITERAL = ' North "Mill" &amp; Co. '
OTHER = "South Works"


class AwardeeNameLocatorCliTests(unittest.TestCase):
    def setUp(self):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        self.root = fx.root
        self.legacy = fx.fixture_base()

        def row(bid, award, amount, name):
            return {**staging.award_fields(bid, award, amount),
                    "Awardee Organization Name": name, "Award Title": HIDDEN}

        self.a = fx.source(HIDDEN + ".csv",
            row("610", "0610", "450", LITERAL), row("610", "611", "99", "Unrelated Lot"))
        self.b = fx.source("second.csv", row("610", "610", "451", OTHER))
        # An actual amount difference on the same two exact records is separate
        # from the name discrepancy. The source files share a release label.
        first, _ = fx.stage(self.legacy, self.a, "first")
        self.stage, _ = fx.stage(first, self.b, "second")
        self.loc = {"schema_version": 1, "source_system": "philgeps_quarterly",
                    "audit": "awardee_name_conflict_audit", "case_id": CASE, "selection_key": CASE,
                    "field": "awardee", "fields": ["award_reference", "awardee"],
                    "source_release": "2026Q4", "source_sha256": sha256(self.a),
                    "source_record_number": "1"}

    def save(self, name, loc):
        file = self.root / name
        file.write_bytes(json.dumps(loc).encode("utf-8"))
        return file

    def run_cli(self, cli, *args):
        def state():
            return {p.relative_to(self.root): (p.stat().st_mtime_ns, sha256(p))
                    for p in self.root.rglob("*") if p.is_file()}
        before = state()
        run = subprocess.run([sys.executable, "-I", "-B", str(cli), *map(str, args)],
                             cwd=self.root, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(before, state())
        for secret in (HIDDEN, "Unrelated Lot", str(self.root), "Traceback"):
            self.assertNotIn(secret, run.stdout + run.stderr)
        return run

    def single(self, locator, original=None, stage=None):
        return self.run_cli(SINGLE, "--stage-dir", self.stage if stage is None else stage,
                            "--source-file", self.a if original is None else original, "--locator-file", locator)

    def batch(self, pairs):
        args = ["--stage-dir", self.stage]
        for locator, original in pairs:
            args.extend(["--pair", locator, original])
        run = self.run_cli(BATCH, *args)
        self.assertEqual(run.stderr, "")
        doc = json.loads(run.stdout)
        self.assertEqual((set(doc), doc["schema_version"]), ({"schema_version", "results"}, 1))
        return run.returncode, doc["results"]

    def test_single_exact_raw_cells_and_explicit_original(self):
        loc = {**self.loc, "dashboard_snapshot_id": "a"*64}
        lf = self.save("loc.json", loc)
        dupe = self.root / "renamed-extract.dat"
        dupe.write_bytes(self.a.read_bytes())
        result = self.single(lf, dupe)
        self.assertEqual((result.returncode, result.stderr, json.loads(result.stdout)),
                         (0, "", {"schema_version": 1, "status": "matched",
                                  "cells": {"award_reference": "0610", "awardee": LITERAL}}))
        for src, stage, status in [(self.b, self.stage, "mismatch"),
                                   (self.root / "absent", self.stage, "unavailable"),
                                   (self.a, self.legacy, "unavailable")]:
            with self.subTest(status=status, src=src.name):
                r = self.single(lf, src, stage)
                self.assertEqual((r.returncode, r.stderr, json.loads(r.stdout)),
                                 (1, "", {"schema_version": 1, "status": status}))

    def test_mixed_role_batch_never_substitutes_or_discloses_extra_cells(self):
        amount = {**self.loc, "audit":"source_amount_conflict_audit", "field":"contract_amount_php",
                  "selection_key":CASE+"|contract_amount_php", "fields":["award_reference","contract_amount_php"]}
        b = {**self.loc,"source_sha256":sha256(self.b)}
        wrong = {**self.loc, "source_record_number":"2"}
        good = self.save("name.json", self.loc)
        m = self.save("amount.json", amount)
        other = self.save("name-b.json", b)
        wrong_file = self.save("wrong.json", wrong)
        invalid = self.save("invalid.json", {**self.loc, "raw_awardee": HIDDEN})
        inputs = [(good,self.a),(m,self.a),(good,self.b),(invalid,self.a),(wrong_file,self.a),(other,self.b)]
        def matched(i, loc, cells):
            return {"index":i, "status":"matched", "locator":loc, "cells":cells}
        self.assertEqual(self.batch(inputs), (1, [
            matched(1,self.loc,{"award_reference":"0610","awardee":LITERAL}),
            matched(2,amount,{"award_reference":"0610","contract_amount_php":"450"}),
            {"index":3,"status":"mismatch","locator":self.loc}, {"index":4,"status":"error"},
            {"index":5,"status":"mismatch","locator":wrong},
            matched(6,b,{"award_reference":"610","awardee":OTHER}),
        ]))

    def test_name_metadata_only_limit_and_strict_selector(self):
        lf = self.save("16k.json", self.loc)
        blob = b"\xef\xbb\xbf" + lf.read_bytes()
        lf.write_bytes(blob.ljust(16384, b" "))
        too_big = self.root / "over.json"
        too_big.write_bytes(lf.read_bytes() + b" ")
        bad = [too_big]
        for i, patch in enumerate([
                {"candidate_case_id":"philgeps:tender:610"}, {"case_id":"philgeps:tender:610"},
                {"selection_key":CASE+"|awardee"}, {"fields":["awardee","award_reference"]},
                {"field":"awardee","fields":["award_reference","comparison_key"]},
                {"case_id":CASE+"0"}, {"raw_value":LITERAL}, {"comparison_key":"north mill"},
                {"source_record_number":1}, {"dashboard_snapshot_id":"A"*64}]):
            bad.append(self.save(f"bad-{i}.json", {**self.loc, **patch}))
        code, rows = self.batch([(f,self.a) for f in bad]+[(lf,self.a)])
        self.assertEqual(code, 1)
        self.assertEqual(rows[:-1], [{"index":i,"status":"error"} for i in range(1,len(bad)+1)])
        self.assertEqual(rows[-1], {"index":len(bad)+1, "status":"matched", "locator":self.loc,
                                    "cells":{"award_reference":"0610","awardee":LITERAL}})
        p = self.single(bad[1])
        self.assertEqual((p.returncode, p.stdout, json.loads(p.stderr)),
                         (1, "", {"status":"error", "error":"invalid_or_incomplete_input"}))


if __name__ == "__main__":
    unittest.main()
