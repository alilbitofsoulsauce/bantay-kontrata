"""Exact source-row replay for Award publication chronology. All inputs are synthetic."""
import csv
import json
from shutil import copytree
import unittest

import test_refresh_official as staging
from test_award_publication_chronology_audit import D10, D11, D19, D20, PUB, row
from test_source_row_verifier import fingerprints
from source_observations import OBSERVATIONS_FILE, sha256
from source_row_verifier import verify_source_row
from tools.audit_award_publication_chronology import report


FIELDS = ("award_reference", "award_date", "award_published_date")
AUDIT = "award_publication_chronology_audit"
Q4, Q1, Q2 = "2026Q4", "2027Q1", "2027Q2"
TRIPLES = {2: (" 00503 ", D20 + " 12:05 AM", " " + D19 + " 23:59:59 "),
           3: ("503", D20, D19)}


def locator(original, ordinal=2, award="503", release=Q4, **context):
    case = "philgeps:award:" + award
    return dict(schema_version=1, source_system="philgeps_quarterly", audit=AUDIT,
                case_id=case, selection_key=case, fields=list(FIELDS), source_release=release,
                source_record_number=str(ordinal), source_sha256=sha256(original), **context)


class AwardPublicationLocatorVerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.fx, cls.root, cls.base = fx, fx.root, fx.fixture_base()
        cls.src = fx.source(
            "original.csv",
            row("503", D20, D19, **{"Procuring Entity (PE)": "OTHER BUYER",
                                     "Award Title": 'unrelated "quoted"\r\nnational row'}),
            *(row(*triple) for triple in TRIPLES.values()),
            row("501", D10, D11), row("502", D20, ""), row("504", D20, D19),
            row("505", D20 + " 23:00", D20 + " 08:00"), row("506", D20, ""),
            row("507", D20, D19), row("503", D20, ""),
        )
        cls.other = fx.source("later.csv", row("504", D11, D19), row("506", "", D19))
        cls.one, _ = fx.stage(cls.base, cls.src, "first", Q4)
        cls.two, _ = fx.stage(cls.one, cls.other, "both", Q1)
        cls.alias, _ = fx.stage(cls.two, cls.src, "relabel", Q2)

    def check(self, stage, source, loc, status, raw=None):
        response = {"schema_version": 1, "status": status}
        if raw is not None:
            response["cells"] = dict(zip(FIELDS, raw, strict=True))
        self.assertEqual(verify_source_row(stage, source, loc), response)

    def test_exact_alias_and_logical_record_preserve_three_literals_only(self):
        with self.src.open(encoding="utf-8", newline="") as f:
            csv_rows = csv.DictReader(f)
            lines = [(next(csv_rows)["Award Reference No."], csv_rows.line_num) for _ in range(3)]
        self.assertEqual(lines, [("503", 3), (" 00503 ", 4), ("503", 5)])
        copy = self.root / "identical-renamed-original.dat"
        copy.write_bytes(self.src.read_bytes())
        before = fingerprints(self.root)
        for release in (Q4, Q2):
            for ordinal in (3, 2):
                loc = locator(self.src, ordinal, release=release, dashboard_snapshot_id="ab"*32)
                with self.subTest(release=release, ordinal=ordinal):
                    self.check(self.alias, copy, loc, "matched", TRIPLES[ordinal])
        self.check(self.two, copy, locator(self.src, release=Q2), "mismatch")
        self.assertEqual(fingerprints(self.root), before)

    def test_strict_schema_rejects_other_audits_roles_and_payloads(self):
        loc = locator(self.src)
        bad = [
            {"source_system": "dpwh"}, {"audit": "award_ntp_chronology_audit"},
            {"schema_version": True}, {"source_record_number": True}, {"source_record_number": "02"},
            {"source_record_number": "0"}, {"source_record_number": "ï¼’"}, {"source_release": "2026Q0"},
            {"source_sha256": "a"*63}, {"dashboard_snapshot_id": "A"*64},
            {"selection_key": "philgeps:award:501"}, {"selection_key": loc["case_id"]+"|award_date"},
            {"field": "award_date"}, {"candidate_case_id": "philgeps:tender:503"},
            {"raw_award_published_date": D19}, {"fields": list(reversed(FIELDS))},
            {"fields": list(FIELDS[:2])}, {"fields": list(FIELDS)+["published_date"]},
            {"fields": [*FIELDS[:2], "published_date"]}, {"fields": [*FIELDS[:2], "notice_to_proceed_date"]},
            {"fields": list(FIELDS[1:])+["raw_award_reference"]},
        ]
        bad.extend({"case_id": x, "selection_key": x} for x in
                   ("philgeps:tender:503", "philgeps:award:00503", "philgeps:award:0", loc["case_id"]+"\n"))
        cases = [{**loc, **patch} for patch in bad]
        cases.extend({key: val for key, val in loc.items() if key != missing} for missing in loc)
        for candidate in cases:
            with self.subTest(locator=candidate), self.assertRaises(ValueError):
                verify_source_row(self.two, self.src, candidate)

    def test_current_membership_not_another_award_date_or_merged_projection(self):
        self.check(self.one, self.src, locator(self.src, 6, "504"), "matched", ("504", D20, D19))
        self.check(self.two, self.src, locator(self.src, 9, "507"), "matched", ("507", D20, D19))
        # 501 normal; 502 missing; 504 became ambiguous in Q1; 505 same day;
        # 506 split across editions; 507 a different true lead on the same Tender;
        # row 10 has our exact Award but is missing the Award publication date.
        for src, release, ordinal, award in (
                (self.src, Q4, 1, "503"), (self.src, Q4, 4, "501"), (self.src, Q4, 5, "502"),
                (self.src, Q4, 6, "504"), (self.other, Q1, 1, "504"), (self.src, Q4, 7, "505"),
                (self.src, Q4, 8, "506"), (self.other, Q1, 2, "506"), (self.src, Q4, 9, "503"),
                (self.src, Q4, 2, "507"), (self.src, Q4, 10, "503"), (self.src, Q4, 11, "503"),
                (self.src, Q1, 2, "503")):
            with self.subTest(release=release, row=ordinal, award=award):
                self.check(self.two, src, locator(src, ordinal, award, release), "mismatch")

    def test_wrong_original_and_wrong_metadata_expose_no_cells(self):
        loc = locator(self.src)
        variant = self.root / "same-length-original.csv"
        content = self.src.read_bytes()
        variant.write_bytes(content.replace(b"12:05 AM", b"12:06 AM"))
        self.assertEqual(variant.stat().st_size, self.src.stat().st_size)
        self.assertNotEqual(sha256(variant), loc["source_sha256"])
        resaved = self.root / "lf-only.csv"
        resaved.write_bytes(content.replace(b"\r\n", b"\n"))
        self.assertNotEqual(resaved.stat().st_size, self.src.stat().st_size)
        for original in (variant, resaved, self.other):
            with self.subTest(path=original.name):
                self.check(self.two, original, loc, "mismatch")
        self.check(self.base, self.src, loc, "unavailable")
        self.check(self.two, self.root / "absent.csv", loc, "unavailable")
        stage = copytree(self.one, self.root / "wrong-byte-count")
        path = stage / "official" / "provenance.json"
        manifest = staging.json_file(path)
        ed, = (e for e in manifest["files"] if e["source_sha256"] == loc["source_sha256"])
        ed["source_bytes"] += 1
        path.write_text(json.dumps(manifest), encoding="utf-8")
        self.check(stage, self.src, loc, "mismatch")

    def test_canonical_and_alternate_in_either_order_do_not_authenticate_a_cell(self):
        for i, (extra, after) in enumerate((("Publish Date(Award)", False),
                                              ("Publish Date(Award)", True), ("Last Updated", True))):
            with self.subTest(extra=extra, after=after):
                header = list(staging.COLUMNS)
                header.insert(header.index(PUB) + int(after), extra)
                original = staging.csv_file(self.root / f"dual-{i}.csv", header,
                                            [{**row("503", D20, D19), extra: D11}])
                stage, _ = self.fx.stage(self.one, original, f"dual-{i}", Q1)
                loc = locator(original, 1, release=Q1)
                self.assertNotIn(loc["case_id"], [l["case_id"] for l in report(stage)["leads"]])
                self.check(stage, original, loc, "mismatch")
                self.check(stage, self.src, locator(self.src), "mismatch")
                self.check(stage, self.src, locator(self.src, 9, "507"), "matched", ("507", D20, D19))
                path = stage / "official" / "provenance.json"
                manifest = staging.json_file(path)
                ed, = (e for e in manifest["files"] if e["source_sha256"] == loc["source_sha256"])
                self.assertEqual(ed["raw_field_count"], len(staging.COLUMNS) + 1)
                ed["raw_field_count"] -= 1  # Forge stage header proof, keeping exact original bytes.
                path.write_text(json.dumps(manifest), encoding="utf-8")
                self.assertIn(loc["case_id"], [l["case_id"] for l in report(stage)["leads"]])
                self.check(stage, original, loc, "mismatch")  # Metadata mismatch before ambiguity.

    def test_mapped_optional_layout_and_recognized_heading_alias_are_valid(self):
        # A true absent unrelated optional field is not an extra source heading.
        raw = row("503", D20, D19)
        columns = ["Source of Funds" if h == "Funding Source" else h for h in staging.COLUMNS
                   if h != "Calendar Type"]
        src = staging.csv_file(self.root / "fully-mapped.csv", columns, [raw])
        stage, _ = self.fx.stage(self.base, src, "fully-mapped")
        self.check(stage, src, locator(src, 1), "matched", ("503", D20, D19))
        manifest = stage / "official" / "provenance.json"
        doc = staging.json_file(manifest)
        ed, = (e for e in doc["files"] if e["source_sha256"] == sha256(src))
        self.assertEqual(ed.pop("unavailable_optional_fields"), ["calendar_type"])
        manifest.write_text(json.dumps(doc), encoding="utf-8")
        self.check(stage, src, locator(src, 1), "mismatch")

    def test_tampered_projections_or_same_normalized_different_raw_cells_do_not_match(self):
        stage = copytree(self.two, self.root / "stale-stage")
        archive = stage / "official" / OBSERVATIONS_FILE
        pristine = archive.read_bytes()
        loc = locator(self.src)
        def change(section, key, value):
            rows = [json.loads(line) for line in pristine.splitlines()]
            selected, = (r for r in rows if r["source_release"] == Q4 and r["source_record_number"] == "2")
            self.assertNotEqual(selected[section][key], value)
            selected[section][key] = value
            archive.write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf-8")
        for key in ("published_date", "award_published_date"):
            with self.subTest(derived=key):
                change("publication_dates", key, "2026-10-01")
                with self.assertRaises(ValueError):
                    verify_source_row(stage, self.src, loc)
        for key, replacement in zip(FIELDS, TRIPLES[3], strict=True):
            with self.subTest(raw=key):
                change("values", key, replacement)
                self.assertIn(loc["case_id"], [l["case_id"] for l in report(stage)["leads"]])
                self.check(stage, self.src, loc, "mismatch")
                self.check(stage, self.src, locator(self.src, 3), "matched", TRIPLES[3])
