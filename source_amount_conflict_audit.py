"""Identify same-role recorded amounts that differ across decoded PhilGEPS files.

An audit lead concerns the cited cells only. This diagnostic does not resolve a
price, infer a revision or payment, or use the order of releases/imports.
"""
from collections import Counter, defaultdict
import re

from award_contract_period_audit import _citation_order
from award_notice_budget_audit import _centavos
from integration import BUYER
from refresh_official import NULLS
from source_amount_syntax_audit import _FIELDS, _ROLES, _case_id
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest


_COVERAGE = ("source_rows", "decoded_rows", "legacy_rows", "bound_case_fields",
             "ambiguous_case_fields", "assessed_case_fields", "unassessed_case_fields")


def _digits_order(value):
    return len(value), value


def _amount_cells(events, editions, coverage):
    """Validate the row manifest and emit bound, role-specific decoded cells."""
    manifest = _manifest(editions)
    counts, anchors = Counter(), set()
    national_counts, digest_rows = {}, defaultdict(dict)
    for (_, digest), (_, origin, _, national) in manifest.items():
        if (origin == _DECODED and national is not None
                and national_counts.setdefault(digest, national) != national):
            raise ValueError("Decoded aliases disagree on the file's national record count.")

    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid staged observation.")
        release, digest = key = _edition_key(event.get("source_release"), event.get("source_sha256"))
        number = event.get("source_record_number")
        if key not in manifest or not (isinstance(number, str) and re.fullmatch(r"[1-9][0-9]*", number)):
            raise ValueError("Observation has no matching edition or valid logical source row.")
        if (key, number) in anchors:
            raise ValueError("Duplicate edition-specific source row.")
        anchors.add((key, number))
        _, origin, stamp, national = manifest[key]
        if national is not None and _digits_order(number) > _digits_order(str(national)):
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
        cells = tuple(values.get(field) for field in _FIELDS)
        if not all(isinstance(cell, str) for cell in cells):
            raise ValueError("Missing or invalid monetary source cells.")
        if values["buyer"].strip().upper() != BUYER:
            raise ValueError("Observation buyer does not match the staged buyer.")
        if digest_rows[digest].setdefault(number, cells) != cells:
            raise ValueError("Same source digest and logical row have inconsistent decoded cells.")

        for kind, ref_field, field in _ROLES:
            ref = values[ref_field]
            case_id = _case_id(kind, ref)
            if ids.get(kind) != case_id:
                raise ValueError("Case identifier does not match its source cell.")
            if case_id:
                yield (case_id, field), release, digest, number, stamp, ref, values[field]

    for key, (expected, origin, _, _) in manifest.items():
        if counts[key] != expected:
            raise ValueError("Staged observation counts do not match the edition manifest.")
        if origin == _DECODED and len(digest_rows[key[1]]) != expected:
            raise ValueError("Release aliases for a source digest have inconsistent row coverage.")


def audit_source_amount_conflicts(events, editions):
    """Compare a single amount role, bound to its own exact identifier.

    Bound groups partition into ambiguous (any unsupported non-placeholder
    value or inconsistent amounts within a digest), assessed (ordinary positive
    amounts in at least two distinct digests), or otherwise unassessed. Missing
    cells never supply amounts. Release aliases retain their citations but do
    not count as additional comparisons.
    """
    coverage = dict.fromkeys(_COVERAGE, 0)
    by_digest, citations, ambiguous = defaultdict(dict), defaultdict(list), set()
    for group, release, digest, number, stamp, ref, raw in _amount_cells(events, editions, coverage):
        by_file = by_digest[group]  # Even a bound group with only missing cells belongs in coverage.
        if group in ambiguous:
            continue
        cents = _centavos(raw)
        if cents is None and raw.strip().casefold() in NULLS:
            continue
        if cents is None or by_file.setdefault(digest, cents) != cents:
            ambiguous.add(group)
            citations.pop(group, None)
            continue
        citations[group].append({
            "source_release": release, "source_sha256": digest, "source_record_number": number,
            "observed_at": stamp, "raw_reference": ref, "raw_value": raw, "amount_centavos": cents,
        })

    leads = []
    for group, by_file in sorted(by_digest.items()):
        if group in ambiguous or len(by_file) < 2:
            continue
        coverage["assessed_case_fields"] += 1
        amounts = set(by_file.values())
        if len(amounts) > 1:
            case_id, field = group
            leads.append({
                "case_id": case_id, "field": field, "status": "recorded_amount_disagreement",
                "values_centavos": sorted(amounts, key=_digits_order),
                "observations": sorted(citations[group], key=_citation_order),
            })

    coverage["bound_case_fields"] = len(by_digest)
    coverage["ambiguous_case_fields"] = len(ambiguous)
    coverage["unassessed_case_fields"] = len(by_digest) - len(ambiguous) - coverage["assessed_case_fields"]
    return {"schema_version": 1, "status": "assessed" if coverage["assessed_case_fields"] else "unavailable",
            "coverage": coverage, "leads": leads}
