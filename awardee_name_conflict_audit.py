"""Compare the text of the Awardee Organization Name cell on an exact PhilGEPS award.

Names are not supplier identifiers. A lead reports differing recorded text across
files, not different suppliers, a substitution, an amendment or wrongdoing.
"""
from collections import Counter, defaultdict
import re
import unicodedata

from award_contract_period_audit import _award, _citation_order
from integration import BUYER
from refresh_official import NULLS
from tender_closing_clock_audit import _DECODED, _LEGACY, _edition_key, _manifest


_FIELDS = ("buyer", "award_reference", "bid_reference", "awardee")
_COVERAGE = ("source_rows", "decoded_rows", "legacy_rows", "unusable_award_rows",
             "bound_awards", "ambiguous_awards", "assessed_awards", "unassessed_awards")
# Match producer payee placeholders as well as the producer's missing tokens.
_MISSING = NULLS | {"none", "not applicable", "not available", "not awarded", "not yet awarded",
                    "pending", "unknown", "tbd", "to be determined"}
# Whole-cell dotted/slash variants only: never suppress initials in longer names.
_ABSENCE_VARIANT = re.compile(r"(?:n *\. *a|t *\. *b *\. *d|n */ *a)(?: *\.)?")
_SEPARATORS = str.maketrans({",": " ", ".": " "})
_UNSUPPORTED = object()


def _name_key(raw):
    """Return a text key, None (missing), or _UNSUPPORTED (veto the award).

    Use canonical Unicode composition and casefold; replace only ASCII commas
    and periods with spaces, then collapse whitespace. Retain diacritics, word
    order, legal suffixes and all other punctuation. Never fuzzy-match names.
    """
    if any(unicodedata.category(c) in {"Cc", "Cf", "Cs"} and not c.isspace() for c in raw):
        return _UNSUPPORTED
    folded = unicodedata.normalize("NFC", unicodedata.normalize("NFC", raw).casefold())
    literal = " ".join(folded.split())
    if literal in _MISSING or _ABSENCE_VARIANT.fullmatch(literal):
        return None
    key = " ".join(folded.translate(_SEPARATORS).split())
    if not any(c.isalpha() for c in key):
        return _UNSUPPORTED  # Never interpret a non-missing punctuation-only cell as a name.
    return None if key in _MISSING else key


def _digits_order(value):
    return len(value), value


def _rows(events, editions, coverage):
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
            raise ValueError("Missing or invalid awardee-name source cells.")
        buyer, raw_award, raw_bid, raw_name = cells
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
        yield award, release, digest, number, stamp, raw_award, raw_name

    for key, (expected, origin, _, _) in manifest.items():
        if counts[key] != expected:
            raise ValueError("Staged observation counts do not match the edition manifest.")
        if origin == _DECODED and len(digest_rows[key[1]]) != expected:
            raise ValueError("Release aliases for a source digest have inconsistent row coverage.")


def audit_awardee_name_conflicts(events, editions):
    """Require two distinct digests with internally coherent usable name text.

    Count each bound award exactly once as ambiguous, assessed, or unassessed.
    Missing cells add no name. Any unsupported nonmissing cell or competing
    keys in one digest veto the award. Keep all contributing raw citations
    (including release aliases); do not infer entity identity or chronology.
    """
    coverage = dict.fromkeys(_COVERAGE, 0)
    keys, citations, ambiguous = defaultdict(dict), defaultdict(list), set()
    for award, release, digest, number, stamp, ref, name in _rows(events, editions, coverage):
        by_file = keys[award]  # Bind even if every name is missing.
        if award in ambiguous:
            continue
        key = _name_key(name)
        if key is None:
            continue
        if key is _UNSUPPORTED or by_file.setdefault(digest, key) != key:
            ambiguous.add(award)
            citations.pop(award, None)
            continue
        citations[award].append({
            "source_release": release, "source_sha256": digest, "source_record_number": number,
            "observed_at": stamp, "raw_award_reference": ref, "raw_awardee": name, "comparison_key": key,
        })

    leads = []
    for award in sorted(keys, key=_digits_order):
        by_file = keys[award]
        if award in ambiguous or len(by_file) < 2:
            continue
        coverage["assessed_awards"] += 1
        names = sorted(set(by_file.values()))
        if len(names) > 1:
            leads.append({
                "case_id": f"philgeps:award:{award}", "field": "awardee",
                "status": "recorded_awardee_name_disagreement", "comparison_keys": names,
                "observations": sorted(citations[award], key=_citation_order),
            })
    coverage["bound_awards"] = len(keys)
    coverage["ambiguous_awards"] = len(ambiguous)
    coverage["unassessed_awards"] = len(keys) - len(ambiguous) - coverage["assessed_awards"]
    return {"schema_version": 1, "status": "assessed" if coverage["assessed_awards"] else "unavailable",
            "coverage": coverage, "leads": leads}
