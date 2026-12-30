"""Stage a new or corrected PS-PhilGEPS quarterly CSV for the Tagum pilot."""

import argparse
from collections import Counter
import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
from shutil import copy2
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

import pandas as pd

from integration import BUYER, ROOT, TENDER_LOOKUP, build_integrated_data, read_csv
from source_observations import (
    DISAGREEMENTS_FILE, EXCLUSIONS_FILE, OBSERVATIONS_FILE, SOURCE_FIELDS,
    disagreement_records, edition_key, load_observations, parse_evidence_object, sha256, stage_curated_assets,
    utc_now, write_json, write_observations,
)


COLUMNS = {
    "Procuring Entity (PE)": "buyer",
    "Region": "buyer_region",
    "Province": "buyer_province",
    "City/Municipality": "buyer_city",
    "Bid Reference No.": "bid_reference",
    "Solicitation No.": "solicitation_number",
    "Notice Title": "notice_title",
    "Classification": "classification",
    "Procurement Mode": "procurement_mode",
    "Business Category": "business_category",
    "Procurement Category": "procurement_category",
    "Funding Source": "funding_source",
    "Funding Instrument": "funding_instrument",
    "Applicable Procurement Rules": "applicable_procurement_rules",
    "Approved Budget of the Contract": "approved_budget_php",
    "Published Date": "published_date",
    "Closing Date": "closing_date",
    "Area of Delivery": "area_of_delivery",
    "Contract Duration": "contract_duration",
    "Delivery Period": "delivery_period",
    "Calendar Type": "calendar_type",
    "Line Item No": "line_item_number",
    "Item Name": "item_name",
    "Quantity": "quantity",
    "UOM": "unit_of_measure",
    "Item Budget": "item_budget_php",
    "Bid Notice Status": "bid_notice_status",
    "Award Reference No.": "award_reference",
    "Award Title": "award_title",
    "Published Date(Award)": "award_published_date",
    "Award Date": "award_date",
    "Contract Amount": "contract_amount_php",
    "Award Notice Status": "award_notice_status",
    "Notice to Proceed Date": "notice_to_proceed_date",
    "Contract Effectivity Date": "contract_effectivity_date",
    "Contract End Date": "contract_end_date",
    "Awardee Organization Name": "awardee",
}
HEADER_ALIASES = {
    "Funding Source": "Source of Funds",
    "Area of Delivery": "Area of Delivery/Project Location",
}
OPTIONAL_COLUMNS = {
    "Solicitation No.", "Business Category", "Procurement Category", "Applicable Procurement Rules",
    "Contract Duration", "Delivery Period", "Calendar Type",
}

TENDER_FIELDS = [
    "buyer", "solicitation_number", "notice_title", "classification", "business_category",
    "procurement_category", "procurement_mode", "funding_source", "funding_instrument",
    "applicable_procurement_rules", "approved_budget_php", "published_date", "closing_date",
    "area_of_delivery", "contract_duration", "delivery_period", "calendar_type", "bid_notice_status",
]
AWARD_FIELDS = [
    "buyer", "bid_reference", "notice_title", "award_title", "awardee", "award_date",
    "award_published_date", "contract_amount_php", "approved_budget_php", "classification",
    "business_category", "procurement_mode", "award_notice_status", "notice_to_proceed_date",
    "contract_effectivity_date", "contract_end_date",
]
NULLS = {"", "null", "na", "n/a", "-"}


def clean(value):
    if pd.isna(value):
        return ""
    result = str(value).strip()
    return "" if result.casefold() in NULLS else result


def number_id(value):
    value = clean(value)
    return str(int(value)) if value.isascii() and value.isdecimal() and int(value) > 0 else ""


def money(value):
    value = clean(value).replace(",", "").replace("₱", "").strip()
    if not value:
        return ""
    try:
        pay = Decimal(value)
        if pay.is_finite() and pay > 0:
            return str(pay.quantize(Decimal("0.01")))
    except InvalidOperation:
        pass
    return ""


