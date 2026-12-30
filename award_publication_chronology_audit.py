"""Compare Published Date(Award) and Award Date as recorded on a single PhilGEPS award row.

A reversal is a source-checking lead, not evidence of when a notice first became
public, when the award was made, whether the record was corrected, or wrongdoing.
"""
from collections import Counter, defaultdict
import re

from award_contract_period_audit import _award, _citation_order
from award_ntp_chronology_audit import _COVERAGE, _INVALID, _day, _order
from integration import BUYER
from refresh_official import COLUMNS, OPTIONAL_COLUMNS, date_from_source
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest


_FIELDS = ("buyer", "award_reference", "bid_reference", "award_date", "award_published_date", "published_date")
_COUNTS = (*_COVERAGE, "header_unattested_award_rows", "header_unattested_awards")
_OPTIONAL = frozenset(COLUMNS[k] for k in OPTIONAL_COLUMNS)


def _editions(editions):
    editions = list(editions)
    manifest = _manifest(editions)
    sizes, missing_by_digest, width_by_digest = {}, {}, {}
    unattested = set()
    for entry in editions:
        key = entry["release"], entry["source_sha256"]
        _, origin, _, total = manifest[key]
        if origin != _DECODED:
            continue
        digest = key[1]
        if total is not None and sizes.setdefault(digest, total) != total:
            raise ValueError("Decoded aliases disagree on national record count.")
        # The importer records the original header width and absent optional
        # fields, but not the exact spellings of dropped extra headings. Both
        # Award date headings are mandatory and exact; an extra heading could
        # encode a second publication value. Require a fully mapped layout.
        absent = None
        if "unavailable_optional_fields" in entry:
            missing = entry["unavailable_optional_fields"]
            if (not isinstance(missing, list) or any(not isinstance(v, str) or v not in _OPTIONAL for v in missing)
                    or len(set(missing)) != len(missing)):
                raise ValueError("Invalid optional source-column metadata.")
            absent = frozenset(missing)
            if missing_by_digest.setdefault(digest, absent) != absent:
                raise ValueError("Decoded aliases disagree on absent source columns.")
        width = None
        if "raw_field_count" in entry:
            width = entry["raw_field_count"]
            if type(width) is not int or width <= 0:
                raise ValueError("Invalid original source-column count.")
            if width_by_digest.setdefault(digest, width) != width:
                raise ValueError("Decoded aliases disagree on original column count.")
        if (width is not None and
                width < (len(COLUMNS) - (len(_OPTIONAL) if absent is None else len(absent)))):
            raise ValueError("Original column count is smaller than required source headings.")
        if absent is None or width is None or width != len(COLUMNS) - len(absent):
            unattested.add(digest)

    # Compare partial declarations for consistency even if proof was missing
    # on every alias. Do not combine aliases to construct a header proof.
    for digest in width_by_digest.keys() & missing_by_digest.keys():
        if width_by_digest[digest] < len(COLUMNS) - len(missing_by_digest[digest]):
            raise ValueError("Conflicting original column count and absent-column declarations.")
    return manifest, unattested, missing_by_digest


