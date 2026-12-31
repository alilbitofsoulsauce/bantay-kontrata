"""Inspect recorded DPWH start and target-end dates in one explicitly selected sealed release.

The original container and selected curated projection must verify. A recorded target end before the
recorded start is a source-cell lead only, not an actual event,
operative deadline, delay, compliance finding, payment or wrongdoing. Nothing
is fetched or chosen from an active pointer; output is JSON on stdout only.
"""
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.audit_dpwh_completion_chronology import _Parser
from dpwh_chronology_source_verifier import _local_argument
from dpwh_completion_chronology_audit import (
    _MAX_ROWS, _MAX_LEADS, _MAX_LEAD_CHARS, _day, _id_ok, _title_ok,
)
from dpwh_release_completion_chronology_audit import _MAX_PROJECTION_ROWS
from release_bundle import is_digest


_FIELDS = ("dpwh_contract_id", "title", "status", "start_date", "target_end_date")
_PROJECTION_FIELDS = tuple(
    list(_FIELDS) + extra for extra in ([], ["type_of_work"], ["source_url"], ["type_of_work", "source_url"])
)
_COVERAGE_KEYS = {
    "source_rows", "unbound_rows", "bound_ids", "duplicate_rows", "out_of_scope_ids",
    "ambiguous_ids", "unassessed_ids", "no_reversal_ids", "lead_ids", "assessed_ids",
    "projection_tuple_mismatch_ids", "requested_ids_not_present", "projection_rows",
    "unbound_projection_ids",
}


def _coverage_valid(c, lead_count):
    if (type(c) is not dict or set(c) != _COVERAGE_KEYS
            or any(type(value) is not int or not 0 <= value <= _MAX_ROWS for value in c.values())
            or c["projection_rows"] > _MAX_PROJECTION_ROWS
            or c["lead_ids"] != lead_count or lead_count > _MAX_LEADS):
        return False
    return (
        c["source_rows"] == c["unbound_rows"] + c["bound_ids"] + c["duplicate_rows"]
        and c["assessed_ids"] == c["lead_ids"] + c["no_reversal_ids"]
        and c["bound_ids"] == c["out_of_scope_ids"] + c["ambiguous_ids"] + c["unassessed_ids"]
        + c["assessed_ids"] + c["projection_tuple_mismatch_ids"]
        and c["unbound_projection_ids"] == c["projection_tuple_mismatch_ids"] + c["requested_ids_not_present"]
        and c["projection_rows"] == c["assessed_ids"] + c["ambiguous_ids"]
        + c["unassessed_ids"] + c["unbound_projection_ids"]
        and c["duplicate_rows"] >= c["ambiguous_ids"]
        and (not c["duplicate_rows"]
             or c["ambiguous_ids"] + c["out_of_scope_ids"] + c["projection_tuple_mismatch_ids"] > 0)
    )


