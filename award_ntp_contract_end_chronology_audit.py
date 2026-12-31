"""Compare recorded Notice to Proceed Date and Contract End Date on a single Award row.

This is a source chronology check, not evidence of actual issuance, receipt,
work, contract expiry, a breach, or wrongdoing.
"""
from collections import Counter, defaultdict
import re

from award_contract_period_audit import _award, _citation_order
from award_ntp_chronology_audit import _INVALID, _day, _order
from award_publication_chronology_audit import _editions
from integration import BUYER
from refresh_official import COLUMNS, NULLS, date_from_source
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key


_FIELDS = ("buyer", "award_reference", "bid_reference", "award_notice_status",
           "notice_to_proceed_date", "contract_end_date")
_VALUE_FIELDS = tuple(COLUMNS.values())
_VALUE_KEYS = frozenset(_VALUE_FIELDS)
_EVENT_KEYS = frozenset(("source_release", "source_sha256", "source_record_number",
                         "observed_at", "value_origin", "case_ids", "publication_dates", "values"))
_COVERAGE = (
    "source_rows", "decoded_rows", "legacy_rows", "unusable_award_rows",
    "header_unattested_award_rows", "nonposted_award_rows", "unlinked_award_rows",
    "incomplete_date_rows", "complete_date_rows", "bound_awards",
    "header_unattested_awards", "nonposted_awards", "ambiguous_awards",
    "assessed_awards", "unassessed_awards",
)

REVIEWER_CHECK = (
    "Locate the exact source release, original file digest and logical data-row number "
    "(header excluded). Match the raw Award reference, recorded Bid reference, literal "
    "Award Notice Status and both raw date cells. Inspect the full same-Award scope in "
    "the supplied original, signed Notice to Proceed, approved contract and dated "
    "corrections or extensions. Verify issuance and receipt separately."
)
LIMITATIONS = (
    "This compares recorded calendar days on decoded, header-attested source rows with literal "
    "Posted status; it does not establish the current notice status, actual issuance, receipt, "
    "effectivity, work, governing contract end date, payment, backdating, noncompliance or "
    "corruption. Archive counts, header and alias checks establish staged consistency, not "
    "independent source authentication or complete retention of the same-Award original rows. "
    "Check the exact original and its full Award scope before relying on a lead. The typed "
    "tender ID only identifies the recorded bid reference, not a verified tender linkage. "
    "Import timestamps locate an observation, not issuance or the order of contract events. "
    "Replayed source aliases add citations, not independent awards or files. Missing, "
    "non-Posted, conflicting or otherwise unassessed evidence is not clearance."
)


def _bound_rows(events, editions, coverage):
    # Use the publication audit's original-width/absent-column attestation,
    # including its rule that one unattested alias withholds the whole digest.
    manifest, unattested, missing_by_digest = _editions(editions)
    counts, anchors = Counter(), set()
    multiplicity = Counter(digest for (_, digest), (_, origin, _, _) in manifest.items()
                           if origin == _DECODED)
    alias_rows = {digest: {} for digest, n in multiplicity.items() if n > 1}
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid staged observation.")
        release, digest = key = _edition_key(event.get("source_release"), event.get("source_sha256"))
        number = event.get("source_record_number")
        if key not in manifest or not isinstance(number, str) or not re.fullmatch(r"[1-9][0-9]*", number):
            raise ValueError("Unbound or invalid source locator.")
        _, origin, stamp, total = manifest[key]
        if ((key, number) in anchors or (total is not None and _order(number) > _order(str(total)))
                or event.get("value_origin") != origin or "observed_at" not in event
                or event["observed_at"] != stamp):
            raise ValueError("Inconsistent edition-specific source identity.")
        anchors.add((key, number))
        counts[key] += 1
        coverage["source_rows"] += 1
        if origin == _LEGACY:
            coverage["legacy_rows"] += 1
            continue
        coverage["decoded_rows"] += 1
        values = event.get("values")
        if (event.keys() != _EVENT_KEYS or not isinstance(values, dict)
                or values.keys() != _VALUE_KEYS or not all(isinstance(v, str) for v in values.values())):
            raise ValueError("Invalid decoded source observation schema.")
        if any(values[k] != "" for k in missing_by_digest.get(digest, ())):
            raise ValueError("Nonempty source cell for an absent optional heading.")
        if event.get("publication_dates") != {
                k: date_from_source(values[k]) or None for k in ("published_date", "award_published_date")}:
            raise ValueError("Derived publication metadata does not match its source cells.")
        buyer, raw_award, raw_bid, status, ntp, end = (values[k] for k in _FIELDS)
        if buyer.strip().upper() != BUYER:
            raise ValueError("Buyer is outside staged scope.")
        if digest in alias_rows:
            cells = tuple(values[k] for k in _VALUE_FIELDS)
            if alias_rows[digest].setdefault(number, cells) != cells:
                raise ValueError("Decoded aliases disagree on source cells.")
        award, bid = _award(raw_award), _award(raw_bid)
        expected_ids = {kind: f"philgeps:{kind}:{ref}"
                        for kind, ref in (("award", award), ("tender", bid)) if ref}
        if event.get("case_ids") != expected_ids:
            raise ValueError("Typed case identifiers disagree with source references.")
        if not award:
            coverage["unusable_award_rows"] += 1
            continue
        yield award, bid, digest not in unattested, {
            "source_release": release,
            "source_sha256": digest,
            "source_record_number": number,
            "observed_at": stamp,
            "raw_award_reference": raw_award,
            "raw_bid_reference": raw_bid,
            "raw_award_notice_status": status,
            "raw_notice_to_proceed_date": ntp,
            "raw_contract_end_date": end,
        }

    for key, (expected, origin, _, _) in manifest.items():
        if (counts[key] != expected or
                (origin == _DECODED and key[1] in alias_rows and len(alias_rows[key[1]]) != expected)):
            raise ValueError("Staged row coverage disagrees with edition manifest.")


