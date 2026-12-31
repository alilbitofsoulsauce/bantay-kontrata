"""Replay one target-end DPWH source locator against explicit local evidence.

A recorded target-before-start pair is not an actual event, an operative
deadline, or a finding of delay, noncompliance, payment or wrongdoing. A
match identifies only the five literal cells in one surviving source lead.
"""

import os
import stat

import dpwh_completion_chronology_audit as raw_audit
from dpwh_chronology_source_verifier import (
    MAX_LOCATOR_BYTES, _local_argument, _same_capture,
)
from dpwh_release_completion_chronology_audit import (
    _MAX_PROJECTION_ROWS, _OPTIONAL_FIELDS, _local_path, _object, _path_stat,
)
from dpwh_release_target_chronology_audit import (
    FIELDS, LIMITATIONS, REVIEWER_CHECK, _status_ok,
    audit_dpwh_release_target_chronology,
)
from release_bundle import is_digest


LOCATOR_SCHEMA = "bantay-dpwh-target-chronology-source-locator/v1"
_DIGESTS = (
    "source_sha256", "source_release_id", "source_snapshot_id",
    "source_provenance_sha256", "source_projection_sha256",
)
_KEYS = ("schema", "dpwh_contract_id", "source_csv_row", *_DIGESTS, "source_format", "fields")
_REPORT_KEYS = {
    "schema", "scope", "release", "source", "projection_fields", "coverage",
    "leads", "limitations", "reviewer_check",
}
_RELEASE_KEYS = {"release_id", "snapshot_id", "provenance_sha256", "projection_sha256"}
_LEAD_KEYS = {"dpwh_contract_id", "source_csv_row", "source_sha256", "raw_cells"}
_COVERAGE_KEYS = {
    "source_rows", "unbound_rows", "bound_ids", "duplicate_rows", "out_of_scope_ids",
    "ambiguous_ids", "unassessed_ids", "no_reversal_ids", "lead_ids", "assessed_ids",
    "projection_tuple_mismatch_ids", "requested_ids_not_present", "projection_rows",
    "unbound_projection_ids",
}
_PROJECTION_FIELDS = (
    list(FIELDS),
    [*FIELDS, _OPTIONAL_FIELDS[0]],
    [*FIELDS, _OPTIONAL_FIELDS[1]],
    [*FIELDS, *_OPTIONAL_FIELDS],
)
_ERROR = "Invalid DPWH target chronology source locator or input path."