def _bound_rows(events, editions, c):
    manifest, unattested, missing_by_digest = _editions(editions)
    counts, anchors = Counter(), set()
    multiplicity = Counter(d for (_, d), (_, origin, _, _) in manifest.items() if origin == _DECODED)
    alias_rows = {d: {} for d, n in multiplicity.items() if n > 1}
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid staged observation.")
        release, digest = key = _edition_key(event.get("source_release"), event.get("source_sha256"))
        n = event.get("source_record_number")
        if key not in manifest or not isinstance(n, str) or not re.fullmatch(r"[1-9][0-9]*", n):
            raise ValueError("Unbound or invalid source locator.")
        _, origin, stamp, total = manifest[key]
        if ((key, n) in anchors or (total is not None and _order(n) > _order(str(total)))
                or event.get("value_origin") != origin or "observed_at" not in event or event["observed_at"] != stamp):
            raise ValueError("Inconsistent edition-specific source identity.")
        anchors.add((key, n))
        counts[key] += 1
        c["source_rows"] += 1
        if origin == _LEGACY:
            c["legacy_rows"] += 1
            continue
        c["decoded_rows"] += 1
        v = event.get("values")
        if not isinstance(v, dict) or not all(isinstance(v.get(k), str) for k in _FIELDS):
            raise ValueError("Missing or invalid decoded award chronology cells.")
        if any(v.get(k) != "" for k in missing_by_digest.get(digest, ())):
            raise ValueError("Nonempty or missing source cell for an absent optional heading.")
        cells = tuple(v[k] for k in _FIELDS)
        buyer, raw_ref, raw_bid, raw_award, raw_publication, _ = cells
        # Archive metadata must match the raw cells according to the importer.
        # Its permissive dates are not the audit's strict local calendar days.
        if event.get("publication_dates") != {
                k: date_from_source(v[k]) or None for k in ("published_date", "award_published_date")}:
            raise ValueError("Derived publication metadata does not match its source cells.")
        if buyer.strip().upper() != BUYER:
            raise ValueError("Buyer is outside staged scope.")
        if digest in alias_rows and alias_rows[digest].setdefault(n, cells) != cells:
            raise ValueError("Decoded aliases disagree on source cells.")
        award, bid = _award(raw_ref), _award(raw_bid)
        ids = {k: f"philgeps:{k}:{i}" for k, i in (("award", award), ("tender", bid)) if i}
        if event.get("case_ids") != ids:
            raise ValueError("Typed case identifiers disagree with source references.")
        if not award:
            c["unusable_award_rows"] += 1
            continue
        yield award, raw_ref, raw_award, raw_publication, release, digest, n, stamp, digest not in unattested

    for key, (expected, origin, _, _) in manifest.items():
        if (counts[key] != expected or
                (origin == _DECODED and key[1] in alias_rows and len(alias_rows[key[1]]) != expected)):
            raise ValueError("Staged row coverage disagrees with edition manifest.")


def audit_award_publication_chronology(events, editions):
    """Return one lead per award whose complete rows agree on a strict calendar-day reversal.

    Partial rows can veto conflicting days, never supply missing cells. Source
    release aliases retain separate anchors without creating additional awards.
    A layout whose original headings are not fully accounted for vetoes that
    award's comparison, regardless of other rows; only original decoded cells
    from a fully mapped layout can support the comparison.
    """
    c = dict.fromkeys(_COUNTS, 0)
    days = defaultdict(lambda: [None, None])
    paired, ambiguous, unattested = set(), set(), set()
    citations = defaultdict(list)
    for award, raw_ref, raw_award, raw_publication, release, digest, n, stamp, headers_known in _bound_rows(
            events, editions, c):
        seen = days[award]  # Bind even if no usable date pair exists.
        if not headers_known:
            c["header_unattested_award_rows"] += 1
            unattested.add(award)
            citations.pop(award, None)
            continue
        a, p = _day(raw_award), _day(raw_publication)
        complete = isinstance(a, str) and isinstance(p, str)
        c["complete_date_rows" if complete else "incomplete_date_rows"] += 1
        if award in ambiguous or award in unattested:
            continue
        for i, value in enumerate((a, p)):
            if value is None:
                continue
            if value is _INVALID or (seen[i] is not None and seen[i] != value):
                ambiguous.add(award)
                citations.pop(award, None)
                break
            seen[i] = value
        else:
            if complete:
                paired.add(award)
                if p < a:
                    citations[award].append({
                        "source_release": release, "source_sha256": digest, "source_record_number": n,
                        "observed_at": stamp, "raw_award_reference": raw_ref, "raw_award_date": raw_award,
                        "raw_award_published_date": raw_publication,
                    })

    c["bound_awards"] = len(days)
    c["header_unattested_awards"] = len(unattested)
    c["assessed_awards"] = len(paired - ambiguous - unattested)
    c["ambiguous_awards"] = len(ambiguous - unattested)
    c["unassessed_awards"] = c["bound_awards"] - c["assessed_awards"] - c["ambiguous_awards"]
    leads = [{
        "case_id": f"philgeps:award:{award}", "award_reference": award,
        "status": "recorded_award_publication_before_award",
        "award_date": days[award][0], "award_published_date": days[award][1],
        "observations": sorted(citations[award], key=_citation_order),
    } for award in sorted(citations, key=_order)]
    return {"schema_version": 1, "status": "assessed" if c["assessed_awards"] else "unavailable",
            "coverage": c, "leads": leads}
