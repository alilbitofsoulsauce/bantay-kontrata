"""Local-only blinded comparison of two fixed-budget tender-review queues."""

from __future__ import annotations

import argparse
import csv
from datetime import date
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets

STRATA = ("both", "incumbent_only", "challenger_only", "neither")
OUTCOMES = ("follow_up_supported", "no_follow_up_supported", "insufficient_evidence")
CSV_FIELDS = ("review_id", "bid_reference", "outcome", "evidence_reference")
SNAPSHOT_FIELDS = {"schema_version", "stage", "as_of", "dataset_sha256", "eligible_ids",
                   "incumbent_ids", "challenger_ids"}
MAX_INPUT_BYTES = 64 * 1024 * 1024


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def is_hex(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def iso_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value, re.ASCII):
        raise ValueError("The evidence date must be formatted YYYY-MM-DD.")
    return date.fromisoformat(value)


def valid_reference(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9]{1,30}", value) is not None


def reference_list(value, name):
    if not isinstance(value, list) or any(not valid_reference(item) for item in value):
        raise ValueError(f"{name} must contain only decimal PhilGEPS ID strings.")
    if len(set(value)) != len(value):
        raise ValueError(f"{name} contains duplicate IDs.")
    return value


def validate_snapshot(snapshot):
    if (not isinstance(snapshot, dict) or set(snapshot) != SNAPSHOT_FIELDS
            or type(snapshot["schema_version"]) is not int or snapshot["schema_version"] != 1
            or snapshot["stage"] != "tender" or not is_hex(snapshot["dataset_sha256"])):
        raise ValueError("Invalid tender snapshot schema or dataset SHA-256.")
    iso_day(snapshot["as_of"])
    eligible = set(reference_list(snapshot["eligible_ids"], "eligible_ids"))
    if not eligible:
        raise ValueError("The frozen tender cohort is empty.")
    for queue in ("incumbent_ids", "challenger_ids"):
        ordered = reference_list(snapshot[queue], queue)
        if not ordered or not set(ordered) <= eligible:
            raise ValueError(f"{queue} is empty or contains ineligible IDs.")
    return snapshot


def review_snapshot_from_dashboard(payload, as_of, challenger):
    """Accept a frozen release's canonical dataset, with its snapshot digest verified."""
    if challenger not in {"timing", "mixed"} or not isinstance(payload, dict):
        raise ValueError("Use a verified dashboard and an explicit 'timing' or 'mixed' queue.")
    edition = payload.get("snapshot_id")
    if not is_hex(edition) or digest({k: v for k, v in payload.items() if k != "snapshot_id"}) != edition:
        raise ValueError("Dashboard snapshot checksum is missing or does not match.")
    cutoff = iso_day(as_of)
    try:
        records = payload["tender"]["records"]
        comparison = payload["tender_model_comparison"]["by_reference"]
    except (KeyError, TypeError) as exc:
        raise ValueError("The dashboard does not contain an evaluated tender comparison.") from exc
    if not isinstance(records, list) or not isinstance(comparison, dict):
        raise ValueError("Malformed dashboard tender comparison.")
    if not records:
        raise ValueError("No evaluated tenders in the dashboard.")
    incumbent = {}
    experimental = {}
    for rec in records:
        try:
            ref = rec["bid_reference"]
            observed = iso_day(rec["published_date"])
            rank = rec["rank"]
            lane = comparison[ref][challenger]
        except (KeyError, TypeError) as exc:
            raise ValueError("Tender comparison does not cover the frozen holdout exactly.") from exc
        if not valid_reference(ref) or ref in incumbent or observed > cutoff:
            raise ValueError("Tender IDs must be unique and not postdate the declared evidence date.")
        if type(rank) is not int or not 1 <= rank <= len(records):
            raise ValueError("Malformed incumbent queue rank.")
        if not isinstance(lane, dict) or type(lane.get("active")) is not bool:
            raise ValueError("Challenger rank must distinguish active from abstained.")
        challenger_rank = lane.get("rank")
        if lane["active"]:
            if type(challenger_rank) is not int or not 1 <= challenger_rank <= len(records):
                raise ValueError("Active challenger records must have valid ranks.")
            experimental[ref] = challenger_rank
        incumbent[ref] = rank
    if set(comparison) != set(incumbent):
        raise ValueError("Tender comparison does not cover the frozen holdout exactly.")
    if len(set(incumbent.values())) != len(incumbent) or len(set(experimental.values())) != len(experimental):
        raise ValueError("Queues do not define a unique ranking.")
    return validate_snapshot({
        "schema_version": 1, "stage": "tender", "as_of": as_of, "dataset_sha256": edition,
        "eligible_ids": sorted(incumbent), "incumbent_ids": sorted(incumbent, key=incumbent.__getitem__),
        "challenger_ids": sorted(experimental, key=experimental.__getitem__),
    })


