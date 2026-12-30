"""Narrow DPWH chronology audit bound to explicitly selected sealed curated inputs.

Only exact selected chronology cells in a supplied original and a verified
curated projection are compared. This does not authenticate any source,
validate the geographic selection, or reproduce the historical extraction.
"""

import csv
import hashlib
import io
import json
import os
from pathlib import Path, PureWindowsPath
import stat
import zlib

import dpwh_completion_chronology_audit as raw_audit
from release_bundle import (
    MANIFEST_NAME, MAX_FILE_BYTES, MAX_FILES, MAX_MANIFEST_BYTES, MODEL_INPUT_NAME,
    MODEL_INPUT_SCHEMA, is_digest, verify_release,
)


_PROVENANCE = "data/provenance.json"
_PROJECTION = "data/tagum_dpwh.csv"
_OPTIONAL_FIELDS = ("type_of_work", "source_url")
_MAX_PROJECTION_ROWS = 100_000
_ERROR = "Release-bound DPWH file could not be assessed."


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _path_stat(path, directory):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))):
        raise ValueError(_ERROR)
    return info


def _local_path(value, *, directory):
    name = os.fspath(value)
    if not isinstance(name, str) or not name or len(name) > 4096 or not name.isprintable():
        raise ValueError(_ERROR)
    normalized = name.replace("\\", "/")
    win = PureWindowsPath(name)
    drive = os.name == "nt" and bool(win.drive) and len(win.drive) == 2 and bool(win.root)
    if (name == "-" or normalized.startswith("//")
            or ":" in normalized[2 if drive else 0:]
            or (os.name == "nt" and any(
                PureWindowsPath(p).is_reserved() or p.endswith((" ", "."))
                for p in win.parts[1 if win.anchor else 0:]
            ))):
        raise ValueError(_ERROR)
    path = Path(name).absolute()
    if ".." in path.parts:
        raise ValueError(_ERROR)
    if os.name == "nt":
        from ctypes import windll
        if windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2, 3, 5, 6):
            raise ValueError(_ERROR)
    for parent in reversed(path.parents):
        _path_stat(parent, True)
    _path_stat(path, directory)
    return path


def _preflight(directory):
    # Check the existing verifier's entire traversal for reparse points and
    # nonregular objects BEFORE invoking it (including the manifest itself).
    pending = [directory]
    dirs = files = 0
    while pending:
        parent = pending.pop()
        dirs += 1
        if dirs > MAX_FILES * 4:
            raise ValueError(_ERROR)
        _path_stat(parent, True)
        with os.scandir(parent) as entries:
            for entry in entries:
                child = Path(entry.path)
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    _path_stat(child, True)
                    pending.append(child)
                    if dirs + len(pending) > MAX_FILES * 4:
                        raise ValueError(_ERROR)
                else:
                    files += 1
                    info = _path_stat(child, False)
                    max_bytes = MAX_MANIFEST_BYTES if child == directory / MANIFEST_NAME else MAX_FILE_BYTES
                    if files > MAX_FILES + 1 or info.st_size > max_bytes:
                        raise ValueError(_ERROR)


def _pinned_bytes(path, expected, limit):
    if not is_digest(expected):
        raise ValueError(_ERROR)
    path = _local_path(path, directory=False)
    before = _path_stat(path, False)
    if not 0 < before.st_size <= limit:
        raise ValueError(_ERROR)
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
             | getattr(os, "O_BINARY", 0))
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (not stat.S_ISREG(opened.st_mode) or not os.path.samestat(before, opened)
                or opened.st_size != before.st_size):
            raise ValueError(_ERROR)
        frozen = stream.read(opened.st_size + 1)
    if len(frozen) != before.st_size or _sha(frozen) != expected:
        raise ValueError(_ERROR)
    return frozen


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(_ERROR)
        result[key] = value
    return result


def _nonfinite(_):
    raise ValueError(_ERROR)


def _object(frozen):
    obj = json.loads(frozen.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_nonfinite)
    if type(obj) is not dict:
        raise ValueError(_ERROR)
    return obj


def _text_sha(frozen):
    # Match release_bundle._text_digest on the SAME sealed bytes, separately
    # from their raw digest. Never apply newline normalization to the original.
    digest = hashlib.sha256()
    with io.TextIOWrapper(io.BytesIO(frozen), encoding="utf-8", newline=None) as text:
        while chunk := text.read(1024 * 1024):
            digest.update(chunk.encode("utf-8"))
    return digest.hexdigest()


