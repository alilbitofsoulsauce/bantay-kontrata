"""Compare two literal procurement-mode labels in one narrow, recorded notice context.

This is a source-text comparison, not a classification of legally applicable
rules or a determination of the method actually used. Neither edition wins.
"""
from collections import Counter, defaultdict
import re
import unicodedata

from award_contract_period_audit import _award, _citation_order
from integration import BUYER
from refresh_official import COLUMNS, OPTIONAL_COLUMNS
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest


_MODES = frozenset(("Public Bidding", "Direct Contracting"))
_FIXED = {
    "applicable_procurement_rules": "Implementing Rules and Regulations",
    "funding_source": "Government of the Philippines (GOP)",
    "funding_instrument": "Budget for the Contract Approved by the Sanggunian",
}
_REQUIRED = ("notice_title", "classification")
_OPTIONAL = ("solicitation_number", "business_category", "procurement_category")
_EVIDENCE = ("bid_reference", "procurement_mode", *_FIXED, *_REQUIRED, *_OPTIONAL)
_CELLS = ("buyer", "award_reference", *_EVIDENCE)
_MISSING = {"na", "none", "null", "nil", "notapplicable", "notavailable", "notrecorded",
            "notprovided", "notstated", "unspecified", "pending", "unknown", "tba", "tbd",
            "tobedetermined", "tofollow"}
_COUNTS = ("source_rows", "decoded_rows", "legacy_rows", "unusable_tender_rows",
           "bound_tenders", "assessed_tenders", "ambiguous_tenders", "unassessed_tenders")


def _number_order(value):
    return len(value), value


def _context_text(value):
    # Use a key only to reject missing/placeholder text. Equality always uses
    # literal source strings: no normalization, inference, or invented scope.
    key = "".join(c for c in value.casefold() if c.isalnum())
    return bool(key and key not in _MISSING and "\ufffd" not in value and not any(
        unicodedata.category(c).startswith("C") for c in value))


def _bound_rows(events, editions, coverage):
    editions = list(editions)
    manifest = _manifest(editions)
    unavailable, declared = {}, {}
    allowed = {COLUMNS[source] for source in OPTIONAL_COLUMNS}
    for entry in editions:
        key = entry["release"], entry["source_sha256"]
        if manifest[key][1] != _DECODED or "unavailable_optional_fields" not in entry:
            continue
        missing = entry["unavailable_optional_fields"]
        if (not isinstance(missing, list) or any(not isinstance(k, str) or k not in allowed for k in missing)
                or len(set(missing)) != len(missing)):
            raise ValueError("Invalid optional-column availability metadata.")
        unavailable[key] = absent = frozenset(missing)
        if declared.setdefault(key[1], absent) != absent:
            raise ValueError("Decoded release aliases disagree on optional source columns.")
    counts, anchors, sizes, content = Counter(), set(), {}, defaultdict(dict)
    for (_, digest), (_, origin, _, national) in manifest.items():
        if (origin == _DECODED and national is not None
                and sizes.setdefault(digest, national) != national):
            raise ValueError("Decoded release aliases disagree on the national row count.")

    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid staged evidence.")
        release, digest = key = _edition_key(event.get("source_release"), event.get("source_sha256"))
        n = event.get("source_record_number")
        if key not in manifest or not isinstance(n, str) or not re.fullmatch(r"[1-9][0-9]*", n):
            raise ValueError("Unbound or invalid staged source locator.")
        _, origin, stamp, national = manifest[key]
        if ((key, n) in anchors or (national is not None and _number_order(n) > _number_order(str(national)))
                or event.get("value_origin") != origin or "observed_at" not in event or event["observed_at"] != stamp):
            raise ValueError("Inconsistent edition-specific source identity.")
        anchors.add((key, n))
        counts[key] += 1
        coverage["source_rows"] += 1
        if origin == _LEGACY:
            coverage["legacy_rows"] += 1
            continue
        coverage["decoded_rows"] += 1
        v = event.get("values")
        if not isinstance(v, dict) or not all(isinstance(v.get(k), str) for k in _CELLS):
            raise ValueError("Missing or invalid decoded notice context cells.")
        absent = unavailable.get(key)
        if absent is not None and any(v[k] != "" for k in absent if k in _CELLS):
            raise ValueError("Nonempty source cell for an absent header.")
        # Omitted optional headers produce projected empty strings, not raw
        # empty source cells. Never quote them (or undocumented availability).
        headers_known = absent is not None and absent.isdisjoint(_EVIDENCE)
        if v["buyer"].strip().upper() != BUYER:
            raise ValueError("Buyer is outside staged scope.")
        cells = tuple(v[k] for k in _CELLS)
        if content[digest].setdefault(n, cells) != cells:
            raise ValueError("Inconsistent decoded cells for an identical source row.")
        bid, award = _award(v["bid_reference"]), _award(v["award_reference"])
        expected = {k: f"philgeps:{k}:{i}" for k, i in (("tender", bid), ("award", award)) if i}
        if event.get("case_ids") != expected:
            raise ValueError("Typed reference does not match the decoded cells.")
        if not bid:
            coverage["unusable_tender_rows"] += 1
            continue
        yield bid, digest, release, n, stamp, v, headers_known

    for key, (count, origin, _, _) in manifest.items():
        if counts[key] != count or (origin == _DECODED and len(content[key[1]]) != count):
            raise ValueError("Staged row coverage disagrees with the edition manifest.")


