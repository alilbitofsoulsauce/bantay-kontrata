"""Inspect distinct recorded Award references with indistinguishable staged source rows.

This is a private source-checking diagnostic, not duplicate contract or payment
evidence. It never fetches originals or reads merged scoring tables.
"""
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import unicodedata

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from award_contract_period_audit import _award, _citation_order
from award_notice_budget_audit import _centavos
from award_ntp_chronology_audit import _day
from awardee_name_conflict_audit import _UNSUPPORTED, _name_key
from award_publication_chronology_audit import _editions
from dpwh_chronology_source_verifier import _local_argument
from integration import BUYER
from refresh_official import COLUMNS
from source_observations import OBSERVATIONS_FILE, parse_evidence_object
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest
from tender_line_item_quantity_audit import _quantity
from tender_procurement_mode_audit import _context_text
from tools.audit_award_ntp_chronology import _official_dir, _rows
from tools.audit_tender_closing_clocks import _MAX_ARCHIVE, _MAX_MANIFEST, _Parser, _file, _legacy


# Pin the public report shape independently of the engine. Only the selected
# bounded raw role cells and edition-specific anchors may leave this CLI;
# neither arbitrary fingerprint values nor unassessed records are an output.
_ROW_COUNTS = (
    "unusable_award_rows", "header_unattested_award_rows", "nonposted_award_rows",
    "unresolved_award_rows", "incomplete_fingerprint_award_rows", "complete_fingerprint_award_rows",
)
_COVERAGE_KEYS = {
    "source_rows", "decoded_rows", "legacy_rows", *_ROW_COUNTS,
    "bound_awards", "ambiguous_awards", "assessed_awards", "unassessed_awards",
    "bound_digest_awards", "assessed_digest_awards", "scope_veto_digest_awards",
    "assessed_fingerprint_groups", "lead_groups", "flagged_digest_awards", "flagged_awards",
    "flagged_bid_line_pairs", "flagged_tenders",
}
_EVIDENCE_FIELDS = (
    "buyer", "bid_reference", "solicitation_number", "notice_title", "classification",
    "procurement_mode", "published_date", "closing_date", "approved_budget_php",
    "line_item_number", "item_name", "quantity", "unit_of_measure", "item_budget_php",
    "award_title", "awardee", "award_date", "award_published_date", "contract_amount_php",
    "award_notice_status",
)
_CONTEXT_FIELDS = (
    "solicitation_number", "notice_title", "classification", "procurement_mode",
    "item_name", "unit_of_measure", "award_title", "awardee",
)
_AMOUNT_FIELDS = ("approved_budget_php", "item_budget_php", "contract_amount_php")
_DAY_FIELDS = ("published_date", "closing_date", "award_date", "award_published_date")
_ORDINAL = re.compile(r"[1-9][0-9]*")
_MAX_LEADS = 20_000
_MAX_CITATIONS = 100_000
_MAX_LEAD_CHARS = 8 * 1024 * 1024


def _number(value):
    return type(value) is str and _ORDINAL.fullmatch(value) is not None


def _order(value):
    return len(value), value


def _literal_safe(value):
    return ("\ufffd" not in value and all(
        c in "\t\r\n" or unicodedata.category(c) not in {"Cc", "Cf", "Cs"} for c in value))


