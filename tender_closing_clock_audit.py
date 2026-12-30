"""Compare recorded PhilGEPS closing clocks across staged source editions, not scoring rows.

The diagnostic compares decoded clock text, not publication times, signed deadlines,
or amendments. It never selects a prevailing value or orders editions by import time.
"""
from collections import Counter, defaultdict
from datetime import date, datetime
import re


_DECODED = "decoded_source_cells"
_LEGACY = "legacy_csv_projection"
_DAY = r"([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})"
_CLOCK = re.compile(
    _DAY + r"(?:[ \t]+([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?(?:[ \t]+(AM|PM))?)?",
    re.ASCII | re.IGNORECASE,
)


def _recorded_interval(raw):
    """Use local clock fields as written; a minute does not assert zero seconds."""
    match = _CLOCK.fullmatch(raw.strip(" \t"))
    if not match:
        return "unusable_clock_rows", None, None
    day, month, year, hour, minute, second, meridiem = match.groups()
    try:
        iso_day = date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return "unusable_clock_rows", None, None
    if hour is None:
        return "date_only_rows", iso_day, None
    h, m, s = int(hour), int(minute), int(second or 0)
    if m > 59 or s > 59 or (not meridiem and h > 23) or (meridiem and not 1 <= h <= 12):
        return "unusable_clock_rows", None, None
    if meridiem:
        h = h % 12 + (12 if meridiem.upper() == "PM" else 0)
    start = h * 3600 + m * 60 + s
    return "explicit_clock_rows", iso_day, (start, start if second is not None else start + 59)


def _edition_key(release, digest):
    if not (isinstance(release, str) and re.fullmatch(r"20[0-9]{2}Q[1-4]", release)
            and isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest)):
        raise ValueError("Invalid release label or source digest.")
    return release, digest


def _manifest(editions):
    indexed = {}
    for entry in editions:
        if not isinstance(entry, dict) or not isinstance(entry.get("count"), dict):
            raise ValueError("Invalid edition manifest entry.")
        key = _edition_key(entry.get("release"), entry.get("source_sha256"))
        count = entry["count"].get("tagum_line_item_rows")
        national = entry["count"].get("national_records")
        origin = entry.get("value_origin", _LEGACY)
        observed_at = entry.get("observed_at")
        if key in indexed or type(count) is not int or count < 0 or origin not in (_DECODED, _LEGACY):
            raise ValueError("Duplicate or invalid edition manifest entry.")
        if "national_records" in entry["count"] and (type(national) is not int or national < count):
            raise ValueError("Invalid total source-record count in edition manifest.")
        if observed_at is not None and not isinstance(observed_at, str):
            raise ValueError("Invalid import timestamp in edition manifest.")
        if origin == _DECODED and observed_at is not None:
            # Preserve the import timestamp as recorded. Never use it to order clocks.
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                                r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])", observed_at):
                raise ValueError("Invalid import timestamp in edition manifest.")
            try:
                datetime.fromisoformat(observed_at)
            except ValueError:
                raise ValueError("Invalid import timestamp in edition manifest.") from None
        indexed[key] = count, origin, observed_at, national
    return indexed


def audit_closing_clocks(events, editions):
    """Return one review lead per bid/date with disjoint clocks in independent file digests.

    'assessed' only describes the reported comparable tender-days. Checks of manifest
    metadata and counts establish archive consistency, not source authenticity.
    """
    manifest = _manifest(editions)
    coverage = dict.fromkeys(("source_rows", "decoded_rows", "legacy_rows", "unusable_bid_rows",
                              "date_only_rows", "unusable_clock_rows", "explicit_clock_rows",
                              "ambiguous_digest_groups", "comparable_tender_days"), 0)
    counts = Counter()
    anchors = set()
    digest_rows = defaultdict(dict)
    groups = defaultdict(lambda: defaultdict(list))
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid staged observation.")
        release, digest = key = _edition_key(event.get("source_release"), event.get("source_sha256"))
        number = event.get("source_record_number")
        if key not in manifest or not (isinstance(number, str) and re.fullmatch(r"[1-9][0-9]*", number)):
            raise ValueError("Observation has no matching edition or valid logical source row.")
        locator = release, digest, number
        if locator in anchors:
            raise ValueError("Duplicate edition-specific source row.")
        anchors.add(locator)
        counts[key] += 1
        coverage["source_rows"] += 1
        _, origin, stamp, national = manifest[key]
        if national is not None:
            upper = str(national)
            if (len(number), number) > (len(upper), upper):
                raise ValueError("Source row exceeds the edition's total logical-record count.")
        if event.get("value_origin") != origin or event.get("observed_at") != stamp:
            raise ValueError("Observation provenance does not match its edition manifest.")
        if origin == _LEGACY:
            coverage["legacy_rows"] += 1
            continue
        coverage["decoded_rows"] += 1
        values, ids = event.get("values"), event.get("case_ids")
        if not isinstance(values, dict) or not isinstance(ids, dict):
            raise ValueError("Observation lacks source values or case identifiers.")
        raw_bid, raw_clock = values.get("bid_reference"), values.get("closing_date")
        if not isinstance(raw_bid, str) or not isinstance(raw_clock, str):
            raise ValueError("Invalid closing-clock source cells.")
        projection = raw_bid, raw_clock
        if digest_rows[digest].setdefault(number, projection) != projection:
            raise ValueError("Same source digest and logical row have inconsistent decoded cells.")
        bid = raw_bid.strip()
        bid = bid.lstrip("0") if bid.isascii() and bid.isdecimal() else ""
        case_id = f"philgeps:tender:{bid}" if bid else None
        if ids.get("tender") != case_id:
            raise ValueError("Tender case identifier does not match its source cell.")
        if not bid:
            coverage["unusable_bid_rows"] += 1
            continue
        state, day, interval = _recorded_interval(raw_clock)
        coverage[state] += 1
        if interval is not None:
            groups[(bid, day)][digest].append((interval, {
                "source_release": release, "source_sha256": digest,
                "source_record_number": number, "raw_value": raw_clock, "observed_at": stamp,
            }))

    for key, (expected, origin, _, _) in manifest.items():
        if counts[key] != expected:
            raise ValueError("Staged observation counts do not match the edition manifest.")
        if origin == _DECODED and len(digest_rows[key[1]]) != expected:
            raise ValueError("Release aliases for a source digest have inconsistent row coverage.")

    leads = []
    for (bid, day), by_digest in sorted(groups.items()):
        comparable = []
        for rows in by_digest.values():
            lo = max(interval[0] for interval, _ in rows)
            hi = min(interval[1] for interval, _ in rows)
            if lo > hi:
                coverage["ambiguous_digest_groups"] += 1
            else:
                comparable.append((lo, hi, rows))
        if len(comparable) < 2:
            continue
        coverage["comparable_tender_days"] += 1
        if max(lo for lo, _, _ in comparable) <= min(hi for _, hi, _ in comparable):
            continue
        obs = [anchor for _, _, rows in comparable for _, anchor in rows]
        obs.sort(key=lambda a: (a["source_release"], a["source_sha256"],
                                len(a["source_record_number"]), a["source_record_number"]))
        leads.append({"case_id": f"philgeps:tender:{bid}", "bid_reference": bid,
                      "closing_date": day, "status": "unresolved_clock_difference",
                      "observations": obs})
    return {"schema_version": 1,
            "status": "assessed" if coverage["comparable_tender_days"] else "unavailable",
            "coverage": coverage, "leads": leads}
