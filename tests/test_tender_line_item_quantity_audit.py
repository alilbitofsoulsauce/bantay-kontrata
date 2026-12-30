"""Recorded Tender quantities are compared per literal line number, never per Award or lot."""
import copy
import json
import unittest

import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from tender_line_item_quantity_audit import audit_tender_line_item_quantities as audit


TITLE = "Pumping equipment for test site"
NAME = 'Pump model P, 2-inch "Alpha"'
PRIVATE = "fictional awardee, not line-item evidence"


def item(ref, line="1", qty="10", **extra):
    return staging.source_fields(ref, **{
        "Notice Title": TITLE, "Classification": "Goods", "Solicitation No.": "",
        "Line Item No": line, "Item Name": NAME, "Quantity": qty, "UOM": "piece", **extra,
    })


def stage_inputs(stage):
    root = stage / "official"
    with (root / OBSERVATIONS_FILE).open(encoding="utf-8") as f:
        events = [json.loads(line) for line in f]
    return events, staging.json_file(root / "provenance.json")["files"]


def pairs(doc):
    return {(lead["case_id"], lead["line_item_number"]): lead for lead in doc["leads"]}


def tender(ref):
    return "philgeps:tender:" + str(ref)


class TenderLineItemQuantityAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.fx, cls.base = fx, fx.fixture_base()
        # The foreign buyer occupies logical row one (two physical lines). Award
        # 701 belongs to Tender 999 and must not become another Tender 701 row.
        cls.a = fx.source("quantity-a.csv",
            item("701", qty="99", **{"Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "two\r\nlines"}),
            item(" 000701 ", qty=" \t010.5000 "), item("701", qty="10.5"),
            item("701", "2", "001.00", **{"Item Name": "Cable"}),
            item("701", "3", "1.000000000000000000000000000000000001"),
            item("702", qty="010.0"),
            item("999", qty="12345", **{"Award Reference No.": "701", "Awardee Organization Name": PRIVATE}),
            item("bad", qty="151", **{"Award Reference No.": "702"}))
        cls.b = fx.source("quantity-b.csv",
            item("701", qty="2"), item("701", "2", "1", **{"Item Name": "Cable"}),
            item("701", "3", "1.000000000000000000000000000000000002"), item("702", qty="10"))
        cls.first, _ = fx.stage(cls.base, cls.a, "a", "2026Q4")
        cls.two, _ = fx.stage(cls.first, cls.b, "two", "2026Q4")
        cls.alias, _ = fx.stage(cls.two, cls.a, "alias", "2027Q1")

    def stage(self, base, slug, rows, *, fields=None):
        path = self.fx.root / (slug + ".csv")
        if fields is None:
            self.fx.source(path.name, *rows)
        else:
            staging.csv_file(path, fields, rows)
        return self.fx.stage(base, path, slug, "2027Q2")[0]

    def test_typed_line_scope_original_cells_logical_anchors_and_exact_numeric_order(self):
        rows, eds = stage_inputs(self.alias)
        before = copy.deepcopy((rows, eds))
        doc = audit(iter(rows), eds)
        self.assertEqual((rows, eds), before)
        self.assertEqual(doc, audit(reversed(rows), eds[::-1]))
        self.assertEqual((doc["status"], doc["schema_version"]), ("assessed", 1))
        leads = pairs(doc)
        self.assertEqual(set(leads), {(tender(701), "1"), (tender(701), "3")})
        self.assertEqual(len(doc["leads"]), 2)
        c = doc["coverage"]
        self.assertEqual((c["flagged_tenders"], c["flagged_line_item_pairs"], c["assessed_line_item_pairs"],
                          c["legacy_rows"], c["unusable_tender_rows"]), (1, 2, 4, 1, 2))
        self.assertEqual(c["source_rows"], c["decoded_rows"] + c["legacy_rows"])
        self.assertEqual(c["bound_line_item_pairs"], c["assessed_line_item_pairs"] + c["unassessed_line_item_pairs"]
                         + c["ambiguous_line_item_pairs"])
        lead = leads[tender(701), "1"]
        self.assertEqual((lead["field"], lead["status"], lead["quantities"]),
                         ("quantity", "different_recorded_quantities", ["2", "10.5"]))
        self.assertEqual(leads[tender(701), "3"]["quantities"], [
            "1.000000000000000000000000000000000001", "1.000000000000000000000000000000000002"])
        expected = []
        for path, rel, records in (
                (self.a, "2026Q4", (("2", " 000701 ", " \t010.5000 "), ("3", "701", "10.5"))),
                (self.b, "2026Q4", (("1", "701", "2"),)),
                (self.a, "2027Q1", (("2", " 000701 ", " \t010.5000 "), ("3", "701", "10.5")))):
            digest = sha256(path)
            stamp = next(e["observed_at"] for e in eds if (e["release"], e["source_sha256"]) == (rel, digest))
            for n, raw_ref, raw_qty in records:
                expected.append(dict(source_release=rel, source_sha256=digest, source_record_number=n,
                    observed_at=stamp, raw_bid_reference=raw_ref, raw_line_item_number="1",
                    raw_item_name=NAME, raw_quantity=raw_qty, raw_unit_of_measure="piece",
                    raw_notice_title=TITLE, raw_classification="Goods", raw_solicitation_number=""))
        self.assertCountEqual(lead["observations"], expected)
        for leak in (PRIVATE, "philgeps:award:701", "12345"):
            self.assertNotIn(leak, json.dumps(doc))

    def test_single_digest_and_relabelled_digest_are_not_an_assessment(self):
        replay, _ = self.fx.stage(self.first, self.a, "repeat-only", "2027Q3")
        for stage in (self.first, replay):
            doc = audit(*stage_inputs(stage))
            self.assertEqual((doc["status"], doc["leads"], doc["coverage"]["assessed_line_item_pairs"]),
                             ("unavailable", [], 0))
        a, b = (audit(*stage_inputs(stage)) for stage in (self.two, self.alias))
        self.assertEqual(set(pairs(a)), set(pairs(b)))
        self.assertEqual(len(pairs(a)[tender(701), "1"]["observations"]), 3)
        self.assertEqual(len(pairs(b)[tender(701), "1"]["observations"]), 5)

    def test_quantity_grammar_rejects_ambiguous_tokens_even_with_two_good_digests(self):
        # All cases have a matching pair in A and B. A third (invalid) row
        # must withhold the pair, not be dropped from consideration.
        values = ("", "0", "00.000", "+2", "-2", ".5", "2.", "1e2", "1,000",
                  "2 000", "２", "\u00a02\u00a0", "2\n", "5/2", "₱2", "NaN")
        refs = [str(800 + i) for i in range(len(values))]
        one = self.stage(self.base, "grammar-a", [item(r) for r in refs])
        two = self.stage(one, "grammar-b", [item(r, qty="20") for r in refs])
        self.assertEqual(len(audit(*stage_inputs(two))["leads"]), len(values))
        three = self.stage(two, "grammar-c", [item(r, qty=v) for r, v in zip(refs, values)])
        doc = audit(*stage_inputs(three))
        self.assertEqual((doc["status"], doc["leads"], doc["coverage"]["assessed_line_item_pairs"]),
                         ("unavailable", [], 0))

    def test_competing_contexts_do_not_partition_one_item_into_apparent_leads(self):
        changes = ({"Item Name": NAME + ", revised"}, {"UOM": "kg"}, {"Notice Title": TITLE + " annex"},
                   {"Classification": "Services"}, {"Solicitation No.": "PROC-2"},
                   {"UOM": ""}, {"Item Name": "n/a"}, {"Notice Title": ""}, {"Classification": ""})
        refs = [str(850 + i) for i in range(len(changes))]
        one = self.stage(self.base, "context-a", [item(r) for r in refs] + [item("899", "1", "1")])
        two = self.stage(one, "context-b", [item(r, qty="20") for r in refs] + [item("899", "1", "2")])
        # Same-digest disagreement (two quantities from the third file on 899);
        # we must not cherry-pick a row matching A even when B also exists.
        three = self.stage(two, "context-c", [item(r, **kw) for r, kw in zip(refs, changes)]
                           + [item("899", "1", "01"), item("899", "1", "3")])
        self.assertEqual(len(audit(*stage_inputs(two))["leads"]), len(refs) + 1)
        doc = audit(*stage_inputs(three))
        self.assertEqual((doc["status"], doc["leads"], doc["coverage"]["assessed_line_item_pairs"]),
                         ("unavailable", [], 0))
        self.assertGreaterEqual(doc["coverage"]["ambiguous_line_item_pairs"], 1)

    def test_noncanonical_item_binders_veto_their_tender_not_its_neighbour(self):
        lines = ("", "01", " 1", "1 ", "1.0", "０１", "-1", "1/2", "0", "+1")
        refs = [str(910 + i) for i in range(len(lines))]
        refs += ["950", "951"]
        one = self.stage(self.base, "binder-a", [item(r) for r in refs])
        two = self.stage(one, "binder-b", [item(r, qty="22") for r in refs])
        noise = [item(r, malformed, "33") for r, malformed in zip(refs, lines)]
        # Qty-less, name-less, unit-less and unnumbered rows can still carry
        # line-item budget. Only the genuinely blank item block is harmless.
        noise += [staging.source_fields("950", **{"Item Budget": "12.00"}), staging.source_fields("951")]
        mixed = self.stage(two, "binder-c", noise)
        doc = audit(*stage_inputs(mixed))
        self.assertEqual(set(pairs(doc)), {(tender(951), "1")})
        c = doc["coverage"]
        self.assertEqual((c["unresolved_tenders"], c["unresolved_line_rows"], c["empty_line_rows"]),
                         (len(lines) + 1, len(lines) + 1, 1))
        self.assertEqual(c["unassessed_line_item_pairs"], len(lines) + 1)
        self.assertEqual(c["assessed_line_item_pairs"], 1)

    def test_unsupported_units_and_split_row_cells_cannot_establish_comparability(self):
        unsupported = ["lot", "package", "set", "box", "unknown", "custom-pallet", "Kg"]
        refs = [str(970 + i) for i in range(len(unsupported))]
        first = [item(r, qty="1", **{"UOM": u}) for r, u in zip(refs, unsupported)]
        second = [item(r, qty="2", **{"UOM": u}) for r, u in zip(refs, unsupported)]
        # No single row supplies both a quantity and a unit in the first
        # edition. Do not coalesce a complete item from separate rows.
        first.extend((item("980", qty="3", **{"UOM": ""}), item("980", qty="")))
        second.append(item("980", qty="12"))
        first.append(item("982", qty="12", **{"UOM": "KG"}))
        second.append(item("982", qty="12.00", **{"UOM": "KG"}))
        # Precision above Python's default integer-string conversion limit is
        # still source text, not a rounded or unrepresentable float.
        hi = "9" * 4350
        first.append(item("981", qty=hi))
        second.append(item("981", qty="1" + "0" * 4350))
        a = self.stage(self.base, "units-a", first)
        b = self.stage(a, "units-b", second)
        doc = audit(*stage_inputs(b))
        self.assertEqual(set(pairs(doc)), {(tender(981), "1")})
        self.assertEqual(pairs(doc)[tender(981), "1"]["quantities"], [hi, "1" + "0" * 4350])
        self.assertEqual((doc["coverage"]["assessed_line_item_pairs"], doc["coverage"]["unassessed_line_item_pairs"]),
                         (2, len(unsupported) + 1))

    def test_header_coverage_distinguishes_recorded_blank_from_unknown_or_missing(self):
        a = [item("701", qty="3")]
        for i, add in enumerate(("Line Item Quantity", "Unrelated Operator Note")):
            fields = list(staging.COLUMNS)
            fields.insert(fields.index("Quantity") + i, add)
            mixed = self.stage(self.two, f"header-extra-{i}", [{**a[0], add: "4"}], fields=fields)
            doc = audit(*stage_inputs(mixed))
            self.assertEqual(doc["leads"], [])  # 702's stable pair is still assessed.
            self.assertEqual((doc["coverage"]["assessed_line_item_pairs"],
                              doc["coverage"]["header_unattested_tenders"]), (1, 1))
        # All canonical item cells are blank, but an unretained alternate
        # heading actually carries a line number. The apparently empty bundle
        # cannot establish which numbered item, if any, this row refers to.
        alternate = "Alternate Line Item No"
        occluded = self.stage(self.two, "header-hidden-item",
                              [{**staging.source_fields("701"), alternate: "3"}],
                              fields=[*staging.COLUMNS, alternate])
        doc = audit(*stage_inputs(occluded))
        self.assertEqual((doc["leads"], doc["coverage"]["assessed_line_item_pairs"]), ([], 1))
        fields = [h for h in staging.COLUMNS if h != "Solicitation No."]
        a[0].pop("Solicitation No.")
        absent = self.stage(self.two, "header-no-sol", a, fields=fields)
        doc = audit(*stage_inputs(absent))
        self.assertEqual(set(pairs(doc)), {(tender(701), "3")})
        self.assertEqual(doc["coverage"]["assessed_line_item_pairs"], 3)
        # Unrelated optional heading is absent, but the exact mapped header
        # inventory still matches. A genuine known-empty solicitation survives.
        fields = [h for h in staging.COLUMNS if h != "Calendar Type"]
        mapped = self.stage(self.two, "header-no-calendar", [item("701", qty="2")], fields=fields)
        self.assertEqual(set(pairs(audit(*stage_inputs(mapped)))), {(tender(701), "1"), (tender(701), "3")})
        events, eds = stage_inputs(self.alias)
        for field in ("raw_field_count", "unavailable_optional_fields"):
            for rel in ("2026Q4", "2027Q1"):
                bad = copy.deepcopy(eds)
                e = next(e for e in bad if (e["release"], e["source_sha256"]) == (rel, sha256(self.a)))
                del e[field]
                with self.subTest(field=field, release=rel):
                    doc = audit(events, bad)
                    self.assertEqual((doc["leads"], doc["coverage"]["assessed_line_item_pairs"]), ([], 0))

    def test_tampering_is_a_stage_error_not_an_empty_report(self):
        rows, eds = stage_inputs(self.alias)
        i = next(i for i, x in enumerate(rows) if x["source_release"] == "2027Q1"
                 and x["source_record_number"] == "2")
        for path, value in (
                (("source_record_number",), "02"), (("source_record_number",), "1000"),
                (("source_sha256",), "f" * 64), (("observed_at",), "2000-01-01T00:00:00Z"),
                (("case_ids", "tender"), "philgeps:award:701"), (("values", "buyer"), "OTHER BUYER"),
                (("values", "quantity"), "8"), (("values", "item_name"), NAME + "X"),
                (("values", "unit_of_measure"), "kg"), (("values", "line_item_number"), "2"),
                (("values", "quantity"), None), (("publication_dates", "published_date"), "2025-10-01")):
            with self.subTest(path=path, value=value):
                altered = copy.deepcopy(rows)
                target = altered[i] if len(path) == 1 else altered[i][path[0]]
                target[path[-1]] = value
                with self.assertRaises(ValueError):
                    audit(altered, eds)
        for bad in (rows[:i] + rows[i+1:], rows + [rows[i]]):
            with self.assertRaises(ValueError):
                audit(bad, eds)
        # With no alias, decoded values still cannot supply a positive value
        # for an officially absent optional column, even when the count fits.
        rows, eds = stage_inputs(self.two)
        e = next(e for e in eds if e["source_sha256"] == sha256(self.b))
        e["unavailable_optional_fields"] = ["solicitation_number"]
        e["raw_field_count"] -= 1
        target = next(x for x in rows if x["source_sha256"] == sha256(self.b))
        target["values"]["solicitation_number"] = "impossible cell"
        with self.assertRaises(ValueError):
            audit(rows, eds)