def _report_valid(report, release_id, pin, limitations, reviewer_check, status_ok):
    # Pin the report envelope independently of the engine to avoid inadvertently
    # emitting paths, unknown cells, extra evidence or loose guidance on schema drift.
    if (type(report) is not dict or set(report) != {
            "schema", "scope", "release", "source", "projection_fields", "coverage", "leads",
            "limitations", "reviewer_check",
        } or report["schema"] != "dpwh-release-target-chronology/v1"
            or report["scope"] != "verified_release_projection"
            or report["projection_fields"] not in _PROJECTION_FIELDS
            or report["limitations"] != list(limitations)
            or report["reviewer_check"] != reviewer_check):
        return False
    release, source, coverage, leads = (
        report["release"], report["source"], report["coverage"], report["leads"]
    )
    if (type(release) is not dict or set(release) != {
            "release_id", "snapshot_id", "provenance_sha256", "projection_sha256"
        } or release["release_id"] != release_id or any(not is_digest(v) for v in release.values())
            or type(source) is not dict or set(source) != {"sha256", "format"}
            or not is_digest(source["sha256"])
            or source["format"] not in ("csv", "gzip")
            or (pin is not None and source["sha256"] != pin)
            or type(leads) is not list or not _coverage_valid(coverage, len(leads))):
        return False
    seen = set()
    previous_ordinal, total_chars = 1, 0
    for lead in leads:
        if (type(lead) is not dict or set(lead) != {
                "dpwh_contract_id", "source_csv_row", "source_sha256", "raw_cells"
            } or not _id_ok(lead["dpwh_contract_id"])
                or lead["dpwh_contract_id"] in seen
                or type(lead["source_csv_row"]) is not int
                or not previous_ordinal < lead["source_csv_row"] <= coverage["source_rows"] + 1
                or lead["source_sha256"] != source["sha256"]):
            return False
        cells = lead["raw_cells"]
        if (type(cells) is not dict or set(cells) != set(_FIELDS)
                or any(type(value) is not str for value in cells.values())
                or cells["dpwh_contract_id"] != lead["dpwh_contract_id"]
                or not _title_ok(cells["title"]) or not status_ok(cells["status"])):
            return False
        start, target = _day(cells["start_date"]), _day(cells["target_end_date"])
        if start is None or target is None or target >= start:
            return False
        total_chars += sum(map(len, cells.values()))
        if total_chars > _MAX_LEAD_CHARS:
            return False
        seen.add(lead["dpwh_contract_id"])
        previous_ordinal = lead["source_csv_row"]
    return True


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False,
                     epilog="Exit 0: verified report (including no assessed projects or no reversals). "
                            "Exit 1: unable to verify or assess input. Exit 2: invalid arguments.")
    parser.add_argument("--original", required=True, action="append", metavar="FILE",
                        help="One explicit local original DPWH CSV or CSV.GZ.")
    parser.add_argument("--release-root", required=True, action="append", metavar="DIR",
                        help="Explicit local installed release root (never an active pointer).")
    parser.add_argument("--release-id", required=True, action="append", metavar="HEX",
                        help="Exact lowercase ID of one sealed release.")
    parser.add_argument("--expected-sha256", action="append", metavar="HEX",
                        help="Optional additional exact lowercase SHA-256 pin of original container bytes.")
    args = parser.parse_args(argv)
    if (any(len(values) != 1 for values in vars(args).values() if values is not None)
            or not is_digest(args.release_id[0])
            or (args.expected_sha256 is not None and not is_digest(args.expected_sha256[0]))):
        parser.error("Supply each argument exactly once and exact lowercase digests.")

    try:
        # Inspect raw spelling first. Do not resolve or normalize away URL-like,
        # UNC, traversal or drive-relative input before local-file checks.
        original = _local_argument(args.original[0])
        release_root = _local_argument(args.release_root[0])
    except (ValueError, OSError, TypeError):
        parser.error("Supply explicit supported local paths.")

    try:
        from dpwh_release_target_chronology_audit import (
            LIMITATIONS, REVIEWER_CHECK, _status_ok, audit_dpwh_release_target_chronology,
        )

        pin = args.expected_sha256[0] if args.expected_sha256 is not None else None
        report = audit_dpwh_release_target_chronology(
            original, release_root=release_root, release_id=args.release_id[0],
            expected_sha256=pin,
        )
        if not _report_valid(report, args.release_id[0], pin, LIMITATIONS, REVIEWER_CHECK, _status_ok):
            raise ValueError("Unexpected chronology report.")
        output = json.dumps(report, allow_nan=False, ensure_ascii=True, indent=2)
    except (ValueError, OSError, TypeError, KeyError, AttributeError, RuntimeError, OverflowError, ImportError):
        # Never emit input paths, raw cells, partial leads or a fabricated assessed-zero report.
        print('{"status":"error","error":"invalid_or_unverified_original"}', file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
