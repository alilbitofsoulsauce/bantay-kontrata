"""Locate staged peso spellings that the current refresh collapses to equal cents.

This is an offline source-text check, not a different money parser. It compares
one case and one monetary role at a time and never selects an intended amount.
"""
from collections import Counter, defaultdict
import re

from award_contract_period_audit import _citation_order
from integration import BUYER
from refresh_official import money
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest


_ROLES = (("award", "award_reference", "contract_amount_php"),
          ("tender", "bid_reference", "approved_budget_php"))
_FIELDS = ("buyer", "award_reference", "bid_reference", "contract_amount_php", "approved_budget_php")
_ORDINARY = re.compile(r"(?:\u20b1[ \t]*)?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,2})?")
_BARE = re.compile(r"[0-9]+(?:\.[0-9]{1,2})?")
_PESO = "\u20b1"


def _case_id(kind, raw):
    digits = raw.strip()
    digits = digits.lstrip("0") if digits.isascii() and digits.isdecimal() else ""
    return f"philgeps:{kind}:{digits}" if digits else None


def _syntax(raw, normalized):
    """Positive, cent-precision examples only. Unsupported grammar is not a lead."""
    if not normalized or normalized == "0.00":
        return "unclassified"
    value = raw.strip(" \t")
    if _ORDINARY.fullmatch(value):
        return "ordinary"
    if ("," in value or _PESO in value) and _BARE.fullmatch(
            value.replace(",", "").replace(_PESO, "").strip(" \t")):
        return "ambiguous_punctuation"
    return "unclassified"


def audit_source_amount_syntax(events, editions):
    """Compare decoded money cells without joining award amounts to tender budgets.

    Cell coverage counts release aliases; comparisons need distinct file digests.
    Any other parser-accepted value on the bound case/field suppresses a lead.
    An assessed case/field has an ordinary spelling and eligible syntax in two
    or more digests with no such conflict. That is not coverage of all records.
    """
    manifest = _manifest(editions)
    coverage = dict.fromkeys(("source_rows", "decoded_rows", "legacy_rows", "ordinary_cells",
                              "ambiguous_punctuation_cells", "unclassified_cells", "unbound_cells",
                              "conflicting_case_fields", "assessed_case_fields"), 0)
    counts = Counter()
    anchors = set()
    digest_rows = defaultdict(dict)
    # Keep all parser-accepted outputs, including unsupported spellings that round
    # to other cents. They can veto agreement but cannot be its positive evidence.
    outputs = defaultdict(set)
    examples = defaultdict(list)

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
        if national is not None:
            upper = str(national)
            if (len(number), number) > (len(upper), upper):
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
        projection = tuple(values.get(field) for field in _FIELDS)
        if not all(isinstance(cell, str) for cell in projection):
            raise ValueError("Missing or invalid monetary source cells.")
        if values["buyer"].strip().upper() != BUYER:
            raise ValueError("Observation buyer does not match the staged buyer.")
        if digest_rows[digest].setdefault(number, projection) != projection:
            raise ValueError("Same source digest and logical row have inconsistent decoded cells.")

        for kind, ref_field, field in _ROLES:
            case_id = _case_id(kind, values[ref_field])
            if ids.get(kind) != case_id:
                raise ValueError("Case identifier does not match its source cell.")
            if case_id is None:
                coverage["unbound_cells"] += 1
                continue
            group = case_id, field
            raw = values[field]
            normalized = money(raw)
            if normalized:
                outputs[group].add(normalized)
            syntax = _syntax(raw, normalized)
            coverage[syntax + "_cells"] += 1
            if syntax != "unclassified":
                examples[group].append({
                    "source_release": release, "source_sha256": digest, "source_record_number": number,
                    "observed_at": stamp, "raw_value": raw, "syntax": syntax,
                })

    for key, (expected, origin, _, _) in manifest.items():
        if counts[key] != expected:
            raise ValueError("Staged observation counts do not match the edition manifest.")
        if origin == _DECODED and len(digest_rows[key[1]]) != expected:
            raise ValueError("Release aliases for a source digest have inconsistent row coverage.")

    leads = []
    for group, normalized_values in sorted(outputs.items()):
        if len(normalized_values) > 1:
            coverage["conflicting_case_fields"] += 1
            continue
        rows = examples.get(group, ())
        ordinary = {row["source_sha256"] for row in rows if row["syntax"] == "ordinary"}
        ambiguous = {row["source_sha256"] for row in rows if row["syntax"] == "ambiguous_punctuation"}
        if not ordinary or len(ordinary | ambiguous) < 2:
            continue
        coverage["assessed_case_fields"] += 1
        observations = []
        for row in rows:
            other = ambiguous if row["syntax"] == "ordinary" else ordinary
            if other and (len(other) > 1 or row["source_sha256"] not in other):
                observations.append(row)
        if observations:
            case_id, field = group
            leads.append({"case_id": case_id, "field": field, "status": "apparent_normalization_agreement",
                          "normalized_value": next(iter(normalized_values)),
                          "observations": sorted(observations, key=_citation_order)})
    return {"schema_version": 1,
            "status": "assessed" if coverage["assessed_case_fields"] else "unavailable",
            "coverage": coverage, "leads": leads}
