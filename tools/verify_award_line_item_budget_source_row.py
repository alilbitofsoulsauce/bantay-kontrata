"""Replay one selected Award/Item Budget comparison source row from explicit local evidence.

The locator pins the exact staged provenance and observation archive, typed
Award, Bid, numbered line and logical row of the supplied original. A match
checks the retained same-Bid and selected Award scope in that original and
the narrow recorded Item Budget < Contract Amount <= notice ABC comparison.
It does not authenticate the source, establish complete original procurement
coverage, verify other digests, prove actual allocation, payment or wrongdoing.
Only the selected 21 literal cells are returned.
"""
import csv
import json
from pathlib import Path
import re
import sys
import unicodedata

if __name__ == "__main__":
    sys.dont_write_bytecode = True

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.audit_tender_closing_clocks import _Parser


_FIELDS = (
    "award_reference", "buyer", "bid_reference", "solicitation_number", "notice_title",
    "classification", "procurement_mode", "published_date", "closing_date", "approved_budget_php",
    "line_item_number", "item_name", "quantity", "unit_of_measure", "item_budget_php",
    "award_title", "awardee", "award_date", "award_published_date", "contract_amount_php",
    "award_notice_status",
)
_CONTEXT_FIELDS = (
    "solicitation_number", "notice_title", "classification", "procurement_mode",
    "item_name", "unit_of_measure", "award_title", "awardee",
)
_AMOUNT_FIELDS = ("item_budget_php", "contract_amount_php", "approved_budget_php")
_DATE_FIELDS = ("published_date", "closing_date", "award_date", "award_published_date")
_ORDINAL = re.compile(r"[1-9][0-9]*")
_MAX_CELL_CHARS = 8 * 1024 * 1024


def _literal_safe(value):
    return ("\ufffd" not in value and all(
        c in "\t\r\n" or unicodedata.category(c) not in {"Cc", "Cf", "Cs"} for c in value))


def _matched_shape(cells):
    # This is a separate public-output boundary. Do not expand the selected
    # row to the full internal fingerprint, echo the locator, or serialize
    # arbitrary audit fields or nonliteral model values.
    from award_contract_period_audit import _award
    from award_notice_budget_audit import _centavos
    from award_ntp_chronology_audit import _day
    from awardee_name_conflict_audit import _name_key, _UNSUPPORTED
    from integration import BUYER
    from tender_line_item_quantity_audit import _quantity
    from tender_procurement_mode_audit import _context_text

    if (unicodedata.unidata_version != "15.0.0" or type(cells) is not dict
            or tuple(cells) != _FIELDS or any(type(v) is not str for v in cells.values())
            or sum(map(len, cells.values())) > _MAX_CELL_CHARS
            or not all(_literal_safe(v) for v in cells.values())
            or cells["buyer"].strip().upper() != BUYER
            or not _award(cells["award_reference"]) or not _award(cells["bid_reference"])
            or not _ORDINAL.fullmatch(cells["line_item_number"]) or cells["award_notice_status"] != "Posted"
            or not all(_context_text(cells[k]) for k in _CONTEXT_FIELDS)
            or _quantity(cells["quantity"]) is None
            or any(type(_day(cells[k])) is not str for k in _DATE_FIELDS)):
        return False
    # Compare canonical digit strings exactly, never int/float/rounded PHP;
    # this verifier must not accidentally admit the older above-ABC role.
    item, contract, abc = (_centavos(cells[k]) for k in _AMOUNT_FIELDS)
    if (item is None or contract is None or abc is None
            or not (len(item), item) < (len(contract), contract) <= (len(abc), abc)):
        return False
    name = _name_key(cells["awardee"])
    return (name is not None and name is not _UNSUPPORTED
            and len(json.dumps(cells, allow_nan=False, ensure_ascii=True, separators=(",", ":"))) <= _MAX_CELL_CHARS)


def _check_result(result):
    """Require the fixed v1 envelope before writing anything to stdout."""
    if (type(result) is not dict or type(result.get("schema_version")) is not int
            or result["schema_version"] != 1 or type(result.get("status")) is not str):
        raise ValueError("Unexpected verification result.")
    status = result["status"]
    if status == "matched":
        if set(result) != {"schema_version", "status", "cells"} or not _matched_shape(result["cells"]):
            raise ValueError("Unexpected verification result.")
    elif status not in ("mismatch", "unavailable") or set(result) != {"schema_version", "status"}:
        raise ValueError("Unexpected verification result.")
    return status


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False,
                     epilog="Exit 0: matched. Exit 1: mismatch, unavailable or invalid input. "
                            "Exit 2: invalid command arguments.")
    parser.add_argument("--stage-dir", required=True, action="append", metavar="ROOT",
                        help="Explicit local versioned refresh stage containing the official directory.")
    parser.add_argument("--source-file", required=True, action="append", metavar="FILE",
                        help="Explicit local original quarterly CSV/TSV matching the cited digest.")
    parser.add_argument("--locator-file", required=True, action="append", metavar="FILE",
                        help="Local metadata-only Award line-item budget locator (UTF-8 JSON, up to 16 KiB).")
    args = parser.parse_args(argv)
    if any(len(values) != 1 or not values[0] for values in vars(args).values()):
        parser.error("Supply each required path exactly once.")

    try:
        from dpwh_chronology_source_verifier import _local_argument
        from award_line_item_budget_source_verifier import verify_award_line_item_budget_source_row

        # Preserve raw path spellings until the strict local lexical guards
        # have refused URLs, UNC, traversal, drive-relative and stream paths.
        result = verify_award_line_item_budget_source_row(
            _local_argument(args.stage_dir[0]), _local_argument(args.source_file[0]),
            _local_argument(args.locator_file[0]),
        )
        status = _check_result(result)
        output = json.dumps(result, allow_nan=False, ensure_ascii=True, indent=2)
        # Bound actual ASCII stdout, including indentation and a conservative
        # CRLF transport allowance on every newline.
        if status == "matched" and len(output) + output.count("\n") + 2 > _MAX_CELL_CHARS:
            raise ValueError("Verification result exceeds output limit.")
    except (KeyError, OSError, TypeError, ValueError, OverflowError, RuntimeError,
            AttributeError, ImportError, MemoryError, csv.Error):
        # No input path, locator metadata, sibling or partial raw cells.
        print('{"status":"error","error":"invalid_or_incomplete_input"}', file=sys.stderr)
        return 1
    print(output)
    return 0 if status == "matched" else 1


if __name__ == "__main__":
    raise SystemExit(main())
