"""Check the exact cells cited by a supported locator against an explicit local PhilGEPS extract.

A match reproduces selected decoded cells, not source authenticity, current status,
an amendment, supplier identity, the intended amount, a signed or received notice to proceed,
a change in procurement method, actual Award publication time, a quantity ordered or delivered, an actual item price, a governing notice budget or a budget transfer,
or a finding of wrongdoing.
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


_MAX_LOCATOR = 16 * 1024


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False,
                     epilog="Exit 0: matched. Exit 1: mismatch, unavailable or invalid input. "
                            "Exit 2: invalid command arguments.")
    parser.add_argument("--stage-dir", required=True, action="append", metavar="ROOT",
                        help="Local staging root containing the official directory")
    parser.add_argument("--source-file", required=True, action="append", metavar="FILE",
                        help="Explicit local original quarterly CSV/TSV file (not a URL)")
    parser.add_argument("--locator-file", required=True, action="append", metavar="FILE",
                        help="Local v1 award/bid reference, amount-conflict, awardee-name, award/NTP chronology, Tender procurement-mode, Award publication chronology or Tender line-item quantity/budget or same-row item budget versus notice ABC "
                             "locator (UTF-8 JSON, at most 16 KiB)")
    args = parser.parse_args(argv)
    if any(len(values) != 1 or not values[0] for values in vars(args).values()):
        parser.error("Supply each required path exactly once.")

    try:
        from source_row_verifier import local_path, verify_source_row
        locator_file = local_path(args.locator_file[0])
        with _file(locator_file, _MAX_LOCATOR) as stream:
            raw = stream.read(_MAX_LOCATOR + 1)
            if len(raw) > _MAX_LOCATOR:
                raise ValueError("Locator exceeds read limit.")
            locator = _parse(raw.removeprefix(b"\xef\xbb\xbf"))
        result = verify_source_row(args.stage_dir[0], args.source_file[0], locator)
        status = result["status"]
        if status not in ("matched", "mismatch", "unavailable"):
            raise ValueError("Unexpected verification result.")
        output = json.dumps(result, allow_nan=False, ensure_ascii=True, indent=2)
    except (KeyError, OSError, TypeError, ValueError, OverflowError, RecursionError, csv.Error):
        print('{"status":"error","error":"invalid_or_incomplete_input"}', file=sys.stderr)
        return 1
    print(output)
    return 0 if status == "matched" else 1


if __name__ == "__main__":
    raise SystemExit(main())
