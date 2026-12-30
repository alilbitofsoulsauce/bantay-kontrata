"""Run a fixed chronological, same-budget synthetic benchmark for PeerTail and comparators."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import time
from typing import Callable

import numpy as np
from sklearn.metrics import average_precision_score
from sklearn.preprocessing import RobustScaler

from integration import build_integrated_data
from peer_tail import PeerTail
from screen import FEATURES, ROOT, ExtendedForest, load_awards, make_features, new_iforest
from tender_screen import TENDER_FEATURES, tender_features

METHODS = (
    "PeerTail experimental",
    "Univariate tail union",
    "Focused count/window rule",
    "Absolute amount/budget rule",
    "Isolation Forest",
    "Extended Isolation Forest",
)
DRAW_SEED = 15073
TIE_SEED = 99041
TRIALS = 16
QUEUE_SHARE = 0.05


@dataclass(frozen=True)
class Scenario:
    label: str
    eligible: np.ndarray
    synthetic: np.ndarray
    # Absolute edited days in eligible-row order; award scenarios have no tender window.
    synthetic_window_days: np.ndarray | None = None


def split_features(frame, keys):
    """Create exact screen-compatible finite chronological matrices, without fitting SHAP."""
    valid = np.isfinite(frame[list(keys)]).all(axis=1)
    groups = {
        label: frame.loc[valid & frame.split.eq(label)].reset_index(drop=True)
        for label in ("Training", "Calibration", "Evaluation")
    }
    if min(len(group) for group in groups.values()) < 30:
        raise ValueError("All chronological periods need at least 30 rows.")
    return groups, {label: rows[list(keys)].to_numpy(dtype=float) for label, rows in groups.items()}


def make_scenarios(kind: str, evaluation, values: np.ndarray) -> list[Scenario]:
    """Policies, seeds and magnitudes are fixed before computing any result."""
    all_rows = np.arange(len(values))
    cases = []

    def amount(factor: float) -> np.ndarray:
        x = values.copy()
        x[:, 0] += np.log10(factor)
        return x

    if kind == "award":
        for factor in (0.25, 0.5, 2.0, 4.0):
            cases.append(Scenario(f"Amount ×{factor:g}", all_rows, amount(factor)))
        for burst, factor in ((4, 1.0), (12, 1.0), (4, 2.0)):
            cohort = np.flatnonzero(evaluation.recent_other_vendors.to_numpy() >= burst)
            x = amount(factor)[cohort]
            prior_award_count = evaluation.prior_award_count.to_numpy()[cohort]
            x[:, 1] = np.minimum(100.0, x[:, 1] + 100 * burst / prior_award_count)
            x[:, 2] += burst
            label = f"Vendor × history +{burst}" if factor == 1.0 else f"Amount ×{factor:g} and history +{burst}"
            cases.append(Scenario(label, cohort, x))
    elif kind == "tender":
        windows = evaluation.notice_window_days.to_numpy()
        for factor in (2.0, 4.0):
            cases.append(Scenario(f"Budget ×{factor:g}", all_rows, amount(factor), windows.copy()))
        for factor, divisor in ((1.0, 1.5), (1.0, 2.0), (2.0, 2.0), (4.0, 2.0)):
            cohort = np.flatnonzero(windows > 1)
            x = amount(factor)[cohort]
            # Keep the absolute count before converting the edit to a peer-feature delta.
            day_counts = np.maximum(1.0, np.floor(windows[cohort] / divisor))
            x[:, 1] += np.log10(day_counts / windows[cohort])
            label = f"Window ÷{divisor:g}" if factor == 1.0 else f"Budget ×{factor:g} and window ÷{divisor:g}"
            cases.append(Scenario(label, cohort, x, day_counts.astype(np.int64)))
    else:
        raise ValueError(f"Unknown domain: {kind}")
    return cases


def fixed_budget_metrics(labels: np.ndarray, scores: np.ndarray, tie_key: np.ndarray, budget: int) -> dict[str, float]:
    """Rank with deterministic blind tie resolution and exactly the same review budget."""
    ranked = np.lexsort((tie_key, -scores))[:budget]
    caught = int(labels[ranked].sum())
    at_cutoff = int((scores == scores[ranked[-1]]).sum())
    return {
        "average_precision": float(average_precision_score(labels, scores)),
        "precision_at_k": caught / budget,
        "recall_at_k": caught / int(labels.sum()),
        "cutoff_tie_count": at_cutoff,
    }


def stable_tie_keys(ids, scenario_index: int, trial: int) -> np.ndarray:
    """Derive blind tie order from stable IDs and a seeded trial; never source order."""
    salt = f"{TIE_SEED}|{scenario_index}|{trial}|"
    return np.array([
        int.from_bytes(sha256((salt + str(item)).encode("utf-8")).digest()[:8], "big") for item in ids
    ], dtype=np.uint64)


def replay_scenario(
    scenario: Scenario,
    natural: dict[str, np.ndarray],
    transform: Callable[[np.ndarray], dict[str, np.ndarray]],
    scenario_index: int,
    stable_ids: np.ndarray,
) -> dict:
    """Replay fixed substitutions; every ranker receives the exact same records and tie key."""
    n = len(scenario.eligible)
    if n < 20:
        return {"scenario": scenario.label, "eligible": n, "reason": "fewer than 20 eligible"}
    k = max(1, round(QUEUE_SHARE * n))
    draw = np.random.default_rng(DRAW_SEED + scenario_index)
    eligible_ids = stable_ids[scenario.eligible]
    changed = transform(scenario.synthetic)
    results = {name: [] for name in METHODS}
    for trial in range(TRIALS):
        idx = draw.choice(n, k, replace=False)
        labels = np.zeros(n, dtype=bool)
        labels[idx] = True
        tie_key = stable_tie_keys(eligible_ids, scenario_index, trial)
        for name in METHODS:
            observed = natural[name][scenario.eligible]
            values = observed.copy()
            values[idx] = changed[name][idx]
            report = fixed_budget_metrics(labels, values, tie_key, k)
            deltas = values[idx] - observed[idx]
            report["paired_win"] = float((deltas > 0).mean() + 0.5 * (deltas == 0).mean())
            results[name].append(report)
    return {
        "scenario": scenario.label,
        "eligible": n,
        "synthetic_per_trial": k,
        "review_budget": k,
        "scores": {
            name: {key: float(np.mean([trial[key] for trial in items])) for key in items[0]}
            for name, items in results.items()
        },
    }


def score_batch_timing(scorer, x, repeats=5):
    scorer(x)
    times = []
    for _ in range(repeats):
        start = time.perf_counter_ns()
        scorer(x)
        times.append((time.perf_counter_ns() - start) / 1_000_000)
    return round(float(np.median(times)), 4)


def run_domain(kind: str, frame, keys, date_col: str, record_column: str, explain_id: str | None) -> dict:
    frame = frame.sort_values([date_col, record_column], kind="mergesort")
    groups, matrix = split_features(frame, keys)
    stable_ids = groups["Evaluation"][record_column].astype(str).to_numpy()
    fit, calibration, evaluation = (matrix[key] for key in ("Training", "Calibration", "Evaluation"))
    start = time.perf_counter_ns()
    candidate = PeerTail.fit(kind, fit, calibration)
    candidate_fit = (time.perf_counter_ns() - start) / 1_000_000
    start = time.perf_counter_ns()
    forest = new_iforest().fit(fit)
    if_fit = (time.perf_counter_ns() - start) / 1_000_000
    start = time.perf_counter_ns()
    scaler = RobustScaler().fit(fit)
    extended = ExtendedForest(scaler.transform(fit))
    eif_fit = (time.perf_counter_ns() - start) / 1_000_000

    def if_score(x):
        return -forest.score_samples(x)

    def eif_score(x):
        return extended.score(scaler.transform(x))[0]

    def transform(x):
        empirical = candidate.rank(x)
        return dict(zip(METHODS, (
            empirical["score"],
            empirical["union"],
            empirical["focused"],
            np.abs(x[:, 0]),
            if_score(x),
            eif_score(x),
        )))

    natural = transform(evaluation)
    scores = [
        replay_scenario(case, natural, transform, i, stable_ids)
        for i, case in enumerate(make_scenarios(kind, groups["Evaluation"], evaluation))
    ]
    completed = [item["scores"] for item in scores if "scores" in item]
    metrics = ("average_precision", "precision_at_k", "recall_at_k", "paired_win")
    summary = {
        name: {metric: float(np.mean([item[name][metric] for item in completed])) for metric in metrics}
        for name in METHODS
    }
    out = {
        "rows": {
            key: {
                "count": len(group),
                "start": str(group[date_col].min())[:10],
                "end": str(group[date_col].max())[:10],
            }
            for key, group in groups.items()
        },
        "per_scenario": scores,
        "macro_average_equal_weight_per_scenario": summary,
        "fit_ms": dict(zip(("PeerTail and simple tail rules", "Isolation Forest", "Extended Isolation Forest with scaler"),
                           map(lambda x: round(x, 4), (candidate_fit, if_fit, eif_fit)))),
        "warm_score_ms_for_full_evaluation_batch": {
            "batch_rows": len(evaluation),
            "repeats": 5,
            "PeerTail and simple tail rules": score_batch_timing(candidate.rank, evaluation),
            "Isolation Forest": score_batch_timing(if_score, evaluation),
            "Extended Isolation Forest with scaler": score_batch_timing(eif_score, evaluation),
        },
    }
    if explain_id is not None:
        matches = np.flatnonzero(groups["Evaluation"][record_column].astype(str).to_numpy() == explain_id)
        if len(matches) != 1:
            raise ValueError("Explanation ID must uniquely identify a held-out record in the selected domain.")
        out["example_explanation"] = candidate.explain(evaluation[matches[0]])
    return out


def run_benchmark(data: Path, domain: str = "both", example_id: str | None = None) -> dict:
    evidence_files = sorted(data.glob("*.csv")) + sorted((data / "official").glob("*.csv"))
    report = {
        "benchmark_version": "peer-tail-chronological-v1",
        "queue_share": QUEUE_SHARE,
        "trials_per_scenario": TRIALS,
        "draw_seed": DRAW_SEED,
        "tie_seed": TIE_SEED,
        "interpretation": (
            "Injected feature edits on chronologically held-out records are not fraud labels, "
            "legal determinations, reviewer usefulness, or independent test cases across trials."
        ),
        "primary_input_sha256": {file.relative_to(data).as_posix(): sha256(file.read_bytes()).hexdigest() for file in evidence_files if file.exists()},
        "domains": {},
    }
    if domain in ("award", "both"):
        frame = make_features(load_awards(data))
        report["domains"]["award"] = run_domain("award", frame, FEATURES, "award_date", "record_id", example_id)
    if domain in ("tender", "both"):
        frame = tender_features(build_integrated_data(data).tenders)
        report["domains"]["tender"] = run_domain("tender", frame, TENDER_FEATURES, "published_day", "bid_reference", example_id)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--domain", choices=("award", "tender", "both"), default="both")
    parser.add_argument("--explain-id", help="Explain one held-out record by stable ID (single-domain only).")
    parser.add_argument("--output", type=Path, help="Write JSON report to this path instead of stdout.")
    args = parser.parse_args()
    if args.explain_id and args.domain == "both":
        parser.error("--explain-id requires --domain award or tender.")
    report = json.dumps(run_benchmark(args.data_dir, args.domain, args.explain_id), indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
    else:
        print(report)


if __name__ == "__main__":
    main()
