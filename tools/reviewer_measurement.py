"""Local aggregate measurement of trusted coordinator records, not a pilot verdict."""
from __future__ import annotations

import argparse
import csv
import io
import json
from pathlib import Path
import re
import sys

CSV_FIELDS = (
    "design", "condition", "allocation_id", "reviewer_id", "case_id", "attempt_status",
    "elapsed_seconds", "coordinator_disposition", "source_version", "source_sha256",
    "evidence_locator", "unsupported_assertion", "coverage",
)
ROSTER_FIELDS = ("design", "condition", "allocation_id", "reviewer_id", "case_id")
FLAG_PLAN_FIELDS = ROSTER_FIELDS + ("criterion_id",)
FLAG_ADJUDICATION_FIELDS = FLAG_PLAN_FIELDS + ("outcome",)
FLAG_OUTCOMES = ("matched", "unrelated_discrepancy", "assessed_no_match", "unassessed")
DESIGNS = ("ranking", "ui")
CONDITIONS = ("A", "B")
ATTEMPT_STATUSES = ("not_started", "completed", "inconclusive", "timeout", "abandoned")
DISPOSITIONS = ("confirmed_discrepancy", "not_confirmed", "unresolved")
UNSUPPORTED = ("yes", "no", "unknown")
COVERAGE = ("complete", "partial", "none", "unknown")
MAX_INPUT_BYTES = 1024 * 1024
MAX_ROWS = 10_000
MAX_ELAPSED = 7 * 24 * 60 * 60
OPAQUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,95}")
SOURCE_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}")
SHA256 = re.compile(r"[0-9a-f]{64}")
SCOPE = (
    "Recorded operational allocations in one design only. Only positive elapsed attempt time, "
    "including source checking, contributes to effort. Source references and dispositions are "
    "attested by the coordinator, not independently authenticated or retrieved. 'Not confirmed' "
    "is not a verified negative. Conditions are not paired, no overlap is allocated to queues, "
    "and distinct-case counts across conditions or coverage states are not additive. No pilot verdict."
)
ROSTER_SCOPE = (
    "Counts use the supplied roster, not an independently authenticated or time-verified assignment plan. "
    "Coverage complete means every assignment has a log row, not complete evidence or review. "
    "Missing logs, explicit not_started rows, and unresolved attempted reviews are separate. "
    "Zero logged confirmations neither rules out unlogged findings nor verifies a negative. "
    "Distinct-case counts across conditions are not additive. No pilot verdict."
)

FLAG_SCOPE = (
    "One coordinator-designated criterion and at most one recorded discrepancy per supplied roster allocation. "
    "Each judgment classifies the completed attempt's existing citation; the coordinator checks its relevance. "
    "Matched means that citation supports the designated criterion as adjudicated by the coordinator. "
    "An unrelated discrepancy leaves the criterion unresolved, not ruled out. Assessed no match is limited to "
    "the evidence reviewed; it does not establish compliance. Missing judgments and logs are unassessed, "
    "not negatives. Rates use all assigned allocations, including those not started. The supplied files do "
    "not authenticate evidence, establish when criteria were chosen, or prove identical evidence was offered. "
    "No corruption verdict or estimate of detection accuracy."
)


class MeasurementInputError(ValueError):
    """A safe static code for invalid input, with no source values attached."""


def require(valid, code):
    if not valid:
        raise MeasurementInputError(code)