def _coverage_valid(c, lead_count, manifest):
    if (type(c) is not dict or set(c) != _COVERAGE_KEYS
            or any(type(n) is not int or not 0 <= n <= _MAX_ARCHIVE for n in c.values())
            or not 0 <= lead_count <= _MAX_LEADS or c["lead_groups"] != lead_count):
        return False
    expected_decoded = sum(n for n, origin, _, _ in manifest.values() if origin == _DECODED)
    expected_legacy = sum(n for n, origin, _, _ in manifest.values() if origin == _LEGACY)
    return (
        c["decoded_rows"] == expected_decoded
        and c["legacy_rows"] == expected_legacy
        and c["source_rows"] == c["decoded_rows"] + c["legacy_rows"]
        and c["decoded_rows"] == sum(c[k] for k in _ROW_COUNTS)
        and c["bound_awards"] == c["assessed_awards"] + c["ambiguous_awards"] + c["unassessed_awards"]
        and c["bound_awards"] <= c["bound_digest_awards"]
        <= c["decoded_rows"] - c["unusable_award_rows"]
        and (c["bound_digest_awards"] == 0) == (c["bound_awards"] == 0)
        and c["assessed_awards"] <= c["assessed_digest_awards"] <= c["complete_fingerprint_award_rows"]
        and c["assessed_digest_awards"] <= c["bound_digest_awards"]
        and (c["assessed_digest_awards"] == 0) == (c["assessed_awards"] == 0)
        and c["scope_veto_digest_awards"] <= c["bound_digest_awards"] - c["assessed_digest_awards"]
        and lead_count <= c["assessed_fingerprint_groups"] <= c["assessed_digest_awards"]
        and c["assessed_digest_awards"] == c["flagged_digest_awards"] + c["assessed_fingerprint_groups"] - lead_count
        and 2 * lead_count <= c["flagged_digest_awards"]
        and c["flagged_awards"] <= min(c["assessed_awards"], c["flagged_digest_awards"])
        and c["flagged_tenders"] <= c["flagged_bid_line_pairs"] <= lead_count
    )


