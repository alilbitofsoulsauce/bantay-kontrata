"""Verify cited source cells, including Tender procurement-mode and line-item context, against an explicit local extract.

Matching establishes agreement with the supplied staged cells, not publisher
authenticity, publication time, a correct link, supplier identity, governing dates, an actual procurement method, an amendment or a legal finding.
"""
from contextlib import ExitStack
import csv
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
import unicodedata

from award_bid_reference_audit import audit_award_bid_references
from award_contract_period_audit import _award
from award_ntp_chronology_audit import audit_award_ntp_chronology
from award_ntp_contract_end_chronology_audit import audit_award_ntp_contract_end_chronology
from award_publication_chronology_audit import audit_award_publication_chronology
from awardee_name_conflict_audit import audit_awardee_name_conflicts
from integration import BUYER
from refresh_official import COLUMNS, HEADER_ALIASES, source_release
from source_amount_conflict_audit import audit_source_amount_conflicts
from source_observations import parse_evidence_object
from tender_closing_clock_audit import _manifest
from tender_line_item_budget_audit import audit_tender_line_item_budgets
from tender_line_item_notice_budget_audit import audit_tender_line_item_notice_budgets
from tender_line_item_quantity_audit import audit_tender_line_item_quantities
from tender_procurement_mode_audit import audit_tender_procurement_modes
from tools.audit_award_ntp_chronology import _rows as _ntp_observations
from tools.audit_tender_closing_clocks import (
    _MAX_ARCHIVE, _MAX_MANIFEST, _file, _legacy, _node, _observations,
)
from tools.audit_tender_closing_dates import _document


_FIELDS = ["award_reference", "bid_reference"]
_NTP_FIELDS = ["award_reference", "award_date", "notice_to_proceed_date"]
_PUBLICATION_FIELDS = ["award_reference", "award_date", "award_published_date"]
_NTP_END_AUDIT = "award_ntp_contract_end_chronology_audit"
_NTP_END_FIELDS = ["award_reference", "bid_reference", "award_notice_status",
                   "notice_to_proceed_date", "contract_end_date"]
_MODE_FIELDS = ["bid_reference", "procurement_mode", "applicable_procurement_rules", "funding_source",
                "funding_instrument", "notice_title", "classification", "solicitation_number",
                "business_category", "procurement_category"]
_QUANTITY_AUDIT = "tender_line_item_quantity_audit"
_QUANTITY_FIELDS = ["bid_reference", "line_item_number", "notice_title", "classification",
                    "solicitation_number", "item_name", "unit_of_measure", "quantity"]
_BUDGET_AUDIT = "tender_line_item_budget_audit"
_NOTICE_BUDGET_AUDIT = "tender_line_item_notice_budget_audit"
_LINE_FIELDS = {
    _QUANTITY_AUDIT: _QUANTITY_FIELDS,
    _BUDGET_AUDIT: [*_QUANTITY_FIELDS, "item_budget_php"],
    _NOTICE_BUDGET_AUDIT: [*_QUANTITY_FIELDS, "item_budget_php", "approved_budget_php"],
}
_ROW_AUDITS = {
    "award_ntp_chronology_audit": ("award", _NTP_FIELDS),
    "award_publication_chronology_audit": ("award", _PUBLICATION_FIELDS),
    _NTP_END_AUDIT: ("award", _NTP_END_FIELDS),
    "tender_procurement_mode_audit": ("tender", _MODE_FIELDS),
}
_REQUIRED = {"schema_version", "source_system", "audit", "selection_key", "case_id",
             "candidate_case_id", "source_release", "source_sha256", "source_record_number", "fields"}
_CASE_REQUIRED = _REQUIRED - {"candidate_case_id"}
_FIELD_REQUIRED = _CASE_REQUIRED | {"field"}
_LINE_REQUIRED = _CASE_REQUIRED | {"line_item_number"}
_AMOUNT_ROLES = {
    "contract_amount_php": ("award", "award_reference"),
    "approved_budget_php": ("tender", "bid_reference"),
}
_MAX_SOURCE = 1024 ** 3
_BLOCK = 1024 ** 2


