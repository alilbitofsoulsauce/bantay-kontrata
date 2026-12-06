"""Versioned source evidence for staged PhilGEPS import snapshots.

The JSONL stores selected decoded cells, not the national input file. Legacy CSV
cells are retained as projected (possibly spreadsheet-escaped) values.
"""
from collections import Counter
from datetime import datetime, timezone
from hashlib import file_digest
import json
import re
from shutil import copy2

import pandas as pd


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


def load_observations(base, line_file, columns, files, read_csv, number_id):
    """Load authoritative observations when available, or bootstrap legacy data."""
    archive = base / OBSERVATIONS_FILE
    editions = {edition_key(entry): entry for entry in files}
    if len(editions) != len(files):
        raise ValueError("The base snapshot contains duplicate release editions.")
    records = []
    if archive.exists():
        with archive.open(encoding="utf-8") as handle:
            for line in handle:
                event = json.loads(line)
                edition = event["source_release"], event["source_sha256"]
                if edition not in editions:
                    raise ValueError("A source observation is missing its edition in the base manifest.")
                number = number_id(event["source_record_number"])
                if not number:
                    raise ValueError("A source observation is missing a valid source row number.")
                values = event["values"]
                if set(values) != set(columns) or not all(isinstance(v, str) for v in values.values()):
                    raise ValueError("A source observation has an unsupported field schema.")
                records.append((*edition, number, *(values[field] for field in columns)))
    else:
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
    expected = {key: entry["count"]["tagum_line_item_rows"] for key, entry in editions.items()}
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
                "case_ids": {
                    CASE_PREFIX[field]: f"philgeps:{CASE_PREFIX[field]}:{identifier}"
                    for field in CASE_PREFIX if (identifier := number_id(row[field]))
                },
                "publication_dates": {
                    field: date_from_source(row[field]) or None
                    for field in ("published_date", "award_published_date")
                },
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