def _checked(row):
    require(isinstance(row, dict) and row.keys() == set(CSV_FIELDS)
            and all(isinstance(value, str) for value in row.values()), "invalid_columns")
    require(row["design"] in DESIGNS, "invalid_design")
    require(row["condition"] in CONDITIONS, "invalid_condition")
    require(all(OPAQUE.fullmatch(row[key]) for key in ("allocation_id", "reviewer_id", "case_id")),
            "invalid_identity")
    status = row["attempt_status"]
    disposition = row["coordinator_disposition"]
    require(status in ATTEMPT_STATUSES, "invalid_attempt_status")
    require(disposition in DISPOSITIONS, "invalid_disposition")
    require(row["unsupported_assertion"] in UNSUPPORTED, "invalid_unsupported_assertion")
    require(row["coverage"] in COVERAGE, "invalid_coverage")

    elapsed = row["elapsed_seconds"]
    version, sha, locator = (row[key] for key in ("source_version", "source_sha256", "evidence_locator"))
    if status == "not_started":
        require(not (elapsed or version or sha or locator) and disposition == "unresolved"
                and row["unsupported_assertion"] == row["coverage"] == "unknown",
                "unstarted_has_attempt_data")
        return {**row, "elapsed_seconds": 0}
    require(re.fullmatch(r"[1-9][0-9]{0,5}", elapsed) is not None and int(elapsed) <= MAX_ELAPSED,
            "invalid_elapsed_seconds")
    require(status == "completed" or disposition == "unresolved", "adjudication_requires_completed_attempt")
    if version or sha or locator:
        require(SOURCE_VERSION.fullmatch(version) is not None and SHA256.fullmatch(sha) is not None,
                "invalid_source_identity")
    if locator:
        require(len(locator) <= 512 and locator == locator.strip() and locator.isprintable(),
                "invalid_evidence_locator")
    if disposition == "confirmed_discrepancy":
        require(version and sha and locator, "confirmation_requires_source_evidence")
    return {**row, "elapsed_seconds": int(elapsed)}


def _ratio(numerator, denominator):
    return round(numerator / denominator, 6) if denominator else None


def _metrics(rows):
    attempted = [row for row in rows if row["attempt_status"] != "not_started"]
    confirmed = [row for row in attempted if row["coordinator_disposition"] == "confirmed_discrepancy"]
    confirmed_cases = {row["case_id"] for row in confirmed}
    elapsed = sum(row["elapsed_seconds"] for row in attempted)
    unsupported = dict.fromkeys(UNSUPPORTED, 0)
    unsupported_cases = set()
    coverage = dict.fromkeys(COVERAGE, 0)
    covered_cases = {state: set() for state in COVERAGE}
    for row in attempted:
        assessment, state = row["unsupported_assertion"], row["coverage"]
        case = row["case_id"]
        unsupported[assessment] += 1
        if assessment == "yes":
            unsupported_cases.add(case)
        coverage[state] += 1
        covered_cases[state].add(case)
    return {
        "allocations": len(rows),
        "attempts": len(attempted),
        "allocation_status_counts": {state: sum(row["attempt_status"] == state for row in rows)
                                     for state in ATTEMPT_STATUSES},
        "unique_allocated_cases": len({row["case_id"] for row in rows}),
        "unique_attempted_cases": len({row["case_id"] for row in attempted}),
        "confirmed_discrepancy_attempts": len(confirmed),
        "unique_confirmed_discrepancy_cases": len(confirmed_cases),
        "unique_confirmed_discrepancy_cases_per_100_attempts": _ratio(100 * len(confirmed_cases), len(attempted)),
        "elapsed_seconds": elapsed,
        "elapsed_minutes": _ratio(elapsed, 60),
        "minutes_per_confirmed_case": _ratio(elapsed, 60 * len(confirmed_cases)),
        "unsupported_assertions": {
            "attempts_yes": unsupported["yes"], "attempts_no": unsupported["no"],
            "attempts_unknown": unsupported["unknown"], "adjudicated_attempts": unsupported["yes"] + unsupported["no"],
            "unique_cases_yes": len(unsupported_cases),
        },
        "coverage": {
            "attempts_by_status": coverage,
            "unique_cases_by_status": {state: len(cases) for state, cases in covered_cases.items()},
            "unique_cases_with_partial_or_complete": len(covered_cases["partial"] | covered_cases["complete"]),
        },
    }


def _checked_roster(rows):
    assignments = {}
    design = None
    for index, row in enumerate(rows):
        require(index < MAX_ROWS, "roster_row_limit")
        require(isinstance(row, dict) and row.keys() == set(ROSTER_FIELDS)
                and all(isinstance(value, str) for value in row.values()), "roster_invalid_columns")
        require(row["design"] in DESIGNS, "roster_invalid_design")
        require(row["condition"] in CONDITIONS, "roster_invalid_condition")
        require(all(OPAQUE.fullmatch(row[key]) for key in ("allocation_id", "reviewer_id", "case_id")),
                "roster_invalid_identity")
        design = row["design"] if design is None else design
        require(row["design"] == design, "mixed_roster_designs")
        allocation = row["allocation_id"]
        require(allocation not in assignments, "duplicate_roster_allocation")
        assignments[allocation] = row
    require(design is not None, "empty_roster")
    return design, assignments


