"""Replay exact numbered Tender budget rows against independent synthetic originals."""
import csv
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from shutil import copytree
import unittest
from unittest.mock import patch

import test_refresh_official as fx
from source_observations import OBSERVATIONS_FILE, sha256
from source_row_verifier import verify_source_row
from test_source_row_verifier import fingerprints
from test_tender_line_item_budget_audit import FIELDS, line
from tools.audit_tender_line_item_budgets import report
from tools.verify_source_row import main as verify_cli


BUDGET = "tender_line_item_budget_audit"
QUANTITY = "tender_line_item_quantity_audit"
CASE = "philgeps:tender:826"
Q4, Q1, Q2, Q3 = "2026Q4", "2027Q1", "2027Q2", "2027Q3"


def locator(src, n=2, item="1", *, case=CASE, release=Q4):
    return {
        "schema_version": 1, "source_system": "philgeps_quarterly", "audit": BUDGET,
        "case_id": case, "selection_key": case + "|" + item, "line_item_number": item,
        "source_release": release, "source_sha256": sha256(src),
        "source_record_number": str(n), "fields": list(FIELDS),
    }


def original_cells(src, n):
    with src.open(encoding="utf-8-sig", newline="") as fh:
        row = list(csv.DictReader(fh))[n - 1]
    return {key: row[heading] for key, heading in FIELDS.items()}


class TenderLineItemBudgetLocatorVerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        factory = cls.fx = fx.RefreshSnapshotTests()
        factory.setUp()
        cls.addClassCleanup(factory.doCleanups)
        cls.root, cls.base = factory.root, factory.fixture_base()
        # Physical line 3 ends the first logical row. Among the second, third
        # and fourth logical rows, two have equal normalized budget but distinct
        # original spellings; the next line is a quantity-only comparison.
        cls.a = factory.source("budget-A.csv",
            line("826", "999", **{"Notice Title": 'Not our buyer:\r\nvalve "Z"',
                                  "Procuring Entity (PE)": "OTHER BUYER"}),
            line(" 000826 ", " \t\u20b1 6,000.00 ", qty=" 01.5000 "),
            line("826", "006000", qty="1.50"),
            line("826", "700", number="2", qty="5"),
            line("826", "4,000.00", number="3", qty="11"),
            line("927", "18", **{"Award Reference No.": "826", "Award Date": "21/10/2026",
                 "Notice to Proceed Date": "19/10/2026", "Awardee Organization Name": "UNRELATED-SUPPLIER"}),
            line("827", "908.99"))
        cls.b = factory.source("budget-B.csv",
            line("826", "6000.01"), line("826", "0700.00", number="2", qty="6"),
            line("826", "3999.99", number="3", qty="011.00"), line("827", "909"))
        cls.one, _ = factory.stage(cls.base, cls.a, "budget-first", Q4)
        cls.two, _ = factory.stage(cls.one, cls.b, "budget-second", Q4)
        cls.alias, _ = factory.stage(cls.two, cls.a, "budget-alias", Q1)

    def result(self, stage, src, loc, status, cells=None):
        expected = {"schema_version": 1, "status": status}
        if cells is not None:
            expected["cells"] = cells
        response = verify_source_row(stage, src, loc)
        self.assertEqual(response, expected)
        if cells is not None:
            self.assertEqual(list(response["cells"]), list(cells))

    def test_logical_row_and_release_bound_to_all_nine_original_cells(self):
        renamed = self.root / "same-original-renamed.tsv"
        renamed.write_bytes(self.a.read_bytes())
        with self.a.open(encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            self.assertEqual([(next(reader)["Bid Reference No."], reader.line_num) for _ in range(3)],
                             [("826", 3), (" 000826 ", 4), ("826", 5)])
        before = fingerprints(self.root)
        for src, release, sequence in ((self.a, Q4, ((2,"1"),(3,"1"),(5,"3"))),
                                       (renamed, Q1, ((3,"1"),(5,"3"),(2,"1"))),
                                       (self.b, Q4, ((3,"3"),(1,"1")))):
            for n, number in sequence:
                with self.subTest(release=release, n=n, item=number):
                    loc = dict(locator(src, n, number, release=release), dashboard_snapshot_id="f0"*32)
                    self.result(self.alias, src, loc, "matched", original_cells(src, n))
        self.assertEqual(original_cells(self.a, 2)["item_budget_php"], " \t\u20b1 6,000.00 ")
        self.assertEqual(original_cells(self.a, 2)["item_name"], 'Gauge, type "P" &amp; blue')
        self.assertEqual(original_cells(self.a, 2)["solicitation_number"], "")
        self.assertEqual(fingerprints(self.root), before)

    def test_quantity_sibling_other_type_and_nonmember_rows_cannot_supply_budget(self):
        loc = locator(self.a)
        self.result(self.base, self.a, loc, "unavailable")
        self.result(self.one, self.a, loc, "mismatch")
        self.result(self.two, self.a, dict(loc, source_release=Q1), "mismatch")
        self.result(self.alias, self.b, loc, "mismatch")
        for n, number, case in ((1,"1",CASE),(2,"3",CASE),(5,"1",CASE),(4,"2",CASE),
                                (6,"1",CASE),(7,"1",CASE),(22,"1",CASE),
                                (2,"1","philgeps:tender:827")):
            with self.subTest(n=n, item=number, case=case):
                self.result(self.alias, self.a, locator(self.a, n, number, case=case), "mismatch")
        # Conversely, this is a genuine quantity lead, not an arbitrary
        # permitted projection of a budget row. Agreement on its line ID alone
        # must never give it the nine-field budget verifier's result.
        sibling = locator(self.a, 4, "2")
        sibling.update(audit=QUANTITY, fields=list(FIELDS)[:-1])
        expected = original_cells(self.a, 4)
        del expected["item_budget_php"]
        self.result(self.alias, self.a, sibling, "matched", expected)
        self.result(self.alias, self.a, {**loc, "audit": QUANTITY, "fields": list(FIELDS)[:-1]}, "mismatch")
        self.result(self.alias, self.a, locator(self.a, 7, case="philgeps:tender:827"), "matched",
                    original_cells(self.a, 7))
        typed = "philgeps:award:826"
        with self.assertRaises(ValueError):
            verify_source_row(self.alias, self.a, {**loc, "case_id": typed, "selection_key": typed+"|1"})

    def test_current_stage_quantity_or_header_veto_withholds_earlier_budget(self):
        later = self.fx.source("different-required-quantity.csv", line("826","6000",qty="1.5000000000000001"))
        stale, _ = self.fx.stage(self.alias, later, "budget-stale", Q2)
        self.result(stale, self.a, {**locator(self.a), "dashboard_snapshot_id":"ab"*32}, "mismatch")
        self.result(stale, self.a, locator(self.a, 5, "3"), "matched", original_cells(self.a,5))
        extra = "Alternate printed budget/line"
        unknown = fx.csv_file(self.root/"unmapped.csv", [*fx.COLUMNS, extra],
                              [{**fx.source_fields("826"), extra: "1"}])
        broken, _ = self.fx.stage(self.alias, unknown, "unknown-context", Q3)
        for n, number in ((2,"1"),(5,"3")):
            self.result(broken, self.a, locator(self.a,n,number), "mismatch")
        self.result(broken, self.a, locator(self.a,7,case="philgeps:tender:827"), "matched", original_cells(self.a,7))

    def test_schema_whitelists_only_ordered_cells_and_exact_typed_line_metadata(self):
        loc = locator(self.a)
        fields = list(FIELDS)
        cases = [{"fields":fields[::-1]}, {"fields":fields[:-1]}, {"fields":fields[:-1]+["approved_budget_php"]},
                 {"fields":fields+["contract_amount_php"]}, {"fields":fields[:2]*2+fields[4:]},
                 {"raw_item_budget_php":"6000"}, {"field":"item_budget_php"}, {"candidate_case_id":CASE},
                 {"source_path":"not-source-evidence"}, {"selection_key":CASE},
                 {"selection_key":CASE+"|1|2"}, {"selection_key":CASE+"|3"}, {"dashboard_snapshot_id":"AB"*32},
                 {"source_sha256":"GG"*32}, {"source_record_number":"02"}, {"schema_version":True}]
        for invalid in ("", "0", "01", "+1", " 1", "1\n", "\uff11", 1, None):
            cases.append({"line_item_number":invalid, "selection_key":CASE+"|"+str(invalid)})
        for case in ("philgeps:award:826","philgeps:tender:0826",CASE+"\n"):
            cases.append({"case_id":case, "selection_key":case+"|1"})
        for entry in [{**loc,**e} for e in cases] + [{k:v for k,v in loc.items() if k!=drop} for drop in loc]:
            with self.subTest(keys=list(entry), case=entry.get("selection_key")), self.assertRaises(ValueError):
                verify_source_row(self.two, self.a, entry)

    def test_wrong_original_and_metadata_are_not_exact_citations(self):
        loc = locator(self.a)
        impostor = self.root / "same-byte-count.csv"
        impostor.write_bytes(self.a.read_bytes().replace(b"UNRELATED-SUPPLIER", b"DIFFERENT-SUPPLIER"))
        self.assertEqual(impostor.stat().st_size, self.a.stat().st_size)
        self.assertNotEqual(sha256(impostor), sha256(self.a))
        self.result(self.two, impostor, loc, "mismatch")
        self.result(self.two, self.root/"absent.csv", loc, "unavailable")
        stage = copytree(self.two, self.root/"changed-byte-count")
        manifest = stage/"official"/"provenance.json"
        doc = fx.json_file(manifest)
        edition, = [e for e in doc["files"] if e["source_sha256"] == sha256(self.a)]
        edition["source_bytes"] += 1
        manifest.write_text(json.dumps(doc), encoding="utf-8")
        self.result(stage, self.a, loc, "mismatch")

    def test_stage_only_matching_amount_spelling_does_not_verify_any_original_field(self):
        # After each independent tamper the stage still produces this lead. It
        # must nevertheless fail literal original-row replay for the changed cell.
        stage = copytree(self.two, self.root/"corrupted-literal")
        path = stage/"official"/OBSERVATIONS_FILE
        pristine = path.read_bytes()
        replacements = ("00826","8","Edited title","Goods ","RFQ-2",'Gauge type P',"pcs","1.500","6000.00")
        for field, new in zip(FIELDS, replacements, strict=True):
            rows = [json.loads(x) for x in pristine.splitlines()]
            for event in rows:
                if event["case_ids"].get("tender")==CASE and event["values"]["line_item_number"]=="1":
                    if field!="item_budget_php" or event["source_sha256"]==sha256(self.a):
                        event["values"][field]=new
            path.write_text("".join(json.dumps(x)+"\n" for x in rows), encoding="utf-8")
            number = new if field=="line_item_number" else "1"
            self.assertIn((CASE,number),[(l["case_id"], l["line_item_number"]) for l in report(stage)["leads"]])
            with self.subTest(field=field):
                self.result(stage, self.a, locator(self.a,2,number), "mismatch")

    def test_header_proof_and_pinned_context_guard(self):
        # Spoofing the stage's heading count makes the lead appear eligible,
        # but cannot attest the actual original's extra column.
        alt = "Other budget code"
        src = fx.csv_file(self.root/"extra-budget-heading.csv", [*fx.COLUMNS,alt],
                          [{**line("826","6000.01"), alt:"ignored"}])
        stage, _ = self.fx.stage(self.two, src, "extra-budget-heading", Q3)
        loc = locator(src,1,release=Q3)
        self.result(stage,src,loc,"mismatch")
        path=stage/"official"/"provenance.json"
        doc=fx.json_file(path)
        edition, = [e for e in doc["files"] if e["source_sha256"]==sha256(src)]
        edition["raw_field_count"] -= 1
        path.write_text(json.dumps(doc), encoding="utf-8")
        self.assertIn((CASE,"1"),[(l["case_id"],l["line_item_number"]) for l in report(stage)["leads"]])
        self.result(stage,src,loc,"mismatch")
        with patch("source_row_verifier.unicodedata.unidata_version","16.0.0"), self.assertRaisesRegex(ValueError,"Unicode"):
            verify_source_row(self.alias,self.a,locator(self.a))

    def test_giant_line_and_budget_strings_are_not_numeric_row_indexes(self):
        number, whole, qty = "8"*4351, "9"*4351, "7"*4351
        a=self.fx.source("huge-A.csv",line("915",whole+".99",number,qty="0"+qty+".0"))
        b=self.fx.source("huge-B.csv",line("915","1"+"0"*4351,number,qty=qty))
        first,_=self.fx.stage(self.base,a,"huge-first",Q4)
        second,_=self.fx.stage(first,b,"huge-second",Q4)
        for src in (a,b):
            loc=locator(src,1,number,case="philgeps:tender:915")
            self.result(second,src,loc,"matched",original_cells(src,1))
            self.result(second,src,{**loc,"source_record_number":number},"mismatch")

    def test_explicit_locator_file_limit_is_in_bytes_not_raw_cell_size(self):
        loc=locator(self.a)
        payload=json.dumps(loc,ensure_ascii=True).encode("ascii")
        args=["--stage-dir",str(self.two),"--source-file",str(self.a),"--locator-file"]
        path=self.root/"budget-locator.json"
        for size in (16383,16384,16385):
            path.write_bytes(payload+b" "*(size-len(payload)))
            out,err=StringIO(),StringIO()
            with redirect_stdout(out),redirect_stderr(err):
                status=verify_cli([*args,str(path)])
            if size<=16384:
                self.assertEqual((status,err.getvalue()),(0,""))
                self.assertEqual(json.loads(out.getvalue())["cells"],original_cells(self.a,2))
            else:
                self.assertEqual((status,out.getvalue()),(1,""))
                self.assertEqual(json.loads(err.getvalue()),{"status":"error","error":"invalid_or_incomplete_input"})