def date_from_source(raw):
    value = clean(raw)
    match = re.match(r"^(\d{1,2}/\d{1,2}/\d{4})(?=$|\s)", value)
    try:
        return datetime.strptime(match.group(1), "%d/%m/%Y").date().isoformat() if match else ""
    except ValueError:
        return ""


def normalized_fields(raw):
    normalized = raw.map(clean)
    normalized["buyer"] = normalized.buyer.str.upper()
    for field in ("bid_reference", "award_reference"):
        normalized[field] = normalized[field].map(number_id)
    for field in ("approved_budget_php", "contract_amount_php"):
        normalized[field] = normalized[field].map(money)
    for field in (
        "published_date", "closing_date", "award_date", "award_published_date",
        "notice_to_proceed_date", "contract_effectivity_date", "contract_end_date",
    ):
        normalized[field] = normalized[field].map(date_from_source)
    return normalized


def summarize(rows, key, fields):
    collected = []
    for label, group in rows.loc[rows[key].ne("")].groupby(key, sort=True):
        record = {key: label}
        conflicts = []
        for field in fields:
            values = sorted(set(group[field]) - {""})
            if len(values) > 1:
                conflicts.append(field)
            record[field] = values[0] if len(values) == 1 else ""
        record["source_releases"] = "|".join(sorted(set(group.source_release)))
        record["source_line_item_count"] = len(group)
        record["fields_with_conflicting_values"] = "|".join(conflicts)
        collected.append(record)
    return pd.DataFrame(collected, columns=[
        key, *fields, "source_releases", "source_line_item_count", "fields_with_conflicting_values",
    ])


INVALID_UTF8 = re.compile(r"[\udc80-\udcff]+")
LINE_FILE = "tagum_philgeps_line_items.csv"
COVERAGE_START = "2024-01-01"
SNAPSHOT_INPUTS = ("tagum_awards.csv", "tagum_barangays.geojson", "tagum_dpwh.csv", "provenance.json")


def source_release(path, quarter, source_page):
    """Read only the verified buyer's rows, retaining their source record numbers."""
    before = path.stat()
    digest = sha256(path)
    with path.open(encoding="utf-8-sig", errors="surrogateescape", newline="") as source:
        first = source.readline()
        delimiter = "\t" if first.count("\t") > first.count(",") else ","
        source.seek(0)
        reader = csv.reader(source, delimiter=delimiter, strict=True)
        header = next(reader, [])
        if len(set(header)) != len(header):
            raise ValueError(f"{quarter} has repeated column names.")
        positions = []
        unavailable_columns = []
        for field in COLUMNS:
            source_field = field if field in header else HEADER_ALIASES.get(field)
            if source_field in header:
                positions.append(header.index(source_field))
            elif field in OPTIONAL_COLUMNS:
                positions.append(None)
                unavailable_columns.append(COLUMNS[field])
            else:
                raise ValueError(f"{quarter} is missing a required column: {field}.")
        buyer_index = positions[0]
        stats = Counter()
        rows = []
        for record_number, record in enumerate(reader, 1):
            stats["national_records"] += 1
            if len(record) != len(header):
                stats["wrong_number_of_columns"] += 1
                if len(record) > buyer_index and record[buyer_index].strip().upper() == BUYER:
                    raise ValueError(f"{quarter} source record {record_number} has an invalid column count.")
                continue
            if record[buyer_index].strip().upper() != BUYER:
                continue
            cells = [record[j] if j is not None else "" for j in positions]
            for i, value in enumerate(cells):
                if INVALID_UTF8.search(value):
                    stats["tagum_cells_with_windows_encoding_fallback"] += 1
                    cells[i] = INVALID_UTF8.sub(
                        lambda match: match[0].encode("utf-8", "surrogateescape").decode("cp1252", errors="replace"),
                        value,
                    )
            rows.append([quarter, digest, str(record_number), *cells])
    after = path.stat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
        after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns,
    ):
        raise ValueError(f"{quarter} input changed during import. Download a stable copy and retry.")
    if not rows:
        raise ValueError(f"{quarter} contains no records for {BUYER}. Check the downloaded release.")
    columns = [*SOURCE_FIELDS, *COLUMNS.values()]
    stats["tagum_line_item_rows"] = len(rows)
    metadata = {
        "release": quarter, "filename": path.name, "download_page": source_page,
        "source_sha256": digest, "source_bytes": after.st_size, "raw_field_count": len(header),
        "observed_at": utc_now(), "source_published_at": None, "value_origin": "decoded_source_cells",
        "unavailable_optional_fields": unavailable_columns,
        "character_encoding": "UTF-8 with Windows-1252 fallback for invalid UTF-8 bytes in selected cells",
        "column_separator": "tab" if delimiter == "\t" else "comma", "count": dict(stats),
    }
    return pd.DataFrame(rows, columns=columns), metadata


