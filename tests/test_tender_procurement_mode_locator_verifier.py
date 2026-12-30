"""Synthetic end-to-end checks for the exact original Tender mode/context cells."""
import csv
import json
import unittest
from shutil import copytree
from unittest.mock import patch

import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from source_row_verifier import verify_source_row
from test_source_row_verifier import fingerprints
from test_tender_procurement_mode_audit import DIRECT, FUNDING, PUBLIC, notice
from tools.audit_tender_procurement_modes import report


COLUMNS = {
    "bid_reference": "Bid Reference No.", "procurement_mode": "Procurement Mode",
    "applicable_procurement_rules": "Applicable Procurement Rules", "funding_source": "Funding Source",
    "funding_instrument": "Funding Instrument", "notice_title": "Notice Title",
    "classification": "Classification", "solicitation_number": "Solicitation No.",
    "business_category": "Business Category", "procurement_category": "Procurement Category",
}
PRIVATE = "NOT A TENDER CONTEXT FIELD"
TITLE = "  Pumps &lt;Pa\u0301nel&gt; + \u03b2  "
CASE = "philgeps:tender:610"


def record(ref, label, **override):
    return notice(ref, label, **{"Notice Title": TITLE, "Solicitation No.": " P-610 ",
                                 "Procurement Category": "", "Business Category": "Pumps &amp; parts",
                                 **override})


def locator(source, row, case=CASE, release="2026Q4", **context):
    return dict(schema_version=1, source_system="philgeps_quarterly", audit="tender_procurement_mode_audit",
                selection_key=case, case_id=case, fields=list(COLUMNS), source_release=release,
                source_sha256=sha256(source), source_record_number=str(row), **context)


def expected_cells(path, ordinal):
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
    row = rows[ordinal-1]
    return {key: row[name if name in row else "Source of Funds"] for key, name in COLUMNS.items()}


class TenderModeOriginalLocatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.fx, cls.root, cls.base = fx, fx.root, fx.fixture_base()
        cls.a = fx.source("national-a.csv",
            record("610", DIRECT, **{"Procuring Entity (PE)": "OTHER BUYER", "Notice Title": 'a "quoted"\r\nline'}),
            record(" 000610 ", PUBLIC), record("610", PUBLIC),
            record("611", "Negotiated Procurement - Small Value Procurement"),
            record("799", PUBLIC, **{"Award Reference No.": "610", "Awardee Organization Name": PRIVATE,
                                    "Award Date": "21/10/2026", "Notice to Proceed Date": "20/10/2026",
                                    "Contract Amount": "1300"}))
        # A genuine alternate header, NOT two competing names in the same file.
        header = ["Source of Funds" if k == "Funding Source" else k for k in staging.COLUMNS]
        recs = [record("00610", DIRECT), record("611", "Small Value Procurement"),
                record("800", PUBLIC, **{"Award Reference No.": "610", "Awardee Organization Name": "Other Supplier",
                                          "Award Date": "21/10/2026", "Notice to Proceed Date": "20/10/2026",
                                          "Contract Amount": "1400"})]
        for r in recs:
            r["Source of Funds"] = r.pop("Funding Source")
        cls.b = staging.csv_file(fx.root / "national-b-alias-header.csv", header, recs)
        cls.one, _ = fx.stage(cls.base, cls.a, "single")
        cls.two, _ = fx.stage(cls.one, cls.b, "two")
        cls.alias, _ = fx.stage(cls.two, cls.a, "alias", "2027Q1")

    def check(self, stage, source, loc, status, cells=None):
        before = fingerprints(self.root)
        want = {"schema_version": 1, "status": status}
        if cells is not None:
            want["cells"] = cells
        self.assertEqual(verify_source_row(stage, source, loc), want)
        self.assertEqual(fingerprints(self.root), before)

    def test_exact_literals_replay_same_tender_different_rows_and_original_alias_header(self):
        with self.a.open("r", encoding="utf-8", newline="") as f:
            rd = csv.DictReader(f)
            self.assertEqual([(next(rd)["Bid Reference No."], rd.line_num) for _ in range(3)],
                             [("610", 3), (" 000610 ", 4), ("610", 5)])
        lead, = report(self.alias)["leads"]
        self.assertEqual(lead["case_id"], CASE)
        self.assertEqual(len(lead["observations"]), 5)
        renamed = self.root / "renamed-original.dat"
        renamed.write_bytes(self.a.read_bytes())
        for original, n, rel in ((self.a, 3, "2026Q4"), (self.a, 2, "2026Q4"), (renamed, 3, "2027Q1"),
                                 (self.a, 2, "2027Q1"), (self.b, 1, "2026Q4")):
            expected = expected_cells(original, n)
            self.assertEqual((expected["notice_title"], expected["procurement_category"]), (TITLE, ""))
            self.assertEqual(len(expected), 10)
            self.check(self.alias, original, locator(original, n, release=rel, dashboard_snapshot_id="a"*64),
                       "matched", expected)

    def test_nonmembers_missing_inputs_and_wrong_same_size_file_emit_no_cells(self):
        loc = locator(self.a, 2)
        self.check(self.base, self.a, loc, "unavailable")
        self.check(self.one, self.a, loc, "mismatch")  # No second independent source file yet.
        self.check(self.two, self.root / "absent.xyz", loc, "unavailable")
        self.check(self.two, self.b, loc, "mismatch")
        self.check(self.two, self.a, {**loc, "source_release": "2027Q1"}, "mismatch")
        wrong = self.root / "different-same-size.csv"
        wrong.write_bytes(self.a.read_bytes().replace(b"Pumps", b"PUMPS"))
        self.assertEqual(wrong.stat().st_size, self.a.stat().st_size)
        self.check(self.two, wrong, loc, "mismatch")
        for n in (1, 4, 5, 999):  # National other buyer, incomparable taxonomy, Award610 on Tender799, missing.
            self.check(self.two, self.a, locator(self.a, n), "mismatch")
        self.check(self.two, self.a, locator(self.a, 4, "philgeps:tender:611"), "mismatch")

    def test_current_membership_depends_on_all_stage_rows_not_snapshot_string(self):
        loc = locator(self.a, 2)
        for name, overrides, status in (("coherent", {}, "matched"),
                                         ("incompatible", {"Applicable Procurement Rules": ""}, "mismatch"),
                                         ("new-scope", {"Notice Title": "Pumps"}, "mismatch")):
            src = self.fx.source(name+".csv", record("610", DIRECT, **overrides))
            stage, _ = self.fx.stage(self.two, src, name, "2027Q2")
            for snap in ({}, {"dashboard_snapshot_id": "f"*64}):
                self.check(stage, self.a, {**loc, **snap}, status,
                           expected_cells(self.a, 2) if status == "matched" else None)

    def test_original_replay_checks_raw_context_not_just_membership_or_typed_id(self):
        # New spellings are still comparable when all rows in a stage agree, but a
        # locator must verify the literal original cells, including whitespace and empty cells.
        stage = copytree(self.two, self.root / "edited-source-values")
        arc = stage / "official" / OBSERVATIONS_FILE
        pristine = arc.read_bytes()
        for field, replacement in {"bid_reference": "0610", "notice_title": "Pumps &lt;P\u00e1nel&gt; + \u03b2",
                                   "classification": "Goods ", "solicitation_number": "P-610",
                                   "business_category": "Pumps & parts", "procurement_category": "Pumps"}.items():
            obs = [json.loads(line) for line in pristine.splitlines()]
            for o in obs:
                if o["case_ids"].get("tender") == CASE:
                    o["values"][field] = replacement
            arc.write_text("".join(json.dumps(o)+"\n" for o in obs), encoding="utf-8")
            with self.subTest(field=field):
                self.assertEqual([l["case_id"] for l in report(stage)["leads"]], [CASE])
                self.check(stage, self.a, locator(self.a, 2), "mismatch")

    def test_missing_header_is_not_an_empty_original_cell_even_if_stage_metadata_edited(self):
        raw = record("610", DIRECT)
        del raw["Procurement Category"]
        original = staging.csv_file(self.root / "absent-header.csv",
                                    [h for h in staging.COLUMNS if h != "Procurement Category"], [raw])
        stage, _ = self.fx.stage(self.one, original, "no-header")
        loc = locator(original, 1)
        self.assertEqual(report(stage)["leads"], [])
        self.check(stage, original, loc, "mismatch")
        manifest = stage / "official" / "provenance.json"
        doc = staging.json_file(manifest)
        ed, = (e for e in doc["files"] if e["source_sha256"] == loc["source_sha256"])
        self.assertEqual(ed["unavailable_optional_fields"], ["procurement_category"])
        ed["unavailable_optional_fields"] = []
        manifest.write_text(json.dumps(doc), encoding="utf-8")
        self.assertEqual([l["case_id"] for l in report(stage)["leads"]], [CASE])
        self.check(stage, original, loc, "mismatch")  # Replay actual header inventory.

    def test_schema_requires_exact_tender_case_and_all_ordered_fields(self):
        loc = locator(self.a, 2)
        patches = [{"case_id": c, "selection_key": c} for c in
                   ("philgeps:award:610", "philgeps:tender:0610", "philgeps:tender:0", CASE+"\n")]
        patches += [{"selection_key": CASE+"|procurement_mode"}, {"field": "procurement_mode"},
                    {"candidate_case_id": CASE}, {"fields": list(COLUMNS)[::-1]}, {"fields": list(COLUMNS)[:-1]},
                    {"fields": list(COLUMNS)+["award_reference"]}, {"fields": ["bid_reference"]*10},
                    {"raw_notice_title": TITLE}, {"source_record_number": 2}, {"source_sha256": "A"*64},
                    {"dashboard_snapshot_id": False}, {"schema_version": True}, {"source_record_number": "02"}]
        for bad in [{**loc, **p} for p in patches] + [{k: v for k, v in loc.items() if k != omit} for omit in loc]:
            with self.subTest(locator=bad), self.assertRaises(ValueError):
                verify_source_row(self.two, self.a, bad)

    def test_four_older_audits_project_only_their_own_award_cells(self):
        case = "philgeps:award:610"
        loc = locator(self.a, 5, case=case)
        for audit, keys, extra, values in (
                ("award_ntp_chronology_audit", ["award_reference", "award_date", "notice_to_proceed_date"],
                 {}, ["610", "21/10/2026", "20/10/2026"]),
                ("award_bid_reference_audit", ["award_reference", "bid_reference"],
                 {"candidate_case_id": "philgeps:tender:799"}, ["610", "799"]),
                ("source_amount_conflict_audit", ["award_reference", "contract_amount_php"],
                 {"selection_key": case+"|contract_amount_php", "field": "contract_amount_php"}, ["610", "1300"]),
                ("awardee_name_conflict_audit", ["award_reference", "awardee"], {"field": "awardee"},
                 ["610", PRIVATE])):
            with self.subTest(audit=audit):
                self.check(self.two, self.a, {**loc, "audit": audit, "fields": keys, **extra}, "matched",
                           dict(zip(keys, values, strict=True)))

    def test_malformed_stage_refused_and_unicode_guard_scoped_to_mode_branch(self):
        loc = locator(self.a, 2)
        stage = copytree(self.two, self.root / "bad-stage")
        archive = stage / "official" / OBSERVATIONS_FILE
        good = archive.read_bytes()
        # Add an otherwise unused field to one existing object: row identity and
        # coverage stay intact, so only the strict JSON reader can reject it.
        self.assertTrue(good.startswith(b"{"))
        for bad in (b'"extra":0,"extra":1,', b'"extra":1e999,'):
            archive.write_bytes(b"{" + bad + good[1:])
            before = fingerprints(self.root)
            with self.assertRaises(ValueError):
                verify_source_row(stage, self.a, loc)
            self.assertEqual(fingerprints(self.root), before)
        # No label membership is established under another Unicode version.
        with patch("source_row_verifier.unicodedata.unidata_version", "16.0.0"):
            with self.assertRaisesRegex(ValueError, "Unicode"):
                verify_source_row(self.two, self.a, loc)
            award = "philgeps:award:610"
            keys = ["award_reference", "award_date", "notice_to_proceed_date"]
            ntp = {**locator(self.a, 5, case=award), "audit": "award_ntp_chronology_audit", "fields": keys}
            self.check(self.two, self.a, ntp, "matched", dict(zip(keys, ("610", "21/10/2026", "20/10/2026"))))

    def test_repeated_mode_headers_rejected_and_competing_field_aliases_withheld(self):
        row = record("610", DIRECT)
        hdr = list(staging.COLUMNS)
        at = hdr.index("Procurement Mode")
        for i, (one, two) in enumerate(((DIRECT, PUBLIC), (PUBLIC, DIRECT))):
            name = "duplicate-mode-"+str(i)
            path = self.root / (name+".csv")
            with path.open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(hdr[:at]+["Procurement Mode"]*2+hdr[at+1:])
                vals = [row.get(k, "") for k in hdr]
                w.writerow(vals[:at]+[one,two]+vals[at+1:])
            with self.assertRaisesRegex(ValueError, "repeated column names"):
                self.fx.stage(self.one, path, name)
        # Canonical and recognized alias are not textually identical headers.
        # Even a matching original digest must not silently select one as authoritative.
        for i, extra in enumerate((FUNDING, "Different funding")):
            headers = (["Source of Funds"]+hdr) if i else (hdr+["Source of Funds"])
            path = staging.csv_file(self.root / ("both-headers-%d.csv"%i), headers, [{**row, "Source of Funds": extra}])
            stage, _ = self.fx.stage(self.one, path, "both-headers-%d"%i)
            self.assertEqual([l["case_id"] for l in report(stage)["leads"]], [CASE])
            self.check(stage, path, locator(path, 1), "unavailable")
