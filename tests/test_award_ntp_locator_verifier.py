"""Original extract replay for the three Award/NTP chronology cells. Synthetic stages only."""
import csv
import json
from pathlib import Path
from shutil import copytree
import subprocess
import sys
import unittest

import test_refresh_official as staging
from test_award_ntp_chronology_audit import D19, D20, D21, D22, PRIVATE, record
from test_source_row_verifier import fingerprints
from source_observations import OBSERVATIONS_FILE, sha256
from source_row_verifier import verify_source_row
from tools.audit_award_ntp_chronology import report


FIELDS = ["award_reference", "award_date", "notice_to_proceed_date"]
TRIPLES = {
    2: (" 00610 ", "21/10/2026 8:05 AM", " 20/10/2026 "),
    3: ("610", D21, "20/10/2026 23:59"),
}
BATCH = Path(__file__).resolve().parents[1] / "tools" / "verify_source_rows.py"


def locator(source, ordinal, award="610", release="2026Q4", **context):
    case = "philgeps:award:" + award
    return {"schema_version": 1, "source_system": "philgeps_quarterly",
            "audit": "award_ntp_chronology_audit", "case_id": case, "selection_key": case,
            "fields": list(FIELDS), "source_release": release, "source_sha256": sha256(source),
            "source_record_number": str(ordinal), **context}


class AwardNtpLocatorVerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.root, cls.base = fx.root, fx.fixture_base()
        cls.a = fx.source("national.csv",
            record("610", D21, D20, **{"Procuring Entity (PE)": "OTHER BUYER",
                                       "Notice Title": 'unrelated "quoted"\r\nnational row'}),
            *(record(*triple, bid="610") for triple in TRIPLES.values()),
            record("612", D21, ""),                    # Another edition supplies only the NTP.
            record("613", D21, D20),                   # A partial conflicting edition vetoes it.
            record("614", D19, D20),                   # Award publication follows NTP, not Award Date.
            record("615", D22, "", **{"Contract Effectivity Date": D19}),
            record("616", "", D20),                    # Neither effectivity nor publication is Award Date.
            record("617", D21 + " 23:59", D21 + " 00:01"),
            record("610", D21, "", bid="610"))         # Same award, not a complete observation.
        cls.b = fx.source("another-edition.csv", record("612", "", D20), record("613", D19, ""),
                          record("610", D21, D20, bid="850",
                                 **{"Contract Amount": "3200", "Awardee Organization Name": "Other Fictional Works"}))
        cls.first, _ = fx.stage(cls.base, cls.a, "first")
        cls.stage, _ = fx.stage(cls.first, cls.b, "both", "2027Q1")
        cls.alias, _ = fx.stage(cls.stage, cls.a, "alias", "2027Q2")

    def check(self, stage, source, loc, status, cells=None):
        expected = {"schema_version": 1, "status": status}
        if cells is not None:
            expected["cells"] = cells
        before = fingerprints(self.root)
        self.assertEqual(verify_source_row(stage, source, loc), expected)
        self.assertEqual(fingerprints(self.root), before)

    def test_batch_reverse_order_uses_own_logical_national_row_and_literal_triple(self):
        with self.a.open(encoding="utf-8", newline="") as f:
            rd = csv.DictReader(f)
            self.assertEqual([(next(rd)["Award Reference No."], rd.line_num) for _ in range(3)],
                             [("610", 3), (" 00610 ", 4), ("610", 5)])
        lead, = report(self.alias)["leads"]
        self.assertEqual((lead["case_id"], lead["award_date"], lead["notice_to_proceed_date"]),
                         ("philgeps:award:610", "2026-10-21", "2026-10-20"))
        expected_anchors = [(rel, sha256(self.a), str(n)) for rel in ("2026Q4", "2027Q2") for n in (2, 3)]
        expected_anchors.append(("2027Q1", sha256(self.b), "3"))
        self.assertCountEqual([(o["source_release"], o["source_sha256"], o["source_record_number"])
                               for o in lead["observations"]], expected_anchors)
        # Reverse order, then a byte-identical renamed original under an alternate release label.
        renamed = self.root / "renamed-original.dat"
        renamed.write_bytes(self.a.read_bytes())
        args, expected = ["--stage-dir", str(self.alias)], []
        for i, (ordinal, release, original) in enumerate(((3, "2026Q4", self.a), (2, "2026Q4", self.a),
                                                          (3, "2027Q2", renamed)), 1):
            loc = locator(original, ordinal, release=release, dashboard_snapshot_id="a"*64)
            p = self.root / f"pair-{i}.json"
            p.write_text(json.dumps(loc), encoding="utf-8")
            args += ["--pair", str(p), str(original)]
            expected.append({"index": i, "locator": loc, "status": "matched",
                             "cells": dict(zip(FIELDS, TRIPLES[ordinal], strict=True))})
        before = fingerprints(self.root)
        proc = subprocess.run([sys.executable, "-I", "-B", str(BATCH), *args], cwd=self.root,
                              capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        self.assertEqual(json.loads(proc.stdout), {"schema_version": 1, "results": expected})
        self.assertNotIn(PRIVATE, proc.stdout)
        self.assertEqual(fingerprints(self.root), before)

    def test_original_required_wrong_file_digest_resave_and_ordinal_do_not_fall_back(self):
        loc = locator(self.a, 2)
        changed = self.root / "same-length.csv"
        changed.write_bytes(self.a.read_bytes().replace(b"8:05 AM", b"8:06 AM"))
        self.assertEqual(changed.stat().st_size, self.a.stat().st_size)
        resaved = self.root / "resaved.csv"
        resaved.write_bytes(self.a.read_bytes().replace(b"\r\n", b"\n"))
        for src in (self.b, resaved, changed):
            with self.subTest(src=src.name):
                self.assertNotEqual(sha256(src), loc["source_sha256"])
                self.check(self.stage, src, loc, "mismatch")
        for wrong in (1, 4, 5, 10, 999):
            self.check(self.stage, self.a, locator(self.a, wrong), "mismatch")
        self.check(self.stage, self.a, {**loc, "source_release": "2027Q1"}, "mismatch")
        self.check(self.stage, self.root / "absent.csv", loc, "unavailable")
        self.check(self.base, self.a, loc, "unavailable")

    def test_same_normalized_stage_tampering_of_each_selected_cell_never_matches(self):
        stage = copytree(self.stage, self.root / "tampered")
        archive = stage / "official" / OBSERVATIONS_FILE
        pristine = archive.read_bytes()
        loc = locator(self.a, 2)
        for field, alternative in zip(FIELDS, ("610", D21, D20 + " 01:00"), strict=True):
            rows = [json.loads(line) for line in pristine.splitlines()]
            obs, = (o for o in rows if o["source_sha256"] == loc["source_sha256"]
                    and o["source_record_number"] == "2")
            self.assertNotEqual(obs["values"][field], alternative)
            obs["values"][field] = alternative
            archive.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            with self.subTest(field=field):
                lead, = report(stage)["leads"]
                self.assertEqual((lead["case_id"], lead["award_date"], lead["notice_to_proceed_date"]),
                                 (loc["case_id"], "2026-10-21", "2026-10-20"))
                self.check(stage, self.a, loc, "mismatch")
                self.check(stage, self.a, locator(self.a, 3), "matched", dict(zip(FIELDS, TRIPLES[3], strict=True)))

    def test_replay_requires_current_lead_membership_and_complete_same_row(self):
        # A real reversed row for 613 can match initially, not after the competing partial edition.
        self.check(self.first, self.a, locator(self.a, 5, "613"), "matched",
                   dict(zip(FIELDS, ("613", D21, D20), strict=True)))
        for src, n, case, rel in (
                (self.a, 4, "612", "2026Q4"), (self.b, 1, "612", "2027Q1"),
                (self.a, 5, "613", "2026Q4"), (self.a, 6, "614", "2026Q4"),
                (self.a, 7, "615", "2026Q4"), (self.a, 8, "616", "2026Q4"),
                (self.a, 9, "617", "2026Q4"), (self.a, 10, "610", "2026Q4")):
            with self.subTest(case=case, n=n):
                self.check(self.stage, src, locator(src, n, case, rel), "mismatch")

    def test_schema_rejects_mixed_roles_extra_fields_or_noncanonical_identifiers(self):
        loc = locator(self.a, 2)
        tender = "philgeps:tender:610"
        patches = [
            {"case_id": tender, "selection_key": tender},
            {"case_id": "philgeps:award:0610", "selection_key": "philgeps:award:0610"},
            {"selection_key": "philgeps:award:611"}, {"selection_key": loc["case_id"] + "|award_date"},
            {"fields": FIELDS[::-1]}, {"fields": FIELDS[:2]}, {"fields": FIELDS + ["awardee"]},
            {"fields": [FIELDS[0], "award_published_date", FIELDS[2]]},
            {"fields": FIELDS[:2] + ["contract_effectivity_date"]}, {"field": "award_date"},
            {"candidate_case_id": tender}, {"source_record_number": "02"}, {"source_record_number": 2},
            {"dashboard_snapshot_id": "A"*64}, {"schema_version": True},
        ]
        before = fingerprints(self.root)
        for bad in [{**loc, **diff} for diff in patches] + [
                {k: v for k, v in loc.items() if k != omit} for omit in loc]:
            with self.subTest(locator=bad), self.assertRaises(ValueError):
                verify_source_row(self.stage, self.a, bad)
        self.assertEqual(fingerprints(self.root), before)

    def test_original_two_field_locator_routes_still_match_their_own_projection(self):
        loc = locator(self.a, 2)
        for audit, field, expected, extra in (
                ("award_bid_reference_audit", "bid_reference", "610", {"candidate_case_id": "philgeps:tender:610"}),
                ("awardee_name_conflict_audit", "awardee", "Fictional Supplier", {"field": "awardee"}),
                ("source_amount_conflict_audit", "contract_amount_php", "3100", {
                    "field": "contract_amount_php", "selection_key": loc["case_id"] + "|contract_amount_php"})):
            with self.subTest(audit=audit):
                self.check(self.stage, self.a, {**loc, "audit": audit, "fields": [FIELDS[0], field], **extra},
                           "matched", {FIELDS[0]: " 00610 ", field: expected})
