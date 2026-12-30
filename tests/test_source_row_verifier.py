"""Read-only verification of an exact award/candidate row in a supplied original extract."""
import copy
import csv
import io
import json
from pathlib import Path
from shutil import copyfile
import unittest

import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from source_row_verifier import verify_source_row as verify
from tools.audit_award_bid_references import report


PRIVATE = "NOT A LOCATOR FIELD: private synthetic awardee"
DECOY = "NOT THE CITED BUYER"
CASE = "philgeps:award:9"


def record(award, bid, **extras):
    return {**staging.award_fields(bid, award, "150"), "Awardee Organization Name": PRIVATE, **extras}


def locator(source, bid="20", row="2", release="2026Q4"):
    return {
        "schema_version": 1, "source_system": "philgeps_quarterly", "audit": "award_bid_reference_audit",
        "selection_key": CASE, "case_id": CASE, "candidate_case_id": "philgeps:tender:" + bid,
        "source_release": release, "source_sha256": sha256(source), "source_record_number": row,
        "fields": ["award_reference", "bid_reference"],
    }


def fingerprints(root):
    return {str(p.relative_to(root)): (sha256(p), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


class SourceRowVerifierTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.base = self.fx.fixture_base()

    def set_stages(self, a=None):
        if a is None:
            a = self.fx.source("national.csv",
                record("9", "20", **{"Procuring Entity (PE)": DECOY, "Notice Title": "two\nlines"}),
                record("0009", "00020"), record("20", "9"))
        stage_a, _ = self.fx.stage(self.base, a, "stage-a")
        b = self.fx.source("correction.csv", record("9", "100"), record("20", "09"))
        current, _ = self.fx.stage(stage_a, b, "stage-b")
        return current, a, b

    def check_match(self, result, award, bid):
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["cells"], {"award_reference": award, "bid_reference": bid})
        self.check_private(result)

    def check_private(self, result):
        out = json.dumps(result, ensure_ascii=False)
        for marker in (PRIVATE, DECOY, str(self.fx.root), "national.csv", "correction.csv"):
            self.assertNotIn(marker, out)

    def check_miss(self, result):
        self.assertIn(result["status"], ("unavailable", "mismatch"))
        self.assertNotIn("cells", result)
        self.check_private(result)

    def test_exact_report_anchor_and_logical_national_row_not_line_or_filtered_index(self):
        stage, a, b = self.set_stages()
        packet = report(stage)
        lead, = packet["leads"]
        self.assertEqual(lead["case_id"], CASE)
        anchors = {c["tender_case_id"]: [(o["source_sha256"], o["source_record_number"])
                                        for o in c["observations"]] for c in lead["candidates"]}
        self.assertEqual(anchors, {"philgeps:tender:20": [(sha256(a), "2")],
                                   "philgeps:tender:100": [(sha256(b), "1")]})
        # Logical record 2 starts on physical line 4 and is retained buyer row 1.
        with a.open(encoding="utf-8", newline="") as src:
            reader = csv.DictReader(src)
            self.assertEqual(next(reader)["Procuring Entity (PE)"], DECOY)
            self.assertEqual(reader.line_num, 3)
            self.assertEqual(next(reader)["Award Reference No."], "0009")
            self.assertEqual(reader.line_num, 4)
        renamed = self.fx.root / "different-name.tsv"
        copyfile(a, renamed)
        original = locator(a)
        prior = copy.deepcopy(original)
        before = fingerprints(self.fx.root)
        self.check_match(verify(stage, a, original), "0009", "00020")
        self.check_match(verify(stage, renamed, {**original, "dashboard_snapshot_id": "e" * 64}), "0009", "00020")
        self.check_match(verify(stage, b, locator(b, "100", "1")), "9", "100")
        self.assertEqual(original, prior)
        self.assertEqual(fingerprints(self.fx.root), before)

    def test_valid_locator_shape_cannot_substitute_wrong_bytes_candidate_row_or_edition(self):
        stage, a, b = self.set_stages()
        loc = locator(a)
        changed = self.fx.root / "changed.csv"
        # Same length, file and quarter shape, and still the same two reference cells,
        # but unrelated original data changed. A source match needs the whole digest.
        changed.write_bytes(a.read_bytes().replace(b"Fixture", b"FIXTURE").replace(b"private", b"PRIVaTE"))
        self.assertEqual(changed.stat().st_size, a.stat().st_size)
        self.assertNotEqual(sha256(changed), sha256(a))
        for source, request in [
            (changed, loc), (b, loc), (a, {**loc, "source_record_number": "1"}),
            (a, {**loc, "source_record_number": "4"}), (a, {**loc, "candidate_case_id": "philgeps:tender:100"}),
            (a, {**loc, "source_release": "2027Q1"}), (a, {**loc, "source_sha256": sha256(b)}),
            # Reversed IDs exist elsewhere on a retained row but are not a cited conflict.
            (a, {**loc, "case_id": "philgeps:award:20", "selection_key": "philgeps:award:20",
                 "candidate_case_id":"philgeps:tender:9", "source_record_number":"3"}),
        ]:
            with self.subTest(file=source.name, locator=request):
                self.check_miss(verify(stage, source, request))
        self.check_miss(verify(self.fx.root / "stage-a", a, loc))

    def test_strict_locator_schema_and_audit_field_role_allowlist(self):
        stage, a, _ = self.set_stages()
        loc = locator(a)
        invalid = [{"schema_version": True}, {"schema_version": 2}, {"source_system": "other"},
                   {"audit": "tender_notice_order_audit"}, {"selection_key": "philgeps:award:09"},
                   {"case_id": "philgeps:tender:9"}, {"candidate_case_id": "philgeps:award:20"},
                   {"source_release": "2026Q5"}, {"source_sha256": "F" * 64},
                   {"source_record_number": 2}, {"source_record_number": "02"}, {"source_record_number":"0"},
                   {"fields": ["award_reference", "awardee"]}, {"fields": ["bid_reference"]},
                   {"fields":["bid_reference","award_reference"]}, {"fields": ["bid_reference"]*2},
                   {"dashboard_snapshot_id": "local path"}, {"extra": PRIVATE}]
        for change in invalid:
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify(stage, a, {**loc, **change})
        for key in loc:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                verify(stage, a, {k:v for k,v in loc.items() if k != key})

    def test_original_bom_tab_and_per_cell_cp1252_decoder_no_unselected_column_output(self):
        # UTF-8 BOM and an invalid UTF-8 byte (0xa0) in the selected bid cell:
        # importer fallback gives NBSP and preserves it, unlike errors="ignore".
        a = self.fx.root / "input.txt"
        text = io.StringIO(newline="")
        writer = csv.DictWriter(text, fieldnames=[k for k in staging.COLUMNS if k != "Calendar Type"],
                                delimiter="\t")
        writer.writeheader()
        writer.writerow(record("0009", "00020\N{NO-BREAK SPACE}", **{"Notice Title": "Caf\N{LATIN SMALL LETTER E WITH ACUTE}"}))
        a.write_bytes(b"\xef\xbb\xbf" + text.getvalue().encode("cp1252"))
        stage, _, _ = self.set_stages(a)
        meta = next(e for e in staging.json_file(stage/"official"/"provenance.json")["files"]
                    if e["source_sha256"] == sha256(a))
        self.assertEqual(meta["column_separator"], "tab")
        self.assertIn("calendar_type", meta["unavailable_optional_fields"])
        self.assertEqual(meta["count"]["tagum_cells_with_windows_encoding_fallback"], 2)
        result = verify(stage, a, locator(a, row="1"))
        self.check_match(result, "0009", "00020\N{NO-BREAK SPACE}")
        self.assertNotIn("Caf", json.dumps(result))

    def test_same_canonical_value_in_stage_but_different_original_spelling_is_not_a_match(self):
        stage, a, _ = self.set_stages()
        path = stage/"official"/OBSERVATIONS_FILE
        rows = [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines()]
        row, = [r for r in rows if r["source_sha256"] == sha256(a) and r["source_record_number"] == "2"]
        row["values"]["award_reference"] = "09"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        lead, = report(stage)["leads"]  # still a valid underlying typed case/candidate relationship
        self.assertEqual(lead["case_id"], CASE)
        result = verify(stage, a, locator(a))
        self.check_miss(result)
        self.assertNotIn("00020", json.dumps(result))

    def test_optional_withholding_receipt_absent_is_valid_but_malformed_is_rejected(self):
        stage, a, _ = self.set_stages()
        loc = locator(a)
        receipt = stage/"official"/"scoring_exclusions.json"
        self.assertTrue(receipt.is_file())
        self.check_match(verify(stage, a, loc), "0009", "00020")
        receipt.unlink()
        before = fingerprints(self.fx.root)
        self.check_match(verify(stage, a, loc), "0009", "00020")
        self.assertEqual(fingerprints(self.fx.root), before)
        # The withholding declaration is optional, but a corrupt supplied
        # document must not silently be treated as an absent declaration.
        for payload in (b'{"private":"' + PRIVATE.encode() + b'",',
                        json.dumps([PRIVATE]).encode(),
                        b'{"schema_version":1,"schema_version":1}',
                        b'{"schema_version":NaN}'):
            with self.subTest(payload=payload):
                receipt.write_bytes(payload)
                before = fingerprints(self.fx.root)
                with self.assertRaises(ValueError) as err:
                    verify(stage, a, loc)
                self.assertNotIn(PRIVATE, str(err.exception))
                self.assertNotIn(str(receipt), str(err.exception))
                self.assertEqual(fingerprints(self.fx.root), before)

    def test_legacy_unavailable_and_alias_is_one_file_not_independent_confirmation(self):
        stage, a, _ = self.set_stages()
        loc = locator(a)
        legacy = verify(self.base, a, loc)
        self.assertEqual(legacy["status"], "unavailable")
        self.check_miss(legacy)
        replay, _ = self.fx.stage(stage, a, "replay", "2027Q1")
        self.check_match(verify(replay, a, {**loc, "source_release": "2027Q1"}), "0009", "00020")
        path = replay/"official"/OBSERVATIONS_FILE
        rows = [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines()]
        row, = [r for r in rows if r["source_release"] == "2027Q1" and r["source_record_number"] == "2"]
        row["values"]["bid_reference"] = "020"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        with self.assertRaises(ValueError):
            verify(replay, a, loc)


if __name__ == "__main__":
    unittest.main()
