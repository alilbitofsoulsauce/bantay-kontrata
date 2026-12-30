"""Verify historical same-row item/notice budget citations against their original extract."""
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
from test_tender_line_item_notice_budget_audit import FIELDS, line
from tools.audit_tender_line_item_notice_budgets import report
from tools.verify_source_row import main as verify_cli


AUDIT = "tender_line_item_notice_budget_audit"
CASE = "philgeps:tender:816"
OLD, LATER, ALIAS = "2026Q4", "2027Q1", "2027Q2"


def locator(src, row=2, number="1", release=OLD, case=CASE):
    return {"schema_version": 1, "source_system": "philgeps_quarterly", "audit": AUDIT,
            "case_id": case, "line_item_number": number, "selection_key": case + "|" + number,
            "source_release": release, "source_sha256": sha256(src), "source_record_number": str(row),
            "fields": list(FIELDS)}


def literal_cells(src, row):
    with src.open(newline="", encoding="utf-8-sig") as f:
        original = list(csv.DictReader(f))[row - 1]
    return {field: original[heading] for field, heading in FIELDS.items()}


class TenderLineItemNoticeBudgetLocatorVerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        factory = cls.factory = fx.RefreshSnapshotTests()
        factory.setUp()
        cls.addClassCleanup(factory.doCleanups)
        cls.base, cls.root = factory.fixture_base(), factory.root
        cls.a = factory.source("same-row-old.csv",
            line("816", **{"Procuring Entity (PE)": "OTHER BUYER", "Notice Title": 'Not ours:\r\n"Gate"'}),
            line(" 000816 ", " \t\u20b1 1,000.01 ", "1,000.00", **{"Quantity": "0010.000"}),
            line("816", "01000.01", "1000", **{"Quantity": "10.0"}),
            line("816", "280", "1000", "2"), line("816", "299", "1000", "3"),
            line("917", "100", "500", **{"Award Reference No.": "816", "Award Date": "20/10/2026",
                 "Notice to Proceed Date": "19/10/2026", "Contract Amount": "99999999",
                 "Awardee Organization Name": "UNRELATED-AWARDEE"}))
        cls.b = factory.source("same-row-later.csv", line("816", "900", "1000"),
            line("816", "280", "1000", "2", **{"Quantity": "11"}), line("816", "300", "1000", "3"))
        cls.first, _ = factory.stage(cls.base, cls.a, "first", OLD)
        cls.second, _ = factory.stage(cls.first, cls.b, "later", LATER)
        cls.alias, _ = factory.stage(cls.second, cls.a, "alias", ALIAS)

    def expect(self, stage, src, loc, status, cells=None):
        expected = {"schema_version": 1, "status": status}
        if cells is not None:
            expected["cells"] = cells
        actual = verify_source_row(stage, src, loc)
        self.assertEqual(actual, expected)
        if cells is not None:
            self.assertEqual(list(actual["cells"]), list(cells))

    def test_one_digest_alias_and_superseding_clean_file_replay_exact_historical_cells(self):
        # An eligible old file remains historical evidence, not the current notice or a second vote.
        renamed = self.root / "renamed-original.data"
        renamed.write_bytes(self.a.read_bytes())
        with self.a.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            self.assertEqual([(next(reader)["Bid Reference No."], reader.line_num) for _ in range(3)],
                             [("816", 3), (" 000816 ", 4), ("816", 5)])
        original = literal_cells(self.a, 2)
        self.assertEqual(original["item_budget_php"], " \t\u20b1 1,000.01 ")
        self.assertEqual(original["quantity"], "0010.000")
        self.assertEqual(original["item_name"], 'Gauge, "Blue"')
        self.assertEqual(original["approved_budget_php"], "1,000.00")
        self.assertEqual(original["notice_title"], " Test pumps &amp; gauges ")
        before = fingerprints(self.root)
        for stage, src, release in ((self.first, self.a, OLD), (self.second, self.a, OLD),
                                    (self.alias, self.a, OLD), (self.alias, renamed, ALIAS)):
            for n in (3, 2):
                with self.subTest(stage=stage.name, file=src.name, n=n, release=release):
                    loc = {**locator(src, n, release=release), "dashboard_snapshot_id": "a1"*32}
                    self.expect(stage, src, loc, "matched", literal_cells(src, n))
        self.expect(self.base, self.a, locator(self.a), "unavailable")
        self.expect(self.second, self.a, locator(self.a, release=ALIAS), "mismatch")
        self.expect(self.alias, self.b, locator(self.b, 1, release=LATER), "mismatch")
        self.assertEqual(before, fingerprints(self.root))

    def test_sibling_audits_cannot_substitute_quantities_other_budgets_or_award_amounts(self):
        # Same Tender number, distinct criteria. Verify the other routes actually qualify,
        # then prove their source rows cannot be relabelled to expose the ten-cell comparison.
        for n, number, audit, fields in (
            (4, "2", "tender_line_item_quantity_audit", list(FIELDS)[:-2]),
            (5, "3", "tender_line_item_budget_audit", list(FIELDS)[:-1])):
            base = locator(self.a, n, number)
            expected = literal_cells(self.a, n)
            self.expect(self.alias, self.a, {**base, "audit": audit, "fields": fields}, "matched",
                        {f: expected[f] for f in fields})
            self.expect(self.alias, self.a, base, "mismatch")
        award = "philgeps:award:816"
        loc = locator(self.a, 6)
        sibling = {k: v for k, v in loc.items() if k != "line_item_number"}
        sibling.update(audit="award_ntp_chronology_audit", case_id=award, selection_key=award,
                       fields=["award_reference", "award_date", "notice_to_proceed_date"])
        self.expect(self.alias, self.a, sibling, "matched", {"award_reference": "816",
                    "award_date": "20/10/2026", "notice_to_proceed_date": "19/10/2026"})
        self.expect(self.alias, self.a, loc, "mismatch")
        for n, number, case in ((1,"1",CASE), (2,"2",CASE), (50,"1",CASE), (2,"1","philgeps:tender:917")):
            self.expect(self.alias, self.a, locator(self.a, n, number, case=case), "mismatch")
        with self.assertRaises(ValueError):
            verify_source_row(self.alias, self.a, locator(self.a, 6, case=award))

    def test_within_file_abc_conflict_missing_companion_and_unresolved_binder_are_not_leads(self):
        aside = self.factory.source("nonmember-source.csv",
            line("816"), line("816", abc="900", number="2"),
            line("817"), fx.source_fields("817", **{"Approved Budget of the Contract": ""}),
            line("818"), line("818", number="01"),
            line("819", "", "1000"), line("819", "1000.01", ""),
            line("820"))
        stage, _ = self.factory.stage(self.first, aside, "conflict-in-digest", LATER)
        for n, case in ((1,"816"), (3,"817"), (5,"818"), (7,"819"), (8,"819")):
            self.expect(stage, aside, locator(aside, n, release=LATER, case="philgeps:tender:"+case), "mismatch")
        self.expect(stage, aside, locator(aside, 9, release=LATER, case="philgeps:tender:820"),
                    "matched", literal_cells(aside, 9))
        self.expect(stage, self.a, locator(self.a), "matched", literal_cells(self.a, 2))

    def test_header_availability_and_actual_original_layout_not_just_staged_claims(self):
        for slug, drop, extra, accepted in (("extra-col", None, "Unknown item heading", False),
                                              ("missing-sol", "Solicitation No.", None, False),
                                              ("missing-calendar", "Calendar Type", None, True)):
            fields = [h for h in fx.COLUMNS if h != drop] + ([extra] if extra else [])
            row = line("816", **{"Solicitation No.": ""})
            if extra:
                row[extra] = "private side column"
            src = fx.csv_file(self.root / (slug + ".csv"), fields, [{k: v for k,v in row.items() if k in fields}])
            stage, _ = self.factory.stage(self.first, src, slug, LATER)
            loc = locator(src, 1, release=LATER)
            with self.subTest(slug=slug):
                self.expect(stage, self.a, locator(self.a), "matched", literal_cells(self.a, 2))
                self.expect(stage, src, loc, "matched" if accepted else "mismatch",
                            literal_cells(src, 1) if accepted else None)
            if extra:
                manifest = stage / "official" / "provenance.json"
                data = fx.json_file(manifest)
                ed, = [e for e in data["files"] if e["source_sha256"] == sha256(src)]
                ed["raw_field_count"] -= 1
                manifest.write_text(json.dumps(data), encoding="utf-8")
                leads = report(stage)["leads"]
                self.assertTrue(any(o["source_sha256"] == sha256(src) for l in leads for o in l["observations"]))
                self.expect(stage, src, loc, "mismatch")

    def test_matching_stage_lead_is_not_enough_if_any_literal_cell_differs(self):
        # Edit only synthetic staged copies. All ten variants still have a qualifying
        # lead, so membership alone cannot satisfy the original-byte replay.
        stage = copytree(self.first, self.root / "edited-stage")
        archive = stage / "official" / OBSERVATIONS_FILE
        pristine = archive.read_bytes()
        replacements = ("000816", "8", "Other title", "Goods ", "TMP-02", "Other pump", "kg",
                        "010.00", "\u20b11000.01", "01000.00")
        for field, edited in zip(FIELDS, replacements, strict=True):
            rows = [json.loads(x) for x in pristine.splitlines()]
            for event in rows:
                if event["source_sha256"] == sha256(self.a) and event["source_record_number"] in ("2","3"):
                    event["values"][field] = edited
            archive.write_bytes(b"".join((json.dumps(x)+"\n").encode() for x in rows))
            number = edited if field == "line_item_number" else "1"
            lead, = report(stage)["leads"]
            self.assertEqual((lead["case_id"], lead["line_item_number"]), (CASE, number))
            with self.subTest(field=field):
                self.expect(stage, self.a, locator(self.a, 2, number), "mismatch")

    def test_same_size_original_substitution_and_manifest_metadata_mismatch(self):
        loc = locator(self.a)
        replacement = self.root / "same-size-original.csv"
        replacement.write_bytes(self.a.read_bytes().replace(b"UNRELATED-AWARDEE", b"DIFFERENT-AWARDEE"))
        self.assertEqual(replacement.stat().st_size, self.a.stat().st_size)
        self.assertNotEqual(sha256(replacement), sha256(self.a))
        self.expect(self.alias, replacement, loc, "mismatch")
        self.expect(self.alias, self.b, loc, "mismatch")
        self.expect(self.alias, self.root / "no-original.csv", loc, "unavailable")
        stage = copytree(self.first, self.root / "bad-original-size")
        path = stage / "official" / "provenance.json"
        manifest = fx.json_file(path)
        ed, = [e for e in manifest["files"] if e["source_sha256"] == sha256(self.a)]
        ed["source_bytes"] += 1
        path.write_text(json.dumps(manifest), encoding="utf-8")
        self.expect(stage, self.a, loc, "mismatch")
        # A conflicting alias is corrupted staged evidence, not an ordinary nonmatch.
        stage = copytree(self.alias, self.root / "inconsistent-alias")
        path = stage / "official" / OBSERVATIONS_FILE
        rows = [json.loads(x) for x in path.read_bytes().splitlines()]
        event, = [e for e in rows if e["source_release"] == ALIAS and e["source_record_number"] == "2"]
        event["values"]["approved_budget_php"] = "1000"
        path.write_bytes(b"".join((json.dumps(x)+"\n").encode() for x in rows))
        with self.assertRaises(ValueError):
            verify_source_row(stage, self.a, loc)

    def test_same_digest_sibling_scope_cannot_be_forged_while_selected_cells_stay_exact(self):
        # Every selected row is individually above ABC in the original. Only a
        # sibling vetoes it. Changing that sibling (not the selected ten cells,
        # original digest, heading count or importer row count) can manufacture
        # a structurally valid staged lead, so replay must also attest its scope.
        variants = (
            ("816", line("816", abc="900", number="2"), {"approved_budget_php": "1000"}, None),
            ("841", fx.source_fields("841", **{"Approved Budget of the Contract": ""}),
             {"approved_budget_php": "1000"}, None),
            ("842", line("842", number="01"), {"line_item_number": "1"}, None),
            ("843", line("843", **{"Quantity": "11"}), {"quantity": "10"}, None),
            ("844", line("844", abc="900", number="2"), {}, "944"),
            ("845", line("845", "1000"), dict.fromkeys(
                ("line_item_number", "item_name", "unit_of_measure", "quantity", "item_budget_php"), ""), None),
            ("846", line("846", abc="900", number="2"), {}, "946"),
        )
        fixture = [line("899", **{"Procuring Entity (PE)": "OTHER BUYER"})]
        for bid, sibling, _, _ in variants:
            fixture.extend([line(bid), sibling])
        fixture.append(line("849"))
        src = self.factory.source("scope-original.csv", *fixture)
        stage, _ = self.factory.stage(self.first, src, "scope-import", LATER)
        aliased, _ = self.factory.stage(stage, src, "scope-alias", ALIAS)
        digest = sha256(src)
        original_archive = aliased / "official" / OBSERVATIONS_FILE
        pristine = original_archive.read_bytes()

        def cited(document, case, row, release):
            return any(lead["case_id"] == case and lead["line_item_number"] == "1" and
                       any((o["source_sha256"], o["source_record_number"], o["source_release"]) ==
                           (digest, str(row), release) for o in lead["observations"])
                       for lead in document["leads"])

        genuine = report(aliased)
        isolated = len(fixture)
        self.assertTrue(cited(genuine, "philgeps:tender:849", isolated, LATER))
        self.expect(aliased, src, locator(src, isolated, case="philgeps:tender:849", release=LATER),
                    "matched", literal_cells(src, isolated))
        self.expect(aliased, self.a, locator(self.a), "matched", literal_cells(self.a, 2))
        for i, (bid, _, edits, rebound) in enumerate(variants):
            row = 2 + 2*i
            case = "philgeps:tender:" + bid
            with self.subTest(bid=bid, edits=edits, rebound=rebound):
                self.assertFalse(cited(genuine, case, row, LATER))
                self.expect(aliased, src, locator(src, row, case=case, release=LATER), "mismatch")
                forged = copytree(aliased, self.root / ("scope-forgery-" + bid))
                changed = forged / "official" / OBSERVATIONS_FILE
                observations = [json.loads(x) for x in pristine.splitlines()]
                siblings = [o for o in observations if o["source_sha256"] == digest and
                            o["source_record_number"] == str(row+1)]
                self.assertEqual(len(siblings), 2)
                for sibling in siblings:
                    sibling["values"].update(edits)
                    if rebound:
                        # Moving the sibling out of the selected Tender preserves
                        # the archive count. The last variant also removes its
                        # logical slot by replacing it with the filtered-out row.
                        sibling["values"]["bid_reference"] = rebound
                        sibling["case_ids"]["tender"] = "philgeps:tender:" + rebound
                        if bid == "846":
                            sibling["source_record_number"] = "1"
                changed.write_bytes(b"".join((json.dumps(o)+"\n").encode() for o in observations))
                apparent = report(forged)
                before = fingerprints(self.root)
                for release in (LATER, ALIAS):
                    self.assertTrue(cited(apparent, case, row, release))
                    self.expect(forged, src, locator(src, row, case=case, release=release), "mismatch")
                    self.expect(forged, src, locator(src, isolated, case="philgeps:tender:849", release=release),
                                "matched", literal_cells(src, isolated))
                # Independent historic evidence on the same Tender as the first
                # tampered case remains verifiable; forged siblings in another
                # digest do not invalidate the earlier original file.
                self.expect(forged, self.a, locator(self.a), "matched", literal_cells(self.a, 2))
                self.assertEqual(before, fingerprints(self.root))

    def test_same_tender_sibling_literal_parity_even_if_the_eligibility_is_unchanged(self):
        # A different spelling of the same amount changes no normalized lead,
        # but still cannot attest the bytes of the selected Tender's scope.
        stage = copytree(self.first, self.root / "scope-spelling")
        path = stage / "official" / OBSERVATIONS_FILE
        rows = [json.loads(x) for x in path.read_bytes().splitlines()]
        sibling, = [o for o in rows if o["source_sha256"] == sha256(self.a) and
                    o["source_record_number"] == "4"]
        self.assertEqual(sibling["values"]["approved_budget_php"], "1000")
        sibling["values"]["approved_budget_php"] = "1,000.00"
        path.write_bytes(b"".join((json.dumps(o)+"\n").encode() for o in rows))
        self.assertEqual(report(stage), report(self.first))
        before = fingerprints(self.root)
        self.expect(stage, self.a, locator(self.a), "mismatch")
        # The older Award NTP route still independently matches its own row.
        award = "philgeps:award:816"
        loc = {k:v for k,v in locator(self.a, 6).items() if k != "line_item_number"}
        loc.update(audit="award_ntp_chronology_audit", case_id=award, selection_key=award,
                   fields=["award_reference", "award_date", "notice_to_proceed_date"])
        self.expect(stage, self.a, loc, "matched", {"award_reference": "816",
                    "award_date": "20/10/2026", "notice_to_proceed_date": "19/10/2026"})
        self.assertEqual(before, fingerprints(self.root))

    def test_only_canonical_metadata_and_ordered_ten_fields_permitted(self):
        loc = locator(self.a)
        fields = list(FIELDS)
        invalid = [{"fields": fields[:-1]}, {"fields": fields[::-1]}, {"fields": fields[:-2] + fields[-2:][::-1]},
                   {"fields": fields[:-1] + ["contract_amount_php"]}, {"fields": fields + ["award_reference"]},
                   {"fields": fields[:-1] + [fields[-2]]}, {"source_record_number": "02"},
                   {"selection_key": CASE}, {"candidate_case_id": CASE}, {"field": "item_budget_php"},
                   {"raw_approved_budget_php": "1000"}, {"path": "private"}, {"schema_version": True},
                   {"dashboard_snapshot_id": "DE"*32}, {"source_release": "2027Q0"}, {"source_sha256": "zz"*32}]
        for number in ("", "0", "01", "1 ", "\uff11", 1):
            invalid.append({"line_item_number": number, "selection_key": CASE + "|" + str(number)})
        for case in ("philgeps:award:816", "philgeps:tender:0816"):
            invalid.append({"case_id": case, "selection_key": case + "|1"})
        for obj in [{**loc, **v} for v in invalid] + [{k:v for k,v in loc.items() if k!=drop} for drop in loc]:
            with self.subTest(locator=obj), self.assertRaises(ValueError):
                verify_source_row(self.first, self.a, obj)
        with patch("source_row_verifier.unicodedata.unidata_version", "16.0.0"), self.assertRaisesRegex(ValueError, "Unicode"):
            verify_source_row(self.first, self.a, loc)

    def test_4351_digit_line_and_budgets_cross_the_centavo_boundary_without_rounding(self):
        number, whole = "7"*4351, "9"*4351
        src = self.factory.source("giant-cents.csv", line("920", whole+".99", whole+".98", number),
                                  line("921", whole+".98", whole+".99", number))
        stage, _ = self.factory.stage(self.base, src, "giant-cents", OLD)
        loc = locator(src, 1, number, case="philgeps:tender:920")
        self.expect(stage, src, loc, "matched", literal_cells(src, 1))
        self.expect(stage, src, locator(src, 2, number, case="philgeps:tender:921"), "mismatch")
        self.expect(stage, src, {**loc, "source_record_number": number}, "mismatch")
        self.assertLess(len(json.dumps(loc).encode("utf-8")), 16*1024)

    def test_exact_16kib_locator_boundary_includes_utf8_bom(self):
        payload = b"\xef\xbb\xbf" + json.dumps(locator(self.a)).encode("ascii")
        path = self.root / "samerow-locator.json"
        args = ["--stage-dir",str(self.first),"--source-file",str(self.a),"--locator-file",str(path)]
        for size in (16383, 16384, 16385):
            path.write_bytes(payload + b" "*(size-len(payload)))
            before = fingerprints(self.first)
            out, err = StringIO(), StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = verify_cli(args)
            self.assertEqual(fingerprints(self.first), before)
            if size <= 16384:
                self.assertEqual((code, err.getvalue()), (0, ""))
                self.assertEqual(json.loads(out.getvalue()), {"schema_version":1,"status":"matched",
                                                            "cells":literal_cells(self.a, 2)})
            else:
                self.assertEqual((code, out.getvalue()), (1, ""))
                self.assertEqual(json.loads(err.getvalue()), {"status":"error","error":"invalid_or_incomplete_input"})
