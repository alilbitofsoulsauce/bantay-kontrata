"""Show the recorded Award Notice Status label Cancel with its source-row context."""
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import json
from pathlib import Path
import stat

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tender_closing_clock_audit import _manifest
from tools.audit_tender_closing_clocks import (
    _MAX_ARCHIVE, _MAX_MANIFEST, _Parser, _file, _legacy, _node, _observations, _parse,
)


def report(stage_dir):
    """Read only the selected stage's fixed provenance and observation artifacts."""
    if not stage_dir:
        raise ValueError("Supply a local staging root.")
    stage = Path(stage_dir)
    if (".." in stage.parts or (stage.drive and not stage.root)
            or str(stage).startswith(("//", "\\\\"))):
        raise ValueError("Supply a local staging root without parent traversal.")
    stage = stage.absolute()
    if str(stage).startswith(("//", "\\\\")):
        raise ValueError("Supply a local staging root.")
    official = stage / "official"
    for directory in (*reversed(stage.parents), stage, official):
        _node(directory, stat.S_ISDIR)

    with _file(official / "provenance.json", _MAX_MANIFEST) as source:
        raw = source.read(_MAX_MANIFEST + 1)
        if len(raw) > _MAX_MANIFEST:
            raise ValueError("Staged manifest exceeds read limit.")
        manifest = _parse(raw)
        files = manifest.get("files")
        if not isinstance(files, list) or not files:
            raise ValueError("Missing edition list.")
        archive = official / "source_observations.jsonl"
        if "evidence_schema_version" not in manifest:
            if not _legacy(files):
                raise ValueError("Unsupported stage manifest.")
            _manifest(files)
            try:
                archive.lstat()
            except FileNotFoundError:
                result = {"schema_version": 1, "status": "unavailable",
                          "reason": "observation_archive_unavailable", "coverage": None, "contexts": []}
            else:
                raise ValueError("Unexpected archive without a versioned manifest.")
        elif type(manifest["evidence_schema_version"]) is not int or manifest["evidence_schema_version"] != 1:
            raise ValueError("Unsupported evidence schema.")
        else:
            with _file(archive, _MAX_ARCHIVE) as stream:
                # Only a versioned archive needs the audit engine and its data dependencies.
                from award_status_context import audit_award_status_context
                result = audit_award_status_context(_observations(stream), files)

    return {
        **result,
        "reviewer_check": (
            "Match the raw award and bid references, Award Notice Status and Contract Amount on each "
            "cited logical record in the original file. For a linked award total, check the actual "
            "included awards and lots separately. Verify any cancellation reason or re-award from "
            "the original notices and dated documents."
        ),
        "limitations": (
            "The literal Cancel label is source context, not an anomaly flag. Recorded notice labels "
            "do not establish current status, contract cancellation, a replacement award, payment, "
            "or corruption. The report does not verify inclusion in a linked award total or calculate "
            "an active or net amount. Release labels and import times do not establish event order. "
            "Missing labels or no reported context do not establish that every award remains active."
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
