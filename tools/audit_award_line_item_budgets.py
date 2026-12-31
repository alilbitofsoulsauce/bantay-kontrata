"""Compare recorded Award Contract Amount with its same-row Item Budget and notice ABC.

This is a private source-checking diagnostic, not an allocation, purchase,
payment or compliance finding. It reads only explicit staged evidence.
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
from award_notice_budget_audit import _centavos, _difference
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



# Independently pin the bounded output contract. A supporting line count is
# aggregate retained-source context, not a selected row or a complete schedule.
_ROW_COUNTS = (
    "unusable_award_rows", "header_unattested_award_rows", "nonposted_award_rows",
    "unresolved_award_rows", "incomplete_fingerprint_award_rows", "complete_fingerprint_award_rows",
)
_COVERAGE_KEYS = {
    "source_rows", "decoded_rows", "legacy_rows", *_ROW_COUNTS,
    "bound_awards", "ambiguous_awards", "assessed_awards", "unassessed_awards",
    "bound_digest_awards", "ambiguous_digest_awards", "unassessed_digest_awards",
    "assessed_digest_awards", "scope_veto_digest_awards",
    "insufficient_budgeted_lines_digest_awards", "at_or_below_item_budget_digest_awards",
    "above_notice_abc_digest_awards", "flagged_digest_awards", "flagged_awards",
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
_NOTICE_FIELDS = (
    "buyer", "bid_reference", "solicitation_number", "notice_title", "classification",
    "procurement_mode", "published_date", "closing_date", "approved_budget_php",
)
_LINE_FIELDS = ("line_item_number", "item_name", "quantity", "unit_of_measure", "item_budget_php")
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
            or not 0 <= lead_count <= _MAX_LEADS or c["flagged_digest_awards"] != lead_count):
        return False
    # A physical source digest contributes at most one retained row inventory.
    # Labels for the same original must not inflate independent digest counts.
    physical_rows = {}
    for (_, digest), (count, origin, _, _) in manifest.items():
        if origin == _DECODED and physical_rows.setdefault(digest, count) != count:
            return False
    expected_decoded = sum(n for n, origin, _, _ in manifest.values() if origin == _DECODED)
    expected_legacy = sum(n for n, origin, _, _ in manifest.values() if origin == _LEGACY)
    return (
        c["decoded_rows"] == expected_decoded and c["legacy_rows"] == expected_legacy
        and c["source_rows"] == c["decoded_rows"] + c["legacy_rows"]
        and c["decoded_rows"] == sum(c[k] for k in _ROW_COUNTS)
        and c["bound_awards"] == c["assessed_awards"] + c["ambiguous_awards"] + c["unassessed_awards"]
        and c["bound_awards"] <= c["bound_digest_awards"]
        <= c["decoded_rows"] - c["unusable_award_rows"]
        and c["bound_digest_awards"] <= sum(physical_rows.values())
        and (c["bound_digest_awards"] == 0) == (c["bound_awards"] == 0)
        and c["bound_digest_awards"] == (
            c["assessed_digest_awards"] + c["ambiguous_digest_awards"] + c["unassessed_digest_awards"])
        and c["ambiguous_awards"] <= c["ambiguous_digest_awards"]
        and (c["ambiguous_awards"] == 0) == (c["ambiguous_digest_awards"] == 0)
        and c["unassessed_awards"] <= c["unassessed_digest_awards"]
        and c["assessed_awards"] <= c["assessed_digest_awards"] <= c["complete_fingerprint_award_rows"]
        and (c["assessed_awards"] == 0) == (c["assessed_digest_awards"] == 0)
        and c["scope_veto_digest_awards"] + c["insufficient_budgeted_lines_digest_awards"]
        <= c["unassessed_digest_awards"]
        and c["assessed_digest_awards"] == (
            c["at_or_below_item_budget_digest_awards"] + c["above_notice_abc_digest_awards"] + lead_count)
        and c["flagged_awards"] <= min(c["assessed_awards"], lead_count)
        and c["flagged_tenders"] <= c["flagged_bid_line_pairs"] <= lead_count
    )


def _report_valid(result, files):
    if (type(result) is not dict or set(result) != {"schema_version", "status", "coverage", "leads"}
            or type(result["schema_version"]) is not int or result["schema_version"] != 1
            or type(result["leads"]) is not list):
        return False
    manifest, unattested, missing_by_digest = _editions(files)
    # Missing proof in any alias withholds the digest, even if a different
    # label declares it. Required output roles must have present headings.
    unattested.update(d for (_, d), (_, origin, _, total) in manifest.items()
                      if origin == _DECODED and total is None)
    unattested.update(d for d, missing in missing_by_digest.items()
                      if not set(_EVIDENCE_FIELDS).isdisjoint(missing))
    c, leads = result["coverage"], result["leads"]
    if (not _coverage_valid(c, len(leads), manifest)
            or result["status"] != ("assessed" if c["assessed_digest_awards"] else "unavailable")):
        return False
    # These are necessary inventory bounds, not reconstructed per-Award
    # histories. One physical digest can have several release aliases.
    physical_counts = {digest: count for (_, digest), (count, origin, _, _) in manifest.items()
                       if origin == _DECODED}
    physical_count = sum(physical_counts.values())
    eligible_physical = sum(count for digest, count in physical_counts.items()
                            if digest not in unattested)
    unattested_rows = sum(count for (_, digest), (count, origin, _, _) in manifest.items()
                          if origin == _DECODED and digest in unattested)
    attested_rows = c["decoded_rows"] - unattested_rows
    unattested_unusable = unattested_rows - c["header_unattested_award_rows"]
    assessed_remaining = c["assessed_digest_awards"] - c["flagged_digest_awards"]
    bound_remaining = c["bound_digest_awards"] - c["flagged_digest_awards"]
    if (not 0 <= unattested_unusable <= c["unusable_award_rows"]
            or c["header_unattested_award_rows"] > unattested_rows
            or sum(c[k] for k in ("nonposted_award_rows", "unresolved_award_rows",
                                  "incomplete_fingerprint_award_rows",
                                  "complete_fingerprint_award_rows")) > attested_rows
            or c["assessed_digest_awards"] > eligible_physical
            or c["assessed_awards"] - c["flagged_awards"] > assessed_remaining
            or c["bound_awards"] - c["flagged_awards"] > bound_remaining
            or (c["header_unattested_award_rows"] > 0 and c["unassessed_awards"] == 0)):
        return False
    releases = defaultdict(set)
    for (release, digest), (_, origin, _, _) in manifest.items():
        if origin == _DECODED:
            releases[digest].add(release)

    seen_anchors, award_contexts, notices, line_contexts = set(), {}, {}, {}
    bid_lines, tenders = set(), set()
    # Claimed supporting lines are only counts. Check their distinct-line
    # and row-inventory feasibility jointly across every emitted lead.
    bid_scope_counts, bid_scope_lines = {}, defaultdict(set)
    citations_by_edition = Counter()
    previous_lead = None
    total_citations = total_chars = physical_citations = 0
    for lead in leads:
        if (type(lead) is not dict or set(lead) != {
                "case_id", "award_reference", "tender_case_id", "bid_reference", "line_item_number",
                "source_sha256", "status", "fingerprint_fields", "other_recorded_budgeted_line_count",
                "item_budget_centavos", "contract_amount_centavos", "approved_budget_centavos",
                "difference_centavos", "raw_cells", "observations",
            } or lead["status"] != "recorded_award_above_item_budget_within_notice_abc"):
            return False
        award, bid, line, digest = (lead[k] for k in (
            "award_reference", "bid_reference", "line_item_number", "source_sha256"))
        if (not _number(award) or lead["case_id"] != f"philgeps:award:{award}"
                or not _number(bid) or lead["tender_case_id"] != f"philgeps:tender:{bid}"
                or not _number(line) or type(digest) is not str
                or digest not in releases or digest in unattested):
            return False
        order = (*_order(award), digest)
        if previous_lead is not None and order <= previous_lead:
            return False
        previous_lead = order
        fingerprint = [k for k in COLUMNS.values()
                       if k != "award_reference" and k not in missing_by_digest[digest]]
        if (type(lead["fingerprint_fields"]) is not list or lead["fingerprint_fields"] != fingerprint
                or not set(_EVIDENCE_FIELDS).issubset(fingerprint)):
            return False

        other_count = lead["other_recorded_budgeted_line_count"]
        cells, observations = lead["raw_cells"], lead["observations"]
        if (type(other_count) is not int or not 1 <= other_count <= _MAX_ARCHIVE
                or type(cells) is not dict or set(cells) != set(_EVIDENCE_FIELDS)
                or any(type(v) is not str or not _literal_safe(v) for v in cells.values())
                or cells["buyer"].strip().upper() != BUYER or _award(cells["bid_reference"]) != bid
                or cells["line_item_number"] != line or cells["award_notice_status"] != "Posted"
                or not all(_context_text(cells[k]) for k in _CONTEXT_FIELDS)
                or _name_key(cells["awardee"]) in (None, _UNSUPPORTED)
                or _quantity(cells["quantity"]) is None
                or any(type(_day(cells[k])) is not str for k in _DAY_FIELDS)
                or type(observations) is not list or not observations):
            return False
        item, amount, abc = (_centavos(cells[k]) for k in (
            "item_budget_php", "contract_amount_php", "approved_budget_php"))
        if (not all(_number(v) for v in (item, amount, abc))
                or not _order(item) < _order(amount) <= _order(abc)
                or lead["item_budget_centavos"] != item or lead["contract_amount_centavos"] != amount
                or lead["approved_budget_centavos"] != abc
                or lead["difference_centavos"] != _difference(amount, item)):
            return False

        context = tuple(fingerprint), tuple(cells[k] for k in _EVIDENCE_FIELDS)
        if award_contexts.setdefault(award, context) != context:
            return False
        scope = digest, bid
        notice = tuple(cells[k] for k in _NOTICE_FIELDS)
        line_context = tuple(cells[k] for k in _LINE_FIELDS)
        if (notices.setdefault(scope, notice) != notice
                or line_contexts.setdefault((*scope, line), line_context) != line_context
                or bid_scope_counts.setdefault(scope, other_count + 1) != other_count + 1):
            return False
        bid_scope_lines[scope].add(line)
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
                    or _order(n) > _order(str(national)) or (key, n) in seen_anchors):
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
        physical_citations += len(physical_rows)
        bid_lines.add((bid, line))
        tenders.add(bid)
        total_chars += len(json.dumps(lead, ensure_ascii=True, allow_nan=False, separators=(",", ":")))
        if total_chars > _MAX_LEAD_CHARS:
            return False
    needed_by_digest = Counter()
    for scope, count in bid_scope_counts.items():
        unreported = count - len(bid_scope_lines[scope])
        if unreported < 0:
            return False
        needed_by_digest[scope[0]] += unreported
    # Even unspecified supporting lines need separate physical records in
    # each alias. Never use an alias or another Bid's selected row twice.
    if any(citations_by_edition[key] + needed_by_digest[key[1]] > expected
           for key, (expected, origin, _, _) in manifest.items() if origin == _DECODED):
        return False
    # Supporting lines can occupy complete other-Award rows (including
    # known nonposted context) or genuine Tender-only rows, but not
    # incomplete/unattested numbered-line evidence. An unreported supporting
    # row can also satisfy a remaining Award-membership floor: check these
    # necessary capacity bounds separately, never add them together.
    alias_support_rows = sum(needed * len(releases[digest])
                             for digest, needed in needed_by_digest.items())
    support_capacity = (c["complete_fingerprint_award_rows"] + c["nonposted_award_rows"]
                        + c["unusable_award_rows"] - unattested_unusable)
    return (
        total_citations <= c["complete_fingerprint_award_rows"]
        and physical_citations + assessed_remaining <= eligible_physical
        and physical_citations + bound_remaining <= physical_count
        and total_citations + assessed_remaining <= c["complete_fingerprint_award_rows"]
        and total_citations + bound_remaining <= c["decoded_rows"] - c["unusable_award_rows"]
        and total_citations + alias_support_rows <= support_capacity
        and len(award_contexts) == c["flagged_awards"]
        and len(bid_lines) == c["flagged_bid_line_pairs"]
        and len(tenders) == c["flagged_tenders"]
    )


def report(stage_dir):
    """Inspect only the explicitly selected staged manifest and observation archive."""
    official = _official_dir(_local_argument(stage_dir))
    from award_line_item_budget_audit import (
        LIMITATIONS, REVIEWER_CHECK, audit_award_line_item_budgets,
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
                result = audit_award_line_item_budgets(_rows(observations), files)
            if not _report_valid(result, files):
                raise ValueError("Unexpected Award/Item Budget comparison report.")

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
    except (KeyError, OSError, TypeError, ValueError, OverflowError, RuntimeError, AttributeError, ImportError, MemoryError):
        # Never emit archive paths, raw cells or a partial report on failure.
        print('{"status":"error","error":"invalid_or_incomplete_stage"}', file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
