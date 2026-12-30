"""Compare the recorded Notice to Proceed Date with the Award Date on the same source row."""
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import json
import os
from pathlib import Path
import stat

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from source_observations import OBSERVATIONS_FILE, parse_evidence_object
from tender_closing_clock_audit import _manifest
from tools.audit_tender_closing_clocks import (
    _MAX_ARCHIVE, _MAX_MANIFEST, _MAX_ROW, _Parser, _file, _legacy, _node,
)


def _official_dir(value):
    if not isinstance(value, (str, Path)) or not str(value):
        raise ValueError("Supply an explicit local staging root.")
    root = Path(value)
    if (".." in root.parts or str(value).startswith(("//", "\\\\")) or
            (root.drive and not root.root) or (os.name == "nt" and root.root and not root.drive)):
        raise ValueError("Unsupported staging root.")
    root = root.absolute()
    if str(root).startswith(("//", "\\\\")):
        raise ValueError("Unsupported staging root.")
    if os.name == "nt":
        import ctypes
        if (any(":" in p or p.endswith((" ", ".")) or Path(p).is_reserved() for p in root.parts[1:]) or
                ctypes.windll.kernel32.GetDriveTypeW(str(root.anchor)) not in (2, 3, 5, 6)):
            raise ValueError("Unsupported staging root.")
    official = root / "official"
    for directory in (*reversed(official.parents), official):
        _node(directory, stat.S_ISDIR)
    return official


def _rows(stream):
    total = 0
    while line := stream.readline(_MAX_ROW + 1):
        total += len(line)
        if len(line) > _MAX_ROW or total > _MAX_ARCHIVE:
            raise ValueError("Staged input exceeds read limit.")
        yield parse_evidence_object(line.decode("utf-8"))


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
            from award_ntp_chronology_audit import audit_award_ntp_chronology

            with _file(archive, _MAX_ARCHIVE) as observations:
                result = audit_award_ntp_chronology(_rows(observations), files)

    return {
        **result,
        "reviewer_check": (
            "Match the exact award reference, original file digest and logical record. Compare both "
            "raw date cells with the award notice, signed Notice to Proceed and any dated correction "
            "for the same award and scope. Check receipt evidence separately if receipt matters."
        ),
        "limitations": (
            "This compares recorded calendar days, not actual approval, issuance, receipt, contract "
            "effectivity, start of work or payment. Publication and import dates do not stand in for "
            "the Award Date or Notice to Proceed Date. A lead does not establish the governing dates, "
            "backdating, noncompliance or corruption. No lead is not clearance."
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
