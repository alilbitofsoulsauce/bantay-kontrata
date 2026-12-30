"""Awardee-name locators must replay exactly two original cells, not a name key."""
import csv
import io
import json
import unittest
from unittest.mock import patch

import test_refresh_official as staging
from refresh_official import source_release
from source_observations import OBSERVATIONS_FILE, sha256
from source_row_verifier import verify_source_row
from tools.audit_awardee_name_conflicts import report


NAME = 'North "Mill"\r\nTrading'
A_NAME = 'A\u0897\u0323 &amp; Sons'
B_NAME = 'A\u0323\u0897 &amp; Sons'


def row(award, name):
    return {**staging.award_fields("610", award, "15000.00"),
            "Awardee Organization Name": name, "Award Title": "UNRELATED PRIVATE CELL"}


def locator(award, path, number, release="2026Q4", **context):
    case = f"philgeps:award:{award}"
    return {"schema_version": 1, "source_system": "philgeps_quarterly",
            "audit": "awardee_name_conflict_audit", "case_id": case, "selection_key": case,
            "field": "awardee", "fields": ["award_reference", "awardee"],
            "source_release": release, "source_sha256": sha256(path),
            "source_record_number": str(number), **context}


def fingerprint(root):
    return {p.relative_to(root): (sha256(p), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


class AwardeeNameLocatorVerifierTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root, self.base = self.fx.root, self.fx.fixture_base()
        self.a = self.fx.source("a.csv",
            staging.source_fields("13", **{"Procuring Entity (PE)": "OTHER BUYER",
                                          "Notice Title": "First\nrow"}),
            row(" 00610 ", NAME), row("611", "Stable Supply"), row("612", A_NAME))
        self.b = self.fx.source("b.csv", row("610", "South Reed Works"),
                                row("611", "STABLE, SUPPLY."), row("612", B_NAME))
        self.one, _ = self.fx.stage(self.base, self.a, "stage-one")
        self.two, _ = self.fx.stage(self.one, self.b, "stage-two", "2027Q1")
        self.loc = locator(610, self.a, 2)

    def check(self, stage, original, loc, status, cells=None):
        before = fingerprint(self.root)
        expected = {"schema_version": 1, "status": status}
        if cells is not None:
            expected["cells"] = cells
        self.assertEqual(verify_source_row(stage, original, loc), expected)
        self.assertEqual(fingerprint(self.root), before)

    def test_multiline_doubled_quotes_intact_exact_cells_alias_and_renamed_original(self):
        self.assertIn(b'"North ""Mill""\r\nTrading"', self.a.read_bytes())
        with self.a.open(encoding="utf-8", newline="") as f:
            rdr = csv.DictReader(f)
            observed = [(r["Award Reference No."], rdr.line_num) for r in rdr]
        self.assertEqual(observed, [("", 3), (" 00610 ", 5), ("611", 6), ("612", 7)])
        frame, _ = source_release(self.a, "2026Q4", "")
        decoded = frame.set_index("source_record_number")
        self.assertEqual(decoded.at["2", "awardee"], NAME)
        self.assertEqual(decoded.at["3", "award_reference"], "611")
        stage, _ = self.fx.stage(self.two, self.a, "aliased", "2027Q2")
        copied = self.root / "supplied-original.dat"
        copied.write_bytes(self.a.read_bytes())
        leads = {l["case_id"]: l for l in report(stage)["leads"]}
        self.assertEqual(set(leads), {"philgeps:award:610", "philgeps:award:612"})
        self.assertCountEqual([(o["source_release"], o["source_record_number"], o["raw_awardee"])
                               for o in leads["philgeps:award:610"]["observations"]],
                              [("2026Q4", "2", NAME), ("2027Q1", "1", "South Reed Works"),
                               ("2027Q2", "2", NAME)])
        for release in ("2026Q4", "2027Q2"):
            self.check(stage, copied, locator(610, self.a, 2, release, dashboard_snapshot_id="f"*64),
                       "matched", {"award_reference": " 00610 ", "awardee": NAME})
        self.check(stage, self.b, locator(610, self.b, 1, "2027Q1"),
                   "matched", {"award_reference": "610", "awardee": "South Reed Works"})

    def test_unicode_boundary_and_literal_entity_in_both_originals(self):
        # U+0897 is not a combining mark in the pinned Unicode 15 database.
        for src, rel, n, name in ((self.a, "2026Q4", 4, A_NAME), (self.b, "2027Q1", 3, B_NAME)):
            self.check(self.two, src, locator(612, src, n, rel),
                       "matched", {"award_reference": "612", "awardee": name})

    def test_resaved_copy_wrong_physical_line_or_wrong_sibling_never_substitute(self):
        resaved = self.root / "resaved.csv"
        resaved.write_bytes(self.a.read_bytes().replace(b"\r\n", b"\n"))
        changed = self.root / "same-size.csv"
        changed.write_bytes(self.a.read_bytes().replace(b"Stable Supply", b"Stable SupplX"))
        self.assertEqual(changed.stat().st_size, self.a.stat().st_size)
        for src in (self.b, resaved, changed):
            self.assertNotEqual(sha256(src), sha256(self.a))
            self.check(self.two, src, self.loc, "mismatch")
        for wrong in ("1", "3", "4", "5"):
            self.check(self.two, self.a, {**self.loc, "source_record_number": wrong}, "mismatch")
        self.check(self.two, self.a, {**self.loc, "source_release": "2027Q1"}, "mismatch")
        self.check(self.two, self.root / "not-provided.csv", self.loc, "unavailable")

    def test_stage_repair_by_matching_comparison_key_is_not_original_verification(self):
        p = self.two / "official" / OBSERVATIONS_FILE
        pristine = p.read_bytes()
        original_report = {l["case_id"]: l["comparison_keys"] for l in report(self.two)["leads"]}
        for n, field, replacement, award in (
                (2, "awardee", NAME.replace("\r\n", "\n"), 610),
                (2, "award_reference", "610", 610),
                (4, "awardee", A_NAME.replace("&amp;", "&AMP;"), 612)):
            with self.subTest(field=field, award=award):
                rows = [json.loads(b) for b in pristine.splitlines()]
                evt, = [r for r in rows if r["source_sha256"] == sha256(self.a)
                        and r["source_record_number"] == str(n)]
                evt["values"][field] = replacement
                p.write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf-8")
                leads = {l["case_id"]: l["comparison_keys"] for l in report(self.two)["leads"]}
                self.assertEqual(leads, original_report)
                self.check(self.two, self.a, locator(award, self.a, n), "mismatch")

    def test_only_actual_lead_observations_can_match(self):
        alias, _ = self.fx.stage(self.one, self.a, "alone-with-alias", "2027Q2")
        ambiguous = self.fx.source("unsupported.csv", row("610", "12345"))
        vetoed, _ = self.fx.stage(self.two, ambiguous, "with-veto", "2027Q2")
        conflict = self.fx.source("inconsistent.csv", row("610", "North"), row("610", "South"))
        split, _ = self.fx.stage(self.two, conflict, "inconsistent", "2027Q2")
        missing = self.fx.source("missing.csv", row("610", "N.A."))
        missing_stage, _ = self.fx.stage(self.two, missing, "placeholder", "2027Q2")
        for stage in (alias, vetoed, split):
            self.check(stage, self.a, self.loc, "mismatch")
        self.check(self.base, self.a, self.loc, "unavailable")
        self.check(self.two, self.a, locator(611, self.a, 3), "mismatch")
        self.check(missing_stage, missing, locator(610, missing, 1, "2027Q2"), "mismatch")
        self.check(missing_stage, self.a, self.loc, "matched",
                   {"award_reference": " 00610 ", "awardee": NAME})

    def test_strict_typed_locator_schema_rejects_mixed_audit_fields(self):
        base = self.loc
        tender = "philgeps:tender:610"
        edits = (
            {"schema_version": True}, {"audit": "source_amount_conflict_audit"},
            {"selection_key": base["case_id"] + "|awardee"},
            {"case_id": tender, "selection_key": tender}, {"case_id": "philgeps:award:0610"},
            {"field": "awardee_name"}, {"fields": ["awardee", "award_reference"]},
            {"fields": ["award_reference", "bid_reference"]}, {"candidate_case_id": tender},
            {"field": ["awardee"]}, {"source_record_number": 2}, {"source_record_number": "02"},
            {"source_sha256": "F"*64}, {"source_release": "2027Q0"},
            {"dashboard_snapshot_id": "F"*64}, {"raw_awardee": NAME},
        )
        before = fingerprint(self.root)
        for loc in [{**base, **edit} for edit in edits] + [
                {k: v for k, v in base.items() if k != key} for key in base]:
            with self.subTest(keys=tuple(loc)), self.assertRaises(ValueError):
                verify_source_row(self.two, self.a, loc)
        self.assertEqual(fingerprint(self.root), before)

    def test_pinned_unicode_policy_on_new_route_only(self):
        # Give the same original row two other genuine source comparisons so the
        # compatibility assertion verifies matched cells, not a generic "no lead".
        other = self.fx.source("also-changed.csv", {
            **row("610", "South Reed Works"), "Bid Reference No.": "530",
            "Contract Amount": "15000.01"})
        stage, _ = self.fx.stage(self.one, other, "all-three")
        money = {**self.loc, "audit": "source_amount_conflict_audit",
                 "field": "contract_amount_php", "fields": ["award_reference", "contract_amount_php"],
                 "selection_key": self.loc["case_id"] + "|contract_amount_php"}
        bid = {k: v for k, v in self.loc.items() if k != "field"}
        bid.update(audit="award_bid_reference_audit", candidate_case_id="philgeps:tender:610",
                   fields=["award_reference", "bid_reference"])
        before = fingerprint(self.root)
        with patch("unicodedata.unidata_version", "16.0.0"):
            with self.assertRaises(ValueError):
                verify_source_row(stage, self.a, self.loc)
            self.check(stage, self.a, money, "matched",
                       {"award_reference": " 00610 ", "contract_amount_php": "15000.00"})
            self.check(stage, self.a, bid, "matched",
                       {"award_reference": " 00610 ", "bid_reference": "610"})
        self.assertEqual(fingerprint(self.root), before)

    def test_bom_tsv_and_windows_fallback_keep_decoded_awardee_spelling(self):
        # The source header is UTF-8 with BOM, and a selected cell has a lone
        # Windows-1252 byte mixed with valid UTF-8. Do not decode the whole
        # field as Windows-1252, which would damage the originally valid text.
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=[k for k in staging.COLUMNS if k != "Calendar Type"],
                                delimiter="\t")
        writer.writeheader()
        writer.writerow(row("61", "Caf\u00e9 Foo [NYE]"))
        path = self.root / "mixed.dat"
        path.write_bytes(b"\xef\xbb\xbf" + stream.getvalue().encode().replace(b"[NYE]", b"\xf1"))
        a, _ = self.fx.stage(self.base, path, "mixed-stage")
        other = self.fx.source("other.csv", row("61", "Different Name"))
        both, _ = self.fx.stage(a, other, "mixed-pair", "2027Q1")
        self.check(both, path, locator(61, path, 1), "matched",
                   {"award_reference": "61", "awardee": "Caf\u00e9 Foo \u00f1"})
