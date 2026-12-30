"""Audit contract periods exactly as recorded on individual staged PhilGEPS award rows.

A lead compares calendar days on one decoded row; it does not establish the
applicable contract terms, actual performance, a violation, or an amendment.
"""
from collections import Counter, defaultdict
import re

from integration import BUYER
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest, _recorded_interval


def _award(raw):
    text = raw.strip()
    return text.lstrip("0") if text.isascii() and text.isdecimal() else ""


def _citation_order(row):
    number = row["source_record_number"]
    return row["source_release"], row["source_sha256"], len(number), number


def audit_award_contract_periods(events, editions):
    """Check only same-row day pairs. Never fill a missing date from another row.

    Row coverage includes release aliases; award counts and leads do not. An
    award with a complete pair but conflicting decoded days (even from a
    partial row) is ambiguous. Import times do not resolve such conflicts.
    """
    manifest = _manifest(editions)
    coverage = dict.fromkeys(("source_rows", "decoded_rows", "legacy_rows", "unusable_award_rows",
                              "incomplete_period_rows", "complete_period_rows",
                              "ambiguous_awards", "assessed_awards"), 0)
    counts = Counter()
    anchors = set()
    digest_rows = defaultdict(dict)
    # Track consistency by award, but only compare bounds taken from the same row.
    starts = defaultdict(set)
    ends = defaultdict(set)
    paired = set()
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
        projection = tuple(values.get(field) for field in
                           ("buyer", "award_reference", "contract_effectivity_date", "contract_end_date"))
        if not all(isinstance(cell, str) for cell in projection):
            raise ValueError("Missing or invalid award-period source cells.")
        raw_buyer, raw_award, raw_start, raw_end = projection
        if raw_buyer.strip().upper() != BUYER:
            raise ValueError("Observation buyer does not match the staged buyer.")
        if digest_rows[digest].setdefault(number, projection) != projection:
            raise ValueError("Same source digest and logical row have inconsistent decoded cells.")
        award = _award(raw_award)
        if ids.get("award") != (f"philgeps:award:{award}" if award else None):
            raise ValueError("Award case identifier does not match its source cell.")
        if not award:
            coverage["unusable_award_rows"] += 1
            continue
        _, start, _ = _recorded_interval(raw_start)
        _, end, _ = _recorded_interval(raw_end)
        if start is not None:
            starts[award].add(start)
        if end is not None:
            ends[award].add(end)
        if start is None or end is None:
            coverage["incomplete_period_rows"] += 1
            continue
        paired.add(award)
        coverage["complete_period_rows"] += 1
        if end < start:
            reversed_rows[award].append({
                "source_release": release, "source_sha256": digest, "source_record_number": number,
                "observed_at": stamp, "raw_effectivity_date": raw_start, "raw_end_date": raw_end,
            })

    for key, (expected, origin, _, _) in manifest.items():
        if counts[key] != expected:
            raise ValueError("Staged observation counts do not match the edition manifest.")
        if origin == _DECODED and len(digest_rows[key[1]]) != expected:
            raise ValueError("Release aliases for a source digest have inconsistent row coverage.")

    leads = []
    for award in sorted(paired, key=lambda ref: (len(ref), ref)):
        if len(starts[award]) != 1 or len(ends[award]) != 1:
            coverage["ambiguous_awards"] += 1
            continue
        coverage["assessed_awards"] += 1
        if award in reversed_rows:
            leads.append({
                "case_id": f"philgeps:award:{award}", "award_reference": award,
                "status": "recorded_reversed_contract_period", "effectivity_date": next(iter(starts[award])),
                "end_date": next(iter(ends[award])), "observations": sorted(reversed_rows[award], key=_citation_order),
            })
    return {"schema_version": 1, "status": "assessed" if coverage["assessed_awards"] else "unavailable",
            "coverage": coverage, "leads": leads}
