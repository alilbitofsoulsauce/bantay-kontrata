"""Four-Pillar Explainable AI (XAI) & Procurement Intelligence Engine for Bantay-Kontrata Tagum."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import json
from itertools import combinations, product
from pathlib import Path
import threading
from typing import Any

import numpy as np
import pandas as pd
import shap
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler

from integration import OFFICIAL_EVIDENCE, IntegratedData, build_integrated_data
from screen import (
    FEATURES,
    MIN_PEERS,
    MISSING_CATEGORY,
    ROOT,
    SEED,
    TEST_FROM,
    TREES,
    XAI_DIGITS,
    ExtendedForest,
    attribution_lead,
    award_prior_context,
    explain_paths,
    local_diffi as compute_local_diffi,
    path_adjustment,
    run_screen,
    score_cutoff,
    strict_prior_window,
    top_tree_shap_labels,
)
from tender_screen import EVALUATION_START, TENDER_FEATURES, comparable_mode, run_tender_screen, tender_prior_context

# --- Domain & Statutory Constants (RA 9184 & RA 12009 IRR Feb 2025) ---
DPWH_FEATURES: dict[str, str] = {
    "cost_abc_ratio_feat": "Contract cost / ABC ratio",
    "abc_log_ratio": "Budget vs. work-type peers",
    "variance_days_feat": "Schedule delay variance (days)",
    "planned_duration_days": "Planned contract duration (days)",
    "barangay_project_density": "Barangay project concentration",
}

RA12009_SVP_MIN_PHP = 1_600_000.0
RA12009_SVP_MAX_PHP = 2_000_000.0
RA9184_SVP_MIN_PHP = 850_000.0
RA9184_SVP_MAX_PHP = 1_000_000.0
PUBLIC_BID_MIN_WINDOW_DAYS = 7.0
ALT_MODE_MIN_WINDOW_DAYS = 3.0
TIGHT_ABC_MIN_RATIO = 0.995
TIGHT_ABC_MAX_RATIO = 1.0005
VENDOR_BURST_30D_MIN = 3
VENDOR_CONCENTRATION_MIN_PCT = 5.0
QUARTER_END_RUSH_MAX_DAYS = 5
DPWH_DELAY_MIN_DAYS = 30.0

DEFAULT_OUTLIER_QUANTILE = 0.95
DPWH_MIN_WORK_TYPE_PEERS = 10
DPWH_DEFAULT_RATIO_FALLBACK = 0.996
DPWH_DEFAULT_DURATION_DAYS = 120.0
DPWH_MIN_CALIBRATION_ROWS = 30

SPLIT_CLUSTER_WINDOW_DAYS = 30
SPLIT_CLUSTER_MIN_AWARDS = 3
SPLIT_CLUSTER_MIN_TOTAL_PHP = 500_000.0
SPLIT_CLUSTER_SVP_LOW_PHP = 800_000.0
SPLIT_CLUSTER_SVP_HIGH_PHP = 2_500_000.0
MAX_TOP_VENDORS = 60
MAX_SPLIT_CLUSTERS = 40
MAX_OVERLAP_LEADS = 120


def _opt_float(value: Any) -> float | None:
    """Safely parse an optional finite float from heterogeneous DataFrame/JSON values."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        if pd.isna(value):
            return None
        parsed = float(value)
        return parsed if np.isfinite(parsed) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _clean_text(value: Any) -> str:
    """Return normalized stripped text, converting missing markers to an empty string."""
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return " ".join(str(value).strip().split())


def _normalize_key(value: Any) -> str:
    """Normalize vendor/category text for case-insensitive grouping."""
    return _clean_text(value).casefold()


def _sanitize_json_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Serialize a DataFrame into JSON-safe Python dicts with no NaN or Infinity."""
    return json.loads(frame.to_json(orient="records", date_format="iso", date_unit="s"))


def _robust_scales(matrix: np.ndarray) -> np.ndarray:
    """Compute per-feature IQR scales with standard deviation and unit fallbacks."""
    iqr = np.percentile(matrix, 75, axis=0) - np.percentile(matrix, 25, axis=0)
    std = np.std(matrix, axis=0)
    return np.where(iqr > 1e-6, iqr, np.where(std > 1e-6, std, 1.0))


def _tree_node_imbalance(tree: Any) -> np.ndarray:
    """Compute Carletti et al. (2023) Induced Imbalance Coefficients lambda(k) in [0.5, 1.0]."""
    lambdas = np.full(tree.node_count, 0.5, dtype=float)
    left = tree.children_left
    right = tree.children_right
    internal_idx = np.flatnonzero(left != right)
    if len(internal_idx) == 0:
        return lambdas

    counts = tree.n_node_samples.astype(float)
    nk = np.maximum(counts[internal_idx], 1.0)
    nl = counts[left[internal_idx]]
    nr = counts[right[internal_idx]]

    raw_imbalance = np.abs(nl - nr) / nk
    min_imbalance = np.where((nk.astype(int) % 2) == 1, 1.0 / nk, 0.0)
    max_imbalance = np.maximum(nk - 2.0, 0.0) / nk
    span = max_imbalance - min_imbalance
    scaled = np.divide(raw_imbalance - min_imbalance, span, out=np.zeros_like(span), where=span > 0)
    lambdas[internal_idx] = np.clip(0.5 + 0.5 * scaled, 0.5, 1.0)
    return lambdas


def compute_imbalance_diffi(
    forest: IsolationForest,
    x: np.ndarray,
    outlier_mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute Global-DIFFI and Local Imbalance-Weighted DIFFI (Carletti et al., 2023).

    @param forest: Fitted scikit-learn IsolationForest estimator.
    @param x: 2D array of shape (n_samples, n_features) to evaluate.
    @param outlier_mask: Optional boolean mask identifying predicted outliers.
    @returns: Tuple of (global_diffi [n_features], local_imbalance_diffi [n_samples, n_features]).
    """
    raw = np.asarray(x, dtype=np.float32)
    if raw.ndim == 1:
        raw = raw.reshape(1, -1) if raw.size > 0 else raw.reshape(0, getattr(forest, "n_features_in_", 0))
    n_samples = len(raw)
    n_features = int(getattr(forest, "n_features_in_", raw.shape[1] if raw.ndim == 2 else 0))

    if n_samples == 0:
        return np.zeros(n_features, dtype=float), np.zeros((0, n_features), dtype=float)

    importance = np.zeros((n_samples, n_features), dtype=float)
    visits = np.zeros((n_samples, n_features), dtype=float)

    for estimator, feat_cols in zip(forest.estimators_, forest.estimators_features_):
        cols = np.asarray(feat_cols, dtype=int)
        tree = estimator.tree_
        lambdas = _tree_node_imbalance(tree)
        route = estimator.decision_path(raw[:, cols]).tocoo()
        is_internal = tree.feature[route.col] >= 0
        visited_rows = route.row[is_internal]
        visited_nodes = route.col[is_internal]
        if len(visited_rows) == 0:
            continue
        visited_features = cols[tree.feature[visited_nodes]]
        depths = np.bincount(visited_rows, minlength=n_samples)
        weights = lambdas[visited_nodes] / np.maximum(depths[visited_rows], 1)
        np.add.at(importance, (visited_rows, visited_features), weights)
        np.add.at(visits, (visited_rows, visited_features), 1.0)

    local_imb = np.divide(importance, visits, out=np.zeros_like(importance), where=visits > 0)

    if outlier_mask is None:
        scores = -forest.score_samples(raw)
        threshold = float(np.quantile(scores, DEFAULT_OUTLIER_QUANTILE))
        mask = scores > threshold
    else:
        mask = np.asarray(outlier_mask, dtype=bool).ravel()
        if len(mask) != n_samples:
            raise ValueError("outlier_mask length must match the number of rows in x.")

    inlier_mask = ~mask
    i_out = importance[mask].sum(axis=0) if np.any(mask) else np.zeros(n_features, dtype=float)
    v_out = visits[mask].sum(axis=0) if np.any(mask) else np.zeros(n_features, dtype=float)
    i_in = importance[inlier_mask].sum(axis=0) if np.any(inlier_mask) else np.zeros(n_features, dtype=float)
    v_in = visits[inlier_mask].sum(axis=0) if np.any(inlier_mask) else np.zeros(n_features, dtype=float)

    cfi_out = np.divide(i_out, v_out, out=np.zeros(n_features, dtype=float), where=v_out > 0)
    cfi_in = np.divide(i_in, v_in, out=np.zeros(n_features, dtype=float), where=v_in > 0)
    global_diffi = np.divide(cfi_out, cfi_in, out=np.zeros(n_features, dtype=float), where=cfi_in > 0)
    return global_diffi, local_imb


def build_shap_waterfall(
    shap_values: np.ndarray | list[float],
    base_path: float,
    sample_size: int,
    feature_names: list[str],
    cutoff: float,
    input_contexts: list[str] | None = None,
) -> dict[str, Any]:
    """Map exact TreeSHAP path-length attributions to Isolation Forest score steps.

    @param shap_values: 1D array/list of TreeSHAP path-length contributions per feature.
    @param base_path: Expected baseline isolation path length E[h(x)].
    @param sample_size: Subsample size used by the Isolation Forest (max_samples_).
    @param feature_names: Ordered human-readable feature labels.
    @param cutoff: Calibrated Isolation Forest anomaly score cutoff.
    @param input_contexts: Optional formatted input descriptions per feature index.
    @returns: Structured waterfall dictionary from baseline path/score to final path/score.
    """
    shap_arr = np.asarray(shap_values, dtype=float).ravel()
    raw_c = float(path_adjustment(max(int(sample_size), 2)))
    path_c = raw_c if raw_c > 0 else 1.0

    curr_path = float(base_path)
    base_score = float(2.0 ** (-curr_path / path_c))
    curr_score = base_score
    order = np.argsort(shap_arr, kind="mergesort")

    steps: list[dict[str, Any]] = []
    for raw_idx in order:
        idx = int(raw_idx)
        val = float(shap_arr[idx])
        p_before = curr_path
        p_after = p_before + val
        s_before = curr_score
        s_after = float(2.0 ** (-p_after / path_c))
        steps.append({
            "feature_index": idx,
            "feature": str(feature_names[idx]) if idx < len(feature_names) else f"Feature {idx}",
            "context": str(input_contexts[idx]) if input_contexts and idx < len(input_contexts) else "",
            "shap_splits": val,
            "path_before": p_before,
            "path_after": p_after,
            "score_before": s_before,
            "score_after": s_after,
            "score_delta": s_after - s_before,
        })
        curr_path = p_after
        curr_score = s_after

    cutoff_val = float(cutoff)
    return {
        "base_path": float(base_path),
        "final_path": curr_path,
        "base_score": base_score,
        "final_score": curr_score,
        "cutoff": cutoff_val,
        "above_cutoff": bool(curr_score > cutoff_val),
        "path_c": path_c,
        "steps": steps,
    }


XAI_METHODS = ("tree_shap", "local_diffi", "exiffi")


def _nullable_xai_vector(values: Any, digits: int | None = None) -> list[float | None] | None:
    """Return a JSON-safe vector without converting invalid values into votes."""
    if values is None:
        return None
    try:
        raw = np.asarray(values, dtype=object)
    except (TypeError, ValueError, OverflowError):
        return [None]
    if raw.ndim != 1:
        return [None]
    result: list[float | None] = []
    for value in raw:
        number = None
        if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, (bool, np.bool_)):
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                pass
        result.append(
            None if number is None or not np.isfinite(number)
            else number if digits is None else round(number, digits)
        )
    return result


def _method_vote(values: Any, names_valid: bool, count: int, signed: bool) -> tuple[int | None, str]:
    vector = _nullable_xai_vector(values)
    if not vector:
        return None, "missing"
    if not names_valid or len(vector) != count or any(value is None for value in vector):
        return None, "invalid"
    return attribution_lead(vector, signed=signed)


