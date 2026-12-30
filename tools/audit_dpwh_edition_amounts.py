"""Report same-role recorded DPWH amount differences in two sealed local editions.

Left and right identify the supplied editions, not their chronology. A difference
is a reason to inspect the underlying documents, not evidence of an amendment,
a payment, or wrongdoing.
"""

import argparse
from decimal import Context, Decimal, Inexact, InvalidOperation
import json
from pathlib import Path
import sys
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.compare_dpwh_editions import _verified_snapshot


_FIELDS = ("abc_php", "contract_cost_php")
_PLACEHOLDERS = {"nan", "none", "null", "n/a", "na", "<na>", "nat", "unknown", "-", "true", "false"}
_CENT = Decimal("0.01")
_MAX_AMOUNT = Decimal.from_float(sys.float_info.max)


def _amount(raw: Any) -> str | None:
    # Exact numeric JSON tokens only. Both roles in prepare_data are > 0;
    # zero, a placeholder, or a model-only value is not a recorded amount.
    if type(raw) not in (int, Decimal):
        return None
    amount = Decimal(raw)
    if not amount.is_finite() or not _CENT <= amount <= _MAX_AMOUNT:
        return None
    # A JSON float literal must also agree with the canonical publisher number
    # used in the snapshot digest. Extra precision in a sealed HTML spelling is
    # not a confirmed value of the canonical observation. JSON integers stay exact.
    if type(raw) is Decimal and Decimal(str(float(raw))) != amount:
        return None
    # Up to 309 integer digits and 2 fractional digits in the finite extract
    # range. Trap inexact conversion: never round away sub-cent differences.
    context = Context(prec=311, traps=[Inexact, InvalidOperation])
    try:
        return format(amount.quantize(_CENT, context=context), "f")
    except (Inexact, InvalidOperation):
        return None


def _index(directory: Path, side: str):
    identity, snapshot = _verified_snapshot(directory, side, exact_decimals=True)
    projects = snapshot.get("projects")
    if not isinstance(projects, list):
        raise ValueError(f"No canonical DPWH project list in the {side} release.")
    index: dict[str, tuple[Any, ...] | None] = {}
    invalid = 0
    for row in projects:
        key = row.get("dpwh_contract_id") if isinstance(row, dict) else None
        if (not isinstance(key, str) or not key or len(key) > 235 or key != key.strip()
                or not key.isprintable() or key.casefold() in _PLACEHOLDERS):
            invalid += 1
        elif key in index:
            # Do not pick a row, even if the duplicate amounts appear equal.
            index[key] = None
        else:
            index[key] = tuple(row.get(field) for field in _FIELDS)
    counts = {"rows": len(projects), "invalid_id_rows": invalid,
              "duplicate_ids": sum(values is None for values in index.values())}
    return identity, index, counts


def audit_dpwh_edition_amounts(left: Path | str, right: Path | str) -> dict[str, Any]:
    """Match exact, unique contract IDs and compare only the same saved amount role."""
    left_id, lhs, left_counts = _index(Path(left), "left")
    right_id, rhs, right_counts = _index(Path(right), "right")
    fields = {field: {"same": 0, "changed": 0, "unknown": 0} for field in _FIELDS}
    leads = []
    matched = ambiguous = 0
    for key in sorted(lhs.keys() & rhs.keys()):
        a, b = lhs[key], rhs[key]
        if a is None or b is None:
            ambiguous += 1
            continue
        matched += 1
        for field, left_raw, right_raw in zip(_FIELDS, a, b):
            lval, rval = _amount(left_raw), _amount(right_raw)
            if lval is None or rval is None:
                fields[field]["unknown"] += 1
            elif lval == rval:
                fields[field]["same"] += 1
            else:
                fields[field]["changed"] += 1
                leads.append({"case_key": "dpwh:" + key, "field": field, "left": lval, "right": rval})
    return {
        "schema": "dpwh-edition-amounts/v1", "left": left_id, "right": right_id,
        "same_snapshot": left_id["snapshot_id"] == right_id["snapshot_id"],
        "coverage": {
            "left": left_counts, "right": right_counts,
            "left_only_ids": len(lhs.keys() - rhs.keys()), "right_only_ids": len(rhs.keys() - lhs.keys()),
            "ambiguous_shared_ids": ambiguous, "matched_ids": matched, "fields": fields,
        },
        "leads": leads,
        "limitations": (
            "Left and right are the supplied sealed snapshots, not an established chronology. "
            "The same snapshot is not an independent observation. Differences in recorded amounts "
            "do not establish an approved amendment, payment, or wrongdoing. Verify the contract ID, "
            "scope, signed budget and contract, and any dated approved variations."
        ),
    }


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Do not reflect unknown argument values or local paths in an error.
        self.exit(2, "Supply exactly one --left DIR and one --right DIR.\n")


def main(argv: list[str] | None = None) -> None:
    parser = _Parser(description=__doc__, allow_abbrev=False)
    for side in ("left", "right"):
        parser.add_argument("--" + side, required=True, type=Path, action="append", metavar="DIR",
                            help=f"Exact installed {side} release directory")
    args = parser.parse_args(argv)
    if len(args.left) != 1 or len(args.right) != 1:
        parser.error("duplicate release argument")
    try:
        report = audit_dpwh_edition_amounts(args.left[0], args.right[0])
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(report, ensure_ascii=True, allow_nan=False))


if __name__ == "__main__":
    main()
