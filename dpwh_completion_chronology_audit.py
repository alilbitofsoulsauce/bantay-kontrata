"""Inspect exact completed-project date cells in one explicitly supplied DPWH CSV.

This is a file diagnostic, not a release verifier, scoring feature, geographic
selector or determination of actual project events. No network or model inputs.
"""

import csv
from datetime import date
import hashlib
import io
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import unicodedata
import zlib


FIELDS = ("dpwh_contract_id", "title", "status", "start_date", "actual_end_date")
MAX_SOURCE_BYTES = 256 * 1024 * 1024
MAX_DECODED_BYTES = 512 * 1024 * 1024
_MAX_ROWS = 1_000_000
_MAX_ROW_CHARS = 256 * 1024
_MAX_COLUMNS = 256
_MAX_LEAD_CHARS = 8 * 1024 * 1024
_MAX_LEADS = 20_000
_ID = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\Z", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_HEADER = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*\Z")
_EMPTY = {"-", "--", "0", "na", "n/a", "n-a", "<na>", "nat", "nan", "none",
          "null", "unknown", "undefined", "true", "false", "tbd", "not available",
          "not applicable", "not-available", "not-applicable", "missing"}
_ERROR = "Supplied DPWH file could not be assessed."


def _id_ok(value):
    # A deliberately restricted supported spelling, NOT an official ID taxonomy.
    return (type(value) is str and 0 < len(value) <= 235
            and _ID.fullmatch(value) is not None and value.casefold() not in _EMPTY)


def _day(value):
    if _DATE.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    return None


def _title_ok(value):
    # Preserve quoted multiline titles; never silently normalize identity or cells.
    return (0 < len(value) <= 4096 and bool(value.strip())
            and value.strip().casefold() not in _EMPTY and "\ufffd" not in value
            and all(c in "\t\r\n" or unicodedata.category(c) not in {"Cc", "Cf", "Cs"}
                    for c in value))


def _original_bytes(original):
    name = os.fspath(original)
    if (not isinstance(name, str) or not name or name[:2].replace("\\", "/") == "//"
            or "\x00" in name or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", name)):
        raise ValueError(_ERROR)
    if os.name == "nt":
        win = PureWindowsPath(name)
        # No UNC, alternate stream, drive-relative path or DOS device alias.
        if ((win.drive and (not win.root or len(win.drive) != 2))
                or ":" in name[len(win.drive):]
                or any(PureWindowsPath(p).is_reserved() for p in win.parts[1 if win.anchor else 0:])):
            raise ValueError(_ERROR)
    path = Path(name).absolute()
    if os.name == "nt":
        from ctypes import windll
        if windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2, 3, 5, 6):
            raise ValueError(_ERROR)  # local removable, fixed, optical or RAM only
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError(_ERROR)
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_SOURCE_BYTES:
        raise ValueError(_ERROR)
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
             | getattr(os, "O_BINARY", 0))
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(info, opened):
            raise ValueError(_ERROR)
        # The digest and CSV parser use the same frozen bytes, not a second open.
        raw = stream.read(opened.st_size + 1) if 0 < opened.st_size <= MAX_SOURCE_BYTES else b""
        if not raw or len(raw) != opened.st_size or len(raw) != info.st_size or len(raw) > MAX_SOURCE_BYTES:
            raise ValueError(_ERROR)
    return raw


class _Gzip(io.RawIOBase):
    """Bound one gzip member, including trailer/CRC; never expand to a giant bytes object."""

    def __init__(self, raw):
        self.data = memoryview(raw)
        self.pos = self.size = 0
        self.decoder = zlib.decompressobj(31)

    def readable(self):
        return True

    def readinto(self, target):
        if self.decoder.eof or not target:
            return 0
        while True:
            block = self.decoder.unconsumed_tail
            if not block:
                block = self.data[self.pos:self.pos + 65536]
                self.pos += len(block)
            chunk = self.decoder.decompress(block, min(len(target), MAX_DECODED_BYTES - self.size + 1))
            self.size += len(chunk)
            if (self.size > MAX_DECODED_BYTES or self.decoder.unused_data
                    or (self.decoder.eof and self.pos != len(self.data))):
                raise ValueError(_ERROR)
            if chunk:
                target[:len(chunk)] = chunk
                return len(chunk)
            if self.decoder.eof:
                return 0
            if not block:
                raise ValueError(_ERROR)  # truncated member, never a partial report


class _Lines:
    """Bound each logical record and reject stray quotes that csv strict mode accepts."""

    def __init__(self, text):
        self.text, self.chars, self.quoted = text, 0, False

    def __iter__(self):
        return self

    def __next__(self):
        line = self.text.readline(_MAX_ROW_CHARS - self.chars + 1)
        if not line:
            if self.quoted:
                raise ValueError(_ERROR)
            raise StopIteration
        self.chars += len(line)
        if self.chars > _MAX_ROW_CHARS:
            raise ValueError(_ERROR)
        body = line.rstrip("\r\n")
        pos = 0
        while (quote := body.find('"', pos)) >= 0:
            pos = quote + 1
            if self.quoted:
                if body[pos:pos + 1] == '"':
                    pos += 1
                    continue
                if pos < len(body) and body[pos] != ",":
                    raise ValueError(_ERROR)
                self.quoted = False
            else:
                if quote and body[quote - 1] != ",":
                    raise ValueError(_ERROR)
                self.quoted = True
        return line


