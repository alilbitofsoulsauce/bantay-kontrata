"""Synthetic, local-only coverage for the reviewer measurement sidecar."""
from copy import deepcopy
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tools.reviewer_measurement import CSV_FIELDS, ROSTER_FIELDS, measure, summarize_attempts


ROOT = Path(__file__).resolve().parents[1]
PRIVATE_LOCATION = "纸本第七页（合成）- PRIVATE_LOCATOR_jb5"
SOURCE_VERSION = "synthetic-source-version-jb5"
SOURCE_DIGEST = "a3" * 32


def row(i, *, condition="A", status="completed", seconds="600",
        disposition="unresolved", asserted="unknown", coverage="unknown",
        design="ranking", case=None):
    confirmed = disposition == "confirmed_discrepancy"
    return {
        "design": design, "condition": condition, "allocation_id": f"synthetic-alloc-{i}-jb5",
        "reviewer_id": f"synthetic-reviewer-{i}-jb5", "case_id": case or f"synthetic-case-{i}-jb5",
        "attempt_status": status, "elapsed_seconds": seconds,
        "coordinator_disposition": disposition,
        "source_version": SOURCE_VERSION if confirmed else "",
        "source_sha256": SOURCE_DIGEST if confirmed else "",
        "evidence_locator": PRIVATE_LOCATION if confirmed else "",
        "unsupported_assertion": asserted, "coverage": coverage,
    }


def example():
    return [
        row(1, disposition="confirmed_discrepancy", asserted="no", coverage="complete"),
        row(2, seconds="420", disposition="not_confirmed", asserted="yes", coverage="complete"),
        row(3, condition="B", status="timeout", seconds="360", coverage="none"),
        row(4, condition="B", status="inconclusive", seconds="540", coverage="partial"),
        row(5, condition="B", status="not_started", seconds=""),
    ]


def write_csv(path, rows, names=CSV_FIELDS):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=names)
        writer.writeheader()
        for item in rows:
            writer.writerow(item)


