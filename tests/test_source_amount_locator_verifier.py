"""A copied money locator must replay its own cited role and literal source cells."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from source_row_verifier import verify_source_row
from tools.audit_source_amount_conflicts import report


TOOLS = Path(__file__).resolve().parents[1] / "tools"
PRIVATE = "SYNTHETIC_UNRELATED_TITLE_DO_NOT_PRINT"
AWARD = ("award", "award_reference", "contract_amount_php")
TENDER = ("tender", "bid_reference", "approved_budget_php")


def row(bid, award, amount, budget):
    return {**staging.award_fields(bid, award, amount),
            "Approved Budget of the Contract": budget, "Item Budget": "765.43",
            "Award Title": PRIVATE, "Awardee Organization Name": PRIVATE}


def locator(role, identifier, original, number="2", release="2026Q4"):
    kind, reference, field = role
    case = f"philgeps:{kind}:{identifier}"
    return {"schema_version": 1, "source_system": "philgeps_quarterly",
            "audit": "source_amount_conflict_audit", "case_id": case,
            "field": field, "selection_key": f"{case}|{field}", "fields": [reference, field],
            "source_sha256": sha256(original), "source_release": release,
            "source_record_number": number}


def fingerprint(root):
    return {p.relative_to(root): (sha256(p), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


class SourceAmountLocatorVerifierTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.root
        self.base = self.fx.fixture_base()

    def paired(self):
        # National logical row 2 starts on physical line 4; retained buyer row 1.
        first = self.fx.source(PRIVATE + ".csv",
            staging.source_fields("81", **{"Procuring Entity (PE)": "OTHER BUYER",
                                          "Notice Title": "two\nlines"}),
            row("00081", " 0081 ", " \u20b1 2,300.50 ", "  95,001.00 "),
            row("82", "82", "100", "1000.00"))
        second = self.fx.source("source-b.csv",
            row("81", "81", "2300.51", "95001.01"), row("82", "82", "101", "1000"))
        one, _ = self.fx.stage(self.base, first, "stage-a")
        two, _ = self.fx.stage(one, second, "stage-b")
        return first, second, one, two

    def save(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def run_cli(self, script, *args):
        before = fingerprint(self.root)
        p = subprocess.run([sys.executable, "-I", "-B", str(TOOLS / script), *map(str, args)],
                           cwd=self.root, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(fingerprint(self.root), before)
        for marker in (PRIVATE, str(self.root), "OTHER BUYER", "Traceback"):
            self.assertNotIn(marker, p.stdout + p.stderr)
        return p

    def test_exact_typed_source_cells_in_single_and_batch_cli(self):
        a, b, _, two = self.paired()
        stage, _ = self.fx.stage(two, a, "alias", "2027Q1")
        with a.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            next(reader)
            self.assertEqual(reader.line_num, 3)
            self.assertEqual(next(reader)["Award Reference No."], " 0081 ")
        packet = report(stage)
        self.assertCountEqual([(l["case_id"], l["field"]) for l in packet["leads"]],
                              [("philgeps:award:81", AWARD[2]), ("philgeps:tender:81", TENDER[2]),
                               ("philgeps:award:82", AWARD[2])])
        copied = self.root / "supplied-original.dat"
        copied.write_bytes(a.read_bytes())
        cases = [
            (locator(AWARD, 81, a), copied, {AWARD[1]: " 0081 ", AWARD[2]: " \u20b1 2,300.50 "}),
            (locator(TENDER, 81, a), a, {TENDER[1]: "00081", TENDER[2]: "  95,001.00 "}),
            (locator(AWARD, 81, b, "1"), b, {AWARD[1]: "81", AWARD[2]: "2300.51"}),
            ({**locator(TENDER, 81, a, release="2027Q1"), "dashboard_snapshot_id": "f"*64}, copied,
             {TENDER[1]: "00081", TENDER[2]: "  95,001.00 "}),
        ]
        args = []
        for i, (loc, original, expected) in enumerate(cases):
            path = self.save(f"locator-{i}.json", loc)
            args.extend(["--pair", path, original])
            if i in (0, 1):
                p = self.run_cli("verify_source_row.py", "--stage-dir", stage, "--locator-file", path,
                                 "--source-file", original)
                self.assertEqual((p.returncode, p.stderr), (0, ""))
                self.assertEqual(json.loads(p.stdout), {"schema_version": 1, "status": "matched", "cells": expected})
        p = self.run_cli("verify_source_rows.py", "--stage-dir", stage, *args)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual(json.loads(p.stdout), {"schema_version": 1, "results": [
            {"index": i, "status": "matched", "locator": loc, "cells": cells}
            for i, (loc, _, cells) in enumerate(cases, 1)]})

    def test_no_substitution_and_no_disclosure_for_rejected_batch_pairs(self):
        a, b, _, stage = self.paired()
        loc = locator(AWARD, 81, a)
        other = self.root / "same-size.csv"
        other.write_bytes(a.read_bytes().replace(PRIVATE.encode(), b"X"*len(PRIVATE)))
        self.assertEqual(other.stat().st_size, a.stat().st_size)
        self.assertNotEqual(sha256(other), sha256(a))
        cases = [
            (loc, other, "mismatch"), (loc, b, "mismatch"),
            ({**loc, "source_sha256": sha256(b)}, a, "mismatch"),
            ({**loc, "source_release": "2027Q3"}, a, "mismatch"),
            ({**loc, "source_record_number": "1"}, a, "mismatch"),
            ({**loc, "source_record_number": "3"}, a, "mismatch"),
            (locator(TENDER, 82, a, "3"), a, "mismatch"),  # a real source row, but only the award is a lead
            ({**loc, "selection_key": locator(TENDER, 81, a)["selection_key"]}, a, "error"),
            ({**loc, "field": TENDER[2]}, a, "error"),
            ({**loc, "fields": [TENDER[1], AWARD[2]]}, a, "error"),
            ({**loc, "fields": [AWARD[1], "item_budget_php"]}, a, "error"),
            ({**loc, "candidate_case_id": "philgeps:tender:81"}, a, "error"),
            (loc, self.root / ".." / self.root.name / a.name, "error"),
            (loc, self.root / "absent.csv", "unavailable"),
            (loc, a, "matched"),
        ]
        args = []
        for i, (request, original, _) in enumerate(cases):
            args += ["--pair", self.save(f"pair-{i}.json", request), original]
        p = self.run_cli("verify_source_rows.py", "--stage-dir", stage, *args)
        self.assertEqual((p.returncode, p.stderr), (1, ""))
        items = json.loads(p.stdout)["results"]
        self.assertEqual(len(items), len(cases))
        for i, ((request, _, status), item) in enumerate(zip(cases, items), 1):
            self.assertEqual((item["index"], item["status"]), (i, status))
            if status != "matched":
                self.assertNotIn("cells", item)
            if status != "error":
                self.assertEqual(item["locator"], request)
            elif i != 13:  # unsafe original path, but its locator itself was valid
                self.assertNotIn("locator", item)
        self.assertEqual(items[-1]["cells"], {AWARD[1]: " 0081 ", AWARD[2]: " \u20b1 2,300.50 "})

    def test_original_raw_comparison_not_just_equal_centavos_or_canonical_identifier(self):
        a, _, _, stage = self.paired()
        path = stage / "official" / OBSERVATIONS_FILE
        pristine = path.read_bytes()
        loc = locator(AWARD, 81, a)
        for field, spelling in [(AWARD[1], "81"), (AWARD[2], "2300.50")]:
            with self.subTest(field=field):
                rows = [json.loads(s) for s in pristine.splitlines()]
                targeted, = [r for r in rows if r["source_sha256"] == sha256(a)
                             and r["source_record_number"] == "2"]
                targeted["values"][field] = spelling
                path.write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf-8")
                lead, = [l for l in report(stage)["leads"] if l["case_id"] == loc["case_id"]]
                self.assertEqual(lead["values_centavos"], ["230050", "230051"])
                before = fingerprint(self.root)
                self.assertEqual(verify_source_row(stage, a, loc), {"schema_version": 1, "status": "mismatch"})
                self.assertEqual(fingerprint(self.root), before)

    def test_legacy_alias_only_malformed_tokens_and_within_digest_conflicts_abstain(self):
        a, _, one, two = self.paired()
        loc = locator(AWARD, 81, a)
        alias, _ = self.fx.stage(one, a, "alias-only", "2027Q1")
        bad = self.fx.source("ambiguous.csv", row("81", "81", "2,30.51", "95001.00"))
        malformed, _ = self.fx.stage(two, bad, "malformed")
        disagree = self.fx.source("internally-disagrees.csv", row("81", "81", "2300.50", "95001"),
                                  row("81", "81", "2300.51", "95001"))
        ambiguous, _ = self.fx.stage(two, disagree, "internally-disagrees")
        before = fingerprint(self.root)
        for stage, status in [(self.base, "unavailable"), (alias, "mismatch"),
                              (malformed, "mismatch"), (ambiguous, "mismatch")]:
            with self.subTest(stage=stage.name):
                self.assertEqual(verify_source_row(stage, a, loc), {"schema_version": 1, "status": status})
        # An unsupported award cell does not poison the separately cited tender budget on the same row.
        self.assertEqual(verify_source_row(malformed, a, locator(TENDER, 81, a))["cells"],
                         {TENDER[1]: "00081", TENDER[2]: "  95,001.00 "})
        self.assertEqual(fingerprint(self.root), before)

    def test_one_cent_beyond_decimal_and_integer_conversion_limits_still_replays_raw_text(self):
        digits = "9" * 4500
        a = self.fx.source("big-a.csv", row("05", "05", digits+".01", "500"))
        b = self.fx.source("big-b.csv", row("5", "5", digits+".02", "500.00"))
        one, _ = self.fx.stage(self.base, a, "big-stage-a")
        two, _ = self.fx.stage(one, b, "big-stage-b")
        lead, = report(two)["leads"]
        self.assertEqual(lead["values_centavos"], [digits+"01", digits+"02"])
        before = fingerprint(self.root)
        for src, ref, tail in ((a, "05", ".01"), (b, "5", ".02")):
            self.assertEqual(verify_source_row(two, src, locator(AWARD, 5, src, "1")),
                             {"schema_version": 1, "status": "matched",
                              "cells": {AWARD[1]: ref, AWARD[2]: digits+tail}})
        self.assertEqual(fingerprint(self.root), before)

    def test_damaged_stage_returns_sanitized_cli_error_without_raw_cells(self):
        a, _, _, two = self.paired()
        (two / "official" / OBSERVATIONS_FILE).write_text("{broken " + PRIVATE, encoding="utf-8")
        path = self.save("locator.json", locator(AWARD, 81, a))
        p = self.run_cli("verify_source_row.py", "--stage-dir", two, "--locator-file", path, "--source-file", a)
        self.assertEqual((p.returncode, p.stdout, json.loads(p.stderr)),
                         (1, "", {"status": "error", "error": "invalid_or_incomplete_input"}))


if __name__ == "__main__":
    unittest.main()
