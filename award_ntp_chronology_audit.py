"""Compare recorded Award Date and Notice to Proceed Date on one decoded award row.

This is a source chronology check, not a determination that a notice was signed,
issued or received, that work began, or that the governing documents conflict.
"""
from collections import Counter, defaultdict
import re

from award_contract_period_audit import _award, _citation_order
from integration import BUYER
from refresh_official import NULLS
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest, _recorded_interval


_FIELDS = ("buyer", "award_reference", "bid_reference", "award_date", "notice_to_proceed_date")
_COVERAGE = ("source_rows", "decoded_rows", "legacy_rows", "unusable_award_rows",
             "incomplete_date_rows", "complete_date_rows", "bound_awards", "ambiguous_awards",
             "assessed_awards", "unassessed_awards")
_INVALID = object()


def _order(number):
    return len(number), number


def _day(raw):
    """Missing is not a vote. An explicit unsupported date vetoes comparison."""
    if raw.strip().casefold() in NULLS:
        return None
    _, iso_day, _ = _recorded_interval(raw)
    return iso_day if iso_day is not None else _INVALID


def _bound_rows(events, editions, coverage):
    manifest = _manifest(editions)
    counts, anchors = Counter(), set()
    digest_rows = defaultdict(dict)
    national_counts = {}
    for (_, digest), (_, origin, _, national) in manifest.items():
        if (origin == _DECODED and national is not None
                and national_counts.setdefault(digest, national) != national):
            raise ValueError("Decoded aliases disagree on the file's national record count.")

    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid staged observation.")
        release, digest = key = _edition_key(event.get("source_release"), event.get("source_sha256"))
        number = event.get("source_record_number")
        if key not in manifest or not (isinstance(number, str) and re.fullmatch(r"[1-9][0-9]*", number)):
            raise ValueError("Observation has no matching edition or valid logical source row.")
        if (key, number) in anchors:
            raise ValueError("Duplicate edition-specific source row.")
        anchors.add((key, number))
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
        cells = tuple(values.get(k) for k in _FIELDS)
        if not all(isinstance(cell, str) for cell in cells):
            raise ValueError("Missing or invalid award chronology source cells.")
        buyer, raw_award, raw_bid, award_date, ntp_date = cells
        if buyer.strip().upper() != BUYER:
            raise ValueError("Observation buyer does not match the staged buyer.")
        if digest_rows[digest].setdefault(number, cells) != cells:
            raise ValueError("Same source digest and logical row have inconsistent decoded cells.")
        award = _award(raw_award)
        for kind, ref in (("award", award), ("tender", _award(raw_bid))):
            if ids.get(kind) != (f"philgeps:{kind}:{ref}" if ref else None):
                raise ValueError("Case identifier does not match its source cell.")
        if not award:
            coverage["unusable_award_rows"] += 1
            continue
        yield award, raw_award, award_date, ntp_date, release, digest, number, stamp

    for key, (expected, origin, _, _) in manifest.items():
        if counts[key] != expected:
            raise ValueError("Staged observation counts do not match the edition manifest.")
        if origin == _DECODED and len(digest_rows[key[1]]) != expected:
            raise ValueError("Release aliases for a source digest have inconsistent row coverage.")


def audit_award_ntp_chronology(events, editions):
    """Compare local calendar days, never clocks, projected awards or different rows.

    Track each role across complete and partial rows only to *veto* conflicts,
    never to fill a gap. Only complete pairs on individual decoded rows are
    assessed. Row counts and citations retain aliases; distinct award counts
    do not. A malformed explicit date or a competing day withholds that award.
    """
    coverage = dict.fromkeys(_COVERAGE, 0)
    days = defaultdict(lambda: [None, None])
    ambiguous, paired = set(), set()
    citations = defaultdict(list)
    for award, raw_ref, raw_award, raw_ntp, release, digest, number, stamp in _bound_rows(events, editions, coverage):
        a, n = _day(raw_award), _day(raw_ntp)
        complete = isinstance(a, str) and isinstance(n, str)
        coverage["complete_date_rows" if complete else "incomplete_date_rows"] += 1
        observed = days[award]  # Bind even if both dates are absent or malformed.
        if award in ambiguous:
            continue
        for i, value in enumerate((a, n)):
            if value is None:
                continue
            if value is _INVALID or (observed[i] is not None and value != observed[i]):
                ambiguous.add(award)
                citations.pop(award, None)
                break
            observed[i] = value
        else:
            if complete:
                paired.add(award)
                if n < a:
                    citations[award].append({
                        "source_release": release, "source_sha256": digest, "source_record_number": number,
                        "observed_at": stamp, "raw_award_reference": raw_ref,
                        "raw_award_date": raw_award, "raw_notice_to_proceed_date": raw_ntp,
                    })

    assessed = paired - ambiguous
    coverage["bound_awards"] = len(days)
    coverage["ambiguous_awards"] = len(ambiguous)
    coverage["assessed_awards"] = len(assessed)
    coverage["unassessed_awards"] = len(days) - len(ambiguous) - len(assessed)
    leads = [{
        "case_id": f"philgeps:award:{award}", "award_reference": award,
        "status": "recorded_ntp_before_award", "award_date": days[award][0],
        "notice_to_proceed_date": days[award][1], "observations": sorted(citations[award], key=_citation_order),
    } for award in sorted(citations, key=_order)]
    return {"schema_version": 1, "status": "assessed" if assessed else "unavailable",
            "coverage": coverage, "leads": leads}
