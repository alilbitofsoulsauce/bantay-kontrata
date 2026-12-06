"""Offline contract, provenance and no-promotion tests for bulletin inventory."""

from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from stage_philgeps_bulletin import (
    FORMAT, MAX_BYTES, NOTICE_URL, assemble_bulletin, scan_bulletin,
)
from stage_philgeps_sources import ROOT


FIXTURE = ROOT / "docs" / "fixtures" / "tagum_modern_former_opportunities_20261116_20261122.json"
# This is the pre-existing digest recorded alongside the blank usability worksheet.
FIXTURE_SHA = "c392c866eafdeda3363ff1260814377c441ca0a1d9e4bd9b83c264a3d9d60605"
ADJACENT = FIXTURE.with_name("tagum_modern_former_opportunities_20261123_20261129.json")
ADJACENT_SHA = "1c23046235dd30ed7ab1a5b11240bed146dc0ea9d122db943f91a374d10865fe"


class BulletinStageTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.snapshot = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def fixture(self, value, name="capture.json"):
        path = self.scratch / name
        path.write_bytes(json.dumps(value, ensure_ascii=False).encode("utf-8"))
        return path

    def test_real_fixture_is_bounded_and_contains_no_evaluation(self):
        report = assemble_bulletin([FIXTURE], [FIXTURE_SHA])
        self.assertEqual(report["schema"], FORMAT)
        self.assertEqual(report["capture_count"], 1)
        self.assertEqual(report["distinct_case_count"], 28)
        self.assertEqual(report["observed_row_count"], 28)
        self.assertEqual(report["known_unblinded_case_count"], 1)
        self.assertEqual(report["captured_human_outcomes"], 0)
        self.assertFalse(report["score_eligible"])
        self.assertFalse(report["holdout_eligible"])
        self.assertFalse(report["coverage"]["complete_city_coverage"])
        self.assertFalse(report["coverage"]["publication_time_snapshot"])
        self.assertFalse(report["coverage"]["includes_all_statuses"])
        self.assertFalse(report["coverage"]["includes_legacy"])
        self.assertIsNone(report["coverage"]["publisher_total"])
        capture = report["captures"][0]
        self.assertEqual(capture["detail_pages_individually_checked"], ["143437"])
        self.assertEqual(capture["unblinded_exclusions"], ["143437"])
        self.assertEqual(capture["query"]["publish_date_from"], "16-Nov-2026")
        self.assertEqual(capture["query"]["publish_date_to"], "22-Nov-2026")
        self.assertTrue(report["cases"]["modern:tender:143437"]["known_unblinded"])
        worked = next(x for x in capture["observations"] if x["case_id"] == "modern:tender:143437")
        amendment = capture["declared_amendment_example"]
        displayed = datetime.fromisoformat(worked["displayed_portal_close_local"])
        self.assertEqual(displayed, datetime.fromisoformat(amendment["amended_submission_deadline"]))
        self.assertNotEqual(displayed, datetime.fromisoformat(amendment["original_submission_deadline"]))
        self.assertNotIn("submission_deadline", worked["raw"])

    def test_two_actual_captures_keep_bounded_coverage_and_separate_event_times(self):
        report = assemble_bulletin([FIXTURE, ADJACENT], [FIXTURE_SHA, ADJACENT_SHA])
        self.assertEqual(report["capture_count"], 2)
        self.assertEqual(report["observed_row_count"], 39)
        self.assertEqual(report["distinct_case_count"], 39)
        self.assertEqual(report["known_unblinded_case_count"], 2)
        self.assertEqual(report["unresolved_case_count"], 0)
        self.assertFalse(report["holdout_eligible"])
        capture = next(c for c in report["captures"] if c["fixture_sha256"] == ADJACENT_SHA)
        self.assertEqual(capture["observed_status_counts"], {"Closed": 9, "Failed": 2})
        self.assertFalse(capture["listing_navigation"]["carries_query"])
        self.assertFalse(capture["listing_navigation"]["filtered_total_reported"])
        detail = capture["detail_route_example"]
        self.assertEqual(detail["comparison_status"], "matching_display_fields")
        observed = detail["declared_observation"]
        self.assertEqual(observed["notice_reference"], "161873")
        self.assertTrue(report["cases"]["modern:tender:161873"]["known_unblinded"])
        self.assertEqual(observed["displayed_bid_supplement_count"], 0)
        self.assertEqual(len({observed["detail_portal_close"],
                              observed["invitation_submission_as_displayed"],
                              observed["invitation_opening_as_displayed"]}), 3)

    def test_rejects_mismatched_navigation_counts_or_detail_identity(self):
        second = json.loads(ADJACENT.read_text(encoding="utf-8"))
        for field, attr, value, error in (
            ("listing_navigation", "displayed_count", 100, "navigation counts"),
            ("listing_navigation", "carries_query", True, "non-query-carrying"),
            ("detail_route_example", "detail_url", NOTICE_URL + "161874", "matching official URL"),
            ("detail_route_example", "displayed_bid_supplement_count", False, "supplement count"),
        ):
            with self.subTest(attr=attr):
                altered = deepcopy(second)
                altered[field][attr] = value
                with self.assertRaisesRegex(ValueError, error):
                    scan_bulletin(self.fixture(altered))

    def test_repeated_rows_and_identical_copies_are_counted_not_double_promoted(self):
        self.snapshot["rows"].append(deepcopy(self.snapshot["rows"][0]))
        self.snapshot["row_count"] += 1
        one = self.fixture(self.snapshot, "one.json")
        two = self.fixture(self.snapshot, "copy.json")
        report = assemble_bulletin([two, one, two])
        self.assertEqual(report, assemble_bulletin([one]))
        self.assertEqual(report["capture_count"], 1)
        self.assertEqual(report["observed_row_count"], 29)
        self.assertEqual(report["distinct_case_count"], 28)
        self.assertEqual(report["exact_repeat_rows_within_captures"], 1)
        case = report["cases"]["modern:tender:143437"]
        self.assertEqual(case["occurrences"][0]["row_numbers"], [1, 29])
        self.assertIsNone(case["selected_observation"])

    def test_conflicting_rows_inside_the_same_claimed_capture_fail(self):
        self.snapshot["rows"].append({**self.snapshot["rows"][0], "notice_title": "Different title"})
        self.snapshot["row_count"] += 1
        with self.assertRaisesRegex(ValueError, "Conflicting duplicate notice reference"):
            scan_bulletin(self.fixture(self.snapshot))

    def test_cross_capture_revisions_are_retained_unresolved_not_ranked(self):
        second = deepcopy(self.snapshot)
        second["observed_at_minute"] = "2026-12-06T19:30+08:00"
        second["rows"][0]["portal_closing"] = "01-Dec-2026 06:00 PM"
        path = self.fixture(second)
        report = assemble_bulletin([FIXTURE, path])
        self.assertEqual(report, assemble_bulletin([path, FIXTURE]))
        self.assertEqual(report["capture_count"], 2)
        self.assertEqual(report["observed_row_count"], 56)
        self.assertEqual(report["distinct_case_count"], 28)
        self.assertEqual(report["unresolved_case_count"], 1)
        worked = report["cases"]["modern:tender:143437"]
        self.assertEqual(worked["comparison_status"], "unresolved_display_disagreement")
        self.assertEqual(len(worked["occurrences"]), 2)
        self.assertIsNone(worked["selected_observation"])
        self.assertTrue(worked["known_unblinded"])
        self.assertEqual(report["cases"]["modern:tender:154946"]["comparison_status"],
                         "consistent_display_observations")

    def test_conflicting_fixtures_claiming_the_same_observation_fail(self):
        self.snapshot["rows"][0]["notice_title"] = "Transcription disagreement for same minute"
        with self.assertRaisesRegex(ValueError, "same query window and observation minute"):
            assemble_bulletin([FIXTURE, self.fixture(self.snapshot)])

    def test_source_scope_date_and_identity_mismatches_are_rejected(self):
        for field, value, message in (
            ("detail_url", "https://philgeps.gov.ph.example/Indexes/viewLiveTenderDetails/143437", "detail URL"),
            ("detail_url", NOTICE_URL + "143438", "detail URL"),
            ("detail_url", NOTICE_URL + "143437?sid=ignored", "detail URL"),
            ("notice_reference", "0143437", "Invalid notice reference"),
            ("notice_reference", "１４３４３７", "Invalid notice reference"),
            ("agency_name", "CITY OF TAGUM ELEMENTARY SCHOOL", "configured buyer"),
            ("status", "Open", "Former Opportunities statuses"),
            ("publish_date", "15-Nov-2026", "outside the declared query window"),
            ("portal_closing", "01-Dec-2026 00:00 PM", "Displayed portal close"),
            ("fraud_label", "follow_up", "do not match the capture schema"),
        ):
            with self.subTest(field=field, value=value):
                changed = deepcopy(self.snapshot)
                changed["rows"][0][field] = value
                with self.assertRaisesRegex(ValueError, message):
                    scan_bulletin(self.fixture(changed))
        for field, value, message in (
            ("schema_version", True, "schema version"),
            ("source_page", "https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/143437", "allowlist"),
            ("source_system", "legacy", "allowlist"),
            ("observed_at_minute", "2026-12-06T19:29+00:00", "08:00 offset"),
            ("row_count", 27, "Declared row count"),
            ("detail_pages_individually_checked", ["999"], "unknown notice reference"),
            ("unblinded_exclusions", [], "must remain excluded"),
        ):
            with self.subTest(field=field, value=value):
                with self.assertRaisesRegex(ValueError, message):
                    scan_bulletin(self.fixture({**self.snapshot, field: value}))

    def test_digest_bounds_duplicate_json_and_uri_input(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            scan_bulletin(FIXTURE, "0" * 64)
        malformed = self.scratch / "malformed.json"
        malformed.write_bytes(b'{"source_system":"legacy","source_system":"mPhilGEPS"}')
        with self.assertRaisesRegex(ValueError, "Repeated field"):
            scan_bulletin(malformed)
        malformed.write_bytes(b'{"row_count":NaN}')
        with self.assertRaisesRegex(ValueError, "Non-finite"):
            scan_bulletin(malformed)
        malformed.write_bytes(b" " * (MAX_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "size limit"):
            scan_bulletin(malformed)
        with self.assertRaisesRegex(ValueError, "local regular"):
            scan_bulletin("https://philgeps.gov.ph/bulletin.json")

    def test_cli_scratch_artifact_is_idempotent_and_not_replaced_on_failure(self):
        output = self.scratch / "output.json"
        cmd = [
            sys.executable, "-B", str(ROOT / "stage_philgeps_bulletin.py"), "--input", str(FIXTURE),
            "--expected-sha256", FIXTURE_SHA, "--output", str(output),
        ]
        self.assertEqual(json.loads(subprocess.check_output(cmd, text=True))["state"], "created")
        raw = output.read_bytes()
        self.assertEqual(json.loads(subprocess.check_output(cmd, text=True))["state"], "identical")
        failed = subprocess.run([*cmd[:6], "0" * 64, *cmd[7:]], capture_output=True, text=True)
        self.assertEqual(failed.returncode, 2)
        self.assertIn("SHA-256", failed.stderr)
        denied = subprocess.run([*cmd[:-1], str(ROOT / "review" / "never-stage-this.json")],
                                capture_output=True, text=True)
        self.assertEqual(denied.returncode, 2)
        self.assertIn("outside the checkout", denied.stderr)
        self.assertEqual(sha256(output.read_bytes()).digest(), sha256(raw).digest())


if __name__ == "__main__":
    unittest.main()
