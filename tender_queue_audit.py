"""Audit tie sensitivity in a local, integrity-checked tender ranking release."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

from blind_tender_review import digest, is_hex, iso_day, load_dashboard, valid_reference
from release_bundle import DASHBOARD_PATH, active_release

LENSES = ("mixed", "timing")
MODEL_VERSION = "tender-model-policy-v1"
QUEUE_SHARE = 0.05


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _cutoff_stats(scores, selected, incumbent, capacity):
    """Counts and tight overlap bounds under every permissible cutoff tie-break."""
    if not selected:
        above, tied, slots = set(), set(), 0
    else:
        cutoff = min(scores[ref] for ref in selected)
        above = {ref for ref, score in scores.items() if score > cutoff}
        tied = {ref for ref, score in scores.items() if score == cutoff}
        slots = len(selected) - len(above)
    strict_overlap = len(above & incumbent)
    tied_overlap = len(tied & incumbent)
    arbitrary = slots if slots < len(tied) else 0
    low = strict_overlap + max(0, slots - (len(tied) - tied_overlap))
    high = strict_overlap + min(slots, tied_overlap)
    return {
        "selected": len(selected),
        "unfilled_slots": capacity - len(selected),
        "active_records": len(scores),
        "strictly_above_cutoff": len(above),
        "cutoff_equal_records": len(tied),
        "cutoff_slots": slots,
        "required_slots": len(selected) - arbitrary,
        "tie_break_dependent_slots": arbitrary,
        "overlap_with_incumbent": {"observed": len(selected & incumbent), "min": low, "max": high},
    }


def _tie_key(ref):
    return hashlib.sha256(f"99041|0|0|{ref}".encode("ascii")).digest()[:8]


def _validated_lane(entries, lens, capacity):
    scores = {}
    observed = {}
    for ref, value in entries.items():
        _require(isinstance(value, dict) and isinstance(value.get(lens), dict), "Missing or malformed lens.")
        lane = value[lens]
        score, rank, active, queued = (lane.get(k) for k in ("score", "rank", "active", "queued"))
        _require(type(score) in (int, float) and 0 <= score <= 1 and math.isfinite(score),
                 "Invalid alternative-lens score.")
        _require(type(rank) is int and 1 <= rank <= len(entries), "Invalid alternative-lens rank.")
        _require(type(active) is bool and active == (score > 0), "Invalid alternative-lens activity.")
        _require(type(queued) is bool and queued == (active and rank <= capacity),
                 "Invalid alternative-lens selection.")
        observed[ref] = (score, rank)
        if active:
            scores[ref] = score
    ordered = sorted(observed, key=lambda ref: (-observed[ref][0], _tie_key(ref), ref))
    _require(all(observed[ref][1] == i for i, ref in enumerate(ordered, 1)),
             "The alternative lens disagrees with the published scoring and tie-break policy.")
    return scores, {ref for ref in ordered[:capacity] if ref in scores}


def audit_dashboard(payload):
    """Accept a verified v1 dashboard; return only release-level counts, never IDs."""
    _require(isinstance(payload, dict), "Malformed dashboard dataset.")
    snapshot = payload.get("snapshot_id")
    _require(is_hex(snapshot) and snapshot == digest({k: v for k, v in payload.items() if k != "snapshot_id"}),
             "Dashboard snapshot checksum is missing or does not match.")
    try:
        records = payload["tender"]["records"]
        model = payload["tender_model_comparison"]
        entries = model["by_reference"]
        n, capacity = model["eligible_count"], model["capacity"]
        excluded = model["excluded_evaluation_count"]
        periods = model["periods"]
        dates = {period: (iso_day(periods[period]["start"]), iso_day(periods[period]["end"]))
                 for period in ("training", "calibration", "evaluation")}
    except (KeyError, TypeError) as exc:
        raise ValueError("Missing or unsupported tender model comparison.") from exc
    _require(model.get("version") == MODEL_VERSION and model.get("status") == "ready"
             and model.get("queue_share") == QUEUE_SHARE,
             "Unsupported or unavailable tender model comparison.")
    _require(isinstance(records, list) and isinstance(entries, dict)
             and type(n) is int and n == len(entries) and n > 0
             and type(excluded) is int and excluded >= 0 and n + excluded == len(records)
             and type(capacity) is int and capacity == max(1, round(QUEUE_SHARE * n)),
             "Invalid frozen cohort or review capacity.")
    _require(all(start <= end for start, end in dates.values())
             and dates["training"][1] < dates["calibration"][0]
             and dates["calibration"][1] < dates["evaluation"][0],
             "Invalid frozen chronological coverage.")
    _require(type(periods["evaluation"].get("count")) is int and periods["evaluation"]["count"] == len(records),
             "Frozen holdout count disagrees with the tender records.")
    start, end = dates["evaluation"]
    incumbent_ranks = {}
    for rec in records:
        _require(isinstance(rec, dict), "Malformed frozen tender record.")
        ref, rank, day = rec.get("bid_reference"), rec.get("rank"), iso_day(rec.get("published_date"))
        _require(valid_reference(ref) and not ref.startswith("0") and ref not in incumbent_ranks
                 and type(rank) is int and 1 <= rank <= len(records) and start <= day <= end,
                 "Malformed tender identity, incumbent rank, or publication date.")
        incumbent_ranks[ref] = rank
    _require(len(set(incumbent_ranks.values())) == len(records) and set(entries) <= incumbent_ranks.keys(),
             "Incumbent ranks or model cohort do not match the published tenders.")
    incumbent = {ref for ref, rank in incumbent_ranks.items() if rank <= capacity}
    lanes = {}
    for lens in LENSES:
        scores, selected = _validated_lane(entries, lens, capacity)
        lanes[lens] = dict(_cutoff_stats(scores, selected, incumbent, capacity),
                           inactive_records=n - len(scores))
    return {
        "schema_version": 1, "model_version": MODEL_VERSION, "snapshot_id": snapshot,
        "evaluation_period": {"start": start.isoformat(), "end": end.isoformat()},
        "incumbent": {"method": "Isolation Forest published rank", "selected": len(incumbent)},
        "eligible_records": n, "not_scored_records": excluded, "capacity": capacity,
        "lenses": lanes,
        "interpretation": (
            "The bounds vary the challenger cutoff tie-break while fixing the incumbent's published top ranks. "
            "They are exact logical limits, not confidence intervals, accuracy estimates, or review outcomes."
        ),
    }


def audit_release(root, expected_release_id=None):
    directory, release_id, manifest = active_release(root)
    if expected_release_id is not None:
        _require(release_id == expected_release_id, "The active release does not match the expected release ID.")
    result = audit_dashboard(load_dashboard(directory / DASHBOARD_PATH))
    _require(result["snapshot_id"] == manifest["snapshot_id"], "The dashboard no longer matches the release.")
    return {"release_id": release_id, **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-root", required=True, type=Path, help="Local directory with a sealed active edition.")
    parser.add_argument("--expected-release-id", help="Optional pin to reject an unexpected active edition.")
    args = parser.parse_args()
    try:
        result = audit_release(args.release_root, args.expected_release_id)
    except (OSError, ValueError, TypeError, RecursionError):
        # Don't echo arbitrary input, case identifiers, private paths, or manifest details.
        parser.error("Cannot verify or audit this active release and tender ranking.")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
