"""Process-level replay of metadata-only locators for exact Tender line-item quantities."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256


TOOLS = Path(__file__).resolve().parents[1] / "tools"
SINGLE, BATCH = TOOLS / "verify_source_row.py", TOOLS / "verify_source_rows.py"
CASE = "philgeps:tender:701"
FIELDS = ["bid_reference", "line_item_number", "notice_title", "classification",
          "solicitation_number", "item_name", "unit_of_measure", "quantity"]
TITLE = '  Pumps, "North" &amp; West  '
NAMES = {"1": 'Pump, type "A"', "2": "Cable &amp; Reel"}
UNITS = {"1": " piece ", "2": "m"}
PRIVATE = "UNSELECTED_NOTE_AND_FILENAME"
BAD = {"status": "error", "error": "invalid_or_incomplete_input"}


def cells(ref, line, qty):
    return dict(zip(FIELDS, (ref, line, TITLE, "Goods", "", NAMES[line], UNITS[line], qty), strict=True))


def item(ref, line, qty):
    return staging.source_fields(ref, **dict(zip(
        ["Bid Reference No.", "Line Item No", "Notice Title", "Classification", "Solicitation No.",
         "Item Name", "UOM", "Quantity"], cells(ref, line, qty).values(), strict=True)))


class TenderLineItemQuantityLocatorCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.root, cls.base = fx.root, fx.fixture_base()
        cls.a = fx.source(PRIVATE + ".csv",
            staging.source_fields("99", **{"Procuring Entity (PE)": "OTHER BUYER",
                                          "Notice Title": "outside\r\nmultiline"}),
            item(" 000701 ", "1", " \t010.5000 "), item("0701", "2", "040.0"),
            item("00701", "1", "10.5"), item("702", "1", "55"),
            staging.award_fields("999", " 00701 ", "500") |
                {"Notice to Proceed Date": " 20/10/2026 ", "Award Title": PRIVATE})
        cls.b = fx.source("second.csv", item("701", "1", "12"), item("701", "2", "44"), item("702", "1", "60"))
        cls.first, _ = fx.stage(cls.base, cls.a, "first")
        second, _ = fx.stage(cls.first, cls.b, "second")
        cls.stage, _ = fx.stage(second, cls.a, "alias", "2027Q1")
        # Unknown extra heading on an otherwise blank item block vetoes this Tender, NOT 702.
        extra = "Alternate Line Item No"
        hidden = staging.csv_file(cls.root / "hidden.csv", [*staging.COLUMNS, extra],
                                  [staging.source_fields("701", **{extra: "2"})])
        cls.hidden, _ = fx.stage(cls.stage, hidden, "hidden-stage", "2027Q2")
        # When all headings are known, a missing required optional affects the numbered item only.
        no_sol = item("701", "1", "12")
        del no_sol["Solicitation No."]
        narrowed = staging.csv_file(cls.root / "no-sol.csv", [h for h in staging.COLUMNS if h != "Solicitation No."],
                                    [no_sol])
        cls.narrowed, _ = fx.stage(cls.stage, narrowed, "missing-sol", "2027Q3")
        cls.loc = dict(schema_version=1, source_system="philgeps_quarterly", audit="tender_line_item_quantity_audit",
                       case_id=CASE, line_item_number="1", selection_key=CASE+"|1", fields=FIELDS,
                       source_release="2026Q4", source_sha256=sha256(cls.a), source_record_number="2")

    def doc(self, line="1", case=CASE, **overrides):
        return {**self.loc, "case_id":case, "line_item_number":line, "selection_key":case+"|"+line, **overrides}

    def locator(self, name, value):
        path = self.root / name
        path.write_bytes(json.dumps(value).encode("utf-8"))
        return path

    def cli(self, tool, *args):
        def fingerprint():
            return {f.relative_to(self.root): (sha256(f), f.stat().st_mtime_ns)
                    for f in self.root.rglob("*") if f.is_file()}
        before = fingerprint()
        run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(tool), *map(str, args)],
                             cwd=self.root, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(fingerprint(), before)
        for secret in (PRIVATE, "OTHER BUYER", "outside", str(self.root), "Traceback"):
            self.assertNotIn(secret, run.stdout + run.stderr)
        return run

    def single(self, stage, loc, src):
        return self.cli(SINGLE, "--stage-dir", stage, "--source-file", src, "--locator-file", loc)

    def batch(self, stage, pairs):
        return self.cli(BATCH, "--stage-dir", stage, *(x for loc, src in pairs for x in ("--pair", loc, src)))

    def assert_run(self, run, code, document):
        self.assertEqual((run.returncode, run.stderr), (code, ""))
        decoded = json.loads(run.stdout)
        self.assertEqual(decoded, document)
        # JSON object equality would ignore the published order of returned cells.
        for d in decoded.get("results", [decoded]):
            if "cells" in d:
                self.assertEqual(list(d["cells"]), d.get("locator", self.loc)["fields"])

    def check_batch(self, stage, cases):
        pairs, expected = [], []
        for index, (doc, source, expected_cells) in enumerate(cases, 1):
            pairs.append((self.locator(f"pair-{index}.json", doc), source))
            expected.append(dict(index=index, locator=doc, status="matched", cells=expected_cells)
                            if expected_cells is not None else dict(index=index, locator=doc, status="mismatch"))
        self.assert_run(self.batch(stage, pairs), int(any(c is None for _, _, c in cases)),
                        {"schema_version":1, "results":expected})

    def test_single_replays_literal_csv_not_normalized_projection_and_rejects_wrong_files(self):
        loc = self.locator("single.json", self.doc(dashboard_snapshot_id="e"*64))
        renamed = self.root / "explicit-original.dat"
        renamed.write_bytes(self.a.read_bytes())
        altered = self.root / "one-byte-changed.csv"
        altered.write_bytes(renamed.read_bytes().replace(b"010.5000", b"010.5001", 1))
        self.assertEqual(altered.stat().st_size, renamed.stat().st_size)
        self.assertNotEqual(sha256(altered), sha256(renamed))
        for stage, src, status in (
                (self.stage, renamed, "matched"), (self.first, renamed, "mismatch"),
                (self.stage, altered, "mismatch"), (self.stage, self.root / "absent.csv", "unavailable")):
            with self.subTest(stage=stage.name, src=src.name):
                want = dict(schema_version=1, status=status)
                if status == "matched":
                    want["cells"] = cells(" 000701 ", "1", " \t010.5000 ")
                self.assert_run(self.single(stage, loc, src), int(status != "matched"), want)

    def test_reverse_mixed_batch_keeps_alias_siblings_and_old_award_route_distinct(self):
        # Same-number Award belongs to Tender 999; it must still verify on its OLD route.
        award = {**self.loc, "audit":"award_ntp_chronology_audit", "case_id":"philgeps:award:701",
                 "selection_key":"philgeps:award:701", "fields":["award_reference","award_date","notice_to_proceed_date"],
                 "source_record_number":"6"}
        del award["line_item_number"]
        a_cells = dict(zip(award["fields"], [" 00701 ", "21/10/2026", " 20/10/2026 "], strict=True))
        orders = [
            (self.doc(source_record_number="4", source_release="2027Q1"), self.a, cells("00701","1","10.5")),
            (self.doc("2", source_record_number="3"), self.a, cells("0701","2","040.0")),
            (award, self.a, a_cells),
            (self.doc("2", source_sha256=sha256(self.b), source_record_number="2"), self.b, cells("701","2","44")),
            (self.loc, self.a, cells(" 000701 ","1"," \t010.5000 "))]
        self.check_batch(self.stage, orders)
        # Wrong row, wrong line with internally coherent key, neighbor Tender,
        # missing alias, and same numeric Award row must disclose nothing.
        self.check_batch(self.stage, [
            (self.doc(source_record_number="3"), self.a, None), (self.doc("2"), self.a, None),
            (self.doc(source_record_number="5"), self.a, None), (self.doc(source_record_number="1"), self.a, None),
            (self.doc(source_release="2027Q3"), self.a, None), (self.doc(source_record_number="6"), self.a, None),
            orders[1]])

    def test_stale_header_scope_withholds_only_affected_tender_or_line(self):
        one = (self.loc, self.a, cells(" 000701 ","1"," \t010.5000 "))
        two = (self.doc("2", source_record_number="3"), self.a, cells("0701","2","040.0"))
        other = (self.doc(case="philgeps:tender:702", source_record_number="5"), self.a, cells("702","1","55"))
        self.check_batch(self.stage, [one, two, other])
        self.check_batch(self.narrowed, [(*one[:2], None), two, other])
        self.check_batch(self.hidden, [(*one[:2], None), (*two[:2], None), other])

    def test_16kib_boundary_exact_role_line_field_order_and_privacy(self):
        cap = self.locator("cap.json", self.loc)
        cap.write_bytes((b"\xef\xbb\xbf" + cap.read_bytes()).ljust(16384, b" "))
        over = self.root / "over.json"
        over.write_bytes(cap.read_bytes()+b" ")
        duplicate = self.root / "duplicate.json"
        duplicate.write_bytes(b'{"line_item_number":"'+PRIVATE.encode()+b'",'+json.dumps(self.loc).encode()[1:])
        missing = dict(self.loc)
        del missing["line_item_number"]
        docs = [missing, self.doc("01"), self.doc(" 1"), self.doc("１"), self.doc("0"),
                self.doc(line_item_number=1), self.doc(selection_key=CASE+"|2"),
                self.doc(case="philgeps:award:701"), self.doc(fields=FIELDS[::-1]),
                self.doc(fields=[*FIELDS[:-1],"item_budget_php"]), self.doc(raw_quantity=PRIVATE),
                self.doc(field="quantity"), self.doc(source_record_number=2)]
        bad = [over, duplicate, *(self.locator(f"bad-{i}.json", x) for i,x in enumerate(docs))]
        self.assertEqual(len(bad), 15)
        run = self.single(self.stage, over, self.a)
        self.assertEqual((run.returncode, run.stdout, json.loads(run.stderr)), (1,"",BAD))
        expected = [dict(index=i,status="error") for i in range(1,16)]
        expected.append(dict(index=16,status="matched",locator=self.loc,cells=cells(" 000701 ","1"," \t010.5000 ")))
        self.assert_run(self.batch(self.stage, [(p,self.a) for p in [*bad,cap]]), 1,
                        dict(schema_version=1,results=expected))

    def test_corrupt_stage_sanitized_in_single_and_batch(self):
        stage = shutil.copytree(self.stage, self.root / "drifted")
        archive = stage / "official" / OBSERVATIONS_FILE
        rows = [json.loads(l) for l in archive.read_bytes().splitlines()]
        corrupt = [r for r in rows if r["source_sha256"] == self.loc["source_sha256"]
                   and r["source_record_number"] == "2"]
        self.assertEqual(len(corrupt), 2)
        for record in corrupt:
            record["publication_dates"]["published_date"] = PRIVATE
        archive.write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf-8")
        path = self.locator("drift.json", self.loc)
        run = self.single(stage, path, self.a)
        self.assertEqual((run.returncode,run.stdout,json.loads(run.stderr)), (1,"",BAD))
        self.assert_run(self.batch(stage, [(path,self.a)]), 1,
                        {"schema_version":1, "results":[dict(index=1,status="error",locator=self.loc)]})


if __name__ == "__main__":
    unittest.main()
