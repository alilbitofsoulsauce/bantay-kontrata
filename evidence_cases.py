"""Validate curated, source-only evidence packets before snapshot publication."""

from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
import re
from typing import Any


RELATIVE_EVIDENCE_PATH = Path("official/evidence_cases.json")
_CASE_TEXT = ("id", "title", "summary", "source_limit", "source_label", "reviewer_prompt")
_CASE_FIELDS = {
    *_CASE_TEXT, "official_reference", "evidence_outcome", "source_type",
    "source_url", "source_version", "source_checked_on", "timeline", "lot_budgets",
}
_ITEM_TEXT = ("label", "excerpt", "source_section", "evidence_note", "source_url")
_TIME_FIELDS = {*_ITEM_TEXT, "role", "value"}
_LOT_FIELDS = {*_ITEM_TEXT, "amount_php"}
_ROLES = {"bid_submission", "bid_opening", "portal_close"}


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate field: {key}")
        obj[key] = value
    return obj


def _object(value: Any, fields: set[str], where: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError(f"{where}: missing or unexpected fields")
    return value


def _text_fields(obj: dict[str, Any], fields: tuple[str, ...], where: str) -> None:
    for key in fields:
        if not isinstance(obj[key], str) or not obj[key].strip():
            raise ValueError(f"{where}.{key}: expected nonempty text")


def _official_notice_url(reference: str, url: str, where: str) -> None:
    # Keep the packet's declared notice identity bound to the URL shown to reviewers.
    if not re.fullmatch(r"[1-9][0-9]{0,29}", reference):
        raise ValueError(f"{where}.official_reference: expected a canonical positive notice reference")
    if url not in (
        "https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=" + reference,
        "https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/" + reference,
    ):
        raise ValueError(f"{where}.source_url: expected the exact PhilGEPS notice URL for this reference")


def _timestamp(value: str, where: str) -> datetime:
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}", value):
            raise ValueError("missing local offset")
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{where}: expected an ISO timestamp with a numeric UTC offset") from exc


def _validate_cases(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        raise ValueError("expected a list of cases")
    seen: set[str] = set()
    for index, raw_case in enumerate(data):
        where = f"case[{index}]"
        case = _object(raw_case, _CASE_FIELDS, where)
        _text_fields(case, _CASE_TEXT + ("source_type", "evidence_outcome"), where)
        case_id = case["id"]
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", case_id) or case_id in seen:
            raise ValueError(f"{where}.id: expected a unique lowercase case identifier")
        seen.add(case_id)
        timeline, lots = case["timeline"], case["lot_budgets"]
        if not isinstance(timeline, list) or not isinstance(lots, list):
            raise ValueError(f"{where}: timeline and lot_budgets must be lists")
        source_fields = ("official_reference", "source_url", "source_version", "source_checked_on")
        outcome = case["evidence_outcome"]
        if outcome not in ("documented_discrepancy", "not_assessable"):
            raise ValueError(f"{where}.evidence_outcome: unsupported evidence outcome")
        if case["source_type"] == "synthetic_example":
            if outcome != "not_assessable" or timeline or lots or any(case[key] is not None for key in source_fields):
                raise ValueError(f"{where}: synthetic examples cannot assert official facts")
            continue
        if case["source_type"] != "official_notice":
            raise ValueError(f"{where}.source_type: unsupported source type")
        _text_fields(case, source_fields, where)
        _official_notice_url(case["official_reference"], case["source_url"], where)
        try:
            checked = date.fromisoformat(case["source_checked_on"])
            if checked.isoformat() != case["source_checked_on"]:
                raise ValueError("not canonical")
        except ValueError as exc:
            raise ValueError(f"{where}.source_checked_on: expected YYYY-MM-DD") from exc
        observations: dict[str, datetime] = {}
        for item_index, raw_item in enumerate(timeline):
            item_where = f"{where}.timeline[{item_index}]"
            item = _object(raw_item, _TIME_FIELDS, item_where)
            _text_fields(item, _ITEM_TEXT + ("role", "value"), item_where)
            role = item["role"]
            if role not in _ROLES or role in observations:
                raise ValueError(f"{item_where}.role: expected a unique deadline role")
            if item["source_url"] != case["source_url"]:
                raise ValueError(f"{item_where}.source_url: this packet describes one source edition")
            observations[role] = _timestamp(item["value"], f"{item_where}.value")
        if outcome == "documented_discrepancy":
            if observations.keys() != _ROLES or observations["bid_submission"] == observations["portal_close"]:
                raise ValueError(f"{where}: a deadline discrepancy requires three roles and differing values")
        lot_labels: set[str] = set()
        for item_index, raw_item in enumerate(lots):
            item_where = f"{where}.lot_budgets[{item_index}]"
            item = _object(raw_item, _LOT_FIELDS, item_where)
            _text_fields(item, _ITEM_TEXT, item_where)
            if type(item["amount_php"]) is not int or item["amount_php"] <= 0:
                raise ValueError(f"{item_where}.amount_php: expected a positive whole-peso budget")
            if item["source_url"] != case["source_url"] or item["label"] in lot_labels:
                raise ValueError(f"{item_where}: budget must reference this edition and have a unique label")
            lot_labels.add(item["label"])
    return data


def load_evidence_cases(data_root: Path) -> list[dict[str, Any]]:
    """Return curated observations; fail closed on invalid data, not absent legacy files."""
    path = data_root / RELATIVE_EVIDENCE_PATH
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except UnicodeError as exc:
        raise ValueError(f"Invalid evidence cases in {path}: expected UTF-8") from exc
    try:
        return _validate_cases(json.loads(raw, object_pairs_hook=_unique_object))
    except ValueError as exc:
        raise ValueError(f"Invalid evidence cases in {path}: {exc}") from exc
