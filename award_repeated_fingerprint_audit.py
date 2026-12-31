"""Find distinct recorded Posted Award references with the same extract fingerprint.

This is a narrow, staged source-evidence diagnostic, not a determination
that an award, contract, lot, purchase, payment or supplier is duplicated.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
import json
import re
import unicodedata

from award_contract_period_audit import _award, _citation_order
from award_notice_budget_audit import _centavos
from award_ntp_chronology_audit import _day, _order
from award_publication_chronology_audit import _editions
from awardee_name_conflict_audit import _name_key, _UNSUPPORTED
from integration import BUYER
from refresh_official import COLUMNS, NULLS, date_from_source
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key
from tender_line_item_quantity_audit import _LINE_BUNDLE, _ORDINAL, _quantity
from tender_procurement_mode_audit import _context_text


_VALUE_FIELDS = tuple(COLUMNS.values())
_VALUE_KEYS = frozenset(_VALUE_FIELDS)
_EVENT_KEYS = frozenset(("source_release", "source_sha256", "source_record_number",
                         "observed_at", "value_origin", "case_ids", "publication_dates", "values"))
_CONTEXT_FIELDS = ("solicitation_number", "notice_title", "classification", "procurement_mode",
                   "item_name", "unit_of_measure", "award_title", "awardee")
_DATE_FIELDS = ("published_date", "closing_date", "award_date", "award_published_date")
_AMOUNT_FIELDS = ("approved_budget_php", "item_budget_php", "contract_amount_php")
_NOTICE_FIELDS = (
    "buyer", "buyer_region", "buyer_province", "buyer_city", "bid_reference",
    "solicitation_number", "notice_title", "classification", "procurement_mode",
    "business_category", "procurement_category", "funding_source", "funding_instrument",
    "applicable_procurement_rules", "approved_budget_php", "published_date", "closing_date",
    "area_of_delivery", "contract_duration", "delivery_period", "calendar_type", "bid_notice_status",
)
_AWARD_FIELDS = ("award_title", "award_published_date", "award_date", "contract_amount_php",
                 "award_notice_status", "notice_to_proceed_date", "contract_effectivity_date",
                 "contract_end_date", "awardee")
_EVIDENCE_FIELDS = (
    "buyer", "bid_reference", "solicitation_number", "notice_title", "classification",
    "procurement_mode", "published_date", "closing_date", "approved_budget_php",
    "line_item_number", "item_name", "quantity", "unit_of_measure", "item_budget_php",
    "award_title", "awardee", "award_date", "award_published_date", "contract_amount_php",
    "award_notice_status",
)
_COVERAGE = (
    "source_rows", "decoded_rows", "legacy_rows", "unusable_award_rows",
    "header_unattested_award_rows", "nonposted_award_rows", "unresolved_award_rows",
    "incomplete_fingerprint_award_rows", "complete_fingerprint_award_rows",
    "bound_awards", "ambiguous_awards", "assessed_awards", "unassessed_awards",
    "bound_digest_awards", "assessed_digest_awards", "scope_veto_digest_awards",
    "assessed_fingerprint_groups", "lead_groups", "flagged_digest_awards",
    "flagged_awards", "flagged_bid_line_pairs", "flagged_tenders",
)
_MAX_LEADS = 20_000
_MAX_CITATIONS = 100_000
_MAX_LEAD_CHARS = 8 * 1024 * 1024
_LEAD_STATUS = "distinct_posted_award_references_repeat_recorded_fields"

REVIEWER_CHECK = (
    "Locate each cited Award notice and the exact original extract and logical data row "
    "(header excluded). Verify the complete same-Award scopes and shared recorded Bid and "
    "numbered-line scope against the supplied original. Compare both or all Award notices, "
    "BAC decisions, per-item Contract Numbers, signed orders/contracts and approved item, "
    "lot or split schedules, procurement and Award types, reasons for award, and repeat-order, "
    "re-award, cancellation, correction or other subsequent documentation. Check actual "
    "payments separately."
)
LIMITATIONS = (
    "A lead means distinct typed Award references in one decoded extract digest repeat the "
    "same compared present mapped fields other than the raw Award reference, with literal "
    "Posted labels and one recorded Bid and numbered line in the retained Award scope. "
    "This does not mean identical official notices or contracts, the same awarded lot, "
    "simultaneously active obligations, duplicate awards, purchases, payments, or wrongdoing. "
    "Matching Awardee Organization Name text is not verification of supplier identity. "
    "The recorded Quantity is the notice/item requirement, not a quantity awarded, ordered, "
    "delivered or paid. Per-item Contract Number, Award Type and Reason for Award are not "
    "mapped fields in these extracts; legitimate separate allocations, repeat orders, "
    "re-awards and corrections cannot be ruled out. Amount and quantity roles are not summed "
    "or treated as unit prices. Posted is a recorded source label, not current notice status. "
    "Archive counts, header layout, alias and exact-cell consistency checks do not authenticate "
    "the source or independently establish complete original Award or Bid/line scope. "
    "Import timestamps locate observations, not event or posting times. Repeated rows and "
    "release aliases add citations, not distinct Awards; groups in different digests are "
    "separate extract observations, not independent misconduct cases. Missing, conflicting, "
    "out-of-scope or unassessed evidence, or an assessed singleton, is not clearance."
)


def _decoded_rows(events, editions, coverage):
    """Validate archive identity and expose complete decoded cells before filtering."""
    editions = list(editions)
    manifest, unattested, missing = _editions(editions)
    # Header proof in one alias cannot repair missing national row-count proof
    # in another. Counts bound the retained logical source-row locators.
    unattested.update(digest for (_, digest), (_, origin, _, total) in manifest.items()
                      if origin == _DECODED and total is None)
    fields_by_digest = {
        digest: tuple(k for k in _VALUE_FIELDS if k != "award_reference" and k not in missing.get(digest, ()))
        for (_, digest), (_, origin, _, _) in manifest.items() if origin == _DECODED
    }
    unavailable = {d for d, names in fields_by_digest.items()
                   if not set(_EVIDENCE_FIELDS).issubset(names)}
    # Solicitation No. is an optional heading at import but is required here.
    unattested.update(unavailable)
    multiplicity = Counter(digest for (_, digest), (_, origin, _, _) in manifest.items()
                           if origin == _DECODED)
    aliases = {d: {} for d, count in multiplicity.items() if count > 1}
    counts, anchors = Counter(), set()
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid staged observation.")
        release, digest = key = _edition_key(event.get("source_release"), event.get("source_sha256"))
        n = event.get("source_record_number")
        if key not in manifest or not isinstance(n, str) or not re.fullmatch(r"[1-9][0-9]*", n):
            raise ValueError("Unbound or invalid logical source row.")
        _, origin, stamp, total = manifest[key]
        anchor = key, n
        if ((anchor in anchors) or (total is not None and _order(n) > _order(str(total)))
                or event.get("value_origin") != origin or "observed_at" not in event
                or event["observed_at"] != stamp):
            raise ValueError("Inconsistent edition-specific source identity.")
        anchors.add(anchor)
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
        if any(values[k] != "" for k in missing.get(digest, ())):
            raise ValueError("Nonempty source cell for an absent optional heading.")
        if values["buyer"].strip().upper() != BUYER:
            raise ValueError("Buyer is outside staged scope.")
        if event["publication_dates"] != {
                k: date_from_source(values[k]) or None for k in ("published_date", "award_published_date")}:
            raise ValueError("Derived publication metadata disagrees with source cells.")
        if digest in aliases:
            cells = tuple(values[k] for k in _VALUE_FIELDS)
            if aliases[digest].setdefault(n, cells) != cells:
                raise ValueError("Decoded aliases disagree on source cells.")
        award, bid = _award(values["award_reference"]), _award(values["bid_reference"])
        expected = {kind: f"philgeps:{kind}:{ref}"
                    for kind, ref in (("award", award), ("tender", bid)) if ref}
        if event["case_ids"] != expected:
            raise ValueError("Typed case identifiers disagree with source references.")
        yield award, bid, values, release, digest, n, stamp, fields_by_digest[digest], digest not in unattested

    for key, (expected, origin, _, _) in manifest.items():
        if (counts[key] != expected or
                (origin == _DECODED and key[1] in aliases and len(aliases[key[1]]) != expected)):
            raise ValueError("Staged row inventories disagree with the edition manifest.")


def _literal_safe(value):
    return ("\ufffd" not in value and
            all(c in "\t\r\n" or unicodedata.category(c) not in {"Cc", "Cf", "Cs"} for c in value))


def _complete(values, fields):
    name_key = _name_key(values["awardee"])
    return (
        all(_context_text(values[k]) for k in _CONTEXT_FIELDS)
        and name_key is not None and name_key is not _UNSUPPORTED
        and _quantity(values["quantity"]) is not None
        and all(_centavos(values[k]) is not None for k in _AMOUNT_FIELDS)
        and all(isinstance(_day(values[k]), str) for k in _DATE_FIELDS)
        and _literal_safe(values["award_reference"])
        and all(_literal_safe(values[k]) for k in fields)
    )


def _award_bearing(values, award):
    # Genuine Tender-only rows can support/veto the shared notice and line
    # context without being members. A malformed or orphaned Award-bearing
    # row is not silently interpreted as Tender-only.
    return (bool(award)
            or values["award_reference"].strip().casefold() not in NULLS | {"0"}
            or any(values[k].strip().casefold() not in NULLS for k in _AWARD_FIELDS))


def _scope_tuple(values, names, present):
    return tuple((k, values[k]) for k in names if k in present)


def _observe_context(index, bad, key, context):
    if index.setdefault(key, context) != context:
        bad.add(key)


def _observe_scope(values, award, bid, line, digest, fields, attested,
                   notices, lines, bad_bids, bad_lines):
    # Scope is one digest, not a union of different editions. A legitimate
    # different numbered line does not veto this line; an unresolved
    # item-bearing line cannot be assigned to a preferred one.
    if not bid:
        return
    bid_key = digest, bid
    if not attested:
        bad_bids.add(bid_key)
        return
    _observe_context(notices, bad_bids, bid_key, _scope_tuple(values, _NOTICE_FIELDS, fields))
    bearing = _award_bearing(values, award)
    if not line:
        if bearing or any(values[k] != "" for k in _LINE_BUNDLE):
            bad_bids.add(bid_key)
        return
    line_key = digest, bid, line
    _observe_context(lines, bad_lines, line_key, _scope_tuple(values, _LINE_BUNDLE, fields))
    if not award and bearing:
        bad_lines.add(line_key)


@dataclass
class _AwardScope:
    bid: str | None = None
    line: str | None = None
    fingerprint: tuple | None = None
    digests: set = field(default_factory=set)
    citations: dict = field(default_factory=dict)
    unattested: bool = False
    incomplete: bool = False
    ambiguous: bool = False

    def add_link(self, bid, line):
        if bid:
            if self.bid is None:
                self.bid = bid
            elif self.bid != bid:
                self.ambiguous = True
        if line:
            if self.line is None:
                self.line = line
            elif self.line != line:
                self.ambiguous = True

    def add_complete(self, fields, values, digest, citation):
        # Every compared field is literal. Presence is part of the
        # fingerprint; no fabricated empty cell stands for an absent heading.
        fingerprint = fields, tuple(values[k] for k in fields)
        if self.fingerprint is None:
            self.fingerprint = fingerprint
        elif self.fingerprint != fingerprint:
            self.ambiguous = True
        if not (self.unattested or self.incomplete or self.ambiguous):
            self.citations.setdefault(digest, []).append(citation)


def audit_award_repeated_fingerprints(events, editions):
    """Group co-recorded exact fingerprints by digest, Bid and numbered line.

    All decoded rows bound to an Award, even a missing/invalid Bid or a
    non-Posted sibling in another file, can withhold that Award. Only a
    complete consistent one-line scope can enter a group. Other observations
    on the same digest/Bid/line can veto that source group, never fill gaps.
    A singleton is an assessed comparison, not an independent clearance.
    """
    if unicodedata.unidata_version != "15.0.0":
        raise ValueError("Pinned Unicode 15.0.0 is required for source context validation.")
    coverage = dict.fromkeys(_COVERAGE, 0)
    awards = defaultdict(_AwardScope)
    notices, lines = {}, {}
    bad_bids, bad_lines = set(), set()

    for award, bid, v, release, digest, n, stamp, fields, attested in _decoded_rows(events, editions, coverage):
        line_token = v["line_item_number"]
        line = line_token if _ORDINAL.fullmatch(line_token) else ""
        _observe_scope(v, award, bid, line, digest, fields, attested, notices, lines, bad_bids, bad_lines)
        if not award:
            coverage["unusable_award_rows"] += 1
            continue
        scope = awards[award]
        scope.digests.add(digest)
        if not attested:
            scope.unattested = True
            coverage["header_unattested_award_rows"] += 1
        else:
            # Even an incomplete or non-Posted attested row can establish
            # competing positive link/line context; never use it to fill a gap.
            scope.add_link(bid, line)
            if v["award_notice_status"] != "Posted":
                scope.incomplete = True
                coverage["nonposted_award_rows"] += 1
            elif not bid or not line:
                scope.incomplete = True
                coverage["unresolved_award_rows"] += 1
            elif not _complete(v, fields):
                scope.incomplete = True
                coverage["incomplete_fingerprint_award_rows"] += 1
            else:
                coverage["complete_fingerprint_award_rows"] += 1
                scope.add_complete(fields, v, digest, {
                    "source_release": release, "source_sha256": digest,
                    "source_record_number": n, "observed_at": stamp,
                    "raw_award_reference": v["award_reference"],
                })
        if scope.unattested or scope.ambiguous or scope.incomplete:
            scope.citations.clear()

    coverage["bound_awards"] = len(awards)
    coverage["bound_digest_awards"] = sum(len(scope.digests) for scope in awards.values())
    groups = defaultdict(dict)
    for award, scope in awards.items():
        if scope.unattested:
            coverage["unassessed_awards"] += 1
            continue
        if scope.ambiguous:
            coverage["ambiguous_awards"] += 1
            continue
        if scope.incomplete or scope.fingerprint is None:
            coverage["unassessed_awards"] += 1
            continue
        assessed = False
        for digest in scope.digests:
            if (digest, scope.bid) in bad_bids or (digest, scope.bid, scope.line) in bad_lines:
                coverage["scope_veto_digest_awards"] += 1
                continue
            group = digest, scope.bid, scope.line, scope.fingerprint
            groups[group][award] = scope.citations[digest]
            coverage["assessed_digest_awards"] += 1
            assessed = True
        coverage["assessed_awards" if assessed else "unassessed_awards"] += 1

    coverage["assessed_fingerprint_groups"] = len(groups)
    leads, flagged_awards, flagged_pairs, flagged_tenders = [], set(), set(), set()
    total_chars = total_citations = 0
    for (digest, bid, line, (fields, fingerprint)), members in groups.items():
        if len(members) < 2:
            continue
        total_citations += sum(len(rows) for rows in members.values())
        if len(leads) >= _MAX_LEADS or total_citations > _MAX_CITATIONS:
            raise ValueError("Repeated Award fingerprint report exceeds evidence limits.")
        values = dict(zip(fields, fingerprint))
        lead = {
            "tender_case_id": f"philgeps:tender:{bid}",
            "bid_reference": bid, "line_item_number": line, "source_sha256": digest,
            "status": _LEAD_STATUS, "fingerprint_fields": list(fields),
            "raw_cells": {k: values[k] for k in _EVIDENCE_FIELDS},
            "members": [
                {"case_id": f"philgeps:award:{award}", "award_reference": award,
                 "observations": sorted(rows, key=_citation_order)}
                for award, rows in sorted(members.items(), key=lambda item: _order(item[0]))
            ],
        }
        total_chars += len(json.dumps(lead, ensure_ascii=True, allow_nan=False, separators=(",", ":")))
        if total_chars > _MAX_LEAD_CHARS:
            raise ValueError("Repeated Award fingerprint report exceeds evidence limits.")
        leads.append(lead)
        coverage["flagged_digest_awards"] += len(members)
        flagged_awards.update(members)
        flagged_pairs.add((bid, line))
        flagged_tenders.add(bid)

    # Stable group ordering without quadratic pairs or a hash of private text.
    leads.sort(key=lambda lead: (*_order(lead["bid_reference"]), *_order(lead["line_item_number"]),
                                 lead["source_sha256"], *_order(lead["members"][0]["award_reference"])))
    coverage.update(lead_groups=len(leads), flagged_awards=len(flagged_awards),
                    flagged_bid_line_pairs=len(flagged_pairs), flagged_tenders=len(flagged_tenders))
    return {"schema_version": 1, "status": "assessed" if coverage["assessed_digest_awards"] else "unavailable",
            "coverage": coverage, "leads": leads}