TENDER_REQUIRED = ("published_date", "closing_date", "approved_budget_php", "procurement_mode", "classification")
AWARD_REQUIRED = ("award_date", "contract_amount_php", "awardee")
TENDER_FILE = "tagum_philgeps_tenders.csv"
AWARD_FILE = "tagum_philgeps_awards.csv"


def segregate(raw, ready, fields, key, required, date_field, case_kind):
    """Keep old records out of scope; retain and identify anything unsafe to score."""
    summary = summarize(ready.drop_duplicates(["source_release", *COLUMNS.values()]), key, fields)
    invalid_by_id = {}
    for field in required:
        invalid = raw[field].map(clean).ne("") & ready[field].eq("")
        invalid_by_id[field] = set(ready.loc[invalid, key])
    dated = set(ready.loc[ready[date_field].ne(""), key])
    recent = set(ready.loc[ready[date_field].ge(COVERAGE_START), key])
    excluded = []
    kept = []
    for row in summary.to_dict("records"):
        identifier = row[key]
        if identifier in dated and identifier not in recent and identifier not in invalid_by_id[date_field]:
            continue
        conflicts = set(row["fields_with_conflicting_values"].split("|"))
        reasons = {}
        for field in required:
            if field in conflicts:
                reasons[field] = "unresolved_disagreement"
            elif identifier in invalid_by_id[field]:
                reasons[field] = "invalid_source_value"
            elif not row[field]:
                reasons[field] = "not_observed_in_extract"
        if case_kind == "tender" and not reasons and row["closing_date"] <= row["published_date"]:
            reasons["closing_date"] = "non_positive_notice_window"
        if reasons:
            excluded.append({
                "case_id": f"philgeps:{case_kind}:{identifier}",
                "official_reference": identifier,
                "kind": case_kind,
                "reasons": reasons,
            })
        else:
            kept.append(identifier)
    return summary.loc[summary[key].isin(kept)].copy(), excluded


