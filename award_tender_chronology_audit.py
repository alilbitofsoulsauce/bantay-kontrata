"""Compare recorded Award Date with Closing Date on the very same decoded source row.

No dates or relationships are filled from other rows. A lead calls for checking
the notice, supplements and award documents; it is not a finding about conduct.
"""
from collections import Counter, defaultdict
import re

from award_contract_period_audit import _award, _citation_order
from integration import BUYER
from refresh_official import NULLS
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest
from tender_notice_order_audit import _bounds


_FIELDS = ("buyer", "award_reference", "bid_reference", "award_date", "closing_date")
_COVERAGE = ("source_rows", "decoded_rows", "legacy_rows", "unusable_award_rows",
             "unlinked_rows", "incomplete_rows", "indeterminate_rows", "comparable_rows",
             "bound_awards", "ambiguous_awards", "assessed_awards", "unassessed_awards")


def _observe_interval(index, ref, bounds):
    # Intersections can veto an assessment, never supply or narrow its evidence.
    if ref and bounds is not None:
        low, high = index.get(ref, bounds)
        index[ref] = max(low, bounds[0]), min(high, bounds[1])


def _conflicted(index):
    return {ref for ref, (low, high) in index.items() if low > high}


def audit_award_tender_chronology(events, editions):
    """Audit same-row pairs, separately checking consistency per award and per bid.

    Bound awards include every canonical decoded award ID, even with no bid.
    Row counts include edition aliases; each assessed award counts at most once.
    Multiple awards for one bid are allowed. A blank link gives no evidence;
    a malformed nonplaceholder link is not silently discarded in favor of another.
    """
    manifest = _manifest(editions)
    coverage = dict.fromkeys(_COVERAGE, 0)
    anchors, counts = set(), Counter()
    digest_rows = defaultdict(dict)
    bids_by_award = defaultdict(set)
    invalid_links, comparable = set(), set()
    award_dates, bid_closings = {}, {}
    early_rows = defaultdict(list)

    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid staged observation.")
        release, digest = key = _edition_key(event.get("source_release"), event.get("source_sha256"))
        number = event.get("source_record_number")
        if key not in manifest or not (isinstance(number, str) and re.fullmatch(r"[1-9][0-9]*", number)):
            raise ValueError("Observation has no matching edition or valid logical source row.")
        anchor = key, number
        if anchor in anchors:
            raise ValueError("Duplicate edition-specific source row.")
        anchors.add(anchor)
        _, origin, stamp, national = manifest[key]
        if national is not None and (len(number), number) > (len(str(national)), str(national)):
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
            raise ValueError("Missing or invalid award/tender chronology source cells.")
        buyer, raw_award, raw_bid, raw_date, raw_close = cells
        if buyer.strip().upper() != BUYER:
            raise ValueError("Observation buyer does not match the staged buyer.")
        if digest_rows[digest].setdefault(number, cells) != cells:
            raise ValueError("Same source digest and logical row have inconsistent decoded cells.")

        award, bid = _award(raw_award), _award(raw_bid)
        for kind, ref in (("award", award), ("tender", bid)):
            if ids.get(kind) != (f"philgeps:{kind}:{ref}" if ref else None):
                raise ValueError("Case identifier does not match its source cell.")
        awarded, closing = _bounds(raw_date), _bounds(raw_close)
        _observe_interval(bid_closings, bid, closing)
        _observe_interval(award_dates, award, awarded)
        if not award:
            coverage["unusable_award_rows"] += 1
            continue
        candidates = bids_by_award[award]
        if not bid:
            # Same invalid-link rule as the refresh writer, including literal zero.
            if raw_bid.strip().casefold() not in NULLS and raw_bid.strip() != "0":
                invalid_links.add(award)
            coverage["unlinked_rows"] += 1
            continue
        candidates.add(bid)
        if awarded is None or closing is None:
            coverage["incomplete_rows"] += 1
        elif awarded[1] < closing[0] or closing[1] < awarded[0]:
            coverage["comparable_rows"] += 1
            comparable.add(award)
            if awarded[1] < closing[0]:
                early_rows[award].append({
                    "source_release": release, "source_sha256": digest, "source_record_number": number,
                    "observed_at": stamp, "raw_award_reference": raw_award, "raw_bid_reference": raw_bid,
                    "raw_award_date": raw_date, "raw_closing_date": raw_close,
                })
        else:
            coverage["indeterminate_rows"] += 1

    for key, (expected, origin, _, _) in manifest.items():
        if counts[key] != expected:
            raise ValueError("Staged observation counts do not match the edition manifest.")
        if origin == _DECODED and len(digest_rows[key[1]]) != expected:
            raise ValueError("Release aliases for a source digest have inconsistent row coverage.")

    conflicting_bids = _conflicted(bid_closings)
    ambiguous = invalid_links | _conflicted(award_dates)
    ambiguous.update(award for award, bids in bids_by_award.items()
                     if len(bids) > 1 or not bids.isdisjoint(conflicting_bids))
    assessed = comparable - ambiguous
    coverage.update(bound_awards=len(bids_by_award), assessed_awards=len(assessed),
                    ambiguous_awards=len(ambiguous),
                    unassessed_awards=len(bids_by_award) - len(assessed) - len(ambiguous))
    leads = []
    for award in sorted(assessed.intersection(early_rows), key=lambda ref: (len(ref), ref)):
        bid, = bids_by_award[award]
        leads.append({"case_id": f"philgeps:award:{award}", "award_reference": award,
                      "tender_case_id": f"philgeps:tender:{bid}", "bid_reference": bid,
                      "status": "recorded_award_before_closing",
                      "observations": sorted(early_rows[award], key=_citation_order)})
    return {"schema_version": 1, "status": "assessed" if assessed else "unavailable",
            "coverage": coverage, "leads": leads}
