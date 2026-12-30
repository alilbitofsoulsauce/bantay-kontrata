"""Frozen full-cohort tender replay. No labels of fraud, misconduct, or real reviewer utility."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score
from sklearn.preprocessing import RobustScaler

from benchmark_peer_tail import Scenario, make_scenarios, split_features, stable_tie_keys
from integration import build_integrated_data
from peer_tail import PeerTail
from screen import ROOT, ExtendedForest, new_iforest
from tender_screen import TENDER_FEATURES, tender_features

PROTOCOL = "tender-full-cohort-replay-v2"
LEGACY_PROTOCOL = "tender-full-cohort-replay-v1"
DRAW_SEED = 478927
TRIALS = 16
INJECTION_RATES = (0.02, 0.05, 0.10)
CAPACITIES = (0.02, 0.05, 0.10)
PRIMARY_CAPACITY = 0.05
MODEL_NAMES = ("mixed_peer_tail", "timing_only", "upper_budget_only", "raw_short_interval",
               "tail_union", "isolation_forest", "extended_isolation_forest")
SOURCE_FILES = ("benchmark_tender_policy.py", "benchmark_peer_tail.py", "peer_tail.py", "integration.py",
                "screen.py", "tender_screen.py")


def raw_short_interval_scores(days):
    """Rank shorter observed or explicitly edited calendar-day counts first."""
    message = "Raw interval scores require a vector of positive integer calendar days."
    try:
        counts = np.asarray(days, dtype=object)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(message) from exc
    if counts.ndim != 1:
        raise ValueError(message)
    scores = np.empty(len(counts), dtype=np.int64)
    for i, day in enumerate(counts):
        # replay_case uses float64 score matrices; keep every day and tie representable exactly.
        if (isinstance(day, (bool, np.bool_))
                or not isinstance(day, (int, float, np.integer, np.floating))
                or not 1 <= day < 2**53 or day != int(day)):
            raise ValueError(message)
        scores[i] = -int(day)
    return scores


def slots(n, rate):
    return min(n, max(1, round(rate * n)))


def evaluate_one(labels, scores, tie_key, capacities=CAPACITIES):
    """Rank the *entire* scorable population, not just the mutation-eligible subset."""
    n = len(labels)
    m = int(np.count_nonzero(labels))
    if not 0 < m < n or len(scores) != n or len(tie_key) != n or not np.all(np.isfinite(scores)):
        raise ValueError("Expected both classes and finite scores for the full cohort.")
    ranked = np.lexsort((tie_key, -scores))
    ap = float(average_precision_score(labels, scores))
    results = {}
    for rate in capacities:
        k = slots(n, rate)
        caught = int(labels[ranked[:k]].sum())
        results[str(rate)] = {"budget": k, "mean_hits": float(caught), "precision_at_k": caught / k,
                              "recall_at_k": caught / m,
                              "cutoff_tie_count": float(np.count_nonzero(scores == scores[ranked[k-1]]))}
    return {"average_precision": ap, "at_capacity": results}


def replay_case(case: Scenario, ids, natural, changed, scenario_index, *,
                trials=TRIALS, injection_rates=INJECTION_RATES, capacities=CAPACITIES):
    """Preserve natural competitors even when their feature values cannot be perturbed."""
    n = len(ids)
    eligible = np.asarray(case.eligible, dtype=int)
    if (len(set(ids)) != n or eligible.ndim != 1 or np.unique(eligible).size != len(eligible)
            or np.any(eligible < 0) or np.any(eligible >= n)):
        raise ValueError("Full cohort and mutation eligibility must contain unique, valid identifiers.")
    if natural.keys() != changed.keys() or any(len(natural[k]) != n or len(changed[k]) != len(eligible)
                                                for k in natural):
        raise ValueError("Score matrices must align with full rows and mutation-eligible rows respectively.")
    report = {"scenario": case.label, "scored": n, "mutation_eligible": len(eligible), "by_injection_rate": {}}
    for rate in injection_rates:
        m = slots(n, rate)
        if not 0 < m < n or len(eligible) < m:
            report["by_injection_rate"][str(rate)] = {"status": "unavailable",
                "reason": "Too few eligible rows for the specified FULL-cohort replacement rate."}
            continue
        # The same sequence is restarted for each rate, so trials are paired and nested across rates.
        rng = np.random.default_rng(np.random.SeedSequence([DRAW_SEED, scenario_index]))
        totals = {name: [] for name in natural}
        for trial in range(trials):
            selection = rng.permutation(len(eligible))[:m]
            full_idx = eligible[selection]
            y = np.zeros(n, dtype=bool)
            y[full_idx] = True
            tie = stable_tie_keys(ids, scenario_index, trial)
            for name, real_scores in natural.items():
                score = np.array(real_scores, dtype=float, copy=True)
                score[full_idx] = changed[name][selection]
                totals[name].append(evaluate_one(y, score, tie, capacities))
        methods = {}
        for name, draws in totals.items():
            method = {"average_precision": float(np.mean([x["average_precision"] for x in draws])),
                      "at_capacity": {}}
            for cap in capacities:
                stats = [x["at_capacity"][str(cap)] for x in draws]
                method["at_capacity"][str(cap)] = {
                    key: (int(stats[0][key]) if key == "budget" else float(np.mean([x[key] for x in stats])))
                    for key in stats[0]
                }
            methods[name] = method
        report["by_injection_rate"][str(rate)] = {"status": "ok", "synthetic_per_trial": m,
            "realized_prevalence": m/n, "methods": methods}
    return report


def family_summary(scenarios, rates=INJECTION_RATES):
    """Equal weight to budget-only, interval-only and combined; never choose a model per scenario."""
    from collections import defaultdict
    result = {}
    for rate in rates:
        groups = defaultdict(list)
        for case in scenarios:
            record = case["by_injection_rate"][str(rate)]
            if record["status"] != "ok":
                continue
            family = case["family"]
            groups[family].append(record["methods"])
        if set(groups) != {"budget", "interval", "combined"} or any(len(g) != 2 for g in groups.values()):
            result[str(rate)] = {"status":"incomplete", "families": sorted(groups)}
            continue
        summary = {}
        for name in next(iter(groups.values()))[0]:
            families = {}
            for family, rows in groups.items():
                ap = np.mean([row[name]["average_precision"] for row in rows])
                primary = [row[name]["at_capacity"][str(PRIMARY_CAPACITY)] for row in rows]
                families[family] = {"average_precision": float(ap), **{
                    key: float(np.mean([s[key] for s in primary]))
                    for key in ("mean_hits", "recall_at_k", "precision_at_k")
                }}
            summary[name] = {"families": families, "macro": {key: float(np.mean([v[key] for v in families.values()]))
                               for key in next(iter(families.values()))},
                             "lowest_family_recall": min(v["recall_at_k"] for v in families.values())}
        result[str(rate)] = {"status": "ok", "methods": summary}
    return result


def run_benchmark(data_dir):
    frame = tender_features(build_integrated_data(data_dir).tenders)
    frame = frame.sort_values(["published_day", "bid_reference"], kind="mergesort")
    groups, matrices = split_features(frame, TENDER_FEATURES)
    train, cal, eval_x = (matrices[key] for key in ("Training", "Calibration", "Evaluation"))
    rows = groups["Evaluation"]
    ids = rows.bid_reference.astype(str).to_numpy()
    natural_days = raw_short_interval_scores(rows.notice_window_days.to_numpy())
    peer = PeerTail.fit("tender", train, cal)
    forest = new_iforest().fit(train)
    scaler = RobustScaler().fit(train)
    extended = ExtendedForest(scaler.transform(train))

    def transform(x, raw_scores):
        ranks = peer.rank(x)
        return dict(zip(MODEL_NAMES, (ranks["score"], ranks["focused"], x[:, 0], raw_scores,
                    ranks["union"], -forest.score_samples(x), extended.score(scaler.transform(x))[0]), strict=True))

    natural = transform(eval_x, natural_days)
    scenarios = []
    for i, case in enumerate(make_scenarios("tender", rows, eval_x)):
        raw_scores = raw_short_interval_scores(case.synthetic_window_days)
        if len(raw_scores) != len(case.synthetic):
            raise ValueError("Edited calendar days must align with mutation-eligible feature rows.")
        changed = transform(case.synthetic, raw_scores) if len(case.synthetic) else {
            name: np.empty(0) for name in natural}
        item = replay_case(case, ids, natural, changed, i)
        item["family"] = "combined" if " and " in case.label else "budget" if case.label.startswith("Budget") else "interval"
        scenarios.append(item)
    data_files = sorted(data_dir.glob("*.csv")) + sorted((data_dir / "official").glob("*.csv"))
    return {"protocol": PROTOCOL, "draw_seed": DRAW_SEED, "tie_seed": 99041, "trials": TRIALS,
            "injection_rates": INJECTION_RATES, "capacities": CAPACITIES, "primary_capacity": PRIMARY_CAPACITY,
            "raw_short_interval_spec": {
                "source_field": "notice_window_days",
                "unit": "calendar_days",
                "score": "negative integer days; no peer adjustment",
                "edited_days": "unchanged for budget-only; otherwise max(1, floor(observed days / divisor)) before peer ratio conversion",
            },
            "comparison_provenance": {
                "prior_protocol": LEGACY_PROTOCOL,
                "prior_report": "docs/tender_policy_full_cohort_v1.json",
                "prior_raw_short_interval": "negative peer-relative log10 window ratio, not raw calendar days",
                "change_scope": "Only this comparator's scores change; cohorts, edits, draws, tie policy and other methods are unchanged.",
            },
            "interpretation": "Counts recover artificial feature edits in unlabeled real backgrounds. "
                "Tests reuse the existing, previously inspected chronological data; draws overlap and are not independent. "
                "Precision is edit retrieval, NOT positive predictive value for corruption. No reality or legal label is inferred.",
            "periods": {name: {"count": len(group), "start": str(group.published_day.min())[:10],
                               "end": str(group.published_day.max())[:10]} for name, group in groups.items()},
            "feature_keys": list(TENDER_FEATURES),
            "data_sha256": {path.relative_to(data_dir).as_posix(): sha256(path.read_bytes()).hexdigest()
                            for path in data_files},
            "code_sha256": {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCE_FILES},
            "family_summary_at_primary_capacity": family_summary(scenarios), "scenarios": scenarios}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path, help="New local JSON file; default: stdout")
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error("Choose a new output path; existing results are not overwritten.")
    payload = json.dumps(run_benchmark(args.data_dir), indent=2, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
