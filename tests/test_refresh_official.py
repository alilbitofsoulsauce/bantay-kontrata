import csv
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from integration import ARCHIVE_COLUMNS, BUYER, ROOT, build_integrated_data
from refresh_official import AWARD_FILE, COLUMNS, LINE_FILE, TENDER_FILE, write_snapshot
from source_observations import ASSETS_FILE, DISAGREEMENTS_FILE, EXCLUSIONS_FILE, OBSERVATIONS_FILE, sha256


SOURCE = "https://philgeps.gov.ph/"


def source_fields(bid="99990000", **overrides):
    return {
        "Procuring Entity (PE)": BUYER,
        "Bid Reference No.": bid,
        "Notice Title": "Refresh test fixture",
        "Classification": "Goods",
        "Procurement Mode": "Public Bidding",
        "Published Date": "01/10/2026",
        "Closing Date": "19/10/2026",
        "Approved Budget of the Contract": "32,000.50",
        **overrides,
    }


def award_fields(bid, award, amount):
    return source_fields(bid, **{
        "Award Reference No.": award,
        "Award Date": "21/10/2026",
        "Contract Amount": amount,
        "Awardee Organization Name": "Fictional Supplier",
    })


def csv_file(path, columns, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    return path


def json_file(path):
    return json.loads(path.read_text(encoding="utf-8"))


def incoming_observations(staged, release="2026Q4"):
    with (staged / "official" / OBSERVATIONS_FILE).open(encoding="utf-8") as handle:
        return [r for line in handle if (r := json.loads(line))["source_release"] == release]


class RefreshSnapshotTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def source(self, filename, *rows):
        return csv_file(self.root / filename, COLUMNS, rows)

    def fixture_base(self):
        """Small legacy snapshot exercising the same integration with synthetic records."""
        base = self.root / "base"
        official = base / "official"
        official.mkdir(parents=True)
        sample = award_fields("100", "200", "20000.00")
        intake = self.source("base.csv", sample)
        initial = {"source_release": "2026Q3", "source_record_number": "1"}
        initial.update({target: sample.get(source, "") for source, target in COLUMNS.items()})
        csv_file(official / LINE_FILE, initial.keys(), [initial])
        (official / "provenance.json").write_text(json.dumps({"files": [{
            "release": "2026Q3", "source_sha256": sha256(intake), "count": {"tagum_line_item_rows": 1},
        }]}), encoding="utf-8")
        csv_file(base / "tagum_awards.csv", ARCHIVE_COLUMNS, [{
            "record_id": "fixture-archive-1", "award_date": "2026-10-21", "contract_amount": "20000.00",
            "awardee_name": "Fictional Supplier", "notice_title": "Refresh test fixture",
        }])
        csv_file(official / "tagum_dpwh_flood_matches.csv", ["dpwh_contract_id"], [{"dpwh_contract_id": "TEST-1"}])
        for name in ("tagum_barangays.geojson", "tagum_dpwh.csv", "provenance.json"):
            (base / name).write_text("", encoding="utf-8")
        return base

    def stage(self, base, intake, result, quarter="2026Q4"):
        stage = self.root / result
        result = write_snapshot(base, intake, quarter, SOURCE, stage)
        return stage, result

    def test_new_notice_stages_with_source_trace_and_preserves_curated_assets(self):
        intake = self.source("quarter.csv", source_fields(**{"Notice Title": "  =example  "}),
                             source_fields(**{"Procuring Entity (PE)": "TAGUM WATER DISTRICT"}))
        output, summary = self.stage(ROOT / "data", intake, "new_snapshot")
        self.assertEqual(summary["official_tenders"], 3396)
        self.assertEqual(summary["archive_awards"], 11305)
        self.assertEqual(summary["included_tagum_source_rows"], 5843)
        self.assertEqual(summary["latest_tender_publication_date"], "2026-10-01")
        tender = pd.read_csv(output / "official" / TENDER_FILE, dtype=str).set_index("bid_reference").loc["99990000"]
        self.assertEqual(tender.approved_budget_php, "32000.50")
        self.assertEqual(tender.source_releases, "2026Q4")
        self.assertEqual(tender.notice_title, "'=example")
        provenance = json_file(output / "official" / "provenance.json")
        edition = provenance["files"][-1]
        self.assertEqual(edition["count"]["tagum_line_item_rows"], 1)
        self.assertIsNone(edition["source_published_at"])
        observation, = incoming_observations(output)
        self.assertEqual(observation["publication_dates"]["published_date"], "2026-10-01")
        self.assertEqual(observation["observed_at"], edition["observed_at"])
        self.assertRegex(observation["observed_at"], r"^\d{4}-\d{2}-\d{2}T.*Z$")
        self.assertEqual(observation["values"]["notice_title"], "  =example  ")
        self.assertEqual(observation["source_record_number"], "1")
        self.assertEqual(observation["source_sha256"], sha256(intake))
        self.assertEqual(observation["case_ids"], {"tender": "philgeps:tender:99990000"})
        assets = {asset["path"]: asset for asset in json_file(output / "official" / ASSETS_FILE)["assets"]}
        filename = "tagum_verified_abstract_award_links.csv"
        self.assertEqual(assets[filename]["status"], "needs_revalidation")
        self.assertEqual(assets[filename]["sha256"], sha256(ROOT / "data" / "official" / filename))

    def test_same_quarter_editions_retain_both_values_and_isolate_conflicts(self):
        base = self.fixture_base()
        # Curated evidence has its own source version and review outcome; a changed
        # release for the same reference does not establish that the packet is current.
        filename = "evidence_cases.json"
        packet = base / "official" / filename
        packet.write_text(json.dumps([{
            "id": "fixture-101",
            "official_reference": "101",
            "evidence_outcome": "unresolved",
            "source_checked_on": "2026-09-25",
            "source_limit": "The original invitation is absent.",
        }], indent=2), encoding="utf-8")
        first = self.source("first.csv", source_fields("101"), award_fields("101", "300", "9000"))
        old, _ = self.stage(base, first, "edition_one")
        prior_bytes = {
            p.name: sha256(p) for p in (old / "official").iterdir() if p.is_file()
        }
        latest = self.source("alternate.csv",
                             source_fields("101", **{"Closing Date": "20/10/2026"}), source_fields("102"))
        updated, summary = self.stage(old, latest, "edition_two")
        self.assertEqual(summary["release_quarters_with_multiple_editions"], ["2026Q4"])
        self.assertEqual(summary["scoring_excluded_tenders"], 1)
        self.assertEqual((updated / "official" / filename).read_bytes(), packet.read_bytes())
        assets = {asset["path"]: asset for asset in json_file(updated / "official" / ASSETS_FILE)["assets"]}
        self.assertEqual(assets[filename], {
            "path": filename,
            "status": "historical_case_packets",
            "sha256": sha256(packet),
            "applicability_to_staged_observations": "not_revalidated",
        })
        integrated = build_integrated_data(updated)
        self.assertEqual(set(integrated.tenders.bid_reference), {"100", "102"})
        self.assertIn("300", set(integrated.official_awards.official_award_reference))
        tender_changes = [
            entry for entry in json_file(updated / "official" / DISAGREEMENTS_FILE)["disagreements"]
            if entry["case_id"] == "philgeps:tender:101"
        ]
        change, = tender_changes
        self.assertEqual((change["field"], change["status"]), ("closing_date", "unresolved"))
        self.assertEqual([item["normalized_value"] for item in change["values"]], ["2026-10-19", "2026-10-20"])
        self.assertEqual({row["source_sha256"] for item in change["values"] for row in item["observations"]},
                         {sha256(first), sha256(latest)})
        exclusions = json_file(updated / "official" / EXCLUSIONS_FILE)
        self.assertEqual(exclusions["excluded_cases"][0]["reasons"], {"closing_date": "unresolved_disagreement"})
        withheld, = exclusions["withheld_award_links"]
        self.assertEqual(withheld["candidate_tender_case_ids"], ["philgeps:tender:101"])
        self.assertEqual(withheld["status"], "tender_not_in_scoring_projection")
        malformed = self.root / "not-a-release.csv"
        malformed.write_text("Not the publisher header\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "missing a required column"):
            self.stage(old, malformed, "failed_edition")
        self.assertFalse((self.root / "failed_edition").exists())
        self.assertEqual({p.name: sha256(p) for p in (old / "official").iterdir()}, prior_bytes)
        self.assertIn("101", set(build_integrated_data(old).tenders.bid_reference))

    def test_repeat_and_shuffled_rows_do_not_change_scoring_projection(self):
        base = self.fixture_base()
        rows = [source_fields("101"), source_fields("102"), source_fields("101")]
        source = self.source("original.csv", *rows)
        original, stats = self.stage(base, source, "original")
        duplicate = self.root / "same_bytes.csv"
        copyfile(source, duplicate)
        replay, replay_stats = self.stage(original, duplicate, "replay")
        shuffled = self.source("shuffled.csv", rows[1], rows[0], rows[2])
        shuffled_only, _ = self.stage(base, shuffled, "shuffled")
        shuffled_added, added_stats = self.stage(original, shuffled, "also_imported")
        self.assertTrue(replay_stats["exact_edition_already_present"])
        self.assertEqual(replay_stats["included_tagum_source_rows"], stats["included_tagum_source_rows"])
        self.assertEqual(added_stats["release_quarters_with_multiple_editions"], ["2026Q4"])
        for filename in (TENDER_FILE, AWARD_FILE, EXCLUSIONS_FILE):
            expected = (original / "official" / filename).read_bytes()
            for data in (replay, shuffled_only, shuffled_added):
                self.assertEqual((data / "official" / filename).read_bytes(), expected)
        self.assertEqual(incoming_observations(original), incoming_observations(replay))
        self.assertEqual(len(incoming_observations(shuffled_added)), 6)
        self.assertNotEqual(sha256(source), sha256(shuffled))

    def test_partial_and_ambiguous_award_aggregates_are_not_presented_as_totals(self):
        base = self.fixture_base()
        intake = self.source("quarter.csv", award_fields("101", "301", "9000"),
                             award_fields("102", "301", "9000"), award_fields("102", "302", "5000"),
                             award_fields("102", "302", "6000"), award_fields("101", "303", "4000"),
                             source_fields("103"))
        staged, stats = self.stage(base, intake, "aggregates")
        self.assertEqual(stats["scoring_excluded_awards"], 1)
        self.assertEqual(stats["withheld_award_tender_links"], 1)
        self.assertEqual(stats["tenders_with_incomplete_award_aggregates"], 2)
        integrated = build_integrated_data(staged)
        self.assertEqual(set(integrated.official_awards.official_award_reference), {"200", "301", "303"})
        tenders = integrated.tenders.set_index("bid_reference")
        for bid in ("101", "102"):
            self.assertTrue(pd.isna(tenders.loc[bid, "observed_official_award_total_php"]))
            self.assertTrue(pd.isna(tenders.loc[bid, "observed_award_total_to_abc"]))
            self.assertEqual(tenders.loc[bid, "award_aggregate_status"], "incomplete_due_to_unresolved_awards")
        self.assertEqual(tenders.loc["100", "observed_official_award_total_php"], 20000)
        self.assertEqual(tenders.loc["100", "award_aggregate_status"], "observed_in_extract")
        self.assertEqual(tenders.loc["103", "award_aggregate_status"], "not_observed_in_extract")
        self.assertTrue(pd.isna(tenders.loc["103", "observed_award_total_to_abc"]))
