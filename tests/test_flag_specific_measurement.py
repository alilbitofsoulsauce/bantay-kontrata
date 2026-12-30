"""Private coordinator inputs, synthetic assignments only; no review DB or network."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tools.reviewer_measurement import CSV_FIELDS, MeasurementInputError, summarize_attempts


ID = ("design", "condition", "allocation_id", "reviewer_id", "case_id")
PLAN = (*ID, "criterion_id")
ADJ = (*PLAN, "outcome")
SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "reviewer_measurement.py"


def fixture():
    def attempt(n, arm, confirmed):
        return {
            "design": "ranking", "condition": arm, "allocation_id": f"private-alloc-{n}",
            "reviewer_id": f"private-reviewer-{n}", "case_id": f"private-case-{n}",
            "attempt_status": "completed" if confirmed else "inconclusive", "elapsed_seconds": "120",
            "coordinator_disposition": "confirmed_discrepancy" if confirmed else "unresolved",
            "source_version": f"private-v{n}" if confirmed else "",
            "source_sha256": str(n) * 64 if confirmed else "",
            "evidence_locator": f"private-locator-{n}" if confirmed else "",
            "unsupported_assertion": "no" if confirmed else "unknown",
            "coverage": "partial" if confirmed else "unknown",
        }
    rows = [attempt(1, "A", True), attempt(2, "A", True), attempt(3, "B", False)]
    roster = [{k: r[k] for k in ID} for r in rows]
    plan = [dict(r, criterion_id=f"private-check-{i}") for i, r in enumerate(roster)]
    outcomes = [dict(plan[0], outcome="matched"), dict(plan[1], outcome="unrelated_discrepancy")]
    return rows, roster, plan, outcomes


def write(path, names, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, names)
        out.writeheader()
        out.writerows(rows)


class FlagSpecificMeasurementTests(unittest.TestCase):
    def test_documented_unrelated_discrepancy_does_not_validate_the_flag(self):
        rows, roster, plan, outcomes = fixture()
        # Permute all files independently: never infer identity from row order.
        report = summarize_attempts(rows[::-1], roster, plan[::-1], outcomes[::-1])
        self.assertEqual(report["roster"]["overall"]["confirmed_discrepancy_allocations_logged_per_100_assigned"],
                         66.666667)
        flag = report["flag_adjudication"]
        self.assertEqual(flag["overall"]["assigned_allocations"], 3)
        self.assertEqual(flag["overall"]["outcome_counts"], {
            "matched": 1, "unrelated_discrepancy": 1, "assessed_no_match": 0, "unassessed": 1,
        })
        self.assertEqual(flag["overall"]["matched_per_100_assigned"], 33.333333)
        self.assertEqual(flag["by_condition"]["A"]["matched_per_100_assigned"], 50)
        self.assertEqual(flag["by_condition"]["B"]["outcome_counts"]["unassessed"], 1)
        self.assertEqual(flag["by_condition"]["B"]["matched_per_100_assigned"], 0)
        self.assertNotIn("private-", json.dumps(report))
        self.assertNotIn(rows[0]["source_sha256"], json.dumps(report))

    def test_unstarted_unlogged_and_omitted_are_unassessed_not_negatives(self):
        rows, roster, plan, _ = fixture()
        rows[2].update(attempt_status="not_started", elapsed_seconds="")
        for logged in ([], rows[2:], rows):
            for adjudications in ([], [dict(plan[2], outcome="unassessed")]):
                with self.subTest(logs=len(logged), adjudications=len(adjudications)):
                    flag = summarize_attempts(logged, roster, plan, adjudications)["flag_adjudication"]
                    self.assertEqual(flag["overall"]["assigned_allocations"], 3)
                    self.assertEqual(flag["overall"]["outcome_counts"], {
                        "matched": 0, "unrelated_discrepancy": 0, "assessed_no_match": 0, "unassessed": 3,
                    })
        only_a = summarize_attempts(rows[:1], roster[:1], plan[:1], [])["flag_adjudication"]
        self.assertIsNone(only_a["by_condition"]["B"]["matched_per_100_assigned"])

    def test_plan_is_complete_unique_and_adjudications_join_the_exact_criterion(self):
        rows, roster, plan, outcomes = fixture()
        extra = dict(plan[0], allocation_id="private-unassigned")
        for bad in (plan[:-1], plan + [plan[0]], plan + [extra], [dict(plan[0], criterion_id="bad key"), *plan[1:]]):
            with self.subTest(plan=bad), self.assertRaises(MeasurementInputError):
                summarize_attempts(rows, roster, bad, outcomes)
        for prop, value in (("reviewer_id", "private-other"), ("case_id", "private-other"),
                            ("condition", "B"), ("design", "ui"), ("allocation_id", "private-other")):
            with self.subTest(plan_prop=prop), self.assertRaises(MeasurementInputError):
                summarize_attempts(rows, roster, [dict(plan[0], **{prop: value}), *plan[1:]], outcomes)
        for prop, value in (("reviewer_id", "private-other"), ("case_id", "private-other"), ("condition", "B"),
                            ("design", "ui"), ("allocation_id", "private-other"), ("criterion_id", plan[1]["criterion_id"]),
                            ("outcome", "private-unrecognized")):
            with self.subTest(adjudication_prop=prop), self.assertRaises(MeasurementInputError):
                summarize_attempts(rows, roster, plan, [dict(outcomes[0], **{prop: value})])
        with self.assertRaises(MeasurementInputError):
            summarize_attempts(rows, roster, plan, outcomes + [outcomes[0]])

    def test_requires_coordinator_evidence_and_complete_coverage_for_assessed_no_match(self):
        rows, roster, plan, _ = fixture()
        assessed = [dict(plan[0], outcome="assessed_no_match")]
        assessed_rows = [dict(rows[0], coordinator_disposition="not_confirmed", coverage="complete"), *rows[1:]]
        flag = summarize_attempts(assessed_rows, roster, plan, assessed)["flag_adjudication"]
        self.assertEqual(flag["overall"]["outcome_counts"]["assessed_no_match"], 1)
        for change in ({"coverage": "partial"}, {"coverage": "unknown"}, {"coverage": "none"},
                       {"coordinator_disposition": "unresolved"}, {"evidence_locator": ""},
                       {"source_version": "", "source_sha256": "", "evidence_locator": ""}):
            with self.subTest(change=change), self.assertRaises(MeasurementInputError):
                summarize_attempts([dict(assessed_rows[0], **change), *rows[1:]], roster, plan, assessed)
        for status in ("matched", "unrelated_discrepancy"):
            for invalid in (rows[1:], assessed_rows,
                            [dict(rows[0], coverage="none"), *rows[1:]],
                            [dict(rows[0], coverage="unknown"), *rows[1:]],
                            [dict(rows[0], evidence_locator=""), *rows[1:]],
                            [dict(rows[0], attempt_status="timeout", coordinator_disposition="unresolved"), *rows[1:]]):
                with self.subTest(status=status), self.assertRaises(MeasurementInputError):
                    summarize_attempts(invalid, roster, plan, [dict(plan[0], outcome=status)])

    def test_duplicate_case_distinct_review_allocations_are_not_independent_cases(self):
        rows, _, _, _ = fixture()
        rows[1].update(case_id=rows[0]["case_id"], condition="B")
        roster = [{k: row[k] for k in ID} for row in rows]
        plan = [dict(row, criterion_id=f"private-distinct-{i}") for i, row in enumerate(roster)]
        outcomes = [dict(p, outcome="matched") for p in plan[:2]]
        result = summarize_attempts(rows, roster, plan, outcomes)
        self.assertEqual(result["overall"]["unique_confirmed_discrepancy_cases"], 1)
        self.assertEqual(result["flag_adjudication"]["overall"]["outcome_counts"]["matched"], 2)
        self.assertEqual(result["flag_adjudication"]["overall"]["assigned_allocations"], 3)

    def test_cli_default_goldens_pair_requirements_aggregate_and_safe_errors(self):
        rows, roster, plan, outcomes = fixture()
        with TemporaryDirectory(prefix="private-synthetic-measurement-") as tmp:
            paths = [Path(tmp) / f"private-file-{i}.csv" for i in range(4)]
            for path, header, records in zip(paths, (CSV_FIELDS, ID, PLAN, ADJ), (rows, roster, plan, outcomes)):
                write(path, header, records)
            options = [("--attempts", paths[0]), ("--roster", paths[1]), ("--flag-plan", paths[2]),
                       ("--flag-adjudications", paths[3])]

            def run(*indices):
                args = [str(arg) for i in indices for arg in options[i]]
                return subprocess.run([sys.executable, "-B", str(SCRIPT), *args], capture_output=True,
                                      encoding="utf-8", timeout=20)

            # SHA-256 of pre-feature CLI serialization (LF; independent engine ce4dfd3c).
            for indices, golden in (((0,), "0874cd5bf101cef12bc3e8534aede98677c357ef55ab87a3676cd79f4e93934e"),
                                    ((0, 1), "c9d8703a1b21c89688767b4f3a5edfe42278490bbed3d9750f98ac1c36e537a7")):
                cmd = run(*indices)
                self.assertEqual((cmd.returncode, cmd.stderr), (0, ""))
                self.assertEqual(sha256(cmd.stdout.encode("utf-8")).hexdigest(), golden)
            cmd = run(0, 1, 2, 3)
            self.assertEqual((cmd.returncode, cmd.stderr), (0, ""))
            self.assertEqual(json.loads(cmd.stdout)["flag_adjudication"]["overall"]["matched_per_100_assigned"], 33.333333)
            self.assertNotIn("private-", cmd.stdout)

            def safe_failure(cmd):
                self.assertNotEqual(cmd.returncode, 0)
                self.assertEqual(cmd.stdout, "")
                error = json.loads(cmd.stderr)
                self.assertEqual(set(error), {"status", "code"})
                self.assertEqual(error["status"], "input_error")
                self.assertRegex(error["code"], r"^[a-z0-9_]+$")
                self.assertNotIn("private-", cmd.stderr)

            for partial in ((0, 1, 2), (0, 1, 3), (0, 2, 3)):
                safe_failure(run(*partial))
            write(paths[3], ADJ, [dict(outcomes[0], criterion_id="private-not-the-predeclared-check")])
            safe_failure(run(0, 1, 2, 3))
            write(paths[3], tuple(reversed(ADJ)), outcomes)
            safe_failure(run(0, 1, 2, 3))
            write(paths[2], tuple(reversed(PLAN)), plan)
            write(paths[3], ADJ, outcomes)
            safe_failure(run(0, 1, 2, 3))


if __name__ == "__main__":
    unittest.main()
