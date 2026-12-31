"""Compare a recorded Posted Award amount to a separately recorded Item Budget.

This is a narrow comparison of three decoded source amount roles, not proof
of a contractual allocation, price, purchase, payment, violation or corruption.
"""
from collections import Counter, defaultdict
import json
import unicodedata

from award_contract_period_audit import _citation_order
from award_notice_budget_audit import _centavos, _difference
from award_ntp_chronology_audit import _day, _order
from award_repeated_fingerprint_audit import (
    _AwardScope, _EVIDENCE_FIELDS, _NOTICE_FIELDS, _award_bearing, _complete,
    _decoded_rows, _literal_safe, _observe_scope,
)
from tender_line_item_quantity_audit import _LINE_BUNDLE, _ORDINAL, _quantity
from tender_procurement_mode_audit import _context_text


_COVERAGE = (
    "source_rows", "decoded_rows", "legacy_rows", "unusable_award_rows",
    "header_unattested_award_rows", "nonposted_award_rows", "unresolved_award_rows",
    "incomplete_fingerprint_award_rows", "complete_fingerprint_award_rows",
    "bound_awards", "ambiguous_awards", "assessed_awards", "unassessed_awards",
    "bound_digest_awards", "ambiguous_digest_awards", "unassessed_digest_awards",
    "assessed_digest_awards", "scope_veto_digest_awards",
    "insufficient_budgeted_lines_digest_awards", "at_or_below_item_budget_digest_awards",
    "above_notice_abc_digest_awards", "flagged_digest_awards", "flagged_awards",
    "flagged_bid_line_pairs", "flagged_tenders",
)
_NOTICE_CONTEXT = ("solicitation_number", "notice_title", "classification", "procurement_mode")
_LINE_CONTEXT = ("item_name", "unit_of_measure")
_AMOUNT_FIELDS = ("item_budget_php", "contract_amount_php", "approved_budget_php")
_CONTEXT_STATUSES = frozenset(("Posted", "Cancel", "Cancelled", "In-Preparation"))
_MAX_LEADS = 20_000
_MAX_CITATIONS = 100_000
_MAX_LEAD_CHARS = 8 * 1024 * 1024
_LEAD_STATUS = "recorded_award_above_item_budget_within_notice_abc"

REVIEWER_CHECK = (
    "Locate the cited Award notice and exact original extract and logical data row "
    "(header excluded). Check the complete retained same-Award and same-digest "
    "Bid/numbered-line scope against that original, including the other recorded "
    "budgeted lines. Compare the notice's approved item or lot budget schedule "
    "and amendments with the BAC decision, notice of award, per-item Contract "
    "Number, signed order/contract and any re-award, correction or subsequent "
    "documentation. Check actual payments separately."
)
LIMITATIONS = (
    "A lead compares three distinct recorded positive amount roles on one decoded "
    "source row: the Contract Amount is numerically greater than the Item Budget "
    "but no greater than the recorded notice ABC. At least two distinct numbered "
    "lines have coherent, positive recorded Item Budgets in that digest, each "
    "individually no greater than the recorded notice ABC. The selected Award "
    "has one recorded Bid and numbered line in its complete consistent retained "
    "decoded scope, with literal Posted labels. The other recorded budgeted-line "
    "count is a count of distinct known line numbers, not a sum of budgets or a "
    "claim about complete official notice or actual contract allocation. No "
    "amounts or quantities are summed, multiplied or treated as unit prices; "
    "recorded Quantity is the notice/item requirement, not a quantity awarded, "
    "ordered, delivered or paid. Per-item Contract Number, Award Type and Reason "
    "for Award are not mapped in these extracts. Matching Awardee Organization "
    "Name text does not verify supplier identity. A recorded Contract Amount is "
    "not a payment; Posted is a recorded source label, not current notice status. "
    "A discrepancy does not establish the same awarded lot, the operative budget, "
    "actual allocation, active obligations, overpayment, overpricing, legal "
    "noncompliance or corruption. Other valid recorded Awards are not combined "
    "or treated as net obligations. Archive counts, header, alias and exact-cell "
    "consistency do not authenticate the source or independently prove complete "
    "original Award or Bid/line scope. National logical-record counts bound "
    "citations, not national procurement coverage or incidence. Import times "
    "locate observations, not award, posting or amendment times. Release aliases "
    "add citations, not distinct lines or independent comparisons. Different "
    "digests are separate extract observations, not independent misconduct cases. "
    "Assessed at-or-below-item and above-notice-ABC categories describe only the "
    "narrow recorded amount comparison, not clearance. Missing, conflicting, "
    "unattested, unassessed or unlisted cases are not cleared."
)