def identifier_tables(line_items):
    ready = normalized_fields(line_items)
    tenders, excluded_tenders = segregate(
        line_items, ready, TENDER_FIELDS, "bid_reference", TENDER_REQUIRED, "published_date", "tender",
    )
    tenders["official_notice_link"] = TENDER_LOOKUP + tenders.bid_reference
    awards, excluded_awards = segregate(
        line_items, ready, AWARD_FIELDS, "award_reference", AWARD_REQUIRED, "award_date", "award",
    )
    available = set(tenders.bid_reference)
    withheld_awards = {item["official_reference"] for item in excluded_awards}
    bidrefs_by_award = {
        identifier: sorted(set(group.bid_reference) - {""})
        for identifier, group in ready.loc[ready.award_reference.ne("")].groupby("award_reference", sort=True)
    }
    incomplete = {
        reference
        for identifier in withheld_awards for reference in bidrefs_by_award.get(identifier, [])
        if reference in available
    }
    # An unidentifiable row cannot create an award, but its own awardee and
    # stated contract amount can make the observed sum for this tender partial.
    # Never borrow an awardee, amount, or bid identity from another row.
    payees = ready.awardee.str.casefold()
    has_payee = payees.str.contains(r"[^\W\d_]") & ~payees.isin({
        "none", "not applicable", "not available", "not awarded", "not yet awarded",
        "pending", "unknown", "tbd", "to be determined",
    })
    # Do not treat an arbitrary string accepted by money()'s comma removal
    # as positive evidence. Only ordinary peso amounts at cent precision qualify.
    stated_amount = line_items.contract_amount_php.map(clean).str.fullmatch(
        r"(?:₱\s*)?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,2})?"
    ) & ~ready.contract_amount_php.isin(("", "0.00"))
    unidentified = (
        ready.award_reference.eq("") & ready.bid_reference.isin(available)
        & (ready.award_date.eq("") | ready.award_date.ge(COVERAGE_START))
        & has_payee & stated_amount
    )
    incomplete.update(ready.loc[unidentified, "bid_reference"])
    observed_ref = line_items.bid_reference.map(clean)
    invalid_ref = ~observed_ref.isin(("", "0")) & ready.bid_reference.eq("")
    invalid_link_awards = set(ready.loc[invalid_ref, "award_reference"])
    unavailable_links = []
    for row in awards.itertuples():
        candidates = bidrefs_by_award[row.award_reference]
        if len(candidates) > 1:
            status = "unresolved_disagreement"
        elif row.award_reference in invalid_link_awards:
            status = "invalid_source_value"
        elif candidates and candidates[0] not in available:
            status = "tender_not_in_scoring_projection"
        else:
            continue
        incomplete.update(available.intersection(candidates))
        unavailable_links.append({
            "award_case_id": f"philgeps:award:{row.award_reference}",
            "candidate_tender_case_ids": [f"philgeps:tender:{value}" for value in candidates],
            "status": status,
        })
        awards.at[row.Index, "bid_reference"] = ""
    tenders["award_aggregate_status"] = tenders.bid_reference.map(
        lambda value: "incomplete_due_to_unresolved_awards" if value in incomplete else "not_assessed"
    )
    disagreements = disagreement_records(line_items, ready, TENDER_FIELDS, "bid_reference")
    disagreements += disagreement_records(line_items, ready, AWARD_FIELDS, "award_reference")
    exclusions = {
        "schema_version": 1,
        "excluded_cases": excluded_tenders + excluded_awards,
        "withheld_award_links": unavailable_links,
        "incomplete_award_aggregates": [f"philgeps:tender:{value}" for value in sorted(incomplete)],
    }
    return tenders, awards, disagreements, exclusions


def write_csv(frame, path):
    safe = frame.copy()
    for field in safe.select_dtypes(include=["string", "object"]):
        safe[field] = safe[field].str.replace(r"^(?=\s*[=+\-@\t\r\n])", "'", regex=True)
    safe.to_csv(path, index=False)


def _check_decoded_replay(current, incoming, files, key, columns):
    """If these exact bytes are supplied again, compare all selected decoded rows."""
    matching = next((
        release for (release, digest), entry in files.items()
        if digest == key[1] and entry.get("value_origin") == "decoded_source_cells"
    ), None)
    if matching is None:
        return  # Projected legacy cells are not an original decode.
    # load_observations already checked all decoded aliases for this digest.
    rows = current.loc[current.source_release.eq(matching) & current.source_sha256.eq(key[1])]
    fields = ["source_record_number", *columns]
    def ordered(frame):
        return frame.loc[:, fields].sort_values("source_record_number", ignore_index=True)
    if not ordered(rows).equals(ordered(incoming)):
        raise ValueError("The supplied extract disagrees with its archived decoded source rows.")


