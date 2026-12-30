"""Compare a numbered line item budget with the notice-level ABC recorded on the same tender row."""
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
    """Read only the fixed manifest and source observation archive at the explicit stage."""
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
            from tender_line_item_notice_budget_audit import audit_tender_line_item_notice_budgets

            with _file(archive, _MAX_ARCHIVE) as observations:
                result = audit_tender_line_item_notice_budgets(_rows(observations), files)

    return {
        **result,
        "reviewer_check": (
            "Open the exact original extract for the cited release and full digest. At the cited "
            "logical row, match the tender reference and line item number, then read Item Budget "
            "and Approved Budget of the Contract together. Check the applicable issued notice, "
            "item schedule, specifications and dated addenda for that item. If an original or "
            "addendum is missing, record that gap rather than deciding which figure governs."
        ),
        "limitations": (
            "Each lead is a historical source observation: a numbered line's recorded Item Budget "
            "exceeds the notice-level ABC on the same extract row. The comparison does not sum "
            "sibling items, infer a lot, calculate a unit price or use an award contract amount. "
            "It does not establish a current budget, approved amendment, purchase, payment, "
            "overpayment, noncompliance or corruption. Alias releases of identical bytes are not "
            "independent evidence. A missing comparison is not a finding, and no lead is not clearance."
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
