"""Inspect recorded DPWH completion dates in one explicitly supplied local CSV or CSV.GZ.

Without an explicit release pair, a matching original-byte digest does not
establish membership in a release. In release mode, bind the original to the
verified selected release's curated DPWH projection. Neither mode establishes
authenticity. No active release is selected automatically; nothing is fetched.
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
    parser.add_argument("--release-root", action="append", metavar="DIR",
                        help="Local installed release root, paired with --release-id.")
    parser.add_argument("--release-id", action="append", metavar="HEX",
                        help="Exact lowercase release ID, paired with --release-root (never active pointer).")
    args = parser.parse_args(argv)
    if (len(args.original) != 1
            or any(values is not None and len(values) != 1
                   for values in (args.expected_sha256, args.release_root, args.release_id))):
        parser.error("Supply each argument once.")
    if (args.release_root is None) != (args.release_id is None):
        parser.error("Supply the release arguments together.")

    try:
        # Preserve the raw path argument: normalizing it here can collapse UNC,
        # traversal or URL-like spellings before the engine's local-file checks.
        original = _local_argument(args.original[0])
        pin = args.expected_sha256[0] if args.expected_sha256 else None
        if args.release_root is None:
            from dpwh_completion_chronology_audit import audit_dpwh_completion_chronology

            report = audit_dpwh_completion_chronology(original, expected_sha256=pin)
        else:
            from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology

            report = audit_dpwh_release_completion_chronology(
                original, release_root=_local_argument(args.release_root[0]),
                release_id=args.release_id[0], expected_sha256=pin,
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