def _read_locator(locator_file):
    """Capture one bounded regular local file, without normalizing its cells."""
    path = _local_path(locator_file, directory=False)
    before = _path_stat(path, False)
    if not 0 < before.st_size <= MAX_LOCATOR_BYTES:
        raise ValueError(_ERROR)
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
             | getattr(os, "O_BINARY", 0))
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (not stat.S_ISREG(opened.st_mode) or not _same_capture(before, opened)
                or getattr(opened, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError(_ERROR)
        frozen = stream.read(MAX_LOCATOR_BYTES + 1)
        after = os.fstat(stream.fileno())
        if (len(frozen) != before.st_size or not _same_capture(before, after)
                or not _same_capture(before, _path_stat(_local_path(path, directory=False), False))):
            raise ValueError(_ERROR)
    # One optional UTF-8 BOM, strict UTF-8 and JSON, no duplicate object keys
    # or nonfinite constants. Keep the target role separate from actual-end.
    loc = _object(frozen.removeprefix(b"\xef\xbb\xbf"))
    if (set(loc) != set(_KEYS) or loc["schema"] != LOCATOR_SCHEMA
            or not raw_audit._id_ok(loc["dpwh_contract_id"])
            or type(loc["source_csv_row"]) is not int
            or not 2 <= loc["source_csv_row"] <= raw_audit._MAX_ROWS + 1
            or any(not is_digest(loc[k]) for k in _DIGESTS)
            or loc["source_format"] not in ("csv", "gzip")
            or loc["fields"] != list(FIELDS)):
        raise ValueError(_ERROR)
    return {k: loc[k] for k in _KEYS}


def _response(status):
    return {"schema_version": 1, "status": status}


def _coverage_valid(c, lead_count):
    # Pin the complete target-audit envelope before returning any row. A
    # missing report, malformed coverage or partial load is not a comparison.
    if (type(c) is not dict or set(c) != _COVERAGE_KEYS
            or any(type(v) is not int or not 0 <= v <= raw_audit._MAX_ROWS for v in c.values())
            or c["projection_rows"] > _MAX_PROJECTION_ROWS
            or c["lead_ids"] != lead_count or lead_count > raw_audit._MAX_LEADS):
        return False
    return (
        c["source_rows"] == c["unbound_rows"] + c["bound_ids"] + c["duplicate_rows"]
        and c["assessed_ids"] == c["lead_ids"] + c["no_reversal_ids"]
        and c["bound_ids"] == c["out_of_scope_ids"] + c["ambiguous_ids"] + c["unassessed_ids"]
        + c["assessed_ids"] + c["projection_tuple_mismatch_ids"]
        and c["unbound_projection_ids"] == c["projection_tuple_mismatch_ids"] + c["requested_ids_not_present"]
        and c["projection_rows"] == c["assessed_ids"] + c["ambiguous_ids"]
        + c["unassessed_ids"] + c["unbound_projection_ids"]
        and c["duplicate_rows"] >= c["ambiguous_ids"]
        and (not c["duplicate_rows"]
             or c["ambiguous_ids"] + c["out_of_scope_ids"] + c["projection_tuple_mismatch_ids"] > 0)
    )


def _target_cells(lead):
    cells = lead["raw_cells"]
    if (type(cells) is not dict or set(cells) != set(FIELDS)
            or any(type(v) is not str for v in cells.values())
            or cells["dpwh_contract_id"] != lead["dpwh_contract_id"]
            or not raw_audit._title_ok(cells["title"]) or not _status_ok(cells["status"])):
        raise ValueError(_ERROR)
    start, target = raw_audit._day(cells["start_date"]), raw_audit._day(cells["target_end_date"])
    if start is None or target is None or target >= start:
        raise ValueError(_ERROR)
    return cells


def _selected_cells(report, loc):
    """Verify the target report contract and select one exact source row."""
    if (type(report) is not dict or set(report) != _REPORT_KEYS
            or report["schema"] != "dpwh-release-target-chronology/v1"
            or report["scope"] != "verified_release_projection"
            or report["projection_fields"] not in _PROJECTION_FIELDS
            or report["limitations"] != list(LIMITATIONS)
            or report["reviewer_check"] != REVIEWER_CHECK):
        raise ValueError(_ERROR)
    release, source, coverage, leads = (
        report["release"], report["source"], report["coverage"], report["leads"]
    )
    if (type(release) is not dict or set(release) != _RELEASE_KEYS
            or any(not is_digest(v) for v in release.values())
            or type(source) is not dict or set(source) != {"sha256", "format"}
            or not is_digest(source["sha256"]) or source["format"] not in ("csv", "gzip")
            or type(leads) is not list or not _coverage_valid(coverage, len(leads))):
        raise ValueError(_ERROR)
    if (release != {
            "release_id": loc["source_release_id"], "snapshot_id": loc["source_snapshot_id"],
            "provenance_sha256": loc["source_provenance_sha256"],
            "projection_sha256": loc["source_projection_sha256"],
        } or source != {"sha256": loc["source_sha256"], "format": loc["source_format"]}):
        return None

    # Select by the UNION of literal ID and logical source-row matches. An
    # ID match alone, a matching ordinal of another contract, or two possible
    # leads cannot authorize cell disclosure. The full audit has already
    # bound both required and present optional projection context, and vetoed
    # duplicate original IDs (even identical or nonreversing siblings).
    possible = []
    for lead in leads:
        if (type(lead) is not dict or set(lead) != _LEAD_KEYS
                or not raw_audit._id_ok(lead["dpwh_contract_id"])
                or type(lead["source_csv_row"]) is not int
                or not 2 <= lead["source_csv_row"] <= coverage["source_rows"] + 1
                or not is_digest(lead["source_sha256"])):
            raise ValueError(_ERROR)
        if (lead["dpwh_contract_id"] == loc["dpwh_contract_id"]
                or lead["source_csv_row"] == loc["source_csv_row"]):
            possible.append(lead)
    if len(possible) != 1:
        return None
    selected = possible[0]
    if any(selected[k] != loc[k] for k in ("dpwh_contract_id", "source_csv_row", "source_sha256")):
        return None

    # Independently check the literal target predicate and the rest of the
    # report's lead shape before releasing even the selected row. This cannot
    # substitute an actual-end cell, expose optional context or echo another
    # lead if the report contract changes.
    seen = set()
    previous, total_chars = 1, 0
    for lead in leads:
        key, ordinal = lead["dpwh_contract_id"], lead["source_csv_row"]
        if key in seen or ordinal <= previous or lead["source_sha256"] != source["sha256"]:
            raise ValueError(_ERROR)
        cells = _target_cells(lead)
        total_chars += sum(map(len, cells.values()))
        if total_chars > raw_audit._MAX_LEAD_CHARS:
            raise ValueError(_ERROR)
        seen.add(key)
        previous = ordinal
    return {field: selected["raw_cells"][field] for field in FIELDS}


def verify_dpwh_target_source_row(original, *, release_root, locator_file):
    """Replay exactly one target locator, without using any viewer snapshot.

    Invalid inputs or locator metadata raise a sanitized ValueError. A source
    or sealed edition that cannot be verified is unavailable. A verified
    report without the exact requested source membership/lead is a mismatch.
    Neither refusal returns locator contents or raw cells.
    """
    try:
        locator_path = _local_argument(locator_file)
        original_path = _local_argument(original)
        root_path = _local_argument(release_root)
        loc = _read_locator(locator_path)
    except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
        raise ValueError(_ERROR) from None
    try:
        # Capture the original and entire explicitly selected release scope
        # once through the target-specific engine. No active pointer, supplied
        # report, second original open, or selected-only fallback.
        report = audit_dpwh_release_target_chronology(
            original_path, release_root=root_path, release_id=loc["source_release_id"],
            expected_sha256=loc["source_sha256"],
        )
        cells = _selected_cells(report, loc)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError, OverflowError):
        return _response("unavailable")
    if cells is None:
        return _response("mismatch")
    return {**_response("matched"), "locator": loc, "cells": cells}
