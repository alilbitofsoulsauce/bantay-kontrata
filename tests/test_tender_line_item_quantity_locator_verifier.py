"""Verify eight literal Tender quantity cells against synthetic original files only."""
import csv
import json
from shutil import copytree
import unittest
from unittest.mock import patch

import test_refresh_official as staging
from refresh_official import source_release
from source_observations import OBSERVATIONS_FILE, sha256
from source_row_verifier import verify_source_row
from test_source_row_verifier import fingerprints
from test_tender_line_item_quantity_audit import item
from tools.audit_tender_line_item_quantities import report


HEADINGS = {
    "bid_reference": "Bid Reference No.", "line_item_number": "Line Item No",
    "notice_title": "Notice Title", "classification": "Classification",
    "solicitation_number": "Solicitation No.", "item_name": "Item Name",
    "unit_of_measure": "UOM", "quantity": "Quantity",
}
AUDIT, CASE = "tender_line_item_quantity_audit", "philgeps:tender:701"
Q4, Q1, Q2, Q3 = "2026Q4", "2027Q1", "2027Q2", "2027Q3"


def record(ref="701", line="1", qty="10", **extras):
    return item(ref, line, qty, **{"Notice Title": "  Pumps &amp; Pa\u0301nels  ",
                                  "Item Name": 'Filter "P" &lt;A&gt;', "UOM": " PC ",
                                  **extras})


def locator(original, row=2, line="1", case=CASE, release=Q4, **extra):
    return dict(schema_version=1, audit=AUDIT, source_system="philgeps_quarterly",
                case_id=case, line_item_number=line, selection_key=case + "|" + line,
                fields=list(HEADINGS), source_release=release, source_sha256=sha256(original),
                source_record_number=str(row), **extra)


def read_cells(original, ordinal):
    with original.open(encoding="utf-8-sig", newline="") as handle:
        row = list(csv.DictReader(handle))[ordinal-1]
    return {k: row[h] for k, h in HEADINGS.items()}


class TenderLineItemQuantityLocatorVerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.root, cls.base = fx.root, fx.fixture_base()
        # Quantity differences on two real line numbers of the same tender. Line
        # 2 agrees across files. A national multiline row changes physical offset.
        cls.a = fx.source("national-a.csv",
            record(qty="777", **{"Procuring Entity (PE)": "OTHER BUYER", "Item Name": 'other "buyer"\r\nitem'}),
            record(" 000701 ", qty=" \t010.50000 "), record(qty="10.500"),
            record(line="3", qty="1.000000000000000000000000000000000001"),
            record(line="2", qty="3"),
            record("999", qty="100", **{"Award Reference No.": "701", "Award Date": "20/10/2026",
                   "Notice to Proceed Date": "19/10/2026", "Awardee Organization Name": "PRIVATE SUPPLIER"}),
            record("702", qty="3"))
        cls.b = fx.source("national-b.csv", record(qty="12"), record(line="2", qty="3.0"),
            record(line="3", qty="1.000000000000000000000000000000000002"), record("702", qty="4"))
        cls.one, _ = fx.stage(cls.base, cls.a, "one", Q4)
        cls.two, _ = fx.stage(cls.one, cls.b, "two", Q1)
        cls.alias, _ = fx.stage(cls.two, cls.a, "alias", Q2)

    def check(self, stage, original, loc, status, cells=None):
        expected = {"schema_version": 1, "status": status}
        if cells is not None:
            expected["cells"] = cells
        actual = verify_source_row(stage, original, loc)
        self.assertEqual(actual, expected)
        if cells is not None:
            self.assertEqual(tuple(actual["cells"]), tuple(HEADINGS))

    def test_literal_rows_release_aliases_and_independent_lines(self):
        with self.a.open(encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            self.assertEqual([(next(reader)["Bid Reference No."], reader.line_num) for _ in range(3)],
                             [("701", 3), (" 000701 ", 4), ("701", 5)])
        copy = self.root / "renamed.original"
        copy.write_bytes(self.a.read_bytes())
        before = fingerprints(self.root)
        for src, release, n, line in (
                (self.a, Q4, 2, "1"), (copy, Q2, 3, "1"), (copy, Q2, 2, "1"),
                (self.a, Q4, 4, "3"), (self.b, Q1, 3, "3"), (self.b, Q1, 1, "1")):
            with self.subTest(release=release, row=n, line=line):
                self.check(self.alias, src, locator(src, n, line, release=release,
                           dashboard_snapshot_id="ab"*32), "matched", read_cells(src, n))
        self.assertEqual(read_cells(copy, 2)["quantity"], " \t010.50000 ")
        self.assertEqual(read_cells(copy, 2)["solicitation_number"], "")
        self.assertEqual(fingerprints(self.root), before)

    def test_line_and_row_membership_are_both_required_in_current_stage(self):
        base = locator(self.a)
        self.check(self.base, self.a, base, "unavailable")  # legacy, no archive
        self.check(self.one, self.a, base, "mismatch")  # not two independent files
        self.check(self.two, self.a, locator(self.a, release=Q2), "mismatch")  # alias not there yet
        self.check(self.two, self.a, locator(self.a, release=Q1), "mismatch")  # wrong release/file pairing
        for n, line, case in ((2, "3", CASE), (4, "1", CASE), (5, "2", CASE), (1, "1", CASE),
                              (6, "1", CASE), (99, "1", CASE), (7, "1", CASE),
                              (2, "1", "philgeps:tender:702")):
            with self.subTest(n=n, line=line, case=case):
                self.check(self.two, self.a, locator(self.a, n, line, case), "mismatch")
        self.check(self.two, self.a, locator(self.a, 7, case="philgeps:tender:702"), "matched",
                   read_cells(self.a, 7))
        stale = self.fx.source("stale.csv", record(qty="13", **{"UOM": "lot"}))
        stage, _ = self.fx.stage(self.two, stale, "stale", Q3)
        self.check(stage, self.a, {**base, "dashboard_snapshot_id": "a"*64}, "mismatch")
        self.check(stage, self.a, locator(self.a, 4, "3"), "matched", read_cells(self.a, 4))

    def test_schema_only_accepts_exact_typed_tender_line_and_ordered_projection(self):
        src, loc = self.a, locator(self.a)
        bad = [
            {"case_id": c, "selection_key": c+"|1"} for c in
            ("philgeps:award:701", "philgeps:tender:0701", "philgeps:tender:0", CASE+"\n")
        ]
        for value in ("0", "01", "+1", "1.0", " 1", "1 ", "1\n", "\uff11", "", True, 1, None):
            bad.append({"line_item_number": value, "selection_key": CASE+"|"+str(value)})
        bad.extend([{"selection_key": CASE}, {"selection_key": CASE+"|3"},
                    {"selection_key": CASE+"|1|1"}, {"fields": list(HEADINGS)[::-1]},
                    {"fields": list(HEADINGS)[:-1]}, {"fields": list(HEADINGS)+["item_budget_php"]},
                    {"field": "quantity"}, {"quantity": "10.5"}, {"candidate_case_id": CASE},
                    {"source_sha256": "A"*64}, {"schema_version": True}, {"source_release": "2026Q5"},
                    {"source_record_number": "02"}, {"source_record_number": 2}, {"dashboard_snapshot_id": False}])
        candidates = [{**loc, **p} for p in bad] + [{k: v for k, v in loc.items() if k != key} for key in loc]
        for i, candidate in enumerate(candidates):
            with self.subTest(case=i), self.assertRaises(ValueError):
                verify_source_row(self.two, src, candidate)

    def test_line_identity_and_quantity_exceed_integer_string_conversion_limits(self):
        line, ref, qty = "9"*4351, "887", "7"*4351
        # Through the normal stock staging chain, not just direct schema validation.
        a = self.fx.source("long-a.csv", record(ref, line, " 00"+qty+".00 "))
        b = self.fx.source("long-b.csv", record(ref, line, qty+".01"))
        one, _ = self.fx.stage(self.base, a, "long-a", Q4)
        two, _ = self.fx.stage(one, b, "long-b", Q1)
        for src, rel in ((a, Q4), (b, Q1)):
            loc = locator(src, 1, line, "philgeps:tender:"+ref, rel)
            self.check(two, src, loc, "matched", read_cells(src, 1))
            self.check(two, src, {**loc, "line_item_number": line[:-1],
                       "selection_key": loc["case_id"]+"|"+line[:-1]}, "mismatch")

    def test_giant_tender_identifier_on_decoded_evidence_only(self):
        # The normal scoring importer has a separate numeric-ID ceiling. For
        # this source-only API test, decode actual originals, create only the
        # two evidence files, and bind the exact reference independently.
        ref = "8"*4351
        case = "philgeps:tender:"+ref
        root = self.root / "giant-id-observations"
        official = root / "official"
        official.mkdir(parents=True)
        files, events, originals = [], [], []
        for i, (qty, release) in enumerate((("7", Q4), ("8", Q1))):
            src = self.fx.source(f"giant-bid-{i}.csv", record(ref, "1", qty))
            frame, metadata = source_release(src, release, staging.SOURCE)
            files.append(metadata)
            row, = frame.to_dict("records")
            events.append({"source_release": release, "source_sha256": sha256(src),
                           "source_record_number": "1", "observed_at": metadata["observed_at"],
                           "value_origin": "decoded_source_cells", "case_ids": {"tender": case},
                           "publication_dates": {"published_date": "2026-10-01", "award_published_date": None},
                           "values": {k: row[k] for k in staging.COLUMNS.values()}})
            originals.append((src, release))
        (official / "provenance.json").write_text(
            json.dumps({"evidence_schema_version": 1, "files": files}), encoding="utf-8")
        (official / OBSERVATIONS_FILE).write_text(
            "".join(json.dumps(e)+"\n" for e in events), encoding="utf-8")
        for src, rel in originals:
            self.check(root, src, locator(src, 1, case=case, release=rel), "matched", read_cells(src, 1))

    def test_wrong_bytes_or_metadata_never_return_cells(self):
        loc = locator(self.a)
        changed = self.root / "same-length.csv"
        changed.write_bytes(self.a.read_bytes().replace(b"PRIVATE SUPPLIER", b"ALTERED SUPPLIER"))
        self.assertEqual(changed.stat().st_size, self.a.stat().st_size)
        self.assertNotEqual(sha256(changed), loc["source_sha256"])
        for src in (changed, self.b):
            self.check(self.two, src, loc, "mismatch")
        self.check(self.two, self.root / "absent.csv", loc, "unavailable")
        stage = copytree(self.two, self.root / "wrong-metadata")
        p = stage / "official" / "provenance.json"
        meta = staging.json_file(p)
        ed, = (e for e in meta["files"] if e["source_sha256"] == loc["source_sha256"])
        ed["source_bytes"] += 1
        p.write_text(json.dumps(meta), encoding="utf-8")
        self.check(stage, self.a, loc, "mismatch")

    def test_unknown_headings_veto_tender_even_with_empty_line_but_not_neighbor(self):
        for i, (extra, row) in enumerate((
                ("Line Item Quantity", record(qty="12")),
                ("Alternate Item No", staging.source_fields("701")))):
            header = list(staging.COLUMNS)
            header.insert(i * len(header), extra)
            raw = staging.csv_file(self.root / f"extra-{i}.csv", header, [{**row, extra: "3"}])
            stage, _ = self.fx.stage(self.two, raw, f"extra-{i}", Q3)
            self.check(stage, self.a, locator(self.a), "mismatch")
            self.check(stage, self.a, locator(self.a, 4, "3"), "mismatch")
            self.check(stage, self.a, locator(self.a, 7, case="philgeps:tender:702"), "matched",
                       read_cells(self.a, 7))
            if i == 0:
                # Stage-only count forgery restores apparent membership, never original-file proof.
                manifest = stage / "official" / "provenance.json"
                doc = staging.json_file(manifest)
                ed, = (e for e in doc["files"] if e["source_sha256"] == sha256(raw))
                ed["raw_field_count"] -= 1
                manifest.write_text(json.dumps(doc), encoding="utf-8")
                self.assertIn((CASE, "1"), {(l["case_id"], l["line_item_number"]) for l in report(stage)["leads"]})
                self.check(stage, raw, locator(raw, 1, release=Q3), "mismatch")

    def test_known_missing_solicitation_only_vetoes_its_line(self):
        row = record(qty="12")
        row.pop("Solicitation No.")
        header = [h for h in staging.COLUMNS if h != "Solicitation No."]
        no_sol = staging.csv_file(self.root / "missing-sol.csv", header, [row])
        stage, _ = self.fx.stage(self.two, no_sol, "missing-sol", Q3)
        for original, loc in ((self.a, locator(self.a)), (no_sol, locator(no_sol, 1, release=Q3))):
            self.check(stage, original, loc, "mismatch")
        self.check(stage, self.a, locator(self.a, 4, "3"), "matched", read_cells(self.a, 4))
        # Missing unrelated optional heading is not a veto. Actual present,
        # empty Solicitation is returned as a literal blank, not manufactured.
        allowed = staging.csv_file(self.root / "no-calendar.csv",
            ["Source of Funds" if h == "Funding Source" else h for h in staging.COLUMNS if h != "Calendar Type"],
            [record(qty="12")])
        good, _ = self.fx.stage(self.two, allowed, "no-calendar", Q3)
        self.check(good, allowed, locator(allowed, 1, release=Q3), "matched", read_cells(allowed, 1))

    def test_stage_projection_and_literal_corruption_fail_independently(self):
        stage = copytree(self.two, self.root / "tampered-observations")
        arc = stage / "official" / OBSERVATIONS_FILE
        pristine = arc.read_bytes()

        def altered():
            return [json.loads(x) for x in pristine.splitlines()]

        def save(events):
            arc.write_text("".join(json.dumps(x)+"\n" for x in events), encoding="utf-8")

        for key in ("published_date", "award_published_date"):
            rows = altered()
            target = next(x for x in rows if x["source_sha256"] == sha256(self.a) and x["source_record_number"] == "2")
            target["publication_dates"][key] = "2001-01-31"
            save(rows)
            with self.subTest(projection=key), self.assertRaises(ValueError):
                verify_source_row(stage, self.a, locator(self.a))
        # Keep a legitimate comparable lead under every edited spelling; stage
        # membership alone must never authenticate any of the eight original cells.
        values = ("00701", "8", "Pumps & Panels", "Goods ", "P-701",
                  'Filter "P" <A>', "pc", "10.500000")
        for field, replacement in zip(HEADINGS, values, strict=True):
            rows = altered()
            for r in rows:
                if r["case_ids"].get("tender") == CASE and r["values"]["line_item_number"] == "1":
                    if field != "quantity" or r["source_sha256"] == sha256(self.a):
                        r["values"][field] = replacement
            save(rows)
            line = replacement if field == "line_item_number" else "1"
            with self.subTest(raw_field=field):
                self.assertIn((CASE, line), {(l["case_id"], l["line_item_number"]) for l in report(stage)["leads"]})
                self.check(stage, self.a, locator(self.a, line=line), "mismatch")

    def test_unicode_version_guard_is_scoped_and_strict_json_refuses_projection(self):
        with patch("source_row_verifier.unicodedata.unidata_version", "16.0.0"):
            with self.assertRaisesRegex(ValueError, "Unicode"):
                verify_source_row(self.two, self.a, locator(self.a))
            award = "philgeps:award:701"
            fields = ["award_reference", "award_date", "notice_to_proceed_date"]
            old = {k: v for k, v in locator(self.a, 6).items() if k != "line_item_number"}
            old.update(case_id=award, selection_key=award, audit="award_ntp_chronology_audit", fields=fields)
            self.assertEqual(verify_source_row(self.two, self.a, old),
                             {"schema_version": 1, "status": "matched",
                              "cells": dict(zip(fields, ("701", "20/10/2026", "19/10/2026"), strict=True))})
        stage = copytree(self.two, self.root / "bad-json")
        for p in (stage / "official" / OBSERVATIONS_FILE, stage / "official" / "provenance.json"):
            original = p.read_bytes()
            self.assertTrue(original.startswith(b"{"))
            for prefix in (b'"z":0,"z":1,', b'"z":1e999,'):
                p.write_bytes(b"{"+prefix+original[1:])
                with self.subTest(document=p.name, inserted=prefix), self.assertRaises(ValueError):
                    verify_source_row(stage, self.a, locator(self.a))
            p.write_bytes(original)
