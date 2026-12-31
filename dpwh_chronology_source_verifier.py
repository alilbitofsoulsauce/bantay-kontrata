"""Replay one private DPWH chronology source locator against explicit local evidence.

This is a read-only query, not an authentication of the source or a finding of
lateness, noncompliance, payment or wrongdoing. It never accepts a viewer dashboard,
chooses an active release, downloads an original or accepts a precomputed audit.
"""

import os
from pathlib import PureWindowsPath
import stat

from dpwh_completion_chronology_audit import FIELDS, _MAX_ROWS, _id_ok
from dpwh_release_completion_chronology_audit import (
    _local_path, _object, _path_stat, audit_dpwh_release_completion_chronology,
)
from release_bundle import is_digest


LOCATOR_SCHEMA = "bantay-dpwh-chronology-source-locator/v1"
MAX_LOCATOR_BYTES = 16 * 1024
_DIGESTS = (
    "source_sha256", "source_release_id", "source_snapshot_id",
    "source_provenance_sha256", "source_projection_sha256",
)
_KEYS = ("schema", "dpwh_contract_id", "source_csv_row", *_DIGESTS, "source_format", "fields")
_ERROR = "Invalid DPWH source locator or input path."


def _local_argument(value):
    """Check unnormalized spelling before Path can reinterpret it."""
    name = os.fspath(value)
    if not isinstance(name, str) or not name or len(name) > 4096 or not name.isprintable():
        raise ValueError(_ERROR)
    normalized = name.replace("\\", "/")
    win = PureWindowsPath(name)
    drive = (os.name == "nt" and len(normalized) >= 3 and normalized[0].isascii()
             and normalized[0].isalpha() and normalized[1:3] == ":/")
    if (name == "-" or normalized.startswith("//")
            or ":" in normalized[2 if drive else 0:] or ".." in normalized.split("/")
            or (os.name == "nt" and ((win.root or win.drive) and not drive))
            or (os.name == "nt" and any(
                PureWindowsPath(p).is_reserved() or p.endswith((" ", "."))
                or any(c in p for c in '<>"|?*')
                for p in win.parts[1 if win.anchor else 0:]
            ))):
        raise ValueError(_ERROR)
    return name


def _same_capture(before, after):
    return (os.path.samestat(before, after) and before.st_size == after.st_size
            and before.st_mtime_ns == after.st_mtime_ns)


def _read_locator(locator_file):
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
                or not _same_capture(before, _path_stat(path, False))):
            raise ValueError(_ERROR)
    # Match the existing local locator tools: one optional UTF-8 BOM, strict
    # UTF-8/JSON, no duplicated keys or nonfinite constants.
    loc = _object(frozen.removeprefix(b"\xef\xbb\xbf"))
    if (set(loc) != set(_KEYS) or loc["schema"] != LOCATOR_SCHEMA
            or not _id_ok(loc["dpwh_contract_id"])
            or type(loc["source_csv_row"]) is not int
            or not 2 <= loc["source_csv_row"] <= _MAX_ROWS + 1
            or any(not is_digest(loc[k]) for k in _DIGESTS)
            or loc["source_format"] not in ("csv", "gzip")
            or loc["fields"] != list(FIELDS)):
        raise ValueError(_ERROR)
    return {k: loc[k] for k in _KEYS}


def _response(status):
    return {"schema_version": 1, "status": status}


def _selected_cells(report, loc):
    """Return only the selected unique original row; never a wider inventory."""
    release = {
        "release_id": loc["source_release_id"],
        "snapshot_id": loc["source_snapshot_id"],
        "provenance_sha256": loc["source_provenance_sha256"],
        "projection_sha256": loc["source_projection_sha256"],
    }
    source = {"sha256": loc["source_sha256"], "format": loc["source_format"]}
    if (report["schema"] != "dpwh-release-completion-chronology/v1"
            or report["scope"] != "verified_release_projection"):
        raise ValueError(_ERROR)
    if report["release"] != release or report["source"] != source:
        return None
    # Check uniqueness by literal typed ID and by logical source row. The
    # complete audit has already vetoed duplicate/ambiguous original IDs.
    possible = [lead for lead in report["leads"]
                if lead["dpwh_contract_id"] == loc["dpwh_contract_id"]
                or lead["source_csv_row"] == loc["source_csv_row"]]
    if len(possible) != 1:
        return None
    lead = possible[0]
    if any(lead[k] != loc[k] for k in ("dpwh_contract_id", "source_csv_row", "source_sha256")):
        return None
    cells = lead["raw_cells"]
    if (type(lead["source_csv_row"]) is not int or type(cells) is not dict
            or set(cells) != set(FIELDS) or any(type(v) is not str for v in cells.values())
            or cells["dpwh_contract_id"] != loc["dpwh_contract_id"]):
        raise ValueError(_ERROR)
    return {field: cells[field] for field in FIELDS}


def verify_dpwh_source_row(original, *, release_root, locator_file):
    """Replay a bounded metadata-only locator, using one full verified audit.

    The locator's source snapshot names the sealed source, not a viewer
    dashboard. All source and release digests must match; only one surviving
    lead, bound to its exact original logical CSV row, may release raw cells.
    Invalid arguments/locators raise a sanitized ValueError. A file or seal
    that cannot be verified yields "unavailable"; a verified audit lacking
    the exact selected metadata/lead yields "mismatch". Neither returns cells.
    """
    try:
        locator_path = _local_argument(locator_file)
        original_path = _local_argument(original)
        root_path = _local_argument(release_root)
        loc = _read_locator(locator_path)
    except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
        raise ValueError(_ERROR) from None
    try:
        # The existing release-bound engine captures original bytes once and
        # verifies the whole edition/projection/unique-row scope. No fallback
        # to a selected-ID scan and no second open of the original.
        report = audit_dpwh_release_completion_chronology(
            original_path, release_root=root_path, release_id=loc["source_release_id"],
            expected_sha256=loc["source_sha256"],
        )
        cells = _selected_cells(report, loc)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, OverflowError):
        return _response("unavailable")
    if cells is None:
        return _response("mismatch")
    return {**_response("matched"), "locator": loc, "cells": cells}