def _roster_metrics(assignments, rows):
    assigned_cases = {row["case_id"] for row in assignments}
    confirmed = [row for row in rows if row["coordinator_disposition"] == "confirmed_discrepancy"]
    confirmed_cases = {row["case_id"] for row in confirmed}
    missing = len(assignments) - len(rows)
    return {
        "assigned_allocations": len(assignments),
        "unique_assigned_cases": len(assigned_cases),
        "logged_allocations": len(rows),
        "missing_allocations": missing,
        "explicit_not_started_allocations": sum(row["attempt_status"] == "not_started" for row in rows),
        "coverage_complete": missing == 0,
        "logged_unresolved_attempts": sum(row["attempt_status"] != "not_started"
                                          and row["coordinator_disposition"] == "unresolved" for row in rows),
        "confirmed_discrepancy_allocations_logged": len(confirmed),
        "unique_confirmed_discrepancy_cases_logged": len(confirmed_cases),
        "confirmed_discrepancy_allocations_logged_per_100_assigned": _ratio(100 * len(confirmed), len(assignments)),
        "unique_confirmed_discrepancy_cases_logged_per_100_assigned_cases": _ratio(
            100 * len(confirmed_cases), len(assigned_cases)),
    }


def _flag_rows(rows, columns, expected, prefix):
    """Accept only exact, unique planned identities; never include source values in errors."""
    result = {}
    for index, row in enumerate(rows):
        require(index < MAX_ROWS, prefix + "row_limit")
        require(isinstance(row, dict) and row.keys() == set(columns)
                and all(isinstance(value, str) for value in row.values()), prefix + "invalid_columns")
        allocation = row["allocation_id"]
        require(allocation not in result, prefix + "duplicate_allocation")
        assignment = expected.get(allocation)
        require(assignment is not None, prefix + "unassigned_allocation")
        require(all(row[key] == value for key, value in assignment.items()), prefix + "identity_mismatch")
        result[allocation] = row
    return result


def _flag_report(assignments, checked, flag_plan, flag_adjudications):
    planned = _flag_rows(flag_plan, FLAG_PLAN_FIELDS, assignments, "flag_plan_")
    require(len(planned) == len(assignments), "flag_plan_incomplete")
    require(all(OPAQUE.fullmatch(row["criterion_id"]) for row in planned.values()), "flag_plan_invalid_criterion")
    judgments = _flag_rows(flag_adjudications, FLAG_ADJUDICATION_FIELDS, planned, "flag_adjudication_")
    logs = {row["allocation_id"]: row for row in checked}
    counts = {condition: dict.fromkeys(FLAG_OUTCOMES, 0) for condition in CONDITIONS}
    for allocation, plan in planned.items():
        record = judgments.get(allocation)
        outcome = "unassessed" if record is None else record["outcome"]
        require(outcome in FLAG_OUTCOMES, "flag_adjudication_invalid_outcome")
        if outcome != "unassessed":
            log = logs.get(allocation)
            require(log is not None and log["attempt_status"] == "completed",
                    "flag_adjudication_requires_completed_attempt")
            require(log["source_version"] and log["source_sha256"] and log["evidence_locator"],
                    "flag_adjudication_requires_citation")
            if outcome == "assessed_no_match":
                require(log["coverage"] == "complete" and log["coordinator_disposition"] == "not_confirmed",
                        "flag_no_match_requires_complete_nonconfirmation")
            else:
                require(log["coordinator_disposition"] == "confirmed_discrepancy",
                        "flag_adjudication_requires_confirmed_discrepancy")
                require(log["coverage"] in ("complete", "partial"), "flag_adjudication_requires_assessed_coverage")
        counts[plan["condition"]][outcome] += 1

    def summary(tallies):
        total = sum(tallies.values())
        return {
            "assigned_allocations": total,
            "outcome_counts": tallies,
            "matched_per_100_assigned": _ratio(100 * tallies["matched"], total),
        }

    totals = {key: sum(tallies[key] for tallies in counts.values()) for key in FLAG_OUTCOMES}
    return {"scope": FLAG_SCOPE, "overall": summary(totals),
            "by_condition": {condition: summary(tallies) for condition, tallies in counts.items()}}


