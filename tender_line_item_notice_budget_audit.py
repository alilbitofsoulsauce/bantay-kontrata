"""Compare a recorded tender line's Item Budget with the same row's notice ABC.

This is a historical source-checking lead, not a conclusion about price, lots,
purchases, spending or compliance. No editions are ordered, ranked or merged.
"""
from collections import defaultdict
from dataclasses import dataclass, field
import unicodedata

from award_contract_period_audit import _citation_order
from award_notice_budget_audit import _centavos
from tender_line_item_quantity_audit import (
    _ASCII_LOWER, _CONTEXT, _EVIDENCE as _QUANTITY_FIELDS, _LINE_BUNDLE,
    _ORDINAL, _UNITS, _ordinal_order, _quantity, _rows,
)
from tender_procurement_mode_audit import _context_text


_EVIDENCE = (*_QUANTITY_FIELDS, "item_budget_php", "approved_budget_php")
_COUNTS = ("source_rows", "decoded_rows", "legacy_rows", "unusable_tender_rows",
           "bound_tenders", "empty_line_rows", "unresolved_line_rows", "header_unattested_rows",
           "bound_line_item_pairs", "bound_line_item_files", "assessed_line_item_files",
           "ambiguous_line_item_files", "unassessed_line_item_files", "flagged_line_item_files",
           "flagged_line_item_pairs", "flagged_tenders")


@dataclass(slots=True)
class _Agreement:
    """Other rows can veto, but never fill a missing value in a candidate row."""
    value: str | tuple | None = None
    incomplete: bool = False
    ambiguous: bool = False

    def observe(self, value):
        if value is None:
            self.incomplete = True
        elif self.value is None:
            self.value = value
        elif self.value != value:
            self.ambiguous = True


@dataclass(slots=True)
class _Line:
    context: _Agreement = field(default_factory=_Agreement)
    quantity: _Agreement = field(default_factory=_Agreement)
    amount: _Agreement = field(default_factory=_Agreement)
    citations: list = field(default_factory=list)


def _context(v):
    if (all(_context_text(v[k]) for k in ("notice_title", "classification", "item_name", "unit_of_measure"))
            and (v["solicitation_number"] == "" or _context_text(v["solicitation_number"]))
            and v["unit_of_measure"].strip(" ").translate(_ASCII_LOWER) in _UNITS):
        return tuple(v[k] for k in _CONTEXT)
    return None


def audit_tender_line_item_notice_budgets(events, editions):
    """Compare individual positive centavo values, never sums or unit prices.

    The independent unit is a typed Tender, canonical line and original file
    digest. Check notice ABC across *all* rows of that Tender in that file,
    including rows without an item. A hidden/unnumbered item or unattested
    heading prevents us from ruling out a competing row. Missing context,
    quantity or either amount cannot be supplied by a sibling. A release alias
    adds citations, not an independent assessment. A distinct file need not
    agree: a later observation cannot clear an earlier recorded discrepancy.

    Source counts include aliases; file counts partition bound (Tender, line,
    digest) groups. Flagged line and Tender counts deduplicate across files.
    Both PHP headings are mandatory in the attested layout checked by _rows.
    """
    if unicodedata.unidata_version != "15.0.0":
        raise ValueError("Pinned Unicode 15.0.0 is required for source context validation.")
    c = dict.fromkeys(_COUNTS, 0)
    notices, lines = defaultdict(_Agreement), defaultdict(_Line)
    unbound_scope = set()

    for bid, v, release, digest, n, stamp, layout_known, fields_present in _rows(events, editions, c):
        scope = bid, digest
        notice = notices[scope]
        abc = _centavos(v["approved_budget_php"])
        notice.observe(abc)
        has_item = any(v[k] != "" for k in _LINE_BUNDLE)
        if not layout_known or (has_item and not fields_present):
            c["header_unattested_rows"] += 1
            unbound_scope.add(scope)
        if not has_item:
            c["empty_line_rows"] += 1
            continue
        number = v["line_item_number"]
        if not _ORDINAL.fullmatch(number):
            c["unresolved_line_rows"] += 1
            unbound_scope.add(scope)
            continue

        line = lines[bid, number, digest]
        if scope in unbound_scope:
            continue
        context = _context(v)
        quantity = _quantity(v["quantity"])
        amount = _centavos(v["item_budget_php"])
        line.context.observe(context)
        line.quantity.observe(quantity)
        line.amount.observe(amount)
        # Positives only, with both values AND identification on this exact row.
        # Never construct a citation using any of the accumulated agreement state.
        if (context is not None and quantity is not None and amount is not None and abc is not None
                and _ordinal_order(amount) > _ordinal_order(abc)):
            line.citations.append({
                "source_release": release, "source_sha256": digest, "source_record_number": n,
                "observed_at": stamp, "item_budget_centavos": amount, "approved_budget_centavos": abc,
                **{"raw_" + k: v[k] for k in _EVIDENCE},
            })

    c["bound_tenders"] = len({bid for bid, _ in notices})
    c["bound_line_item_pairs"] = len({(bid, number) for bid, number, _ in lines})
    c["bound_line_item_files"] = len(lines)
    flagged = defaultdict(list)
    for (bid, number, digest), line in lines.items():
        scope = bid, digest
        checks = (notices[scope], line.context, line.quantity, line.amount)
        if scope in unbound_scope:
            c["unassessed_line_item_files"] += 1
        elif any(check.ambiguous for check in checks):
            c["ambiguous_line_item_files"] += 1
        elif any(check.incomplete for check in checks):
            c["unassessed_line_item_files"] += 1
        else:
            c["assessed_line_item_files"] += 1
            if line.citations:
                c["flagged_line_item_files"] += 1
                flagged[bid, number].extend(line.citations)
    c["flagged_line_item_pairs"] = len(flagged)
    c["flagged_tenders"] = len({bid for bid, _ in flagged})
    leads = [
        {"case_id": f"philgeps:tender:{bid}", "line_item_number": number,
         "status": "recorded_item_budget_above_notice_abc",
         "observations": sorted(flagged[bid, number], key=_citation_order)}
        for bid, number in sorted(flagged, key=lambda pair: tuple(map(_ordinal_order, pair)))
    ]
    return {"schema_version": 1, "status": "assessed" if c["assessed_line_item_files"] else "unavailable",
            "coverage": c, "leads": leads}
