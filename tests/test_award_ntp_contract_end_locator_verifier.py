"""Exact original-scope replay for a recorded Award NTP/end-date chronology lead."""
import copy
import csv
import json
from shutil import copytree
import unittest
from types import SimpleNamespace

import test_refresh_official as fx
from refresh_official import COLUMNS, HEADER_ALIASES, date_from_source
from source_observations import OBSERVATIONS_FILE, sha256
from source_row_verifier import verify_source_row
from test_award_ntp_contract_end_chronology_audit import record, D19, D20, D21, D22, NTP, END, STATUS
from test_source_row_verifier import fingerprints
from tools.audit_award_ntp_contract_end_chronology import report


AUDIT = "award_ntp_contract_end_chronology_audit"
CASE = "philgeps:award:601"
OLD, LATER, ALIAS = "2026Q4", "2027Q1", "2027Q2"
PRIVATE = "DO_NOT_EMIT_UNSELECTED_SYNTHETIC_TITLE_OR_PATH"
FIELDS = {
    "award_reference": "Award Reference No.",
    "bid_reference": "Bid Reference No.",
    "award_notice_status": STATUS,
    "notice_to_proceed_date": NTP,
    "contract_end_date": END,
}
NTP_FIELDS = {"award_reference": FIELDS["award_reference"], "award_date": "Award Date",
              "notice_to_proceed_date": NTP}
PUBLICATION_FIELDS = {"award_reference": FIELDS["award_reference"], "award_date": "Award Date",
                      "award_published_date": "Published Date(Award)"}


def locator(source, row=2, release=OLD, case=CASE, audit=AUDIT, fields=FIELDS):
    return {"schema_version": 1, "source_system": "philgeps_quarterly", "audit": audit,
            "case_id": case, "selection_key": case, "source_release": release,
            "source_sha256": sha256(source), "source_record_number": str(row), "fields": list(fields)}


def literal_cells(source, row, fields=FIELDS):
    with source.open(encoding="utf-8-sig", newline="") as handle:
        raw = list(csv.DictReader(handle))[row - 1]
    return {k: raw[h] for k, h in fields.items()}


def fixture(owner):
    f = fx.RefreshSnapshotTests()
    f.setUp()
    owner.addClassCleanup(f.doCleanups)
    base = f.fixture_base()
    # A different buyer's same Award has a counterexample and spans two physical
    # lines. It must never veto the retained buyer's exact Award scope.
    a = f.source(PRIVATE + ".csv",
        record("601", D19, D22, bid="601", status="Cancel",
               **{"Procuring Entity (PE)": "OTHER BUYER", "Award Title": PRIVATE + '\r\n"Quoted field"'}),
        record(" 00601 ", "21/10/2026 8:05 AM", " 20/10/2026 ", bid=" 000601 "),
        record("601", "21/10/2026 23:59", D20, bid="601"),
        record("601", "", "", bid="", **{"Award Title": PRIVATE}),
        fx.source_fields("601", **{"Bid Notice Status": "Cancel", "Award Reference No.": "",
                                  "Notice to Proceed Date": D19, "Contract End Date": D22}),
        record("602", D21, D21, bid="601", **{"Award Date": D22, "Published Date(Award)": D20}),
        record("603", D21, D20, bid="601"))
    b = f.source("later.csv", record("601", D21, D20, bid="601"),
                 record("601", "", D20, bid="601"),
                 record("604", D21, D22, bid="601"))
    first, _ = f.stage(base, a, "first", OLD)
    second, _ = f.stage(first, b, "second", LATER)
    aliased, _ = f.stage(second, a, "alias", ALIAS)
    return SimpleNamespace(f=f, root=f.root, base=base, a=a, b=b, first=first, second=second, aliased=aliased)


def archive_path(stage):
    return stage / "official" / OBSERVATIONS_FILE


def manifest_path(stage):
    return stage / "official" / "provenance.json"