def local_path(value):
    """Resolve an explicit local path without following links or guessing a file."""
    if not isinstance(value, (str, Path)) or not str(value):
        raise ValueError("Supply an explicit local path.")
    path = Path(value)
    if (".." in path.parts or str(value).startswith(("//", "\\\\")) or
            (path.drive and not path.root) or (os.name == "nt" and path.root and not path.drive)):
        raise ValueError("Unsupported input path.")
    path = path.absolute()
    if str(path).startswith(("//", "\\\\")):
        raise ValueError("Unsupported input path.")
    if os.name == "nt":
        import ctypes
        if (any(":" in part or part.endswith((" ", ".")) or Path(part).is_reserved()
                for part in path.parts[1:]) or
                ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2, 3, 5, 6)):
            raise ValueError("Unsupported input path.")
    for parent in reversed(path.parents):
        _node(parent, stat.S_ISDIR)
    return path


def _validated(locator):
    if not isinstance(locator, dict):
        raise ValueError("Invalid source locator.")
    amount = locator.get("audit") == "source_amount_conflict_audit"
    name = locator.get("audit") == "awardee_name_conflict_audit"
    audit = locator.get("audit")
    row_audit = _ROW_AUDITS.get(audit) if isinstance(audit, str) else None
    line_fields = _LINE_FIELDS.get(audit) if isinstance(audit, str) else None
    if line_fields:
        required = _LINE_REQUIRED
    elif row_audit:
        required = _CASE_REQUIRED
    else:
        required = _FIELD_REQUIRED if amount or name else _REQUIRED
    if not required <= locator.keys() or locator.keys() - required - {"dashboard_snapshot_id"}:
        raise ValueError("Invalid source locator.")
    if (type(locator["schema_version"]) is not int or locator["schema_version"] != 1 or
            locator["source_system"] != "philgeps_quarterly"):
        raise ValueError("Unsupported source locator.")
    if amount:
        field, case = locator["field"], locator["case_id"]
        role = _AMOUNT_ROLES.get(field) if isinstance(field, str) else None
        if (not role or not isinstance(case, str) or
                not re.fullmatch(rf"philgeps:{role[0]}:[1-9][0-9]*", case) or
                locator["fields"] != [role[1], field] or locator["selection_key"] != case + "|" + field):
            raise ValueError("Unsupported source locator.")
    elif name:
        case = locator["case_id"]
        if (not isinstance(case, str) or not re.fullmatch(r"philgeps:award:[1-9][0-9]*", case) or
                locator["selection_key"] != case or locator["field"] != "awardee" or
                locator["fields"] != ["award_reference", "awardee"]):
            raise ValueError("Unsupported source locator.")
    elif line_fields:
        case, line = locator["case_id"], locator["line_item_number"]
        if (not isinstance(case, str) or not re.fullmatch(r"philgeps:tender:[1-9][0-9]*", case) or
                not isinstance(line, str) or not re.fullmatch(r"[1-9][0-9]*", line) or
                locator["selection_key"] != case + "|" + line or locator["fields"] != line_fields):
            raise ValueError("Unsupported source locator.")
    elif row_audit:
        case = locator["case_id"]
        role, fields = row_audit
        if (not isinstance(case, str) or not re.fullmatch(rf"philgeps:{role}:[1-9][0-9]*", case) or
                locator["selection_key"] != case or locator["fields"] != fields):
            raise ValueError("Unsupported source locator.")
    elif (locator["audit"] != "award_bid_reference_audit" or locator["fields"] != _FIELDS or
          locator["selection_key"] != locator["case_id"]):
        raise ValueError("Unsupported source locator.")
    patterns = [("source_release", r"20[0-9]{2}Q[1-4]"), ("source_sha256", r"[0-9a-f]{64}"),
                ("source_record_number", r"[1-9][0-9]*"), ("dashboard_snapshot_id", r"[0-9a-f]{64}")]
    if not (amount or name or row_audit or line_fields):
        patterns.extend([("case_id", r"philgeps:award:[1-9][0-9]*"),
                         ("candidate_case_id", r"philgeps:tender:[1-9][0-9]*")])
    for key, pattern in patterns:
        if key in locator and not (isinstance(locator[key], str) and re.fullmatch(pattern, locator[key])):
            raise ValueError("Invalid source locator field.")
    return locator


def _response(status):
    return {"schema_version": 1, "status": status}