def compute_xai_consensus(
    tree_shap: np.ndarray | list[float | None] | None,
    local_diffi: np.ndarray | list[float | None] | None,
    exiffi: np.ndarray | list[float | None] | None,
    feature_names: list[str],
    if_flag: bool,
    eif_flag: bool,
) -> dict[str, Any]:
    """Report overlap among eligible top-feature attributions, not risk direction or causality."""
    names_valid = (
        all(isinstance(name, str) and name.strip() for name in feature_names)
        and len(set(feature_names)) == len(feature_names)
    )
    method_indexes = {}
    method_status = {}
    for method, values in zip(XAI_METHODS, (tree_shap, local_diffi, exiffi)):
        method_indexes[method], method_status[method] = _method_vote(
            values, names_valid, len(feature_names), signed=method == "tree_shap",
        )
    method_tops = {
        method: feature_names[idx] if idx is not None else None
        for method, idx in method_indexes.items()
    }
    votes = [idx for idx in method_indexes.values() if idx is not None]
    eligible_count = len(votes)
    top_idx = None
    agreement_count = 0
    if not votes:
        agreement_status = "no_evidence"
    elif eligible_count == 1:
        top_idx, agreement_count = votes[0], 1
        agreement_status = "single_method"
    else:
        leader = max(votes, key=votes.count)
        leader_count = votes.count(leader)
        if leader_count >= 2:
            top_idx, agreement_count = leader, leader_count
            agreement_status = "unanimous" if leader_count == len(XAI_METHODS) else "majority"
        else:
            agreement_status = "disagreement"

    top_feature = feature_names[top_idx] if top_idx is not None else None
    if agreement_count >= 2:
        overlap = f"{agreement_count}/3 methods rank {top_feature} first; this is feature agreement only."
    elif agreement_status == "single_method":
        overlap = f"One eligible method ranks {top_feature} first; there is no cross-method agreement."
    elif agreement_status == "disagreement":
        overlap = "Eligible methods rank different features first; no shared primary feature was established."
    else:
        overlap = "No method supplied a usable unique leading attribution."

    is_if, is_eif = bool(if_flag), bool(eif_flag)
    if not is_if and not is_eif:
        tier, label = "normal", "Not flagged by either forest"
        summary = f"Both forest scores remained at or below their cutoffs. {overlap}"
    elif is_eif and not is_if:
        tier, label = "oblique_only", "EIF-only screen flag"
        summary = f"Extended Isolation Forest crossed its cutoff; the axis-aligned forest did not. {overlap}"
    elif agreement_status == "unanimous":
        tier, label, summary = "high_consensus", "3/3 attribution methods agree", overlap
    elif agreement_status == "majority":
        tier, label, summary = "moderate_consensus", "2/3 attribution methods agree", overlap
    elif agreement_status == "disagreement":
        tier, label, summary = "no_consensus", "No shared leading attribution", overlap
    else:
        tier, label, summary = "insufficient_evidence", "Insufficient methods for agreement", overlap

    return {
        "version": 1,
        "top_feature": top_feature,
        "top_index": top_idx,
        "agreement_status": agreement_status,
        "agreement_count": agreement_count,
        "eligible_count": eligible_count,
        "tier": tier,
        "label": label,
        "both_forests_flag": is_if and is_eif,
        "method_tops": method_tops,
        "method_status": method_status,
        "summary": summary,
    }


def xai_attribution_payload(
    tree_shap: Any,
    local_diffi: Any,
    exiffi: Any,
    feature_names: list[str],
    if_flag: bool,
    eif_flag: bool,
    *,
    digits: int = XAI_DIGITS,
) -> dict[str, Any]:
    """Serialize the classic attribution vectors, then vote on the exact delivered values."""
    vectors = {
        method: _nullable_xai_vector(values, digits)
        for method, values in zip(XAI_METHODS, (tree_shap, local_diffi, exiffi))
    }
    return {
        **vectors,
        "consensus": compute_xai_consensus(**vectors, feature_names=feature_names, if_flag=if_flag, eif_flag=eif_flag),
    }


def _input_number(payload: dict[str, Any], field: str) -> float | None:
    """Allow omitted optional fields, but never discard a supplied malformed value."""
    value = payload.get(field)
    if value is None:
        return None
    parsed = _opt_float(value)
    if isinstance(value, (bool, np.bool_)) or parsed is None:
        raise ValueError(f"{field} must be a finite number.")
    return parsed


def _input_text(payload: dict[str, Any], field: str) -> str:
    value = payload.get(field)
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{field} must be text.")
    return _clean_text(value)


def _local_day(value: Any, field: str) -> pd.Timestamp:
    """Parse a local procurement calendar date; reject missing or invalid dates."""
    text = _clean_text(value)
    try:
        if len(text) != 10 or text[4] != "-" or text[7] != "-":
            raise ValueError
        parsed = pd.Timestamp(text)
        if parsed.date().isoformat() != text or not pd.Timestamp("1900-01-01") <= parsed <= pd.Timestamp("2200-01-01"):
            raise ValueError
        return parsed.normalize()
    except (ValueError, TypeError, OverflowError):
        raise ValueError(f"{field} must be a valid local calendar date (YYYY-MM-DD).") from None


def _history_metadata(history_days: np.ndarray, day: pd.Timestamp, count: int, model_start: pd.Timestamp) -> dict[str, Any]:
    return {
        "as_of_date": day.date().isoformat(),
        "window_start": (day - pd.Timedelta(days=365)).date().isoformat(),
        "window_end_exclusive": day.date().isoformat(),
        "snapshot_first_date": str(history_days[0]) if len(history_days) else None,
        "snapshot_latest_date": str(history_days[-1]) if len(history_days) else None,
        "days_beyond_history": max(0, (day - pd.Timestamp(history_days[-1])).days - 1) if len(history_days) else None,
        "model_applicable_from": model_start.date().isoformat(),
        "peer_count": count,
        "minimum_peer_count": MIN_PEERS,
    }


def _abstained(kind: str, inputs: dict[str, Any], history: dict[str, Any], reason: str, *, insufficient: bool = False) -> dict[str, Any]:
    checks = statutory_procurement_checks(kind, inputs)
    return {
        **inputs, "kind": kind, "input": inputs,
        "status": "abstained", "scoring_status": "insufficient_history" if insufficient else "not_assessable",
        "reason": reason, "history": history, "anomaly_score": None, "extended_score": None,
        "cutoff": None, "extended_cutoff": None, "review": None, "extended_review": None,
        "waterfall": None, "consensus": None, "sensitivity": None, "recourse": None, "counterfactual": None,
        "statutory_checks": checks, "statutory_flags": checks, "budget_assessment": budget_comparability(kind, inputs),
        "peer_ids": [], "peers": [], "nearest_peers": [],
    }


def _history_gap(kind: str, inputs: dict[str, Any], history: dict[str, Any]) -> dict[str, Any] | None:
    """The preceding window ends yesterday. Its tail must fit inside the dated extract."""
    if history["days_beyond_history"]:
        return _abstained(
            kind, inputs, history,
            f"The latest {kind} in this extract is dated {history['snapshot_latest_date']}. "
            "The requested lookback extends beyond the extract. Refresh the source history before scoring.",
            insufficient=True,
        )
    return None


def _check_svp_ceiling(row: dict[str, Any]) -> dict[str, str] | None:
    """Prompt review near a configured band; never infer governing rule from amount."""
    mode_text = " ".join(
        _clean_text(row.get(key)) for key in ("procurement_mode", "official_procurement_mode", "mode_group")
    ).casefold()
    if "small value" not in mode_text:
        return None
    amount = _opt_float(row.get("approved_budget_php")) or _opt_float(row.get("contract_amount"))
    if amount is None or not (
        RA12009_SVP_MIN_PHP <= amount <= RA12009_SVP_MAX_PHP
        or RA9184_SVP_MIN_PHP <= amount <= RA9184_SVP_MAX_PHP
    ):
        return None
    return {
        "code": "svp_rule_applicability",
        "title": "Small-value procurement rule not assessable",
        "severity": "info",
        "status": "not_assessable",
        "detail": f"The reported amount (₱{amount:,.2f}) is near a screening band. The amount alone does not prove an applicable ceiling or breach.",
        "document_to_check": "Verify the approved plan, procuring entity classification, regime and transition dates, and governing BAC resolution.",
    }


def _check_solicitation_window(row: dict[str, Any]) -> dict[str, str] | None:
    """Describe apparently short portal intervals without resolving legal applicability."""
    window = _opt_float(row.get("notice_window_days"))
    mode = (_clean_text(row.get("procurement_mode")) or _clean_text(row.get("official_procurement_mode"))).casefold()
    if window is None or window <= 0:
        return None
    known_mode = "public bidding" in mode or "competitive bidding" in mode
    if not ((known_mode and window < PUBLIC_BID_MIN_WINDOW_DAYS)
            or ("small value" in mode and window < ALT_MODE_MIN_WINDOW_DAYS)):
        return None
    return {
        "code": "compressed_bid_window",
        "title": "Short reported posting interval",
        "severity": "info",
        "status": "not_assessable",
        "detail": f"The reported interval is {window:g} calendar day(s). The closing field may not be the submission deadline, and the applicable posting rule has not been verified.",
        "document_to_check": "Check the signed invitation or RFQ and any amendments for exact posting, submission and opening timestamps.",
    }


def budget_comparability(kind: str, row: dict[str, Any]) -> dict[str, Any]:
    """Return a ratio only when its numerator and denominator are confirmed to cover the same scope."""
    if kind == "dpwh":
        amount = _opt_float(row.get("contract_cost_php"))
        abc = _opt_float(row.get("abc_php"))
        linked = bool(_clean_text(row.get("dpwh_contract_id")))
        source = "Contract cost and ABC fields on the same DPWH contract record."
    else:
        evidence = row.get("budget_evidence")
        linked = isinstance(evidence, dict) and (
            evidence.get("comparability") == "verified_same_scope"
            and _clean_text(evidence.get("source_url")).startswith(("https://", "http://"))
            and bool(_clean_text(evidence.get("source_locator")))
            and bool(_clean_text(evidence.get("scope_id")))
        )
        amount = _opt_float(evidence.get("amount_php")) if linked else None
        abc = _opt_float(evidence.get("budget_php")) if linked else None
        source = f"{evidence['source_url']} · {evidence['source_locator']}" if linked else ""
    if not linked or amount is None or abc is None or amount <= 0 or abc <= 0:
        return {
            "status": "not_assessable",
            "ratio": None,
            "reason": "The available evidence does not verify both amounts for the same contract or lot. An award export or partial tender aggregate is not sufficient.",
        }
    ratio = amount / abc
    if not np.isfinite(ratio):
        return {"status": "not_assessable", "ratio": None, "reason": "The ratio cannot be represented reliably."}
    return {"status": "comparable", "ratio": ratio, "source": source}


def _dpwh_recorded_cost_leads(projects: pd.DataFrame) -> dict[str, dict[str, str]]:
    """Compare the two recorded peso amounts, never imputed features or what-if inputs."""
    columns = ["dpwh_contract_id", "contract_cost_php", "abc_php"]
    if not all(col in projects for col in columns):
        return {}

    def centavos(raw: Any) -> int | None:
        if isinstance(raw, (bool, np.bool_)) or not isinstance(
            raw, (str, int, float, Decimal, np.integer, np.floating),
        ):
            return None
        try:
            amount = Decimal(str(raw))
            if not amount.is_finite() or amount <= 0 or not (0 < float(amount) < float("inf")):
                return None
            numerator, denominator = amount.as_integer_ratio()
        except (InvalidOperation, ValueError, OverflowError):
            return None
        value, remainder = divmod(numerator * 100, denominator)
        return None if remainder else value

    def pesos(cents: int) -> str:
        return f"₱{cents // 100:,}.{cents % 100:02d}"

    # Match the existing near-budget screening band; this is not a legal threshold.
    upper_n, upper_d = Decimal(str(TIGHT_ABC_MAX_RATIO)).as_integer_ratio()
    leads: dict[str, dict[str, str]] = {}
    # The scoring pipeline stringifies IDs, so do not attach evidence to an ambiguous key.
    unique = ~projects["dpwh_contract_id"].astype(str).duplicated(keep=False)
    for key, cost, abc in projects.loc[unique, columns].itertuples(index=False, name=None):
        if not isinstance(key, str) or not key or key != key.strip() or key.casefold() in {
            "nan", "none", "null", "n/a", "na", "<na>", "nat", "unknown", "-", "true", "false",
        }:
            continue
        cost, abc = centavos(cost), centavos(abc)
        if cost is None or abc is None or cost * upper_d <= abc * upper_n:
            continue
        leads[key] = {
            "code": "dpwh_recorded_cost_above_abc",
            "title": "Recorded contract cost exceeds recorded ABC",
            "status": "signal",
            "severity": "review",
            "detail": (
                f"DPWH contract {key}: recorded contract cost {pesos(cost)}; "
                f"recorded approved budget for the contract (ABC) {pesos(abc)}; "
                f"difference {pesos(cost - abc)}. These fields alone do not establish "
                "what was paid, whether a variation was approved, or wrongdoing."
            ),
            "document_to_check": (
                "Compare the signed approved budget, notice of award, signed contract and any "
                "approved variation orders. Match the contract ID, scope and effective dates."
            ),
        }
    return leads


def _check_tight_abc_margin(kind: str, row: dict[str, Any]) -> dict[str, str] | None:
    assessment = budget_comparability(kind, row)
    if assessment["status"] == "not_assessable":
        possible_fields = {
            "award": ("approved_budget_php", "award_export_abc_php"),
            "tender": ("observed_official_award_total_php",),
            "dpwh": ("cost_abc_ratio",),
        }
        has_candidate = (
            any(_opt_float(row.get(key)) is not None for key in possible_fields.get(kind, ()))
            or isinstance(row.get("budget_evidence"), dict)
        )
        if not has_candidate:
            return None
        return {
            "code": "budget_scope_unverified",
            "title": "Award-to-budget ratio not assessable",
            "severity": "info",
            "status": "not_assessable",
            "detail": assessment["reason"],
            "document_to_check": "Match the individual lot or contract to its signed approved budget and award document.",
        }
    ratio = assessment["ratio"]
    if not TIGHT_ABC_MIN_RATIO <= ratio <= TIGHT_ABC_MAX_RATIO:
        return None
    return {
        "code": "tight_abc_margin",
        "title": "Observed cost is near the documented budget",
        "severity": "info",
        "status": "signal",
        "detail": f"The observed cost is {ratio * 100:.2f}% of the comparable budget. This ratio does not establish the number of bidders or the quality of competition.",
        "document_to_check": "Abstract of bids, price analysis, and the list of bids received.",
    }


