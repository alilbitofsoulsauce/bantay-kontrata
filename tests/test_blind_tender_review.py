import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from blind_tender_review import (
    CSV_FIELDS, digest, draw, review_snapshot_from_dashboard, summarize, worksheet, write_draw,
)

SEED = "1" * 64
FIXTURE = {
    "schema_version": 1, "stage": "tender", "as_of": "2026-10-01", "dataset_sha256": "a" * 64,
    "eligible_ids": [str(i) for i in range(1, 11)],
    "incumbent_ids": ["1", "2", "3", "4"], "challenger_ids": ["1", "2", "5", "6"],
}


def fake_completed(key, label_by_stratum):
    labels = {row["review_id"]: label_by_stratum[row["stratum"]] for row in key["selection"]}
    return [{**row, "outcome": labels[row["review_id"]],
             "evidence_reference": ("Fixture p. 5" if labels[row["review_id"]] == "follow_up_supported" else "")}
            for row in worksheet(key)]


def fake_dashboard():
    payload = {
        "tender": {"records": [
            {"bid_reference": "100", "published_date": "2026-09-01", "rank": 2},
            {"bid_reference": "101", "published_date": "2026-09-10", "rank": 1},
        ]},
        "tender_model_comparison": {"by_reference": {
            "100": {"timing": {"active": True, "rank": 1}},
            "101": {"timing": {"active": False, "rank": None}},
        }},
    }
    return {**payload, "snapshot_id": digest(payload)}


