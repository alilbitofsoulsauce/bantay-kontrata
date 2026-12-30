"""Compare recorded quantities for comparable numbered PhilGEPS tender line items.

This source-only diagnostic does not establish lot identity, a correction,
approval, a quantity purchased or delivered, or wrongdoing. It neither orders
source files chronologically nor chooses which quantity should prevail.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import re
import unicodedata

from award_contract_period_audit import _award, _citation_order
from award_publication_chronology_audit import _editions
from integration import BUYER
from refresh_official import COLUMNS, date_from_source
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key
from tender_procurement_mode_audit import _context_text


_ORDINAL = re.compile(r"[1-9][0-9]*")
_DECIMAL = re.compile(r"[0-9]+(?:\.[0-9]+)?")
_FIELDS = tuple(COLUMNS.values())
_FIELD_SET = frozenset(_FIELDS)
_CONTEXT = ("notice_title", "classification", "solicitation_number", "item_name", "unit_of_measure")
_EVIDENCE = ("bid_reference", "line_item_number", *_CONTEXT, "quantity")
_LINE_BUNDLE = ("line_item_number", "item_name", "unit_of_measure", "quantity", "item_budget_php")
# Eligibility only, not normalization for comparisons. Unknown or aggregate
# units (e.g. lot, package, set, box) cannot establish comparable quantities.
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
_UNITS = frozenset("""
    unit units piece pieces pc pcs each ea
    millimeter millimeters millimetre millimetres mm
    centimeter centimeters centimetre centimetres cm
    meter meters metre metres m kilometer kilometers kilometre kilometres km
    milligram milligrams mg gram grams g kilogram kilograms kg
    milliliter milliliters millilitre millilitres ml liter liters litre litres l
