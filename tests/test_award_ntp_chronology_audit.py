"""Source-row chronology, never a test of what was signed or when work began."""
import copy
import csv
import json
import unittest

import test_refresh_official as staging
from award_ntp_chronology_audit import audit_award_ntp_chronology as audit
from refresh_official import AWARD_FILE, LINE_FILE
from source_observations import OBSERVATIONS_FILE, sha256


D19, D20, D21, D22 = ("19/10/2026", "20/10/2026", "21/10/2026", "22/10/2026")
AWARD, NTP = "Award Date", "Notice to Proceed Date"
PRIVATE = "unrelated private synthetic title"


def record(ref, award, ntp, bid="800", **extra):
    row = staging.award_fields(bid, ref, "3100")
    row.update({AWARD: award, NTP: ntp, "Published Date(Award)": D21,
                "Contract Effectivity Date": D22, "Award Title": PRIVATE})
    row.update(extra)
    return row


def archive(root):
    folder = root / "official"
    with (folder / OBSERVATIONS_FILE).open(encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh]
    return rows, staging.json_file(folder / "provenance.json")["files"]


class NtpChronologyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.fx = fx
        cls.base = fx.fixture_base()
        # A reversed pair in a legacy CSV projection must not seed this source audit.
        projected = cls.base / "official" / LINE_FILE
        with projected.open(encoding="utf-8", newline="") as fh:
            legacy, = csv.DictReader(fh)
        legacy.update(award_date=D21, notice_to_proceed_date=D20)
        staging.csv_file(projected, legacy.keys(), [legacy])

        a = fx.source(
            "ntp-a.csv",
            record("999", D21, D20, **{"Procuring Entity (PE)": "OTHER BUYER", "Award Title": "two\r\nlines"}),
            record(" 00610 ", "21/10/2026 8:05 AM", " 20/10/2026 ", bid="610"),
            record("610", D21, D20, bid="610"),
            record("612", D21, ""),   # Falsely appears reversed after merging with edition B.
            record("613", "21/10/2026 23:59", "21/10/2026 00:01"),
            record("614", D19, D20),  # Both publish and effectivity follow the NTP.
            record("615", "", D20),   # Neither is a substitute for Award Date.
            record("616", D21, D20),  # Another edition has a conflicting complete pair.
            record("617", D21, D20),  # Another edition has a conflicting partial award date.
            record("618", D21, D20),  # Another edition has an invalid explicit NTP.
            record("619", D21, D20),  # Has an invalid explicit Award Date on another row.
            record("620", "", ""),   # Other date roles cannot supply either audited cell.
            record("broken", D21, D20, bid="610"),
            record("621", D21, ""),
            record("622", D19, D20),  # Partial observations agreeing with complete pair.
        )
        b = fx.source(
            "ntp-b.csv",
            record("612", "", D20), record("616", D19, D20), record("617", D19, ""),
            record("618", "", "20/10/2026 OOPS"), record("619", "31/02/2026", ""),
            record("622", D19, ""),
        )
        cls.a, cls.b = a, b
        cls.first, _ = fx.stage(cls.base, a, "first", "2026Q4")
        cls.stage, _ = fx.stage(cls.first, b, "two", "2027Q1")
        cls.alias, _ = fx.stage(cls.stage, a, "alias-a", "2027Q2")

    def test_merged_pairs_do_not_establish_joint_recording(self):
        with (self.stage / "official" / AWARD_FILE).open(encoding="utf-8", newline="") as fh:
            projected = {r["award_reference"]: (r["award_date"], r["notice_to_proceed_date"])
                         for r in csv.DictReader(fh)}
        self.assertEqual(projected["610"], ("2026-10-21", "2026-10-20"))
        self.assertEqual(projected["612"], projected["610"])
        rows, editions = archive(self.stage)
        source_612 = [r["values"] for r in rows if r["case_ids"].get("award") == "philgeps:award:612"]
        self.assertCountEqual([(r["award_date"], r["notice_to_proceed_date"]) for r in source_612],
                              [(D21, ""), ("", D20)])
        before = copy.deepcopy((rows, editions))
        doc = audit(iter(rows), editions)
        self.assertEqual((rows, editions), before)
        self.assertEqual(doc, audit(reversed(rows), editions[::-1]))
        self.assertEqual((doc["schema_version"], doc["status"]), (1, "assessed"))
        # Decoded excludes the non-buyer multiline row. Legacy row is counted but never
        # assessed. One decoded row has a Tender 610 but no valid Award reference.
        self.assertEqual(doc["coverage"], dict(source_rows=21, decoded_rows=20, legacy_rows=1,
                         unusable_award_rows=1, complete_date_rows=10, incomplete_date_rows=9,
                         bound_awards=12, ambiguous_awards=4, assessed_awards=4, unassessed_awards=4))
        lead, = doc["leads"]
        observed_at = next(e["observed_at"] for e in editions if e["source_sha256"] == sha256(self.a))
        observations = [dict(source_release="2026Q4", source_sha256=sha256(self.a),
                             source_record_number=n, observed_at=observed_at, raw_award_reference=ref,
                             raw_award_date=award_day, raw_notice_to_proceed_date=ntp_day)
                        for n, ref, award_day, ntp_day in (("2", " 00610 ", "21/10/2026 8:05 AM", " 20/10/2026 "),
                                                          ("3", "610", D21, D20))]
        self.assertEqual(lead, dict(case_id="philgeps:award:610", award_reference="610",
                                    status="recorded_ntp_before_award", award_date="2026-10-21",
                                    notice_to_proceed_date="2026-10-20", observations=observations))
        for private in (PRIVATE, "Fictional Supplier"):
            self.assertNotIn(private, json.dumps(doc))

    def test_publication_and_effectivity_are_not_substitutes(self):
        source = self.fx.source("ntp-roles.csv",
                                record("710", D19, D20), record("711", "", D20),
                                record("712", D22, "", **{"Contract Effectivity Date": D19}),
                                record("713", "21/10/2026 11:59 PM", "21/10/2026 00:01"))
        stage, _ = self.fx.stage(self.base, source, "roles")
        rows, editions = archive(stage)
        decoded = [e["values"] for e in rows if e["source_sha256"] == sha256(source)]
        self.assertEqual([(v["award_date"], v["notice_to_proceed_date"], v["award_published_date"],
                           v["contract_effectivity_date"]) for v in decoded],
                         [(D19, D20, D21, D22), ("", D20, D21, D22), (D22, "", D21, D19),
                          ("21/10/2026 11:59 PM", "21/10/2026 00:01", D21, D22)])
        doc = audit(rows, editions)
        self.assertEqual((doc["status"], doc["coverage"]["assessed_awards"],
                          doc["coverage"]["unassessed_awards"], doc["leads"]), ("assessed", 2, 2, []))

    def test_missing_only_is_unavailable_and_explicit_invalid_vetoes_complete_pair(self):
        markers = ("", "  n/A  ", "NULL", "na", "-")
        absent = self.fx.source("ntp-missing.csv", *(record(str(800 + i), marker, D20)
                                                     for i, marker in enumerate(markers)))
        missing, _ = self.fx.stage(self.base, absent, "missing")
        doc = audit(*archive(missing))
        self.assertEqual((doc["status"], doc["coverage"]["unassessed_awards"],
                          doc["coverage"]["ambiguous_awards"], doc["leads"]), ("unavailable", 5, 0, []))

        # A recognized missing token does not contradict an intact pair. Unsupported
        # explicit text, even in an otherwise partial row, cannot be silently ignored.
        bad = ("31/02/2026", D21 + " revised", D21 + " 24:00", D21 + " 9:03:61",
               "2026-10-21", "21/10/2026 00:30 AM", "２１/１０/２０２６", "pending")
        partials = [record(str(810 + i), text, "") if i % 2 == 0
                    else record(str(810 + i), "", text) for i, text in enumerate(bad)]
        mixed = self.fx.source("ntp-veto.csv", *(record(str(800 + i), D21, D20) for i in range(5)),
                               *(record(str(810 + i), D21, D20) for i in range(len(bad))), *partials)
        stage, _ = self.fx.stage(missing, mixed, "veto", "2027Q1")
        doc = audit(*archive(stage))
        self.assertEqual((doc["coverage"]["assessed_awards"], doc["coverage"]["ambiguous_awards"],
                          doc["coverage"]["unassessed_awards"]), (5, len(bad), 0))
        self.assertEqual([lead["award_reference"] for lead in doc["leads"]], [str(800+i) for i in range(5)])
        for lead in doc["leads"]:
            self.assertEqual(len(lead["observations"]), 1)

    def test_relabelled_file_preserves_all_anchors_but_not_extra_awards(self):
        doc = audit(*archive(self.alias))
        control = audit(*archive(self.stage))
        for count in ("bound_awards", "assessed_awards", "unassessed_awards", "ambiguous_awards"):
            self.assertEqual(doc["coverage"][count], control["coverage"][count])
        self.assertEqual(doc["coverage"]["decoded_rows"], 34)
        lead, = doc["leads"]
        self.assertEqual([(r["source_release"], r["source_sha256"], r["source_record_number"])
                          for r in lead["observations"]],
                         [(rel, sha256(self.a), n) for rel in ("2026Q4", "2027Q2") for n in ("2", "3")])

    def test_corrupt_source_bindings_do_not_become_zero_assessed(self):
        rows, editions = archive(self.alias)
        i = next(i for i, r in enumerate(rows) if r["source_release"] == "2027Q2"
                 and r["source_record_number"] == "2")
        for path, value in (
                (("source_record_number",), "02"), (("source_record_number",), "999"),
                (("source_record_number",), "1"),  # same row count but different logical row set in alias
                (("source_sha256",), "f"*64), (("observed_at",), "2039-01-01T00:00:00Z"),
                (("value_origin",), "legacy_csv_projection"), (("case_ids", "award"), "philgeps:tender:610"),
                (("case_ids", "tender"), "philgeps:tender:611"), (("values", "buyer"), "OTHER BUYER"),
                (("values", "award_reference"), "610"), (("values", "bid_reference"), "0610"),
                (("values", "award_date"), D21), (("values", "notice_to_proceed_date"), D20)):
            with self.subTest(path=path, value=value):
                altered = copy.deepcopy(rows)
                target = altered[i]
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                with self.assertRaises(ValueError):
                    audit(altered, editions)
        for altered in (rows[:i] + rows[i+1:], rows + [rows[i]]):
            with self.assertRaises(ValueError):
                audit(altered, editions)
        bad_editions = copy.deepcopy(editions)
        alias = next(e for e in bad_editions if e["release"] == "2027Q2")
        alias["count"]["national_records"] += 1
        with self.assertRaises(ValueError):
            audit(rows, bad_editions)
