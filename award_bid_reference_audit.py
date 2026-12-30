"""Compare the bid references recorded for the same award in distinct source files.

Only exact decoded award/bid cell pairs from the scoped buyer are evidence.
Different references are leads, not a choice of the applicable notice. The
optional staged withholding declaration is separate from the source evidence.
"""
from collections import Counter, defaultdict
import re

from award_contract_period_audit import _award, _citation_order
from integration import BUYER
from refresh_official import NULLS
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest


_COVERAGE = ("source_rows", "decoded_rows", "legacy_rows", "unusable_award_rows",
             "missing_bid_rows", "invalid_bid_rows", "usable_link_rows", "bound_awards",
             "invalid_bid_awards", "within_digest_conflict_awards", "ambiguous_awards",
             "assessed_awards", "unassessed_awards")
_AWARD_ID = re.compile(r"philgeps:award:[1-9][0-9]*")
_TENDER_ID = re.compile(r"philgeps:tender:[1-9][0-9]*")


def _withholding_receipts(sidecar):
    """Index only versioned, uniquely declared candidate sets; unverified is not a negative."""
    if (not isinstance(sidecar, dict) or type(sidecar.get("schema_version")) is not int
            or sidecar["schema_version"] != 1 or not isinstance(sidecar.get("withheld_award_links"), list)):
        return {}
    receipts = {}
    for entry in sidecar["withheld_award_links"]:
        if not isinstance(entry, dict):
            return {}
        award_id = entry.get("award_case_id")
        if not isinstance(award_id, str) or not _AWARD_ID.fullmatch(award_id):
            # A malformed key cannot be reliably excluded as a second declaration.
            return {}
        links = entry.get("candidate_tender_case_ids")
        if (award_id in receipts or entry.get("status") != "unresolved_disagreement"
                or not isinstance(links, list) or len(links) < 2
                or not all(isinstance(link, str) and _TENDER_ID.fullmatch(link) for link in links)):
            receipts[award_id] = None
            continue
        unique = frozenset(links)
        receipts[award_id] = unique if len(unique) == len(links) else None
    return receipts


def _ref_order(ref):
    return len(ref), ref


def audit_award_bid_references(events, editions, scoring_exclusions=None):
    """Count each bound award once; aliases preserve citations, not independent evidence.

    A malformed non-placeholder bid cell or two distinct bids in a single file
    withholds the whole award. Otherwise at least two distinct decoded file
    digests must each record a usable link. Missing cells never corroborate or
    contradict a link, and an import timestamp never establishes priority.
    """
    manifest = _manifest(editions)
    coverage = dict.fromkeys(_COVERAGE, 0)
    counts, anchors = Counter(), set()
    digest_rows, national_counts = defaultdict(dict), {}
    by_award = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    invalid = set()
    for key, (_, origin, _, national) in manifest.items():
        if origin == _DECODED and national is not None and national_counts.setdefault(key[1], national) != national:
            raise ValueError("Decoded aliases of a file digest disagree on its national row count.")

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
        if national is not None and _ref_order(number) > _ref_order(str(national)):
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
        cells = tuple(values.get(field) for field in ("buyer", "award_reference", "bid_reference"))
        if not all(isinstance(cell, str) for cell in cells):
            raise ValueError("Missing or invalid award/bid reference source cells.")
        buyer, raw_award, raw_bid = cells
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
        digests = by_award[award]
        if not bid:
            if raw_bid.strip().casefold() in NULLS or raw_bid.strip() == "0":
                coverage["missing_bid_rows"] += 1
            else:
                coverage["invalid_bid_rows"] += 1
                invalid.add(award)
            continue
        coverage["usable_link_rows"] += 1
        digests[digest][bid].append({
            "source_release": release, "source_sha256": digest, "source_record_number": number,
            "observed_at": stamp, "raw_award_reference": raw_award, "raw_bid_reference": raw_bid,
        })

    for key, (expected, origin, _, _) in manifest.items():
        if counts[key] != expected:
            raise ValueError("Staged observation counts do not match the edition manifest.")
        if origin == _DECODED and len(digest_rows[key[1]]) != expected:
            raise ValueError("Release aliases for a source digest have inconsistent row coverage.")

    receipts = _withholding_receipts(scoring_exclusions)
    coverage.update(bound_awards=len(by_award), invalid_bid_awards=len(invalid))
    leads = []
    for award in sorted(by_award, key=_ref_order):
        digests = by_award[award]
        within = any(len(bids) > 1 for bids in digests.values())
        if within:
            coverage["within_digest_conflict_awards"] += 1
        if within or award in invalid:
            coverage["ambiguous_awards"] += 1
            continue
        if len(digests) < 2:
            coverage["unassessed_awards"] += 1
            continue
        coverage["assessed_awards"] += 1
        if len({next(iter(bids)) for bids in digests.values()}) < 2:
            continue
        rows_by_bid = defaultdict(list)
        for bids in digests.values():
            (bid, rows), = bids.items()
            rows_by_bid[bid].extend(rows)
        award_id = f"philgeps:award:{award}"
        candidates = [{"bid_reference": bid, "tender_case_id": f"philgeps:tender:{bid}",
                       "observations": sorted(rows_by_bid[bid], key=_citation_order)}
                      for bid in sorted(rows_by_bid, key=_ref_order)]
        matches = receipts.get(award_id) == frozenset(item["tender_case_id"] for item in candidates)
        leads.append({"case_id": award_id, "award_reference": award,
                      "status": "conflicting_recorded_bid_references", "candidates": candidates,
                      "withholding_receipt": "matched" if matches else "not_verified"})
    return {"schema_version": 1, "status": "assessed" if coverage["assessed_awards"] else "unavailable",
            "coverage": coverage, "leads": leads}