class BlindTenderReviewTests(unittest.TestCase):
    def test_equal_budget_balanced_reproducible_draw_and_blind_output(self):
        key = draw(FIXTURE, 4, 5, SEED)
        assert key == draw({**FIXTURE, "eligible_ids": FIXTURE["eligible_ids"][::-1]}, 4, 5, SEED)
        assert key != draw(FIXTURE, 4, 5, "2" * 64)
        assert key["strata"] == {
            "both": {"population": 2, "sample": 2},
            "incumbent_only": {"population": 2, "sample": 1},
            "challenger_only": {"population": 2, "sample": 1},
            "neither": {"population": 4, "sample": 1},
        }
        assert len({row["review_id"] for row in key["selection"]}) == 5
        for row in worksheet(key):
            assert tuple(row) == CSV_FIELDS
            assert row["outcome"] == row["evidence_reference"] == ""

    def test_invalid_draw_sizes_fail_closed(self):
        for budget, size in [(5, 6), (0, 8), (4, 3), (4, 11), (True, 4)]:
            with self.subTest(budget=budget, size=size), self.assertRaises(ValueError):
                draw(FIXTURE, budget, size, SEED)

    def test_invalid_snapshot_rejected(self):
        cases = [
            ("dataset_sha256", "unknown"), ("as_of", "2026-02-30"), ("stage", "award"),
            ("eligible_ids", ["1", "1", "2", "3", "4", "5", "6"]),
            ("incumbent_ids", ["1", "2", "3", "22"]), ("challenger_ids", ["1", "2", "5", "=1+1"]),
        ]
        for field, value in cases:
            with self.subTest(field=field), self.assertRaises(ValueError):
                draw({**FIXTURE, field: value}, 4, 4, SEED)

    def test_overlap_cancels_and_unsampled_stays_unknown(self):
        key = draw(FIXTURE, 4, 4, SEED)
        reviews = fake_completed(key, {
            "both": "insufficient_evidence", "incumbent_only": "no_follow_up_supported",
            "challenger_only": "follow_up_supported", "neither": "insufficient_evidence",
        })
        report = summarize(FIXTURE, key, reviews)
        assert report["status"] == "sample_reviewed"
        weighted = report["sample_weighted_nonresponse_endpoints_not_confidence_intervals"]
        assert weighted["incumbent"] == {"low": 0, "high": .5}
        assert weighted["challenger"] == {"low": .5, "high": 1}
        assert weighted["challenger_minus_incumbent"] == {"low": .5, "high": .5}
        assert report["whole_cohort_logical_bounds_including_unsampled"]["challenger_minus_incumbent"] == {
            "low": 0, "high": .5,
        }

    def test_empty_and_partial_outcomes_are_not_negatives(self):
        key = draw(FIXTURE, 4, 4, SEED)
        summary = summarize(FIXTURE, key, [])
        assert summary["status"] == "incomplete" and summary["pending"] == 4
        weighted = summary["sample_weighted_nonresponse_endpoints_not_confidence_intervals"]
        assert weighted["challenger"] == weighted["incumbent"] == {"low": 0, "high": 1}
        only_challenger = next(row for row in key["selection"] if row["stratum"] == "challenger_only")
        with self.assertRaisesRegex(ValueError, "source evidence"):
            summarize(FIXTURE, key, [{"review_id": only_challenger["review_id"],
                                     "bid_reference": only_challenger["bid_reference"],
                                     "outcome": "follow_up_supported", "evidence_reference": ""}])

    def test_summarize_rejects_changed_draw_doubled_rows_and_mutated_references(self):
        key = draw(FIXTURE, 4, 4, SEED)
        sample = worksheet(key)[0]
        with self.assertRaisesRegex(ValueError, "does not reproduce"):
            summarize(FIXTURE, {**key, "as_of": "2026-09-30"}, [sample])
        with self.assertRaisesRegex(ValueError, "duplicated"):
            summarize(FIXTURE, key, [sample, sample])
        with self.assertRaisesRegex(ValueError, "changed"):
            summarize(FIXTURE, key, [{**sample, "bid_reference": "10000000"}])
        with self.assertRaisesRegex(ValueError, "unknown outcome"):
            summarize(FIXTURE, key, [{**sample, "outcome": "fraud"}])


    def test_dashboard_snapshot_checks_content_and_excludes_challenger_abstention(self):
        payload = fake_dashboard()
        frozen = review_snapshot_from_dashboard(payload, "2026-10-01", "timing")
        assert frozen["incumbent_ids"] == ["101", "100"] and frozen["challenger_ids"] == ["100"]
        assert frozen["dataset_sha256"] == payload["snapshot_id"]
        with self.assertRaisesRegex(ValueError, "postdate"):
            review_snapshot_from_dashboard(payload, "2026-09-01", "timing")
        with self.assertRaisesRegex(ValueError, "checksum"):
            review_snapshot_from_dashboard({**payload, "unexpected": True}, "2026-10-01", "timing")
        with self.assertRaisesRegex(ValueError, "does not cover"):
            review_snapshot_from_dashboard(payload, "2026-10-01", "mixed")

    def test_cli_create_blind_worksheet_and_summarize_no_fabricated_outcomes(self):
        tmp_path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        script = Path(__file__).resolve().parent.parent / "blind_tender_review.py"
        dashboard = tmp_path / "dashboard.html"
        snapshot = tmp_path / "snapshot.json"
        key = tmp_path / "key.json"
        blinded = tmp_path / "blinded.csv"
        dashboard.write_text('<script id="dataset" type="application/json">' +
                             json.dumps(fake_dashboard()) + '</script>', encoding="utf-8")

        def invoke(*args):
            return subprocess.run([sys.executable, str(script), *map(str, args)], check=True,
                                  capture_output=True, text=True).stdout

        invoke("snapshot", "--dashboard", dashboard, "--as-of", "2026-10-01",
               "--challenger", "timing", "--output", snapshot)
        shared = ("--snapshot", snapshot, "--key", key, "--worksheet", blinded)
        invoke("draw", *shared, "--budget", 1, "--sample-size", 2, "--seed", SEED)
        with blinded.open(newline="", encoding="utf-8") as stream:
            assert all(row["outcome"] == "" for row in csv.DictReader(stream))
        report = json.loads(invoke("summarize", *shared))
        assert report["status"] == "incomplete" and report["pending"] == 2
        with self.assertRaisesRegex(ValueError, "separately"):
            write_draw(key, key, {})
        with self.assertRaisesRegex(ValueError, "no existing data"):
            write_draw(key, blinded, {})
