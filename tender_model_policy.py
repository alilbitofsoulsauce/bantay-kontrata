"""Frozen, source-stage-specific alternative review lenses for published tenders.

The live Isolation Forest and its calibration cutoff are not inputs to this policy.
Inputs are a fit_screen result, including the exact rows used to make each view.
Outputs are JSON-safe snapshots; filtering a published table must not refit or rerank.
"""
from __future__ import annotations

from hashlib import sha256
import re

import numpy as np
import pandas as pd

from peer_tail import PeerTail

VERSION = "tender-model-policy-v1"
QUEUE_SHARE = 0.05
_STAGES = ("Training", "Calibration", "Evaluation")
_COLUMNS = ("budget_log_ratio", "window_log_ratio")
_LIMITATIONS = (
    "Historical review priorities, not probabilities of wrongdoing or evidence of a breach. "
    "The timing feature is the observed posting-to-portal-close interval, not a verified "
    "bid submission deadline. Check the source notice, documents and amendments. "
    "Eligibility and capacity refer to this edition's complete held-out cohort; the two "
    "lenses are alternatives at the same capacity, not additional alerts. An inactive "
    "direction is not evidence of compliance. Missing records are not scored."
)


def _envelope():
    return {
        "version": VERSION, "status": "unavailable", "queue_share": QUEUE_SHARE,
        "eligible_count": 0, "capacity": 0, "periods": {}, "by_reference": {},
        "limitations": _LIMITATIONS,
    }


def _tie_keys(ids):
    """Matches benchmark_peer_tail.stable_tie_keys(ids, 0, 0); never uses source order."""
    return np.array([int.from_bytes(sha256(f"99041|0|0|{i}".encode("ascii")).digest()[:8], "big")
                     for i in ids], dtype=np.uint64)


def _ranks(scores, ids, tie):
    # Reference itself is a last-resort deterministic fallback for a hash collision.
    order = np.lexsort((ids, tie, -scores))
    rank = np.empty(len(order), dtype=int)
    rank[order] = np.arange(1, len(order) + 1)
    return rank


def _extract(result):
    nominal = tuple(result["features"])
    if nominal[:2] != _COLUMNS or len(nominal) != len(set(nominal)):
        raise ValueError("Unsupported or reordered tender feature schema.")
    matrices, dates, refs = {}, {}, {}
    for stage in _STAGES:
        frame = result["groups"][stage]
        matrix = np.asarray(result["views"][stage], dtype=float)
        if matrix.shape != (len(frame), len(nominal)) or not np.array_equal(
            matrix, frame.loc[:, list(nominal)].to_numpy(dtype=float), equal_nan=True
        ):
            raise ValueError("Feature views do not match their identified stage records.")
        if "split" in frame and not frame["split"].eq(stage).all():
            raise ValueError("Stage records do not match their split.")
        day = pd.to_datetime(frame["published_day"], errors="coerce")
        ids = frame["bid_reference"].astype(str).to_numpy()
        if day.isna().any() or any(not re.fullmatch(r"[1-9][0-9]*", item) for item in ids):
            raise ValueError("Invalid publication day or canonical tender reference.")
        matrices[stage] = matrix
        dates[stage] = day
        refs[stage] = ids
    ref_list = [record for ids in refs.values() for record in ids]
    if len(ref_list) != len(set(ref_list)):
        raise ValueError("Tender references must be unique across chronological partitions.")
    if any(len(matrices[s]) < 30 for s in _STAGES[:2]) or not len(matrices["Evaluation"]):
        raise ValueError("Insufficient historical reference or evaluation records.")
    if not (dates["Training"].max().date() < dates["Calibration"].min().date()
            and dates["Calibration"].max().date() < dates["Evaluation"].min().date()):
        raise ValueError("Training, calibration and evaluation dates must not overlap.")
    if not all(np.isfinite(matrices[stage]).all() for stage in _STAGES[:2]):
        raise ValueError("Historical reference features are not finite.")
    return matrices, dates, refs


def _lens(score, rank, capacity):
    active = bool(score > 0)
    return {"score": float(score), "rank": int(rank), "active": active,
            "queued": bool(active and rank <= capacity)}


def build_tender_model_comparison(tender_result):
    """Build two comparable edition-level rankings without touching a live review flag.

    Invalid fit/schema/identity makes the comparison unavailable, never a synthetic score.
    A nonfinite evaluation view is out of scope for both lenses. Zero-direction records
    can have an edition rank but never consume a review slot.
    """
    bundle = _envelope()
    try:
        matrices, dates, refs = _extract(tender_result)
        mask = np.isfinite(matrices["Evaluation"]).all(axis=1)
        if not mask.any():
            raise ValueError("No finite evaluation records.")
        ids = refs["Evaluation"][mask].astype(str)
        out = PeerTail.fit("tender", matrices["Training"], matrices["Calibration"]).rank(
            matrices["Evaluation"][mask]
        )
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as error:
        # Do not expose raw exception text, source references, or malformed values.
        bundle["reason"] = "The frozen comparison could not verify its input schema, records, or chronological coverage."
        return bundle

    periods = {label.lower(): {"count": len(day), "start": day.min().date().isoformat(),
                               "end": day.max().date().isoformat()} for label, day in dates.items()}
    capacity = max(1, round(QUEUE_SHARE * len(ids)))
    tie = _tie_keys(ids)
    mixed, timing = out["score"], out["focused"]
    m_rank, t_rank = _ranks(mixed, ids, tie), _ranks(timing, ids, tie)
    records = {}
    for j, record_id in enumerate(ids):
        budget_p, timing_p = out["channels"][j]
        budget_c, timing_c = out["contributions"][j]
        if budget_p == timing_p:
            # Same score whichever feature leads; report symmetric attribution on ties.
            lead = "none" if not budget_p else "tied"
            budget_c = timing_c = mixed[j] / 2
        else:
            lead = "budget" if budget_p > timing_p else "short_posting_interval"
        records[str(record_id)] = {
            "mixed": _lens(mixed[j], m_rank[j], capacity),
            "timing": _lens(timing[j], t_rank[j], capacity),
            "leading_channel": lead,
            "budget_percentile": float(budget_p * 100), "timing_percentile": float(timing_p * 100),
            "budget_contribution": float(budget_c), "timing_contribution": float(timing_c),
            "outside_training_support": bool(np.any(out["outside_training_support"][j])),
        }
    bundle.update(status="ready", periods=periods, capacity=capacity, eligible_count=len(ids),
                  excluded_evaluation_count=int((~mask).sum()), by_reference=records)
    return bundle
