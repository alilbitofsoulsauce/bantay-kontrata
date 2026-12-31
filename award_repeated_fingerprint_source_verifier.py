"""Replay one repeated-Award fingerprint citation against explicit local inputs.

The supplied original is checked against the exact pinned stage and the
whole retained buyer scope for the recorded Bid or any member of its group.
A match reproduces selected decoded cells, not source authenticity, complete
retention of other extracts, duplicate contracts, quantities awarded, or
payment.
"""

import csv
from hashlib import sha256
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from award_contract_period_audit import _award
from award_repeated_fingerprint_audit import (
    _EVIDENCE_FIELDS, audit_award_repeated_fingerprints,
)
from award_publication_chronology_audit import _editions
from dpwh_chronology_source_verifier import MAX_LOCATOR_BYTES, _local_argument
from dpwh_release_completion_chronology_audit import _local_path
from integration import BUYER
from refresh_official import COLUMNS, source_release
from release_bundle import is_digest
from source_observations import OBSERVATIONS_FILE, parse_evidence_object
from source_row_verifier import _BLOCK, _MAX_SOURCE, _headers_unambiguous
from tender_closing_clock_audit import _DECODED
from tools.audit_award_ntp_chronology import _official_dir, _rows
from tools.audit_award_repeated_fingerprints import _report_valid
from tools.audit_tender_closing_clocks import _MAX_ARCHIVE, _MAX_MANIFEST, _file


LOCATOR_SCHEMA = "bantay-award-repeated-fingerprint-source-locator/v1"
_FIELDS = ("award_reference", *_EVIDENCE_FIELDS)
_KEYS = (
    "schema", "case_id", "bid_reference", "line_item_number",
    "group_first_award_reference", "source_release", "source_sha256",
    "source_record_number", "stage_provenance_sha256", "stage_observation_sha256", "fields",
)
_VALUE_FIELDS = tuple(COLUMNS.values())
_FRAME_FIELDS = ("source_release", "source_sha256", "source_record_number", *_VALUE_FIELDS)
_SOURCE_METADATA_FIELDS = (
    "source_sha256", "source_bytes", "value_origin", "raw_field_count",
    "column_separator", "character_encoding", "unavailable_optional_fields", "count",
)
_ORDINAL = re.compile(r"[1-9][0-9]*")
_AWARD_CASE = re.compile(r"philgeps:award:([1-9][0-9]*)")
_RELEASE = re.compile(r"20[0-9]{2}Q[1-4]")
_ERROR = "Invalid repeated Award source locator or input path."
_INPUT_ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError,
                 RuntimeError, OverflowError, csv.Error, ImportError, MemoryError)


def _response(status):
    return {"schema_version": 1, "status": status}


def _positive(value):
    return type(value) is str and _ORDINAL.fullmatch(value) is not None


def _read_bytes(path, limit):
    path = _local_path(path, directory=False)
    # _file checks regular-file identity before/after the read. Recheck the
    # complete local path, including ancestors, before using the captured bytes.
    with _file(path, limit) as stream:
        size = os.fstat(stream.fileno()).st_size
        frozen = stream.read(limit + 1)
        if len(frozen) != size or len(frozen) > limit:
            raise ValueError("Input changed or exceeds its capture limit.")
    _local_path(path, directory=False)
    return frozen


def _read_locator(locator_file):
    frozen = _read_bytes(locator_file, MAX_LOCATOR_BYTES)
    loc = parse_evidence_object(frozen.removeprefix(b"\xef\xbb\xbf").decode("utf-8"))
    if (set(loc) != set(_KEYS) or loc["schema"] != LOCATOR_SCHEMA
            or type(loc["case_id"]) is not str or not _AWARD_CASE.fullmatch(loc["case_id"])
            or any(not _positive(loc[k]) for k in (
                "bid_reference", "line_item_number", "group_first_award_reference", "source_record_number"))
            or type(loc["source_release"]) is not str or not _RELEASE.fullmatch(loc["source_release"])
            or any(not is_digest(loc[k]) for k in (
                "source_sha256", "stage_provenance_sha256", "stage_observation_sha256"))
            or loc["fields"] != list(_FIELDS)):
        raise ValueError(_ERROR)
    return {k: loc[k] for k in _KEYS}


def _capture_file(path, destination, limit):
    """Capture exactly one bounded caller stream, returning raw hash and size."""
    path = _local_path(path, directory=False)
    digest, total = sha256(), 0
    with _file(path, limit) as stream, destination.open("xb") as out:
        size = os.fstat(stream.fileno()).st_size
        while block := stream.read(min(_BLOCK, limit - total + 1)):
            total += len(block)
            if total > limit:
                raise ValueError("Input exceeds its capture limit.")
            digest.update(block)
            out.write(block)
        if total != size:
            raise ValueError("Input changed during capture.")
    _local_path(path, directory=False)
    return digest.hexdigest(), total


