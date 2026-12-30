"""Report recorded award end dates earlier than effectivity on the same staged source row."""

import json
from pathlib import Path
import stat
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from award_contract_period_audit import audit_award_contract_periods
from tools.audit_tender_closing_clocks import (
    _MAX_ARCHIVE, _MAX_MANIFEST, _Parser, _file, _legacy, _node, _observations, _parse,
)


def report(stage_dir):
    """Read the fixed stage manifest and observation archive, never the merged award table."""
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
                result = audit_award_contract_periods(_observations(stream), files)

    return {**result,
            "reviewer_check": "Verify the original file digest and logical record, then reconcile its two date cells with the signed contract and any dated schedule amendments for that award.",
            "limitations": "This check compares recorded local calendar days, not actual work dates. A lead does not establish the applicable period, backdating, noncompliance or corruption. No lead is not clearance. Import timestamps are not publication or amendment dates."}


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--stage-dir", required=True, type=Path,
                        help="Local refresh_official.py staging root containing the official directory")
    args = parser.parse_args(argv)
    try:
        result = report(args.stage_dir)
        output = json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2)
    except (KeyError, OSError, TypeError, ValueError, OverflowError, RecursionError):
        print('{"status":"error","error":"invalid_or_incomplete_stage"}', file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
