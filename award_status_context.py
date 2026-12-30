"""Trace a literal Award Notice Status in staged PhilGEPS source rows.

This is context for interpreting linked award amounts, not an anomaly detector.
It neither inspects the aggregate nor decides which award is current, included,
cancelled, replaced, payable, or paid.
"""
from collections import Counter, defaultdict
import re

from award_contract_period_audit import _award, _citation_order
from integration import BUYER
from refresh_official import NULLS
from source_amount_syntax_audit import _ORDINARY
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest


_FIELDS = ("buyer", "award_reference", "bid_reference", "contract_amount_php", "award_notice_status")
_COVERAGE = ("source_rows", "decoded_rows", "legacy_rows", "unusable_award_rows",
             "eligible_cancel_rows", "eligible_posted_rows", "other_bound_rows",
             "bound_awards", "ambiguous_awards", "assessed_awards", "unassessed_awards",
             "context_awards")


def _order(number):
    return len(number), number


def _decoded_rows(events, editions, coverage):
    """Check transport and row identity before treating staged cells as source text."""
    manifest = _manifest(editions)
    seen, counts = set(), Counter()
    national_counts, digest_rows = {}, defaultdict(dict)
    for (_, digest), (_, origin, _, national) in manifest.items():
        if (origin == _DECODED and national is not None
                and national_counts.setdefault(digest, national) != national):
            raise ValueError("Decoded aliases disagree on the file's national row count.")

    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid staged observation.")
        release, digest = key = _edition_key(event.get("source_release"), event.get("source_sha256"))
        number = event.get("source_record_number")
        if key not in manifest or not (isinstance(number, str) and re.fullmatch(r"[1-9][0-9]*", number)):
            raise ValueError("Observation has no matching edition or valid logical source row.")
        if (key, number) in seen:
            raise ValueError("Duplicate edition-specific source row.")
        seen.add((key, number))
        _, origin, stamp, national = manifest[key]
        if national is not None and _order(number) > _order(str(national)):
            raise ValueError("Source row exceeds the edition's total logical-record count.")
        if event.get("value_origin") != origin or "observed_at" not in event or event["observed_at"] != stamp:
            raise ValueError("Observation provenance does not match its edition manifest.")
        counts[key] += 1
        coverage["source_rows"] += 1
        if origin == _LEGACY:
            coverage["legacy_rows"] += 1
            continue

        coverage["decoded_rows"] += 1
        values, ids = event.get("values"), event.get("case_ids")
        if not isinstance(values, dict) or not isinstance(ids, dict):
            raise ValueError("Observation lacks source values or case identifiers.")
        cells = tuple(values.get(field) for field in _FIELDS)
        if not all(isinstance(cell, str) for cell in cells):
            raise ValueError("Missing or invalid award-status source cells.")
        buyer, raw_award, raw_bid, raw_amount, raw_status = cells
        if buyer.strip().upper() != BUYER:
            raise ValueError("Observation buyer does not match the staged buyer.")
        if digest_rows[digest].setdefault(number, cells) != cells:
            raise ValueError("Same source digest and logical row have inconsistent decoded cells.")
        award, bid = _award(raw_award), _award(raw_bid)
        for kind, ref in (("award", award), ("tender", bid)):
            if ids.get(kind) != (f"philgeps:{kind}:{ref}" if ref else None):
                raise ValueError("Case identifier does not match its source cell.")
        if not award:
            coverage["unusable_award_rows"] += 1
            continue
        yield award, bid, {
            "source_release": release, "source_sha256": digest, "source_record_number": number,
            "observed_at": stamp, "raw_award_reference": raw_award, "raw_bid_reference": raw_bid,
            "raw_contract_amount": raw_amount, "raw_award_notice_status": raw_status,
        }

    for key, (expected, origin, _, _) in manifest.items():
        if counts[key] != expected:
            raise ValueError("Staged observation counts do not match the edition manifest.")
        if origin == _DECODED and len(digest_rows[key[1]]) != expected:
            raise ValueError("Source digest aliases have inconsistent row coverage.")


def audit_award_status_context(events, editions):
    """Return one source context per award with a jointly recorded literal 'Cancel'.

    A trigger requires an exact award, bid, ordinary nonnegative Contract Amount
    spelling and exact status on one decoded row. Status is never normalized.
    An award without a trigger is assessed only if *every* bound row meets the
    same requirements with literal 'Posted'. Neither case denotes current status.
    Unsupported or conflicting bid links block the tender association altogether.
    """
    coverage = dict.fromkeys(_COVERAGE, 0)
    observations, bids = defaultdict(list), defaultdict(set)
    cancel, not_all_posted, invalid_link = set(), set(), set()
    for award, bid, row in _decoded_rows(events, editions, coverage):
        observations[award].append(row)
        if bid:
            bids[award].add(bid)
        elif row["raw_bid_reference"].strip().casefold() not in NULLS | {"0"}:
            invalid_link.add(award)

        # Only classify the literal on a jointly usable row; no normalized peso
        # number is computed, and other rows remain intact (including blanks).
        joint = bid and _ORDINARY.fullmatch(row["raw_contract_amount"].strip(" \t"))
        label = row["raw_award_notice_status"]
        if joint and label == "Posted":
            coverage["eligible_posted_rows"] += 1
        else:
            not_all_posted.add(award)
            if joint and label == "Cancel":
                cancel.add(award)
                coverage["eligible_cancel_rows"] += 1
            else:
                coverage["other_bound_rows"] += 1

    contexts = []
    coverage["bound_awards"] = len(observations)
    for award in sorted(observations, key=_order):
        links = bids.get(award, set())
        if award in invalid_link or len(links) > 1:
            coverage["ambiguous_awards"] += 1
            continue
        if award not in cancel and award in not_all_posted:
            coverage["unassessed_awards"] += 1
            continue
        coverage["assessed_awards"] += 1
        if award in cancel:
            bid, = links
            contexts.append({
                "case_id": f"philgeps:award:{award}", "award_reference": award,
                "tender_case_id": f"philgeps:tender:{bid}", "bid_reference": bid,
                "status": "recorded_cancel_label",
                "observations": sorted(observations[award], key=_citation_order),
            })
    coverage["context_awards"] = len(contexts)
    return {"schema_version": 1, "status": "assessed" if coverage["assessed_awards"] else "unavailable",
            "coverage": coverage, "contexts": contexts}