def _entries(text):
    records = raw_audit._record_reader(text)
    _, header = next(records, (0, []))
    if (not set(raw_audit.FIELDS).issubset(header)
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
    return raw_audit.FIELDS + tuple(field for field in _OPTIONAL_FIELDS if field in header)


def _tuple_slots(header, fields):
    return tuple(header.index(field) for field in fields)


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


def _counts_valid(provenance, field, actual):
    if field in provenance and (type(provenance[field]) is not int or provenance[field] != actual):
        raise ValueError(_ERROR)


def _inspect_original(text, sha, fields, projected):
    header, rows = _entries(text)
    # Optional preserved scope fields must agree on header availability as
    # well as exact literal values; never substitute a missing role.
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
            # Never choose a preferred row, even when only one matches the
            # projection. A matching tuple does not resolve source ambiguity.
            states[key] = "ambiguous_ids" if key in matched else "projection_tuple_mismatch_ids"
            if previous := leads.pop(key, None):
                lead_chars -= sum(map(len, previous["raw_cells"].values()))
            continue
        if not exact_match:
            states[key] = "projection_tuple_mismatch_ids"
            continue
        _, title, status, start, actual = cells[:len(raw_audit.FIELDS)]
        start_day, actual_day = raw_audit._day(start), raw_audit._day(actual)
        if (status != "Completed" or not raw_audit._title_ok(title)
                or start_day is None or actual_day is None):
            states[key] = "unassessed_ids"
        elif actual_day >= start_day:
            states[key] = "no_reversal_ids"
        else:
            states[key] = "lead_ids"
            literal = dict(zip(raw_audit.FIELDS, cells))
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


def audit_dpwh_release_completion_chronology(
    original: Path | str, *, release_root: Path | str, release_id: str,
    expected_sha256: str | None = None,
) -> dict:
    """Inspect one supplied original against one explicit installed edition.

    The caller selects release_root/editions/release_id; no active pointer is
    consulted, nothing is downloaded, and failures never fall back to the
    supplied-file-only audit. Projection IDs absent from the original or with
    no exact recorded-fields tuple are withheld rather than counted as assessed.
    """
    try:
        if not is_digest(release_id) or (expected_sha256 is not None and not is_digest(expected_sha256)):
            raise ValueError(_ERROR)
        root = _local_path(release_root, directory=True)
        edition = _local_path(root / "editions" / release_id, directory=True)
        _preflight(edition)
        manifest = verify_release(edition, release_id)
        # Use only data parsed from privately captured bytes that still match
        # the exact selected manifest. A mutation between verification and this
        # read cannot supply unhashed provenance, projection or descriptor.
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
        # No second original open. Compare raw container digest, then parse
        # those very same bytes (including the gzip member if supplied).
        source = _local_path(original, directory=False)
        frozen = raw_audit._original_bytes(source)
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
            "schema": "dpwh-release-completion-chronology/v1",
            "scope": "verified_release_projection",
            "release": {"release_id": release_id, "snapshot_id": manifest["snapshot_id"],
                        "provenance_sha256": files[_PROVENANCE], "projection_sha256": files[_PROJECTION]},
            "source": {"sha256": sha, "format": fmt},
            "projection_fields": list(fields),
            "coverage": coverage,
            "leads": leads,
            "limitations": [
                "The original container bytes match the DPWH digest recorded in this explicitly selected sealed release. Selected records must match the listed literal fields in its curated DPWH input; neither byte integrity nor tuple agreement authenticates a source or independently establishes geography or full extraction correctness.",
                "A lead means the recorded actual end date precedes the recorded start date on one unique original contract row explicitly marked Completed. It does not establish which entry, if either, is incorrect.",
                "Outside-scope, unbound, ambiguous and unassessed records are not negative findings. A compared record without a reversal has passed only this narrow source-cell predicate, not a compliance assessment. No conclusion about actual work, payment, delay or wrongdoing follows.",
            ],
            "reviewer_check": "For that contract and scope, compare the signed notice to proceed or start record, completion or acceptance record, and any corrections.",
        }
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError,
            csv.Error, zlib.error, OverflowError):
        raise ValueError(_ERROR) from None