def editions(stage):
    return json.loads(manifest_path(stage).read_text(encoding="utf-8"))


def rows(stage):
    return [json.loads(line) for line in archive_path(stage).read_bytes().splitlines()]


def save_rows(stage, observations):
    archive_path(stage).write_bytes("".join(json.dumps(o) + "\n" for o in observations).encode("ascii"))


def save_manifest(stage, manifest):
    manifest_path(stage).write_bytes(json.dumps(manifest).encode("ascii"))


def cited(report_doc, request):
    return any(lead["case_id"] == request["case_id"] and
               any(all(o[k] == request[k] for k in
                       ("source_release", "source_sha256", "source_record_number"))
                   for o in lead["observations"]) for lead in report_doc["leads"])


class AwardNtpContractEndLocatorVerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.x = fixture(cls)

    def expect(self, stage, source, loc, status, cells=None):
        before = copy.deepcopy(loc)
        result = verify_source_row(stage, source, loc)
        self.assertEqual(result, {"schema_version": 1, "status": status,
                                  **({"cells": cells} if cells is not None else {})})
        self.assertEqual(before, loc)
        if cells is not None:
            self.assertEqual(list(result["cells"]), list(cells))
        for forbidden in (PRIVATE, "OTHER BUYER", "Fictional Supplier", str(self.x.root)):
            self.assertNotIn(forbidden, json.dumps(result, ensure_ascii=False))

    def test_logical_row_original_alias_and_distinct_scope(self):
        x = self.x
        renamed = x.root / "renamed-original.tsv"
        renamed.write_bytes(x.a.read_bytes())
        with x.a.open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            self.assertEqual(next(reader)["Award Reference No."], "601")
            self.assertEqual(reader.line_num, 3)
            self.assertEqual(next(reader)["Award Reference No."], " 00601 ")
            self.assertEqual(reader.line_num, 4)
        cells = {"award_reference": " 00601 ", "bid_reference": " 000601 ",
                 "award_notice_status": "Posted", "notice_to_proceed_date": "21/10/2026 8:05 AM",
                 "contract_end_date": " 20/10/2026 "}
        self.assertEqual(literal_cells(x.a, 2), cells)
        before = fingerprints(x.root)
        for stage, source, release in ((x.first, x.a, OLD), (x.second, x.a, OLD),
                                        (x.aliased, renamed, ALIAS)):
            for row in (2, 3):
                request = {**locator(x.a, row, release), "dashboard_snapshot_id": "e"*64}
                self.assertTrue(cited(report(stage), request))
                self.expect(stage, source, request, "matched", literal_cells(x.a, row))
        self.expect(x.aliased, x.b, locator(x.b, 1, LATER), "matched", literal_cells(x.b, 1))
        self.expect(x.aliased, x.a, locator(x.a, 7, case="philgeps:award:603"), "matched", literal_cells(x.a, 7))
        self.expect(x.first, x.a, locator(x.a, release=ALIAS), "mismatch")
        self.expect(x.base, x.a, locator(x.a), "unavailable")
        for row in (1, 4, 5, 6, 7, 99):
            self.expect(x.aliased, x.a, locator(x.a, row), "mismatch")
        for row in (2, 3):
            self.expect(x.aliased, x.b, locator(x.b, row, LATER), "mismatch")
        self.assertEqual(fingerprints(x.root), before)

    def test_prior_award_ntp_and_publication_routes_keep_their_own_literal_fields(self):
        x = self.x
        # Award 602 on the same recorded Bid has an equal NTP/end date but
        # qualifies independently under both older Award date comparisons.
        for audit_name, fields in (("award_ntp_chronology_audit", NTP_FIELDS),
                                   ("award_publication_chronology_audit", PUBLICATION_FIELDS)):
            self.expect(x.aliased, x.a,
                        locator(x.a, 6, case="philgeps:award:602", audit=audit_name, fields=fields),
                        "matched", literal_cells(x.a, 6, fields))
        self.expect(x.aliased, x.a, locator(x.a, 6, case="philgeps:award:602"), "mismatch")
        with self.assertRaises(ValueError):
            verify_source_row(x.aliased, x.a, locator(x.a, 5, case="philgeps:tender:601"))

    def test_exact_whole_original_digest_and_edition_metadata(self):
        x = self.x
        request = locator(x.a)
        replacement = x.root / "same-length-original.csv"
        altered = x.a.read_bytes().replace(PRIVATE.encode(), PRIVATE.lower().encode())
        self.assertEqual(len(altered), x.a.stat().st_size)
        replacement.write_bytes(altered)
        self.assertNotEqual(sha256(replacement), sha256(x.a))
        for source, loc in ((replacement, request), (x.b, request),
                            (x.a, {**request, "source_sha256": sha256(x.b)}),
                            (x.a, {**request, "source_release": LATER})):
            self.expect(x.aliased, source, loc, "mismatch")
        self.expect(x.aliased, x.root / "missing-original.csv", request, "unavailable")
        bad = copytree(x.first, x.root / "wrong-source-byte-count")
        pristine = editions(bad)
        for field, value in (("source_bytes", x.a.stat().st_size+1), ("column_separator", "tab"),
                             ("character_encoding", "different-encoding")):
            manifest = copy.deepcopy(pristine)
            selected, = [m for m in manifest["files"] if m["source_sha256"] == sha256(x.a)]
            selected[field] = value
            save_manifest(bad, manifest)
            self.assertTrue(cited(report(bad), request))
            self.expect(bad, x.a, request, "mismatch")

    def test_original_header_attestation_known_alias_extra_and_conflicting_alias(self):
        x = self.x
        raw = record("701", D21, D20, bid="701")
        # Supported header alias and one absent optional column; audited five
        # headings remain literal and present in the supplied file.
        headings = [HEADER_ALIASES.get(h, h) for h in COLUMNS if h != "Calendar Type"]
        values = {HEADER_ALIASES.get(h, h): v for h, v in raw.items() if h != "Calendar Type"}
        source = fx.csv_file(x.root / "recognized-layout.csv", headings, [values])
        stage, _ = x.f.stage(x.base, source, "recognized-layout", OLD)
        genuine = locator(source, 1, case="philgeps:award:701")
        self.expect(stage, source, genuine, "matched", literal_cells(source, 1))
        alias, _ = x.f.stage(stage, source, "recognized-alias", ALIAS)
        self.expect(alias, source, locator(source, 1, ALIAS, "philgeps:award:701"),
                    "matched", literal_cells(source, 1))
        for name in ("raw_field_count", "unavailable_optional_fields"):
            stale = editions(alias)
            entry, = [m for m in stale["files"] if m["release"] == ALIAS]
            entry.pop(name)
            path = copytree(alias, x.root / ("unattested-" + name))
            save_manifest(path, stale)
            self.assertFalse(cited(report(path), genuine))
            self.expect(path, source, genuine, "mismatch")

        # One unaccounted date heading or a simultaneously present recognized
        # alias cannot be made safe simply by forging the staged width.
        for count, heading in enumerate(("Contract End Date (Alternate)", HEADER_ALIASES["Funding Source"])):
            source = fx.csv_file(x.root / ("unknown-header-%d.csv" % count), [*COLUMNS, heading],
                                 [{**raw, heading: D22}])
            stage, _ = x.f.stage(x.base, source, "unknown-header-%d" % count, OLD)
            request = locator(source, 1, case="philgeps:award:701")
            self.assertFalse(cited(report(stage), request))
            self.expect(stage, source, request, "mismatch")
            manifest = editions(stage)
            entry, = [m for m in manifest["files"] if m["source_sha256"] == sha256(source)]
            entry["raw_field_count"] -= 1
            save_manifest(stage, manifest)
            self.assertTrue(cited(report(stage), request))
            self.expect(stage, source, request, "mismatch")

    def test_conflicting_or_incomplete_rows_never_stitch_and_relabel(self):
        x = self.x
        source = x.f.source("vetoes.csv",
            record("711", D21, ""), record("711", "", D20),
            record("712", D21, D20), record("712", D22, ""),
            record("713", D21, D20), record("713", "", "31/02/2026"),
            record("714", D21, D20), record("714", "", "", bid="bad"),
            record("715", D21, D20), record("715", "", "", status="Cancel"),
            record("716", D21, D20), record("716", "", "", bid="901"),
            record("717", D21, D20), record("717", "", "", status=""),
            record("718", D21, D20), record("718", "n/a", "-", bid="0"))
        stage, _ = x.f.stage(x.base, source, "vetoes", OLD)
        doc = report(stage)
        self.assertEqual([l["case_id"] for l in doc["leads"]], ["philgeps:award:718"])
        for n in range(1, 17):
            ref = str(711 + (n-1)//2)
            loc = locator(source, n, case="philgeps:award:"+ref)
            correct = n == 15
            self.expect(stage, source, loc, "matched" if correct else "mismatch",
                        literal_cells(source, n) if correct else None)

    def test_all_mapped_cells_and_same_award_literal_scope_even_when_lead_unchanged(self):
        x = self.x
        stage = copytree(x.aliased, x.root / "all-fields")
        pristine = rows(stage)
        independent = locator(x.b, 1, LATER)
        baseline = report(stage)
        keys = list(COLUMNS.values())
        self.assertEqual(len(keys), 37)
        # Non-cited partial same-Award sibling; every original mapped cell is
        # part of this verification, not just the five cells being returned.
        sibling = next(e for e in pristine if e["source_release"] == OLD and
                       e["source_record_number"] == "4" and e["source_sha256"] == sha256(x.a))
        edits = {"buyer": sibling["values"]["buyer"].lower(),
                 "award_reference": "000601", "bid_reference": "000601",
                 "notice_to_proceed_date": D21, "contract_end_date": D20,
                 "award_notice_status": "Cancel", "published_date": D19, "award_published_date": D19}
        for key in keys:
            with self.subTest(field=key):
                new = copy.deepcopy(pristine)
                targets = [e for e in new if e["source_sha256"] == sha256(x.a)
                           and e["source_record_number"] == "4"]
                self.assertEqual(len(targets), 2)
                replacement = edits.get(key, "altered literal " + key)
                for event in targets:
                    self.assertNotEqual(event["values"][key], replacement)
                    event["values"][key] = replacement
                    if key in event["publication_dates"]:
                        event["publication_dates"][key] = date_from_source(replacement) or None
                    if key == "bid_reference":
                        event["case_ids"]["tender"] = "philgeps:tender:601"
                save_rows(stage, new)
                request = locator(x.a)
                if key == "award_notice_status":
                    self.assertFalse(cited(report(stage), request))
                else:
                    self.assertTrue(cited(report(stage), request), key)
                before = fingerprints(stage)
                self.expect(stage, x.a, request, "mismatch")
                self.expect(stage, x.a, locator(x.a, release=ALIAS), "mismatch")
                self.assertEqual(fingerprints(stage), before)
                self.expect(stage, x.a, locator(x.a, 7, case="philgeps:award:603"),
                            "matched", literal_cells(x.a, 7))
                if key != "award_notice_status":
                    # Independently supplied other digest is not certified or
                    # disproved by this original's scope mismatch.
                    self.expect(stage, x.b, independent, "matched", literal_cells(x.b, 1))
        save_rows(stage, pristine)
        self.assertEqual(report(stage), baseline)
        self.expect(stage, x.a, locator(x.a), "matched", literal_cells(x.a, 2))

    def test_same_award_sibling_omitted_reassigned_or_relocated_can_manufacture_apparent_lead(self):
        x = self.x
        # Pose several independently broken Award scopes. Only by removing or
        # changing a disqualifying sibling can a staged lead be manufactured.
        source_rows = [record("801", D19, D22, status="Cancel",
                              **{"Procuring Entity (PE)": "OTHER BUYER", "Award Title": PRIVATE})]
        variants = [
            ("801", record("801", D22, ""), "day"),
            ("802", record("802", "", "31/02/2026"), "end"),
            ("803", record("803", "", "", bid="broken"), "bid"),
            ("804", record("804", "", "", bid="902"), "reassign"),
            ("805", record("805", "", "", status="Cancel"), "relocate"),
            ("806", record("806", "", "", status=""), "omit"),
        ]
        for ref, sibling, _ in variants:
            source_rows.extend((record(ref, D21, D20), sibling))
        source_rows.append(record("807", D21, D20))
        source = x.f.source("forged-scope.csv", *source_rows)
        stage, _ = x.f.stage(x.base, source, "veto-source", OLD)
        alias, _ = x.f.stage(stage, source, "veto-alias", ALIAS)
        pristine, manifest = rows(alias), editions(alias)
        stage = copytree(alias, x.root / "forged-veto-scope")
        digest = sha256(source)
        for i, (ref, _, kind) in enumerate(variants):
            row = 2 + i*2
            request = locator(source, row, case="philgeps:award:"+ref)
            self.assertFalse(cited(report(alias), request))
            self.expect(alias, source, request, "mismatch")
            altered = copy.deepcopy(pristine)
            targets = [e for e in altered if e["source_sha256"] == digest
                       and e["source_record_number"] == str(row+1)]
            self.assertEqual(len(targets), 2)
            for event in targets:
                if kind == "day":
                    event["values"]["notice_to_proceed_date"] = D21
                elif kind == "end":
                    event["values"]["contract_end_date"] = D20
                elif kind == "bid":
                    event["values"]["bid_reference"] = "900"
                    event["case_ids"]["tender"] = "philgeps:tender:900"
                elif kind == "reassign":
                    event["values"]["award_reference"] = "9804"
                    event["case_ids"]["award"] = "philgeps:award:9804"
                elif kind == "relocate":
                    event["values"]["award_notice_status"] = "Posted"
                    event["source_record_number"] = "1"
                else:
                    altered.remove(event)
            changed_manifest = copy.deepcopy(manifest)
            if kind == "omit":
                # Hiding a row behind matching staged row counts is still
                # inconsistent with the independently decoded original.
                for entry in changed_manifest["files"]:
                    if entry["source_sha256"] == digest:
                        entry["count"]["tagum_line_item_rows"] -= 1
            save_manifest(stage, changed_manifest)
            save_rows(stage, altered)
            doc = report(stage)
            for release in (OLD, ALIAS):
                request = locator(source, row, release, "philgeps:award:"+ref)
                self.assertTrue(cited(doc, request), kind)
                self.expect(stage, source, request, "mismatch")
            if kind != "omit":
                self.expect(stage, source, locator(source, len(source_rows), case="philgeps:award:807"),
                            "matched", literal_cells(source, len(source_rows)))

    def test_other_award_same_bid_tender_and_other_digest_are_not_returned_or_claimed(self):
        x = self.x
        stage = copytree(x.aliased, x.root / "outside-scope")
        values = rows(stage)
        for event in values:
            if (event["source_sha256"] == sha256(x.a) and event["source_record_number"] in ("5","6","7")
                    or event["source_sha256"] == sha256(x.b) and event["source_record_number"] == "2"):
                event["values"]["award_title"] = PRIVATE + " altered elsewhere"
        save_rows(stage, values)
        self.assertEqual(report(stage), report(x.aliased))
        self.expect(stage, x.a, locator(x.a), "matched", literal_cells(x.a, 2))
        self.expect(stage, x.b, locator(x.b, 1, LATER), "mismatch")
        self.expect(stage, x.a, locator(x.a, 7, case="philgeps:award:603"), "mismatch")

    def test_corrupt_alias_manifest_archive_and_exact_schema_are_errors(self):
        x = self.x
        bad = copytree(x.aliased, x.root / "damaged")
        pristine = rows(bad)
        manifest = editions(bad)
        index = next(i for i,e in enumerate(pristine) if e["source_release"] == ALIAS
                     and e["source_sha256"] == sha256(x.a) and e["source_record_number"] == "4")
        for alter in ("cells", "typed", "buyer", "anchor", "missing", "duplicate", "field"):
            with self.subTest(alter=alter):
                damaged = copy.deepcopy(pristine)
                event = damaged[index]
                if alter == "cells":
                    event["values"]["award_title"] = PRIVATE + " inconsistent alias"
                elif alter == "typed":
                    event["case_ids"]["award"] = "philgeps:tender:601"
                elif alter == "buyer":
                    event["values"]["buyer"] = "OTHER BUYER"
                elif alter == "anchor":
                    event["source_record_number"] = "04"
                elif alter == "missing":
                    damaged.pop(index)
                elif alter == "duplicate":
                    damaged.append(event)
                else:
                    event["values"]["extra"] = PRIVATE
                save_rows(bad, damaged)
                with self.assertRaises(ValueError):
                    verify_source_row(bad, x.a, locator(x.a))
        save_rows(bad, pristine)
        save_manifest(bad, {**manifest, "evidence_schema_version": True})
        with self.assertRaises(ValueError):
            verify_source_row(bad, x.a, locator(x.a))
        save_manifest(bad, manifest)
        archive_path(bad).unlink()
        with self.assertRaises((ValueError, FileNotFoundError)):
            verify_source_row(bad, x.a, locator(x.a))

    def test_strict_metadata_only_locator_shape_and_safe_explicit_paths(self):
        x = self.x
        valid = locator(x.a)
        alternatives = [{"schema_version": True}, {"source_system": "dpwh"}, {"audit": "award_ntp_chronology_audit"},
                        {"raw_award_reference": PRIVATE}, {"candidate_case_id": "philgeps:tender:601"},
                        {"source_record_number": 2}, {"source_record_number": "02"}, {"source_record_number": "0"},
                        {"source_release": "2027Q0"}, {"source_sha256": valid["source_sha256"].upper()},
                        {"dashboard_snapshot_id": "F"*64}, {"selection_key": "philgeps:award:0601"},
                        {"selection_key": CASE+"|award_notice_status"}, {"fields": list(FIELDS)[::-1]},
                        {"fields": list(FIELDS)[:-1]}, {"fields": [*FIELDS, "buyer"]},
                        {"fields": [*FIELDS][:-1] + ["award_date"]}, {"field": "notice_to_proceed_date"},
                        {"case_id": "philgeps:tender:601", "selection_key": "philgeps:tender:601"},
                        {"case_id": "philgeps:award:0601", "selection_key": "philgeps:award:0601"}]
        for obj in ([{**valid, **v} for v in alternatives] +
                    [{k:v for k,v in valid.items() if k != drop} for drop in valid]):
            with self.subTest(obj=obj), self.assertRaises(ValueError):
                verify_source_row(x.aliased, x.a, obj)
        for stage, original in ((x.aliased, "https://invalid.example/" + PRIVATE),
                                ("https://invalid.example/" + PRIVATE, x.a),
                                (x.aliased, "//invalid-server/explicit.csv"),
                                (x.aliased, str(x.root / ".." / x.root.name / x.a.name)),
                                (str(x.aliased / ".." / x.aliased.name), x.a),
                                (x.aliased, x.root)):
            with self.subTest(stage=stage, source=original), self.assertRaises((ValueError, OSError)):
                verify_source_row(stage, original, valid)


if __name__ == "__main__":
    unittest.main()
