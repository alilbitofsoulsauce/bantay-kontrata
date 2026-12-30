"""Process-level checks for exact metadata-only Tender line-budget source-row locators."""
import csv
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
BUDGET, QUANTITY = "tender_line_item_budget_audit", "tender_line_item_quantity_audit"
CASE, PRIVATE = "philgeps:tender:88001", "PRIVATE_UNSELECTED_AWARD_OR_FILE"
FIELDS = ["bid_reference", "line_item_number", "notice_title", "classification", "solicitation_number",
          "item_name", "unit_of_measure", "quantity", "item_budget_php"]
HEADERS = ["Bid Reference No.", "Line Item No", "Notice Title", "Classification", "Solicitation No.",
           "Item Name", "UOM", "Quantity", "Item Budget"]
BAD = {"status": "error", "error": "invalid_or_incomplete_input"}


def line(ref, n, qty, budget):
    return staging.source_fields(ref, **{
        "Notice Title": ' Supply of valves, "East" &amp; West ', "Solicitation No.": "",
        "Approved Budget of the Contract": "10,000.00", "Line Item No": n,
        "Item Name": {"1": 'Gear &amp; brass, model "B"', "2": "Rotor", "3": "Wire"}[n],
        "UOM": " piece " if n != "3" else "m", "Quantity": qty, "Item Budget": budget,
    })


class TenderLineBudgetLocatorCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.root, cls.legacy = fx.root, fx.fixture_base()
        foreign = staging.source_fields("88001", **{"Procuring Entity (PE)": "OTHER BUYER",
                                                    "Notice Title": "unrelated\r\nnational row"})
        cls.a = fx.source(PRIVATE + ".csv", foreign,
            line(" 0088001 ", "1", " \t010.000 ", " 6,000.00 "), line("88001", "2", "2", "4,000.00"),
            line("88001", "3", "22", "500.00"),
            staging.award_fields("991", " 0088001 ", "9500") | {"Notice to Proceed Date": " 20/10/2026 ",
                                                                 "Award Title": PRIVATE})
        cls.b = fx.source("B.csv", line("88001", "3", "23", "500.00"),
                         line("88001", "2", "002.00", "3999.99"), foreign,
                         line("88001", "1", "10", "6000.01"))
        cls.first, _ = fx.stage(cls.legacy, cls.a, "first")
        second, _ = fx.stage(cls.first, cls.b, "second")
        cls.stage, _ = fx.stage(second, cls.a, "relabeled", "2027Q1")
        # Later exact row changes requested quantity only on budget line 1.
        cls.changed, _ = fx.stage(cls.stage, fx.source("C.csv", line("88001", "1", "11", "6000.01")),
                                  "late-quantity", "2027Q2")
        cls.originals = {}
        for f in (cls.a, cls.b):
            with f.open(encoding="utf-8-sig", newline="") as stream:
                cls.originals[f] = list(csv.DictReader(stream))

    def doc(self, line="1", row="2", original=None, release="2026Q4", audit=BUDGET, **kw):
        return dict({"schema_version": 1, "source_system": "philgeps_quarterly", "audit": audit,
                     "case_id": CASE, "line_item_number": line, "selection_key": CASE+"|"+line,
                     "source_release": release, "source_sha256": sha256(original or self.a),
                     "source_record_number": row, "fields": FIELDS if audit == BUDGET else FIELDS[:-1]}, **kw)

    def literal(self, original, ordinal, quantity_only=False):
        row = self.originals[original][ordinal - 1]
        return {f: row[h] for f, h in zip(FIELDS, HEADERS, strict=True)
                if not quantity_only or f != "item_budget_php"}

    def save(self, name, doc):
        path = self.root / name
        path.write_bytes(json.dumps(doc, ensure_ascii=True).encode("ascii"))
        return path

    def invoke(self, tool, *args):
        def hashes():
            return {p.relative_to(self.root): (p.stat().st_mtime_ns, sha256(p))
                    for p in self.root.rglob("*") if p.is_file()}
        before = hashes()
        run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(tool), *map(str, args)],
                             cwd=self.root, capture_output=True, encoding="utf-8", timeout=90)
        self.assertEqual(hashes(), before, "verification cannot edit the stage, inputs or cwd")
        for token in (PRIVATE, "OTHER BUYER", "unrelated", str(self.root), "Traceback"):
            self.assertNotIn(token, run.stdout + run.stderr)
        return run

    def single(self, stage, loc, original):
        return self.invoke(SINGLE, "--stage-dir", stage, "--locator-file", loc, "--source-file", original)

    def assert_single(self, run, status, cells=None):
        self.assertEqual((run.returncode, run.stderr), (int(status != "matched"), ""))
        doc = json.loads(run.stdout)
        expected = {"schema_version": 1, "status": status}
        if cells is not None:
            expected["cells"] = cells
            self.assertEqual(list(doc["cells"]), list(cells))
        self.assertEqual(doc, expected)

    def check_batch(self, stage, cases):
        args, expected = [], []
        for index, (locator, original, returned_locator, status, cells) in enumerate(cases, 1):
            path = locator if isinstance(locator, Path) else self.save("pair-%s.json" % index, locator)
            args += ["--pair", path, original]
            item = {"index": index, "status": status}
            if returned_locator is not None:
                item["locator"] = returned_locator
            if cells is not None:
                item["cells"] = cells
            expected.append(item)
        run = self.invoke(BATCH, "--stage-dir", stage, *args)
        self.assertEqual((run.returncode, run.stderr), (int(any(x["status"] != "matched" for x in expected)), ""))
        got = json.loads(run.stdout)
        self.assertEqual(got, {"schema_version": 1, "results": expected})
        for result in got["results"]:
            if "cells" in result:
                self.assertEqual(list(result["cells"]), result["locator"]["fields"])

    def test_single_exact_raw_budget_and_equal_length_wrong_original(self):
        doc = self.doc(dashboard_snapshot_id="d"*64)
        loc = self.save("single.json", doc)
        renamed = self.root / "renamed-original.dat"
        renamed.write_bytes(self.a.read_bytes())
        self.assert_single(self.single(self.stage, loc, renamed), "matched", self.literal(self.a, 2))
        # Same normalized amount, but different raw bytes of identical length.
        changed = self.root / "changed.csv"
        old, new = b" 6,000.00 ", b"06,000.00 "
        self.assertEqual(self.a.read_bytes().count(old), 1)
        changed.write_bytes(self.a.read_bytes().replace(old, new))
        self.assertEqual(changed.stat().st_size, renamed.stat().st_size)
        self.assertNotEqual(sha256(changed), sha256(renamed))
        self.assert_single(self.single(self.stage, loc, changed), "mismatch")
        self.assert_single(self.single(self.stage, loc, self.root / "missing.csv"), "unavailable")
        self.assert_single(self.single(self.legacy, loc, self.a), "unavailable")

    def test_reverse_mixed_routes_keep_exact_alias_line_and_role(self):
        # Two budget lines and one distinct quantity line of the same Tender;
        # a same-number Award on a different Tender verifies on its existing route.
        award = {"schema_version": 1, "source_system": "philgeps_quarterly", "audit": "award_ntp_chronology_audit",
                 "case_id": "philgeps:award:88001", "selection_key": "philgeps:award:88001",
                 "source_release": "2026Q4", "source_sha256": sha256(self.a), "source_record_number": "5",
                 "fields": ["award_reference", "award_date", "notice_to_proceed_date"]}
        vals = self.originals[self.a][4]
        award_cells = dict(zip(award["fields"], [vals["Award Reference No."], vals["Award Date"],
                                                  vals["Notice to Proceed Date"]], strict=True))
        cases = [(self.doc("2", "2", self.b), self.b, self.literal(self.b, 2)),
                 (award, self.a, award_cells),
                 (self.doc("1", "2", release="2027Q1"), self.a, self.literal(self.a, 2)),
                 (self.doc("3", "4", audit=QUANTITY), self.a, self.literal(self.a, 4, True)),
                 (self.doc("1", "4", self.b), self.b, self.literal(self.b, 4))]
        self.check_batch(self.stage, [(d, src, d, "matched", cells) for d,src,cells in cases])
        negatives = [(self.doc(row="3"), self.a), (self.doc("2"), self.a), (self.doc(row="5"), self.a),
                     (self.doc("3", "4"), self.a), (self.doc(audit=QUANTITY), self.a),
                     (self.doc(release="2027Q2"), self.a), (self.doc(), self.b)]
        self.check_batch(self.stage, [(d, f, d, "mismatch", None) for d,f in negatives])

    def test_eligibility_recomputed_for_current_stage_and_literal_archive(self):
        one, two = self.doc(), self.doc("2", "3")
        self.check_batch(self.first, [(one, self.a, one, "mismatch", None)])
        self.check_batch(self.changed, [(one, self.a, one, "mismatch", None),
                                       (two, self.a, two, "matched", self.literal(self.a, 3))])
        # Same numeric cents and intact alias coverage, but the original spelling
        # does not agree. The stage is not an authority over the exact original.
        stage = shutil.copytree(self.stage, self.root / "reformatted")
        archive = stage / "official" / OBSERVATIONS_FILE
        rows = [json.loads(raw) for raw in archive.read_bytes().splitlines()]
        selected = [r for r in rows if r["source_sha256"] == one["source_sha256"]
                    and r["source_record_number"] == "2"]
        self.assertEqual(len(selected), 2)
        for r in selected:
            r["values"]["item_budget_php"] = "6000.0"
        archive.write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf-8")
        self.check_batch(stage, [(one, self.a, one, "mismatch", None),
                                 (two, self.a, two, "matched", self.literal(self.a, 3))])

    def test_byte_cap_and_malformed_role_never_echo_untrusted_cells(self):
        valid = self.doc()
        data = b"\xef\xbb\xbf" + json.dumps(valid).encode("ascii")
        paths = []
        for n in (16383, 16384, 16385):
            f = self.root / ("limit-%d.json" % n)
            f.write_bytes(data.ljust(n, b" "))
            paths.append(f)
        missing = dict(valid)
        del missing["line_item_number"]
        duplicates = self.root / "duplicate-json-key.json"
        duplicates.write_bytes(b'{"item_budget_php":"' + PRIVATE.encode() + b'","item_budget_php":"hidden",'
                               + json.dumps(valid).encode("ascii")[1:])
        bad = [paths[2], duplicates, missing, self.doc(line="01"), self.doc(selection_key=CASE+"|2"),
               self.doc(line_item_number=1), self.doc(case_id="philgeps:award:88001"),
               self.doc(fields=FIELDS[:-1]), self.doc(fields=FIELDS[::-1]),
               self.doc(fields=[*FIELDS[:-1], "approved_budget_php"]), self.doc(field="item_budget_php"),
               self.doc(raw_item_budget_php=PRIVATE), self.doc(source_record_number=2)]
        self.check_batch(self.stage, [(p, self.a, None, "error", None) for p in bad] +
                         [(p, self.a, valid, "matched", self.literal(self.a, 2)) for p in paths[:2]])
        bad_single = self.single(self.stage, paths[2], self.a)
        self.assertEqual((bad_single.returncode, bad_single.stdout, json.loads(bad_single.stderr)), (1, "", BAD))

    def test_invalid_modern_stage_withholds_even_earlier_valid_source_rows(self):
        stage = shutil.copytree(self.stage, self.root / "broken")
        archive = stage / "official" / OBSERVATIONS_FILE
        with archive.open("ab") as f:
            f.write(('{"bad":"' + PRIVATE + '","bad":0}\n').encode("ascii"))
        doc = self.doc()
        run = self.single(stage, self.save("corrupt-stage.json", doc), self.a)
        self.assertEqual((run.returncode, run.stdout, json.loads(run.stderr)), (1, "", BAD))
        self.check_batch(stage, [(doc, self.a, doc, "error", None)])


if __name__ == "__main__":
    unittest.main()