def audit_award_ntp_contract_end_chronology(events, editions):
    """Assess one Award only from a jointly usable same-row NTP/end pair.

    Require fully attested headings and literal Posted on all bound decoded
    rows. Track other role cells and the recorded bid scope only to veto
    ambiguity, never to join partial rows. Release aliases retain anchors but
    not additional awards. Header-unattested Awards remain unassessed;
    nonposted_awards is a supplemental count of attested non-Posted context,
    not another disjoint outcome alongside assessed/ambiguous/unassessed.
    """
    coverage = dict.fromkeys(_COVERAGE, 0)
    days = defaultdict(lambda: [None, None])
    bids, labels = {}, {}
    ambiguous, unattested, nonposted, paired = set(), set(), set(), set()
    citations = defaultdict(list)
    for award, bid, headers_known, row in _bound_rows(events, editions, coverage):
        seen = days[award]
        if not headers_known:
            coverage["header_unattested_award_rows"] += 1
            unattested.add(award)
            continue

        label = row["raw_award_notice_status"]
        ntp, end = _day(row["raw_notice_to_proceed_date"]), _day(row["raw_contract_end_date"])
        complete = isinstance(ntp, str) and isinstance(end, str)
        if label != "Posted":
            coverage["nonposted_award_rows"] += 1
            nonposted.add(award)
        elif not bid:
            coverage["unlinked_award_rows"] += 1
        elif not complete:
            coverage["incomplete_date_rows"] += 1
        else:
            coverage["complete_date_rows"] += 1
            paired.add(award)
            if ntp > end:
                citations[award].append(row)

        # Check all attested bound rows, including partial or non-Posted ones.
        # A missing cell is not a vote. An explicit unsupported role day or
        # malformed bid reference, or a competing day/link/label, vetoes the
        # whole Award's comparison without selecting a preferred record.
        if bid:
            if bids.setdefault(award, bid) != bid:
                ambiguous.add(award)
        elif row["raw_bid_reference"].strip().casefold() not in NULLS | {"0"}:
            ambiguous.add(award)
        if label.strip().casefold() not in NULLS and labels.setdefault(award, label) != label:
            ambiguous.add(award)
        for i, value in enumerate((ntp, end)):
            if value is None:
                continue
            if value is _INVALID or (seen[i] is not None and value != seen[i]):
                ambiguous.add(award)
            else:
                seen[i] = value

    assessed = paired - ambiguous - unattested - nonposted
    ambiguous -= unattested
    coverage.update(
        bound_awards=len(days),
        header_unattested_awards=len(unattested),
        nonposted_awards=len(nonposted),
        ambiguous_awards=len(ambiguous),
        assessed_awards=len(assessed),
        unassessed_awards=len(days) - len(ambiguous) - len(assessed),
    )
    leads = [{
        "case_id": f"philgeps:award:{award}",
        "award_reference": award,
        "tender_case_id": f"philgeps:tender:{bids[award]}",
        "bid_reference": bids[award],
        "status": "recorded_ntp_after_contract_end",
        "notice_to_proceed_date": days[award][0],
        "contract_end_date": days[award][1],
        "observations": sorted(citations[award], key=_citation_order),
    } for award in sorted(assessed.intersection(citations), key=_order)]
    return {"schema_version": 1, "status": "assessed" if assessed else "unavailable",
            "coverage": coverage, "leads": leads}
