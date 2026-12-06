"""Compare tender queue policies on a frozen, fixed-capacity synthetic replay.

Only observed input features are perturbed, not underlying tender documents. All
real background rows remain competitors. This cannot evaluate real fraud or review
outcomes. The original chronological cohort is already seen.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from benchmark_peer_tail import make_scenarios, split_features, stable_tie_keys
from contextual_tender_ranker import fit_contextual_tender
from diverse_tender_queue import reciprocal_tender_scores, select_diverse_tender_queue
from integration import build_integrated_data
from peer_tail import PeerTail
from screen import ROOT, new_iforest
from tender_screen import TENDER_FEATURES, tender_features

VERSION = "tender-diversification-replay-v1"
DRAW_SEED = 680183
TIE_NAMESPACE = 31
TRIALS = 16
CAPACITY_RATE = .05
PREVALENCE = (.02, .05, .10)
SOURCES = ("benchmark_tender_challengers.py", "diverse_tender_queue.py", "contextual_tender_ranker.py",
           "benchmark_peer_tail.py", "peer_tail.py", "integration.py", "screen.py", "tender_screen.py")
POOL_NAMES = ("budget", "interval", "combined")
MIXES = {"mixed_equal": (1, 1, 1), "mixed_budget_led": (2, 1, 1),
         "mixed_timing_led": (1, 2, 1)}
SCALAR_METHODS = ("isolation_forest", "peer_tail", "timing_only", "budget_only", "contextual")
POLICIES = (*SCALAR_METHODS, "alternating_lanes", "reciprocal_rank_fusion")


def scenario_family(label):
    return "combined" if " and " in label else "budget" if label.startswith("Budget") else "interval"


def ranked_scores(ids, scores, tie_key):
    """Abstentions are NaN, excluded from rank and AP credit; infinities indicate bugs."""
    values = np.asarray(scores, dtype=float)
    if values.shape != ids.shape or np.isinf(values).any():
        raise ValueError("Expected aligned finite scores or NaN abstentions.")
    valid = np.flatnonzero(np.isfinite(values))
    return valid[np.lexsort((ids[valid], tie_key[valid], -values[valid]))]


def top_metrics(ranking, labels, capacity):
    """Rank AP resolves ties as queue policy does and gives no AP credit to abstaining models."""
    support = int(labels.sum())
    count = int(np.count_nonzero(labels[ranking[:capacity]]))
    hit_positions = np.flatnonzero(labels[ranking]) + 1
    rank_ap = np.sum(np.arange(1, len(hit_positions) + 1) / hit_positions) / support
    reviewed = min(capacity, len(ranking))
    return {"hits": float(count), "reviewed": float(reviewed), "precision_per_slot": count / capacity,
            "recall_at_k": count / support, "rank_average_precision": float(rank_ap),
            "scored_fraction": len(ranking) / len(labels)}


def mixture_counts(total, weights):
    """Deterministic largest remainder allocation with a stable priority on exact ties."""
    expected = np.asarray(weights) * (total / sum(weights))
    counts = np.floor(expected).astype(int)
    missing = total - counts.sum()
    indices = np.lexsort((np.arange(len(weights)), -(expected - counts)))
    counts[indices[:missing]] += 1
    return counts


def _score_arrays(scorer, rows, x):
    context = rows.assign(budget_log_ratio=x[:, 0], window_log_ratio=x[:, 1])[
        ["budget_log_ratio", "window_log_ratio", "mode_group", "classification"]
    ]
    return scorer(context, x)


def _rank_policies(ids, results, tie):
    out = {name: ranked_scores(ids, results[name], tie) for name in SCALAR_METHODS}
    budget, timing = results["budget_lane"], results["timing_only"]
    out["alternating_lanes"] = select_diverse_tender_queue(ids, budget, timing, len(ids), tie_key=tie)
    fused = reciprocal_tender_scores(ids, budget, timing, tie_key=tie)
    out["reciprocal_rank_fusion"] = ranked_scores(ids, fused, tie)
    return out


def _available_pools(scenarios, n):
    idx_in_edit = []
    families = defaultdict(list)
    for i, scenario in enumerate(scenarios):
        lut = np.full(n, -1, dtype=int)
        idx = np.asarray(scenario.eligible, dtype=int)
        if len(set(idx)) != len(idx) or np.any(idx < 0) or np.any(idx >= n):
            raise ValueError("Scenario has duplicate or invalid positions.")
        lut[idx] = np.arange(len(idx))
        idx_in_edit.append(lut)
        families[scenario_family(scenario.label)].append(i)
    if any(len(families[family]) != 2 for family in POOL_NAMES):
        raise ValueError("Frozen scenarios require two severities in each of three families.")
    shared = np.flatnonzero(np.logical_and.reduce([lut >= 0 for lut in idx_in_edit]))
    return idx_in_edit, families, shared


def _profile_summary(metrics):
    by_method = {}
    for method, trials in metrics.items():
        summary = {field: float(np.mean([trial[field] for trial in trials])) for field in trials[0]}
        summary["paired_hits_delta_vs_peer_tail"] = float(np.mean([
            a["hits"] - b["hits"] for a, b in zip(trials, metrics["peer_tail"], strict=True)
        ]))
        by_method[method] = summary
    return by_method


def _designs(scenarios, families, shared):
    for i, scenario in enumerate(scenarios):
        yield scenario.label, scenario_family(scenario.label), np.asarray(scenario.eligible), ((i,),), (1,)
    for label, weights in MIXES.items():
        yield label, "mixed", shared, tuple(tuple(families[k]) for k in POOL_NAMES), weights


def replay(ids, natural, scenarios, changed_scores):
    n = len(ids)
    if n < 30 or len(set(ids)) != n:
        raise ValueError("Need at least thirty unique full evaluation records.")
    k = max(1, round(CAPACITY_RATE * n))
    edit_pos, families, shared = _available_pools(scenarios, n)
    results = {}
    for j, (label, family, pool, edits, weights) in enumerate(_designs(scenarios, families, shared)):
        report = {"family": family, "mutation_eligible": len(pool), "by_prevalence": {}}
        results[label] = report
        for p in PREVALENCE:
            m = max(1, round(p * n))
            if len(pool) < m:
                report["by_prevalence"][str(p)] = {"status": "unavailable", "exact_edits_required": m}
                continue
            count_split = mixture_counts(m, weights)
            trials = {name: [] for name in POLICIES}
            # Rankers share every corruption choice and tie key in paired runs. Trial draws
            # are simulations on one historical cohort, not independent outcome samples.
            for t in range(TRIALS):
                rng = np.random.default_rng(np.random.SeedSequence([DRAW_SEED, j, t]))
                picked = rng.permutation(pool)[:m]
                labels = np.zeros(n, dtype=bool)
                labels[picked] = True
                current = {name: score.copy() for name, score in natural.items()}
                start = 0
                for g, num in enumerate(count_split):
                    indices = picked[start:start + num]
                    start += num
                    for adv, change in enumerate(edits[g]):
                        # Give the extra case from an odd subgroup to opposite severity on
                        # alternating trials; each record receives exactly one intervention.
                        affected = indices[(adv + t) % len(edits[g])::len(edits[g])]
                        location = edit_pos[change][affected]
                        for name in current:
                            current[name][affected] = changed_scores[change][name][location]
                tie = stable_tie_keys(ids, TIE_NAMESPACE + j, t)
                ranks = _rank_policies(ids, current, tie)
                for method, order in ranks.items():
                    trials[method].append(top_metrics(order, labels, k))
            report["by_prevalence"][str(p)] = {
                "status": "ok", "review_capacity": k, "edits_per_trial": m, "realized_prevalence": m / n,
                "family_edit_counts": dict(zip(POOL_NAMES if len(edits) == 3 else (family,), map(int, count_split))),
                "methods": _profile_summary(trials),
            }
    return results


def _summaries(reports):
    output = {}
    for p in PREVALENCE:
        group = defaultdict(list)
        for profile in reports.values():
            record = profile["by_prevalence"][str(p)]
            if record["status"] == "ok" and profile["family"] != "mixed":
                group[profile["family"]].append(record["methods"])
        if any(len(group[k]) != 2 for k in POOL_NAMES):
            output[str(p)] = {"status": "incomplete"}
            continue
        summaries = {}
        for method in POLICIES:
            family_means = {fam: float(np.mean([row[method]["recall_at_k"] for row in group[fam]]))
                            for fam in POOL_NAMES}
            mixed = {key: reports[key]["by_prevalence"][str(p)]["methods"][method]["recall_at_k"]
                     for key in MIXES if reports[key]["by_prevalence"][str(p)]["status"] == "ok"}
            summaries[method] = {
                "single_family_recall": family_means,
                "equal_family_macro_recall": float(np.mean(list(family_means.values()))),
                "worst_family_recall": min(family_means.values()),
                "mixture_recall": mixed,
            }
        output[str(p)] = {"status": "ok", "methods": summaries}
    return output


def run_benchmark(data):
    frame = tender_features(build_integrated_data(data).tenders)
    frame = frame.sort_values(["published_day", "bid_reference"], kind="mergesort")
    groups, views = split_features(frame, TENDER_FEATURES)
    training, calibration, evaluation = (groups[key] for key in ("Training", "Calibration", "Evaluation"))
    if not training.published_day.max() < calibration.published_day.min() <= calibration.published_day.max() < evaluation.published_day.min():
        raise ValueError("Chronological train/calibration/evaluation coverage overlaps.")
    ids = evaluation.bid_reference.astype(str).to_numpy()
    x = views["Evaluation"]
    peer = PeerTail.fit("tender", views["Training"], views["Calibration"])
    forest = new_iforest().fit(views["Training"])
    context = fit_contextual_tender(training, calibration)

    def score(rows, matrix):
        out = peer.rank(matrix)
        return {"isolation_forest": -forest.score_samples(matrix), "peer_tail": out["score"],
                "timing_only": out["focused"], "budget_only": matrix[:, 0],
                "contextual": np.asarray(context.score(rows), dtype=float), "budget_lane": out["channels"][:, 0]}

    natural = _score_arrays(score, evaluation, x)
    scenarios = make_scenarios("tender", evaluation, x)
    changed = [(_score_arrays(score, evaluation.iloc[scenario.eligible], scenario.synthetic)
                if len(scenario.eligible) else {name: np.empty(0) for name in natural}) for scenario in scenarios]
    reports = replay(ids, natural, scenarios, changed)
    published_tie = stable_tie_keys(ids, 0, 0)
    k = max(1, round(len(ids) * CAPACITY_RATE))
    ranks = _rank_policies(ids, natural, published_tie)
    real = {name: {"scored": len(order), "reviewed": min(k, len(order)), "overlap_with_timing_only":
                   len(np.intersect1d(order[:k], ranks["timing_only"][:k])),
                   "overlap_with_peer_tail": len(np.intersect1d(order[:k], ranks["peer_tail"][:k]))}
            for name, order in ranks.items()}
    data_files = sorted(data.glob("*.csv")) + sorted((data / "official").glob("*.csv"))
    return {
        "benchmark_version": VERSION, "draw_seed": DRAW_SEED, "tie_namespace": TIE_NAMESPACE, "trials": TRIALS,
        "numpy": np.__version__, "pandas": pd.__version__, "review_capacity_rate": CAPACITY_RATE,
        "injection_prevalences": PREVALENCE, "mixture_weights_budget_interval_joint": MIXES,
        "interpretation": ("Synthetic ranking only, not real labels or a fresh holdout. AP uses fully tie-resolved "
                           "policy order and has no gain for abstained cases, so AP is not directly comparable to "
                           "threshold-grouped AP in the earlier report. Precision divides by total review slots. "
                           "Full evaluation cohort remains in the denominator for every scenario."),
        "periods": {key: {"count": len(fr), "start": str(fr.published_day.min())[:10],
                          "end": str(fr.published_day.max())[:10]} for key, fr in groups.items()},
        "source_sha256": {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES},
        "input_sha256": {file.relative_to(data).as_posix(): sha256(file.read_bytes()).hexdigest() for file in data_files},
        "untouched_queue_diagnostic": real,
        "summary": _summaries(reports),
        "results": reports,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path, help="New aggregate JSON output path; omitted for stdout.")
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error("Choose a new path; replay does not overwrite existing reports.")
    text = json.dumps(run_benchmark(args.data_dir), indent=2, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
