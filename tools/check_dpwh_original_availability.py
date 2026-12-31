"""Check whether explicit local files contain the DPWH bytes pinned by one sealed release.

A byte match is availability evidence only. No candidate is parsed as CSV,
decompressed, downloaded or treated as a verified audit finding.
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
from release_bundle import is_digest


_STATUSES = ("byte_match", "byte_mismatch", "unavailable")
_LIMITATIONS = [
    "A byte_match means the supplied candidate\u2019s raw container SHA-256 matches the DPWH digest recorded in the selected verified release. Candidates were not decoded; this is not source authentication.",
    "A byte_mismatch is only a byte comparison. A resaved or recompressed copy may differ even when its decoded content is the same.",
    "Unavailable entries could not be checked. Only explicitly supplied candidate positions are counted, not distinct originals; this does not establish whether other copies exist.",
    "This check does not reproduce the curated projection or establish a source-row lead, geographic membership, actual work, payment, delay, compliance or wrongdoing."
]


def _report_valid(result, release_id, candidate_count):
    # Pin this CLI's response contract independently of engine internals.
    # Unknown fields, paths, candidate digests/cells, and loose prose cannot
    # accidentally escape in an expanded engine result.
    if (type(result) is not dict or set(result) != {
            "schema", "release", "expected_source_sha256", "coverage", "candidates", "limitations"
        } or result["schema"] != "dpwh-original-availability/v1"
            or not is_digest(result["expected_source_sha256"])
            or result["limitations"] != _LIMITATIONS):
        return False
    release, coverage, candidates = result["release"], result["coverage"], result["candidates"]
    if (type(release) is not dict or set(release) != {"release_id", "snapshot_id", "provenance_sha256"}
            or release["release_id"] != release_id
            or any(not is_digest(value) for value in release.values())
            or type(coverage) is not dict or set(coverage) != {"candidates", *_STATUSES}
            or any(type(value) is not int for value in coverage.values())
            or type(candidates) is not list or len(candidates) != candidate_count):
        return False
    counts = {"candidates": candidate_count, **dict.fromkeys(_STATUSES, 0)}
    for index, candidate in enumerate(candidates, 1):
        if (type(candidate) is not dict or set(candidate) != {"ordinal", "status"}
                or type(candidate["ordinal"]) is not int or candidate["ordinal"] != index
                or type(candidate["status"]) is not str or candidate["status"] not in _STATUSES):
            return False
        counts[candidate["status"]] += 1
    return coverage == counts


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False,
                     epilog="Exit 0: at least one exact byte match. Exit 1: none or unverified "
                            "release. Exit 2: invalid arguments.")
    parser.add_argument("--release-root", required=True, action="append", metavar="DIR",
                        help="Explicit local installed release root (never active pointer).")
    parser.add_argument("--release-id", required=True, action="append", metavar="HEX",
                        help="Exact lowercase ID of one sealed release.")
    parser.add_argument("--candidate", required=True, action="append", metavar="FILE",
                        help="Local candidate file; repeat 1–16 times in desired result order.")
    args = parser.parse_args(argv)
    if (len(args.release_root) != 1 or len(args.release_id) != 1
            or not 1 <= len(args.candidate) <= 16 or not is_digest(args.release_id[0])):
        parser.error("Supply the release pair once and 1–16 candidate paths.")

    # Validate all raw spellings prior to any file access; never resolve paths
    # or infer candidates from an extension, environment variable or directory.
    try:
        release_root = _local_argument(args.release_root[0])
        candidates = [_local_argument(value) for value in args.candidate]
    except (ValueError, TypeError, OSError):
        parser.error("Supply explicit supported local paths.")

    try:
        from dpwh_original_availability import check_dpwh_original_availability

        report = check_dpwh_original_availability(
            release_root=release_root, release_id=args.release_id[0], candidates=candidates
        )
        if not _report_valid(report, args.release_id[0], len(candidates)):
            raise ValueError("Unexpected availability result.")
        output = json.dumps(report, allow_nan=False, ensure_ascii=True, indent=2)
    except (ValueError, OSError, TypeError, KeyError, RuntimeError, OverflowError):
        print('{"status":"error","error":"invalid_or_unverified_release"}', file=sys.stderr)
        return 1
    print(output)
    return 0 if report["coverage"]["byte_match"] > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
