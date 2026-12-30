"""Coverage of linked awards must not silently assume a usable source identifier."""
import unittest

import pandas as pd

import test_refresh_official as staging
from integration import build_integrated_data
from source_observations import EXCLUSIONS_FILE, sha256


class UnidentifiedAwardCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = staging.RefreshSnapshotTests()
        fixture.setUp()
        cls.addClassCleanup(fixture.doCleanups)
        base = fixture.fixture_base()
        tender, award = staging.source_fields, staging.award_fields
        cls.source = fixture.source(
            "unidentified-awards.csv",
            award("101", "301", "4000"),
            # Same amount as 301: a reviewer cannot infer either identity or a second award.
            award("101", "A?", "4000"),
            tender("102"), tender("102", **{"Award Reference No.": "0"}),
            tender("103"), award("103", "000303", "9000"),
            award("104", "0", "1200"), award("104", "", "1200"),
            # Amount and awardee on different rows cannot attest to an award together.
            tender("105", **{"Award Reference No.": "X", "Contract Amount": "500"}),
            tender("105", **{"Award Reference No.": "Y", "Awardee Organization Name": "Fictional B"}),
            award("105", "?", "0"), award("105", "?", "12,34"),
            # Historical awards are outside the staged coverage period.
            dict(award("106", "older?", "1500"), **{"Award Date": "23/10/2023"}),
            # No canonical bid: do not assign a suspicious line to a different tender.
            award("bad-bid", "A?", "4000"),
        )
        cls.stage, cls.coverage = fixture.stage(base, cls.source, "result")
        cls.projection = build_integrated_data(cls.stage)
        cls.tenders = cls.projection.tenders.set_index("bid_reference")
        cls.exclusions = staging.json_file(cls.stage / "official" / EXCLUSIONS_FILE)

    def test_partial_total_is_withheld_for_the_exact_tender_without_inventing_an_award(self):
        self.assertEqual(self.coverage["tenders_with_incomplete_award_aggregates"], 2)
        self.assertEqual(set(self.exclusions["incomplete_award_aggregates"]),
                         {"philgeps:tender:101", "philgeps:tender:104"})
        self.assertEqual(self.exclusions["excluded_cases"], [])
        self.assertEqual(self.exclusions["withheld_award_links"], [])
        for bid, count in (("101", 1), ("104", 0)):
            with self.subTest(bid=bid):
                row = self.tenders.loc[bid]
                self.assertEqual(row.award_aggregate_status, "incomplete_due_to_unresolved_awards")
                self.assertEqual(row.observed_official_awards, count)
                self.assertTrue(pd.isna(row.observed_official_award_total_php))
                self.assertTrue(pd.isna(row.observed_award_total_to_abc))
        self.assertEqual(set(self.projection.official_awards.official_award_reference), {"200", "301", "303"})
        linked = self.projection.award_register.set_index("official_award_reference").loc["301"]
        self.assertEqual(linked.contract_amount, 4000)
        self.assertTrue(pd.isna(linked.observed_official_award_total_php))
        self.assertTrue(pd.isna(linked.observed_award_total_to_abc))

    def test_unidentified_source_row_keeps_its_exact_bid_and_locator(self):
        records = staging.incoming_observations(self.stage)
        row, = [item for item in records if item["source_record_number"] == "2"]
        self.assertEqual(row["values"]["award_reference"], "A?")
        self.assertEqual(row["values"]["contract_amount_php"], "4000")
        self.assertEqual(row["source_sha256"], sha256(self.source))
        self.assertEqual(row["case_ids"], {"tender": "philgeps:tender:101"})

    def test_tender_only_rows_and_other_tenders_do_not_lose_coverage(self):
        for bid in ("102", "105", "106"):
            with self.subTest(bid=bid):
                row = self.tenders.loc[bid]
                self.assertEqual(row.award_aggregate_status, "not_observed_in_extract")
                self.assertEqual(row.observed_official_awards, 0)
                self.assertTrue(pd.isna(row.observed_official_award_total_php))
                self.assertTrue(pd.isna(row.observed_award_total_to_abc))
        for bid, total in (("100", 20000), ("103", 9000)):
            with self.subTest(bid=bid):
                row = self.tenders.loc[bid]
                self.assertEqual(row.award_aggregate_status, "observed_in_extract")
                self.assertEqual(row.observed_official_awards, 1)
                self.assertEqual(row.observed_official_award_total_php, total)
                self.assertAlmostEqual(row.observed_award_total_to_abc, total / row.approved_budget_php)
