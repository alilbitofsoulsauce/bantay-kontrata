"""Recorded award notice labels are source context, not current status or a net total."""
import copy
import json
import unittest

import test_refresh_official as staging
from award_status_context import audit_award_status_context as audit
from integration import build_integrated_data
from source_observations import OBSERVATIONS_FILE, sha256


PRIVATE = "Fictional supplier excluded from status citations"


def record(award, bid, amount, status, **extra):
    return {**staging.award_fields(bid, award, amount),
            "Award Notice Status": status, "Approved Budget of the Contract": "100,000.00",
            "Awardee Organization Name": PRIVATE, **extra}


def inputs(stage):
    official = stage / "official"
    with (official / OBSERVATIONS_FILE).open(encoding="utf-8") as stream:
        events = [json.loads(line) for line in stream]
    return events, staging.json_file(official / "provenance.json")["files"]


class AwardStatusContextTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.base = self.fx.fixture_base()

    def stage(self, name, *rows, base=None):
        intake = self.fx.source(name + ".csv", *rows)
        result, _ = self.fx.stage(base or self.base, intake, name)
        return result, intake

    def test_actual_extract_total_preserved_exact_same_row_context_only(self):
        stage, intake = self.stage("awards",
            record("7", "8", "1", "Cancel", **{"Procuring Entity (PE)": "OTHER", "Notice Title": "two\nlines"}),
            record("00501", "00901", "80,000.00", "Cancel"),
            record("502", "901", "90,000.00", "Posted"))
        # In this fixture only, independently verify these two projected awards
        # sum to 170,000. The context itself has no input proving inclusion.
        tender = build_integrated_data(stage).tenders.set_index("bid_reference").loc["901"]
        self.assertEqual((tender.observed_official_awards, tender.observed_official_award_total_php,
                          tender.award_aggregate_status), (2, 170000, "observed_in_extract"))
        self.assertAlmostEqual(tender.observed_award_total_to_abc, 1.7)
        rows, editions = inputs(stage)
        before = copy.deepcopy((rows, editions))
        report = audit(rows, editions)
        self.assertEqual(before, (rows, editions))
        self.assertEqual(set(report), {"schema_version", "status", "coverage", "contexts"})
        self.assertEqual((report["schema_version"], report["status"]), (1, "assessed"))
        digest = sha256(intake)
        stamp = next(e["observed_at"] for e in editions if e["source_sha256"] == digest)
        self.assertEqual(report["contexts"], [{
            "case_id": "philgeps:award:501", "award_reference": "501", "bid_reference": "901",
            "tender_case_id": "philgeps:tender:901", "status": "recorded_cancel_label",
            "observations": [{"source_release": "2026Q4", "source_sha256": digest, "source_record_number": "2",
                "observed_at": stamp, "raw_award_reference": "00501", "raw_bid_reference": "00901",
                "raw_contract_amount": "80,000.00", "raw_award_notice_status": "Cancel"}]}])
        cov = report["coverage"]
        self.assertEqual((cov["bound_awards"], cov["assessed_awards"], cov["context_awards"]), (2, 2, 1))
        self.assertNotIn(PRIVATE, json.dumps(report))

    def test_conflicting_and_partial_status_rows_remain_exact_not_ordered_as_history(self):
        # Includes conflicting labels within one digest and across editions. A
        # status on another award with the same bid is never evidence for this one.
        first, a = self.stage("one", record("00501", "00901", "80,000", "Cancel"),
                             record("501", "901", "81,000", "Posted"), record("901", "501", "1", "Posted"))
        stage, b = self.stage("two", record("501", "0901", "", "Unmapped"),
                             record("501", "", "3.25", ""), base=first)
        rows, editions = inputs(stage)
        report = audit(rows, editions)
        self.assertEqual(report, audit(rows[::-1], editions[::-1]))
        case, = report["contexts"]
        self.assertEqual((case["award_reference"], case["bid_reference"]), ("501", "901"))
        self.assertEqual({(o["source_sha256"], o["source_record_number"], o["raw_award_reference"],
                           o["raw_bid_reference"], o["raw_contract_amount"], o["raw_award_notice_status"])
                          for o in case["observations"]}, {
            (sha256(a), "1", "00501", "00901", "80,000", "Cancel"),
            (sha256(a), "2", "501", "901", "81,000", "Posted"),
            (sha256(b), "1", "501", "0901", "", "Unmapped"),
            (sha256(b), "2", "501", "", "3.25", "")})

    def test_unassessed_not_evidence_of_no_cancel_and_no_cross_row_pairing(self):
        # Neither the tender status nor budget can stand in for the award
        # status/contract amount. Blanks cannot be filled from a sibling row.
        rows = [
            record("501", "901", "100", "", **{"Bid Notice Status": "Cancel"}),
            record("502", "902", "", "Cancel"), record("502", "902", "80", ""),
            record("503", "", "30", "Cancel"), record("503", "903", "", ""),
            record("504", "904", "1,25.00", "Cancel"), record("505", "905", "30", " Cancel "),
            record("506", "906", "30", "Cancelled"), record("507", "907", "30", "cancel"),
            record("508", "908", "30", "Not Awarded"),
            record("", "509", "300", "Cancel"), record("509", "909", "30", ""),
            record("510", "910", "30", "Posted"), record("510", "910", "", "Cancel"),
            record("511", "911", "40", "Posted"), record("511", "911", "40", "Unmapped"),
            record("512", "912", "50", "Posted"), record("512", "912", "50", "")]
        stage, _ = self.stage("unknown", *rows)
        report = audit(*inputs(stage))
        self.assertEqual((report["status"], report["contexts"]), ("unavailable", []))
        cov = report["coverage"]
        self.assertEqual((cov["assessed_awards"], cov["context_awards"], cov["unusable_award_rows"]), (0, 0, 1))
        self.assertEqual(cov["bound_awards"], cov["unassessed_awards"] + cov["ambiguous_awards"])
        control, _ = self.stage("posted", record("501", "901", "1.00", "Posted"))
        report = audit(*inputs(control))
        self.assertEqual((report["status"], report["contexts"], report["coverage"]["assessed_awards"]),
                         ("assessed", [], 1))

    def test_rival_and_invalid_bid_veto_award_but_missing_does_not_invent_link(self):
        first, _ = self.stage("early", *(record(str(a), "10", "1", "Cancel") for a in range(501, 506)))
        stage, _ = self.stage("late", *(record(str(a), ref, "2", "Posted") for a, ref in zip(
            range(501, 506), ("11", "X", "", "010", "N/A"))), base=first)
        report = audit(*inputs(stage))
        cov = report["coverage"]
        self.assertEqual((cov["bound_awards"], cov["ambiguous_awards"], cov["assessed_awards"],
                          cov["context_awards"]), (5, 2, 3, 3))
        self.assertEqual([c["award_reference"] for c in report["contexts"]], ["503", "504", "505"])
        self.assertEqual({o["raw_bid_reference"] for o in report["contexts"][0]["observations"]}, {"10", ""})

    def test_alias_keeps_exact_anchors_not_an_extra_award_legacy_remains_unknown(self):
        first, src = self.stage("first", record("0007", "003", "0.00", "Cancel"))
        stage, _ = self.fx.stage(first, src, "alias", "2027Q1")
        rows, editions = inputs(stage)
        report = audit(rows, editions)
        context, = report["contexts"]
        cov = report["coverage"]
        self.assertEqual((cov["source_rows"], cov["decoded_rows"], cov["legacy_rows"], cov["bound_awards"],
                          cov["assessed_awards"], cov["context_awards"]), (3, 2, 1, 1, 1, 1))
        self.assertEqual([(o["source_release"], o["source_sha256"], o["raw_contract_amount"])
                          for o in context["observations"]],
                         [(release, sha256(src), "0.00") for release in ("2026Q4", "2027Q1")])
        legacy = audit([e for e in rows if e["source_release"] == "2026Q3"],
                       [e for e in editions if e["release"] == "2026Q3"])
        self.assertEqual((legacy["status"], legacy["coverage"]["assessed_awards"], legacy["contexts"]),
                         ("unavailable", 0, []))

    def test_invalid_scope_typed_bindings_manifest_and_alias_cells_fail_closed(self):
        first, src = self.stage("first", record("00501", "00901", "80,000", "Cancel"))
        stage, _ = self.fx.stage(first, src, "alias", "2027Q1")
        rows, editions = inputs(stage)
        idx = next(i for i, r in enumerate(rows) if r["source_release"] == "2027Q1")
        for field, value in (("source_record_number", "01"), ("observed_at", None),
                             ("source_sha256", "0" * 64), ("case_ids", {"award": "philgeps:tender:501",
                              "tender": "philgeps:award:901"})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                altered = copy.deepcopy(rows)
                altered[idx][field] = value
                audit(altered, editions)
        for field, value in (("buyer", "ANOTHER ENTITY"), ("award_reference", "501"),
                             ("bid_reference", "901"), ("award_notice_status", "Posted"),
                             ("contract_amount_php", "80000"), ("award_notice_status", None)):
            with self.subTest(source_field=field), self.assertRaises(ValueError):
                altered = copy.deepcopy(rows)
                altered[idx]["values"][field] = value
                audit(altered, editions)
        for altered in (rows + [rows[idx]], rows[:idx] + rows[idx + 1:]):
            with self.assertRaises(ValueError):
                audit(altered, editions)


if __name__ == "__main__":
    unittest.main()
