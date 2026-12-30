"""Versioned source evidence for staged PhilGEPS import snapshots.

The JSONL stores selected decoded cells, not the national input file. Legacy CSV
cells are retained as projected (possibly spreadsheet-escaped) values.
"""
from collections import Counter
from datetime import datetime, timezone
from hashlib import file_digest
import json
import math
import re
from shutil import copy2
import stat

import pandas as pd

from tender_closing_clock_audit import _DECODED, _edition_key, _manifest


OBSERVATIONS_FILE = "source_observations.jsonl"
DISAGREEMENTS_FILE = "source_disagreements.json"
EXCLUSIONS_FILE = "scoring_exclusions.json"
ASSETS_FILE = "evidence_assets.json"
SOURCE_FIELDS = ["source_release", "source_sha256", "source_record_number"]
CURATED_ASSETS = {
    "README.md": "historical_documentation",
    "evidence_cases.json": "historical_case_packets",
    "tagum_2025_prototype_award_links.csv": "needs_revalidation",
    "tagum_philgeps_verified_abstracts.csv": "historical_document_observations",
    "tagum_verified_abstract_award_links.csv": "needs_revalidation",
    "tagum_dpwh_flood_matches.csv": "carried_forward_unchanged",
}
CASE_PREFIX = {"bid_reference": "tender", "award_reference": "award"}


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def write_json(path, value):
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")