def token(seed, *parts):
    return hmac.new(bytes.fromhex(seed), canonical(parts), "sha256").hexdigest()


def draw(snapshot, budget, sample_size, seed):
    """Balanced stratified draw: all nonempty strata receive nonzero inclusion probability."""
    validate_snapshot(snapshot)
    if not is_hex(seed):
        raise ValueError("Seed must be 64 lowercase hexadecimal characters.")
    if (type(budget) is not int or budget < 1 or
            budget > min(len(snapshot["incumbent_ids"]), len(snapshot["challenger_ids"]))):
        raise ValueError("Both queues must fill the exact same positive top-K review budget.")
    first = set(snapshot["incumbent_ids"][:budget])
    second = set(snapshot["challenger_ids"][:budget])
    population = dict(zip(STRATA, (first & second, first - second, second - first,
                                  set(snapshot["eligible_ids"]) - (first | second))))
    if (type(sample_size) is not int or not sum(map(bool, population.values())) <= sample_size
            <= len(snapshot["eligible_ids"])):
        raise ValueError("Review sample size must cover every nonempty stratum but not exceed the cohort.")
    slots = dict.fromkeys(STRATA, 0)
    while sum(slots.values()) < sample_size:
        for stratum in STRATA:
            if slots[stratum] < len(population[stratum]):
                slots[stratum] += 1
                if sum(slots.values()) == sample_size:
                    break
    edition = digest({**snapshot, "eligible_ids": sorted(snapshot["eligible_ids"])})
    selection = []
    for stratum in STRATA:
        ordered = sorted(population[stratum], key=lambda ref: (token(seed, "sample", edition, stratum, ref), ref))
        for ref in ordered[:slots[stratum]]:
            selection.append({"review_id": token(seed, "review_id", edition, ref)[:32],
                              "bid_reference": ref, "stratum": stratum})
    selection.sort(key=lambda case: (token(seed, "worksheet_order", edition, case["bid_reference"]),
                                     case["review_id"]))
    if len({case["review_id"] for case in selection}) != len(selection):
        raise ValueError("Duplicate blinded identifiers; draw again with a different seed before reviewing.")
    return {
        "schema_version": 1, "stage": "tender", "snapshot_sha256": edition,
        "dataset_sha256": snapshot["dataset_sha256"], "as_of": snapshot["as_of"],
        "budget_per_queue": budget, "seed": seed, "sample_size": sample_size, "selection": selection,
        "strata": {h: {"population": len(population[h]), "sample": slots[h]} for h in STRATA},
    }


def worksheet(key):
    return [{field: case.get(field, "") for field in CSV_FIELDS} for case in key["selection"]]


def summarize(snapshot, key, reviews):
    if not isinstance(key, dict):
        raise ValueError("Invalid private review key.")
    expected = draw(snapshot, key.get("budget_per_queue"), key.get("sample_size"), key.get("seed"))
    if canonical(key) != canonical(expected):
        raise ValueError("Private review key does not reproduce the frozen draw.")
    rows = {case["review_id"]: case for case in expected["selection"]}
    counts = {h: dict.fromkeys((*OUTCOMES, "pending"), 0) for h in STRATA}
    seen = set()
    for review in reviews:
        if set(review) != set(CSV_FIELDS) or not all(isinstance(v, str) for v in review.values()):
            raise ValueError("A review row has missing, extra, or invalid columns.")
        rid = review["review_id"]
        case = rows.get(rid)
        if case is None or rid in seen or review["bid_reference"] != case["bid_reference"]:
            raise ValueError("A review row is duplicated, was not selected, or changed its tender reference.")
        seen.add(rid)
        outcome = review["outcome"]
        if outcome not in ("", *OUTCOMES):
            raise ValueError("A review row contains an unknown outcome.")
        if outcome == "follow_up_supported" and not review["evidence_reference"].strip():
            raise ValueError("A supported follow-up requires a reference to source evidence.")
        counts[case["stratum"]][outcome or "pending"] += 1
    for rid in rows.keys() - seen:
        counts[rows[rid]["stratum"]]["pending"] += 1

    budget = expected["budget_per_queue"]
    strata = {
        h: {**expected["strata"][h], **counts[h]} for h in STRATA
    }

    def endpoints(h, weighted):
        row = strata[h]
        if weighted:
            weight = row["population"] / row["sample"] if row["sample"] else 0
            return weight * row["follow_up_supported"], weight * (row["sample"] - row["no_follow_up_supported"])
        return row["follow_up_supported"], row["population"] - row["no_follow_up_supported"]

    def metrics(weighted):
        both = endpoints("both", weighted)
        left = endpoints("incumbent_only", weighted)
        right = endpoints("challenger_only", weighted)

        def interval(low, high):
            return {"low": round(low / budget, 10), "high": round(high / budget, 10)}

        return {
            "incumbent": interval(both[0] + left[0], both[1] + left[1]),
            "challenger": interval(both[0] + right[0], both[1] + right[1]),
            "challenger_minus_incumbent": interval(right[0] - left[1], right[1] - left[0]),
        }

    pending = sum(row["pending"] for row in counts.values())
    return {
        "interpretation": "Share of queue with source-supported follow-up, never proof of wrongdoing.",
        "data_edition_sha256": expected["dataset_sha256"], "budget_per_queue": budget,
        "status": "incomplete" if pending else "sample_reviewed",
        "pending": pending, "strata": strata,
        "sample_weighted_nonresponse_endpoints_not_confidence_intervals": metrics(True),
        "whole_cohort_logical_bounds_including_unsampled": metrics(False),
    }


