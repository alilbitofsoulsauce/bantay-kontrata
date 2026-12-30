"""Check whether a recorded Award publication date precedes Award Date on the same source row."""
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import json
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from source_observations import OBSERVATIONS_FILE, parse_evidence_object
from tender_closing_clock_audit import _manifest
from tools.audit_tender_closing_clocks import (
    _MAX_ARCHIVE, _MAX_MANIFEST, _Parser, _file, _legacy,
)
from tools.audit_award_ntp_chronology import _official_dir, _rows


def report(stage_dir):
    """Read the fixed manifest and observation archive; never consult merged dates or scores."""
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
            from award_publication_chronology_audit import audit_award_publication_chronology

            with _file(archive, _MAX_ARCHIVE) as observations:
                result = audit_award_publication_chronology(_rows(observations), files)

    return {
        **result,
        "reviewer_check": (
            "Match the exact Award case, original file digest and logical source record. Compare "
            "the raw Award Date with the dated award decision and the raw Published Date(Award) "
            "with contemporaneous publication evidence for the same award and publication channel. "
            "Check dated corrections before drawing a conclusion."
        ),
        "limitations": (
            "This compares two calendar dates recorded on one source row, not actual portal posting, "
            "approval, issuance, receipt or payment. Tender publication, last-updated, source-release "
            "and import dates are not substitutes. If a source edition has extra unmapped column "
            "headings or lacks complete header metadata, affected Awards cannot be assessed; the "
            "absence of a reported alternate heading alone is not evidence of the original header. "
            "A lead does not establish backdating, noncompliance or corruption. No lead is not clearance."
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