def sha256(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def edition_key(entry):
    return entry["release"], entry["source_sha256"]


def parse_evidence_object(raw):
    """Read one unambiguous JSON object, including any nested metadata."""
    def object_fields(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate field in source evidence JSON.")
            result[key] = value
        return result

    def finite_number(token):
        value = float(token)
        if not math.isfinite(value):
            raise ValueError("Non-finite number in source evidence JSON.")
        return value

    result = json.loads(raw, object_pairs_hook=object_fields,
                        parse_constant=finite_number, parse_float=finite_number)
    if not isinstance(result, dict):
        raise ValueError("Expected a source evidence JSON object.")
    return result


def _case_and_publication(values, number_id, date_from_source):
    return {
        "case_ids": {
            kind: f"philgeps:{kind}:{identifier}"
            for field, kind in CASE_PREFIX.items() if (identifier := number_id(values[field]))
        },
        "publication_dates": {
            field: date_from_source(values[field]) or None
            for field in ("published_date", "award_published_date")
        },
    }


def load_observations(base, line_file, columns, provenance, read_csv, number_id, date_from_source):
    """Load the observation archive; only legacy projected bases may bootstrap from CSV."""
    files = provenance.get("files")
    if not isinstance(files, list):
        raise ValueError("The base manifest has no edition list.")
    archive = base / OBSERVATIONS_FILE
    records = []
    try:
        archive_stat = archive.lstat()
    except FileNotFoundError:
        archive_stat = None
    if archive_stat is not None:
        if (not stat.S_ISREG(archive_stat.st_mode)
                or getattr(archive_stat, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("The base source observation archive must be a regular file, not a link.")
        version = provenance.get("evidence_schema_version")
        if type(version) is not int or version != 1 or not files:
            raise ValueError("The source observation archive requires a supported, versioned manifest.")
        metadata = _manifest(files)
        # Only decoded editions can be compared across release aliases. Legacy
        # projected cells may differ (CSV escaping) even with the same file digest.
        decoded = Counter(key[1] for key, (_, origin, _, _) in metadata.items() if origin == _DECODED)
        aliases = {digest: {} for digest, count in decoded.items() if count > 1}
        fields = {*SOURCE_FIELDS, "observed_at", "value_origin", "case_ids", "publication_dates", "values"}
        value_fields = set(columns)
        with archive.open(encoding="utf-8") as handle:
            for line in handle:
                event = parse_evidence_object(line)
                if event.keys() != fields:
                    raise ValueError("A source observation has an unsupported event schema.")
                edition = _edition_key(event["source_release"], event["source_sha256"])
                if edition not in metadata:
                    raise ValueError("A source observation is missing its edition in the base manifest.")
                _, origin, stamp, national = metadata[edition]
                if event["value_origin"] != origin or event["observed_at"] != stamp:
                    raise ValueError("A source observation does not match its edition provenance.")
                number = event["source_record_number"]
                if not isinstance(number, str) or not re.fullmatch(r"[1-9][0-9]*", number):
                    raise ValueError("A source observation is missing a valid source row number.")
                if national is not None and (len(number), number) > (len(str(national)), str(national)):
                    raise ValueError("A source observation exceeds its edition's source row count.")
                values = event["values"]
                if (not isinstance(values, dict) or values.keys() != value_fields
                        or not all(isinstance(v, str) for v in values.values())):
                    raise ValueError("A source observation has an unsupported field schema.")
                derived = _case_and_publication(values, number_id, date_from_source)
                if any(event[field] != expected for field, expected in derived.items()):
                    raise ValueError("A source observation's derived metadata does not match its cells.")
                cells = tuple(values[field] for field in columns)
                if origin == _DECODED and edition[1] in aliases:
                    rows = aliases[edition[1]]
                    if rows.setdefault(number, cells) != cells:
                        raise ValueError("Decoded release aliases disagree on a source row.")
                records.append((*edition, number, *cells))
        for (_, digest), (count, origin, _, _) in metadata.items():
            if origin == _DECODED and digest in aliases and len(aliases[digest]) != count:
                raise ValueError("Decoded release aliases have different source row coverage.")
    else:
        # Export escaping is lossy (e.g. -x and '-x have the same CSV spelling).
        # An edition checksum or logical row cannot recover the decoded cell.
        if "evidence_schema_version" in provenance or any(
            entry.get("value_origin", "legacy_csv_projection") != "legacy_csv_projection"
            for entry in files
        ):
            raise ValueError(
                "The base snapshot requires source_observations.jsonl; "
                "projected CSV cannot replace the source observation archive."
            )
        by_release = {}
        for entry in files:
            release, digest = edition_key(entry)
            if release in by_release:
                raise ValueError("Multiple editions require the source observation archive.")
            by_release[release] = digest
        for row in read_csv(base / line_file).to_dict("records"):
            release = row["source_release"]
            if release not in by_release:
                raise ValueError(f"The base manifest is missing release {release}.")
            number = number_id(row["source_record_number"])
            if not number:
                raise ValueError("A legacy observation is missing a valid source row number.")
            records.append((release, by_release[release], number, *(row[field] for field in columns)))
    frame = pd.DataFrame(records, columns=[*SOURCE_FIELDS, *columns])
    if frame.duplicated(SOURCE_FIELDS).any():
        raise ValueError("The base snapshot repeats an edition-specific source row.")
    expected = {edition_key(entry): entry["count"]["tagum_line_item_rows"] for entry in files}
    if Counter(zip(frame.source_release, frame.source_sha256)) != expected:
        raise ValueError("The base observation counts do not match the edition manifest.")
    return frame


def write_observations(path, rows, columns, files, number_id, date_from_source):
    editions = {edition_key(entry): entry for entry in files}
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows.to_dict("records"):
            edition = editions[(row["source_release"], row["source_sha256"])]
            event = {
                **{field: row[field] for field in SOURCE_FIELDS},
                "observed_at": edition.get("observed_at"),
                "value_origin": edition.get("value_origin", "legacy_csv_projection"),
                **_case_and_publication(row, number_id, date_from_source),
                "values": {field: row[field] for field in columns},
            }
            handle.write(json.dumps(event, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")


def disagreement_records(raw, ready, fields, key):
    """Return disputed values with all edition/row anchors; never select a winner."""
    records = []
    scoped = ready.loc[ready[key].ne("")]
    counts = scoped[[key, *fields]].replace("", pd.NA).groupby(key)[fields].nunique().gt(1)
    disputed = counts.loc[counts.any(axis=1)]
    for identifier, group in scoped.loc[scoped[key].isin(disputed.index)].groupby(key, sort=True):
        for field in disputed.columns[disputed.loc[identifier]]:
            by_value = {}
            for value, subset in group.loc[group[field].ne("")].groupby(field, sort=True):
                by_value[value] = [
                    {**{name: row[name] for name in SOURCE_FIELDS}, "raw_value": row[field]}
                    for row in raw.loc[subset.index].to_dict("records")
                ]
            if len(by_value) > 1:
                records.append({
                    "case_id": f"philgeps:{CASE_PREFIX[key]}:{identifier}",
                    "field": field,
                    "status": "unresolved",
                    "values": [
                        {"normalized_value": value, "observations": observations}
                        for value, observations in by_value.items()
                    ],
                })
    return records


def stage_curated_assets(base, official):
    assets = []
    for filename, status in CURATED_ASSETS.items():
        original = base / filename
        if original.is_file():
            copy2(original, official / filename)
            asset = {"path": filename, "status": status, "sha256": sha256(official / filename)}
            if status == "historical_case_packets":
                asset["applicability_to_staged_observations"] = "not_revalidated"
            assets.append(asset)
        else:
            assets.append({"path": filename, "status": "not_observed_in_input"})
    write_json(official / ASSETS_FILE, {"schema_version": 1, "assets": assets})