def summarize_attempts(rows, roster=None, flag_plan=None, flag_adjudications=None):
    """Summarize logs with optional roster reconciliation and separate flag-specific adjudication."""
    require((flag_plan is None) == (flag_adjudications is None), "flag_inputs_require_pair")
    require(flag_plan is None or roster is not None, "flag_inputs_require_roster")
    allocations, source_versions = set(), {}
    checked = []
    design, assignments = (None, None) if roster is None else _checked_roster(roster)
    for index, raw in enumerate(rows):
        require(index < MAX_ROWS, "row_limit")
        row = _checked(raw)
        if assignments is not None:
            assigned = assignments.get(row["allocation_id"])
            require(assigned is not None, "unassigned_allocation")
            require(all(row[field] == assigned[field] for field in ROSTER_FIELDS), "roster_assignment_mismatch")
        design = row["design"] if design is None else design
        require(row["design"] == design, "mixed_designs")
        allocation = row["allocation_id"]
        require(allocation not in allocations, "duplicate_allocation")
        allocations.add(allocation)
        version, sha = row["source_version"], row["source_sha256"]
        if version:
            require(source_versions.setdefault(version, sha) == sha, "conflicting_source_version")
        checked.append(row)
    require(design is not None, "empty_batch")
    result = {
        "schema_version": 1, "status": "measured", "design": design, "scope": SCOPE,
        "overall": _metrics(checked),
        "by_condition": {condition: _metrics([row for row in checked if row["condition"] == condition])
                         for condition in CONDITIONS},
    }


    if assignments is not None:
        assigned = list(assignments.values())
        result["roster"] = {
            "scope": ROSTER_SCOPE,
            "overall": _roster_metrics(assigned, checked),
            "by_condition": {
                condition: _roster_metrics(
                    [row for row in assigned if row["condition"] == condition],
                    [row for row in checked if row["condition"] == condition],
                ) for condition in CONDITIONS
            },
        }
    if flag_plan is not None:
        result["flag_adjudication"] = _flag_report(assignments, checked, flag_plan, flag_adjudications)
    return result


def _csv_rows(raw, columns=CSV_FIELDS, prefix=""):
    try:
        contents = raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise MeasurementInputError(prefix + "invalid_encoding") from exc
    try:
        reader = csv.reader(io.StringIO(contents, newline=""), strict=True)
        require(tuple(next(reader, ())) == columns, prefix + "invalid_header")
        for fields in reader:
            require(len(fields) == len(columns), prefix + "invalid_columns")
            yield dict(zip(columns, fields, strict=True))
    except csv.Error as exc:
        raise MeasurementInputError(prefix + "invalid_csv") from exc


def _read_bounded(path, prefix=""):
    try:
        require(path.is_file(), prefix + "unreadable_input")
        with path.open("rb") as stream:
            raw = stream.read(MAX_INPUT_BYTES + 1)
    except OSError as exc:
        raise MeasurementInputError(prefix + "unreadable_input") from exc
    require(len(raw) <= MAX_INPUT_BYTES, prefix + "input_byte_limit")
    return raw


def measure(path, roster_path=None, flag_plan_path=None, flag_adjudications_path=None):
    """Read bounded coordinator CSVs from local regular files."""
    rows = _csv_rows(_read_bounded(path))
    roster = None if roster_path is None else _csv_rows(_read_bounded(roster_path, "roster_"), ROSTER_FIELDS, "roster_")
    plan = (None if flag_plan_path is None else
            _csv_rows(_read_bounded(flag_plan_path, "flag_plan_"), FLAG_PLAN_FIELDS, "flag_plan_"))
    judgments = (None if flag_adjudications_path is None else
                 _csv_rows(_read_bounded(flag_adjudications_path, "flag_adjudication_"),
                           FLAG_ADJUDICATION_FIELDS, "flag_adjudication_"))
    return summarize_attempts(rows, roster, plan, judgments)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempts", type=Path, required=True, help="Private coordinator CSV (one design per file).")
    parser.add_argument("--roster", type=Path, help="Optional private coordinator assignment roster CSV.")
    parser.add_argument("--flag-plan", type=Path, help="Frozen per-allocation flag criterion CSV; requires roster and judgments.")
    parser.add_argument("--flag-adjudications", type=Path, help="Coordinator judgments CSV; omitted assignments remain unassessed.")
    args = parser.parse_args()
    try:
        value = measure(args.attempts, args.roster, args.flag_plan, args.flag_adjudications)
    except MeasurementInputError as exc:
        print(json.dumps({"status": "input_error", "code": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
