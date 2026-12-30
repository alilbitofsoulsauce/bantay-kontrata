"""Source-only comparison of recorded Contract Amount and notice-level Approved Budget."""
import copy
import json
import unittest

import pandas as pd
import test_refresh_official as staging
from award_notice_budget_audit import audit_award_notice_budget as audit
from integration import build_integrated_data
from source_observations import OBSERVATIONS_FILE, sha256


ABC = "Approved Budget of the Contract"
SECRET = "Synthetic supplier name excluded from this report"


def record(award, bid, amount, abc, **extra):
    return {**staging.award_fields(bid, award, amount), ABC: abc, "Item Budget": "0.01",
            "Awardee Organization Name": SECRET, **extra}


def inputs(stage):
    folder = stage / "official"
    with (folder / OBSERVATIONS_FILE).open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream], staging.json_file(folder / "provenance.json")["files"]


class AwardNoticeBudgetTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.base = self.fx.fixture_base()

    def stage(self, name, *rows, base=None):
        intake = self.fx.source(name + ".csv", *rows)
        stage, _ = self.fx.stage(base or self.base, intake, name)
        return stage, intake

    def test_exact_positive_pair_with_incomplete_aggregate_and_raw_evidence(self):
        amount, budget = " \u20b1\t1,200.01 ", "001200.0"
        stage, intake = self.stage("one",
            record("99", "9", "100", "1", **{"Procuring Entity (PE)": "OTHER", "Notice Title": "two\nlines"}),
            record("00501", "000901", amount, budget),
            record("INVALID", "901", "850", "1,200.00"),  # unresolved sibling, never an award ID
            record("502", "501", "100", "100"),           # equal + colliding award/tender ID
            record("503", "903", "99.99", "100"),         # item budget decoy < contract amount
            record("504", "904", "0.02", "0.01", **{"Award Date": ""}))  # unscored award
        linked = build_integrated_data(stage).tenders.set_index("bid_reference").loc["901"]
        self.assertEqual(linked.award_aggregate_status, "incomplete_due_to_unresolved_awards")
        self.assertTrue(pd.isna(linked.observed_official_award_total_php))
        self.assertTrue(pd.isna(linked.observed_award_total_to_abc))
        rows, editions = inputs(stage)
        before = copy.deepcopy((rows, editions))
        result = audit(rows, editions)
        self.assertEqual((rows, editions), before)
        self.assertEqual(result, audit(rows[::-1], editions[::-1]))
        self.assertEqual((result["schema_version"], result["status"]), (1, "assessed"))
        self.assertEqual([(r["case_id"], r["tender_case_id"], r["difference_centavos"]) for r in result["leads"]],
                         [("philgeps:award:501", "philgeps:tender:901", "1"),
                          ("philgeps:award:504", "philgeps:tender:904", "1")])
        lead = result["leads"][0]
        self.assertEqual((lead["status"], lead["award_reference"], lead["bid_reference"],
                          lead["contract_amount_centavos"], lead["approved_budget_centavos"]),
                         ("recorded_award_above_notice_budget", "501", "901", "120001", "120000"))
        stamp = next(e["observed_at"] for e in editions if e["source_sha256"] == sha256(intake))
        self.assertEqual(lead["observations"], [{
            "source_release": "2026Q4", "source_sha256": sha256(intake), "source_record_number": "2",
            "observed_at": stamp, "raw_award_reference": "00501", "raw_bid_reference": "000901",
            "raw_contract_amount": amount, "raw_approved_budget": budget}])
        self.assertNotIn(SECRET, json.dumps(result))
        self.assertEqual(result["coverage"], {"source_rows": 6, "decoded_rows": 5, "legacy_rows": 1,
            "unusable_award_rows": 1, "unlinked_rows": 0, "incomplete_rows": 0, "comparable_rows": 4,
            "bound_awards": 4, "ambiguous_awards": 0, "assessed_awards": 4, "unassessed_awards": 0})

    def test_integer_cents_are_exact_well_beyond_binary64_and_decimal_context(self):
        # Both positive tokens below have >4300 digits. Neither a float, a fixed Decimal
        # context nor Python's configurable whole-string int conversion is needed.
        n = 4400
        power, predecessor = "1" + "0"*n + ".00", "9"*n + ".99"
        stage, _ = self.stage("big",
            record("701", "801", "90071992547409.93", "90071992547409.92"),
            record("702", "802", power, predecessor), record("703", "803", power, "0.01"))
        leads = audit(*inputs(stage))["leads"]
        self.assertEqual([(l["award_reference"], l["difference_centavos"]) for l in leads],
                         [("701", "1"), ("702", "1"), ("703", "9"*(n+2))])
        self.assertEqual((leads[0]["contract_amount_centavos"], leads[0]["approved_budget_centavos"]),
                         ("9007199254740993", "9007199254740992"))
        self.assertEqual(leads[1]["contract_amount_centavos"], "1" + "0"*(n+2))
        self.assertEqual(leads[1]["approved_budget_centavos"], "9"*(n+2))

    def test_missing_unsupported_and_zero_are_not_equivalent_comparisons(self):
        bad = ["1,25.00", "12\u20b15.00", "125.000", "0", "1.25e2", "-125", "NaN", "1_25.00"]
        pri, _ = self.stage("ordinary", *[record(str(1000+i), str(2000+i), "125", "100")
                                         for i in range(len(bad)+2)])
        sec, _ = self.stage("controls", *[record(str(1000+i), "", token, "") if i%2==0
                                         else record("", str(2000+i), "", token)
                                         for i, token in enumerate(bad)],
                            record(str(1000+len(bad)), "N/A", "N/A", ""),
                            record("", str(2001+len(bad)), "", " - "), base=pri)
        result = audit(*inputs(sec))
        self.assertEqual([x["award_reference"] for x in result["leads"]],
                         [str(1000+len(bad)), str(1001+len(bad))])
        self.assertEqual(result["coverage"]["ambiguous_awards"], len(bad))
        # Non-evidence placeholders on a partial row cannot negate a separate actual pair.
        self.assertEqual(result["coverage"]["assessed_awards"], 2)

    def test_split_cells_do_not_form_pairs_and_cross_role_conflicts_only_veto(self):
        base, _ = self.stage("prior",
            record("501", "901", "120", ""), record("502", "902", "120", "100"),
            record("503", "903", "120", "100"), record("504", "904", "120", "100"),
            record("505", "905", "120", "100"), record("506", "906", "120", "100"),
            record("507", "907", "120", "100"), record("508", "908", "120", "100"),
            record("509", "", "120", "100"))
        stage, _ = self.stage("later",
            record("501", "901", "", "100"),              # never combine separate partials
            record("502", "999", "", ""),                # rival reference, even without amount
            record("503", "BROKEN", "", ""),             # malformed explicit relationship
            record("504", "", "121", ""),                # award-only conflicting amount
            record("", "905", "", "101"),                # tender-only conflicting ABC
            record("600", "906", "80", "101"),           # conflicting ABC on another award
            record("601", "907", "80", "100.00"),        # valid: distinct award, same ABC
            record("508", "0", "120.00", ""),            # unavailable link; no second relationship
            record("", "909", "120", "100"), base=base)  # cannot bind to award 509
        rows, editions = inputs(stage)
        result = audit(rows, editions)
        self.assertEqual([x["award_reference"] for x in result["leads"]], ["507", "508"])
        self.assertEqual(result["coverage"]["assessed_awards"], 3)
        self.assertEqual(result["coverage"]["ambiguous_awards"], 6)
        self.assertEqual(result["coverage"]["unassessed_awards"], 2)
        self.assertEqual(result["coverage"]["bound_awards"], 11)
        self.assertEqual(result, audit(rows[::-1], editions[::-1]))

    def test_aliases_and_duplicate_line_items_do_not_inflate_unique_awards(self):
        stage, intake = self.stage("one", record("00501", "00901", "120", "100"),
                                  record("501", "901", "120.00", "100.00"))
        aliased, _ = self.fx.stage(stage, intake, "alias", "2027Q1")
        rows, editions = inputs(aliased)
        result = audit(rows, editions)
        self.assertEqual(result, audit(rows[::-1], editions[::-1]))
        self.assertEqual((result["coverage"]["assessed_awards"], result["coverage"]["comparable_rows"]), (1, 4))
        lead, = result["leads"]
        self.assertEqual([(o["source_release"], o["source_sha256"], o["source_record_number"])
                          for o in lead["observations"]],
                         [(label, sha256(intake), rowno) for label in ("2026Q4", "2027Q1")
                          for rowno in ("1", "2")])
        idx = next(i for i, e in enumerate(rows) if e["source_release"] == "2027Q1")
        for field, value in [("contract_amount_php", "0120"), ("approved_budget_php", "0100"),
                             ("award_reference", "000501"), ("bid_reference", "000901")]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                changed = copy.deepcopy(rows)
                changed[idx]["values"][field] = value
                audit(changed, editions)

    def test_invalid_binding_and_manifest_rejected_distinct_from_legacy_or_assessed_zero(self):
        stage, _ = self.stage("one", record("501", "901", "100", "100"))
        rows, editions = inputs(stage)
        self.assertEqual((audit(rows, editions)["status"], audit(rows, editions)["leads"]), ("assessed", []))
        result = audit([r for r in rows if r["source_release"] == "2026Q3"],
                       [e for e in editions if e["release"] == "2026Q3"])
        self.assertEqual((result["status"], result["leads"], result["coverage"]["assessed_awards"]),
                         ("unavailable", [], 0))
        idx = next(i for i, e in enumerate(rows) if e["source_release"] == "2026Q4")
        for key, value in [("source_record_number", "01"), ("source_record_number", "2"),
                           ("source_sha256", "0"*64), ("observed_at", None),
                           ("case_ids", {"award":"philgeps:award:901", "tender":"philgeps:tender:501"})]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                changed = copy.deepcopy(rows)
                changed[idx][key] = value
                audit(changed, editions)
        for key, value in [("buyer", "OTHER BUYER"), ("contract_amount_php", None), ("approved_budget_php", 100)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                changed = copy.deepcopy(rows)
                changed[idx]["values"][key] = value
                audit(changed, editions)
        for changed in [rows[:idx]+rows[idx+1:], rows+[rows[idx]]]:
            with self.assertRaises(ValueError):
                audit(changed, editions)


if __name__ == "__main__":
    unittest.main()
