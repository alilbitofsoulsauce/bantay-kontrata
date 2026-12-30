"""Compare exact award-to-bid source references across staged PhilGEPS editions."""
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from contextlib import ExitStack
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
    """Read fixed staged source evidence plus the optional link-withholding receipt."""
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
            from award_bid_reference_audit import audit_award_bid_references
            from tools.audit_tender_closing_dates import _document

            with ExitStack() as inputs:
                stream = inputs.enter_context(_file(archive, _MAX_ARCHIVE))
                receipt = _document(inputs, official / "scoring_exclusions.json", _MAX_MANIFEST, optional=True)
                result = audit_award_bid_references(_observations(stream), files, receipt)

    return {
        **result,
        "reviewer_check": (
            "Locate the award and each candidate bid by their distinct identifiers. Read both raw "
            "reference cells in each cited release, file digest and logical record. Compare the "
            "original award, the candidate notices and any dated corrections or supplements."
        ),
        "limitations": (
            "A lead means distinct decoded files record different bids for the same award. They do "
            "not establish the correct tender, an amendment, a wrong award, noncompliance or corruption. "
            "A matched receipt describes only how this stage withheld the link; an unverified receipt "
            "does not establish that any link was used. Release labels and import timestamps do not "
            "establish publication order. No lead is not clearance."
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
