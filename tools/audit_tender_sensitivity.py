"""Compare the verified tender queue to a refit without classification frequency.

Read-only retrospective experiment. Outputs aggregate data and never changes the live model.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from app import DATA_SCRIPT, load_dashboard_snapshot
from benchmark_peer_tail import make_scenarios
from benchmark_tender_policy import (
    DRAW_SEED, PRIMARY_CAPACITY, TRIALS, family_summary, replay_case, slots,
)
from integration import build_integrated_data
from peer_tail import PeerTail
from release_bundle import model_inputs
from screen import SEED, fit_screen, new_iforest, score_cutoff
from tender_screen import TENDER_FEATURES, run_tender_screen
from tools.verify_xai import verify_screen, verify_tender_lenses


def fit_without_class_share(original):
    # Filter on the full model first. Dropping a column must not admit extra cases.
    eligible = pd.concat(original["groups"].values(), ignore_index=True)
    features = {k: v for k, v in original["features"].items() if k != "prior_class_share"}
    reduced = fit_screen(eligible, features, original["baseline_name"])
    for stage, frame in original["groups"].items():
        if not frame.bid_reference.equals(reduced["groups"][stage].bid_reference):
            raise ValueError("The two models must use the same records in every period.")
    return reduced


def _top(rows, column, capacity):
    return rows.sort_values([column, "bid_reference"], ascending=[False, True]).head(capacity)


def selection_counts(rows, capacity):
    """Count calibrated flags separately from equal-capacity queues."""
    top_if = _top(rows, "anomaly_score", capacity)
    top_eif = _top(rows, "extended_score", capacity)
    lead = TENDER_FEATURES["prior_class_share"]
    fallback = rows.budget_peer_group.isin(["Same mode", "All city tenders"])
    return {
        label: {
            "records": len(group), "if_flags": int(group.review.sum()),
            "eif_flags": int(group.extended_review.sum()),
            "if_top_k": int(top_if.classification.eq(label).sum()),
            "eif_top_k": int(top_eif.classification.eq(label).sum()),
            "if_top_k_led_by_class_share": int((top_if.classification.eq(label) & top_if.top_tree_shap.eq(lead)).sum()),
            "budget_fallbacks": int(fallback.loc[group.index].sum()),
            "if_flags_using_budget_fallback": int((fallback.loc[group.index] & group.review).sum()),
        }
        for label, group in rows.groupby("classification")
    }


def _seed_sensitivity(model, capacity):
    """Vary forest randomness only, recalibrating each fit on the same historical period."""
    views, rows = model["views"], model["eval"]
    reference = set(_top(rows, "anomaly_score", capacity).bid_reference)
    reports = []
    for seed in range(8):
        forest = new_iforest(seed).fit(views["Training"])
        cutoff = score_cutoff(-forest.score_samples(views["Calibration"]))
        scores = -forest.score_samples(views["Evaluation"])
        selected = _top(rows.assign(anomaly_score=scores), "anomaly_score", capacity)
        reports.append({
            "seed": seed, "top_k_overlap_with_reference": len(reference.intersection(selected.bid_reference)),
            "if_flags_by_class": {
                label: int(np.count_nonzero((scores > cutoff) & rows.classification.eq(label).to_numpy()))
                for label in sorted(rows.classification.unique())
            },
        })
    return reports


def synthetic_replay(original, reduced, trials=TRIALS):
    """Reuse the six edit scenarios and paired full-cohort draws from the v2 benchmark."""
    views = original["views"]
    rows = original["eval"]
    ids = rows.bid_reference.astype(str).to_numpy()
    peer = PeerTail.fit("tender", views["Training"], views["Calibration"])
    columns = [list(original["features"]).index(k) for k in reduced["features"]]
    rate = .02

    def score(x):
        tails = peer.rank(x)
        return {
            "if": -original["forest"].score_samples(x),
            "if_without_class_share": -reduced["forest"].score_samples(x[:, columns]),
            "mixed": tails["score"], "timing": tails["focused"],
        }

    natural = score(views["Evaluation"])
    summaries = []
    for i, case in enumerate(make_scenarios("tender", rows, views["Evaluation"])):
        if len(case.eligible) < slots(len(rows), rate):
            raise ValueError("Insufficient eligible tenders for a paired six-scenario replay.")
        item = replay_case(case, ids, natural, score(case.synthetic), i, trials=trials,
                           injection_rates=(rate,), capacities=(PRIMARY_CAPACITY,))
        item["family"] = "combined" if " and " in case.label else "budget" if case.label.startswith("Budget") else "interval"
        summaries.append(item)
    result = family_summary(summaries, (rate,))[str(rate)]
    if result["status"] != "ok":
        raise ValueError("Incomplete tender edit families.")
    return {
        "scenarios": len(summaries), "draw_seed": DRAW_SEED, "trials_per_scenario": trials,
        "edits_per_trial": slots(len(rows), rate), "capacity": slots(len(rows), PRIMARY_CAPACITY),
        "methods": result["methods"],
    }


def audit(dashboard, data_dir):
    snapshot = load_dashboard_snapshot(dashboard)
    if snapshot.expected_inputs != model_inputs(data_dir, ROOT):
        raise ValueError("Rebuild the dashboard with the current code and data before comparison.")
    data = json.loads(snapshot.served_html.split(DATA_SCRIPT, 1)[1].split("</script>", 1)[0])
    original = run_tender_screen(build_integrated_data(data_dir).tenders)
    verify_screen("tender", data["tender"], data["tender"]["records"], original)
    policy = data["tender_model_comparison"]
    queue = verify_tender_lenses(policy, original)
    capacity = queue["capacity"]
    rows = original["eval"]
    if queue["checked_rows"] != len(rows) or capacity != slots(len(rows), PRIMARY_CAPACITY):
        raise ValueError("The comparison requires a common cohort and review budget.")
    reduced = fit_without_class_share(original)
    report = {
        "snapshot_id": snapshot.snapshot_id, "periods": policy["periods"], "capacity": capacity,
        "reference_seed": SEED, "ranking_lenses": queue,
        "scope": "Historical model sensitivity and recovery of artificial edits. No reviewer outcomes.",
    }
    for label, model in (("original", original), ("without_class_share", reduced)):
        report[label] = {
            "features": list(model["features"]),
            "cutoffs": {k: v for k, v in model["cutoffs"].items() if k.endswith("Forest")},
            "max_path_error": float(model["path_errors"].max()),
            "by_classification": selection_counts(model["eval"], capacity),
            "if_refits": _seed_sensitivity(model, capacity),
        }
    for lens in ("mixed", "timing"):
        selected = {ref for ref, info in policy["by_reference"].items() if info[lens]["queued"]}
        queue[lens]["by_classification"] = {
            label: int(group.bid_reference.isin(selected).sum())
            for label, group in rows.groupby("classification")
        }
    report["if_top_k_overlap"] = len(set(_top(rows, "anomaly_score", capacity).bid_reference)
                                     & set(_top(reduced["eval"], "anomaly_score", capacity).bid_reference))
    report["synthetic_replay"] = synthetic_replay(original, reduced)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dashboard", type=Path)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    print(json.dumps(audit(args.dashboard, args.data), indent=2, allow_nan=False))