def _frozen_original_matches(path, expected_digest, expected_size):
    """Confirm the scratch original stayed pinned through decoding and header checks."""
    path = _local_path(path, directory=False)
    digest, total = sha256(), 0
    with _file(path, _MAX_SOURCE) as stream:
        if os.fstat(stream.fileno()).st_size != expected_size:
            return False
        while block := stream.read(min(_BLOCK, _MAX_SOURCE - total + 1)):
            total += len(block)
            if total > expected_size:
                return False
            digest.update(block)
    _local_path(path, directory=False)
    return total == expected_size and digest.hexdigest() == expected_digest


class _HashingRows:
    """Verify the exact scratch bytes that the strict JSONL reader consumes."""

    def __init__(self, stream):
        self.stream = stream
        self.digest = sha256()

    def readline(self, limit):
        line = self.stream.readline(limit)
        self.digest.update(line)
        return line

    def matches(self, expected):
        return self.digest.hexdigest() == expected


def _selected_group(report, loc):
    """Select a group, member and citation only from the recomputed report."""
    possible = [
        lead for lead in report["leads"]
        if (lead["source_sha256"] == loc["source_sha256"]
            and lead["bid_reference"] == loc["bid_reference"]
            and lead["line_item_number"] == loc["line_item_number"]
            and lead["members"][0]["award_reference"] == loc["group_first_award_reference"])
    ]
    if len(possible) != 1:
        return None
    lead = possible[0]
    members = [m for m in lead["members"] if m["case_id"] == loc["case_id"]]
    if len(members) != 1:
        return None
    observations = [
        row for row in members[0]["observations"]
        if all(row[k] == loc[k] for k in ("source_release", "source_sha256", "source_record_number"))
    ]
    if len(observations) != 1:
        return None
    expected = {
        "award_reference": observations[0]["raw_award_reference"],
        **{field: lead["raw_cells"][field] for field in _EVIDENCE_FIELDS},
    }
    member_ids = {m["award_reference"] for m in lead["members"]}
    if (len(member_ids) != len(lead["members"]) or len(member_ids) < 2
            or _award(expected["award_reference"]) != members[0]["award_reference"]):
        raise ValueError("Unexpected selected Award group.")
    return member_ids, expected


def _in_scope(raw_bid, raw_award, loc, members):
    # Whole buyer-retained Bid, not just the selected line, OR any group
    # member Award, even if that sibling has a missing or different Bid.
    return _award(raw_bid) == loc["bid_reference"] or _award(raw_award) in members


def _staged_scope(frozen_archive, loc, members):
    """Read the relevant scope from the SAME already-validated stage capture."""
    scope = {}
    with _file(frozen_archive, _MAX_ARCHIVE) as stream:
        captured = _HashingRows(stream)
        for event in _rows(captured):
            if (event["source_release"] != loc["source_release"]
                    or event["source_sha256"] != loc["source_sha256"]
                    or event["value_origin"] != _DECODED):
                continue
            v = event["values"]
            if _in_scope(v["bid_reference"], v["award_reference"], loc, members):
                n = event["source_record_number"]
                if n in scope:
                    raise ValueError("Repeated source anchor in staged scope.")
                scope[n] = tuple(v[k] for k in _VALUE_FIELDS)
        if not captured.matches(loc["stage_observation_sha256"]):
            raise ValueError("Captured stage archive changed.")
    return scope


def _source_metadata_status(aliases, metadata):
    """Every decoded alias must carry the same actual original metadata."""
    # The importer refuses wrong-width known buyer rows, but can skip malformed
    # other/unknown buyer rows. Do not assert full relevant scope in that case.
    count = metadata["count"]
    if (type(count) is not dict or any(type(v) is not int or v < 0 for v in count.values())
            or count.get("wrong_number_of_columns", 0) != 0):
        return "unavailable"
    for entry in aliases:
        for key in _SOURCE_METADATA_FIELDS:
            if key not in entry or entry[key] is None:
                return "unavailable"
            actual, staged = metadata[key], entry[key]
            if (type(staged) is not type(actual) or staged != actual
                    or (key == "count" and any(type(v) is not int for v in staged.values()))):
                return "mismatch"
    return None