def write_snapshot(base_data, source_path, quarter, source_page, destination):
    if not re.fullmatch(r"20[0-9]{2}Q[1-4]", quarter):
        raise ValueError("Use a release label such as 2026Q3.")
    parsed_url = urlparse(source_page)
    if parsed_url.scheme != "https" or not parsed_url.hostname or parsed_url.username or parsed_url.password:
        raise ValueError("Supply the public HTTPS download page for this release.")
    if destination.exists():
        raise ValueError(f"Choose a new output directory. {destination} already exists.")
    base_official = base_data / "official"
    provenance = parse_evidence_object((base_official / "provenance.json").read_text(encoding="utf-8"))
    columns = list(COLUMNS.values())
    current = load_observations(
        base_official, LINE_FILE, columns, provenance, read_csv, number_id, date_from_source,
    )
    incoming, metadata = source_release(source_path, quarter, source_page)
    files = {edition_key(item): item for item in provenance["files"]}
    key = edition_key(metadata)
    _check_decoded_replay(current, incoming, files, key, columns)
    repeated = key in files
    if repeated:
        line_items = current
    else:
        files[key] = metadata
        line_items = pd.concat([current, incoming], ignore_index=True)
    line_items = line_items.sort_values(
        SOURCE_FIELDS,
        key=lambda field: field.astype(int) if field.name == "source_record_number" else field,
        kind="stable", ignore_index=True,
    )
    tenders, awards, disagreements, exclusions = identifier_tables(line_items)
    if tenders.empty or awards.empty:
        raise ValueError("The staged extract has an empty score-eligible tender or award table.")
    provenance["files"] = [files[key] for key in sorted(files)]
    provenance["evidence_schema_version"] = 1
    provenance["same_quarter_edition_policy"] = "retain_all_no_inferred_supersession"

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".tagum-staging-", dir=destination.parent) as temporary:
        stage = Path(temporary) / "data"
        official = stage / "official"
        official.mkdir(parents=True)
        for filename in SNAPSHOT_INPUTS:
            copy2(base_data / filename, stage / filename)
        stage_curated_assets(base_official, official)
        for frame, filename in [(line_items, LINE_FILE), (tenders, TENDER_FILE), (awards, AWARD_FILE)]:
            write_csv(frame, official / filename)
        write_observations(
            official / OBSERVATIONS_FILE, line_items, columns, provenance["files"], number_id, date_from_source,
        )
        write_json(official / DISAGREEMENTS_FILE, {"schema_version": 1, "disagreements": disagreements})
        write_json(official / EXCLUSIONS_FILE, exclusions)
        write_json(official / "provenance.json", provenance)
        counts = {
            "included_tagum_source_rows": len(line_items),
            "staged_release": quarter,
            "staged_source_sha256": metadata["source_sha256"],
            "exact_edition_already_present": repeated,
            "release_editions": len(files),
            "release_quarters_with_multiple_editions": sorted(
                release for release, count in Counter(release for release, _ in files).items() if count > 1
            ),
            "unresolved_field_disagreements": len(disagreements),
            "scoring_excluded_tenders": sum(item["kind"] == "tender" for item in exclusions["excluded_cases"]),
            "scoring_excluded_awards": sum(item["kind"] == "award" for item in exclusions["excluded_cases"]),
            "withheld_award_tender_links": len(exclusions["withheld_award_links"]),
            "tenders_with_incomplete_award_aggregates": len(exclusions["incomplete_award_aggregates"]),
            "award_coverage_note": "Not observed in this extract does not mean the award did not occur.",
            **build_integrated_data(stage).counts,
        }
        write_json(official / "coverage.json", counts)
        stage.rename(destination)
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-data", type=Path, default=ROOT / "data")
    parser.add_argument("--input", type=Path, required=True, help="Unmodified official quarterly download")
    parser.add_argument("--release", required=True, help="Publisher's release quarter, such as 2026Q3")
    parser.add_argument("--source-page", required=True, help="Public HTTPS URL where the file is available")
    parser.add_argument("--output", type=Path, required=True, help="New directory for the staged sources")
    args = parser.parse_args()
    try:
        result = write_snapshot(args.base_data, args.input, args.release, args.source_page, args.output)
    except (ValueError, OSError, csv.Error) as error:
        parser.exit(2, f"Staging stopped. {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
