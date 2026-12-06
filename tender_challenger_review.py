"""Local-only review queues for research challengers; not findings or legal checks."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from benchmark_peer_tail import QUEUE_SHARE, split_features, stable_tie_keys
from contextual_tender_ranker import fit_contextual_tender
from diverse_tender_queue import select_diverse_tender_queue
from integration import build_integrated_data
from peer_tail import PeerTail
from screen import ROOT
from tender_screen import TENDER_FEATURES, tender_features

METHODS = ("contextual", "diverse")
COLUMNS = ("rank", "bid_reference", "method", "score", "budget_signal", "timing_signal", "context_scope")
NOTICE = (
    "Research-only prioritization for a fixed historical cohort. The timing feature uses the "
    "observed portal interval, not a verified legal deadline. Neither selection nor score is a finding."
)


def tender_references(values) -> np.ndarray:
    refs = np.asarray(values, dtype=str)
    if refs.ndim != 1 or len(set(refs)) != len(refs) or any(
        not x.isascii() or not x.isdecimal() or x.startswith("0") for x in refs
    ):
        raise ValueError("Expected distinct canonical decimal tender references.")
    return refs


def contextual_order(refs, scores, capacity):
    scores = np.asarray(scores, dtype=float)
    if scores.shape != refs.shape:
        raise ValueError("Expected one score per tender reference.")
    scorable = np.flatnonzero(np.isfinite(scores) & (scores > 0))
    tie = stable_tie_keys(refs[scorable], 0, 0)
    return scorable[np.lexsort((tie, -scores[scorable]))[:capacity]]


def prepare_review(data_dir: Path, method: str):
    frame = tender_features(build_integrated_data(data_dir).tenders)
    groups, matrices = split_features(frame.sort_values(["published_day", "bid_reference"]), TENDER_FEATURES)
    holdout = groups["Evaluation"]
    refs = tender_references(holdout["bid_reference"].to_numpy())
    k = max(1, round(QUEUE_SHARE * len(refs)))
    detail = {}
    if method == "contextual":
        model = fit_contextual_tender(groups["Training"], groups["Calibration"])
        scores = np.asarray(model.score(holdout), dtype=float)
        selected = contextual_order(refs, scores, k)
        explanations = model.explain(holdout)
        for index in range(len(refs)):
            explanation = explanations[index]
            detail[index] = {
                "score": explanation.get("score"),
                "context_scope": explanation.get("context_scope"),
                "budget_signal": None, "timing_signal": None,
                "explanation": explanation,
            }
    elif method == "diverse":
        ranker = PeerTail.fit("tender", matrices["Training"], matrices["Calibration"])
        channels = ranker.rank(matrices["Evaluation"])["channels"]
        selected = np.asarray(select_diverse_tender_queue(refs, channels[:,0], channels[:,1], k), dtype=int)
        for index, (b, t) in enumerate(channels):
            detail[index] = {
                "score": None, "context_scope": None,
                "budget_signal": float(b), "timing_signal": float(t),
                "explanation": {
                    "status": "ranked by separate quotas",
                    "note": "Budget and timing are separate directional signals, not one combined model score."
                },
            }
    else:
        raise ValueError("Unsupported challenger.")
    if len(selected) > k or len(set(selected)) != len(selected) or np.any((selected < 0) | (selected >= len(refs))):
        raise ValueError("Invalid challenger queue.")
    ranks = {int(index): rank for rank, index in enumerate(selected, 1)}
    return refs, ranks, detail, k


def records_for_csv(refs, ranks, details, method):
    for idx, rank in ranks.items():
        d = details[idx]
        yield {key: value for key, value in {
            "rank": rank, "bid_reference": str(refs[idx]), "method": method,
            "score": d["score"], "budget_signal": d["budget_signal"], "timing_signal": d["timing_signal"],
            "context_scope": d["context_scope"],
        }.items()}


def write_csv(path, rows):
    if path.suffix.lower() != ".csv":
        raise ValueError("Choose a new .csv file for the local export.")
    with path.open("x", newline="", encoding="utf-8") as handle:
        out = csv.DictWriter(handle, fieldnames=COLUMNS)
        out.writeheader()
        out.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=NOTICE)
    parser.add_argument("--method", choices=METHODS, required=True)
    parser.add_argument("--data-dir", type=Path, default=ROOT/"data")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--rank-output", type=Path, help="Create a new local CSV; never overwrite.")
    action.add_argument("--explain-id", help="Inspect one exact historical tender reference without saving.")
    args = parser.parse_args()
    try:
        if args.rank_output and (args.rank_output.suffix.lower() != ".csv" or args.rank_output.exists()):
            raise ValueError("Choose a new .csv file for the local export.")
        if args.explain_id:
            tender_references([args.explain_id])
        refs, ranks, detail, k = prepare_review(args.data_dir, args.method)
        if args.explain_id:
            found = np.flatnonzero(refs == args.explain_id)
            if len(found) != 1:
                raise ValueError("Reference is absent from the frozen evaluation cohort.")
            index = int(found[0])
            print(json.dumps({
                "notice": NOTICE, "method": args.method, "rank_within_queue": ranks.get(index),
                "review_capacity": k, "evaluation_records": len(refs), **detail[index],
            }, indent=2, allow_nan=False))
        else:
            write_csv(args.rank_output, records_for_csv(refs, ranks, detail, args.method))
            print(f"Saved {len(ranks)} research-only selections from {len(refs)} tenders (capacity {k}).")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