def _observe_budget_scope(v, award, bid, line, digest, fields, attested, complete,
                          notices, lines, bad_bids, bad_lines):
    # Reuse the exact notice and line-bundle comparison, including raw spelling
    # and present-heading layout. Unlike a selected-line-only comparison, any
    # unknown or conflicting recorded line can invalidate the separate-budget
    # context for the entire observed Bid in this digest.
    _observe_scope(v, award, bid, line, digest, fields, attested,
                   notices, lines, bad_bids, bad_lines)
    if not bid or not attested:
        return
    bid_key = digest, bid
    abc = _centavos(v["approved_budget_php"])
    if (abc is None
            or not all(_context_text(v[k]) for k in _NOTICE_CONTEXT)
            or not all(isinstance(_day(v[k]), str) for k in ("published_date", "closing_date"))
            or not all(_literal_safe(v[k]) for k in _NOTICE_FIELDS if k in fields)):
        bad_bids.add(bid_key)

    # A local Award-bearing row is not a genuine Tender-only summary. A
    # distinct complete Award with a known literal non-Posted label can be
    # retained as context, without interpreting that label as legal or
    # current status and without borrowing that Award's history or amount.
    if (_award_bearing(v, award)
            and not (award and line and complete and v["award_notice_status"] in _CONTEXT_STATUSES)):
        bad_bids.add(bid_key)
    if not line:
        return
    item = _centavos(v["item_budget_php"])
    if (abc is None or item is None or _order(item) > _order(abc)
            or not all(_context_text(v[k]) for k in _LINE_CONTEXT)
            or _quantity(v["quantity"]) is None
            or not all(_literal_safe(v[k]) for k in _LINE_BUNDLE)):
        bad_lines.add((digest, bid, line))


def _candidate_amounts(values):
    return tuple(_centavos(values[k]) for k in _AMOUNT_FIELDS)


def _above_item_within_abc(item, contract, abc):
    return _order(item) < _order(contract) <= _order(abc)


