"""Verify the same-row line budget / notice ABC locator through both operator commands."""
import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from test_tender_line_item_budget_cli import fingerprint


TOOLS = Path(__file__).resolve().parents[1] / "tools"
SINGLE, BATCH = TOOLS / "verify_source_row.py", TOOLS / "verify_source_rows.py"
NEW = "tender_line_item_notice_budget_audit"
BUDGET, QTY, NTP = "tender_line_item_budget_audit", "tender_line_item_quantity_audit", "award_ntp_chronology_audit"
CASE, SECRET = "philgeps:tender:8842", "UNSELECTED_SYNTHETIC_AWARD_OR_FILENAME"
ITEM, ABC = "Item Budget", "Approved Budget of the Contract"
RAW = {"bid_reference": "Bid Reference No.", "line_item_number": "Line Item No", "notice_title": "Notice Title",
       "classification": "Classification", "solicitation_number": "Solicitation No.", "item_name": "Item Name",
       "unit_of_measure": "UOM", "quantity": "Quantity", "item_budget_php": ITEM, "approved_budget_php": ABC}
AUDIT_FIELDS = {NEW: list(RAW), BUDGET: list(RAW)[:-1], QTY: list(RAW)[:-2]}
AWARD = {"award_reference": "Award Reference No.", "award_date": "Award Date",
         "notice_to_proceed_date": "Notice to Proceed Date"}
ERROR = {"status": "error", "error": "invalid_or_incomplete_input"}


def line(number, amount, abc="1000", qty=" 010.0 ", **extra):
    return staging.source_fields(" 008842 ", **{
        "Notice Title": ' West &amp; East "supplies" ', "Solicitation No.": "",
        "Line Item No": number, "Item Name": 'Valve, model "R"', "UOM": " piece ",
        "Quantity": qty, ITEM: amount, ABC: abc, **extra})


class LineNoticeBudgetLocatorCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.root, cls.legacy = fx.root, fx.fixture_base()
        # First national record spans two physical lines. Award 8842 is on a different tender.
        cls.a = fx.source(SECRET + ".csv",
            line("1", "99999", **{"Procuring Entity (PE)": "OUTSIDE BUYER", "Item Name": "outside\r\nbuyer"}),
            line("1", " \t\u20b1 1,000.01 ", " 1,000.00 "), line("2", "1000.03"), line("3", "90"),
            staging.award_fields("8888", " 08842 ", "99999999") | {"Notice to Proceed Date": " 20/10/2026 ",
                                                                   "Award Title": SECRET})
        cls.b = fx.source("later.csv", line("2", "999.99"), line("3", "90", qty="11"), line("1", "1000"))
        cls.first, _ = fx.stage(cls.legacy, cls.a, "first")
        second, _ = fx.stage(cls.first, cls.b, "second", "2027Q1")
        cls.final, _ = fx.stage(second, cls.a, "alias", "2027Q2")
        cls.originals = {}
        for path in (cls.a, cls.b):
            with path.open(encoding="utf-8-sig", newline="") as stream:
                cls.originals[path] = list(csv.DictReader(stream))
        # The labels are hand-assigned from the explicit source rows, never from an audit report.
        extra = "Undocumented notice budget"
        cls.unattested = staging.csv_file(fx.root / "unknown.csv", [*staging.COLUMNS, extra],
                                          [line("1", "1001", **{extra: "99999"})])
        cls.unknown, _ = fx.stage(cls.first, cls.unattested, "unknown", "2027Q3")

    def doc(self, row="2", number="1", original=None, release="2026Q4", audit=NEW, **edits):
        return {"schema_version": 1, "source_system": "philgeps_quarterly", "audit": audit,
                "case_id": CASE, "selection_key": CASE+"|"+number, "line_item_number": number,
                "source_release": release, "source_sha256": sha256(original or self.a),
                "source_record_number": row, "fields": AUDIT_FIELDS[audit], **edits}

    def cells(self, path, row, audit=NEW):
        cols = AWARD if audit == NTP else {key: RAW[key] for key in AUDIT_FIELDS[audit]}
        return {k: self.originals[path][row-1][h] for k, h in cols.items()}

    def invoke(self, tool, *args):
        before = fingerprint(self.root)
        run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(tool), *map(str, args)],
                             cwd=self.root, capture_output=True, encoding="utf-8", timeout=90)
        self.assertEqual(before, fingerprint(self.root), "verification must not change any inputs or cwd")
        for text in (str(self.root), SECRET, "Traceback", "OUTSIDE BUYER", "99999999"):
            self.assertNotIn(text, run.stdout + run.stderr)
        return run

    def locator(self, name, doc):
        if isinstance(doc, Path):
            return doc
        path = self.root / name
        path.write_bytes(json.dumps(doc).encode("ascii"))
        return path

    def single(self, stage, doc, original, status, cells=None):
        run = self.invoke(SINGLE, "--stage-dir", stage, "--source-file", original,
                          "--locator-file", self.locator("single.json", doc))
        self.assertEqual(run.returncode, int(status != "matched"), run.stderr)
        if status == "error":
            self.assertEqual((run.stdout, json.loads(run.stderr)), ("", ERROR))
            return
        self.assertEqual(run.stderr, "")
        result = json.loads(run.stdout)
        self.assertEqual(result, {"schema_version": 1, "status": status, **({"cells": cells} if cells else {})})
        if cells:
            self.assertEqual(list(result["cells"]), list(cells))

    def batch(self, stage, pairs):
        args, expected = [], []
        for i, (doc, original, status, echoed, cells) in enumerate(pairs, 1):
            args.extend(("--pair", self.locator("pair-%d.json" % i, doc), original))
            expected.append({"index": i, "status": status, **({"locator": echoed} if echoed else {}),
                             **({"cells": cells} if cells else {})})
        run = self.invoke(BATCH, "--stage-dir", stage, *args)
        self.assertEqual((run.returncode, run.stderr), (int(any(x["status"] != "matched" for x in expected)), ""))
        result = json.loads(run.stdout)
        self.assertEqual(result, {"schema_version": 1, "results": expected})
        for got in result["results"]:
            if "cells" in got:
                self.assertEqual(list(got["cells"]), got["locator"]["fields"])

    def test_single_source_history_alias_and_byte_identical_original(self):
        d = self.doc(dashboard_snapshot_id="d"*64)
        copy = self.root / "renamed.dat"
        copy.write_bytes(self.a.read_bytes())
        for stage in (self.first, self.final):
            with self.subTest(stage=stage.name):
                self.single(stage, d, copy, "matched", self.cells(self.a, 2))
        alias = self.doc(release="2027Q2")
        self.single(self.final, alias, self.a, "matched", self.cells(self.a, 2))
        self.single(self.first, alias, self.a, "mismatch")
        self.single(self.legacy, d, self.a, "unavailable")
        self.single(self.final, d, self.root / "missing.csv", "unavailable")
        # Numerically unchanged, exactly the same byte count, wrong original.
        raw = self.a.read_bytes()
        self.assertEqual(raw.count(b" 1,000.00 "), 1)
        copy.write_bytes(raw.replace(b" 1,000.00 ", b"01,000.00 "))
        self.assertEqual(copy.stat().st_size, self.a.stat().st_size)
        self.single(self.final, d, copy, "mismatch")

    def test_batch_new_and_prior_routes_keep_row_order_and_distinct_scopes(self):
        award = {"schema_version": 1, "source_system": "philgeps_quarterly", "audit": NTP,
                 "case_id": "philgeps:award:8842", "selection_key": "philgeps:award:8842",
                 "source_release": "2026Q4", "source_sha256": sha256(self.a), "source_record_number": "5",
                 "fields": list(AWARD)}
        budget = self.doc("1", "2", self.b, "2027Q1", BUDGET)
        newest = self.doc("3", "2", release="2027Q2")
        quantity = self.doc("4", "3", audit=QTY)
        exact = [(newest, self.a, self.cells(self.a, 3)), (award, self.a, self.cells(self.a, 5, NTP)),
                 (budget, self.b, self.cells(self.b, 1, BUDGET)), (quantity, self.a, self.cells(self.a, 4, QTY)),
                 (self.doc(), self.a, self.cells(self.a, 2))]
        self.batch(self.final, [(d, f, "matched", d, c) for d, f, c in exact])
        wrong = [(self.doc("3"), self.a), (self.doc("2", "2"), self.a), (self.doc("5"), self.a),
                 (self.doc("4", "3"), self.a), (self.doc(release="2027Q1"), self.a), (self.doc(), self.b),
                 (self.doc("3", original=self.b, release="2027Q1"), self.b),
                 (self.doc("1", "2", self.b, "2027Q1"), self.b)]
        self.batch(self.final, [(d, f, "mismatch", d, None) for d, f in wrong])

    def test_recompute_current_same_file_eligibility_and_compare_literal_cells(self):
        d = self.doc()
        unknown = self.doc("1", original=self.unattested, release="2027Q3")
        self.batch(self.unknown, [(d, self.a, "matched", d, self.cells(self.a, 2)),
                                  (unknown, self.unattested, "mismatch", unknown, None)])
        stage = shutil.copytree(self.first, self.root / "stale")
        archive = stage / "official" / OBSERVATIONS_FILE
        rows = [json.loads(line) for line in archive.read_bytes().splitlines()]
        by_row = {r["source_record_number"]: r["values"] for r in rows if r["source_sha256"] == sha256(self.a)}
        def save_rows():
            archive.write_bytes("".join(json.dumps(r)+"\n" for r in rows).encode("ascii"))
        # Unchanged target cells cannot pass if a different line of this Tender/file now conflicts on ABC.
        by_row["3"]["approved_budget_php"] = "999"
        save_rows()
        self.single(stage, d, self.a, "mismatch")
        by_row["3"]["approved_budget_php"] = "1000"
        # Stage eligibility restored, but numerically equal ABC is not the literal recorded spelling.
        by_row["2"]["approved_budget_php"] = "1000.0"
        save_rows()
        sibling = self.doc("3", "2")
        # Every locator in this Tender/file depends on the same exact source scope.
        # Numerically equivalent sibling edits must not be accepted by an untouched locator.
        self.batch(stage, [(d, self.a, "mismatch", d, None),
                           (sibling, self.a, "mismatch", sibling, None)])
        by_row["2"]["approved_budget_php"] = " 1,000.00 "
        save_rows()
        self.batch(stage, [(d, self.a, "matched", d, self.cells(self.a, 2)),
                           (sibling, self.a, "matched", sibling, self.cells(self.a, 3))])

    def test_bom_inclusive_16kib_cap_and_untrusted_documents(self):
        d = self.doc()
        payload = b"\xef\xbb\xbf" + json.dumps(d).encode("ascii")
        paths = []
        for n in (16383, 16384, 16385):
            path = self.root / ("locator-%d.json" % n)
            path.write_bytes(payload.ljust(n, b" "))
            self.assertEqual(path.stat().st_size, n)
            paths.append(path)
        keys = list(RAW)
        dup = self.root / "duplicates.json"
        dup.write_bytes(b'{"source_record_number":"'+SECRET.encode()+b'",'+json.dumps(d).encode()[1:])
        bad = [paths[-1], dup, self.doc(raw_item_budget_php=SECRET), self.doc(case_id="philgeps:award:8842"),
               self.doc(selection_key=CASE+"|2"), self.doc(line_item_number="01"), self.doc(source_record_number=2),
               self.doc(fields=keys[:-1]), self.doc(fields=keys[:-2]+keys[-2:][::-1]),
               self.doc(fields=keys[:-1]+["contract_amount_php"]), self.doc(fields=keys+["private_note"]),
               {k: v for k, v in d.items() if k != "line_item_number"}]
        self.batch(self.first, [(x, self.a, "error", None, None) for x in bad] +
                   [(x, self.a, "matched", d, self.cells(self.a, 2)) for x in paths[:2]])
        self.single(self.first, paths[-1], self.a, "error")

    def test_invalid_stage_is_sanitized_for_both_commands(self):
        stage = shutil.copytree(self.final, self.root / "broken")
        with (stage / "official" / OBSERVATIONS_FILE).open("ab") as out:
            out.write(('{"private":"' + SECRET + '","private":0}\n').encode("ascii"))
        d = self.doc()
        self.single(stage, d, self.a, "error")
        self.batch(stage, [(d, self.a, "error", d, None)])


if __name__ == "__main__":
    unittest.main()