def _record_reader(text):
    lines = _Lines(text)
    reader = csv.reader(lines, strict=True)
    for ordinal, row in enumerate(reader, 1):
        if ordinal > _MAX_ROWS + 1 or len(row) > _MAX_COLUMNS:
            raise ValueError(_ERROR)
        lines.chars = 0
        yield ordinal, row


def _inspect(text, sha, fmt, selected):
    records = _record_reader(text)
    _, header = next(records, (0, []))
    if (not set(FIELDS).issubset(header)
            or any(len(h) > 80 or not _HEADER.fullmatch(h) for h in header)
            or len({h.replace("_", "") for h in header}) != len(header)):
        raise ValueError(_ERROR)
    slots = tuple(header.index(field) for field in FIELDS)
    states = {}
    leads = {}
    source_rows = unbound = repeated = lead_chars = 0
    for ordinal, row in records:
        if len(row) != len(header) or row == header:
            raise ValueError(_ERROR)
        source_rows += 1
        key = row[slots[0]]
        if not _id_ok(key):
            unbound += 1
            continue
        if key in states:
            repeated += 1
            if states[key] != "out_of_scope_ids":
                states[key] = "ambiguous_ids"
                if previous := leads.pop(key, None):
                    lead_chars -= sum(map(len, previous["raw_cells"].values()))
            continue
        if selected is not None and key not in selected:
            states[key] = "out_of_scope_ids"
            continue
        title, status, start, actual = (row[i] for i in slots[1:])
        if status != "Completed" or not _title_ok(title):
            states[key] = "unassessed_ids"
            continue
        start_day, actual_day = _day(start), _day(actual)
        if start_day is None or actual_day is None:
            states[key] = "unassessed_ids"
        elif actual_day >= start_day:
            states[key] = "no_reversal_ids"
        else:
            states[key] = "lead_ids"
            cells = dict(zip(FIELDS, (key, title, status, start, actual)))
            lead_chars += sum(map(len, cells.values()))
            if len(leads) >= _MAX_LEADS or lead_chars > _MAX_LEAD_CHARS:
                raise ValueError(_ERROR)  # never return a truncated list as complete
            leads[key] = {"dpwh_contract_id": key, "source_csv_row": ordinal,
                          "source_sha256": sha, "raw_cells": cells}
    coverage = dict.fromkeys(("out_of_scope_ids", "ambiguous_ids", "unassessed_ids",
                              "no_reversal_ids", "lead_ids"), 0)
    for state in states.values():
        coverage[state] += 1
    coverage.update(source_rows=source_rows, unbound_rows=unbound, bound_ids=len(states),
                    duplicate_rows=repeated,
                    assessed_ids=coverage["no_reversal_ids"] + coverage["lead_ids"],
                    requested_ids_not_present=0 if selected is None else len(selected - states.keys()))
    return {
        "schema": "dpwh-completion-chronology/v1",
        "scope": "supplied_file" if selected is None else "supplied_file_selected_ids",
        "source": {"sha256": sha, "format": fmt},
        "coverage": coverage,
        "leads": list(leads.values()),
        "limitations": [
            "Only rows of this supplied file were inspected. Its digest identifies bytes, not authenticity or release or geographic membership.",
            "A lead means the recorded actual end date precedes the recorded start date on one unique contract row explicitly marked Completed. It does not establish which entry, if either, is incorrect.",
            "No conclusion about actual work, payment, delay, compliance or wrongdoing follows. No reversal applies only to this comparison; unassessed and ambiguous IDs are not negative findings.",
        ],
        "reviewer_check": "For that contract and scope, compare the signed notice to proceed or start record, completion or acceptance record, and any corrections.",
    }


def audit_dpwh_completion_chronology(original: Path | str, *, expected_sha256: str | None = None,
                                     contract_ids: frozenset[str] | None = None) -> dict:
    """Use one bounded local UTF-8 CSV or single-member gzip file; no cross-file joins.

    A digest pin is optional, case-sensitive, and refers to the actual container
    bytes. An optional exact ID filter is not evidence of membership of a release.
    Unsupported data or failed integrity checks raise ValueError; never substitute
    zero coverage for a file that could not be inspected.
    """
    try:
        if (expected_sha256 is not None
                and (type(expected_sha256) is not str or not re.fullmatch("[a-f0-9]{64}", expected_sha256))):
            raise ValueError(_ERROR)
        if (contract_ids is not None and (type(contract_ids) is not frozenset
                or len(contract_ids) > _MAX_ROWS or not all(_id_ok(k) for k in contract_ids))):
            raise ValueError(_ERROR)
        raw = _original_bytes(original)
        sha = hashlib.sha256(raw).hexdigest()
        if expected_sha256 is not None and expected_sha256 != sha:
            raise ValueError(_ERROR)
        if raw.startswith(b"\x1f\x8b"):
            binary, fmt = io.BufferedReader(_Gzip(raw)), "gzip"
        else:
            if len(raw) > MAX_DECODED_BYTES:
                raise ValueError(_ERROR)
            binary, fmt = io.BytesIO(raw), "csv"
        with io.TextIOWrapper(binary, encoding="utf-8-sig", errors="strict", newline="") as text:
            return _inspect(text, sha, fmt, contract_ids)
    except (OSError, ValueError, TypeError, csv.Error, zlib.error, OverflowError):
        raise ValueError(_ERROR) from None