def _cited_cells(report, loc):
    line_fields = _LINE_FIELDS.get(loc["audit"])
    if line_fields or loc["audit"] in _ROW_AUDITS:
        fields = line_fields or _ROW_AUDITS[loc["audit"]][1]
        for lead in report["leads"]:
            if (lead["case_id"] != loc["case_id"] or
                    (line_fields and lead["line_item_number"] != loc["line_item_number"])):
                continue
            for row in lead["observations"]:
                if all(row[k] == loc[k] for k in ("source_release", "source_sha256", "source_record_number")):
                    return {k: row["raw_" + k] for k in fields}
        return None
    if loc["audit"] in ("source_amount_conflict_audit", "awardee_name_conflict_audit"):
        field = loc["field"]
        for lead in report["leads"]:
            if (lead["case_id"], lead["field"]) != (loc["case_id"], field):
                continue
            for row in lead["observations"]:
                if all(row[k] == loc[k] for k in ("source_release", "source_sha256", "source_record_number")):
                    if loc["audit"] == "awardee_name_conflict_audit":
                        return {"award_reference": row["raw_award_reference"], "awardee": row["raw_awardee"]}
                    ref = _AMOUNT_ROLES[field][1]
                    return {ref: row["raw_reference"], field: row["raw_value"]}
        return None
    for lead in report["leads"]:
        if lead["case_id"] == loc["case_id"]:
            for candidate in lead["candidates"]:
                if candidate["tender_case_id"] == loc["candidate_case_id"]:
                    for row in candidate["observations"]:
                        if all(row[k] == loc[k] for k in
                               ("source_release", "source_sha256", "source_record_number")):
                            return {k: row["raw_" + k] for k in _FIELDS}
    return None


def _headers_unambiguous(path, metadata, *, fully_mapped=False):
    """Verify original header spellings, not just the importer's chosen positions."""
    with path.open(encoding="utf-8-sig", errors="surrogateescape", newline="") as src:
        sep = "\t" if metadata["column_separator"] == "tab" else ","
        header = next(csv.reader(src, delimiter=sep, strict=True), [])
    if fully_mapped:
        # An unaccounted heading could conceal a rival date or item identity.
        absent = set(metadata["unavailable_optional_fields"])
        if len(header) != len(COLUMNS) - len(absent):
            return False
    for name, field in COLUMNS.items():
        if fully_mapped or field in _MODE_FIELDS or field == "buyer":
            alias = HEADER_ALIASES.get(name)
            count = header.count(name) + (header.count(alias) if alias else 0)
            if count != (0 if fully_mapped and field in absent else 1):
                return False
    return True


def _capture_notice_budget_scope(events, loc, scope):
    """Retain the cited Tender's rows while the existing audit validates the stage.

    Observe after yielding: the audit must have validated the decoded schema,
    case IDs, release/digest and anchors before these cells can enter the scope.
    Aliases are checked for identical row inventories by that same audit.
    """
    for event in events:
        yield event
        if (event["source_release"] == loc["source_release"] and
                event["source_sha256"] == loc["source_sha256"] and
                event["value_origin"] == "decoded_source_cells" and
                event["case_ids"].get("tender") == loc["case_id"]):
            scope[event["source_record_number"]] = event["values"]


def _capture_ntp_end_scope(events, loc, scope):
    """Retain all same-Award rows from the selected digest and release.

    Capture after yielding so only rows validated by the audit can enter this
    inventory. Partial, conflicting, and non-Posted siblings must not be
    dropped just because they would not themselves qualify as citations.
    """
    for event in events:
        yield event
        if (event["source_release"] == loc["source_release"] and
                event["source_sha256"] == loc["source_sha256"] and
                event["value_origin"] == "decoded_source_cells" and
                event["case_ids"].get("award") == loc["case_id"]):
            scope[event["source_record_number"]] = event["values"]


