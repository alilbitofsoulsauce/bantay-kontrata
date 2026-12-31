"""Verify a saved DPWH chronology source locator against one explicit original and release root.

Only an exact matched row yields its five recorded cells. Byte and release
membership checks do not authenticate the source or establish actual work,
payments, a compliance finding, or wrongdoing. Nothing is fetched.
"""
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.audit_dpwh_completion_chronology import _Parser, _local_argument


_CELL_FIELDS = ("dpwh_contract_id", "title", "status", "start_date", "actual_end_date")
_LOCATOR_FIELDS = (
    "schema", "dpwh_contract_id", "source_csv_row", "source_sha256", "source_format",
    "source_release_id", "source_snapshot_id", "source_provenance_sha256", "source_projection_sha256",
    "fields",
)


def _matched_shape(result):
    # Pin the CLI's public nested response independently of engine internals. A
    # future expanded engine response cannot accidentally emit another row or
    # unrelated metadata; expansion of this v1 contract requires deliberate work.
    loc, cells = result["locator"], result["cells"]
    return (type(loc) is dict and set(loc) == set(_LOCATOR_FIELDS)
            and loc["schema"] == "bantay-dpwh-chronology-source-locator/v1"
            and type(loc["source_csv_row"]) is int
            and loc["fields"] == list(_CELL_FIELDS)
            and all(type(loc[field]) is str for field in _LOCATOR_FIELDS
                    if field not in ("source_csv_row", "fields"))
            and type(cells) is dict and set(cells) == set(_CELL_FIELDS)
            and all(type(cells[field]) is str for field in _CELL_FIELDS)
            and cells["dpwh_contract_id"] == loc["dpwh_contract_id"])


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False,
                     epilog="Exit 0: matched. Exit 1: mismatch, unavailable or invalid input. "
                            "Exit 2: invalid command arguments.")
    parser.add_argument("--locator", required=True, action="append", metavar="FILE",
                        help="Local metadata-only DPWH chronology source locator (UTF-8 JSON).")
    parser.add_argument("--original", required=True, action="append", metavar="FILE",
                        help="Explicit original DPWH CSV or CSV.GZ whose container digest is cited.")
    parser.add_argument("--release-root", required=True, action="append", metavar="DIR",
                        help="Local installed release root; the locator selects the exact release ID.")
    args = parser.parse_args(argv)
    if any(len(values) != 1 for values in vars(args).values()):
        parser.error("Supply each required path exactly once.")

    try:
        from dpwh_chronology_source_verifier import verify_dpwh_source_row

        result = verify_dpwh_source_row(
            _local_argument(args.original[0]),
            release_root=_local_argument(args.release_root[0]),
            locator_file=_local_argument(args.locator[0]),
        )
        status = result["status"]
        if status == "matched":
            expected_keys = {"schema_version", "status", "locator", "cells"}
        elif status in ("mismatch", "unavailable"):
            expected_keys = {"schema_version", "status"}
        else:
            raise ValueError("Unexpected verification result.")
        # Do not serialize unknown reply shapes, especially partial cells on refusal.
        if set(result) != expected_keys or type(result["schema_version"]) is not int or result["schema_version"] != 1:
            raise ValueError("Unexpected verification result.")
        if status == "matched" and not _matched_shape(result):
            raise ValueError("Unexpected matched result.")
        output = json.dumps(result, allow_nan=False, ensure_ascii=True, indent=2)
    except (ValueError, OSError, TypeError, KeyError, OverflowError, RecursionError):
        # Never expose locator content, paths, partial matches or unrelated records.
        print('{"status":"error","error":"invalid_or_incomplete_input"}', file=sys.stderr)
        return 1
    print(output)
    return 0 if status == "matched" else 1


if __name__ == "__main__":
    raise SystemExit(main())
