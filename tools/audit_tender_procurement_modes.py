"""Compare two literal procurement-mode labels on comparable, same-bid source rows."""
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import json
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from source_observations import OBSERVATIONS_FILE, parse_evidence_object
from tender_closing_clock_audit import _manifest
from tools.audit_award_ntp_chronology import _official_dir, _rows
from tools.audit_tender_closing_clocks import _MAX_ARCHIVE, _MAX_MANIFEST, _Parser, _file, _legacy


def report(stage_dir):
    """Use only the explicit stage's fixed provenance and observation files, not ranked records."""
    official = _official_dir(stage_dir)
    archive = official / OBSERVATIONS_FILE
    with _file(official / "provenance.json", _MAX_MANIFEST) as source:
        raw = source.read(_MAX_MANIFEST + 1)
    if len(raw) > _MAX_MANIFEST:
        raise ValueError("Staged manifest exceeds read limit.")
    manifest = parse_evidence_object(raw.decode("utf-8"))
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise ValueError("Missing edition list.")
    if "evidence_schema_version" not in manifest:
        if not _legacy(files):
            raise ValueError("Invalid unversioned manifest.")
        _manifest(files)
        try:
            archive.lstat()
        except FileNotFoundError:
            result = {"schema_version": 1, "status": "unavailable",
                      "reason": "observation_archive_unavailable", "coverage": None, "leads": []}
        else:
            raise ValueError("Unexpected archive without a versioned manifest.")
    elif type(manifest["evidence_schema_version"]) is not int or manifest["evidence_schema_version"] != 1:
        raise ValueError("Unsupported evidence schema.")
    else:
        from tender_procurement_mode_audit import audit_tender_procurement_modes

        with _file(archive, _MAX_ARCHIVE) as observations:
            result = audit_tender_procurement_modes(_rows(observations), files)

    return {
        **result,
        "reviewer_check": (
            "Match each cited release, full digest and logical row in the original file. Compare the "
            "bid reference, notice scope, recorded procurement mode, rules and funding context. Check "
            "the exact original bid notice, dated supplements and BAC decision for the same scope."
        ),
        "limitations": (
            "This comparison concerns the recorded labels Public Bidding and Direct Contracting only. "
            "Different text does not establish a change in procedure, its direction, the applicable "
            "legal regime, noncompliance or corruption. File quarters and import dates do not determine "
            "which rules applied. Unsupported labels and missing context are not findings. Repeated file "
            "aliases are not independent evidence. No lead is not clearance."
        ),
    }


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--stage-dir", required=True, action="append", metavar="ROOT",
                        help="Local refresh_official.py staging root containing the official directory")
    args = parser.parse_args(argv)
    if len(args.stage_dir) != 1:
        parser.error("Supply the stage directory once.")
    try:
        output = json.dumps(report(args.stage_dir[0]), ensure_ascii=True, allow_nan=False, indent=2)
    except (KeyError, OSError, TypeError, ValueError, OverflowError, RecursionError):
        print('{"status":"error","error":"invalid_or_incomplete_stage"}', file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
