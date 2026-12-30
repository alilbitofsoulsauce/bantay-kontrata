"""Compare selected recorded fields of one DPWH contract in two sealed editions."""

import argparse
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

if not __package__:
    # Permit direct invocation from a checkout without importing the app or model.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from release_bundle import DASHBOARD_PATH, MAX_FILE_BYTES, is_digest, verify_release


_FIELDS = ("title", "status", "start_date", "target_end_date", "actual_end_date", "variance_days")
_MARKER = '<script id="dataset" type="application/json">'


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate dashboard JSON key.")
        result[key] = value
    return result


def _verified_snapshot(directory: Path, side: str, *, exact_decimals: bool = False) -> tuple[dict[str, str], dict[str, Any]]:
    """Verify once from sealed bytes; retain exact numeric tokens when requested."""
    release_id = directory.name
    try:
        if not is_digest(release_id):
            raise ValueError()
        # Do not resolve the leaf first: the existing verifier rejects link paths.
        manifest = verify_release(directory, release_id)
        dashboard = directory / DASHBOARD_PATH
        if dashboard.is_symlink():
            raise ValueError()
        with dashboard.open("rb") as stream:
            raw = stream.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES or sha256(raw).hexdigest() != manifest["files"][DASHBOARD_PATH]:
            raise ValueError()

        _, marker, suffix = raw.decode("utf-8").partition(_MARKER)
        payload, end, _ = suffix.partition("</script>")
        if not marker or not end or _MARKER in suffix:
            raise ValueError()
        snapshot = json.loads(payload, object_pairs_hook=_unique_object)
        if not isinstance(snapshot, dict):
            raise ValueError()
        snapshot_id = snapshot.pop("snapshot_id", None)
        canonical = json.dumps(
            snapshot, ensure_ascii=True, allow_nan=False, separators=(",", ":"), sort_keys=True,
        ).encode("utf-8")
        if snapshot_id != manifest["snapshot_id"] or sha256(canonical).hexdigest() != snapshot_id:
            raise ValueError()
        if exact_decimals:
            # The existing snapshot identity uses the publisher's JSON number semantics.
            # For money, re-read the same verified bytes without a float round trip.
            del snapshot, canonical
            snapshot = json.loads(payload, object_pairs_hook=_unique_object, parse_float=Decimal)
            snapshot.pop("snapshot_id")
    except (InvalidOperation, KeyError, OSError, RuntimeError, TypeError, ValueError):
        raise ValueError(f"Could not verify the {side} release.") from None
    return {"release_id": release_id, "snapshot_id": snapshot_id}, snapshot


def _verified_record(directory: Path, contract: str, side: str) -> tuple[dict[str, str], dict[str, Any]]:
    identity, snapshot = _verified_snapshot(directory, side)
    return identity, _record(snapshot, contract, side)


def _record(snapshot: dict[str, Any], contract: str, side: str) -> dict[str, Any]:
    rows = snapshot.get("projects")
    if not isinstance(rows, list):
        raise ValueError(f"No canonical DPWH project list in the {side} release.")
    match = None
    for row in rows:
        if isinstance(row, dict) and row.get("dpwh_contract_id") == contract:
            if match is not None:
                raise ValueError(f"Duplicate exact DPWH contract in the {side} release.")
            match = row
    if match is None:
        raise ValueError(f"No exact DPWH contract in the {side} release.")
    return match


def _usable(field: str, value: Any) -> str | int | float | None:
    if field in ("title", "status"):
        return value if isinstance(value, str) and len(value) <= 4096 and value.strip() else None
    if field == "variance_days":
        return value if type(value) is int or (type(value) is float and math.isfinite(value) and value.is_integer()) else None
    if not isinstance(value, str) or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
        return None
    try:
        date.fromisoformat(value)
    except ValueError:
        return None
    return value


def compare_dpwh_editions(left: Path | str, right: Path | str, contract: str) -> dict[str, Any]:
    """Return only selected saved facts. Seal integrity does not authenticate their source."""
    if not isinstance(contract, str) or len(contract) > 235 or not contract.strip() or not contract.isprintable():
        raise ValueError("Supply one exact DPWH contract ID.")

    left_id, left_row = _verified_record(Path(left), contract, "left")
    right_id, right_row = _verified_record(Path(right), contract, "right")
    fields = {}
    for field in _FIELDS:
        before = _usable(field, left_row.get(field))
        after = _usable(field, right_row.get(field))
        comparison = "unknown" if before is None or after is None else "same" if before == after else "changed"
        fields[field] = {"left": before, "right": after, "comparison": comparison}

    outcomes = {item["comparison"] for item in fields.values()}
    comparison = (
        "recorded_difference" if "changed" in outcomes
        else "same_selected_recorded_fields" if outcomes == {"same"}
        else "comparison_unknown"
    )
    return {
        "case_key": f"dpwh:{contract}",
        "left": left_id,
        "right": right_id,
        "same_snapshot": left_id["snapshot_id"] == right_id["snapshot_id"],
        "comparison": comparison,
        "fields": fields,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--left", required=True, type=Path, help="Exact installed release directory")
    parser.add_argument("--right", required=True, type=Path, help="Exact installed release directory")
    parser.add_argument("--contract", required=True, help="Exact DPWH contract ID")
    args = parser.parse_args(argv)
    try:
        result = compare_dpwh_editions(args.left, args.right, args.contract)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))


if __name__ == "__main__":
    main()