def statutory_procurement_checks(kind: str, row: dict[str, Any]) -> list[dict[str, str]]:
    """Return source-verification prompts and statistical signals, never legal findings.

    @param kind: Screen domain ('award', 'tender', or 'dpwh').
    @param row: Record dictionary containing domain fields.
    @returns: List of triggered check dictionaries with code, title, severity, detail, document_to_check.
    """
    checks: list[dict[str, str]] = []

    svp_check = _check_svp_ceiling(row)
    if svp_check is not None:
        checks.append(svp_check)

    window_check = _check_solicitation_window(row)
    if window_check is not None:
        checks.append(window_check)

    margin_check = _check_tight_abc_margin(kind, row)
    if margin_check is not None:
        checks.append(margin_check)

    if kind == "award":
        simulated = row.get("hypothetical_vendor_overrides") is True
        burst = _opt_float(row.get("vendor_category_30d"))
        if burst is not None and burst >= VENDOR_BURST_30D_MIN:
            checks.append({
                "code": "vendor_30d_burst",
                "title": "30-day same-category vendor concentration",
                "severity": "review",
                "detail": (
                    f"The simulation assigns {int(burst)} same-category awards to the supplier in the prior 30 days."
                    if simulated else
                    f"Awardee received {int(round(burst))} prior award(s) in the same business category "
                    f"within the preceding 30 calendar days in this data. This pattern alone does not establish splitting."
                ),
                "document_to_check": (
                    "Purchase Requests (PRs) across the 30-day window, APP itemization, and Abstract of Quotations."
                ),
            })

        share = _opt_float(row.get("vendor_share_pct"))
        if share is not None and share >= VENDOR_CONCENTRATION_MIN_PCT:
            checks.append({
                "code": "vendor_concentration",
                "title": "High Prior Vendor Award Concentration",
                "severity": "info",
                "detail": (
                    f"The simulated supplier share is {share:.1f}% over the prior 365 days."
                    if simulated else
                    f"This name accounted for {share:.1f}% of award rows in the prior 365-day extract."
                ),
                "document_to_check": (
                    "PhilGEPS Document Request List (DRL), invited supplier registry, and post-qualification report."
                ),
            })

    q_days = _opt_float(row.get("days_to_quarter_end"))
    if q_days is not None and 0 <= q_days <= QUARTER_END_RUSH_MAX_DAYS:
        checks.append({
            "code": "quarter_end_rush",
            "title": "Quarter-End Fiscal Window (≤5 Days)",
            "severity": "info",
            "detail": (
                f"Recorded {int(round(q_days))} calendar day(s) before quarter close; verify delivery "
                f"readiness and allotment timing."
            ),
            "document_to_check": (
                "Obligation Request and Status (ORS), Notice to Proceed (NTP), and Inspection & Acceptance Report (IAR)."
            ),
        })

    if kind == "dpwh":
        variance = _opt_float(row.get("variance_days"))
        if variance is not None and variance >= DPWH_DELAY_MIN_DAYS:
            checks.append({
                "code": "dpwh_schedule_delay",
                "title": "Significant Infrastructure Schedule Overrun (≥30 Days)",
                "severity": "review",
                "detail": (
                    f"Actual completion exceeded target completion by {int(round(variance))} calendar days."
                ),
                "document_to_check": (
                    "DPWH Statement of Work Accomplished (SWA), Time Extension / Suspension Orders, "
                    "and Liquidated Damages computation."
                ),
            })

    for item in checks:
        item.setdefault("status", "signal")
    return checks


def _mutable_spec(kind: str, row: dict[str, Any], x_vec: np.ndarray) -> list[dict[str, Any]]:
    """Build scenario inputs. Historical vendor and mode histories are never editable."""
    if kind == "award":
        peer_med = _opt_float(row.get("peer_median_php")) or 100_000.0
        peer_med = max(peer_med, 1.0)
        return [
            {
                "idx": 0,
                "key": "contract_amount",
                "feature": FEATURES["amount_log_ratio"],
                "to_domain": lambda v, pm=peer_med: round(max(1.0, float(pm * (10.0 ** v))), 2),
                "to_feat": lambda dom, pm=peer_med: float(np.log10(max(dom, 1.0) / pm)),
                "fmt": lambda dom: f"₱{dom:,.2f}",
                "orig_dom": _opt_float(row.get("contract_amount")) or round(peer_med * (10.0 ** float(x_vec[0])), 2),
            },
        ]
    if kind == "tender":
        bud_med = max(_opt_float(row.get("budget_peer_median_php")) or 250_000.0, 1.0)
        win_med = max(_opt_float(row.get("window_peer_median_days")) or 7.0, 1.0)
        return [
            {
                "idx": 0,
                "key": "approved_budget_php",
                "feature": TENDER_FEATURES["budget_log_ratio"],
                "to_domain": lambda v, bm=bud_med: round(max(1.0, float(bm * (10.0 ** v))), 2),
                "to_feat": lambda dom, bm=bud_med: float(np.log10(max(dom, 1.0) / bm)),
                "fmt": lambda dom: f"₱{dom:,.2f}",
                "orig_dom": _opt_float(row.get("approved_budget_php")) or round(bud_med * (10.0 ** float(x_vec[0])), 2),
            },
            {
                "idx": 1,
                "key": "notice_window_days",
                "feature": TENDER_FEATURES["window_log_ratio"],
                "to_domain": lambda v, wm=win_med: float(max(1, int(round(wm * (10.0 ** v))))),
                "to_feat": lambda dom, wm=win_med: float(np.log10(max(1.0, round(dom)) / wm)),
                "fmt": lambda dom: f"{int(round(dom))} days",
                "orig_dom": _opt_float(row.get("notice_window_days")) or float(max(1, int(round(win_med * (10.0 ** float(x_vec[1])))))),
            },
        ]
    if kind == "dpwh":
        specs = [
            {
                "idx": 0,
                "key": "cost_abc_ratio",
                "feature": DPWH_FEATURES["cost_abc_ratio_feat"],
                "to_domain": lambda v: round(max(0.05, float(v)), 4),
                "to_feat": lambda dom: float(max(0.05, dom)),
                "fmt": lambda dom: f"{dom:.4f} ({dom * 100:.2f}% ABC)",
                "orig_dom": round(float(x_vec[0]), 4),
            },
            {
                "idx": 2,
                "key": "variance_days",
                "feature": DPWH_FEATURES["variance_days_feat"],
                "to_domain": lambda v: float(int(round(v))),
                "to_feat": lambda dom: float(int(round(dom))),
                "fmt": lambda dom: f"{int(round(dom)):+d} days",
                "orig_dom": float(int(round(x_vec[2]))),
            },
            {
                "idx": 3,
                "key": "planned_duration_days",
                "feature": DPWH_FEATURES["planned_duration_days"],
                "to_domain": lambda v: float(max(1, int(round(v)))),
                "to_feat": lambda dom: float(max(1, int(round(dom)))),
                "fmt": lambda dom: f"{int(round(dom))} days",
                "orig_dom": float(max(1, int(round(x_vec[3])))),
            },
        ]
        return [spec for spec in specs if not (
            spec["key"] == "variance_days" and row.get("delay_status") == "unknown"
        )]
    raise ValueError(f"Unsupported counterfactual kind: {kind!r}")


def _snapped_quantile_grid(train_col: np.ndarray, spec: dict[str, Any], n_points: int) -> np.ndarray:
    """Generate round-trip domain-snapped empirical quantile candidates for one mutable feature."""
    raw_q = np.quantile(train_col, np.linspace(0.05, 0.95, n_points))
    extras = np.array([np.median(train_col)])
    merged = np.concatenate([raw_q, extras])
    snapped = [spec["to_feat"](spec["to_domain"](float(val))) for val in merged]
    return np.unique(np.asarray(snapped, dtype=float))


def _format_recourse_changes(
    specs: list[dict[str, Any]],
    x_orig: np.ndarray,
    x_best: np.ndarray,
) -> list[dict[str, Any]]:
    """Build structured domain-unit change entries for altered mutable features."""
    changes: list[dict[str, Any]] = []
    for spec in specs:
        idx = spec["idx"]
        if x_best[idx] == x_orig[idx]:
            continue
        from_dom = float(spec["orig_dom"])
        to_dom = float(spec["to_domain"](float(x_best[idx])))
        if from_dom == to_dom:
            continue
        changes.append({
            "feature": str(spec["feature"]),
            "key": str(spec["key"]),
            "from_display": str(spec["fmt"](from_dom)),
            "to_display": str(spec["fmt"](to_dom)),
            "from_val": round(from_dom, 4),
            "to_val": round(to_dom, 4),
        })
    return changes


def compute_counterfactual_recourse(
    kind: str,
    row: dict[str, Any],
    x_vec: np.ndarray,
    result: dict[str, Any],
) -> dict[str, Any]:
    """Find minimal sparse mutable procurement adjustments that bring IF score <= cutoff.

    @param kind: Screen domain ('award', 'tender', or 'dpwh').
    @param row: Record metadata dictionary used for domain unit conversions.
    @param x_vec: 1D feature vector of shape (5,).
    @param result: Fitted screen dictionary containing 'forest', 'cutoffs', and 'views'.
    @returns: Counterfactual recourse dictionary with validity, sparsity, changes, and narrative.
    """
    x_orig = np.asarray(x_vec, dtype=float).ravel().copy()
    forest: IsolationForest = result["forest"]
    cutoff = float(result["cutoffs"]["Isolation Forest"])
    orig_score = float(-forest.score_samples(x_orig[None, :])[0])

    if orig_score <= cutoff:
        return {
            "valid": True,
            "sparsity": 0,
            "original_score": orig_score,
            "recourse_score": orig_score,
            "cutoff": cutoff,
            "changes": [],
            "scope": "isolation_forest_sensitivity",
            "narrative": "The original model score is at or below its cutoff. This does not resolve an audit question.",
        }

    train = result["views"]["Training"]
    scales = _robust_scales(train)
    specs = _mutable_spec(kind, row, x_orig)

    best_vec: np.ndarray | None = None
    best_score = orig_score
    is_valid = False
    for size in range(1, len(specs) + 1):
        points = (25, 13, 7)[min(size, 3) - 1]
        candidates = []
        for chosen in combinations(specs, size):
            grids = [_snapped_quantile_grid(train[:, spec["idx"]], spec, points) for spec in chosen]
            values = np.array(list(product(*grids)), dtype=float)
            if not len(values):
                continue
            indices = [spec["idx"] for spec in chosen]
            # Never let domain rounding introduce an unreported feature change.
            for col, spec in enumerate(chosen):
                same = values[:, col] == spec["to_feat"](spec["orig_dom"])
                values[same, col] = x_orig[spec["idx"]]
            changed = np.any(values != x_orig[indices], axis=1)
            trial = np.repeat(x_orig[None, :], int(changed.sum()), axis=0)
            trial[:, indices] = values[changed]
            if len(trial):
                candidates.append(trial)
        if not candidates:
            continue
        matrix = np.vstack(candidates)
        scores = -forest.score_samples(matrix)
        passing = np.flatnonzero(scores <= cutoff)
        if len(passing):
            sub = matrix[passing]
            sparsity = np.sum(sub != x_orig[None, :], axis=1)
            distances = np.sum(np.abs(sub - x_orig[None, :]) / scales[None, :], axis=1)
            picked = int(passing[np.lexsort((distances, sparsity))[0]])
            best_vec, best_score, is_valid = matrix[picked], float(scores[picked]), True
            break
        picked = int(np.argmin(scores))
        if float(scores[picked]) < best_score:
            best_vec, best_score = matrix[picked], float(scores[picked])

    final_vec = best_vec if best_vec is not None else x_orig
    changes = _format_recourse_changes(specs, x_orig, final_vec)
    sparsity = len(changes)
    change_phrases = "; ".join(f"{c['feature']} from {c['from_display']} to {c['to_display']}" for c in changes)

    if is_valid and changes:
        narrative = (
            f"Changing {sparsity} model input(s) in simulation ({change_phrases}) moves the Isolation Forest "
            f"score from {orig_score:.4f} to {best_score:.4f}. This is sensitivity, not a procurement correction or audit finding."
        )
    else:
        narrative = (
            f"No tested input scenario fell at or below the {cutoff:.4f} cutoff "
            f"(best score {best_score:.4f} vs. {orig_score:.4f}). This does not establish a procurement issue."
        )

    return {
        "valid": bool(is_valid),
        "scope": "isolation_forest_sensitivity",
        "sparsity": int(sparsity),
        "original_score": orig_score,
        "recourse_score": best_score,
        "cutoff": cutoff,
        "changes": changes,
        "narrative": narrative,
    }