def _replay(original, edition, loc, expected, *, staged_scope=None):
    size = edition.get("source_bytes")
    if type(size) is not int or size <= 0:
        raise ValueError("Invalid source byte count.")
    if size > _MAX_SOURCE:
        return _response("unavailable")
    if os.fstat(original.fileno()).st_size != size:
        return _response("mismatch")

    # Never reopen the caller's path to parse possibly different bytes. The
    # normal importer hashes and parses a private copy of this exact stream.
    with TemporaryDirectory(prefix="bantay-extract-row-") as tmp:
        copy = Path(tmp) / "extract"
        digest, copied = sha256(), 0
        with copy.open("xb") as out:
            while block := original.read(_BLOCK):
                copied += len(block)
                if copied > size:
                    return _response("mismatch")
                digest.update(block)
                out.write(block)
        if copied != size or digest.hexdigest() != loc["source_sha256"]:
            return _response("mismatch")
        try:
            frame, metadata = source_release(copy, loc["source_release"], "")
            unambiguous = True
            if loc["audit"] in ("award_publication_chronology_audit", _NTP_END_AUDIT):
                unambiguous = _headers_unambiguous(copy, metadata, fully_mapped=True)
            elif loc["audit"] == "tender_procurement_mode_audit":
                unambiguous = _headers_unambiguous(copy, metadata)
            # Filename, source URL, import time and snapshot are not byte or row evidence.
            for k in ("source_sha256", "source_bytes", "value_origin", "raw_field_count",
                      "column_separator", "character_encoding", "unavailable_optional_fields", "count"):
                actual = metadata[k]
                staged = edition.get(k)
                if (type(staged) is not type(actual) or staged != actual or
                        (k == "count" and any(type(v) is not int for v in staged.values()))):
                    return _response("mismatch")
            if loc["audit"] in _LINE_FIELDS:
                # First compare importer metadata, then attest every heading in the actual bytes.
                unambiguous = _headers_unambiguous(copy, metadata, fully_mapped=True)
        except (csv.Error, UnicodeError, ValueError):
            raise ValueError("The cited extract could not be decoded.") from None
    if not unambiguous:
        # Matching decoded values alone cannot settle ambiguous or unaccounted-for headings.
        return _response("unavailable")
    if loc["audit"] == _NOTICE_BUDGET_AUDIT:
        # A byte-identical selected line alone cannot prove that a sibling
        # (even a row with no item) didn't veto the recorded notice ABC or
        # conceal conflicting line context. Check the full same-Tender scope
        # against the independently decoded original, including missing or
        # relocated anchors. No sibling or unrelated row is returned.
        bid = loc["case_id"].removeprefix("philgeps:tender:")
        source_scope = {
            row["source_record_number"]: {k: row[k] for k in COLUMNS.values()}
            for row in frame.loc[frame["bid_reference"].map(_award).eq(bid)].to_dict("records")
        }
        if not source_scope or source_scope != staged_scope:
            return _response("mismatch")
    if loc["audit"] == _NTP_END_AUDIT:
        # The selected original row alone cannot rule out an omitted or
        # altered sibling that vetoes the staged lead. Independently decode
        # every retained buyer row with the same typed Award ID, compare all
        # mapped cells and logical anchors, and return no wider inventory.
        # This proves agreement only for the supplied digest/release, not
        # complete retention in other extracts or source authentication.
        award = loc["case_id"].removeprefix("philgeps:award:")
        source_scope = {
            row["source_record_number"]: {k: row[k] for k in COLUMNS.values()}
            for row in frame.loc[frame["award_reference"].map(_award).eq(award)].to_dict("records")
        }
        if not source_scope or source_scope != staged_scope:
            return _response("mismatch")
    selected = frame.loc[frame["source_record_number"] == loc["source_record_number"]]
    if len(selected) != 1:
        return _response("mismatch")
    row = selected.iloc[0]
    # The producing audit selects the allowed columns; never project arbitrary input keys.
    cells = {k: row[k] for k in expected}
    if loc["audit"] in _LINE_FIELDS and cells["line_item_number"] != loc["line_item_number"]:
        return _response("mismatch")
    if row["buyer"].strip().upper() != BUYER or cells != expected:
        return _response("mismatch")
    # Never replace literal source text with a canonical reference, amount, name key or calendar day.
    return {**_response("matched"), "cells": cells}