def _original_scope_cells(frame, metadata, loc, members, staged_scope, expected):
    """Compare all relevant decoded mapped fields and exact logical anchors."""
    if (list(frame.columns) != list(_FRAME_FIELDS)
            or len(frame) != metadata["count"]["tagum_line_item_rows"]):
        raise ValueError("Unexpected original decoder result.")
    if not staged_scope:
        return None
    pending = set(staged_scope)
    selected = None
    buyer_index = _VALUE_FIELDS.index("buyer")
    bid_index = _VALUE_FIELDS.index("bid_reference")
    award_index = _VALUE_FIELDS.index("award_reference")
    for release, digest, n, *values in frame.itertuples(index=False, name=None):
        if (release != loc["source_release"] or digest != loc["source_sha256"] or not _positive(n)
                or len(values) != len(_VALUE_FIELDS) or any(type(v) is not str for v in values)
                or values[buyer_index].strip().upper() != BUYER):
            raise ValueError("Unexpected original decoder result.")
        if not _in_scope(values[bid_index], values[award_index], loc, members):
            continue
        # A selected-row byte match cannot excuse an omitted extra matching Award,
        # any other line of the same Bid, or an altered/moved member sibling.
        if n not in pending or staged_scope[n] != tuple(values):
            return None
        pending.remove(n)
        if n == loc["source_record_number"]:
            row = dict(zip(_VALUE_FIELDS, values))
            selected = {field: row[field] for field in _FIELDS}
    if pending or selected != expected:
        return None
    return selected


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

    # Recompute the complete strict staged group audit from these exact
    # captured bytes. The caller supplies no report or member inventory.
    with _file(frozen_archive, _MAX_ARCHIVE) as stream:
        captured = _HashingRows(stream)
        report = audit_award_repeated_fingerprints(_rows(captured), files)
        if not captured.matches(loc["stage_observation_sha256"]):
            return _response("unavailable")
    if not _report_valid(report, files):
        return _response("unavailable")
    # Distinguish a valid comparison with no selected lead from a digest that
    # lacks proof of a complete mapped original. No alias can borrow proof
    # from another release merely because their recorded digests agree.
    indexed, unattested, missing = _editions(files)
    selected_edition = indexed.get((loc["source_release"], loc["source_sha256"]))
    if selected_edition is None:
        return _response("mismatch")
    if selected_edition[1] != _DECODED or loc["source_sha256"] in unattested:
        return _response("unavailable")
    aliases = [entry for entry in files
               if entry["source_sha256"] == loc["source_sha256"] and entry.get("value_origin") == _DECODED]
    if (set(_EVIDENCE_FIELDS).intersection(missing.get(loc["source_sha256"], ()))
            or any(indexed[(e["release"], e["source_sha256"])][3] is None for e in aliases)
            or any(any(k not in entry or entry[k] is None for k in _SOURCE_METADATA_FIELDS) for entry in aliases)):
        return _response("unavailable")
    sizes = [entry["source_bytes"] for entry in aliases]
    if any(type(n) is not int or n <= 0 or n > _MAX_SOURCE for n in sizes):
        return _response("unavailable")
    if any(n != sizes[0] for n in sizes[1:]):
        return _response("mismatch")
    if any(type(e["count"]) is not dict for e in aliases):
        return _response("unavailable")
    selected = _selected_group(report, loc)
    if selected is None:
        return _response("mismatch")
    members, expected = selected

    staged_scope = _staged_scope(frozen_archive, loc, members)
    # Capture the caller's original only once. The ordinary importer hashes
    # and decodes the private copy, never a second open of the caller's path.
    frozen_original = scratch / "extract"
    original_digest, original_size = _capture_file(source_file, frozen_original, _MAX_SOURCE)
    if original_digest != loc["source_sha256"] or original_size != sizes[0]:
        return _response("mismatch")
    frame, metadata = source_release(frozen_original, loc["source_release"], "")
    if not _headers_unambiguous(frozen_original, metadata, fully_mapped=True):
        return _response("unavailable")
    # The importer and header checker read the private scratch copy. Neither
    # a post-import scratch change nor a same-size resave can stand in for
    # the captured original, even when its selected decoded frame is intact.
    if not _frozen_original_matches(frozen_original, original_digest, original_size):
        return _response("unavailable")
    status = _source_metadata_status(aliases, metadata)
    if status is not None:
        return _response(status)
    cells = _original_scope_cells(frame, metadata, loc, members, staged_scope, expected)
    if cells is None:
        return _response("mismatch")
    # Only the selected citation's exact decoded role cells are returned.
    return {**_response("matched"), "cells": cells}


def verify_award_repeated_fingerprint_source_row(stage_dir, source_file, locator_file):
    """Replay one exact locator, without fetching or choosing a current stage.

    Invalid locator metadata or lexical paths raise a sanitized ValueError.
    The captured stage must match its raw pins; all relevant retained rows
    must agree with the supplied original. Refusals contain status only.
    Other digests are not independently replayed or authenticated.
    """
    try:
        stage_arg = _local_argument(stage_dir)
        original_arg = _local_argument(source_file)
        locator_arg = _local_argument(locator_file)
        loc = _read_locator(locator_arg)
    except _INPUT_ERRORS:
        raise ValueError(_ERROR) from None
    try:
        with TemporaryDirectory(prefix="bantay-repeated-award-replay-") as tmp:
            return _verify(stage_arg, original_arg, loc, Path(tmp))
    except _INPUT_ERRORS:
        return _response("unavailable")
