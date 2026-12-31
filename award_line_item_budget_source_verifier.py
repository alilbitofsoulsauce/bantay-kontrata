"""Replay one Award/Item Budget source citation against explicit local inputs.

The supplied original must agree with the exact pinned stage for the entire
retained buyer scope of the selected recorded Bid OR selected Award. A match
returns only the selected 21 literal cells; it does not authenticate other
extracts, establish complete official allocation, a payment or wrongdoing.
"""

from hashlib import sha256
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from award_contract_period_audit import _award
from award_line_item_budget_audit import (
    _EVIDENCE_FIELDS, _LEAD_STATUS, audit_award_line_item_budgets,
)
from award_publication_chronology_audit import _editions
from award_repeated_fingerprint_source_verifier import (
    _HashingRows, _INPUT_ERRORS, _SOURCE_METADATA_FIELDS, _VALUE_FIELDS,
    _capture_file, _frozen_original_matches, _original_scope_cells, _positive,
    _read_bytes, _response, _source_metadata_status, _staged_scope,
)
from dpwh_chronology_source_verifier import MAX_LOCATOR_BYTES, _local_argument
from refresh_official import source_release
from release_bundle import is_digest
from source_observations import OBSERVATIONS_FILE, parse_evidence_object
from source_row_verifier import _MAX_SOURCE, _headers_unambiguous
from tender_closing_clock_audit import _DECODED
from tools.audit_award_line_item_budgets import _report_valid
from tools.audit_award_ntp_chronology import _official_dir, _rows
from tools.audit_tender_closing_clocks import _MAX_ARCHIVE, _MAX_MANIFEST, _file


LOCATOR_SCHEMA = "bantay-award-line-item-budget-source-locator/v1"
_FIELDS = ("award_reference", *_EVIDENCE_FIELDS)
_KEYS = (
    "schema", "case_id", "bid_reference", "line_item_number", "source_release",
    "source_sha256", "source_record_number", "stage_provenance_sha256",
    "stage_observation_sha256", "fields",
)
_AWARD_CASE = re.compile(r"philgeps:award:([1-9][0-9]*)")
_RELEASE = re.compile(r"20[0-9]{2}Q[1-4]")
_ERROR = "Invalid Award line-item budget source locator or input path."
_VALUE_INDEX = {field: i for i, field in enumerate(_VALUE_FIELDS)}


def _read_locator(locator_file):
    frozen = _read_bytes(locator_file, MAX_LOCATOR_BYTES)
    loc = parse_evidence_object(frozen.removeprefix(b"\xef\xbb\xbf").decode("utf-8"))
    if (set(loc) != set(_KEYS) or loc["schema"] != LOCATOR_SCHEMA
            or type(loc["case_id"]) is not str or not _AWARD_CASE.fullmatch(loc["case_id"])
            or any(not _positive(loc[k]) for k in (
                "bid_reference", "line_item_number", "source_record_number"))
            or type(loc["source_release"]) is not str or not _RELEASE.fullmatch(loc["source_release"])
            or any(not is_digest(loc[k]) for k in (
                "source_sha256", "stage_provenance_sha256", "stage_observation_sha256"))
            or loc["fields"] != list(_FIELDS)):
        raise ValueError(_ERROR)
    return {k: loc[k] for k in _KEYS}


def _selected_lead(report, loc):
    """Select only an exact lead and citation from the recomputed strict audit."""
    possible = [
        lead for lead in report["leads"]
        if all(lead[k] == loc[k] for k in ("case_id", "bid_reference", "line_item_number", "source_sha256"))
    ]
    if len(possible) != 1:
        return None
    lead = possible[0]
    observations = [
        row for row in lead["observations"]
        if all(row[k] == loc[k] for k in ("source_release", "source_sha256", "source_record_number"))
    ]
    if len(observations) != 1:
        return None
    award = _AWARD_CASE.fullmatch(loc["case_id"])[1]
    expected = {
        "award_reference": observations[0]["raw_award_reference"],
        **{field: lead["raw_cells"][field] for field in _EVIDENCE_FIELDS},
    }
    if (lead["status"] != _LEAD_STATUS or lead["award_reference"] != award
            or _award(expected["award_reference"]) != award or tuple(expected) != _FIELDS):
        raise ValueError("Unexpected selected Award line-item budget lead.")
    return award, lead, expected


