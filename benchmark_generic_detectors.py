"""Reproduce three generic challengers under the original PeerTail v1 replay.

    python benchmark_generic_detectors.py --self-test
    python benchmark_generic_detectors.py --output my-generic-detectors.json

This is a retrospective, scenario-eligible replay, not a prospective queue or
a study of real procurement outcomes. No per-record data is emitted.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import warnings

import numpy as np
import pandas as pd
import sklearn
from sklearn.covariance import MinCovDet
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import RobustScaler
from threadpoolctl import threadpool_limits

import benchmark_peer_tail as v1

METHODS = ("FrozenTail5", "NoveltyLOF20", "RobustMCD")
VERSION = "generic-chronological-v1"


class GenericDetectors:
    """Non-updating numerical scores, fitted on the five incumbent columns."""
    def __init__(self, training):
        training = np.asarray(training, dtype=float)
        if (training.ndim != 2 or training.shape[1] != 5 or len(training) < 30
                or not np.isfinite(training).all()):
            raise ValueError("Expected five finite features and at least 30 training rows.")
        self.n = len(training)
        self.refs = [np.sort(col) for col in training.T]
        self.scaler = RobustScaler().fit(training)
        z = self.scaler.transform(training)
        self.lof = LocalOutlierFactor(n_neighbors=20, novelty=True, n_jobs=1).fit(z)
        self.mcd = MinCovDet(random_state=42).fit(z)

    def score(self, x):
        x = np.asarray(x, dtype=float)
        if x.ndim != 2 or x.shape[1] != len(self.refs) or not np.isfinite(x).all() or not len(x):
            raise ValueError("Expected nonempty matrix of five finite features.")
        z = self.scaler.transform(x)
        terms = []
        for ref, column in zip(self.refs, x.T):
            # Inclusive ties; add-one counts avoid extrapolating or reporting
            # infinite surprise. This fixed-reference analogue is not PyOD ECOD.
            left = (1 + np.searchsorted(ref, column, side="right")) / (self.n + 1)
            right = (1 + self.n - np.searchsorted(ref, column, side="left")) / (self.n + 1)
            terms.append(-np.log(np.minimum(left, right)))
        return {
            METHODS[0]: np.sum(terms, axis=0),
            METHODS[1]: -self.lof.score_samples(z),
            METHODS[2]: self.mcd.mahalanobis(z),
        }


def replay(detectors, natural, scenario, index, stable_ids):
    """Leave eligible cohort, edits, RNG calls and blind tie keys as in v1."""
    eligible = scenario.eligible
    n = len(eligible)
    if n < 20:
        return {"scenario": scenario.label, "eligible": n, "omitted": "fewer than 20 eligible"}
    k = max(1, round(v1.QUEUE_SHARE * n))
    rng = np.random.default_rng(v1.DRAW_SEED + index)
    changed = detectors.score(scenario.synthetic)
    ids = stable_ids[eligible]
    stats = {name: [] for name in METHODS}
    for trial in range(v1.TRIALS):
        picked = rng.choice(n, k, replace=False)
        labels = np.zeros(n, dtype=bool)
        labels[picked] = True
        tie = v1.stable_tie_keys(ids, index, trial)
        for name in METHODS:
            mixed = natural[name][eligible].copy()
            mixed[picked] = changed[name][picked]
            result = v1.fixed_budget_metrics(labels, mixed, tie, k)
            stats[name].append([result["recall_at_k"], result["average_precision"]])
    return {
        "scenario": scenario.label, "eligible": n, "review_budget": k, "edits_per_trial": k,
        "metrics": {name: dict(zip(("recovery_at_k", "average_precision"),
                                   np.mean(values, axis=0).tolist())) for name, values in stats.items()},
    }


def domain_report(kind, data):
    if kind == "award":
        frame = v1.make_features(v1.load_awards(data))
        keys, date, id_column = v1.FEATURES, "award_date", "record_id"
    else:
        frame = v1.tender_features(v1.build_integrated_data(data).tenders)
        keys, date, id_column = v1.TENDER_FEATURES, "published_day", "bid_reference"
    frame = frame.sort_values([date, id_column], kind="mergesort")
    groups, matrices = v1.split_features(frame, keys)
    heldout = matrices["Evaluation"]
    ids = groups["Evaluation"][id_column].astype(str).to_numpy()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        detectors = GenericDetectors(matrices["Training"])
    natural = detectors.score(heldout)
    cases = v1.make_scenarios(kind, groups["Evaluation"], heldout)
    rows = [replay(detectors, natural, case, i, ids) for i, case in enumerate(cases)]
    scored = [row for row in rows if "metrics" in row]
    if not scored:
        raise ValueError("No eligible scenario could be scored.")
    return {
        "feature_columns": list(keys),
        "periods": {period: {"rows": len(df), "first_date": str(df[date].min())[:10],
                             "last_date": str(df[date].max())[:10]} for period, df in groups.items()},
        "robust_covariance_rank": int(np.linalg.matrix_rank(detectors.mcd.covariance_)),
        "fit_warning_types": sorted({w.category.__name__ for w in caught}),
        "macro_equal_weight_per_scored_scenario": {
            name: {metric: float(np.mean([r["metrics"][name][metric] for r in scored]))
                   for metric in ("recovery_at_k", "average_precision")} for name in METHODS
        },
        "scenarios": rows,
    }


def build_report(data, domain):
    data = Path(data)
    inputs = sorted(data.glob("*.csv")) + sorted((data / "official").glob("*.csv"))
    if not inputs:
        raise ValueError("No input CSVs found.")
    return {
        "version": VERSION, "harness": "Original benchmark_peer_tail.py v1",
        "data_edition_sha256": {p.relative_to(data).as_posix(): sha256(p.read_bytes()).hexdigest() for p in inputs},
        "package_versions": {"python": platform.python_version(), "numpy": np.__version__,
                             "pandas": pd.__version__, "scikit-learn": sklearn.__version__},
        "budget_share": v1.QUEUE_SHARE, "draw_seed": v1.DRAW_SEED, "tie_seed": v1.TIE_SEED,
        "trials_per_scenario": v1.TRIALS,
        "fixed_specification": {
            "FrozenTail5": "All five features: sum negative log of smaller inclusive add-one training tail. ECOD-inspired; not library ECOD/COPOD.",
            "NoveltyLOF20": "Negative sklearn novelty score_samples; training-only robust scaling; Euclidean distance; 20 neighbors.",
            "RobustMCD": "Squared Mahalanobis distance to MinCovDet fit on robust-scaled training; support_fraction=None, random_state=42.",
            "fit": "Same five upstream strict-prior features and chronological boundaries as PeerTail v1. Training fit only; calibration period not used by these three challengers. No refit on each scenario or scored batch.",
        },
        "limits": [
            "Hypotheses and one setting per method were fixed before this probe. This is the previously used retrospective evaluation edition, not new or untouched test evidence.",
            "To reproduce v1, each scenario first filters its eligible cohort, then both injection count and K are rounded from that cohort size. Ineligible records are excluded from competition. A deployment-wide fixed-budget evaluation should instead keep all eligible-for-screening records in the queue and filter only mutation candidates.",
            "Each scored scenario gets equal weight. Repeated seeded draws reuse records. Ranking synthetic edits measures neither precision for real issues, legal compliance, wrongdoing nor usefulness to a reviewer.",
            "DPWH is not modeled. Existing app scorer, stored evidence and default review policy are not modified by this research CLI.",
        ],
        "domains": {k: domain_report(k, data) for k in (("award", "tender") if domain == "both" else (domain,))},
    }


def self_test():
    rng = np.random.default_rng(4821)
    x = rng.normal(size=(120, 5))
    x[:20, 0] = 1.0
    detectors = GenericDetectors(x)
    q = np.vstack([x[0], x[6], [100, 100, 100, 100, 100]])
    batch = detectors.score(q)
    for name in METHODS:
        span = np.concatenate([detectors.score(row[None, :])[name] for row in q])
        np.testing.assert_allclose(batch[name], span)
        assert np.isfinite(batch[name]).all()
    manual = -sum(np.log(min(1 + (col <= q[0, j]).sum(), 1 + (col >= q[0, j]).sum()) /
                         (len(x) + 1)) for j, col in enumerate(x.T))
    np.testing.assert_allclose(manual, batch[METHODS[0]][0])
    print("PASS: frozen-reference ties, finite extremes, and single-row/batch equivalence for all detectors.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=v1.ROOT / "data")
    parser.add_argument("--domain", choices=("award", "tender", "both"), default="both")
    parser.add_argument("--output", type=Path, help="Fresh aggregate-only JSON path; refuses to overwrite.")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        if args.self_test:
            self_test()
            return
        if args.output and args.output.exists():
            parser.error("Output path exists; choose a fresh path.")
        report = build_report(args.data_dir, args.domain)
    body = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(body)
    else:
        print(body, end="")


if __name__ == "__main__":
    main()
