"""Exact, source-only item budgets on comparable numbered Tender lines."""
import copy
import csv
from pathlib import Path
import unittest

import test_refresh_official as fx
from source_observations import sha256
from test_tender_line_item_quantity_audit import stage_inputs
from tender_line_item_budget_audit import audit_tender_line_item_budgets as audit


TITLE = '  Pumping station &amp; control  '
NAME = 'Gauge, type "P" &amp; blue'
FIELDS = {
    "bid_reference": "Bid Reference No.", "line_item_number": "Line Item No",
    "notice_title": "Notice Title", "classification": "Classification",
    "solicitation_number": "Solicitation No.", "item_name": "Item Name",
    "unit_of_measure": "UOM", "quantity": "Quantity", "item_budget_php": "Item Budget",
}


def line(ref, amount, number="1", qty="1.50", **kwargs):
    return fx.source_fields(ref, **{
        "Notice Title": TITLE, "Classification": "Goods", "Solicitation No.": "",
        "Line Item No": number, "Item Name": NAME, "UOM": "piece",
        "Quantity": qty, "Item Budget": amount, **kwargs,
    })


def pairs(report):
    return {(row["case_id"], row["line_item_number"]): row for row in report["leads"]}


def key(ref, number="1"):
    return f"philgeps:tender:{ref}", number


def hashes(root):
    return {p.relative_to(root): sha256(p) for p in Path(root).rglob("*") if p.is_file()}


class TenderLineItemBudgetAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stage = fx.RefreshSnapshotTests()
        stage.setUp()
        cls.addClassCleanup(stage.doCleanups)
        cls.fx, cls.base = stage, stage.fixture_base()
        cls.a = stage.source("budgets-a.csv",
            line("1951", "999999", **{"Procuring Entity (PE)": "OTHER BUYER",
                                     "Notice Title": "foreign\r\nlogical row"}),
            line(" 001951 ", " \t₱ 1,000.00", qty=" 01.500 "),
            line("1951", "01000.0", qty="1.50"),
            line("1951", "100.00", number="2", qty="2", **{"Item Name": "Gauge fittings"}),
            line("1952", "₱8", **{"Approved Budget of the Contract": "100.00",
                                 "Award Reference No.": "1960", "Contract Amount": "90.00"}),
            line("1999", "470.00", **{"Award Reference No.": "1951", "Award Title": "NOT-LINE-SCOPE"}))
        cls.b = stage.source("budgets-b.csv",
            line("1951", "1,000.01", qty="1.5"),
            line("1951", "99.99", number="2", qty="02.000", **{"Item Name": "Gauge fittings"}),
            line("1952", "0008.00", **{"Approved Budget of the Contract": "400.00",
                                     "Award Reference No.": "1960", "Contract Amount": "390.00"}))
        cls.first, _ = stage.stage(cls.base, cls.a, "item-budget-A", "2026Q4")
        cls.two, _ = stage.stage(cls.first, cls.b, "item-budget-AB", "2026Q4")
        cls.alias, _ = stage.stage(cls.two, cls.a, "item-budget-ABA", "2027Q1")

    def stage(self, base, slug, rows, fields=None):
        path = self.fx.root / (slug + ".csv")
        if fields is None:
            self.fx.source(path.name, *rows)
        else:
            fx.csv_file(path, fields, rows)
        return self.fx.stage(base, path, slug, "2027Q2")[0]

    def test_typed_line_pair_exact_amount_roles_and_all_nine_original_cells(self):
        before = hashes(self.alias)
        events, editions = stage_inputs(self.alias)
        inputs = copy.deepcopy((events, editions))
        report = audit(iter(events), editions)
        self.assertEqual((events, editions), inputs)
        self.assertEqual(report, audit(reversed(events), editions[::-1]))
        self.assertEqual(hashes(self.alias), before)
        self.assertEqual((report["schema_version"], report["status"]), (1, "assessed"))
        found = pairs(report)
        self.assertEqual(list(found), [key(1951), key(1951, "2")])
        self.assertEqual((len(report["leads"]), report["coverage"]["flagged_tenders"]), (2, 1))
        self.assertEqual(found[key(1951)]["values_centavos"], ["100000", "100001"])
        self.assertEqual(found[key(1951, "2")]["values_centavos"], ["9999", "10000"])
        self.assertEqual(report["coverage"]["assessed_line_item_pairs"], 3)
        self.assertEqual(report["coverage"]["unassessed_line_item_pairs"], 1)
        self.assertEqual(report["coverage"]["ambiguous_line_item_pairs"], 0)
        self.assertEqual(report["coverage"]["legacy_rows"], 1)
        # Hand-selected source logical records, not physical text line indexes.
        for number, a_records, b_records in (("1", (2, 3), (1,)), ("2", (4,), (2,))):
            row = found[key(1951, number)]
            self.assertEqual((row["status"], row["field"]), ("different_recorded_item_budgets", "item_budget_php"))
            expected = []
            for path, release, sequence in ((self.a, "2026Q4", a_records),
                                            (self.b, "2026Q4", b_records),
                                            (self.a, "2027Q1", a_records)):
                digest = sha256(path)
                stamp = next(e["observed_at"] for e in editions
                             if (e["release"], e["source_sha256"]) == (release, digest))
                with path.open(encoding="utf-8", newline="") as f:
                    original = list(csv.DictReader(f))
                for n in sequence:
                    expected.append({"source_release": release, "source_sha256": digest,
                        "source_record_number": str(n), "observed_at": stamp,
                        **{"raw_" + field: original[n - 1][header] for field, header in FIELDS.items()}})
            self.assertCountEqual(row["observations"], expected)
        self.assertNotIn("NOT-LINE-SCOPE", str(report))
        self.assertNotIn("philgeps:award:", str(report))

    def test_alias_only_is_unassessed_and_format_only_is_assessed_zero(self):
        alt, _ = self.fx.stage(self.first, self.a, "alias-only-budget", "2027Q3")
        for root in (self.first, alt):
            r = audit(*stage_inputs(root))
            self.assertEqual((r["status"], r["leads"], r["coverage"]["assessed_line_item_pairs"]),
                             ("unavailable", [], 0))
        a = self.stage(self.base, "fmt-a", [line("2011", "₱ 1,250.5", qty="001.5000")])
        b = self.stage(a, "fmt-b", [line("2011", "001250.50", qty="1.50")])
        doc = audit(*stage_inputs(b))
        self.assertEqual((doc["status"], doc["leads"], doc["coverage"]["assessed_line_item_pairs"]),
                         ("assessed", [], 1))

    def test_late_ineligible_amount_or_partial_row_blocks_previously_complete_pair(self):
        tokens = ("", "₱0.00", ".01", "1.", "+2", "-2", "1e4", "1,23.45", "12₱5.00", "0.005",
                  "１.００", "\u00a02.00", "2 000.00", "NaN", "00.000")
        refs = [str(2050 + i) for i in range(len(tokens))]
        a = self.stage(self.base, "token-a", [line(x, "1.00") for x in refs] + [line("2080", "", qty="10")])
        b = self.stage(a, "token-b", [line(x, "1.01") for x in refs] + [line("2080", "9.99", qty="")])
        self.assertEqual(set(pairs(audit(*stage_inputs(b)))), {key(x) for x in refs})
        c = self.stage(b, "token-c", [line(x, v) for x, v in zip(refs, tokens)] + [line("2080", "8", qty="10")])
        doc = audit(*stage_inputs(c))
        self.assertEqual((doc["status"], doc["leads"]), ("unavailable", []))
        counts = doc["coverage"]
        self.assertEqual((counts["bound_line_item_pairs"], counts["unassessed_line_item_pairs"]),
                         (len(refs) + 1, len(refs) + 1))

    def test_competing_quantity_context_or_within_file_value_is_not_an_eligible_subgroup(self):
        changed = ({"Quantity": "1.5000000000000000000001"}, {"UOM": "Piece"}, {"UOM": "kg"},
                   {"Item Name": NAME + " v2"}, {"Notice Title": TITLE.strip()}, {"Classification": "Services"},
                   {"Solicitation No.": "X-9"})
        refs = [str(2100 + i) for i in range(len(changed))]
        a = self.stage(self.base, "compete-a", [line(x, "1.99") for x in [*refs, "2111", "2112", "2113"]])
        b = self.stage(a, "compete-b", [line(x, "2.00") for x in [*refs, "2111", "2112", "2113"]])
        c = self.stage(b, "compete-c", [line(x, "2.00", **edits) for x, edits in zip(refs, changed)] + [
            line("2111", "1.99"), line("2111", "2.00"), line("2112", "1.99", **{"UOM": "package"}),
            line("2113", "2.00", qty="1e0"),
        ])
        doc = audit(*stage_inputs(c))
        self.assertEqual(doc["leads"], [])
        self.assertEqual((doc["coverage"]["ambiguous_line_item_pairs"], doc["coverage"]["unassessed_line_item_pairs"]),
                         (len(refs) + 1, 2))
        self.assertEqual(doc["coverage"]["assessed_line_item_pairs"], 0)

    def test_unmapped_and_absent_headers_veto_the_correct_tender_or_line(self):
        unknown = "Supplemental Item No."
        # Even an apparently empty mapped bundle may hide a second item.
        unknown_stage = self.stage(self.two, "unknown-layout",
            [{**fx.source_fields("1951"), unknown: "9"}], fields=[*fx.COLUMNS, unknown])
        ru = audit(*stage_inputs(unknown_stage))
        self.assertEqual((ru["leads"], ru["coverage"]["assessed_line_item_pairs"]), ([], 1))
        self.assertEqual((ru["coverage"]["header_unattested_tenders"], ru["coverage"]["header_unattested_rows"]),
                         (1, 1))
        missing = line("1951", "1000.01")
        del missing["Solicitation No."]
        absent = self.stage(self.two, "absent-sol", [missing], fields=[h for h in fx.COLUMNS if h != "Solicitation No."])
        self.assertEqual(set(pairs(audit(*stage_inputs(absent)))), {key(1951, "2")})
        attested = self.stage(self.two, "absent-calendar", [line("1951", "1000.01")],
                              fields=[h for h in fx.COLUMNS if h != "Calendar Type"])
        self.assertEqual(set(pairs(audit(*stage_inputs(attested)))), {key(1951), key(1951, "2")})

    def test_budget_only_or_noncanonical_line_vetoes_tender_but_true_blank_does_not(self):
        refs = ("2200", "2201", "2202", "2203")
        a = self.stage(self.base, "binder-a", [line(x, "99") for x in refs])
        b = self.stage(a, "binder-b", [line(x, "99.01") for x in refs])
        c = self.stage(b, "binder-c", [fx.source_fields("2200", **{"Item Budget": "50"}),
            line("2201", "55", number="01"), line("2202", "60", number="1 "), fx.source_fields("2203")])
        doc = audit(*stage_inputs(c))
        self.assertEqual(set(pairs(doc)), {key("2203")})
        self.assertEqual(tuple(doc["coverage"][k] for k in ("empty_line_rows", "unresolved_line_rows",
                         "unresolved_tenders", "assessed_line_item_pairs", "unassessed_line_item_pairs")),
                         (1, 3, 3, 1, 3))

    def test_exact_large_source_amounts_quantities_and_numbered_item(self):
        # No large-number conversion or display rounding in this diagnostic.
        # Keep the normal importer's typed Tender ID ordinary; line ID, amount,
        # and quantity are original strings longer than Python's default int cap.
        number = "7" * 4351
        whole = "9" * 4351
        qty = "8" * 4351
        a = self.stage(self.base, "large-a", [line("2250", whole + ".99", number=number, qty="00" + qty + ".0")])
        b = self.stage(a, "large-b", [line("2250", "1" + "0" * 4351, number=number, qty=qty)])
        lead, = audit(*stage_inputs(b))["leads"]
        self.assertEqual((lead["case_id"], lead["line_item_number"]), key("2250", number))
        self.assertEqual(lead["values_centavos"], [whole + "99", "1" + "0" * 4353])
        self.assertCountEqual([o["raw_quantity"] for o in lead["observations"]], ["00" + qty + ".0", qty])

    def test_malformed_stage_identity_alias_or_observation_never_returns_empty_assessment(self):
        rows, eds = stage_inputs(self.alias)
        i = next(i for i, row in enumerate(rows) if row["source_release"] == "2027Q1"
                 and row["source_record_number"] == "2")
        bad = [
            (("values", "item_budget_php"), "1000.00"), (("values", "item_name"), "other"),
            (("values", "quantity"), "2"), (("values", "bid_reference"), "1999"),
            (("values", "item_budget_php"), None), (("case_ids", "tender"), "philgeps:award:1951"),
            (("publication_dates", "published_date"), None), (("source_record_number",), "02"),
            (("source_sha256",), "f" * 64),
        ]
        for path, value in bad:
            with self.subTest(path=path, value=value):
                altered = copy.deepcopy(rows)
                entry = altered[i][path[0]] if len(path) == 2 else altered[i]
                entry[path[-1]] = value
                with self.assertRaises(ValueError):
                    audit(altered, eds)
        for incomplete in (rows[:i] + rows[i+1:], rows + [rows[i]]):
            with self.assertRaises(ValueError):
                audit(incomplete, eds)