def verify_source_row(stage_dir, source_file, locator):
    """Compare a v1 locator to its staged audit and verified original source bytes.

    Returns only the selected raw cells on a match. The NTP/end route also
    compares the complete selected Award's mapped scope in the supplied
    original. Other source digests are not independently replayed. No cells
    are emitted on mismatch/unavailable. Invalid input raises; the CLI
    sanitizes failures. The optional dashboard snapshot is display context only.
    """
    loc = _validated(locator)
    if loc["audit"] == "awardee_name_conflict_audit" and unicodedata.unidata_version != "15.0.0":
        # Membership must agree with the pinned Unicode semantics of the private publisher.
        raise ValueError("Awardee-name verification requires Unicode 15.0.0.")
    line_audit = loc["audit"] in _LINE_FIELDS
    if line_audit and unicodedata.unidata_version != "15.0.0":
        raise ValueError("Tender line-item verification requires Unicode 15.0.0.")
    mode = loc["audit"] == "tender_procurement_mode_audit"
    if mode and unicodedata.unidata_version != "15.0.0":
        raise ValueError("Tender procurement-mode verification requires Unicode 15.0.0.")
    ntp_end = loc["audit"] == _NTP_END_AUDIT
    if ntp_end:
        # Check raw path spellings before normalizing them, without changing
        # the supported path semantics of the older verification routes.
        from dpwh_chronology_source_verifier import _local_argument
        stage_dir, source_file = _local_argument(stage_dir), _local_argument(source_file)
    stage, original = local_path(stage_dir), local_path(source_file)
    _node(stage, stat.S_ISDIR)
    official = stage / "official"
    _node(official, stat.S_ISDIR)
    with ExitStack() as inputs:
        ntp = loc["audit"] == "award_ntp_chronology_audit"
        publication = loc["audit"] == "award_publication_chronology_audit"
        if ntp or ntp_end or mode or publication or line_audit:
            # Match the corresponding publisher's strict JSON reader, including overflow checks.
            handle = inputs.enter_context(_file(official / "provenance.json", _MAX_MANIFEST))
            raw = handle.read(_MAX_MANIFEST + 1)
            if len(raw) > _MAX_MANIFEST:
                raise ValueError("Staged manifest exceeds read limit.")
            manifest = parse_evidence_object(raw.decode("utf-8"))
        else:
            manifest = _document(inputs, official / "provenance.json", _MAX_MANIFEST)
        files = manifest.get("files")
        if not isinstance(files, list) or not files:
            raise ValueError("Missing edition list.")
        archive = official / "source_observations.jsonl"
        if "evidence_schema_version" not in manifest:
            if not _legacy(files):
                raise ValueError("Invalid legacy manifest.")
            _manifest(files)
            try:
                archive.lstat()
            except FileNotFoundError:
                return _response("unavailable")
            raise ValueError("Unexpected unversioned archive.")
        if type(manifest["evidence_schema_version"]) is not int or manifest["evidence_schema_version"] != 1:
            raise ValueError("Unsupported evidence schema.")
        stream = inputs.enter_context(_file(archive, _MAX_ARCHIVE))
        staged_scope = None
        if line_audit:
            # Rebuild this audit's membership before opening the supplied original.
            # A same-file item/ABC comparison need not qualify for a cross-file comparison.
            produce = {
                _QUANTITY_AUDIT: audit_tender_line_item_quantities,
                _BUDGET_AUDIT: audit_tender_line_item_budgets,
                _NOTICE_BUDGET_AUDIT: audit_tender_line_item_notice_budgets,
            }[loc["audit"]]
            events = _ntp_observations(stream)
            if loc["audit"] == _NOTICE_BUDGET_AUDIT:
                staged_scope = {}
                events = _capture_notice_budget_scope(events, loc, staged_scope)
            report = produce(events, files)
        elif mode:
            # Regenerate membership from literal cells in the current staged evidence set.
            report = audit_tender_procurement_modes(_ntp_observations(stream), files)
        elif publication:
            # Rebuild header-attested same-Award membership and validate both archived
            # publication projections; neither a projection nor a Tender date is a source cell.
            report = audit_award_publication_chronology(_ntp_observations(stream), files)
        elif ntp_end:
            # Re-run the private source audit, retaining the complete selected
            # Award scope as the strict engine validates archive integrity.
            staged_scope = {}
            events = _capture_ntp_end_scope(_ntp_observations(stream), loc, staged_scope)
            report = audit_award_ntp_contract_end_chronology(events, files)
        elif ntp:
            # Only intact, same-row leads from this stage can expose the three raw cells.
            report = audit_award_ntp_chronology(_ntp_observations(stream), files)
        elif loc["audit"] == "source_amount_conflict_audit":
            # The monetary audit reads only the manifest and decoded observations.
            report = audit_source_amount_conflicts(_observations(stream), files)
        elif loc["audit"] == "awardee_name_conflict_audit":
            # Regenerate actual lead membership; neither a normalized name nor an arbitrary
            # other awardee row in this same file is sufficient to release its raw cells.
            report = audit_awardee_name_conflicts(_observations(stream), files)
        else:
            receipt = _document(inputs, official / "scoring_exclusions.json", _MAX_MANIFEST, optional=True)
            report = audit_award_bid_references(_observations(stream), files, receipt)
        edition = next((f for f in files if f["release"] == loc["source_release"] and
                        f["source_sha256"] == loc["source_sha256"]), None)
        if edition is None:
            return _response("mismatch")
        if edition.get("value_origin", "legacy_csv_projection") == "legacy_csv_projection":
            return _response("unavailable")
        expected = _cited_cells(report, loc)
        if expected is None:
            return _response("mismatch")
        try:
            original_stream = inputs.enter_context(_file(original, _MAX_SOURCE))
        except FileNotFoundError:
            return _response("unavailable")
        if loc["audit"] in (_NOTICE_BUDGET_AUDIT, _NTP_END_AUDIT):
            return _replay(original_stream, edition, loc, expected, staged_scope=staged_scope)
        return _replay(original_stream, edition, loc, expected)