""".split()) | {"square meter", "square meters", "square metre", "square metres", "m2", "m²",
                "cubic meter", "cubic meters", "cubic metre", "cubic metres", "m3", "m³"}
_COUNTS = ("source_rows", "decoded_rows", "legacy_rows", "unusable_tender_rows", "bound_tenders",
           "empty_line_rows", "unresolved_line_rows", "unresolved_tenders", "header_unattested_rows",
           "header_unattested_tenders", "bound_line_item_pairs", "assessed_line_item_pairs",
           "ambiguous_line_item_pairs", "unassessed_line_item_pairs", "flagged_line_item_pairs",
           "flagged_tenders")


def _ordinal_order(text):
    return len(text), text


def _quantity(raw):
    token = raw.strip(" \t")
    if not _DECIMAL.fullmatch(token):
        return None
    whole, _, fraction = token.partition(".")
    whole, fraction = whole.lstrip("0") or "0", fraction.rstrip("0")
    return whole + "." + fraction if fraction else (whole if whole != "0" else None)


def _quantity_order(value):
    whole, _, fraction = value.partition(".")
    return len(whole), whole, fraction


def _rows(events, editions, c):
    manifest, unattested, missing = _editions(editions)
    multiplicities = Counter(d for (_, d), (_, origin, _, _) in manifest.items() if origin == _DECODED)
    aliases = {d: {} for d, n in multiplicities.items() if n > 1}
    seen, counts = set(), Counter()
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid staged observation.")
        release, digest = key = _edition_key(event.get("source_release"), event.get("source_sha256"))
        n = event.get("source_record_number")
        if key not in manifest or not isinstance(n, str) or not _ORDINAL.fullmatch(n):
            raise ValueError("Unbound or invalid logical source row.")
        _, origin, stamp, total = manifest[key]
        anchor = key, n
        if (anchor in seen or (total is not None and _ordinal_order(n) > _ordinal_order(str(total)))
                or event.get("value_origin") != origin or "observed_at" not in event or event["observed_at"] != stamp):
            raise ValueError("Inconsistent edition-specific source identity.")
        seen.add(anchor)
        counts[key] += 1
        c["source_rows"] += 1
        if origin == _LEGACY:
            c["legacy_rows"] += 1
            continue
        c["decoded_rows"] += 1
        v = event.get("values")
        if not isinstance(v, dict) or v.keys() != _FIELD_SET or not all(isinstance(x, str) for x in v.values()):
            raise ValueError("Invalid decoded source cell schema.")
        if v["buyer"].strip().upper() != BUYER:
            raise ValueError("Buyer is outside staged scope.")
        if digest in aliases:
            cells = tuple(v[k] for k in _FIELDS)
            if aliases[digest].setdefault(n, cells) != cells:
                raise ValueError("Decoded release aliases disagree on source cells.")
        absent = missing.get(digest, ())
        if any(v[k] != "" for k in absent):
            raise ValueError("Absent optional heading has a nonempty source cell.")
        bid, award = _award(v["bid_reference"]), _award(v["award_reference"])
        expected = {k: f"philgeps:{k}:{i}" for k, i in (("tender", bid), ("award", award)) if i}
        if event.get("case_ids") != expected:
            raise ValueError("Typed identifiers disagree with decoded source references.")
        if event.get("publication_dates") != {
                k: date_from_source(v[k]) or None for k in ("published_date", "award_published_date")}:
            raise ValueError("Derived publication metadata does not match source cells.")
        if not bid:
            c["unusable_tender_rows"] += 1
            continue
        yield bid, v, release, digest, n, stamp, digest not in unattested, not any(k in absent for k in _EVIDENCE)

    for key, (expected, origin, _, _) in manifest.items():
        if (counts[key] != expected or
                (origin == _DECODED and key[1] in aliases and len(aliases[key[1]]) != expected)):
            raise ValueError("Staged source-row inventories disagree with the edition manifest.")


@dataclass
class _Item:
    context: tuple | None = None
    by_file: dict = field(default_factory=dict)
    citations: list = field(default_factory=list)
    incomplete: bool = False
    ambiguous: bool = False
    unattested: bool = False


def audit_tender_line_item_quantities(events, editions):
    """Compare literal contexts before comparing exact positive ASCII decimals.

    All row counts include aliases; pair and tender counts do not. An
    item-bearing row without a usable line number vetoes its entire tender;
    an unknown header layout also vetoes the tender (even if mapped cells are
    empty: an extra heading could conceal line identity). With fully mapped
    headers, an item lacking a required optional heading vetoes only its bound
    pair, and a genuinely empty bundle supplies no item. Header-unattested
    row/tender counts overlap those partitions. Legacy supplies no evidence.
    """
    if unicodedata.unidata_version != "15.0.0":
        raise ValueError("Pinned Unicode 15.0.0 is required for source context validation.")
    c = dict.fromkeys(_COUNTS, 0)
    items = defaultdict(_Item)
    tenders, unresolved, unattested, unknown_layout = set(), set(), set(), set()
    for bid, v, release, digest, n, stamp, layout_known, fields_present in _rows(events, editions, c):
        tenders.add(bid)
        has_item = any(v[k] != "" for k in _LINE_BUNDLE)
        if not layout_known:
            unknown_layout.add(bid)
        if not layout_known or (has_item and not fields_present):
            c["header_unattested_rows"] += 1
            unattested.add(bid)
        if not has_item:
            c["empty_line_rows"] += 1
            continue
        number = v["line_item_number"]
        if not _ORDINAL.fullmatch(number):
            c["unresolved_line_rows"] += 1
            unresolved.add(bid)
            continue

        item = items[bid, number]  # Bind before checking completeness, unit or context.
        if not layout_known or not fields_present:
            item.unattested = True
            item.citations.clear()
            continue
        context = tuple(v[k] for k in _CONTEXT)
        usable_context = (
            all(_context_text(v[k]) for k in ("notice_title", "classification", "item_name", "unit_of_measure"))
            and (v["solicitation_number"] == "" or _context_text(v["solicitation_number"]))
            and v["unit_of_measure"].strip(" ").translate(_ASCII_LOWER) in _UNITS
        )
        if usable_context:
            if item.context is None:
                item.context = context
            elif context != item.context:
                item.ambiguous = True
        quantity = _quantity(v["quantity"])
        if quantity is not None and item.by_file.setdefault(digest, quantity) != quantity:
            item.ambiguous = True
        if not usable_context or quantity is None:
            item.incomplete = True
        if item.ambiguous or item.incomplete or item.unattested or bid in unresolved or bid in unknown_layout:
            item.citations.clear()
        else:
            item.citations.append({
                "source_release": release, "source_sha256": digest, "source_record_number": n,
                "observed_at": stamp, **{"raw_" + k: v[k] for k in _EVIDENCE},
            })

    c["bound_tenders"] = len(tenders)
    c["unresolved_tenders"] = len(unresolved)
    c["header_unattested_tenders"] = len(unattested)
    c["bound_line_item_pairs"] = len(items)
    leads, flagged = [], set()
    for (bid, number), item in sorted(items.items(), key=lambda p: tuple(_ordinal_order(i) for i in p[0])):
        if bid in unresolved or bid in unknown_layout or item.unattested:
            c["unassessed_line_item_pairs"] += 1
        elif item.ambiguous:
            c["ambiguous_line_item_pairs"] += 1
        elif item.incomplete or len(item.by_file) < 2:
            c["unassessed_line_item_pairs"] += 1
        else:
            c["assessed_line_item_pairs"] += 1
            quantities = sorted(set(item.by_file.values()), key=_quantity_order)
            if len(quantities) > 1:
                flagged.add(bid)
                leads.append({
                    "case_id": f"philgeps:tender:{bid}", "line_item_number": number,
                    "field": "quantity", "status": "different_recorded_quantities", "quantities": quantities,
                    "observations": sorted(item.citations, key=_citation_order),
                })
    c["flagged_line_item_pairs"] = len(leads)
    c["flagged_tenders"] = len(flagged)
    return {"schema_version": 1, "status": "assessed" if c["assessed_line_item_pairs"] else "unavailable",
            "coverage": c, "leads": leads}