def audit_award_line_item_budgets(events, editions):
    """Screen only the exact same-row Item Budget < Contract Amount <= ABC gap.

    This requires a complete stable one-line Posted Award fingerprint across
    all its retained decoded observations, and coherent separately recorded
    positive budgets for at least two known numbered lines in that Bid and
    physical digest. Other rows can withhold a comparison, never supply the
    selected amount or create a second line across files. All budgeted lines
    are checked individually, not summed. A global incomplete Award, local
    scope veto or insufficient recorded separate lines is unassessed rather
    than an assessed zero. Coverage tracks distinct awards and digest-award
    memberships separately; membership categories partition the assessed
    scope even when no lead is emitted.
    """
    if unicodedata.unidata_version != "15.0.0":
        raise ValueError("Pinned Unicode 15.0.0 is required for source context validation.")
    coverage = dict.fromkeys(_COVERAGE, 0)
    awards = defaultdict(_AwardScope)
    notices, lines = {}, {}
    bad_bids, bad_lines = set(), set()

    for award, bid, v, release, digest, n, stamp, fields, attested in _decoded_rows(events, editions, coverage):
        line_token = v["line_item_number"]
        line = line_token if _ORDINAL.fullmatch(line_token) else ""
        complete = bool(award and bid and line and attested and _complete(v, fields))
        _observe_budget_scope(v, award, bid, line, digest, fields, attested, complete,
                              notices, lines, bad_bids, bad_lines)

        if not award:
            coverage["unusable_award_rows"] += 1
            continue
        scope = awards[award]
        scope.digests.add(digest)
        if not attested:
            scope.unattested = True
            coverage["header_unattested_award_rows"] += 1
        else:
            scope.add_link(bid, line)
            if v["award_notice_status"] != "Posted":
                scope.incomplete = True
                coverage["nonposted_award_rows"] += 1
            elif not bid or not line:
                scope.incomplete = True
                coverage["unresolved_award_rows"] += 1
            elif not complete:
                scope.incomplete = True
                coverage["incomplete_fingerprint_award_rows"] += 1
            else:
                coverage["complete_fingerprint_award_rows"] += 1
                # Same complete present-field fingerprint as the repeated
                # Award audit, excluding only the raw Award reference.
                scope.add_complete(fields, v, digest, {
                    "source_release": release, "source_sha256": digest,
                    "source_record_number": n, "observed_at": stamp,
                    "raw_award_reference": v["award_reference"],
                })
                # Exact global fingerprint agreement means the amount
                # predicate cannot differ between eligible rows. No need to
                # retain all non-lead citation bodies in memory.
                if not _above_item_within_abc(*_candidate_amounts(v)):
                    scope.citations.clear()
        if scope.unattested or scope.ambiguous or scope.incomplete:
            scope.citations.clear()

    # Any bad numbered line vetoes the entire physical Bid scope: the lead
    # requires separately recorded budgets for every known numbered line.
    bad_bids.update((digest, bid) for digest, bid, _ in bad_lines)
    line_counts = Counter((digest, bid) for digest, bid, _ in lines)
    coverage["bound_awards"] = len(awards)
    coverage["bound_digest_awards"] = sum(len(scope.digests) for scope in awards.values())
    leads = []
    flagged_awards, flagged_pairs, flagged_tenders = set(), set(), set()
    total_chars = total_citations = 0

    for award, scope in awards.items():
        # Missing header proof takes precedence over apparent disagreement;
        # projected empty optional fields are not attested original cells.
        if scope.unattested:
            coverage["unassessed_awards"] += 1
            coverage["unassessed_digest_awards"] += len(scope.digests)
            continue
        if scope.ambiguous:
            coverage["ambiguous_awards"] += 1
            coverage["ambiguous_digest_awards"] += len(scope.digests)
            continue
        if scope.incomplete or scope.fingerprint is None:
            coverage["unassessed_awards"] += 1
            coverage["unassessed_digest_awards"] += len(scope.digests)
            continue

        fields, fingerprint = scope.fingerprint
        values = dict(zip(fields, fingerprint))
        item, contract, abc = _candidate_amounts(values)
        assessed = False
        for digest in scope.digests:
            key = digest, scope.bid
            if key in bad_bids:
                coverage["scope_veto_digest_awards"] += 1
                coverage["unassessed_digest_awards"] += 1
                continue
            line_count = line_counts[key]
            if (digest, scope.bid, scope.line) not in lines:
                raise ValueError("Complete Award has no recorded numbered-line scope.")
            if line_count < 2:
                coverage["insufficient_budgeted_lines_digest_awards"] += 1
                coverage["unassessed_digest_awards"] += 1
                continue

            coverage["assessed_digest_awards"] += 1
            assessed = True
            # Every known Item Budget is positive and individually <= ABC in
            # admitted scope, so these three amount categories are disjoint.
            if _order(contract) > _order(abc):
                coverage["above_notice_abc_digest_awards"] += 1
                continue
            if _order(contract) <= _order(item):
                coverage["at_or_below_item_budget_digest_awards"] += 1
                continue

            rows = scope.citations.get(digest)
            if not rows:
                raise ValueError("Comparable Award has no exact joint source citation.")
            total_citations += len(rows)
            if len(leads) >= _MAX_LEADS or total_citations > _MAX_CITATIONS:
                raise ValueError("Award line-item budget report exceeds evidence limits.")
            lead = {
                "case_id": f"philgeps:award:{award}", "award_reference": award,
                "tender_case_id": f"philgeps:tender:{scope.bid}", "bid_reference": scope.bid,
                "line_item_number": scope.line, "source_sha256": digest,
                "status": _LEAD_STATUS, "fingerprint_fields": list(fields),
                "other_recorded_budgeted_line_count": line_count - 1,
                "item_budget_centavos": item, "contract_amount_centavos": contract,
                "approved_budget_centavos": abc, "difference_centavos": _difference(contract, item),
                "raw_cells": {k: values[k] for k in _EVIDENCE_FIELDS},
                "observations": sorted(rows, key=_citation_order),
            }
            total_chars += len(json.dumps(lead, ensure_ascii=True, allow_nan=False, separators=(",", ":")))
            if total_chars > _MAX_LEAD_CHARS:
                raise ValueError("Award line-item budget report exceeds evidence limits.")
            leads.append(lead)
            coverage["flagged_digest_awards"] += 1
            flagged_awards.add(award)
            flagged_pairs.add((scope.bid, scope.line))
            flagged_tenders.add(scope.bid)
        coverage["assessed_awards" if assessed else "unassessed_awards"] += 1

    leads.sort(key=lambda lead: (*_order(lead["award_reference"]), lead["source_sha256"]))
    coverage.update(flagged_awards=len(flagged_awards), flagged_bid_line_pairs=len(flagged_pairs),
                    flagged_tenders=len(flagged_tenders))
    return {"schema_version": 1, "status": "assessed" if coverage["assessed_digest_awards"] else "unavailable",
            "coverage": coverage, "leads": leads}
