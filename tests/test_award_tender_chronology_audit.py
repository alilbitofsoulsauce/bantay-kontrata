"""Award dates and tender closings must form a definite order on one decoded row."""
import copy
import csv
import json
import unittest

import test_refresh_official as staging
from award_tender_chronology_audit import audit_award_tender_chronology
from refresh_official import AWARD_FILE
from source_observations import OBSERVATIONS_FILE, sha256


D = "20/10/2026"
AM, PM = D + " 09:00", D + " 15:00"
PRIVATE = "Fictional chronology supplier not for export"


def record(award, bid, awarded, closing, **extra):
    return {**staging.award_fields(bid, award, "9000"), "Award Date": awarded,
            "Closing Date": closing, "Awardee Organization Name": PRIVATE,
            # Decoys: never use award publication, contract dates or a tender's publication.
            "Published Date(Award)": "01/01/2025", "Contract Effectivity Date": "31/12/2027",
            **extra}


def inputs(stage):
    official = stage / "official"
    with (official / OBSERVATIONS_FILE).open(encoding="utf-8") as stream:
        events = [json.loads(line) for line in stream]
    return events, staging.json_file(official / "provenance.json")["files"]


class AwardTenderChronologyTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.base = self.fx.fixture_base()

    def stage(self, name, rows, base=None):
        intake = self.fx.source(name + ".csv", *rows)
        staged, _ = self.fx.stage(base or self.base, intake, name)
        return staged, intake

    def test_strict_order_exact_award_tender_roles_and_raw_locators(self):
        # First national logical record spans two physical lines and is out of scope.
        raw_date, raw_close = " 20/10/2026 09:00:01 AM ", "20/10/2026 09:00:02 AM"
        stage, intake = self.stage("one", [
            record("99", "1", AM, PM, **{"Procuring Entity (PE)": "OTHER BUYER",
                                           "Notice Title": "two\nlines"}),
            record("00501", "000901", raw_date, raw_close, **{"Contract Amount": ""}),
            record("502", "501", PM, AM),               # bid 501 is not award 501
            record("503", "903", D, PM),                 # overlap, not before
            record("504", "904", AM, AM + ":59"),        # a minute includes second 59
            record("505", "905", AM + ":00", AM + ":00"),
            record("506", "906", D, "21/10/2026"),       # definite distinct days
            record("507", "907", "31/02/2026", PM),      # impossible date
            record("508", "908", D + " soon", PM),       # malformed suffix
            record("509", "909", "21/10/2026", D),
        ])
        rows, editions = inputs(stage)
        result = audit_award_tender_chronology(rows, editions)
        self.assertEqual((result["schema_version"], result["status"]), (1, "assessed"))
        with (stage / "official" / AWARD_FILE).open(encoding="utf-8", newline="") as stream:
            self.assertNotIn("501", [r["award_reference"] for r in csv.DictReader(stream)])
        leads = result["leads"]
        self.assertEqual([(r["case_id"], r["award_reference"], r["tender_case_id"], r["bid_reference"]) for r in leads],
                         [("philgeps:award:501", "501", "philgeps:tender:901", "901"),
                          ("philgeps:award:506", "506", "philgeps:tender:906", "906")])
        lead = leads[0]
        self.assertEqual(lead["status"], "recorded_award_before_closing")
        stamp = next(e["observed_at"] for e in editions if e["source_sha256"] == sha256(intake))
        citation, = lead["observations"]
        self.assertEqual((citation["source_release"], citation["source_sha256"],
                          citation["source_record_number"], citation["observed_at"],
                          citation["raw_award_reference"], citation["raw_bid_reference"],
                          citation["raw_award_date"], citation["raw_closing_date"]),
                         ("2026Q4", sha256(intake), "2", stamp, "00501", "000901", raw_date, raw_close))
        self.assertNotIn(PRIVATE, json.dumps(result))
        c = result["coverage"]
        self.assertEqual(c, {"source_rows": 10, "decoded_rows": 9, "legacy_rows": 1,
                             "unusable_award_rows": 0, "unlinked_rows": 0, "incomplete_rows": 2,
                             "indeterminate_rows": 3, "comparable_rows": 4, "bound_awards": 9,
                             "ambiguous_awards": 0, "assessed_awards": 4, "unassessed_awards": 5})
        self.assertEqual(result, audit_award_tender_chronology(rows[::-1], editions[::-1]))

    def test_split_rows_and_overlapping_intervals_cannot_create_a_lead(self):
        a, _ = self.stage("a", [record("501", "901", D, ""), record("502", "902", AM, AM + ":59"),
                                 record("503", "", AM, PM)])
        b, _ = self.stage("b", [record("501", "901", "", "21/10/2026"),
                                record("502", "902", AM + ":00", AM),
                                record("", "903", AM, PM)], a)
        result = audit_award_tender_chronology(*inputs(b))
        self.assertEqual((result["status"], result["leads"], result["coverage"]["assessed_awards"]),
                         ("unavailable", [], 0))

    def test_competing_links_and_field_versions_veto_even_on_partial_rows(self):
        a, _ = self.stage("a", [record(str(500 + i), str(900 + i), AM, PM) for i in range(1, 8)])
        b, _ = self.stage("b", [
            record("501", "999", "", ""),               # distinct bid despite blank dates
            record("502", "", "19/10/2026", ""),        # conflicting award date without bid
            record("", "903", "", "21/10/2026"),        # conflicting closing on tender-only row
            record("599", "904", "", "21/10/2026"),     # separate award, same tender closing
            record("505", "905", D, ""),                 # compatible coarser partial
            record("505", "N/A", "", ""),                # missing link is not a rival bid
            record("596", "906", "21/10/2026", PM),     # many awards can share a tender
            record("507", "BROKEN-BID-ID", "", ""),     # broken explicit link cannot resolve
        ], a)
        rows, editions = inputs(b)
        result = audit_award_tender_chronology(rows, editions)
        self.assertEqual([x["award_reference"] for x in result["leads"]], ["505", "506"])
        self.assertEqual(result["coverage"]["assessed_awards"], 3)
        self.assertEqual(result, audit_award_tender_chronology(rows[::-1], editions[::-1]))
        for lead in result["leads"]:
            self.assertEqual(len(lead["observations"]), 1)

    def test_alias_citations_not_independent_awards_and_disagreement_fails_closed(self):
        a, intake = self.stage("a", [record("00501", "901", AM, PM)])
        aliased, _ = self.fx.stage(a, intake, "alias", "2027Q1")
        rows, editions = inputs(aliased)
        result = audit_award_tender_chronology(rows, editions)
        lead, = result["leads"]
        self.assertEqual(result["coverage"]["assessed_awards"], 1)
        self.assertEqual([(o["source_release"], o["source_sha256"], o["source_record_number"])
                          for o in lead["observations"]],
                         [("2026Q4", sha256(intake), "1"), ("2027Q1", sha256(intake), "1")])
        self.assertEqual(result, audit_award_tender_chronology(rows[::-1], editions[::-1]))
        idx = next(i for i, r in enumerate(rows) if r["source_release"] == "2027Q1")
        for field, value in [("award_reference", "501"), ("bid_reference", "0901"),
                             ("award_date", AM + ":00"), ("closing_date", PM + ":59")]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                changed = copy.deepcopy(rows)
                changed[idx]["values"][field] = value
                audit_award_tender_chronology(changed, editions)

    def test_missing_legacy_and_forward_only_are_distinct(self):
        stage, _ = self.stage("one", [record("501", "901", "", PM)])
        rows, editions = inputs(stage)
        legacy = [ed for ed in editions if ed["release"] == "2026Q3"]
        result = audit_award_tender_chronology([r for r in rows if r["source_release"] == "2026Q3"], legacy)
        self.assertEqual((result["status"], result["coverage"]["legacy_rows"], result["leads"]),
                         ("unavailable", 1, []))
        result = audit_award_tender_chronology(rows, editions)
        self.assertEqual((result["status"], result["coverage"]["assessed_awards"], result["leads"]),
                         ("unavailable", 0, []))
        stage, _ = self.stage("two", [record("502", "902", PM, AM)], stage)
        result = audit_award_tender_chronology(*inputs(stage))
        self.assertEqual((result["status"], result["coverage"]["assessed_awards"], result["leads"]),
                         ("assessed", 1, []))

    def test_manifest_scope_source_binding_and_missing_decoded_cells(self):
        stage, _ = self.stage("one", [record("501", "901", AM, PM)])
        rows, editions = inputs(stage)
        idx = next(i for i, r in enumerate(rows) if r["source_release"] == "2026Q4")
        for field, val in [("source_record_number", "01"), ("source_record_number", "2"),
                           ("source_sha256", "e" * 64), ("observed_at", None),
                           ("case_ids", {"award": "philgeps:award:501", "tender": "philgeps:tender:501"}),
                           ("case_ids", {"award": "philgeps:award:901", "tender": "philgeps:tender:901"})]:
            with self.subTest(field=field, val=val), self.assertRaises(ValueError):
                changed = copy.deepcopy(rows)
                changed[idx][field] = val
                audit_award_tender_chronology(changed, editions)
        for field, val in [("buyer", "ANOTHER BUYER"), ("award_date", None), ("closing_date", 0),
                           ("bid_reference", True), ("award_reference", 501)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                changed = copy.deepcopy(rows)
                changed[idx]["values"][field] = val
                audit_award_tender_chronology(changed, editions)
        for changed in (rows[:idx] + rows[idx + 1:], rows + [rows[idx]]):
            with self.assertRaises(ValueError):
                audit_award_tender_chronology(changed, editions)