def _scope_matches_lead(staged_scope, loc, award, lead, expected):
    """Independently check the report's full selected local scope inventory.

    The report validator checks feasible supporting-line counts, not their
    actual identity. Count distinct canonical numbered lines only under the
    selected Bid in this physical source edition; check every selected Award
    anchor and its full present-field fingerprint, not just the cited row.
    No unrelated supporting values or counts are returned to the caller.
    """
    selected = staged_scope.get(loc["source_record_number"])
    if not (type(selected) is tuple and len(selected) == len(_VALUE_FIELDS)):
        return False
    if {field: selected[_VALUE_INDEX[field]] for field in _FIELDS} != expected:
        return False
    indexes = tuple(_VALUE_INDEX[field] for field in lead["fingerprint_fields"])
    fingerprint = tuple(selected[i] for i in indexes)
    bid_index = _VALUE_INDEX["bid_reference"]
    award_index = _VALUE_INDEX["award_reference"]
    line_index = _VALUE_INDEX["line_item_number"]
    status_index = _VALUE_INDEX["award_notice_status"]
    lines, selected_rows = set(), {}

    for number, values in staged_scope.items():
        if (not _positive(number) or type(values) is not tuple or len(values) != len(_VALUE_FIELDS)
                or any(type(v) is not str for v in values)):
            return False
        bid, row_award = _award(values[bid_index]), _award(values[award_index])
        line = values[line_index]
        if bid != loc["bid_reference"] and row_award != award:
            return False
        if bid == loc["bid_reference"] and _positive(line):
            lines.add(line)
        if row_award == award:
            if (bid != loc["bid_reference"] or line != loc["line_item_number"]
                    or values[status_index] != "Posted"
                    or tuple(values[i] for i in indexes) != fingerprint):
                return False
            selected_rows[number] = values[award_index]

    observations = [
        row for row in lead["observations"]
        if row["source_release"] == loc["source_release"] and row["source_sha256"] == loc["source_sha256"]
    ]
    cited = {row["source_record_number"]: row["raw_award_reference"] for row in observations}
    other = lead["other_recorded_budgeted_line_count"]
    return (len(cited) == len(observations) and selected_rows == cited
            and loc["line_item_number"] in lines and type(other) is int and other >= 1
            and len(lines) == other + 1)


