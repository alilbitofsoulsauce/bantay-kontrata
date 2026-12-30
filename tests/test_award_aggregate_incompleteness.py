"""Synthetic end-to-end checks on award coverage in prepared (including legacy) tables."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from integration import BUYER, build_integrated_data


def write_table(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        table = csv.DictWriter(stream, fieldnames=fields)
        table.writeheader()
        table.writerows(rows)


def make_tables(root, *, prior_status=False, unknown_amount=""):
    stage = root / "official"
    stage.mkdir()
    tenders = [
        dict(bid_reference=bid, buyer=BUYER, approved_budget_php="100000", published_date="2025-01-10",
             closing_date="2025-01-20", procurement_mode="Public Bidding", bid_notice_status="Closed")
        for bid in ("101", "102", "103", "104", "105")
    ]
    if prior_status:
        for row in tenders:
            row["award_aggregate_status"] = (
                "incomplete_due_to_unresolved_awards" if row["bid_reference"] == "105" else "not_assessed"
            )
    write_table(stage / "tagum_philgeps_tenders.csv", tenders[0].keys(), tenders)

    # One blank amount, a mixed group, a fully valued group, no links, and a prior stage exclusion.
    awards = [
        dict(award_reference=award, bid_reference=bid, buyer=BUYER, award_date="2025-02-01",
             award_published_date="2025-02-02", notice_title="Fixture notice " + award,
             award_title="Fixture award " + award, awardee="Synthetic supplier " + award,
             business_category="Goods", contract_amount_php=amount, procurement_mode="Public Bidding",
             approved_budget_php="100000")
        for award, bid, amount in (
            ("901", "101", unknown_amount), ("902", "102", "20000"), ("903", "102", ""),
            ("904", "103", "12000.50"), ("905", "103", "3500.25"), ("906", "105", "99"),
        )
    ]
    write_table(stage / "tagum_philgeps_awards.csv", awards[0].keys(), awards)
    # Match the KNOWN row in the partial group: the archive join must not restore its subtotal.
    match = awards[1]
    archive = dict(record_id="synthetic-archive-1", award_date=match["award_date"], contract_no="fixture",
                   notice_title=match["notice_title"], award_title=match["award_title"],
                   awardee_name=match["awardee"], contract_amount=match["contract_amount_php"],
                   business_category=match["business_category"])
    write_table(root / "tagum_awards.csv", archive.keys(), [archive])
    write_table(stage / "tagum_dpwh_flood_matches.csv", ["dpwh_contract_id"], [])


class AwardAggregateIncompletenessTests(unittest.TestCase):
    @staticmethod
    def build(**options):
        with TemporaryDirectory(prefix="bk-prepared-award-coverage-") as tmp:
            root = Path(tmp)
            make_tables(root, **options)
            return build_integrated_data(root)

    def assert_unknown_total(self, row, known_records):
        self.assertEqual(row.observed_official_awards, known_records)
        self.assertTrue(pd.isna(row.observed_official_award_total_php), "a subtotal is not an award total")
        self.assertTrue(pd.isna(row.observed_award_total_to_abc), "ratio requires the full extract total")

    def test_missing_prepared_amount_counts_identity_without_claiming_total_or_ratio(self):
        data = self.build()
        tenders = data.tenders.set_index("bid_reference")
        for bid, count in (("101", 1), ("102", 2)):
            with self.subTest(bid=bid):
                self.assert_unknown_total(tenders.loc[bid], count)
                self.assertEqual(tenders.loc[bid].award_aggregate_status, "incomplete_due_to_unresolved_awards")

        # Distinguish no linked records from a known link with an unknown amount.
        self.assert_unknown_total(tenders.loc["104"], 0)
        self.assertEqual(tenders.loc["104"].award_aggregate_status, "not_observed_in_extract")
        complete = tenders.loc["103"]
        self.assertEqual(complete.award_aggregate_status, "observed_in_extract")
        self.assertEqual(complete.observed_official_awards, 2)
        self.assertEqual(complete.observed_official_award_total_php, 15500.75)
        self.assertAlmostEqual(complete.observed_award_total_to_abc, 15500.75 / 100000)

    def test_partial_total_stays_unknown_after_reconciliation_and_in_supplemental_rows(self):
        data = self.build()
        self.assertEqual(list(data.award_links.official_award_reference), ["902"])
        self.assert_unknown_total(data.award_links.iloc[0], 2)
        register = data.award_register.set_index("record_id")
        self.assert_unknown_total(register.loc["synthetic-archive-1"], 2)
        self.assert_unknown_total(register.loc["philgeps-award:903"], 2)
        self.assert_unknown_total(register.loc["philgeps-award:901"], 1)
        for label, row in (("accepted archive link", data.award_links.iloc[0]),
                           ("matched archive award", register.loc["synthetic-archive-1"]),
                           ("supplemental partial group", register.loc["philgeps-award:903"]),
                           ("supplemental missing group", register.loc["philgeps-award:901"])):
            with self.subTest(row=label):
                self.assertEqual(row["award_aggregate_status"], "incomplete_due_to_unresolved_awards")
        self.assertEqual(register.loc["philgeps-award:904", "award_aggregate_status"], "observed_in_extract")
        self.assertEqual(register.loc["synthetic-archive-1"].contract_amount, 20000)

    def test_existing_incomplete_status_cannot_be_cleared_by_a_usable_amount(self):
        tenders = self.build(prior_status=True).tenders.set_index("bid_reference")
        self.assert_unknown_total(tenders.loc["105"], 1)
        self.assertEqual(tenders.loc["105"].award_aggregate_status, "incomplete_due_to_unresolved_awards")

    def test_publisher_json_and_ranked_csv_preserve_partial_complete_and_unlinked_coverage(self):
        from publish_dashboard import AWARD_EXPORT, TENDER_EXPORT, export_ranked, records, scored_awards

        integrated = self.build()
        awards = scored_awards({"eval": pd.DataFrame({"record_id": ["synthetic-archive-1", "no-link"]})},
                              integrated.award_links)
        evidence = ("observed_official_awards", "observed_official_award_total_php",
                    "observed_award_total_to_abc", "award_aggregate_status")
        incomplete = "incomplete_due_to_unresolved_awards"
        for rows, fields, key, expected in (
            (awards, AWARD_EXPORT, "record_id", {
                "synthetic-archive-1": (2, None, None, incomplete),
                "no-link": (None, None, None, None),
            }),
            (integrated.tenders, TENDER_EXPORT, "bid_reference", {
                "101": (1, None, None, incomplete), "102": (2, None, None, incomplete),
                "103": (2, 15500.75, 0.1550075, "observed_in_extract"),
                "104": (0, None, None, "not_observed_in_extract"),
            }),
        ):
            with self.subTest(stage=key), TemporaryDirectory(prefix="bk-award-export-") as tmp:
                self.assertEqual(fields[-1], "award_aggregate_status")
                for field in evidence:
                    self.assertIn(field, fields)
                    self.assertIn(field, rows)
                # Supply placeholders only for unrelated, normally fitted model fields.
                frame = rows.reindex(columns=fields).assign(anomaly_score=0.1)
                embedded = {r[key]: r for r in records(frame)}
                path = Path(tmp) / "ranked.csv"
                export_ranked(frame, fields, key, path)
                with path.open(encoding="utf-8", newline="") as stream:
                    reader = csv.DictReader(stream)
                    self.assertEqual(reader.fieldnames, ["rank", *fields])
                    exported = {r[key]: r for r in reader}
                for row_id, wanted in expected.items():
                    with self.subTest(row=row_id):
                        self.assertEqual(tuple(embedded[row_id][field] for field in evidence), wanted)
                        self.assertEqual(tuple(exported[row_id][field] for field in evidence),
                                         tuple("" if value is None else str(value) for value in wanted))

    def test_nonempty_unparseable_prepared_amount_still_fails_strict_register_conversion(self):
        with self.assertRaises(ValueError):
            self.build(unknown_amount="not an amount")
