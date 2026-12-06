"""Inventory previously captured Tagum mPhilGEPS Former Opportunities fixtures, offline.

This is a bounded source-routing inventory, not a portal client, quarterly CSV
importer, publication-time archive, model input or fresh validation cohort.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any

from stage_philgeps_sources import is_city, ref, save


SOURCE_PAGE = "https://philgeps.gov.ph/Indexes/getFormerOpportunities"
NOTICE_URL = "https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/"
AMENDMENT_URL = "https://philgeps.gov.ph/Indexes/tender_corr_details/"
VIEW_MORE_URL = "https://philgeps.gov.ph/Indexes/viewMoreFormerTenders"
DISPLAY_STATUSES = {"Closed", "Failed"}
PH_ZONE = "Asia/Manila"
PH_OFFSET = timezone(timedelta(hours=8))
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
MAX_BYTES = 1024 * 1024
MAX_ROWS = 2000
MAX_CAPTURES = 16
MAX_WINDOW_DAYS = 31
FORMAT = "bantay-kontrata-modern-bulletin-inventory-v1"
REQUIRED_KEYS = {
    "schema_version", "purpose", "source_system", "source_page", "observed_at_minute",
    "time_zone", "query", "coverage", "row_count", "detail_pages_individually_checked",
    "unblinded_exclusions", "rows",
}
OPTIONAL_KEYS = {"amendment_example", "window_rationale", "listing_navigation", "detail_route_example"}
QUERY_KEYS = {"agency_name", "publish_date_from", "publish_date_to", "other_filters"}
ROW_KEYS = {
    "notice_reference", "detail_url", "notice_title", "procurement_mode", "classification",
    "agency_name", "publish_date", "portal_closing", "status",
}
AMENDMENT_EVENTS = {
    "original_bid_forms_available_until", "original_submission_deadline", "original_opening",
    "supplement_document_publication", "amended_submission_deadline", "amended_opening",
}
AMENDMENT_TEXT = {
    "purpose", "control_number_raw", "pr_number_in_notice", "abc_php", "lot_type",
    "supplement_status", "distinction",
}


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Repeated field in capture JSON.")
        result[key] = value
    return result


def _bad_constant(_value: str) -> None:
    raise ValueError("Non-finite JSON values are not allowed.")


def _object(value: Any, required: set[str], optional: set[str], label: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not required <= value.keys() <= required | optional:
        raise ValueError(f"{label} fields do not match the capture schema.")
    return value


def _text(value: Any, label: str, maximum: int = 1200) -> str:
    if (
        not isinstance(value, str) or not value.strip() or len(value) > maximum
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value)
    ):
        raise ValueError(f"{label} is missing or invalid.")
    return value


def _reference(value: Any) -> str:
    if not isinstance(value, str) or ref(value) != value:
        raise ValueError("Invalid notice reference; expected a positive ASCII decimal string.")
    return value


def _reference_list(value: Any, label: str, refs: set[str]) -> list[str]:
    if not isinstance(value, list) or len(value) > MAX_ROWS:
        raise ValueError(f"{label} should be a bounded reference list.")
    result = [_reference(item) for item in value]
    if len(result) != len(set(result)) or not set(result) <= refs:
        raise ValueError(f"{label} names a duplicate or unknown notice reference.")
    return sorted(result)


def _printed_date(value: Any) -> date:
    printed = _text(value, "Printed bulletin date", 11)
    match = re.fullmatch(r"([0-9]{2})-([A-Za-z]{3})-([0-9]{4})", printed)
    if not match or match[2] not in MONTHS:
        raise ValueError("Printed bulletin dates must use DD-Mon-YYYY.")
    return date(int(match[3]), MONTHS.index(match[2]) + 1, int(match[1]))


def _printed_close(value: Any) -> datetime:
    printed = _text(value, "Displayed portal close", 20)
    match = re.fullmatch(r"(.{11}) ([0-9]{2}):([0-9]{2}) (AM|PM)", printed)
    if not match or not 1 <= int(match[2]) <= 12:
        raise ValueError("Displayed portal close must include the printed local date and time.")
    hour = int(match[2]) % 12 + (12 if match[4] == "PM" else 0)
    return datetime.combine(_printed_date(match[1]), time(hour, int(match[3]), tzinfo=PH_OFFSET))


def _local_timestamp(value: Any, label: str, *, allow_seconds: bool = False) -> datetime:
    pattern = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}"
    precision = r"(?::[0-9]{2})?" if allow_seconds else ""
    if not isinstance(value, str) or not re.fullmatch(pattern + precision + r"\+08:00", value):
        raise ValueError(f"{label} must have the declared ISO time precision and +08:00 offset.")
    return datetime.fromisoformat(value)


def _amendment(value: Any, checked: set[str]) -> dict[str, Any]:
    raw = _object(
        value, AMENDMENT_TEXT | AMENDMENT_EVENTS | {"notice_reference", "amendment_source", "supplement_number"},
        set(), "Amendment example",
    )
    reference = _reference(raw["notice_reference"])
    if reference not in checked or raw["amendment_source"] != AMENDMENT_URL + reference:
        raise ValueError("Amendment example must match an individually checked notice and its official route.")
    if type(raw["supplement_number"]) is not int or raw["supplement_number"] <= 0:
        raise ValueError("Invalid amendment supplement number.")
    for field in AMENDMENT_EVENTS:
        _local_timestamp(raw[field], field, allow_seconds=True)
    for field in AMENDMENT_TEXT:
        _text(raw[field], field)
    return dict(raw)


def _navigation(value: Any, reported_rows: int) -> dict[str, Any]:
    raw = _object(value, {
        "displayed_count", "official_reference_links_observed", "filtered_total_reported", "view_more_url",
        "carries_query", "note",
    }, set(), "Listing navigation")
    if any(type(raw[field]) is not int or raw[field] != reported_rows
           for field in ("displayed_count", "official_reference_links_observed")):
        raise ValueError("Listing navigation counts do not match the captured rows.")
    if raw["view_more_url"] != VIEW_MORE_URL or raw["carries_query"] is not False:
        raise ValueError("The alternate listing link must match the non-query-carrying official route.")
    if raw["filtered_total_reported"] is not False:
        raise ValueError("A filtered publisher total is not supported by this capture protocol.")
    _text(raw["note"], "Listing navigation note")
    return dict(raw)


def _detail_example(
    value: Any, checked: set[str], observations: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    times = {
        "detail_published", "detail_portal_close", "invitation_submission_as_displayed",
        "invitation_opening_as_displayed",
    }
    raw = _object(value, times | {
        "notice_reference", "purpose", "detail_url", "source_sections", "buyer_as_printed", "detail_status",
        "displayed_bid_supplement_count", "detail_listing_comparison",
    }, set(), "Detail route example")
    reference = _reference(raw["notice_reference"])
    if reference not in checked or raw["detail_url"] != NOTICE_URL + reference:
        raise ValueError("Detail route example must name an individually checked notice at its matching official URL.")
    if not is_city(_text(raw["buyer_as_printed"], "Detail buyer", 100)):
        raise ValueError("Detail route example buyer is outside the configured scope.")
    if _text(raw["detail_status"], "Detail display status", 20) not in DISPLAY_STATUSES:
        raise ValueError("Unsupported detail display status.")
    sections = raw["source_sections"]
    if not isinstance(sections, list) or not 1 <= len(sections) <= 10:
        raise ValueError("Detail source sections should be a bounded non-empty list.")
    for section in sections:
        _text(section, "Detail source section", 200)
    for field in ("purpose", "detail_listing_comparison"):
        _text(raw[field], field)
    count = raw["displayed_bid_supplement_count"]
    if type(count) is not int or count < 0:
        raise ValueError("Invalid displayed supplement count.")
    parsed = {field: _local_timestamp(raw[field], field, allow_seconds=True) for field in times}
    observed = observations[reference]
    different = []
    if parsed["detail_published"].date().isoformat() != observed["publication_local_date"]:
        different.append("publication_date")
    if parsed["detail_portal_close"] != datetime.fromisoformat(observed["displayed_portal_close_local"]):
        different.append("portal_close")
    if raw["detail_status"] != observed["raw"]["status"]:
        different.append("portal_status")
    return {
        "declared_observation": dict(raw),
        "comparison_status": "unresolved_display_disagreement" if different else "matching_display_fields",
        "disagreeing_fields": different,
    }


def _read_fixture(path: Path) -> bytes:
    # Paths are local only; URLs inside the capture are never fetched.
    if str(path).startswith(("\\\\", "//")) or path.suffix.casefold() != ".json" or path.is_symlink() or not path.is_file():
        raise ValueError("Choose a local regular .json capture file.")
    with path.open("rb") as source:
        payload = source.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("Capture file exceeds the 1 MiB size limit.")
    return payload


def scan_bulletin(filename: Path | str, expected_sha256: str | None = None) -> dict[str, Any]:
    """Validate one capture; never infer missing documents or resolve differing source facts."""
    raw = _read_fixture(Path(filename))
    digest = sha256(raw).hexdigest()
    if expected_sha256 is not None and (
        not re.fullmatch(r"[a-f0-9]{64}", expected_sha256) or expected_sha256 != digest
    ):
        raise ValueError("Capture SHA-256 does not match the expected digest.")
    try:
        source = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs, parse_constant=_bad_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError("Capture is not valid bounded UTF-8 JSON.") from error
    source = _object(source, REQUIRED_KEYS, OPTIONAL_KEYS, "Capture")
    if type(source["schema_version"]) is not int or source["schema_version"] != 1:
        raise ValueError("Unsupported bulletin capture schema version.")
    if source["source_system"] != "mPhilGEPS" or source["source_page"] != SOURCE_PAGE or source["time_zone"] != PH_ZONE:
        raise ValueError("Capture source does not match the mPhilGEPS Former Opportunities allowlist.")
    observed_at = _local_timestamp(source["observed_at_minute"], "Capture time")
    _text(source["purpose"], "Capture purpose")
    _text(source["coverage"], "Capture coverage note")
    query = _object(source["query"], QUERY_KEYS, set(), "Query")
    buyer_query = _text(query["agency_name"], "Query buyer", 100)
    if (buyer_query != "CITY OF TAGUM" and not is_city(buyer_query)) or query["other_filters"] != "blank":
        raise ValueError("Capture query is outside the configured Tagum buyer/filter scope.")
    first = _printed_date(query["publish_date_from"])
    last = _printed_date(query["publish_date_to"])
    if last < first or (last - first).days >= MAX_WINDOW_DAYS or last > observed_at.date():
        raise ValueError("Capture query has an invalid or unbounded publication window.")
    total, rows = source["row_count"], source["rows"]
    if type(total) is not int or not isinstance(rows, list) or total != len(rows) or len(rows) > MAX_ROWS:
        raise ValueError("Declared row count does not match the bounded capture rows.")
    observations: dict[str, dict[str, Any]] = {}
    status_counts: Counter[str] = Counter()
    for row_number, value in enumerate(rows, start=1):
        row = _object(value, ROW_KEYS, set(), f"Row {row_number}")
        reference = _reference(row["notice_reference"])
        if row["detail_url"] != NOTICE_URL + reference:
            raise ValueError(f"Row {row_number} detail URL does not match its official notice reference.")
        buyer = _text(row["agency_name"], f"Row {row_number} buyer", 100)
        status = _text(row["status"], f"Row {row_number} status", 20)
        if not is_city(buyer) or status not in DISPLAY_STATUSES:
            raise ValueError(f"Row {row_number} is outside the configured buyer or Former Opportunities statuses.")
        status_counts[status] += 1
        for field in ("notice_title", "procurement_mode", "classification"):
            _text(row[field], f"Row {row_number} {field}")
        publication = _printed_date(row["publish_date"])
        if not first <= publication <= last:
            raise ValueError(f"Row {row_number} publication is outside the declared query window.")
        close = _printed_close(row["portal_closing"])
        previous = observations.get(reference)
        if previous:
            if row != previous["raw"]:
                raise ValueError(f"Conflicting duplicate notice reference {reference} in one capture.")
            previous["row_numbers"].append(row_number)
        else:
            observations[reference] = {
                "case_id": f"modern:tender:{reference}",
                "row_numbers": [row_number],
                "raw": dict(row),
                "publication_local_date": publication.isoformat(),
                "displayed_portal_close_local": close.isoformat(timespec="minutes"),
            }
    checked = _reference_list(source["detail_pages_individually_checked"], "Checked details", set(observations))
    excluded = _reference_list(source["unblinded_exclusions"], "Unblinded exclusions", set(observations))
    if not set(checked) <= set(excluded):
        raise ValueError("Individually checked detail examples must remain excluded from a blind cohort.")
    result = {
        "capture_id": f"modern:former_opportunities:{digest}",
        "fixture_sha256": digest,
        "fixture_bytes": len(raw),
        "observed_at_minute": observed_at.isoformat(timespec="minutes"),
        "query": dict(query),
        "publication_window": {"start_local_date": first.isoformat(), "end_local_date": last.isoformat()},
        "transcribed_coverage_note": source["coverage"],
        "reported_row_count": total,
        "observed_status_counts": dict(sorted(status_counts.items())),
        "distinct_case_count": len(observations),
        "exact_repeat_rows": total - len(observations),
        "detail_pages_individually_checked": checked,
        "unblinded_exclusions": excluded,
        "observations": [observations[key] for key in sorted(observations)],
    }
    if "window_rationale" in source:
        result["window_rationale"] = _text(source["window_rationale"], "Window rationale")
    if "listing_navigation" in source:
        result["listing_navigation"] = _navigation(source["listing_navigation"], total)
    if "amendment_example" in source:
        result["declared_amendment_example"] = _amendment(source["amendment_example"], set(checked))
    if "detail_route_example" in source:
        result["detail_route_example"] = _detail_example(source["detail_route_example"], set(checked), observations)
    return result


def assemble_bulletin(
    inputs: list[Path | str], expected_sha256s: list[str] | None = None,
) -> dict[str, Any]:
    """Deduplicate identical capture bytes and preserve all source versions and occurrence anchors."""
    if not 1 <= len(inputs) <= MAX_CAPTURES:
        raise ValueError(f"Supply one to {MAX_CAPTURES} bulletin captures.")
    if expected_sha256s is not None and len(expected_sha256s) != len(inputs):
        raise ValueError("Supply one --expected-sha256 per --input, or none.")
    captures: dict[str, dict[str, Any]] = {}
    capture_contexts: dict[tuple[str, str, str], str] = {}
    for i, path in enumerate(inputs):
        capture = scan_bulletin(path, expected_sha256s[i] if expected_sha256s is not None else None)
        identity = capture["capture_id"]
        window = capture["publication_window"]
        context = (capture["observed_at_minute"], window["start_local_date"], window["end_local_date"])
        if context in capture_contexts and identity != capture_contexts[context]:
            raise ValueError("Different capture bytes claim the same query window and observation minute.")
        capture_contexts[context] = identity
        captures[identity] = capture
    by_case: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    known_unblinded: set[str] = set()
    ordered = [captures[key] for key in sorted(captures)]
    for capture in ordered:
        known_unblinded.update(f"modern:tender:{ref}" for ref in capture["unblinded_exclusions"])
        for observation in capture["observations"]:
            by_case[observation["case_id"]].append({
                "capture_id": capture["capture_id"],
                "row_numbers": observation["row_numbers"],
                "raw": observation["raw"],
            })
    cases: dict[str, dict[str, Any]] = {}
    for key in sorted(by_case):
        variants = by_case[key]
        status = ("single_observation" if len(variants) == 1 else
                  "consistent_display_observations" if all(v["raw"] == variants[0]["raw"] for v in variants) else
                  "unresolved_display_disagreement")
        cases[key] = {
            "comparison_status": status, "occurrences": [
                {field: entry[field] for field in ("capture_id", "row_numbers")} for entry in variants
            ],
            "known_unblinded": key in known_unblinded,
            "selected_observation": None,
        }
    return {
        "schema": FORMAT,
        "kind": "unscored_bulletin_inventory",
        "source_system": "mPhilGEPS",
        "source_channel": "former_opportunities",
        "source_page": SOURCE_PAGE,
        "time_zone": PH_ZONE,
        "purpose": "Bounded retrospective source routing only.",
        "coverage": {
            "status": "bounded_display_only", "publisher_total": None, "complete_city_coverage": False,
            "includes_all_statuses": False, "includes_legacy": False, "publication_time_snapshot": False,
            "pagination_verified": False,
        },
        "score_eligible": False,
        "holdout_eligible": False,
        "capture_count": len(ordered),
        "observed_row_count": sum(c["reported_row_count"] for c in ordered),
        "exact_repeat_rows_within_captures": sum(c["exact_repeat_rows"] for c in ordered),
        "distinct_case_count": len(cases),
        "unresolved_case_count": sum(c["comparison_status"] == "unresolved_display_disagreement" for c in cases.values()),
        "known_unblinded_case_count": len(known_unblinded),
        "captured_human_outcomes": 0,
        "captures": ordered,
        "cases": cases,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, action="append", required=True, metavar="CAPTURE_JSON")
    parser.add_argument("--expected-sha256", action="append", metavar="DIGEST",
                        help="Optional: provide one expected lowercase digest per --input, in the same order.")
    parser.add_argument("--output", type=Path, required=True, metavar="SCRATCH_JSON")
    args = parser.parse_args(argv)
    try:
        report = assemble_bulletin(args.input, args.expected_sha256)
        state = save(report, args.output)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Not inventoried: {error}\n")
    fields = ("kind", "capture_count", "observed_row_count", "distinct_case_count",
              "unresolved_case_count", "score_eligible", "holdout_eligible")
    print(json.dumps({"state": state, **{field: report[field] for field in fields}}, sort_keys=True))


if __name__ == "__main__":
    main()
