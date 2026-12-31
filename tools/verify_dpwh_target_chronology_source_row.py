"""Replay a local DPWH target chronology source locator against an explicit original and release.

A match yields only the selected recorded ID, title, status, start and target
end cells. This checks byte and field agreement, not source authenticity,
actual work, current governing dates, payment, noncompliance or wrongdoing.
The locator selects the exact source release; nothing is fetched.
"""
import json
from pathlib import Path
import sys
import unicodedata

if __name__ == "__main__":
    sys.dont_write_bytecode = True

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dpwh_chronology_source_verifier import _local_argument
from dpwh_completion_chronology_audit import _MAX_ROWS, _day, _id_ok, _title_ok
from release_bundle import is_digest
from tools.audit_dpwh_completion_chronology import _Parser


_SCHEMA = "bantay-dpwh-target-chronology-source-locator/v1"
_CELL_FIELDS = ("dpwh_contract_id", "title", "status", "start_date", "target_end_date")
_DIGEST_FIELDS = (
    "source_sha256", "source_release_id", "source_snapshot_id",
    "source_provenance_sha256", "source_projection_sha256",
)
_LOCATOR_FIELDS = ("schema", "dpwh_contract_id", "source_csv_row", *_DIGEST_FIELDS,
                   "source_format", "fields")


def _status_ok(value):
    # Pin the current literal context boundary independently of the verifier
    # response; an empty or unfamiliar label is not a semantic veto.
    return (len(value) <= 256 and "\ufffd" not in value
            and all(c in "\t\r\n" or unicodedata.category(c) not in {"Cc", "Cf", "Cs"}
                    for c in value))


def _matched_shape(result):
    """Pin the exact public v1 nested result, not a generic audit response."""
    loc, cells = result["locator"], result["cells"]
    if (type(loc) is not dict or set(loc) != set(_LOCATOR_FIELDS)
            or any(type(loc[field]) is not str for field in _LOCATOR_FIELDS
                   if field not in ("source_csv_row", "fields"))
            or loc["schema"] != _SCHEMA or not _id_ok(loc["dpwh_contract_id"])
            or type(loc["source_csv_row"]) is not int
            or not 2 <= loc["source_csv_row"] <= _MAX_ROWS + 1
            or not all(is_digest(loc[field]) for field in _DIGEST_FIELDS)
            or loc["source_format"] not in ("csv", "gzip")
            or type(loc["fields"]) is not list or loc["fields"] != list(_CELL_FIELDS)
            or type(cells) is not dict or set(cells) != set(_CELL_FIELDS)
            or any(type(cells[field]) is not str for field in _CELL_FIELDS)
            or cells["dpwh_contract_id"] != loc["dpwh_contract_id"]
            or not _title_ok(cells["title"]) or not _status_ok(cells["status"])):
        return False
    start, target = _day(cells["start_date"]), _day(cells["target_end_date"])
    return start is not None and target is not None and target < start


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False,
                     epilog="Exit 0: matched. Exit 1: mismatch, unavailable or invalid input. "
                            "Exit 2: invalid command arguments.")
    parser.add_argument("--locator", required=True, action="append", metavar="FILE",
                        help="Local metadata-only DPWH target chronology locator (UTF-8 JSON, up to 16 KiB).")
    parser.add_argument("--original", required=True, action="append", metavar="FILE",
                        help="Explicit original DPWH CSV or CSV.GZ matching the cited container digest.")
    parser.add_argument("--release-root", required=True, action="append", metavar="DIR",
                        help="Local installed release root; the locator selects the exact source release ID.")
    args = parser.parse_args(argv)
    if any(len(values) != 1 for values in vars(args).values()):
        parser.error("Supply each required path exactly once.")

    try:
        from dpwh_target_chronology_source_verifier import verify_dpwh_target_source_row

        # Keep the caller's exact spellings until strict local path checks
        # have refused URL-like, UNC, traversal and alternate-stream inputs.
        result = verify_dpwh_target_source_row(
            _local_argument(args.original[0]),
            release_root=_local_argument(args.release_root[0]),
            locator_file=_local_argument(args.locator[0]),
        )
        if type(result) is not dict or type(result.get("schema_version")) is not int or result["schema_version"] != 1:
            raise ValueError("Unexpected verification result.")
        status = result.get("status")
        if type(status) is not str:
            raise ValueError("Unexpected verification result.")
        if status == "matched":
            if set(result) != {"schema_version", "status", "locator", "cells"} or not _matched_shape(result):
                raise ValueError("Unexpected matched result.")
        elif status not in ("mismatch", "unavailable") or set(result) != {"schema_version", "status"}:
            raise ValueError("Unexpected verification result.")
        # Refusals carry no locator metadata or partial cells. Unknown engine
        # response shapes are never serialized, even when their status agrees.
        output = json.dumps(result, allow_nan=False, ensure_ascii=True, indent=2)
    except (ValueError, OSError, TypeError, KeyError, AttributeError, OverflowError, RuntimeError, ImportError):
        print('{"status":"error","error":"invalid_or_incomplete_input"}', file=sys.stderr)
        return 1
    print(output)
    return 0 if status == "matched" else 1


if __name__ == "__main__":
    raise SystemExit(main())