def _report_valid(result, files):
    if (type(result) is not dict or set(result) != {"schema_version", "status", "coverage", "leads"}
            or type(result["schema_version"]) is not int or result["schema_version"] != 1
            or type(result["leads"]) is not list):
        return False
    manifest, unattested, missing_by_digest = _editions(files)
    # A count declaration in one alias cannot repair another alias's absence.
    # Likewise a projected blank cannot replace a required evidence heading.
    unattested.update(d for (_, d), (_, origin, _, national) in manifest.items()
                      if origin == _DECODED and national is None)
    unattested.update(d for d, missing in missing_by_digest.items()
                      if not set(_EVIDENCE_FIELDS).isdisjoint(missing))
    c, leads = result["coverage"], result["leads"]
    if (not _coverage_valid(c, len(leads), manifest)
            or result["status"] != ("assessed" if c["assessed_digest_awards"] else "unavailable")):
        return False
    releases = defaultdict(set)
    for (release, digest), (_, origin, _, _) in manifest.items():
        if origin == _DECODED:
            releases[digest].add(release)

    seen_members, seen_anchors, award_contexts, bid_lines, tenders = set(), set(), {}, set(), set()
    citations_by_edition = Counter()
    previous_group = None
    total_citations, total_chars = 0, 0
    for lead in leads:
        if (type(lead) is not dict or set(lead) != {
                "tender_case_id", "bid_reference", "line_item_number", "source_sha256",
                "status", "fingerprint_fields", "raw_cells", "members",
            } or lead["status"] != "distinct_posted_award_references_repeat_recorded_fields"):
            return False
        bid, line, digest = lead["bid_reference"], lead["line_item_number"], lead["source_sha256"]
        if (not _number(bid) or not _number(line) or lead["tender_case_id"] != f"philgeps:tender:{bid}"
                or type(digest) is not str or digest not in releases or digest in unattested):
            return False
        fingerprint = [k for k in COLUMNS.values()
                       if k != "award_reference" and k not in missing_by_digest[digest]]
        if (type(lead["fingerprint_fields"]) is not list or lead["fingerprint_fields"] != fingerprint
                or not set(_EVIDENCE_FIELDS).issubset(fingerprint)):
            return False
        cells, members = lead["raw_cells"], lead["members"]
        if (type(cells) is not dict or set(cells) != set(_EVIDENCE_FIELDS)
                or any(type(v) is not str or not _literal_safe(v) for v in cells.values())
                or cells["buyer"].strip().upper() != BUYER or _award(cells["bid_reference"]) != bid
                or cells["line_item_number"] != line or cells["award_notice_status"] != "Posted"
                or not all(_context_text(cells[k]) for k in _CONTEXT_FIELDS)
                or _name_key(cells["awardee"]) in (None, _UNSUPPORTED)
                or _quantity(cells["quantity"]) is None
                or any(_centavos(cells[k]) is None for k in _AMOUNT_FIELDS)
                or any(type(_day(cells[k])) is not str for k in _DAY_FIELDS)
                or type(members) is not list or not 2 <= len(members) <= c["flagged_digest_awards"]):
            return False
        previous_award = None
        first_award = None
        for member in members:
            if type(member) is not dict or set(member) != {"case_id", "award_reference", "observations"}:
                return False
            award, observations = member["award_reference"], member["observations"]
            if (not _number(award) or member["case_id"] != f"philgeps:award:{award}"
                    or (previous_award is not None and _order(award) <= _order(previous_award))
                    or (digest, award) in seen_members
                    or type(observations) is not list or not observations):
                return False
            context = tuple(fingerprint), tuple(cells[k] for k in _EVIDENCE_FIELDS)
            if award_contexts.setdefault(award, context) != context:
                return False
            if first_award is None:
                first_award = award
            previous_award = award
            seen_members.add((digest, award))
            physical_rows = {}
            previous_citation = None
            for row in observations:
                total_citations += 1
                if (total_citations > _MAX_CITATIONS or type(row) is not dict or set(row) != {
                        "source_release", "source_sha256", "source_record_number", "observed_at",
                        "raw_award_reference",
                    } or row["source_sha256"] != digest or not _number(row["source_record_number"])
                        or type(row["raw_award_reference"]) is not str
                        or not _literal_safe(row["raw_award_reference"])
                        or _award(row["raw_award_reference"]) != award):
                    return False
                release, _ = key = _edition_key(row["source_release"], row["source_sha256"])
                if key not in manifest or release not in releases[digest]:
                    return False
                n = row["source_record_number"]
                _, origin, stamp, national = manifest[key]
                if (origin != _DECODED or row["observed_at"] != stamp or national is None
                        or _order(n) > _order(str(national))
                        or (key, n) in seen_anchors):
                    return False
                citation_order = _citation_order(row)
                if previous_citation is not None and citation_order <= previous_citation:
                    return False
                previous_citation = citation_order
                seen_anchors.add((key, n))
                citations_by_edition[key] += 1
                if citations_by_edition[key] > manifest[key][0]:
                    return False
                raw_ref, aliases = physical_rows.setdefault(n, (row["raw_award_reference"], set()))
                if raw_ref != row["raw_award_reference"]:
                    return False
                aliases.add(release)
            if any(aliases != releases[digest] for _, aliases in physical_rows.values()):
                return False
        group_order = (*_order(bid), *_order(line), digest, *_order(first_award))
        if previous_group is not None and group_order <= previous_group:
            return False
        previous_group = group_order
        bid_lines.add((bid, line))
        tenders.add(bid)
        total_chars += len(json.dumps(lead, ensure_ascii=True, allow_nan=False, separators=(",", ":")))
        if total_chars > _MAX_LEAD_CHARS:
            return False
    return (
        total_citations <= c["complete_fingerprint_award_rows"]
        and len(seen_members) == c["flagged_digest_awards"]
        and len(award_contexts) == c["flagged_awards"]
        and len(bid_lines) == c["flagged_bid_line_pairs"]
        and len(tenders) == c["flagged_tenders"]
    )


def report(stage_dir):
    """Inspect only the explicitly selected staged manifest and observation archive."""
    official = _official_dir(_local_argument(stage_dir))
    from award_repeated_fingerprint_audit import (
        LIMITATIONS, REVIEWER_CHECK, audit_award_repeated_fingerprints,
    )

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
            with _file(archive, _MAX_ARCHIVE) as observations:
                result = audit_award_repeated_fingerprints(_rows(observations), files)
            if not _report_valid(result, files):
                raise ValueError("Unexpected Award comparison report.")

    return {**result, "reviewer_check": REVIEWER_CHECK, "limitations": LIMITATIONS}


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--stage-dir", required=True, action="append", metavar="ROOT",
                        help="Explicit local private refresh_official.py stage containing the official directory")
    args = parser.parse_args(argv)
    if len(args.stage_dir) != 1:
        parser.error("Supply the staging directory once.")
    try:
        output = json.dumps(report(args.stage_dir[0]), ensure_ascii=True, allow_nan=False, indent=2)
    except (KeyError, OSError, TypeError, ValueError, OverflowError, RuntimeError, AttributeError, ImportError):
        # Never emit archive paths, raw cells or a partial report on failure.
        print('{"status":"error","error":"invalid_or_incomplete_stage"}', file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
