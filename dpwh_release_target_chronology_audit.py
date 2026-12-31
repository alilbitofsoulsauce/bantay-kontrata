"""Audit recorded DPWH target completion versus start in one verified release.

A recorded target is not an actual completion date or the current contractual
deadline. No scoring, geographic selection, extraction replay or authentication
is performed.
"""

import csv
import io
from pathlib import Path
import unicodedata
import zlib

import dpwh_completion_chronology_audit as raw_audit
from dpwh_chronology_source_verifier import _local_argument, _same_capture
from dpwh_release_completion_chronology_audit import (
    _MAX_PROJECTION_ROWS, _OPTIONAL_FIELDS, _PROJECTION, _PROVENANCE,
    _counts_valid, _local_path, _object, _path_stat, _pinned_bytes, _preflight,
    _sha, _text_sha, _tuple_slots,
)
from release_bundle import (
    MANIFEST_NAME, MAX_FILE_BYTES, MAX_MANIFEST_BYTES, MODEL_INPUT_NAME,
    MODEL_INPUT_SCHEMA, is_digest, verify_release,
)


FIELDS = ("dpwh_contract_id", "title", "status", "start_date", "target_end_date")
_MAX_STATUS_CHARS = 256
_ERROR = "Release-bound DPWH target chronology could not be assessed."
REVIEWER_CHECK = (
    "For that contract and source scope, verify the recorded start and target date "
    "against the signed notice to proceed or start record, original and revised "
    "approved schedules, and dated corrections or extensions."
)
LIMITATIONS = (
    "The original container bytes match the DPWH digest recorded in this explicitly selected sealed release. "
    "Selected records must match the listed literal fields in its curated DPWH input; neither byte integrity "
    "nor tuple agreement authenticates a source or independently establishes geography or full extraction correctness.",
    "A lead means the recorded target end date precedes the recorded start date on one unique original contract row. "
    "Status is literal context, not an eligibility category. Actual end dates are not substituted or assessed. "
    "This does not establish which entry, if either, is incorrect, the actual start or end, or the current governing deadline.",
    "Outside-scope, unbound, ambiguous and unassessed records are not negative findings. "
    "A compared record without a reversal has passed only this narrow source-cell predicate, not a compliance assessment. "
    "No conclusion about actual work, payment, delay, noncompliance or corruption follows.",
)


def _status_ok(value):
    # Blank or unfamiliar status does not veto a valid date pair. Bound only
    # the literal display context, without a status-label allowlist or change.
    return (len(value) <= _MAX_STATUS_CHARS and "\ufffd" not in value
            and all(c in "\t\r\n" or unicodedata.category(c) not in {"Cc", "Cf", "Cs"}
                    for c in value))


def _entries(text):
    records = raw_audit._record_reader(text)
    _, header = next(records, (0, []))
    if (not set(FIELDS).issubset(header)
            or any(len(h) > 80 or not raw_audit._HEADER.fullmatch(h) for h in header)
            or len({h.replace("_", "") for h in header}) != len(header)):
        raise ValueError(_ERROR)

    def rows():
        for ordinal, row in records:
            if len(row) != len(header) or row == header:
                raise ValueError(_ERROR)
            yield ordinal, row

    return header, rows()


def _fields(header):
    # Preserve the existing optional scope context when present, but never
    # require or interpret an actual completion date for this target role.
    return FIELDS + tuple(field for field in _OPTIONAL_FIELDS if field in header)


def _projection(frozen):
    with io.TextIOWrapper(io.BytesIO(frozen), encoding="utf-8-sig", errors="strict", newline="") as text:
        header, rows = _entries(text)
        fields = _fields(header)
        slots = _tuple_slots(header, fields)
        projected = {}
        for _, row in rows:
            cells = tuple(row[i] for i in slots)
            key = cells[0]
            if not raw_audit._id_ok(key) or key in projected or len(projected) >= _MAX_PROJECTION_ROWS:
                raise ValueError(_ERROR)
            projected[key] = cells
    return fields, projected


def _inspect_original(text, sha, fields, projected):
    header, rows = _entries(text)
    # Require the target header in both inputs, and exact presence of both
    # optional scope fields. No preferred projection, alias or date role.
    if _fields(header) != fields:
        raise ValueError(_ERROR)
    slots = _tuple_slots(header, fields)
    states = {}
    matched = set()
    leads = {}
    source_rows = unbound = repeated = lead_chars = 0
    for ordinal, row in rows:
        source_rows += 1
        key = row[slots[0]]
        if not raw_audit._id_ok(key):
            unbound += 1
            continue
        duplicate = key in states
        if duplicate:
            repeated += 1
        if key not in projected:
            states[key] = "out_of_scope_ids"
            continue
        cells = tuple(row[i] for i in slots)
        exact_match = cells == projected[key]
        if exact_match:
            matched.add(key)
        if duplicate:
            # Even one exactly matching row cannot settle a repeated ID.
            states[key] = "ambiguous_ids" if key in matched else "projection_tuple_mismatch_ids"
            if previous := leads.pop(key, None):
                lead_chars -= sum(map(len, previous["raw_cells"].values()))
            continue
        if not exact_match:
            states[key] = "projection_tuple_mismatch_ids"
            continue
        _, title, status, start, target = cells[:len(FIELDS)]
        start_day, target_day = raw_audit._day(start), raw_audit._day(target)
        if (not raw_audit._title_ok(title) or not _status_ok(status)
                or start_day is None or target_day is None):
            states[key] = "unassessed_ids"
        elif target_day >= start_day:
            states[key] = "no_reversal_ids"
        else:
            states[key] = "lead_ids"
            literal = dict(zip(FIELDS, cells))
            lead_chars += sum(map(len, literal.values()))
            if len(leads) >= raw_audit._MAX_LEADS or lead_chars > raw_audit._MAX_LEAD_CHARS:
                raise ValueError(_ERROR)
            leads[key] = {"dpwh_contract_id": key, "source_csv_row": ordinal,
                          "source_sha256": sha, "raw_cells": literal}
    coverage = dict.fromkeys(("out_of_scope_ids", "ambiguous_ids", "unassessed_ids",
                              "no_reversal_ids", "lead_ids", "projection_tuple_mismatch_ids"), 0)
    for state in states.values():
        coverage[state] += 1
    absent = len(projected.keys() - states.keys())
    coverage.update(
        source_rows=source_rows, unbound_rows=unbound, bound_ids=len(states),
        duplicate_rows=repeated, assessed_ids=coverage["no_reversal_ids"] + coverage["lead_ids"],
        requested_ids_not_present=absent, projection_rows=len(projected),
        unbound_projection_ids=absent + coverage["projection_tuple_mismatch_ids"],
    )
    return coverage, list(leads.values())