def audit_tender_procurement_modes(events, editions):
    """Partition bound tenders; only complete rows in two distinct files can qualify.

    An unsupported or incomplete row anywhere on a tender vetoes assessment.
    Contradictions on otherwise eligible rows (inside one file, or in their
    notice scope) are reported as ambiguous, even if another row is missing.
    Aliases retain each citation without creating another independent file.
    """
    c = dict.fromkeys(_COUNTS, 0)
    files, citations = defaultdict(dict), defaultdict(list)
    scope, ambiguous, incomplete = {}, set(), set()
    for bid, digest, release, n, stamp, v, headers_known in _bound_rows(events, editions, c):
        by_file = files[bid]
        mode = v["procurement_mode"]
        if (not headers_known or mode not in _MODES or any(v[k] != val for k, val in _FIXED.items())
                or not all(_context_text(v[k]) for k in _REQUIRED)
                or not all(v[k] == "" or _context_text(v[k]) for k in _OPTIONAL)):
            incomplete.add(bid)
            citations.pop(bid, None)
            continue
        context = tuple(v[k] for k in (*_REQUIRED, *_OPTIONAL))
        if scope.setdefault(bid, context) != context or by_file.setdefault(digest, mode) != mode:
            ambiguous.add(bid)
            citations.pop(bid, None)
        if bid not in ambiguous and bid not in incomplete:
            citations[bid].append({
                "source_release": release, "source_sha256": digest, "source_record_number": n,
                "observed_at": stamp, **{"raw_" + k: v[k] for k in _EVIDENCE},
            })

    leads = []
    for bid in sorted(files, key=_number_order):
        modes = files[bid]
        if bid in ambiguous or bid in incomplete or len(modes) < 2:
            continue
        c["assessed_tenders"] += 1
        labels = sorted(set(modes.values()))
        if len(labels) == 2:
            leads.append({
                "case_id": f"philgeps:tender:{bid}", "field": "procurement_mode",
                "status": "recorded_procurement_mode_label_disagreement", "labels": labels,
                "observations": sorted(citations[bid], key=_citation_order),
            })
    c["bound_tenders"] = len(files)
    c["ambiguous_tenders"] = len(ambiguous)
    c["unassessed_tenders"] = len(files) - len(ambiguous) - c["assessed_tenders"]
    return {"schema_version": 1, "status": "assessed" if c["assessed_tenders"] else "unavailable",
            "coverage": c, "leads": leads}
