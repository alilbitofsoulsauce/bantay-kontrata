"""Check the order of published and closing cells on a single decoded tender row.

This source-only diagnostic does not decide which notice or deadline governed.
Day, minute and second precision are retained; no cell is filled from another row.
"""
from collections import Counter, defaultdict
import re

from award_contract_period_audit import _citation_order
from integration import BUYER
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest, _recorded_interval


_FIELDS = ("buyer", "bid_reference", "published_date", "closing_date")
_COVERAGE = ("source_rows", "decoded_rows", "legacy_rows", "unusable_bid_rows",
             "incomplete_rows", "indeterminate_rows", "comparable_rows",
             "bound_tenders", "ambiguous_tenders", "assessed_tenders", "unassessed_tenders")


def _bounds(raw):
    """Inclusive local (ISO day, second-of-day) bounds; a date alone spans its day."""
    _, day, clock = _recorded_interval(raw)
    if day is None:
        return None
    first, last = (0, 86399) if clock is None else clock
    return (day, first), (day, last)


def audit_tender_notice_order(events, editions):
    """Return unique tenders with same-row, strictly earlier recorded closing.

    Per-row counts include aliases. A comparable row has two usable, disjoint
    intervals. Case-level assessment additionally requires consistency of each
    field across all usable cells for that ID, including partial rows. Intersections
    only veto assessment; they never narrow a pair for a positive finding.
    """
    manifest = _manifest(editions)
    coverage = dict.fromkeys(_COVERAGE, 0)
    anchors = set()
    counts = Counter()
    decoded_rows = defaultdict(dict)
    intersections = {}
    bound = set()
    ambiguous = set()
    comparable = set()
    reversed_rows = defaultdict(list)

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
        if national is not None:
            upper = str(national)
            if (len(number), number) > (len(upper), upper):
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
            raise ValueError("Missing or invalid tender chronology source cells.")
        buyer, raw_bid, raw_pub, raw_close = cells
        if buyer.strip().upper() != BUYER:
            raise ValueError("Observation buyer does not match the staged buyer.")
        if decoded_rows[digest].setdefault(number, cells) != cells:
            raise ValueError("Same source digest and logical row have inconsistent decoded cells.")
        bid = raw_bid.strip()
        bid = bid.lstrip("0") if bid.isascii() and bid.isdecimal() else ""
        if ids.get("tender") != (f"philgeps:tender:{bid}" if bid else None):
            raise ValueError("Tender case identifier does not match its source cell.")
        if not bid:
            coverage["unusable_bid_rows"] += 1
            continue

        bound.add(bid)
        publication, closing = _bounds(raw_pub), _bounds(raw_close)
        for field, bounds in (("published_date", publication), ("closing_date", closing)):
            if bounds is not None:
                group = bid, field
                low, high = intersections.get(group, bounds)
                low, high = max(low, bounds[0]), min(high, bounds[1])
                intersections[group] = low, high
                if low > high:
                    ambiguous.add(bid)

        if publication is None or closing is None:
            coverage["incomplete_rows"] += 1
        elif closing[1] < publication[0] or publication[1] < closing[0]:
            coverage["comparable_rows"] += 1
            comparable.add(bid)
            if closing[1] < publication[0]:
                reversed_rows[bid].append({
                    "source_release": release, "source_sha256": digest, "source_record_number": number,
                    "observed_at": stamp, "raw_published_date": raw_pub, "raw_closing_date": raw_close,
                })
        else:
            coverage["indeterminate_rows"] += 1

    for key, (expected, origin, _, _) in manifest.items():
        if counts[key] != expected:
            raise ValueError("Staged observation counts do not match the edition manifest.")
        if origin == _DECODED and len(decoded_rows[key[1]]) != expected:
            raise ValueError("Release aliases for a source digest have inconsistent row coverage.")

    assessed = comparable - ambiguous
    coverage["bound_tenders"] = len(bound)
    coverage["unassessed_tenders"] = len(bound) - len(ambiguous) - len(assessed)
    coverage["ambiguous_tenders"] = len(ambiguous)
    coverage["assessed_tenders"] = len(assessed)
    leads = [{"case_id": f"philgeps:tender:{bid}", "bid_reference": bid,
              "status": "recorded_closing_before_publication",
              "observations": sorted(reversed_rows[bid], key=_citation_order)}
             for bid in sorted(assessed.intersection(reversed_rows), key=lambda ref: (len(ref), ref))]
    return {"schema_version": 1, "status": "assessed" if assessed else "unavailable",
            "coverage": coverage, "leads": leads}
