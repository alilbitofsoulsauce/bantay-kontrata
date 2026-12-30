"""Source-only regression cases for item budget versus notice ABC on one Tender row."""
import copy
import csv
import unittest

import test_refresh_official as fx
from source_observations import sha256
from test_tender_line_item_quantity_audit import stage_inputs
from tender_line_item_notice_budget_audit import audit_tender_line_item_notice_budgets as audit


ABC = "Approved Budget of the Contract"
FIELDS = {
    "bid_reference": "Bid Reference No.", "line_item_number": "Line Item No",
    "notice_title": "Notice Title", "classification": "Classification",
    "solicitation_number": "Solicitation No.", "item_name": "Item Name",
    "unit_of_measure": "UOM", "quantity": "Quantity", "item_budget_php": "Item Budget",
    "approved_budget_php": ABC,
}


def line(ref, item="1000.01", abc="1000", number="1", **extra):
    return fx.source_fields(ref, **{
        "Notice Title": ' Test pumps &amp; gauges ', "Classification": "Goods",
        "Solicitation No.": "TMP-01", "Line Item No": number, "Item Name": 'Gauge, "Blue"',
        "UOM": "piece", "Quantity": "10", "Item Budget": item, ABC: abc, **extra,
    })


def keys(report):
    return [(r["case_id"], r["line_item_number"]) for r in report["leads"]]


def hashes(root):
    return {p.relative_to(root): sha256(p) for p in root.rglob("*") if p.is_file()}


class TenderLineItemNoticeBudgetAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = fx.RefreshSnapshotTests()
        cls.fx.setUp()
        cls.addClassCleanup(cls.fx.doCleanups)
        cls.base = cls.fx.fixture_base()
        # First physical row spans two lines and belongs to another buyer.
        # Neither Award 801 nor its amount is part of Tender 801's budget comparison.
        cls.a = cls.fx.source("source-A.csv",
            line("801", "99999", **{"Procuring Entity (PE)": "OTHER BUYER", "Item Name": "not\r\nours"}),
            line(" 000801 ", " \t₱ 1,000.01", "₱1,000.00"),
            line("801", "01000.01", "1000.0", **{"Quantity": "010.0"}),
            line("801", "700", "1,000.00", number="2"),
            line("802", "5.50", "05.5"), line("803", "7", "8"),
            line("999", "10", "11", **{"Award Reference No.": "801",
                 "Contract Amount": "999999999", "Awardee Organization Name": "PRIVATE-AWARD-NOTE"}))
        cls.b = cls.fx.source("source-B.csv", line("801", "900", "1000"))
        cls.first, _ = cls.fx.stage(cls.base, cls.a, "first", "2026Q4")
        cls.later, _ = cls.fx.stage(cls.first, cls.b, "two", "2027Q1")
        cls.alias, _ = cls.fx.stage(cls.later, cls.a, "three", "2027Q2")

    def stage(self, slug, rows, fields=None, base=None):
        path = self.fx.root / (slug + ".csv")
        fx.csv_file(path, fx.COLUMNS if fields is None else fields, rows)
        return self.fx.stage(self.base if base is None else base, path, slug, "2027Q3")[0]

    def test_single_source_one_cent_exact_roles_and_raw_logical_row_citations(self):
        rows, editions = stage_inputs(self.first)
        doc = audit(rows, editions)
        self.assertEqual((doc["schema_version"], doc["status"]), (1, "assessed"))
        self.assertEqual(keys(doc), [("philgeps:tender:801", "1")])
        lead, = doc["leads"]
        self.assertEqual(lead["status"], "recorded_item_budget_above_notice_abc")
        digest = sha256(self.a)
        stamp, = [e["observed_at"] for e in editions if e["source_sha256"] == digest]
        with self.a.open(encoding="utf-8", newline="") as f:
            original = list(csv.DictReader(f))
        self.assertCountEqual(lead["observations"], [
            {"source_release": "2026Q4", "source_sha256": digest, "source_record_number": str(n),
             "observed_at": stamp, "item_budget_centavos": "100001", "approved_budget_centavos": "100000",
             **{"raw_" + field: original[n - 1][col] for field, col in FIELDS.items()}}
            for n in (2, 3)])
        c = doc["coverage"]
        self.assertEqual((c["legacy_rows"], c["assessed_line_item_files"], c["flagged_line_item_files"],
                          c["flagged_line_item_pairs"], c["flagged_tenders"]), (1, 5, 1, 1, 1))
        self.assertNotIn("PRIVATE-AWARD-NOTE", str(doc))
        self.assertNotIn("philgeps:award:", str(doc))

    def test_later_below_abc_is_not_an_erasure_and_alias_is_not_an_extra_observation_file(self):
        before = hashes(self.alias)
        rows, editions = stage_inputs(self.alias)
        copied = copy.deepcopy((rows, editions))
        doc = audit(iter(rows), editions)
        self.assertEqual(doc, audit(reversed(rows), editions[::-1]))
        self.assertEqual((rows, editions), copied)
        self.assertEqual(hashes(self.alias), before)
        old = audit(*stage_inputs(self.later))
        for report in (old, doc):
            self.assertEqual(keys(report), [("philgeps:tender:801", "1")])
            c = report["coverage"]
            self.assertEqual((c["bound_line_item_files"], c["assessed_line_item_files"], c["flagged_line_item_files"],
                              c["bound_line_item_pairs"], c["flagged_line_item_pairs"]), (6, 6, 1, 5, 1))
        a_digest = sha256(self.a)
        self.assertCountEqual([(o["source_release"], o["source_sha256"], o["source_record_number"])
                               for o in doc["leads"][0]["observations"]],
                              [(release, a_digest, n) for release in ("2026Q4", "2027Q2") for n in ("2", "3")])
        self.assertEqual(len(old["leads"][0]["observations"]), 2)

    def test_disjoint_partial_rows_never_merge_or_fall_back_to_award_amount(self):
        # Different rows of one digest and of different digests supply complementary values.
        a = self.stage("split-a", [line("901", "", "10"), line("901", "11", ""),
            line("902", "", "10", **{"Award Reference No.": "903", "Contract Amount": "100"}),
            line("903", "11", ""), line("904", "6", "10"), line("904", "6", "10", number="2")])
        b = self.stage("split-b", [line("903", "", "10"), line("902", "11", "")], base=a)
        doc = audit(*stage_inputs(b))
        c = doc["coverage"]
        self.assertEqual((doc["status"], doc["leads"], c["assessed_line_item_files"],
                          c["unassessed_line_item_files"], c["ambiguous_line_item_files"]),
                         ("assessed", [], 2, 5, 0))
        # The sum of the two six-peso lines exceeds the ten-peso ABC; neither line does.
        self.assertEqual(c["flagged_tenders"], 0)

    def test_ordinary_positive_centavo_grammar_for_both_roles(self):
        tokens = ("", "0", "000.00", "12₱5.00", "1,25.00", "1.001", "1e3", "-1", "+1",
                  "１００", "\u00a011", ".10", "1.", "NaN")
        synthetic = []
        for i, tok in enumerate(tokens):
            synthetic.extend([line(str(2000 + i), tok, "0.01"), line(str(3000 + i), "9999", tok)])
        doc = audit(*stage_inputs(self.stage("tokens", synthetic)))
        c = doc["coverage"]
        self.assertEqual((doc["status"], doc["leads"], c["bound_line_item_files"],
                          c["unassessed_line_item_files"]), ("unavailable", [], len(synthetic), len(synthetic)))

    def test_same_digest_conflicts_veto_the_affected_scope_not_the_next_file(self):
        # Valid positive ABC conflict across two different line numbers blocks BOTH.
        changes = ({"Item Budget": "99"}, {"Quantity": "11"}, {"Item Name": "Different gauge"},
                   {"Solicitation No.": "TMP-02"}, {"UOM": "kg"})
        changed = []
        for i, edit in enumerate(changes):
            changed.extend((line(str(4200+i)), line(str(4200+i), **edit)))
        a = self.stage("conflict-a", [*changed, line("4300"), line("4300", abc="900", number="2"),
            line("4301"), fx.source_fields("4301", **{ABC: ""}), line("4302")])
        doc = audit(*stage_inputs(a))
        c = doc["coverage"]
        self.assertEqual(keys(doc), [("philgeps:tender:4302", "1")])
        self.assertEqual((c["ambiguous_line_item_files"], c["unassessed_line_item_files"],
                          c["assessed_line_item_files"]), (len(changes)+2, 1, 1))
        b = self.stage("conflict-b", [line("4300")], base=a)
        doc = audit(*stage_inputs(b))
        self.assertEqual(set(keys(doc)), {("philgeps:tender:4302", "1"), ("philgeps:tender:4300", "1")})
        self.assertEqual(doc["coverage"]["ambiguous_line_item_files"], len(changes)+2)

    def test_unattested_header_missing_solicitation_and_unresolved_binder(self):
        # Unknown heading may conceal a different line; neither it nor absent
        # solicitation can manufacture a positive. They cannot cancel prior independent bytes.
        x = "Undocumented Item Alias"
        a = self.stage("unknown", [{**line("801"), x: "2"}], [*fx.COLUMNS, x], base=self.first)
        missing = line("801")
        del missing["Solicitation No."]
        b = self.stage("unattested-sol", [missing], [h for h in fx.COLUMNS if h != "Solicitation No."], base=a)
        doc = audit(*stage_inputs(b))
        self.assertEqual(keys(doc), [("philgeps:tender:801", "1")])
        c = doc["coverage"]
        self.assertEqual((c["header_unattested_rows"], c["unassessed_line_item_files"],
                          c["flagged_line_item_files"]), (2, 2, 1))
        numbers = ("01", "1 ", "０１", "0", "+1", "", "1.0")
        rs = []
        for i, n in enumerate(numbers):
            rs.extend([line(str(5000+i)), line(str(5000+i), number=n)])
        rs.extend([line("5050"), line("5051", **{"UOM": "box"}), line("bad"), line("5052", **{"Quantity": "0"})])
        doc = audit(*stage_inputs(self.stage("binders", rs)))
        self.assertEqual(keys(doc), [("philgeps:tender:5050", "1")])
        c = doc["coverage"]
        self.assertEqual((c["unusable_tender_rows"], c["unresolved_line_rows"], c["unassessed_line_item_files"]),
                         (1, len(numbers), len(numbers)+2))

    def test_4351_digit_exact_cents_and_strict_greater_than_not_display_rounding(self):
        digits = "9" * 4351
        higher = "1" + "0" * 4351
        row_id = "7" * 4351
        base = self.stage("huge", [line("5800", higher, digits + ".99", row_id),
            line("5801", digits+".98", digits+".99"), line("5802", digits, digits+".00")])
        doc = audit(*stage_inputs(base))
        self.assertEqual(keys(doc), [("philgeps:tender:5800", row_id)])
        obs, = doc["leads"][0]["observations"]
        self.assertEqual((obs["item_budget_centavos"], obs["approved_budget_centavos"]),
                         (higher+"00", digits+"99"))

    def test_inconsistent_snapshot_or_relabelled_bytes_raise_not_a_zero(self):
        rows, editions = stage_inputs(self.alias)
        i = next(i for i,row in enumerate(rows) if row["source_release"] == "2027Q2" and row["source_record_number"] == "2")
        cases = [(("source_record_number",), "02"), (("source_sha256",), "f"*64),
                 (("case_ids", "tender"), "philgeps:award:801"),
                 (("values", "approved_budget_php"), "1000"), (("values", "item_budget_php"), None),
                 (("values", "quantity"), "10.0"), (("publication_dates", "published_date"), None)]
        for path, v in cases:
            with self.subTest(path=path):
                bad = copy.deepcopy(rows)
                target = bad[i] if len(path) == 1 else bad[i][path[0]]
                target[path[-1]] = v
                with self.assertRaises(ValueError):
                    audit(bad, editions)
        for bad in (rows + [rows[i]], rows[:i] + rows[i+1:]):
            with self.assertRaises(ValueError):
                audit(bad, editions)
