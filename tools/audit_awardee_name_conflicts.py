"""Compare recorded awardee names for the same award across distinct staged PhilGEPS files."""
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import json
import os
from pathlib import Path
import stat

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tender_closing_clock_audit import _manifest
from tools.audit_tender_closing_clocks import (
    _MAX_ARCHIVE, _MAX_MANIFEST, _Parser, _file, _legacy, _node, _observations, _parse,
)


def report(stage_dir):
    """Read only the manifest and the decoded observation archive at fixed local paths."""
    if not isinstance(stage_dir, (str, Path)) or not str(stage_dir):
        raise ValueError("Supply an explicit local staging root.")
    stage = Path(stage_dir)
    if (".." in stage.parts or str(stage_dir).startswith(("//", "\\\\"))
            or (stage.drive and not stage.root) or (os.name == "nt" and stage.root and not stage.drive)):
        raise ValueError("Unsupported staging root.")
    stage = stage.absolute()
    if str(stage).startswith(("//", "\\\\")):
        raise ValueError("Unsupported staging root.")
    if os.name == "nt":
        import ctypes
        if (any(":" in part or part.endswith((" ", ".")) or Path(part).is_reserved()
                for part in stage.parts[1:]) or
                ctypes.windll.kernel32.GetDriveTypeW(str(stage.anchor)) not in (2, 3, 5, 6)):
            raise ValueError("Unsupported staging root.")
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
            from awardee_name_conflict_audit import audit_awardee_name_conflicts

            with _file(archive, _MAX_ARCHIVE) as stream:
                result = audit_awardee_name_conflicts(_observations(stream), files)

    return {
        **result,
        "reviewer_check": (
            "Match the exact award reference and raw Awardee Organization Name on each cited "
            "logical row in its original file (release and SHA-256 digest). Check the award notice, "
            "bidder and lot details, signed contract and any dated corrections. Where available, "
            "use official supplier identifiers to check whether the names refer to the same entity."
        ),
        "limitations": (
            "A lead means distinct decoded files record different name text for the same award "
            "after limited text normalization. Whole-cell placeholders (such as N.A., T.B.D. and "
            "N / A) supply no name; a prefix in a name such as N.A. Supply is not a placeholder. "
            "A text difference does not establish distinct legal entities, a "
            "supplier name change or replacement, the payer or payee, payment, or wrongdoing. "
            "Release labels and import timestamps do not establish revision order. The report "
            "does not determine the correct name. Within-file conflicts and unsupported cases "
            "are not resolved by this comparison. No lead is not clearance."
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
