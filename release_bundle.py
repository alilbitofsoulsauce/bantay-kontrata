"""Versioned release integrity and exact case continuity contracts (standard library only)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any


RELEASE_SCHEMA = "bantay-kontrata-release-v1"
MODEL_INPUT_SCHEMA = "bantay-kontrata-model-inputs-v1"
CASE_INDEX_SCHEMA = "bantay-kontrata-case-index-v1"
DASHBOARD_PATH = "dashboard/Bantay_Kontrata_Dashboard.html"
VALIDATION_PATH = "dashboard/validation.json"
MANIFEST_NAME = "manifest.json"
MODEL_INPUT_NAME = "model-inputs.json"
CASE_INDEX_NAME = "case-index.json"
SOURCE_NAMES = {"tagum_awards.csv", "tagum_dpwh.csv", "tagum_barangays.geojson", "provenance.json"}
MODEL_SOURCES = ("integration.py", "screen.py", "tender_screen.py", "xai_engine.py")
MAX_FILES = 256
MAX_FILE_BYTES = 256 * 1024 * 1024
MAX_MANIFEST_BYTES = 128 * 1024
MAX_INDEX_BYTES = 4 * 1024 * 1024
CASE_FIELDS = {
    "award": ("record_id", "reference_id", "contract_no", "award_date", "notice_title", "award_title",
              "awardee_name", "category", "contract_amount", "official_award_reference", "bid_reference",
              "award_published_date", "official_procurement_mode", "official_award_link",
              "official_notice_link", "approved_budget_php", "possible_overlap", "source"),
    "tender": ("bid_reference", "solicitation_number", "notice_title", "classification", "procurement_mode",
               "published_date", "closing_date", "bid_notice_status", "approved_budget_php",
               "official_notice_link", "fields_with_conflicting_values", "notice_window_days"),
    "dpwh": ("dpwh_contract_id", "project_name", "barangay", "barangays", "project_status", "contractor",
             "contract_amount", "contract_cost", "contract_cost_php", "approved_budget", "abc", "abc_php",
             "year", "infra_year", "start_date", "target_completion_date", "actual_completion_date",
             "days_delayed", "schedule_delay_days", "schedule_variance_days", "official_url", "source_url",
             "flood_link", "flood_map_id", "flood_map_link"),
}


def is_digest(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def json_bytes(data: Any) -> bytes:
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False) + "\n").encode()


def digest_path(path: Path) -> str:
    """Read a bounded local regular file and hash its exact bytes."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"Not a bounded regular release file: {path.name}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _valid_relative(value: str) -> bool:
    return (
        re.fullmatch(r"[A-Za-z0-9_./-]{1,240}", value) is not None
        and all(part not in {"", ".", ".."} for part in value.split("/"))
    )


def release_files(directory: Path) -> dict[str, str]:
    """Inventory and hash the entire packet; extra/unlisted files are not allowed."""
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError("Release directory missing or not a real directory.")
    found: dict[str, str] = {}
    for base, dirs, files in os.walk(directory, followlinks=False):
        base = Path(base)
        if any((base / d).is_symlink() for d in dirs):
            raise ValueError("Release directories cannot be symlinks.")
        for name in files:
            file = base / name
            relative = file.relative_to(directory).as_posix()
            if relative == MANIFEST_NAME:
                continue
            if not _valid_relative(relative) or len(found) >= MAX_FILES:
                raise ValueError("Release has unsupported paths or too many files.")
            found[relative] = digest_path(file)
    return found


def release_data_paths(data_dir: Path) -> list[Path]:
    """Explicitly scope release data to public curated input/artifact formats."""
    if not data_dir.is_dir() or data_dir.is_symlink() or (data_dir / "official").is_symlink():
        raise ValueError("Curated data directory missing or is a symlink.")
    paths = [data_dir / name for name in SOURCE_NAMES if (data_dir / name).is_file()]
    for path in (data_dir / "official").glob("*"):
        if re.fullmatch(r"[A-Za-z0-9_-]+\.(?:csv|json|jsonl)", path.name) and path.is_file():
            paths.append(path)
    return sorted(paths, key=lambda path: path.relative_to(data_dir).as_posix())


def copy_release_data(source: Path, destination: Path) -> None:
    for path in release_data_paths(source):
        if path.is_symlink() or path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError(f"Refusing unbounded or symlink input: {path.name}")
        target = destination / path.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)


