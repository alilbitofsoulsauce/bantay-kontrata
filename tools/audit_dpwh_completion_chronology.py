"""Inspect recorded DPWH completion dates in one explicitly supplied local CSV or CSV.GZ.

A matching original-byte digest is not evidence of authenticity or membership
in a sealed release or the Tagum cohort. No release, dashboard or active pointer
is selected automatically, and nothing is fetched.
"""
import argparse
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Unknown option names and values can contain private paths or cells.
        self.exit(2, '{"status":"error","error":"invalid_arguments"}\n')


def _local_argument(value):
    # Check raw spelling before Path can turn a URL into a local-looking path.
    # A colon is allowed only for an absolute native Windows drive, never an ADS.
    normalized = value.replace("\\", "/")
    drive = (os.name == "nt" and len(normalized) >= 3 and normalized[0].isascii()
             and normalized[0].isalpha() and normalized[1:3] == ":/")
    if (not value or value == "-" or len(value) > 4096 or not value.isprintable()
            or normalized.startswith("//") or ":" in normalized[2 if drive else 0:]):
        raise ValueError("Invalid local original.")
    return value


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--original", required=True, action="append", metavar="FILE",
                        help="One local original DPWH CSV or CSV.GZ; no URLs or release directories.")
    parser.add_argument("--expected-sha256", action="append", metavar="HEX",
                        help="Optional exact lowercase SHA-256 of the supplied bytes (compressed "
                             "bytes for gzip). A match does not establish release membership.")
    args = parser.parse_args(argv)
    if len(args.original) != 1 or (args.expected_sha256 is not None and len(args.expected_sha256) != 1):
        parser.error("Supply each argument once.")
    from dpwh_completion_chronology_audit import audit_dpwh_completion_chronology

    try:
        # Preserve the raw path argument: normalizing it here can collapse UNC,
        # traversal or URL-like spellings before the engine's local-file checks.
        report = audit_dpwh_completion_chronology(
            _local_argument(args.original[0]), expected_sha256=args.expected_sha256[0] if args.expected_sha256 else None
        )
        output = json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2)
    except (ValueError, OSError, OverflowError):
        # Never emit paths, CSV text, partial leads, or an assessed-zero report.
        print('{"status":"error","error":"invalid_or_unverified_original"}', file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