class ReviewerMeasurementTests(unittest.TestCase):
    def test_four_attempts_include_timeout_inconclusive_and_only_verified_cases_count(self):
        fixture = example()
        before = deepcopy(fixture)
        measured = summarize_attempts(fixture)
        self.assertEqual(fixture, before)
        self.assertEqual((measured["status"], measured["design"]), ("measured", "ranking"))
        all_rows = measured["overall"]
        self.assertEqual((all_rows["allocations"], all_rows["attempts"]), (5, 4))
        self.assertEqual((all_rows["unique_allocated_cases"], all_rows["unique_attempted_cases"]), (5, 4))
        self.assertEqual(all_rows["allocation_status_counts"], {
            "not_started": 1, "completed": 2, "inconclusive": 1, "timeout": 1, "abandoned": 0,
        })
        self.assertEqual(all_rows["confirmed_discrepancy_attempts"], 1)
        self.assertEqual(all_rows["unique_confirmed_discrepancy_cases"], 1)
        self.assertEqual(all_rows["unique_confirmed_discrepancy_cases_per_100_attempts"], 25)
        self.assertEqual((all_rows["elapsed_seconds"], all_rows["elapsed_minutes"]), (1920, 32))
        self.assertEqual(all_rows["minutes_per_confirmed_case"], 32)
        self.assertEqual(all_rows["unsupported_assertions"], {
            "attempts_yes": 1, "attempts_no": 1, "attempts_unknown": 2,
            "adjudicated_attempts": 2, "unique_cases_yes": 1,
        })
        coverage = all_rows["coverage"]
        self.assertEqual(coverage["attempts_by_status"], {
            "complete": 2, "partial": 1, "none": 1, "unknown": 0,
        })
        self.assertEqual(coverage["unique_cases_by_status"], coverage["attempts_by_status"])
        self.assertEqual(coverage["unique_cases_with_partial_or_complete"], 3)
        arm_a, arm_b = [measured["by_condition"][label] for label in ("A", "B")]
        self.assertEqual((arm_a["attempts"], arm_a["elapsed_minutes"]), (2, 17))
        self.assertEqual((arm_b["attempts"], arm_b["elapsed_minutes"]), (2, 15))
        self.assertEqual(arm_a["unique_confirmed_discrepancy_cases_per_100_attempts"], 50)
        self.assertEqual(arm_b["unique_confirmed_discrepancy_cases_per_100_attempts"], 0)
        self.assertIsNone(arm_b["minutes_per_confirmed_case"])
        public = json.dumps(measured, ensure_ascii=False, allow_nan=False)
        for item in fixture:
            for key in ("case_id", "reviewer_id", "allocation_id", "source_version",
                        "source_sha256", "evidence_locator"):
                if item[key]:
                    self.assertNotIn(item[key], public)

    def test_repeat_attempts_add_labor_but_overall_verifications_are_unique_by_case(self):
        fixture = example()
        fixture[0]["unsupported_assertion"] = "yes"
        fixture.append(row(
            6, condition="B", seconds="480", disposition="confirmed_discrepancy",
            asserted="yes", coverage="partial", case=fixture[0]["case_id"],
        ))
        measured = summarize_attempts(fixture)
        overall = measured["overall"]
        self.assertEqual((overall["allocations"], overall["attempts"]), (6, 5))
        self.assertEqual((overall["unique_allocated_cases"], overall["unique_attempted_cases"]), (5, 4))
        self.assertEqual(overall["confirmed_discrepancy_attempts"], 2)
        self.assertEqual(overall["unique_confirmed_discrepancy_cases"], 1)
        self.assertEqual(overall["unique_confirmed_discrepancy_cases_per_100_attempts"], 20)
        self.assertEqual(overall["elapsed_minutes"], 40)
        self.assertEqual(overall["minutes_per_confirmed_case"], 40)
        self.assertEqual(overall["unsupported_assertions"]["attempts_yes"], 3)
        self.assertEqual(overall["unsupported_assertions"]["unique_cases_yes"], 2)
        self.assertEqual(overall["coverage"]["attempts_by_status"]["partial"], 2)
        self.assertEqual(overall["coverage"]["unique_cases_with_partial_or_complete"], 3)
        # The same clerk-tested case appears in both conditions, not as two
        # independent confirmations in the overall result.
        for arm in measured["by_condition"].values():
            self.assertEqual(arm["unique_confirmed_discrepancy_cases"], 1)

    def test_no_attempt_is_distinct_from_an_attempt_with_no_confirmation(self):
        not_started = [row(7, status="not_started", seconds="", design="ui"),
                       row(8, condition="B", status="not_started", seconds="", design="ui")]
        idle = summarize_attempts(not_started)["overall"]
        self.assertEqual((idle["allocations"], idle["attempts"], idle["elapsed_minutes"]), (2, 0, 0))
        self.assertEqual(idle["allocation_status_counts"]["not_started"], 2)
        self.assertIsNone(idle["unique_confirmed_discrepancy_cases_per_100_attempts"])
        self.assertIsNone(idle["minutes_per_confirmed_case"])
        self.assertEqual(idle["unsupported_assertions"]["attempts_unknown"], 0)

        stopped = summarize_attempts(not_started + [
            row(9, condition="B", status="abandoned", seconds="30", design="ui"),
        ])["overall"]
        self.assertEqual((stopped["attempts"], stopped["elapsed_seconds"], stopped["elapsed_minutes"]),
                         (1, 30, 0.5))
        self.assertEqual(stopped["unique_confirmed_discrepancy_cases_per_100_attempts"], 0)
        self.assertIsNone(stopped["minutes_per_confirmed_case"])
        self.assertEqual(stopped["unsupported_assertions"]["attempts_yes"], 0)
        self.assertEqual(stopped["unsupported_assertions"]["attempts_unknown"], 1)
        self.assertEqual(stopped["unsupported_assertions"]["adjudicated_attempts"], 0)
        self.assertEqual(stopped["coverage"]["attempts_by_status"]["unknown"], 1)

    def test_duplicate_allocations_conflicting_source_pins_and_bad_adjudication_fail_closed(self):
        baseline = example()
        duplicates = baseline + [dict(baseline[0])]
        dispute = baseline + [dict(baseline[0], allocation_id="different-allocation-jb5",
                                   source_sha256="c2" * 32)]
        for fixture in (duplicates, dispute, baseline + [row(6, design="ui")]):
            with self.assertRaises(ValueError):
                summarize_attempts(fixture)

        for field, value in (
            ("source_version", ""), ("source_sha256", SOURCE_DIGEST.upper()),
            ("evidence_locator", "   "), ("elapsed_seconds", "-1"), ("elapsed_seconds", "0"),
            ("elapsed_seconds", "12.5"), ("elapsed_seconds", "604801"),
            ("attempt_status", "timeout"), ("attempt_status", "not_started"),
            ("coordinator_disposition", "not adjudicated"), ("unsupported_assertion", "maybe"),
            ("coverage", "verified"), ("condition", "C"),
        ):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                summarize_attempts([dict(baseline[0], **{field: value}), *baseline[1:]])
        with self.assertRaises(ValueError):
            summarize_attempts([*baseline[:-1], dict(baseline[-1], unsupported_assertion="yes")])

    def test_csv_adapter_matches_pure_counts_and_malformed_input_has_no_private_echo(self):
        fixtures = example()
        with TemporaryDirectory(prefix="synthetic-reviewer-measurement-") as tmp:
            path = Path(tmp) / "private-source-filename-jb5.csv"
            write_csv(path, fixtures)
            self.assertEqual(measure(path), summarize_attempts(fixtures))

            write_csv(path, fixtures, names=tuple(reversed(CSV_FIELDS)))
            with self.assertRaises(ValueError):
                measure(path)

            write_csv(path, [*fixtures, dict(fixtures[0])])
            cli = subprocess.run(
                [sys.executable, "-B", str(ROOT / "tools" / "reviewer_measurement.py"),
                 "--attempts", str(path)], capture_output=True, encoding="utf-8", timeout=20,
            )
        self.assertNotEqual(cli.returncode, 0)
        self.assertFalse(cli.stdout.strip())
        error = json.loads(cli.stderr)
        self.assertEqual(error["status"], "input_error")
        for secret in (path.name, PRIVATE_LOCATION, SOURCE_DIGEST, SOURCE_VERSION, fixtures[0]["case_id"]):
            self.assertNotIn(secret, cli.stderr)