def _text_digest(path: Path) -> str:
    """Hash the parsed UTF-8 input with normalized line endings for cross-platform builds."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"Not a bounded regular model input: {path.name}")
    digest = hashlib.sha256()
    with path.open(encoding="utf-8") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk.encode())
    return digest.hexdigest()


def model_inputs(data_dir: Path, code_dir: Path) -> dict[str, Any]:
    """Identity of live scoring inputs, not a persisted fitted model."""
    return {
        "schema": MODEL_INPUT_SCHEMA,
        "data": {p.relative_to(data_dir).as_posix(): _text_digest(p) for p in release_data_paths(data_dir)},
        "scoring_code": {p: _text_digest(code_dir / p) for p in MODEL_SOURCES},
    }


def _legacy_dpwh_records(data: dict[str, Any]) -> Any:
    group = data.get("dpwh", {})
    return group.get("records", []) if isinstance(group, dict) else []


def dpwh_review_records(data: dict[str, Any]) -> list[Any]:
    """Use the established fingerprint authority, not a union of two lists.

    A truthy modern projects value takes precedence; absent or empty projects
    fall back to legacy scored records. Unsupported non-list values contribute
    no rows. Neither selection nor validation rewrites the dashboard dataset.
    """
    rows = data.get("projects") or _legacy_dpwh_records(data)
    return rows if isinstance(rows, list) else []


def _dpwh_review_ids(rows: Any) -> set[str]:
    seen = set()
    for row in rows if isinstance(rows, list) else []:
        key = row.get("dpwh_contract_id") if isinstance(row, dict) else None
        if not isinstance(key, str) or not key.strip():
            continue
        if key in seen:
            raise ValueError("DPWH contract IDs must be unique within each dashboard record list.")
        seen.add(key)
    return seen


def validate_dpwh_review_identities(data: dict[str, Any]) -> None:
    """Require unique review keys and agreement on the authoritative ID set.

    Legacy scored records may overlap or be a subset of modern projects, but
    must not introduce reviewable contracts outside the authoritative list.
    Preserve existing literal ID spelling and legacy fallback behavior.
    """
    projects = data.get("projects")
    project_ids = _dpwh_review_ids(projects)
    legacy_ids = _dpwh_review_ids(_legacy_dpwh_records(data))
    if projects and not legacy_ids.issubset(project_ids):
        raise ValueError("Legacy DPWH records contain review IDs outside the authoritative project list.")


def case_fingerprints(data: dict[str, Any]) -> dict[str, str]:
    """Fingerprint selected source-facing fields, not ML scores or reviewer data."""
    validate_dpwh_review_identities(data)
    fingerprints = {}
    evidence = {}
    cases = data.get("evidence_cases", [])
    for case in cases if isinstance(cases, list) else []:
        if not isinstance(case, dict):
            continue
        reference = case.get("official_reference")
        if case.get("source_type") == "official_notice" and isinstance(reference, str) and reference.isascii() and reference.isdigit():
            key = f"tender:{reference}"
        elif isinstance(case.get("id"), str):
            key = f"evidence:{case['id']}"
        else:
            continue
        evidence[key] = case
        # Curated cases may predate the model evaluation queue; their evidence still has an edition.
        fingerprints[key] = hashlib.sha256(json_bytes({"curated_evidence": case})).hexdigest()
    for kind, field in (("award", "record_id"), ("tender", "bid_reference"), ("dpwh", "dpwh_contract_id")):
        group = data.get(kind, {})
        group_rows = group.get("records", []) if isinstance(group, dict) else []
        rows = dpwh_review_records(data) if kind == "dpwh" else group_rows
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict) or not isinstance(row.get(field), str) or not row[field].strip():
                continue
            key = f"{kind}:{row[field]}"
            observation = {name: row.get(name) for name in CASE_FIELDS[kind]}
            observation["curated_evidence"] = evidence.get(key)
            fingerprints[key] = hashlib.sha256(json_bytes(observation)).hexdigest()
    return fingerprints


def _read_json(path: Path, max_bytes: int = MAX_MANIFEST_BYTES) -> tuple[bytes, dict[str, Any]]:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > max_bytes:
        raise ValueError(f"Missing or oversized {path.name}.")
    raw = path.read_bytes()
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise ValueError(f"Invalid JSON in {path.name}.") from error
    if not isinstance(data, dict):
        raise ValueError(f"Invalid object in {path.name}.")
    return raw, data


def verify_release(directory: Path, release_id: str) -> dict[str, Any]:
    raw, manifest = _read_json(directory / MANIFEST_NAME)
    if not is_digest(release_id) or hashlib.sha256(raw).hexdigest() != release_id:
        raise ValueError("Release ID does not match its manifest bytes.")
    files = manifest.get("files")
    if (
        manifest.get("schema") != RELEASE_SCHEMA or not is_digest(manifest.get("snapshot_id"))
        or not is_digest(manifest.get("model_input_id")) or not isinstance(files, dict)
        or not {DASHBOARD_PATH, VALIDATION_PATH, MODEL_INPUT_NAME, CASE_INDEX_NAME}.issubset(files)
        or any(not _valid_relative(p) or not is_digest(digest) for p, digest in files.items())
        or manifest["model_input_id"] != files[MODEL_INPUT_NAME]
        or files != release_files(directory)
    ):
        raise ValueError("Release manifest or file integrity check failed.")
    _, validation = _read_json(directory / VALIDATION_PATH)
    if validation.get("snapshot_id") != manifest["snapshot_id"]:
        raise ValueError("Validation report was not built for this dashboard snapshot.")
    marker = '<script id="dataset" type="application/json">'
    try:
        html = (directory / DASHBOARD_PATH).read_text(encoding="utf-8")
        _, has_marker, remainder = html.partition(marker)
        payload, end, _ = remainder.partition("</script>")
        if not has_marker or not end or marker in remainder:
            raise ValueError("The release dashboard has an invalid embedded dataset.")
        data = json.loads(payload)
        snapshot = data.pop("snapshot_id")
        canonical = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"), sort_keys=True)
        if snapshot != manifest["snapshot_id"] or hashlib.sha256(canonical.encode()).hexdigest() != snapshot:
            raise ValueError("The embedded dataset does not match its snapshot ID.")
        raw_model, descriptor = _read_json(directory / MODEL_INPUT_NAME)
        if (descriptor.get("schema") != MODEL_INPUT_SCHEMA or descriptor != data.get("model_inputs")
                or hashlib.sha256(raw_model).hexdigest() != manifest["model_input_id"]):
            raise ValueError("Model inputs descriptor differs from the dashboard.")
        _, index = _read_json(directory / CASE_INDEX_NAME, MAX_INDEX_BYTES)
        if index != {"schema": CASE_INDEX_SCHEMA, "cases": case_fingerprints(data)}:
            raise ValueError("The case index differs from the dashboard.")
    except (AttributeError, KeyError, TypeError, RecursionError) as error:
        raise ValueError("The release has an invalid dashboard payload.") from error
    return manifest


def active_release(root: Path) -> tuple[Path, str, dict[str, Any]]:
    _, pointer = _read_json(root / "active.json")
    release_id = pointer.get("release_id")
    if not is_digest(release_id) or (root / "editions").is_symlink():
        raise ValueError("Invalid active release pointer.")
    directory = root / "editions" / release_id
    return directory, release_id, verify_release(directory, release_id)


def activate_release(root: Path, release_id: str) -> None:
    """Switch the pointer only after checking the full already-installed packet."""
    if not is_digest(release_id) or (root / "editions").is_symlink():
        raise ValueError("Invalid release ID.")
    verify_release(root / "editions" / release_id, release_id)
    fd, temp_name = tempfile.mkstemp(prefix=".active-", dir=root)
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(json_bytes({"release_id": release_id}))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, root / "active.json")
    finally:
        temp.unlink(missing_ok=True)


def install_release(stage: Path, root: Path, snapshot_id: str, model_input_id: str) -> tuple[str, Path]:
    """Install an immutable edition atomically, without changing the active edition."""
    manifest = json_bytes({
        "schema": RELEASE_SCHEMA,
        "snapshot_id": snapshot_id,
        "model_input_id": model_input_id,
        "files": release_files(stage),
    })
    (stage / MANIFEST_NAME).write_bytes(manifest)
    release_id = hashlib.sha256(manifest).hexdigest()
    verify_release(stage, release_id)
    editions = root / "editions"
    editions.mkdir(exist_ok=True)
    if editions.is_symlink():
        raise ValueError("Editions directory cannot be a symlink.")
    target = editions / release_id
    if not target.exists():
        try:
            stage.rename(target)
        except OSError:
            if not target.exists():
                raise
    verify_release(target, release_id)
    return release_id, target