def compute_2d_decision_surface(
    result: dict[str, Any],
    fx: int,
    fy: int,
    grid_size: int = 24,
) -> dict[str, Any]:
    """Compute orthogonal IF vs oblique EIF + ExIFFI 2D anomaly contours on (fx, fy).

    @param result: Fitted screen dictionary with views, forest, extended, scaler, cutoffs, features.
    @param fx: Horizontal feature index (0..n_features-1).
    @param fy: Vertical feature index (0..n_features-1), distinct from fx.
    @param grid_size: Mesh resolution per axis (default 24).
    @returns: Compact 4-decimal contour dictionary for interactive canvas rendering.
    """
    feature_names = list(result["features"].values())
    n_features = len(feature_names)
    if grid_size < 2:
        raise ValueError("grid_size must be at least 2.")
    if not (0 <= fx < n_features and 0 <= fy < n_features) or fx == fy:
        raise ValueError(f"fx ({fx}) and fy ({fy}) must be distinct valid feature indices in 0..{n_features - 1}.")

    combined = np.vstack([result["views"]["Training"], result["views"]["Evaluation"]])
    medians = np.median(result["views"]["Training"], axis=0)

    def _axis_grid(col_idx: int) -> np.ndarray:
        low, high = np.percentile(combined[:, col_idx], [2.0, 98.0])
        span = float(high - low)
        if span <= 1e-9:
            return np.linspace(float(low) - 1.0, float(high) + 1.0, grid_size)
        pad = 0.05 * span
        return np.linspace(float(low) - pad, float(high) + pad, grid_size)

    x_grid = _axis_grid(fx)
    y_grid = _axis_grid(fy)
    xx, yy = np.meshgrid(x_grid, y_grid, indexing="xy")

    mesh = np.repeat(medians[None, :], grid_size * grid_size, axis=0)
    mesh[:, fx] = xx.ravel()
    mesh[:, fy] = yy.ravel()

    if_flat = -result["forest"].score_samples(mesh)
    eif_flat, exiffi_mesh = result["extended"].score(result["scaler"].transform(mesh), explain=True)

    totals = exiffi_mesh.sum(axis=1)
    pair_sums = exiffi_mesh[:, fx] + exiffi_mesh[:, fy]
    shares = np.divide(pair_sums, totals, out=np.zeros_like(totals), where=totals > 0)
    pair_share = float(np.mean(shares))

    return {
        "fx": int(fx),
        "fy": int(fy),
        "fx_name": str(feature_names[fx]),
        "fy_name": str(feature_names[fy]),
        "x_grid": [round(float(v), 4) for v in x_grid],
        "y_grid": [round(float(v), 4) for v in y_grid],
        "if_scores": [[round(float(v), 4) for v in row] for row in if_flat.reshape(grid_size, grid_size)],
        "eif_scores": [[round(float(v), 4) for v in row] for row in eif_flat.reshape(grid_size, grid_size)],
        "if_cutoff": round(float(result["cutoffs"]["Isolation Forest"]), 6),
        "eif_cutoff": round(float(result["cutoffs"]["Extended Isolation Forest"]), 6),
        "exiffi_pair_share": round(pair_share, 4),
    }


def find_nearest_peers(
    rows_df: pd.DataFrame,
    x_matrix: np.ndarray,
    target_idx: int | None,
    group_col: str,
    group_val: str,
    id_col: str,
    exclude_id: str | None = None,
    k: int = 4,
    target_vec: np.ndarray | None = None,
) -> list[str]:
    """Return up to k nearest peer IDs using IQR-scaled distance, preferring same-group peers.

    @param rows_df: Candidate DataFrame aligned row-for-row with x_matrix.
    @param x_matrix: 2D feature matrix of shape (n_rows, n_features).
    @param target_idx: Optional index in x_matrix when querying an existing row.
    @param group_col: Column name for peer cohort matching (e.g. category, mode_group, type_of_work).
    @param group_val: Target group value to prioritize.
    @param id_col: Unique identifier column name.
    @param exclude_id: Optional record ID to exclude from returned peers.
    @param k: Maximum number of peer IDs to return.
    @param target_vec: Explicit 1D feature vector when querying a custom/live record.
    @returns: Ordered list of up to k peer identifier strings.
    """
    if k <= 0 or len(rows_df) == 0 or len(x_matrix) == 0:
        return []
    if target_vec is not None:
        vec = np.asarray(target_vec, dtype=float).ravel()
    elif target_idx is not None:
        vec = np.asarray(x_matrix[int(target_idx)], dtype=float).ravel()
    else:
        raise ValueError("Either target_idx or target_vec must be provided.")

    scales = _robust_scales(x_matrix)
    dists = np.linalg.norm((x_matrix - vec[None, :]) / scales[None, :], axis=1)

    ids = rows_df[id_col].astype(str).to_numpy()
    skip_id = str(exclude_id) if exclude_id is not None else (
        str(ids[int(target_idx)]) if target_idx is not None else None
    )
    eligible = np.ones(len(rows_df), dtype=bool)
    if skip_id is not None:
        eligible &= ids != skip_id
    if target_idx is not None and 0 <= int(target_idx) < len(rows_df):
        eligible[int(target_idx)] = False

    chosen: list[str] = []
    if group_col in rows_df.columns and _clean_text(group_val):
        groups = rows_df[group_col].fillna("").astype(str).to_numpy()
        same_idx = np.flatnonzero(eligible & (groups == str(group_val)))
        same_sorted = same_idx[np.argsort(dists[same_idx], kind="mergesort")]
        for idx in same_sorted[:k]:
            chosen.append(str(ids[int(idx)]))

    if len(chosen) < k:
        seen = set(chosen)
        rem_idx = np.flatnonzero(eligible)
        rem_sorted = rem_idx[np.argsort(dists[rem_idx], kind="mergesort")]
        for idx in rem_sorted:
            rec_id = str(ids[int(idx)])
            if rec_id not in seen:
                chosen.append(rec_id)
                seen.add(rec_id)
                if len(chosen) >= k:
                    break

    return chosen


def global_diffi_payload(values: np.ndarray, flags: np.ndarray) -> list[float] | None:
    """The between-group ratio is undefined without both comparison groups."""
    if not flags.any() or flags.all():
        return None
    return [round(float(v), 6) for v in values]


def compute_global_xai_summary(
    forest: IsolationForest,
    x_eval: np.ndarray,
    effects: np.ndarray,
    loc_diffi: np.ndarray,
    exiffi: np.ndarray,
    feature_names: list[str],
    cutoff: float,
) -> dict[str, Any]:
    """Aggregate global feature importance across Global-DIFFI, |TreeSHAP|, Local-DIFFI, and ExIFFI."""
    scores = -forest.score_samples(x_eval)
    glob_diffi, _ = compute_imbalance_diffi(forest, x_eval, outlier_mask=(scores > cutoff))
    return {
        "features": list(feature_names),
        "global_diffi": global_diffi_payload(glob_diffi, scores > cutoff),
        "mean_abs_shap": [round(float(v), 6) for v in np.mean(np.abs(effects), axis=0)],
        "mean_local_diffi": [round(float(v), 6) for v in np.mean(loc_diffi, axis=0)],
        "mean_exiffi": [round(float(v), 6) for v in np.mean(exiffi, axis=0)],
    }