def audit_dpwh_release_target_chronology(
    original: Path | str, *, release_root: Path | str, release_id: str,
    expected_sha256: str | None = None,
) -> dict:
    """Check one pinned original and explicitly selected installed edition.

    Reuse the release and raw CSV primitives of the actual-completion audit,
    but require the distinct recorded target role. Neither an active pointer,
    an unbound original nor a caller-provided set of cells can supply evidence.
    """
    try:
        if not is_digest(release_id) or (expected_sha256 is not None and not is_digest(expected_sha256)):
            raise ValueError(_ERROR)
        # Check caller spelling before Path can reinterpret it; do not alter
        # the older actual-completion route's supported path behavior.
        original = _local_argument(original)
        root = _local_path(_local_argument(release_root), directory=True)
        edition = _local_path(root / "editions" / release_id, directory=True)
        _preflight(edition)
        manifest = verify_release(edition, release_id)
        # Pin the exact manifest and its raw members after the full edition
        # check. Verify the separately normalized model-input descriptor on
        # those same captured bytes.
        sealed_manifest = _object(_pinned_bytes(edition / MANIFEST_NAME, release_id, MAX_MANIFEST_BYTES))
        if sealed_manifest != manifest:
            raise ValueError(_ERROR)
        files = sealed_manifest["files"]
        provenance_bytes = _pinned_bytes(edition / _PROVENANCE, files[_PROVENANCE], MAX_MANIFEST_BYTES)
        projection_bytes = _pinned_bytes(edition / _PROJECTION, files[_PROJECTION], MAX_FILE_BYTES)
        descriptor = _object(_pinned_bytes(edition / MODEL_INPUT_NAME, files[MODEL_INPUT_NAME], MAX_MANIFEST_BYTES))
        if (descriptor["schema"] != MODEL_INPUT_SCHEMA
                or descriptor["data"][Path(_PROVENANCE).name] != _text_sha(provenance_bytes)
                or descriptor["data"][Path(_PROJECTION).name] != _text_sha(projection_bytes)):
            raise ValueError(_ERROR)
        provenance = _object(provenance_bytes)["dpwh"]
        if type(provenance) is not dict:
            raise ValueError(_ERROR)
        pinned = provenance["sha256"]
        if not is_digest(pinned) or (expected_sha256 is not None and expected_sha256 != pinned):
            raise ValueError(_ERROR)
        fields, projected = _projection(projection_bytes)
        _counts_valid(provenance, "rows_written", len(projected))
        # Parse only the same privately captured container bytes that were
        # hashed. Never reopen the original after checking its digest.
        source = _local_path(original, directory=False)
        before = _path_stat(source, False)
        frozen = raw_audit._original_bytes(source)
        if not _same_capture(before, _path_stat(source, False)):
            raise ValueError(_ERROR)
        sha = _sha(frozen)
        if sha != pinned:
            raise ValueError(_ERROR)
        if frozen.startswith(b"\x1f\x8b"):
            binary, fmt = io.BufferedReader(raw_audit._Gzip(frozen)), "gzip"
        else:
            if len(frozen) > raw_audit.MAX_DECODED_BYTES:
                raise ValueError(_ERROR)
            binary, fmt = io.BytesIO(frozen), "csv"
        with io.TextIOWrapper(binary, encoding="utf-8-sig", errors="strict", newline="") as text:
            coverage, leads = _inspect_original(text, sha, fields, projected)
        _counts_valid(provenance, "input_rows", coverage["source_rows"])
        return {
            "schema": "dpwh-release-target-chronology/v1",
            "scope": "verified_release_projection",
            "release": {"release_id": release_id, "snapshot_id": manifest["snapshot_id"],
                        "provenance_sha256": files[_PROVENANCE], "projection_sha256": files[_PROJECTION]},
            "source": {"sha256": sha, "format": fmt},
            "projection_fields": list(fields),
            "coverage": coverage,
            "leads": leads,
            "limitations": list(LIMITATIONS),
            "reviewer_check": REVIEWER_CHECK,
        }
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError,
            csv.Error, zlib.error, OverflowError):
        raise ValueError(_ERROR) from None