def frozen_roster(rows):
    return [{key: item[key] for key in ROSTER_FIELDS} for item in rows]


def frozen_pilot_example():
    rows = [
        row(i, condition="A" if i <= 10 else "B",
            disposition="confirmed_discrepancy" if i in (1, 11, 12) else "unresolved",
            coverage="complete" if i in (1, 11, 12) else "unknown")
        for i in range(1, 21)
    ]
    rows[1].update(attempt_status="timeout", elapsed_seconds="120")
    for index in (2, 19):
        rows[index].update(attempt_status="not_started", elapsed_seconds="")
    return rows[:3] + rows[10:18] + rows[19:], frozen_roster(rows)


class FrozenRosterMeasurementTests(unittest.TestCase):
    def test_same_ten_assignments_per_arm_reverse_the_attempt_only_comparison(self):
        logged, roster = frozen_pilot_example()
        before = deepcopy((logged, roster))
        legacy = summarize_attempts(logged)
        measured = summarize_attempts(iter(reversed(logged)), roster=iter(roster))
        self.assertEqual((logged, roster), before)
        self.assertEqual({key: value for key, value in measured.items() if key != "roster"}, legacy)

        a, b = [measured["by_condition"][arm] for arm in ("A", "B")]
        self.assertEqual((a["attempts"], b["attempts"]), (2, 8))
        self.assertEqual((a["unique_confirmed_discrepancy_cases"], b["unique_confirmed_discrepancy_cases"]), (1, 2))
        self.assertEqual((a["unique_confirmed_discrepancy_cases_per_100_attempts"],
                          b["unique_confirmed_discrepancy_cases_per_100_attempts"]), (50, 25))
        self.assertEqual((a["elapsed_seconds"], b["elapsed_seconds"]), (720, 4800))
        assigned = measured["roster"]
        groups = [
            (assigned["by_condition"]["A"], 10, 3, 7, 1, 1, 1, 10),
            (assigned["by_condition"]["B"], 10, 9, 1, 1, 6, 2, 20),
            (assigned["overall"], 20, 12, 8, 2, 7, 3, 15),
        ]
        for result, n, logged_n, missing, not_started, unresolved, found, yield_per_100 in groups:
            self.assertEqual(result, {
                "assigned_allocations": n,
                "unique_assigned_cases": n,
                "logged_allocations": logged_n,
                "missing_allocations": missing,
                "explicit_not_started_allocations": not_started,
                "coverage_complete": False,
                "logged_unresolved_attempts": unresolved,
                "confirmed_discrepancy_allocations_logged": found,
                "unique_confirmed_discrepancy_cases_logged": found,
                "confirmed_discrepancy_allocations_logged_per_100_assigned": yield_per_100,
                "unique_confirmed_discrepancy_cases_logged_per_100_assigned_cases": yield_per_100,
            })
        # Absent log rows and explicit non-starts are not attempted reviews,
        # adjudicated negatives, source checks, or elapsed review labor.
        self.assertEqual((a["allocation_status_counts"]["not_started"],
                          b["allocation_status_counts"]["not_started"]), (1, 1))
        self.assertEqual(a["coverage"]["attempts_by_status"]["unknown"], 1)
        self.assertEqual(b["coverage"]["attempts_by_status"]["unknown"], 6)
        serialized = json.dumps(measured, ensure_ascii=False, allow_nan=False)
        for item in [*logged, *roster]:
            for key in ("allocation_id", "case_id", "reviewer_id", "source_version", "source_sha256", "evidence_locator"):
                if item.get(key):
                    self.assertNotIn(item[key], serialized)

    def test_distinct_allocations_of_the_same_case_do_not_multiply_distinct_findings(self):
        x = row(1, disposition="confirmed_discrepancy")
        y = row(2, condition="B", disposition="confirmed_discrepancy", case=x["case_id"])
        z = row(3, condition="B", status="not_started", seconds="")
        measured = summarize_attempts([x, y, z], roster=frozen_roster([x, y, z]))["roster"]
        self.assertTrue(measured["overall"]["coverage_complete"])
        self.assertEqual(measured["overall"]["assigned_allocations"], 3)
        self.assertEqual(measured["overall"]["unique_assigned_cases"], 2)
        self.assertEqual(measured["overall"]["confirmed_discrepancy_allocations_logged"], 2)
        self.assertEqual(measured["overall"]["unique_confirmed_discrepancy_cases_logged"], 1)
        self.assertEqual(measured["overall"]["confirmed_discrepancy_allocations_logged_per_100_assigned"], 66.666667)
        self.assertEqual(measured["overall"]["unique_confirmed_discrepancy_cases_logged_per_100_assigned_cases"], 50)
        self.assertEqual(measured["by_condition"]["A"]["unique_confirmed_discrepancy_cases_logged"], 1)
        self.assertEqual(measured["by_condition"]["B"]["unique_confirmed_discrepancy_cases_logged"], 1)

    def test_header_only_attempts_are_all_missing_with_valid_roster_not_no_review_evidence(self):
        roster = frozen_roster([row(1, design="ui"), row(2, design="ui")])
        self.assertEqual(ROSTER_FIELDS, ("design", "condition", "allocation_id", "reviewer_id", "case_id"))
        with TemporaryDirectory(prefix="synthetic-frozen-roster-") as tmp:
            root = Path(tmp)
            attempt_path, roster_path = root / "unlogged.csv", root / "assignments.csv"
            write_csv(attempt_path, [])
            write_csv(roster_path, roster, ROSTER_FIELDS)
            with self.assertRaises(ValueError):
                measure(attempt_path)
            measured = measure(attempt_path, roster_path=roster_path)
            self.assertEqual(measured, summarize_attempts([], roster=roster))
            cli = subprocess.run(
                [sys.executable, "-B", str(ROOT / "tools" / "reviewer_measurement.py"),
                 "--attempts", str(attempt_path), "--roster", str(roster_path)],
                capture_output=True, encoding="utf-8", timeout=20,
            )
            write_csv(roster_path, roster, tuple(reversed(ROSTER_FIELDS)))
            with self.assertRaisesRegex(ValueError, "^roster_invalid_header$"):
                measure(attempt_path, roster_path=roster_path)
        self.assertEqual(cli.returncode, 0, cli.stdout + cli.stderr)
        self.assertEqual(json.loads(cli.stdout), measured)
        self.assertEqual(measured["design"], "ui")
        self.assertEqual((measured["overall"]["allocations"], measured["overall"]["attempts"]), (0, 0))
        self.assertIsNone(measured["overall"]["unique_confirmed_discrepancy_cases_per_100_attempts"])
        overall = measured["roster"]["overall"]
        self.assertFalse(overall["coverage_complete"])
        self.assertEqual((overall["assigned_allocations"], overall["logged_allocations"],
                          overall["missing_allocations"], overall["explicit_not_started_allocations"]), (2, 0, 2, 0))
        self.assertEqual(overall["confirmed_discrepancy_allocations_logged_per_100_assigned"], 0)
        self.assertEqual(overall["logged_unresolved_attempts"], 0)
        empty_arm = measured["roster"]["by_condition"]["B"]
        self.assertEqual(empty_arm["assigned_allocations"], 0)
        self.assertIsNone(empty_arm["confirmed_discrepancy_allocations_logged_per_100_assigned"])
        self.assertIsNone(empty_arm["unique_confirmed_discrepancy_cases_logged_per_100_assigned_cases"])

    def test_duplicate_unassigned_and_mismatched_allocations_fail_without_partial_aggregate(self):
        logged, roster = frozen_pilot_example()
        cases = [
            ("empty_roster", logged, []),
            ("duplicate_roster_allocation", logged, [*roster, dict(roster[0])]),
            ("duplicate_allocation", [*logged, dict(logged[0])], roster),
            ("unassigned_allocation", [*logged, row(21)], roster),
            ("mixed_roster_designs", logged, [dict(roster[0], design="ui"), *roster[1:]]),
            ("roster_assignment_mismatch", [dict(logged[0], case_id=roster[1]["case_id"])], roster),
            ("roster_assignment_mismatch", [dict(logged[0], reviewer_id=roster[1]["reviewer_id"])], roster),
            ("roster_assignment_mismatch", [dict(logged[0], condition="B")], roster),
            ("roster_assignment_mismatch", [dict(logged[0], design="ui")], roster),
        ]
        for index, (code, rows, frozen) in enumerate(cases):
            with self.subTest(index=index, code=code), self.assertRaisesRegex(ValueError, f"^{code}$"):
                summarize_attempts(rows, roster=frozen)


    def test_no_roster_preserves_exact_version_one_report_and_cli_json(self):
        # Exact original sidecar report for example(), measured before adding
        # the roster option; use normalized LF for platform-independent stdout.
        golden = "8f5e247352bc68d96dc665a896caa50ad93cfaaec7c557e00d5ba3e0cc57d246"
        measured = summarize_attempts(example())
        canonical = json.dumps(measured, ensure_ascii=True, indent=2, allow_nan=False) + "\n"
        self.assertEqual(sha256(canonical.encode("utf-8")).hexdigest(), golden)
        with TemporaryDirectory(prefix="synthetic-legacy-measurement-") as tmp:
            path = Path(tmp) / "attempts.csv"
            write_csv(path, example())
            self.assertEqual(measure(path), measured)
            cli = subprocess.run(
                [sys.executable, "-B", str(ROOT / "tools" / "reviewer_measurement.py"), "--attempts", str(path)],
                capture_output=True, encoding="utf-8", timeout=20,
            )
        self.assertEqual(cli.returncode, 0, cli.stdout + cli.stderr)
        self.assertEqual(sha256(cli.stdout.encode("utf-8")).hexdigest(), golden)

if __name__ == "__main__":
    unittest.main()