def _dpwh_time_split(projects: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Keep the 2024+ holdout disjoint when using the historical Tagum edition."""
    years = pd.to_numeric(projects["infra_year"], errors="coerce")
    if (years <= 2022).sum() >= 30 and (years == 2023).sum() >= DPWH_MIN_CALIBRATION_ROWS and (years > 2023).any():
        train, calibration = years <= 2022, years == 2023
        return train, calibration, years > 2023
    if (years <= 2021).sum() >= 30 and years.between(2022, 2023).sum() >= DPWH_MIN_CALIBRATION_ROWS and (years > 2023).any():
        train, calibration = years <= 2021, years.between(2022, 2023)
        return train, calibration, years > 2023
    periods = np.sort(years.dropna().astype(int).unique())
    if len(periods) < 3:
        raise ValueError("DPWH models require at least three distinct dated periods.")
    train, calibration, evaluation = years < periods[-2], years == periods[-2], years == periods[-1]
    if min(int(train.sum()), int(calibration.sum()), int(evaluation.sum())) < 2:
        raise ValueError("DPWH models require at least two projects per disjoint chronological period.")
    return train, calibration, evaluation


def _engineer_dpwh_features(
    projects_df: pd.DataFrame,
    flood_links_df: pd.DataFrame | None,
    *,
    training_ids: set[str],
) -> pd.DataFrame:
    """Merge flood-control links and engineer 5 finite infrastructure features for all DPWH rows."""
    frame = projects_df.copy()
    frame["dpwh_contract_id"] = frame["dpwh_contract_id"].astype(str)

    flood_cols = ["flood_map_project_id", "flood_map_component_id", "flood_map_municipality"]
    if flood_links_df is not None and "flood_map_project_id" not in frame.columns:
        avail = ["dpwh_contract_id"] + [c for c in flood_cols if c in flood_links_df.columns]
        sub_flood = flood_links_df[avail].copy()
        sub_flood["dpwh_contract_id"] = sub_flood["dpwh_contract_id"].astype(str)
        frame = frame.merge(sub_flood, on="dpwh_contract_id", how="left", validate="one_to_one")
    for col in flood_cols:
        if col not in frame.columns:
            frame[col] = None
        else:
            frame[col] = frame[col].replace("", None)

    for num_col in ("infra_year", "abc_php", "contract_cost_php", "cost_abc_ratio", "variance_days", "lat", "lon"):
        if num_col in frame.columns:
            frame[num_col] = pd.to_numeric(frame[num_col], errors="coerce")

    train = frame["dpwh_contract_id"].isin(training_ids)
    rough_ratio = frame["cost_abc_ratio"].where(frame["cost_abc_ratio"] > 0)
    valid_calc = frame["contract_cost_php"].gt(0) & frame["abc_php"].gt(0)
    raw_ratio = rough_ratio.where(~valid_calc, frame["contract_cost_php"] / frame["abc_php"])

    def fitted_median(series: pd.Series, default: float) -> float:
        observed = series.loc[train].dropna()
        return float(observed.median()) if not observed.empty else default

    def mapped_work_medians(series: pd.Series, *, min_count: int = 1) -> pd.Series:
        learned = series.loc[train].groupby(frame.loc[train, "type_of_work"]).agg(["median", "count"])
        qualified = learned.loc[learned["count"].ge(min_count), "median"]
        return frame["type_of_work"].map(qualified)

    overall_ratio_med = fitted_median(raw_ratio, DPWH_DEFAULT_RATIO_FALLBACK)
    frame["cost_abc_ratio_feat"] = raw_ratio.fillna(mapped_work_medians(raw_ratio)).fillna(overall_ratio_med)

    pos_abc = frame["abc_php"].where(frame["abc_php"] > 0)
    city_abc_med = fitted_median(pos_abc, 1_000_000.0)
    frame["abc_peer_median_php"] = mapped_work_medians(pos_abc, min_count=DPWH_MIN_WORK_TYPE_PEERS).fillna(city_abc_med)
    frame["abc_log_ratio"] = np.log10((pos_abc / frame["abc_peer_median_php"]).fillna(1.0))

    frame["delay_status"] = np.where(frame["variance_days"].notna(), "observed", "unknown")
    frame["variance_days_feat"] = frame["variance_days"].fillna(fitted_median(frame["variance_days"], 0.0))

    start_dt = pd.to_datetime(frame["start_date"], errors="coerce")
    target_dt = pd.to_datetime(frame["target_end_date"], errors="coerce")
    raw_dur = (target_dt - start_dt).dt.days.astype(float)
    raw_dur = raw_dur.where(raw_dur > 0)
    overall_dur_med = fitted_median(raw_dur, DPWH_DEFAULT_DURATION_DAYS)
    frame["planned_duration_days"] = raw_dur.fillna(mapped_work_medians(raw_dur)).fillna(overall_dur_med)

    brgy = frame["barangay"].fillna("").astype(str).str.strip()
    years = frame["infra_year"]
    history = frame.loc[brgy.ne("") & years.notna(), ["infra_year"]].assign(barangay=brgy)
    public_counts = history.groupby(["barangay", "infra_year"]).size().rename("count").reset_index()
    prior = {
        barangay: (grp["infra_year"].to_numpy(), np.r_[0, grp["count"].cumsum().to_numpy()])
        for barangay, grp in public_counts.groupby("barangay")
    }
    frame["barangay_project_density"] = [
        float(prior[barangay][1][np.searchsorted(prior[barangay][0], year, side="left")])
        if barangay in prior and pd.notna(year) else 0.0
        for barangay, year in zip(brgy, years)
    ]
    return frame


def _build_barangay_summary(scored_df: pd.DataFrame) -> list[dict[str, Any]]:
    """Aggregate DPWH project counts, XAI flags, flood links, delays, and costs per barangay."""
    mapped = scored_df.loc[scored_df["barangay"].fillna("").astype(str).str.strip() != ""].copy()
    mapped["barangay"] = mapped["barangay"].astype(str).str.strip()
    summaries: list[dict[str, Any]] = []
    for brgy, grp in mapped.groupby("barangay", sort=True):
        flood_cnt = int(grp["flood_map_project_id"].notna().sum())
        mean_var = float(grp["variance_days"].dropna().mean()) if grp["variance_days"].notna().any() else 0.0
        cost_vals = grp["contract_cost_php"].fillna(grp["abc_php"]).fillna(0.0)
        summaries.append({
            "barangay": str(brgy),
            "project_count": int(len(grp)),
            "flagged_count": int(grp["review"].sum()),
            "flood_linked_count": flood_cnt,
            "mean_variance_days": round(mean_var, 2),
            "total_cost_php": round(float(cost_vals.sum()), 2),
            "max_anomaly_score": round(float(grp["anomaly_score"].max()), 6),
        })
    return summaries


def run_dpwh_screen(
    projects_df: pd.DataFrame,
    flood_links_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Fit IF + EIF on historical Tagum DPWH infrastructure and score/explain all 336 projects.

    @param projects_df: Tagum DPWH contract DataFrame (336 rows).
    @param flood_links_df: Optional Sumbong sa Pangulo flood-control match DataFrame.
    @returns: Full DPWH screen dictionary with records, XAI vectors, surfaces, and barangay_summary.
    """
    train_mask, cal_mask, eval_mask = _dpwh_time_split(projects_df)
    training_ids = set(projects_df.loc[train_mask, "dpwh_contract_id"].astype(str))
    split = pd.Series(
        np.select([train_mask, cal_mask, eval_mask], ["Training", "Calibration", "Evaluation"], default="Undated"),
        index=projects_df["dpwh_contract_id"].astype(str),
    )
    frame = _engineer_dpwh_features(projects_df, flood_links_df, training_ids=training_ids)
    feat_cols = list(DPWH_FEATURES.keys())
    feat_names = list(DPWH_FEATURES.values())
    frame["split"] = frame["dpwh_contract_id"].map(split)
    train_mask = frame["split"].eq("Training")
    cal_mask = frame["split"].eq("Calibration")
    eval_mask = frame["split"].eq("Evaluation")
    x_all = frame[feat_cols].to_numpy(dtype=float)
    x_train = x_all[train_mask.to_numpy()]
    x_cal = x_all[cal_mask.to_numpy()]

    forest = IsolationForest(
        n_estimators=TREES,
        max_samples=min(256, len(x_train)),
        max_features=1.0,
        contamination="auto",
        random_state=SEED,
        n_jobs=1,
    ).fit(x_train)
    scaler = RobustScaler().fit(x_train)
    extended = ExtendedForest(scaler.transform(x_train), seed=SEED, trees=TREES)

    calibration_scores = {
        "Isolation Forest": -forest.score_samples(x_cal),
        "Extended Isolation Forest": extended.score(scaler.transform(x_cal))[0],
        "Cost/ABC ratio baseline": np.abs(x_cal[:, 0] - np.median(x_train[:, 0])),
    }
    cutoffs = {name: score_cutoff(vals) for name, vals in calibration_scores.items()}

    scores_if = -forest.score_samples(x_all)
    scores_eif, exiffi = extended.score(scaler.transform(x_all), explain=True)
    effects, tree_base, path_errors = explain_paths(forest, x_all, scores=scores_if)
    loc_diffi = compute_local_diffi(forest, x_all)
    glob_diffi, imb_diffi = compute_imbalance_diffi(
        forest, x_all, outlier_mask=(scores_if > cutoffs["Isolation Forest"])
    )

    scored = frame.copy().reset_index(drop=True)
    scored["anomaly_score"] = scores_if
    scored["extended_score"] = scores_eif
    scored["review"] = scores_if > cutoffs["Isolation Forest"]
    scored["extended_review"] = scores_eif > cutoffs["Extended Isolation Forest"]
    scored["tree_path_length"] = tree_base + effects.sum(axis=1)
    scored["top_tree_shap"] = top_tree_shap_labels(effects, feat_names)

    groups = {
        "Training": scored.loc[train_mask.to_numpy()].reset_index(drop=True),
        "Calibration": scored.loc[cal_mask.to_numpy()].reset_index(drop=True),
        "Evaluation": scored.loc[eval_mask.to_numpy()].reset_index(drop=True),
    }
    eval_pos = eval_mask.to_numpy()
    views = {"Training": x_train, "Calibration": x_cal, "Evaluation": x_all[eval_pos], "All": x_all}

    core_result: dict[str, Any] = {
        "processed": scored,
        "groups": groups,
        "views": views,
        "forest": forest,
        "scaler": scaler,
        "extended": extended,
        "cutoffs": cutoffs,
        "calibration_scores": calibration_scores,
        "eval": groups["Evaluation"],
        "all_rows": scored,
        "effects": effects[eval_pos],
        "exiffi": exiffi[eval_pos],
        "local_diffi": loc_diffi[eval_pos],
        "imbalance_diffi": imb_diffi[eval_pos],
        "global_diffi": glob_diffi,
        "tree_base": tree_base,
        "path_errors": path_errors[eval_pos],
        "baseline_name": "Cost/ABC ratio baseline",
        "features": dict(DPWH_FEATURES),
    }

    recorded_cost_leads = _dpwh_recorded_cost_leads(projects_df)
    raw_records = _sanitize_json_records(scored)
    sample_sz = int(forest.max_samples_)
    if_cutoff = float(cutoffs["Isolation Forest"])
    for i, rec in enumerate(raw_records):
        contexts = [
            f"{scored.iloc[i]['cost_abc_ratio_feat']:.4f}",
            f"₱{float(scored.iloc[i]['abc_php']):,.0f} vs ₱{float(scored.iloc[i]['abc_peer_median_php']):,.0f}",
            f"{scored.iloc[i]['variance_days']:+.0f}d (observed)" if rec["delay_status"] == "observed" else "Unknown delay; training median used only as model input",
            f"{scored.iloc[i]['planned_duration_days']:.0f}d",
            f"{int(scored.iloc[i]['barangay_project_density'])} projects in earlier years",
        ]
        rec.update(xai_attribution_payload(
            effects[i], loc_diffi[i], exiffi[i], feat_names, bool(rec["review"]), bool(rec["extended_review"]),
        ))
        rec["imbalance_diffi"] = imb_diffi[i].round(7).tolist()
        rec["waterfall"] = build_shap_waterfall(
            effects[i], tree_base, sample_sz, feat_names, if_cutoff, input_contexts=contexts
        )
        checks_list = statutory_procurement_checks("dpwh", rec)
        if lead := recorded_cost_leads.get(rec["dpwh_contract_id"]):
            # At large amounts a floating ratio can round into the near-budget band.
            checks_list = [check for check in checks_list if check["code"] != "tight_abc_margin"]
            checks_list.append(lead)
        rec["statutory_checks"] = checks_list
        rec["statutory_flags"] = checks_list
        rec["budget_assessment"] = budget_comparability("dpwh", rec)
        rec["peer_ids"] = find_nearest_peers(
            scored, x_all, i, "type_of_work", str(rec.get("type_of_work") or ""),
            "dpwh_contract_id", exclude_id=str(rec["dpwh_contract_id"]), k=4,
        )
        rec_cf = (
            compute_counterfactual_recourse("dpwh", rec, x_all[i], core_result)
            if rec["review"]
            else None
        )
        rec["sensitivity"] = rec_cf
        rec["recourse"] = rec_cf
        rec["counterfactual"] = rec_cf

    raw_records.sort(key=lambda r: (-r["anomaly_score"], r["dpwh_contract_id"]))
    for rank, rec in enumerate(raw_records, start=1):
        rec["rank"] = rank

    core_result["records"] = raw_records
    core_result["recorded_cost_check_available"] = True
    core_result["global_xai"] = compute_global_xai_summary(
        forest, x_all[eval_pos], effects[eval_pos], loc_diffi[eval_pos], exiffi[eval_pos], feat_names, if_cutoff
    )
    core_result["surfaces"] = [
        compute_2d_decision_surface(core_result, 0, 2, grid_size=24),
        compute_2d_decision_surface(core_result, 1, 3, grid_size=24),
    ]
    core_result["barangay_summary"] = _build_barangay_summary(scored)
    return core_result


def _detect_split_clusters(
    reg: pd.DataFrame,
    eval_ids: set[str],
    flagged_ids: set[str],
    eval_scores: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Detect non-overlapping 30-day same-vendor, same-category split-risk clusters in 2024–2025."""
    scores_lookup = eval_scores or {}
    recent = reg.loc[
        reg["award_date"].astype(str).str[:4].isin({"2024", "2025"}) & (reg["_vkey"] != "")
    ].copy()
    if recent.empty:
        return []

    pair_sizes = recent.groupby(["_vkey", "_ckey"], sort=False)["record_id"].transform("size")
    eligible = recent.loc[pair_sizes >= SPLIT_CLUSTER_MIN_AWARDS].sort_values(
        ["_vkey", "_ckey", "_day", "record_id"]
    ).reset_index(drop=True)
    if eligible.empty:
        return []

    clusters: list[dict[str, Any]] = []
    for (_, _), grp in eligible.groupby(["_vkey", "_ckey"], sort=False):
        days = grp["_day"].to_numpy(dtype="datetime64[D]")
        amts = grp["contract_amount"].to_numpy(dtype=float)
        rids = grp["record_id"].astype(str).to_numpy()
        date_strs = grp["award_date"].astype(str).str[:10].to_numpy()
        vendor_name = str(grp["awardee_name"].iloc[0])
        cat_name = str(grp["_cat"].iloc[0])

        candidates: list[tuple[tuple[int, int, int, int, float], int, int, dict[str, Any]]] = []
        right_bounds = np.searchsorted(days, days + np.timedelta64(SPLIT_CLUSTER_WINDOW_DAYS, "D"), side="right")
        for start_i, end_excl in enumerate(right_bounds):
            count = int(end_excl - start_i)
            if count < SPLIT_CLUSTER_MIN_AWARDS:
                continue
            total_amt = float(amts[start_i:end_excl].sum())
            if total_amt < SPLIT_CLUSTER_MIN_TOTAL_PHP:
                continue
            win_ids = list(rids[start_i:end_excl])
            in_eval = [rid for rid in win_ids if rid in eval_ids]
            other_ids = [rid for rid in win_ids if rid not in eval_ids]
            ordered_ids = in_eval + other_ids
            n_flagged = sum(1 for rid in win_ids if rid in flagged_ids)
            peak_score = max((scores_lookup.get(rid, 0.0) for rid in in_eval), default=0.0)
            near_svp = SPLIT_CLUSTER_SVP_LOW_PHP <= total_amt <= SPLIT_CLUSTER_SVP_HIGH_PHP
            priority = (int(len(in_eval) > 0), int(n_flagged > 0), int(near_svp), count, total_amt)
            span_days = int((days[end_excl - 1] - days[start_i]) / np.timedelta64(1, "D"))
            candidates.append((
                priority,
                start_i,
                int(end_excl - 1),
                {
                    "awardee_name": vendor_name,
                    "category": cat_name,
                    "start_date": str(date_strs[start_i]),
                    "end_date": str(date_strs[end_excl - 1]),
                    "span_days": span_days,
                    "award_count": count,
                    "total_amount_php": round(total_amt, 2),
                    "near_svp_ceiling": bool(near_svp),
                    "lead_record_id": ordered_ids[0],
                    "record_ids": ordered_ids,
                    "eval_record_ids": in_eval,
                    "flagged_count": int(n_flagged),
                    "max_anomaly_score": round(float(peak_score), 6),
                },
            ))

        candidates.sort(key=lambda item: item[0], reverse=True)
        used_indices: set[int] = set()
        for _, s_idx, e_idx, info in candidates:
            span_set = set(range(s_idx, e_idx + 1))
            if span_set & used_indices:
                continue
            used_indices.update(span_set)
            clusters.append(info)

    clusters.sort(
        key=lambda c: (
            len(c["eval_record_ids"]) > 0,
            c["flagged_count"],
            c["near_svp_ceiling"],
            c["award_count"],
            c["total_amount_php"],
        ),
        reverse=True,
    )
    return clusters[:MAX_SPLIT_CLUSTERS]


def _build_overlap_leads(
    integrated_data: IntegratedData,
    award_eval_df: pd.DataFrame,
) -> list[dict[str, Any]]:
    """Deduplicate and rank unresolved archive-to-official overlap pairs, prioritizing 2025 queue."""
    unresolved = integrated_data.unresolved_links.copy()
    if unresolved.empty:
        return []

    reg_vendor = dict(
        zip(
            integrated_data.award_register["record_id"].astype(str),
            integrated_data.award_register["awardee_name"].astype(str),
        )
    )
    eval_scores = dict(
        zip(award_eval_df["record_id"].astype(str), award_eval_df["anomaly_score"].astype(float))
    )
    eval_flags = dict(
        zip(award_eval_df["record_id"].astype(str), award_eval_df["review"].astype(bool))
    )

    unresolved["contract_amount_php"] = pd.to_numeric(unresolved["contract_amount_php"], errors="coerce").fillna(0.0)
    cand_counts = unresolved.groupby("record_id")["official_award_reference"].size().to_dict()

    # Keep highest-priority candidate per archive record_id (preferring title_agrees=True)
    sorted_unres = unresolved.sort_values(
        ["record_id", "title_agrees", "official_award_reference"],
        ascending=[True, False, True],
    )
    dedup = sorted_unres.drop_duplicates(subset=["record_id"], keep="first")

    leads: list[dict[str, Any]] = []
    for row in dedup.itertuples(index=False):
        rid = str(row.record_id)
        in_2025 = rid in eval_scores
        score = round(float(eval_scores[rid]), 6) if in_2025 else None
        flagged = bool(eval_flags.get(rid, False))
        leads.append({
            "record_id": rid,
            "official_award_reference": str(row.official_award_reference),
            "award_date": str(row.award_date)[:10],
            "awardee_name": reg_vendor.get(rid, ""),
            "contract_amount_php": round(float(row.contract_amount_php), 2),
            "title_agrees": bool(row.title_agrees),
            "archive_notice_title": _clean_text(row.archive_notice_title),
            "official_notice_title": _clean_text(row.official_notice_title),
            "reason": _clean_text(row.reason),
            "candidate_count": int(cand_counts.get(rid, 1)),
            "in_2025_queue": in_2025,
            "review": flagged,
            "anomaly_score": score,
        })

    leads.sort(
        key=lambda item: (
            item["in_2025_queue"],
            item["review"],
            item["contract_amount_php"],
            item["award_date"],
        ),
        reverse=True,
    )
    return leads[:MAX_OVERLAP_LEADS]


def _compute_all_vendor_profiles(
    award_register: pd.DataFrame,
    award_eval_df: pd.DataFrame,
) -> tuple[list[dict[str, Any]], float]:
    """Build complete vendor concentration profiles across the integrated award register."""
    reg = award_register.copy()
    reg["_vkey"] = reg["awardee_name"].map(_normalize_key)
    reg["_clean_name"] = reg["awardee_name"].astype(str).str.strip()
    reg["_cat"] = reg["business_category"].replace("", MISSING_CATEGORY).fillna(MISSING_CATEGORY)
    reg["_ckey"] = reg["_cat"].map(_normalize_key)
    reg["contract_amount"] = pd.to_numeric(reg["contract_amount"], errors="coerce").fillna(0.0)
    reg["_day"] = pd.to_datetime(reg["award_date"], errors="coerce").dt.normalize()
    reg["_is_2025"] = reg["award_date"].astype(str).str.startswith("2025")

    total_spend = max(float(reg["contract_amount"].sum()), 1.0)
    valid_reg = reg.loc[reg["_vkey"] != ""].copy()
    if valid_reg.empty:
        return [], total_spend

    eval_cp = award_eval_df.copy()
    eval_cp["_vkey"] = eval_cp["awardee_name"].map(_normalize_key)
    eval_valid = eval_cp.loc[eval_cp["_vkey"] != ""]
    if not eval_valid.empty:
        ev_agg = eval_valid.groupby("_vkey", sort=False).agg(
            flags_2025=("review", "sum"),
            max_score_2025=("anomaly_score", "max"),
        )
        flags_by_v = {str(k): int(v) for k, v in ev_agg["flags_2025"].items()}
        max_score_by_v = {str(k): float(v) for k, v in ev_agg["max_score_2025"].items()}
    else:
        flags_by_v, max_score_by_v = {}, {}

    name_counts = (
        valid_reg.groupby(["_vkey", "_clean_name"], sort=False)
        .size()
        .reset_index(name="_n")
        .sort_values(["_vkey", "_n", "_clean_name"], ascending=[True, False, True])
        .drop_duplicates(subset=["_vkey"], keep="first")
    )
    canonical_by_v = dict(zip(name_counts["_vkey"], name_counts["_clean_name"]))

    cat_stats = (
        valid_reg.groupby(["_vkey", "_cat"], sort=False)["contract_amount"]
        .agg(cnt="size", total="sum")
        .reset_index()
        .sort_values(["_vkey", "cnt", "total"], ascending=[True, False, False])
        .drop_duplicates(subset=["_vkey"], keep="first")
    )
    top_cat_by_v = dict(zip(cat_stats["_vkey"], cat_stats["_cat"]))

    v_totals = valid_reg.groupby("_vkey", sort=False).agg(
        total_awards=("contract_amount", "size"),
        total_amount_php=("contract_amount", "sum"),
        awards_2025=("_is_2025", "sum"),
    )

    burst_by_v: dict[str, int] = {str(k): 1 for k in v_totals.index}
    dated = valid_reg.loc[valid_reg["_day"].notna()].sort_values(["_vkey", "_ckey", "_day"])
    if not dated.empty:
        vk_arr = dated["_vkey"].to_numpy()
        ck_arr = dated["_ckey"].to_numpy()
        day_arr = dated["_day"].to_numpy(dtype="datetime64[D]")
        pair_change = np.empty(len(dated), dtype=bool)
        pair_change[0] = True
        pair_change[1:] = (vk_arr[1:] != vk_arr[:-1]) | (ck_arr[1:] != ck_arr[:-1])
        starts = np.flatnonzero(pair_change)
        ends = np.append(starts[1:], len(dated))
        for s_i, e_i in zip(starts, ends):
            seg_len = int(e_i - s_i)
            if seg_len <= 1:
                continue
            vk = str(vk_arr[s_i])
            if seg_len <= burst_by_v.get(vk, 1):
                continue
            seg_days = day_arr[s_i:e_i]
            rights = np.searchsorted(
                seg_days, seg_days + np.timedelta64(SPLIT_CLUSTER_WINDOW_DAYS, "D"), side="right"
            )
            max_w = int((rights - np.arange(seg_len)).max())
            if max_w > burst_by_v.get(vk, 1):
                burst_by_v[vk] = max_w

    profiles: list[dict[str, Any]] = []
    for vkey, row in v_totals.iterrows():
        vk = str(vkey)
        spend = float(row["total_amount_php"])
        flags_cnt = int(flags_by_v.get(vk, 0))
        profiles.append({
            "vendor_key": vk,
            "awardee_name": str(canonical_by_v.get(vk, vk)),
            "total_awards": int(row["total_awards"]),
            "total_amount_php": round(spend, 2),
            "awards_2025": int(row["awards_2025"]),
            "flags_2025": flags_cnt,
            "flagged_awards": flags_cnt,
            "max_burst_30d": int(burst_by_v.get(vk, 1)),
            "top_category": str(top_cat_by_v.get(vk, MISSING_CATEGORY)),
            "share_pct": round(100.0 * spend / total_spend, 4),
            "max_score_2025": round(float(max_score_by_v.get(vk, 0.0)), 6),
        })

    profiles.sort(key=lambda v: (-v["flags_2025"], -v["total_amount_php"], v["awardee_name"]))
    return profiles, total_spend


def build_procurement_intelligence(
    integrated_data: IntegratedData,
    award_eval_df: pd.DataFrame,
) -> dict[str, Any]:
    """Build vendor watchlists, 30-day split-risk clusters, and deduplicated overlap leads.

    @param integrated_data: Reconciled archive + official PhilGEPS IntegratedData bundle.
    @param award_eval_df: Scored 2025 held-out evaluation awards DataFrame.
    @returns: Dictionary containing vendors, split_clusters, overlaps, and summary statistics.
    """
    all_profiles, total_spend = _compute_all_vendor_profiles(integrated_data.award_register, award_eval_df)
    top_vendors = [
        {k: v for k, v in prof.items() if k != "vendor_key"}
        for prof in all_profiles[:MAX_TOP_VENDORS]
    ]

    reg = integrated_data.award_register.copy()
    reg["_vkey"] = reg["awardee_name"].map(_normalize_key)
    reg["_cat"] = reg["business_category"].replace("", MISSING_CATEGORY).fillna(MISSING_CATEGORY)
    reg["_ckey"] = reg["_cat"].map(_normalize_key)
    reg["contract_amount"] = pd.to_numeric(reg["contract_amount"], errors="coerce").fillna(0.0)
    reg["_day"] = pd.to_datetime(reg["award_date"], errors="coerce").dt.normalize()

    eval_ids = set(award_eval_df["record_id"].astype(str))
    flagged_ids = set(award_eval_df.loc[award_eval_df["review"], "record_id"].astype(str))
    eval_scores = dict(zip(award_eval_df["record_id"].astype(str), award_eval_df["anomaly_score"].astype(float)))
    split_clusters = _detect_split_clusters(reg, eval_ids, flagged_ids, eval_scores)
    overlaps = _build_overlap_leads(integrated_data, award_eval_df)

    top10_spend = sum(v["total_amount_php"] for v in sorted(all_profiles, key=lambda x: -x["total_amount_php"])[:10])
    summary = {
        "total_register_awards": int(len(integrated_data.award_register)),
        "distinct_vendors": int(len(all_profiles)),
        "top_vendors_returned": int(len(top_vendors)),
        "top10_vendor_spend_share_pct": round(100.0 * top10_spend / total_spend, 2),
        "split_cluster_count": int(len(split_clusters)),
        "svp_ceiling_cluster_count": int(sum(1 for c in split_clusters if c["near_svp_ceiling"])),
        "unresolved_pair_count": int(len(integrated_data.unresolved_links)),
        "unresolved_unique_records": int(integrated_data.unresolved_links["record_id"].nunique()),
        "overlaps_returned": int(len(overlaps)),
        "overlaps_in_2025_queue": int(sum(1 for o in overlaps if o["in_2025_queue"])),
    }
    return {
        "vendors": top_vendors,
        "split_clusters": split_clusters,
        "overlaps": overlaps,
        "summary": summary,
    }


# Domain input -> (model column, denominator column for log ratios).
WHATIF_INPUTS = {
    "award": {"contract_amount": ("amount_log_ratio", "peer_median_php")},
    "tender": {
        "approved_budget_php": ("budget_log_ratio", "budget_peer_median_php"),
        "notice_window_days": ("window_log_ratio", "window_peer_median_days"),
    },
    "dpwh": {
        "cost_abc_ratio": ("cost_abc_ratio_feat", None),
        "abc_php": ("abc_log_ratio", "abc_peer_median_php"),
        "variance_days": ("variance_days_feat", None),
        "planned_duration_days": ("planned_duration_days", None),
    },
}


class LiveXAIEngine:
    """Thread-safe lazy inference engine for live tender/award XAI triage and what-if simulation."""

    def __init__(self, data_dir: Path = ROOT / "data") -> None:
        self.data_dir = Path(data_dir)
        self._lock = threading.Lock()
        self._initialized = False

        self.integrated_data: IntegratedData | None = None
        self.award_screen: dict[str, Any] | None = None
        self.tender_screen: dict[str, Any] | None = None
        self.dpwh_screen: dict[str, Any] | None = None
        self.award_eval_with_links: pd.DataFrame | None = None
        self.vendor_index: list[dict[str, Any]] = []
        self._vendor_map: dict[str, dict[str, Any]] = {}
        self._explainers: dict[str, shap.TreeExplainer] = {}
        self._global_xai: dict[str, dict[str, Any]] = {}
        self._surface_cache: dict[tuple[str, int, int, int], dict[str, Any]] = {}

    @property
    def is_ready(self) -> bool:
        """Return True once the underlying Tagum models and indices have been loaded."""
        return self._initialized

    @property
    def _loaded(self) -> bool:
        """Compatibility property checked by XAIProvider.is_warmed in app.py."""
        return self._initialized

    def ensure_loaded(self) -> None:
        """Thread-safely initialize Tagum datasets, dual forests, SHAP explainers, and indices."""
        if self._initialized:
            return
        with self._lock:
            if self._initialized:
                return
            data = build_integrated_data(self.data_dir)
            award = run_screen(self.data_dir)
            tender = run_tender_screen(data.tenders)
            dpwh_raw = pd.read_csv(self.data_dir / "tagum_dpwh.csv", dtype={"dpwh_contract_id": str})
            dpwh = run_dpwh_screen(dpwh_raw, data.flood_links)

            award_eval = award["eval"].merge(
                data.award_links[["record_id", *OFFICIAL_EVIDENCE]],
                on="record_id",
                how="left",
                validate="one_to_one",
            )
            all_vendors, _ = _compute_all_vendor_profiles(data.award_register, award_eval)
            vendor_clean = [{k: v for k, v in p.items() if k != "vendor_key"} for p in all_vendors]
            vendor_clean.sort(key=lambda v: (-v["total_awards"], -v["total_amount_php"], v["awardee_name"]))

            self.integrated_data = data
            self.award_screen = award
            self.tender_screen = tender
            self.dpwh_screen = dpwh
            self.award_eval_with_links = award_eval
            self.vendor_index = vendor_clean
            self._vendor_map = {p["vendor_key"]: {k: v for k, v in p.items() if k != "vendor_key"} for p in all_vendors}

            for kind, scr in (("award", award), ("tender", tender), ("dpwh", dpwh)):
                self._explainers[kind] = shap.TreeExplainer(
                    scr["forest"], feature_perturbation="tree_path_dependent"
                )
                x_ev = scr["views"]["Evaluation"]
                loc_d = scr.get("local_diffi")
                if loc_d is None:
                    loc_d = compute_local_diffi(scr["forest"], x_ev)
                self._global_xai[kind] = compute_global_xai_summary(
                    scr["forest"],
                    x_ev,
                    scr["effects"],
                    loc_d,
                    scr["exiffi"],
                    list(scr["features"].values()),
                    float(scr["cutoffs"]["Isolation Forest"]),
                )

            self._initialized = True

    def _explain_single(self, kind: str, scr: dict[str, Any], x_vec: np.ndarray, scores: np.ndarray) -> tuple[np.ndarray, float, np.ndarray]:
        """Compute exact single-row TreeSHAP path attributions and Local-DIFFI weights."""
        row_2d = np.asarray(x_vec, dtype=float).reshape(1, -1)
        raw_shap, base, _ = explain_paths(scr["forest"], row_2d, explainer=self._explainers[kind], scores=scores)
        loc_d = compute_local_diffi(scr["forest"], row_2d)[0]
        return raw_shap[0], base, loc_d

    def _score_explained(
        self, kind: str, scr: dict[str, Any], x_vec: np.ndarray, contexts: list[str] | None = None,
    ) -> dict[str, Any]:
        """Keep draft and what-if results on the same scoring and explanation path."""
        if not np.isfinite(x_vec).all() or np.any(np.abs(x_vec) > np.finfo(np.float32).max):
            raise ValueError("Model inputs are outside the supported numeric range.")
        x = x_vec[None, :]
        scores = -scr["forest"].score_samples(x)
        extended, exiffi = scr["extended"].score(scr["scaler"].transform(x), explain=True)
        effects, base, diffi = self._explain_single(kind, scr, x_vec, scores)
        cutoff = float(scr["cutoffs"]["Isolation Forest"])
        extended_cutoff = float(scr["cutoffs"]["Extended Isolation Forest"])
        flagged, extended_flagged = bool(scores[0] > cutoff), bool(extended[0] > extended_cutoff)
        names = list(scr["features"].values())
        size = int(scr["forest"].max_samples_)
        waterfall = build_shap_waterfall(effects, base, size, names, cutoff, contexts)
        # Strict cutoff decisions use the direct model score even at a numerical tie.
        waterfall["above_cutoff"] = flagged
        result = {
            "feature_names": names, "feature_vector": x_vec.tolist(),
            "anomaly_score": float(scores[0]), "extended_score": float(extended[0]),
            "cutoff": cutoff, "extended_cutoff": extended_cutoff,
            "review": flagged, "extended_review": extended_flagged,
            "tree_base": base, "tree_path_length": float(base + effects.sum()),
            "path_c": float(path_adjustment(size)), "waterfall": waterfall,
            **xai_attribution_payload(effects, diffi, exiffi[0], names, flagged, extended_flagged),
        }
        if contexts is not None:
            _, imbalance = compute_imbalance_diffi(scr["forest"], x, outlier_mask=np.array([flagged]))
            result["imbalance_diffi"] = imbalance[0].round(XAI_DIGITS).tolist()
        return result

    def get_meta(self) -> dict[str, Any]:
        """Return dropdown vocabularies, calibrated cutoffs, global XAI importances, and 4 Tagum presets."""
        self.ensure_loaded()
        assert self.integrated_data is not None
        assert self.award_screen is not None
        assert self.tender_screen is not None
        assert self.dpwh_screen is not None

        categories = sorted({
            str(c).strip()
            for c in self.award_screen["processed"]["category"].dropna().unique()
            if str(c).strip() and str(c).strip() != MISSING_CATEGORY
        })
        modes = sorted({
            str(m).strip()
            for m in self.integrated_data.tenders["procurement_mode"].dropna().unique()
            if str(m).strip()
        })
        classifications = sorted({
            str(c).strip()
            for c in self.integrated_data.tenders["classification"].dropna().unique()
            if str(c).strip()
        })
        presets = [
            {
                "id": "tender_svp_ceiling_rush",
                "kind": "tender",
                "label": "Small-value procurement · Three-day portal interval",
                "description": "Fictional short-window small-value procurement scenario; not a legal determination.",
                "payload": {
                    "notice_title": "[Fictional] Drainage supplies RFQ",
                    "approved_budget_php": 1_965_000.0,
                    "published_date": "2026-03-28",
                    "closing_date": "2026-03-31",
                    "notice_window_days": 3,
                    "procurement_mode": "Negotiated Procurement - Small Value Procurement (Sec. 53.9)",
                    "classification": "Goods",
                },
            },
            {
                "id": "tender_standard_public_bidding",
                "kind": "tender",
                "label": "Standard Competitive Public Bidding · 21 Days",
                "description": "Fictional goods tender with a 21-day posting window.",
                "payload": {
                    "notice_title": "[Fictional] Laboratory supplies invitation",
                    "approved_budget_php": 1_450_000.0,
                    "published_date": "2026-02-10",
                    "closing_date": "2026-03-03",
                    "notice_window_days": 21,
                    "procurement_mode": "Public Bidding",
                    "classification": "Goods",
                },
            },
            {
                "id": "award_split_burst_svp",
                "kind": "award",
                "label": "Five simulated same-category awards in 30 days",
                "description": "Fictional award with simulated same-vendor history; budget comparability is not established.",
                "payload": {
                    "award_title": "[Fictional] Drainage materials award",
                    "awardee_name": "[Fictional] Example Supplier A",
                    "category": "Construction Materials and Supplies",
                    "contract_amount": 982_500.0,
                    "award_date": "2025-09-29",
                    "approved_budget_php": 985_000.0,
                    "procurement_mode": "Negotiated Procurement - Small Value Procurement (Sec. 53.9)",
                    "vendor_category_30d_override": 5,
                    "vendor_share_pct_override": None,
                },
            },
            {
                "id": "award_routine_peer_supply",
                "kind": "award",
                "label": "Routine Peer-Median Supply Award",
                "description": "Fictional mid-quarter goods award to compare with its historical category.",
                "payload": {
                    "award_title": "[Fictional] Office supplies award",
                    "awardee_name": "[Fictional] Example Supplier B",
                    "category": "General Merchandise",
                    "contract_amount": 185_000.0,
                    "award_date": "2025-05-14",
                    "approved_budget_php": 215_000.0,
                    "procurement_mode": "Public Bidding",
                    "vendor_category_30d_override": None,
                    "vendor_share_pct_override": None,
                },
            },
        ]

        for preset in presets:
            preset["fictional"] = True
            preset["label"] = "Fictional · " + preset["label"]
            preset["payload"]["fictional"] = True

        return {
            "categories": categories,
            "modes": modes,
            "procurement_modes": modes,
            "classifications": classifications,
            "cutoffs": {
                "award": self.award_screen["cutoffs"],
                "tender": self.tender_screen["cutoffs"],
                "dpwh": self.dpwh_screen["cutoffs"],
            },
            "features": {
                "award": list(FEATURES.values()),
                "tender": list(TENDER_FEATURES.values()),
                "dpwh": list(DPWH_FEATURES.values()),
            },
            "feature_keys": {
                "award": list(FEATURES.keys()),
                "tender": list(TENDER_FEATURES.keys()),
                "dpwh": list(DPWH_FEATURES.keys()),
            },
            "global_xai": self._global_xai,
            "presets": presets,
        }

    def search_vendors(self, query: str = "", limit: int = 25) -> list[dict[str, Any]]:
        """Search historical Tagum awardees by prefix/substring with spend and 2025 flag stats."""
        self.ensure_loaded()
        cap = max(1, min(int(limit), 100))
        q_norm = _normalize_key(query)
        if not q_norm:
            return self.vendor_index[:cap]

        prefix_hits: list[dict[str, Any]] = []
        sub_hits: list[dict[str, Any]] = []
        for item in self.vendor_index:
            name_norm = item["awardee_name"].casefold()
            if name_norm.startswith(q_norm):
                prefix_hits.append(item)
            elif q_norm in name_norm:
                sub_hits.append(item)
        return (prefix_hits + sub_hits)[:cap]

    def score_custom_tender(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Score a new or hypothetical Tagum tender notice with full 4-pillar XAI and peer context."""
        self.ensure_loaded()
        assert self.integrated_data is not None
        assert self.tender_screen is not None

        abc = _input_number(payload, "approved_budget_php")
        if abc is None or abc <= 0:
            raise ValueError("approved_budget_php must be a positive number.")

        pub_day = _local_day(payload.get("published_date"), "published_date")
        window_val = _input_number(payload, "notice_window_days")
        close_raw = _input_text(payload, "closing_date")
        close_day = _local_day(close_raw, "closing_date") if close_raw else None
        actual_days = (close_day - pub_day).days if close_day is not None else None
        if window_val is None:
            window_val = actual_days
        if window_val is None or not 1 <= window_val <= 365 or window_val != int(window_val):
            raise ValueError("notice_window_days must be a whole number from 1 to 365.")
        window_days = int(window_val)
        if actual_days is not None and actual_days != window_days:
            raise ValueError("closing_date and notice_window_days disagree.")
        try:
            closing_value = (close_day if close_day is not None else pub_day + pd.Timedelta(days=window_days)).strftime("%Y-%m-%d")
        except (ValueError, OverflowError):
            raise ValueError("notice_window_days places the closing date outside supported dates.") from None

        mode_str = _input_text(payload, "procurement_mode")
        class_str = _input_text(payload, "classification")
        title_str = _input_text(payload, "notice_title") or "(Untitled Tender Notice)"
        mode_grp = comparable_mode(mode_str)
        inputs = {
            "notice_title": title_str,
            "fictional": payload.get("fictional") is True,
            "approved_budget_php": round(abc, 2),
            "published_date": pub_day.strftime("%Y-%m-%d"),
            "closing_date": closing_value,
            "notice_window_days": window_days,
            "procurement_mode": mode_str or None,
            "mode_group": mode_grp or None,
            "classification": class_str or None,
        }

        hist = self.tender_screen["processed"]
        hist_days = hist["published_day"].to_numpy(dtype="datetime64[D]")
        target_np = pub_day.to_datetime64().astype("datetime64[D]")
        lo, hi = strict_prior_window(hist_days, target_np, 365)
        history = _history_metadata(hist_days, pub_day, int(hi - lo), EVALUATION_START)
        if gap := _history_gap("tender", inputs, history):
            return gap
        if hi - lo < MIN_PEERS:
            return _abstained("tender", inputs, history, "Not enough tenders were published in the preceding 365 days.", insufficient=True)
        if pub_day < EVALUATION_START:
            return _abstained("tender", inputs, history, "This model edition was not calibrated before the requested date.")
        if not mode_str or not class_str:
            return _abstained("tender", inputs, history, "Procurement mode and classification are required for comparable peers.")
        cohort = tender_prior_context(
            hist["approved_budget_php"].to_numpy(dtype=float), hist["notice_window_days"].to_numpy(dtype=float),
            hist["mode_group"].to_numpy(), hist["classification"].to_numpy(), mode_grp, class_str, lo, hi,
        )
        assert cohort is not None
        bud_med = cohort["budget_peer_median_php"]
        win_med = cohort["window_peer_median_days"]
        prior_mode_share = cohort["prior_mode_share"]
        prior_class_share = cohort["prior_class_share"]
        q_days = int(((pub_day + pd.offsets.QuarterEnd(0)) - pub_day).days)

        x_vec = np.array([
            np.log10(abc / bud_med),
            np.log10(window_days / win_med),
            prior_mode_share,
            prior_class_share,
            float(q_days),
        ], dtype=float)

        scr = self.tender_screen
        contexts = [
            f"₱{abc:,.0f} vs ₱{bud_med:,.0f} peer median",
            f"{window_days}d vs {win_med:.0f}d peer median",
            f"{prior_mode_share:.1f}% prior mode share",
            f"{prior_class_share:.1f}% prior class share",
            f"{q_days}d to quarter end",
        ]

        row_dict = {
            **inputs, **cohort,
            "days_to_quarter_end": q_days,
        }

        eval_all = scr["eval"]
        prior_mask = (eval_all["published_day"].lt(pub_day) & eval_all["published_day"].ge(pub_day - pd.Timedelta(days=365))).to_numpy()
        eval_df = eval_all.loc[prior_mask]
        peer_ids = find_nearest_peers(
            eval_df, scr["views"]["Evaluation"][prior_mask], None, "mode_group", mode_grp,
            "bid_reference", k=4, target_vec=x_vec,
        )
        peer_map = {str(r["bid_reference"]): r for r in _sanitize_json_records(eval_df)}
        peers = [
            {
                "bid_reference": pid,
                "notice_title": peer_map[pid]["notice_title"],
                "approved_budget_php": round(float(peer_map[pid]["approved_budget_php"]), 2),
                "notice_window_days": int(peer_map[pid]["notice_window_days"]),
                "procurement_mode": peer_map[pid]["procurement_mode"],
                "mode_group": peer_map[pid].get("mode_group"),
                "classification": peer_map[pid]["classification"],
                "published_date": str(peer_map[pid]["published_date"])[:10],
                "anomaly_score": round(float(peer_map[pid]["anomaly_score"]), 6),
                "review": bool(peer_map[pid]["review"]),
            }
            for pid in peer_ids
            if pid in peer_map
        ]

        recourse_obj = compute_counterfactual_recourse("tender", row_dict, x_vec, scr)
        checks_obj = statutory_procurement_checks("tender", row_dict)
        return {
            **row_dict,
            "kind": "tender",
            "status": "scored", "scoring_status": "scored", "history": history,
            "input": row_dict,
            **self._score_explained("tender", scr, x_vec, contexts),
            "sensitivity": recourse_obj,
            "recourse": recourse_obj,
            "counterfactual": recourse_obj,
            "statutory_checks": checks_obj,
            "statutory_flags": checks_obj,
            "budget_assessment": budget_comparability("tender", row_dict),
            "peer_ids": peer_ids,
            "peers": peers,
            "nearest_peers": peers,
        }

    def score_custom_award(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Score a new or hypothetical Tagum contract award using real vendor & category history."""
        self.ensure_loaded()
        assert self.award_screen is not None
        assert self.award_eval_with_links is not None

        amount = _input_number(payload, "contract_amount")
        if amount is None or amount <= 0:
            raise ValueError("contract_amount must be a positive number.")

        award_day = _local_day(payload.get("award_date"), "award_date")
        title_str = _input_text(payload, "award_title") or "(Untitled Contract Award)"
        vendor_str = _input_text(payload, "awardee_name")
        cat_str = _input_text(payload, "category") or MISSING_CATEGORY
        abc_opt = _input_number(payload, "approved_budget_php")
        mode_opt = _input_text(payload, "procurement_mode") or None
        inputs = {
            "award_title": title_str, "awardee_name": vendor_str or None, "category": cat_str,
            "fictional": payload.get("fictional") is True,
            "contract_amount": round(amount, 2), "award_date": award_day.strftime("%Y-%m-%d"),
            "approved_budget_php": round(abc_opt, 2) if abc_opt is not None and abc_opt > 0 else None,
            "procurement_mode": mode_opt,
        }

        v_key = _normalize_key(vendor_str)
        c_key = _normalize_key(cat_str)
        hist = self.award_screen["processed"]
        hist_days = hist["award_date"].dt.normalize().to_numpy(dtype="datetime64[D]")
        target_np = award_day.to_datetime64().astype("datetime64[D]")
        lo_365, hi = strict_prior_window(hist_days, target_np, 365)
        lo_30, _ = strict_prior_window(hist_days, target_np, 30)
        history = _history_metadata(hist_days, award_day, int(hi - lo_365), TEST_FROM)
        if gap := _history_gap("award", inputs, history):
            return gap
        if hi - lo_365 < MIN_PEERS:
            return _abstained("award", inputs, history, "Not enough awards were recorded in the preceding 365 days.", insufficient=True)
        if award_day < TEST_FROM:
            return _abstained("award", inputs, history, "This model edition was not calibrated before the requested date.")
        if not v_key:
            return _abstained("award", inputs, history, "A supplier name is required to establish vendor history.")
        cohort = award_prior_context(
            hist["contract_amount"].to_numpy(dtype=float), hist["category_key"].to_numpy(),
            hist["vendor_key"].to_numpy(), c_key, v_key, lo_365, hi, lo_30,
        )
        assert cohort is not None
        peer_med = cohort["peer_median_php"]
        peer_scope = cohort["peer_scope"]
        cat_365_count = cohort["category_365d"]
        share_override = _input_number(payload, "vendor_share_pct_override")
        burst_override = _input_number(payload, "vendor_category_30d_override")
        if (share_override is not None or burst_override is not None) and not inputs["fictional"]:
            raise ValueError("Vendor history overrides are available only for fictional scenarios.")
        if share_override is not None and not 0 <= share_override <= 100:
            raise ValueError("vendor_share_pct_override must be between 0 and 100.")
        if burst_override is not None and (not 0 <= burst_override <= 200 or not burst_override.is_integer()):
            raise ValueError("vendor_category_30d_override must be a whole number from 0 to 200.")
        vendor_30d = int(burst_override) if burst_override is not None else cohort["vendor_category_30d"]
        vendor_share = cohort["vendor_share_pct"]
        if burst_override is not None:
            # Reassign existing recent category rows, as in the historical stress test.
            difference = vendor_30d - cohort["vendor_category_30d"]
            if difference > cohort["recent_other_vendors"]:
                raise ValueError("The simulated count exceeds the available recent same-category awards.")
            vendor_share += 100 * difference / cohort["prior_award_count"]
        if share_override is not None:
            if share_override * cohort["prior_award_count"] / 100 + 1e-9 < vendor_30d:
                raise ValueError("The annual supplier share cannot imply fewer awards than the 30-day count.")
            vendor_share = share_override
        q_days = int(((award_day + pd.offsets.QuarterEnd(0)) - award_day).days)

        x_vec = np.array([
            np.log10(amount / peer_med),
            vendor_share,
            float(vendor_30d),
            float(q_days),
            float(cat_365_count),
        ], dtype=float)

        scr = self.award_screen
        contexts = [
            f"₱{amount:,.0f} vs ₱{peer_med:,.0f} ({peer_scope})",
            f"{vendor_share:.2f}% prior 365d share",
            f"{vendor_30d} same-category awards in 30d",
            f"{q_days}d to quarter end",
            f"{cat_365_count} prior category awards",
        ]

        row_dict = {
            **inputs, **cohort,
            "vendor_share_pct": vendor_share,
            "vendor_category_30d": vendor_30d,
            "days_to_quarter_end": q_days,
            "hypothetical_vendor_overrides": share_override is not None or burst_override is not None,
        }

        v_prof_out = {
            "is_known_vendor": bool((hist["vendor_key"].to_numpy()[:hi] == v_key).any()),
            "as_of_date": history["as_of_date"],
            "awardee_name": vendor_str,
            "prior_365d_share_pct": cohort["vendor_share_pct"],
            "prior_30d_same_category_awards": cohort["vendor_category_30d"],
        }

        eval_all = self.award_eval_with_links
        prior_mask = (eval_all["award_date"].lt(award_day) & eval_all["award_date"].ge(award_day - pd.Timedelta(days=365))).to_numpy()
        eval_df = eval_all.loc[prior_mask]
        peer_ids = find_nearest_peers(
            eval_df, scr["views"]["Evaluation"][prior_mask], None, "category", cat_str,
            "record_id", k=4, target_vec=x_vec,
        )
        peer_map = {str(r["record_id"]): r for r in _sanitize_json_records(eval_df)}
        peers = [
            {
                "record_id": pid,
                "award_title": peer_map[pid]["award_title"],
                "awardee_name": peer_map[pid]["awardee_name"],
                "category": peer_map[pid]["category"],
                "contract_amount": round(float(peer_map[pid]["contract_amount"]), 2),
                "award_date": str(peer_map[pid]["award_date"])[:10],
                "anomaly_score": round(float(peer_map[pid]["anomaly_score"]), 6),
                "review": bool(peer_map[pid]["review"]),
            }
            for pid in peer_ids
            if pid in peer_map
        ]

        recourse_obj = compute_counterfactual_recourse("award", row_dict, x_vec, scr)
        checks_obj = statutory_procurement_checks("award", row_dict)
        return {
            **row_dict,
            "kind": "award",
            "status": "scored", "scoring_status": "scored", "history": history,
            "input": row_dict,
            "vendor_profile": v_prof_out,
            **self._score_explained("award", scr, x_vec, contexts),
            "sensitivity": recourse_obj,
            "recourse": recourse_obj,
            "counterfactual": recourse_obj,
            "statutory_checks": checks_obj,
            "statutory_flags": checks_obj,
            "budget_assessment": budget_comparability("award", row_dict),
            "peer_ids": peer_ids,
            "peers": peers,
            "nearest_peers": peers,
        }

    def _screen_and_id_col(self, kind: str) -> tuple[dict[str, Any], pd.DataFrame, str]:
        """Resolve screen dictionary, evaluation DataFrame, and key column for kind."""
        assert self.award_screen is not None
        assert self.tender_screen is not None
        assert self.dpwh_screen is not None
        assert self.award_eval_with_links is not None

        if kind == "award":
            return self.award_screen, self.award_eval_with_links, "record_id"
        if kind == "tender":
            return self.tender_screen, self.tender_screen["eval"], "bid_reference"
        if kind == "dpwh":
            return self.dpwh_screen, self.dpwh_screen["all_rows"], "dpwh_contract_id"
        raise ValueError(f"Unsupported screen kind: {kind!r}")

    def simulate_whatif(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Apply live domain-unit overrides to an existing record or median baseline and recompute XAI."""
        self.ensure_loaded()
        kind = _clean_text(payload.get("kind")).casefold()
        scr, eval_df, id_col = self._screen_and_id_col(kind)
        rec_id_raw = _clean_text(payload.get("record_id"))
        overrides = payload.get("overrides", {})
        if not isinstance(overrides, dict):
            raise ValueError("overrides must be a dictionary.")

        if rec_id_raw:
            matches = eval_df.index[eval_df[id_col].astype(str) == rec_id_raw].to_numpy()
            if len(matches) == 0:
                raise ValueError(f"Unknown {kind} {id_col}: {rec_id_raw!r}")
            pos = int(matches[0])
            x_base = scr["views"]["All" if kind == "dpwh" else "Evaluation"][pos].copy()
            base_row = eval_df.iloc[pos].to_dict()
        else:
            x_base = np.median(scr["views"]["Training"], axis=0).copy()
            base_row = {}

        orig_score = float(-scr["forest"].score_samples(x_base[None, :])[0])
        x_mod = x_base.copy()

        references = {}
        changed = set()
        for key in overrides:
            # Accept either domain units or the corresponding model input, never both.
            aliases = WHATIF_INPUTS[kind]
            if key in aliases:
                feature, reference = aliases[key]
            elif key in {name for name, _ in aliases.values()}:
                feature, reference = key, None
            else:
                raise ValueError(f"{key} is fixed or unsupported for {kind} simulations.")
            if feature in changed:
                raise ValueError(f"Supply only one override for {feature}.")
            changed.add(feature)
            value = _input_number(overrides, key)
            if value is None:
                raise ValueError(f"{key} must be a finite number.")
            if key == "notice_window_days" and not (value.is_integer() and 1 <= value <= 365):
                raise ValueError("notice_window_days must be a whole number from 1 to 365.")
            if key == "planned_duration_days" and not value.is_integer():
                raise ValueError("planned_duration_days must be a whole number.")
            if (reference or feature in {"cost_abc_ratio_feat", "planned_duration_days"}) and value <= 0:
                raise ValueError(f"{key} must be positive.")
            if reference:
                median = _opt_float(base_row.get(reference) if rec_id_raw else scr["groups"]["Training"][reference].median())
                if median is None or median <= 0:
                    raise ValueError(f"No usable reference for {key}.")
                references[reference] = median
                value = np.log10(value / median)
            x_mod[list(scr["features"]).index(feature)] = value

        return {
            "kind": kind,
            "record_id": rec_id_raw or None,
            "scope": "model_input_sensitivity",
            "baseline": "record" if rec_id_raw else "training_medians",
            "references": references,
            "original_score": orig_score,
            **self._score_explained(kind, scr, x_mod),
        }

    def get_2d_surface(
        self,
        kind: str,
        fx: int,
        fy: int,
        grid_size: int = 24,
    ) -> dict[str, Any]:
        """Return (and cache) the 2D IF vs EIF + ExIFFI decision surface for (kind, fx, fy)."""
        self.ensure_loaded()
        norm_kind = _clean_text(kind).casefold()
        scr, _, _ = self._screen_and_id_col(norm_kind)
        cache_key = (norm_kind, int(fx), int(fy), int(grid_size))
        with self._lock:
            cached = self._surface_cache.get(cache_key)
        if cached is not None:
            return cached

        surface = compute_2d_decision_surface(scr, int(fx), int(fy), grid_size=int(grid_size))
        with self._lock:
            self._surface_cache[cache_key] = surface
        return surface