def _verify(stage_dir, source_file, loc, scratch):
    official = _official_dir(stage_dir)
    manifest_raw = _read_bytes(official / "provenance.json", _MAX_MANIFEST)
    if sha256(manifest_raw).hexdigest() != loc["stage_provenance_sha256"]:
        return _response("mismatch")
    frozen_archive = scratch / "observations.jsonl"
    archive_digest, _ = _capture_file(official / OBSERVATIONS_FILE, frozen_archive, _MAX_ARCHIVE)
    if archive_digest != loc["stage_observation_sha256"]:
        return _response("mismatch")
    if _official_dir(stage_dir) != official:
        return _response("unavailable")
    manifest = parse_evidence_object(manifest_raw.decode("utf-8"))
    files = manifest.get("files")
    if (type(manifest.get("evidence_schema_version")) is not int
            or manifest["evidence_schema_version"] != 1 or type(files) is not list or not files):
        return _response("unavailable")

    # Recompute the entire strict new audit from the exact captured archive.
    # Neither a caller report nor a claimed supporting-line roster is input.
    with _file(frozen_archive, _MAX_ARCHIVE) as stream:
        captured = _HashingRows(stream)
        report = audit_award_line_item_budgets(_rows(captured), files)
        if not captured.matches(loc["stage_observation_sha256"]):
            return _response("unavailable")
    if not _report_valid(report, files):
        return _response("unavailable")

    # Separate a valid edition with no selected lead from unavailable
    # original header, retained-row and raw source metadata proof.
    indexed, unattested, missing = _editions(files)
    selected_edition = indexed.get((loc["source_release"], loc["source_sha256"]))
    if selected_edition is None:
        return _response("mismatch")
    if selected_edition[1] != _DECODED or loc["source_sha256"] in unattested:
        return _response("unavailable")
    aliases = [e for e in files
               if e["source_sha256"] == loc["source_sha256"] and e.get("value_origin") == _DECODED]
    if (set(_EVIDENCE_FIELDS).intersection(missing.get(loc["source_sha256"], ()))
            or any(indexed[(e["release"], e["source_sha256"])][3] is None for e in aliases)
            or any(any(k not in e or e[k] is None for k in _SOURCE_METADATA_FIELDS) for e in aliases)):
        return _response("unavailable")
    sizes = [e["source_bytes"] for e in aliases]
    if not sizes or any(type(n) is not int or n <= 0 or n > _MAX_SOURCE for n in sizes):
        return _response("unavailable")
    if any(n != sizes[0] for n in sizes[1:]):
        return _response("mismatch")
    if any(type(e["count"]) is not dict for e in aliases):
        return _response("unavailable")

    selected = _selected_lead(report, loc)
    if selected is None:
        return _response("mismatch")
    award, lead, expected = selected
    # The existing exact union helpers are role-neutral. Here their member
    # set is the singleton selected Award, not all Awards in this Bid.
    members = frozenset((award,))
    staged_scope = _staged_scope(frozen_archive, loc, members)
    if not _scope_matches_lead(staged_scope, loc, award, lead, expected):
        return _response("unavailable")

    # Capture the caller's original exactly once; decode and check only its
    # private copy. Verify all decoded aliases against the actual metadata.
    frozen_original = scratch / "extract"
    original_digest, original_size = _capture_file(source_file, frozen_original, _MAX_SOURCE)
    if original_digest != loc["source_sha256"] or original_size != sizes[0]:
        return _response("mismatch")
    frame, metadata = source_release(frozen_original, loc["source_release"], "")
    if not _headers_unambiguous(frozen_original, metadata, fully_mapped=True):
        return _response("unavailable")
    if not _frozen_original_matches(frozen_original, original_digest, original_size):
        return _response("unavailable")
    status = _source_metadata_status(aliases, metadata)
    if status is not None:
        return _response(status)

    # Compare ALL 37 mapped fields and exact logical row anchors of the
    # supplied digest's retained buyer Bid OR singleton Award union. A
    # selected-row-only match cannot excuse invented, omitted, repaired or
    # reassigned supporting lines, or an opposite-Bid selected Award sibling.
    cells = _original_scope_cells(frame, metadata, loc, members, staged_scope, expected)
    if cells is None:
        return _response("mismatch")
    if type(cells) is not dict or tuple(cells) != _FIELDS or cells != expected:
        return _response("unavailable")
    return {**_response("matched"), "cells": cells}


def verify_award_line_item_budget_source_row(stage_dir, source_file, locator_file):
    """Replay one exact local locator, returning only selected literal cells.

    Stage and original raw digests are explicit, never inferred from a
    current stage or model hash. Other physical digests' staged history is
    pinned and recomputed, not independently replayed or authenticated.
    """
    try:
        stage_arg = _local_argument(stage_dir)
        original_arg = _local_argument(source_file)
        locator_arg = _local_argument(locator_file)
        loc = _read_locator(locator_arg)
    except _INPUT_ERRORS:
        raise ValueError(_ERROR) from None
    try:
        with TemporaryDirectory(prefix="bantay-award-line-item-budget-replay-") as tmp:
            return _verify(stage_arg, original_arg, loc, Path(tmp))
    except _INPUT_ERRORS:
        return _response("unavailable")
