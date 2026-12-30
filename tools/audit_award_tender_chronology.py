"""Check whether a source row records an award date before its tender closing date."""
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
                          "reason": "observation_archive_unavailable", "coverage": None, "leads": []}
            else:
                raise ValueError("Unexpected archive without a versioned manifest.")
        elif type(manifest["evidence_schema_version"]) is not int or manifest["evidence_schema_version"] != 1:
            raise ValueError("Unsupported evidence schema.")
        else:
            with _file(archive, _MAX_ARCHIVE) as stream:
                # Only a versioned archive needs the audit engine and its data dependencies.
                from award_tender_chronology_audit import audit_award_tender_chronology
                result = audit_award_tender_chronology(_observations(stream), files)

    return {
        **result,
        "reviewer_check": (
            "Check the cited file digest and logical row. Match both reference numbers to the award "
            "document, the original tender notice and any dated supplements or corrections. Verify "
            "the applicable lot and procurement procedure before interpreting the dates."
        ),
        "limitations": (
            "This compares Award Date and Closing Date on one decoded row. It does not establish the "
            "actual award decision time, the controlling deadline, noncompliance or corruption. "
            "Import time is not the time of either event. No lead is not clearance."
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