def bounded_text(path):
    if not path.is_file() or path.stat().st_size > MAX_INPUT_BYTES:
        raise ValueError("Expected a local file no larger than 64 MiB.")
    return path.read_text(encoding="utf-8-sig")


def unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Repeated JSON object key.")
        result[key] = value
    return result


def load_json(path):
    return json.loads(bounded_text(path), object_pairs_hook=unique_json)


def load_dashboard(path):
    raw = bounded_text(path)
    if path.suffix.casefold() == ".html":
        payloads = re.findall(r'<script id="dataset" type="application/json">([^<]*)</script>', raw)
        if len(payloads) != 1:
            raise ValueError("Expected exactly one embedded dataset in the local dashboard.")
        raw = payloads[0]
    return json.loads(raw, object_pairs_hook=unique_json)


def write_new_json(path, value):
    # Enforce owner-only permissions on POSIX; on Windows use a user-private folder/ACL.
    with open(path, "x", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        json.dump(value, stream, indent=2, ensure_ascii=True, allow_nan=False)
        stream.write("\n")


def write_draw(key_path, worksheet_path, key):
    if key_path.resolve() == worksheet_path.resolve():
        raise ValueError("Private key and blind worksheet must be saved separately.")
    if key_path.exists() or worksheet_path.exists():
        raise ValueError("Choose new key and worksheet files; no existing data will be overwritten.")
    write_new_json(key_path, key)
    with worksheet_path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(worksheet(key))


def load_reviews(path):
    if not path.is_file() or path.stat().st_size > MAX_INPUT_BYTES:
        raise ValueError("Expected a bounded local review worksheet.")
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != CSV_FIELDS:
            raise ValueError("The completed worksheet must preserve the original columns.")
        return list(reader)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("snapshot", help="Freeze a verified local dashboard edition.")
    freeze.add_argument("--dashboard", type=Path, required=True)
    freeze.add_argument("--as-of", required=True, help="Date of the frozen evidence (YYYY-MM-DD).")
    freeze.add_argument("--challenger", choices=("timing", "mixed"), required=True)
    freeze.add_argument("--output", type=Path, required=True)

    for name in ("draw", "summarize"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--snapshot", type=Path, required=True)
        cmd.add_argument("--key", type=Path, required=True, help="Private sampling key; never give it to reviewers.")
        cmd.add_argument("--worksheet", type=Path, required=True)
        if name == "draw":
            cmd.add_argument("--budget", type=int, required=True)
            cmd.add_argument("--sample-size", type=int, required=True)
            cmd.add_argument("--seed", help="Optional pre-registered 64-character lowercase hex seed.")
    args = parser.parse_args()
    try:
        if args.command == "snapshot":
            result = review_snapshot_from_dashboard(load_dashboard(args.dashboard), args.as_of, args.challenger)
            write_new_json(args.output, result)
            print(f"Frozen {len(result['eligible_ids'])} eligible tenders; no reviewer labels were generated.")
        else:
            frozen = load_json(args.snapshot)
            if args.command == "draw":
                write_draw(args.key, args.worksheet,
                           draw(frozen, args.budget, args.sample_size, args.seed or secrets.token_hex(32)))
                print(f"{args.sample_size} review assignments drawn without outcomes. Keep the key private.")
            else:
                print(json.dumps(summarize(frozen, load_json(args.key), load_reviews(args.worksheet)),
                                 indent=2, allow_nan=False))
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
