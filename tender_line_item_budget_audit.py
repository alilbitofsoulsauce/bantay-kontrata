"""Find different recorded budgets on comparable numbered PhilGEPS tender lines.

The comparison concerns one literal source field, not a notice ABC, unit price,
award, payment or change to a contract. Neither file is treated as controlling.
"""
from collections import defaultdict
from dataclasses import dataclass, field
import unicodedata

from award_contract_period_audit import _citation_order
from award_notice_budget_audit import _centavos
from tender_line_item_quantity_audit import (
    _ASCII_LOWER, _CONTEXT, _COUNTS, _EVIDENCE as _QUANTITY_FIELDS, _LINE_BUNDLE,
    _ORDINAL, _UNITS, _ordinal_order, _quantity, _rows,
)
from tender_procurement_mode_audit import _context_text


_EVIDENCE = (*_QUANTITY_FIELDS, "item_budget_php")


@dataclass
class _BudgetPair:
    context: tuple | None = None
    quantity: str | None = None
    by_digest: dict = field(default_factory=dict)
    observations: list = field(default_factory=list)
    incomplete: bool = False
    ambiguous: bool = False
    unattested: bool = False

    def observe(self, v, digest):
        context = tuple(v[k] for k in _CONTEXT)
        unit = v["unit_of_measure"]
        context_ok = (
            all(_context_text(v[k]) for k in ("notice_title", "classification", "item_name", "unit_of_measure"))
            and (v["solicitation_number"] == "" or _context_text(v["solicitation_number"]))
            and unit.strip(" ").translate(_ASCII_LOWER) in _UNITS
        )
        quantity = _quantity(v["quantity"])
        cents = _centavos(v["item_budget_php"])
        # Valid partial evidence can veto a comparison, but cannot complete one.
        if context_ok:
            if self.context is None:
                self.context = context
            elif self.context != context:
                self.ambiguous = True
        if quantity is not None:
            if self.quantity is None:
                self.quantity = quantity
            elif self.quantity != quantity:
                self.ambiguous = True
        if cents is not None and self.by_digest.setdefault(digest, cents) != cents:
            self.ambiguous = True
        if not context_ok or quantity is None or cents is None:
            self.incomplete = True


def audit_tender_line_item_budgets(events, editions):
    """Compare exact positive centavos in distinct source files, without aggregation.

    Bind to the typed Tender and its literal canonical line before checking any
    values. Reuse the quantity audit's complete source layout, alias inventory
    and decoded-cell validation: Item Budget is a mandatory mapped field, and
    Solicitation No. must be present even when its source cell is empty. Any
    unresolved item-bearing row or unproven layout on the Tender vetoes every
    pair on it. Missing/ineligible evidence never yields a clean comparison.
    """
    if unicodedata.unidata_version != "15.0.0":
        raise ValueError("Pinned Unicode 15.0.0 is required for source context validation.")
    c = dict.fromkeys(_COUNTS, 0)
    pairs = defaultdict(_BudgetPair)
    tenders, unresolved, unattested, unknown_layout = set(), set(), set(), set()
    for bid, v, release, digest, n, stamp, layout_ok, fields_present in _rows(events, editions, c):
        tenders.add(bid)
        has_item = any(v[k] != "" for k in _LINE_BUNDLE)
        if not layout_ok:
            unknown_layout.add(bid)
        if not layout_ok or (has_item and not fields_present):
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

        pair = pairs[bid, number]
        if not layout_ok or not fields_present:
            pair.unattested = True
        else:
            pair.observe(v, digest)
        if pair.unattested or pair.incomplete or pair.ambiguous or bid in unresolved or bid in unknown_layout:
            pair.observations.clear()
        else:
            pair.observations.append({
                "source_release": release, "source_sha256": digest, "source_record_number": n,
                "observed_at": stamp, **{"raw_" + k: v[k] for k in _EVIDENCE},
            })

    c["bound_tenders"] = len(tenders)
    c["unresolved_tenders"] = len(unresolved)
    c["header_unattested_tenders"] = len(unattested)
    c["bound_line_item_pairs"] = len(pairs)
    leads, flagged = [], set()
    for (bid, number), pair in sorted(pairs.items(), key=lambda p: tuple(map(_ordinal_order, p[0]))):
        if bid in unresolved or bid in unknown_layout or pair.unattested:
            c["unassessed_line_item_pairs"] += 1
        elif pair.ambiguous:
            c["ambiguous_line_item_pairs"] += 1
        elif pair.incomplete or len(pair.by_digest) < 2:
            c["unassessed_line_item_pairs"] += 1
        else:
            c["assessed_line_item_pairs"] += 1
            values = sorted(set(pair.by_digest.values()), key=_ordinal_order)
            if len(values) > 1:
                flagged.add(bid)
                leads.append({
                    "case_id": f"philgeps:tender:{bid}", "line_item_number": number,
                    "field": "item_budget_php", "status": "different_recorded_item_budgets",
                    "values_centavos": values, "observations": sorted(pair.observations, key=_citation_order),
                })
    c["flagged_line_item_pairs"] = len(leads)
    c["flagged_tenders"] = len(flagged)
    return {"schema_version": 1, "status": "assessed" if c["assessed_line_item_pairs"] else "unavailable",
            "coverage": c, "leads": leads}
