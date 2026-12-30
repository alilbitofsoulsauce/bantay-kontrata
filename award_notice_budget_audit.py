"""Find a recorded award amount numerically above its linked notice-level ABC.

Only joint decoded cells are evidence. These are distinct monetary roles, not a
verified like-for-like lot comparison, a payment, or a legal or audit conclusion.
"""
from collections import Counter, defaultdict
from itertools import zip_longest
import re

from award_contract_period_audit import _award, _citation_order
from integration import BUYER
from refresh_official import NULLS
from source_amount_syntax_audit import _ORDINARY
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest


_FIELDS = ("buyer", "award_reference", "bid_reference", "contract_amount_php", "approved_budget_php")
_COVERAGE = ("source_rows", "decoded_rows", "legacy_rows", "unusable_award_rows",
             "unlinked_rows", "incomplete_rows", "comparable_rows",
             "bound_awards", "ambiguous_awards", "assessed_awards", "unassessed_awards")


def _centavos(raw):
    """Positive, ordinary source amounts only; no float, quantization, or rounding."""
    text = raw.strip(" \t")
    if not _ORDINARY.fullmatch(text):
        return None
    whole, _, fraction = text.removeprefix("\u20b1").lstrip(" \t").replace(",", "").partition(".")
    return (whole + fraction.ljust(2, "0")).lstrip("0") or None


def _difference(larger, smaller):
    """Subtract canonical unsigned digit strings without a precision/digit ceiling."""
    out = bytearray()
    borrow = 0
    for a, b in zip_longest(reversed(larger), reversed(smaller), fillvalue="0"):
        digit = ord(a) - ord(b) - borrow
        borrow = int(digit < 0)
        out.append(ord("0") + digit + 10 * borrow)
    out.reverse()
    return out.decode("ascii").lstrip("0") or "0"


def _observe(index, ambiguous, ref, raw, cents):
    # Other rows can veto a comparison, never fill a missing cell or create a pair.
    if not ref:
        return
    if cents is None:
        if raw.strip().casefold() not in NULLS:
            ambiguous.add(ref)
    elif index.setdefault(ref, cents) != cents:
        ambiguous.add(ref)


def audit_award_notice_budget(events, editions):
    """Compare the individual Contract Amount and notice ABC on one decoded row.

    Check consistency of all bound amounts by award, all bound budgets by bid,
    and the recorded award-to-bid link. Non-placeholder unsupported values
    (including zero) withhold assessment of that role. Each award counts once;
    an edition alias may add citations but not an independent award or source.
    """
    manifest = _manifest(editions)
    coverage = dict.fromkeys(_COVERAGE, 0)
    counts, anchors = Counter(), set()
    digest_rows = defaultdict(dict)
    bids_by_award = defaultdict(set)
    amounts, budgets = {}, {}
    ambiguous_awards, ambiguous_bids, comparable = set(), set(), set()
    above = defaultdict(list)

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
            raise ValueError("Missing or invalid award/notice budget source cells.")
        buyer, raw_award, raw_bid, raw_amount, raw_budget = cells
        if buyer.strip().upper() != BUYER:
            raise ValueError("Observation buyer does not match the staged buyer.")
        if digest_rows[digest].setdefault(number, cells) != cells:
            raise ValueError("Same source digest and logical row have inconsistent decoded cells.")
        award, bid = _award(raw_award), _award(raw_bid)
        for kind, ref in (("award", award), ("tender", bid)):
            if ids.get(kind) != (f"philgeps:{kind}:{ref}" if ref else None):
                raise ValueError("Case identifier does not match its source cell.")

        amount, budget = _centavos(raw_amount), _centavos(raw_budget)
        _observe(amounts, ambiguous_awards, award, raw_amount, amount)
        _observe(budgets, ambiguous_bids, bid, raw_budget, budget)
        if not award:
            coverage["unusable_award_rows"] += 1
            continue
        links = bids_by_award[award]
        if not bid:
            if raw_bid.strip().casefold() not in NULLS and raw_bid.strip() != "0":
                ambiguous_awards.add(award)
            coverage["unlinked_rows"] += 1
            continue
        links.add(bid)
        if amount is None or budget is None:
            coverage["incomplete_rows"] += 1
            continue
        coverage["comparable_rows"] += 1
        comparable.add(award)
        if (len(amount), amount) > (len(budget), budget):
            above[award].append({
                "source_release": release, "source_sha256": digest, "source_record_number": number,
                "observed_at": stamp, "raw_award_reference": raw_award, "raw_bid_reference": raw_bid,
                "raw_contract_amount": raw_amount, "raw_approved_budget": raw_budget,
            })

    for key, (expected, origin, _, _) in manifest.items():
        if counts[key] != expected:
            raise ValueError("Staged observation counts do not match the edition manifest.")
        if origin == _DECODED and len(digest_rows[key[1]]) != expected:
            raise ValueError("Release aliases for a source digest have inconsistent row coverage.")

    ambiguous_awards.update(award for award, bids in bids_by_award.items()
                            if len(bids) > 1 or not bids.isdisjoint(ambiguous_bids))
    assessed = comparable - ambiguous_awards
    coverage.update(bound_awards=len(bids_by_award), assessed_awards=len(assessed),
                    ambiguous_awards=len(ambiguous_awards),
                    unassessed_awards=len(bids_by_award) - len(assessed) - len(ambiguous_awards))
    leads = []
    for award in sorted(assessed.intersection(above), key=lambda ref: (len(ref), ref)):
        bid, = bids_by_award[award]
        amount, budget = amounts[award], budgets[bid]
        leads.append({"case_id": f"philgeps:award:{award}", "award_reference": award,
                      "tender_case_id": f"philgeps:tender:{bid}", "bid_reference": bid,
                      "status": "recorded_award_above_notice_budget",
                      "contract_amount_centavos": amount, "approved_budget_centavos": budget,
                      "difference_centavos": _difference(amount, budget),
                      "observations": sorted(above[award], key=_citation_order)})
    return {"schema_version": 1, "status": "assessed" if assessed else "unavailable",
            "coverage": coverage, "leads": leads}
