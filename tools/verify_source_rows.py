"""Check 1–16 explicit original-extract/locator pairs in a single local process.

Only process startup is shared. Each pair independently verifies the stage and
its supplied original, even when a file, locator or digest is repeated. This
is not an atomic stage snapshot or a receipt of authenticity. A mode-label
match does not establish a change in procurement method, and a publication-date
match does not establish actual publication time; a line-item quantity match
does not establish lot identity or a quantity ordered or delivered. An item-budget or same-row notice ABC match does not establish a unit price, governing budget, actual payment or budget transfer.
An Award NTP/Contract End chronology match checks the full retained same-Award
scope of that pair's supplied original within the staged buyer scope, not other
files or completeness of the entire archive, issuance, receipt or governing dates.
"""
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import csv
import json
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.audit_tender_closing_clocks import _Parser, _file, _parse
from tools.verify_source_row import _MAX_LOCATOR, _NTP_END_AUDIT, _check_ntp_end_result, _guard_ntp_end_locator_path


_MAX_PAIRS = 16
_INPUT_ERRORS = (KeyError, OSError, TypeError, ValueError, OverflowError,
                 RecursionError, csv.Error)


def _check_pair(index, stage_dir, locator_file, original_file):
    from source_row_verifier import _validated, local_path, verify_source_row

    item = {"index": index, "status": "error"}
    try:
        with _file(local_path(locator_file), _MAX_LOCATOR) as stream:
            raw = stream.read(_MAX_LOCATOR + 1)
            if len(raw) > _MAX_LOCATOR:
                raise ValueError("Locator exceeds read limit.")
            locator = _validated(_parse(raw.removeprefix(b"\xef\xbb\xbf")))
        # Do not echo malformed documents or their paths. Only a validated
        # locator from a successfully closed, guarded input may be returned.
        ntp_end = locator.get("audit") == _NTP_END_AUDIT
        if ntp_end:
            _guard_ntp_end_locator_path(locator_file)
        item["locator"] = locator
        result = verify_source_row(stage_dir, original_file, locator)
        if ntp_end:
            _check_ntp_end_result(result)
        status = result["status"]
        if status == "matched":
            cells = result["cells"]
            # The validated locator fixes the allowed fields for this audit and role.
            item["cells"] = {key: cells[key] for key in locator["fields"]}
        elif status not in ("mismatch", "unavailable"):
            raise ValueError("Unexpected verification status.")
        item["status"] = status
    except _INPUT_ERRORS:
        pass
    return item


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False,
                     epilog="Results are in command-line pair order (index starts at 1). "
                            "Exit 0: all matched. Exit 1: one or more did not match or errored. "
                            "Exit 2: invalid command arguments.")
    parser.add_argument("--stage-dir", required=True, action="append", metavar="ROOT",
                        help="Local staging root, specified exactly once")
    parser.add_argument("--pair", required=True, action="append", nargs=2,
                        metavar=("LOCATOR_FILE", "ORIGINAL_FILE"),
                        help="Local v1 award/bid reference, amount-conflict, awardee-name, award/NTP chronology, Award NTP/Contract End chronology, Tender procurement-mode, Award publication chronology or Tender line-item quantity/budget or same-row item budget versus notice ABC "
                             "locator JSON and its original CSV/TSV; repeat up to 16 times")
    args = parser.parse_args(argv)
    if (len(args.stage_dir) != 1 or not args.stage_dir[0] or
            len(args.pair) > _MAX_PAIRS or any(not a or not b for a, b in args.pair)):
        parser.error("Supply one stage root and 1–16 explicit pairs.")

    results = [_check_pair(i, args.stage_dir[0], loc, src)
               for i, (loc, src) in enumerate(args.pair, 1)]
    print(json.dumps({"schema_version": 1, "results": results}, allow_nan=False,
                     ensure_ascii=True, indent=2))
    return 0 if all(item["status"] == "matched" for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
