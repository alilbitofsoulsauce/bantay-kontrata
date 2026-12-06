"""Research-only balanced review queue and reciprocal-rank comparator.

Scores express two separate directional criteria, never probabilities of wrongdoing.
This module does not read training data, touch flags, or change published editions.
"""
from __future__ import annotations

from hashlib import sha256

import numpy as np

RRF_OFFSET = 60
TIE_SALT = "bantay-tender-diverse-v1"


def _inputs(ids, budget_scores, timing_scores, tie_key):
    identities = np.asarray(ids, dtype=str)
    budget = np.asarray(budget_scores, dtype=float)
    timing = np.asarray(timing_scores, dtype=float)
    if (identities.ndim != 1 or budget.shape != identities.shape or timing.shape != identities.shape
            or len(set(identities)) != len(identities) or any(not item for item in identities)):
        raise ValueError("Unique nonempty IDs and two aligned one-dimensional score arrays are required.")
    if not np.isfinite(budget).all() or not np.isfinite(timing).all() or np.any(budget < 0) or np.any(timing < 0):
        raise ValueError("Each lane requires finite nonnegative scores: zero denotes an inactive direction.")
    if tie_key is None:
        tie_key = [int.from_bytes(sha256(f"{TIE_SALT}|{i}".encode()).digest()[:8], "big")
                   for i in identities]
    tie = np.asarray(tie_key, dtype=np.uint64)
    if tie.shape != identities.shape:
        raise ValueError("Tie keys must align with record IDs.")
    return identities, budget, timing, tie


def _active_order(ids, scores, tie):
    # ID string additionally resolves the exceedingly unlikely collision of two hashed tie keys.
    positive = np.flatnonzero(scores > 0)
    return positive[np.lexsort((ids[positive], tie[positive], -scores[positive]))]


def select_diverse_tender_queue(ids, budget_scores, timing_scores, capacity, *, tie_key=None):
    """Return unique row indices, timing first then alternating active lanes.

    When one lane has no remaining active rows, let the other fill its seats. If both
    are exhausted the synthetic replay can still rank the complete cohort: append
    zero-direction rows by the blind tie order, not by an inferred signal. This
    is not a production queue policy and zero-direction rows must not become alerts.
    """
    ids, budget, timing, tie = _inputs(ids, budget_scores, timing_scores, tie_key)
    n = len(ids)
    if (isinstance(capacity, (bool, np.bool_)) or not isinstance(capacity, (int, np.integer))
            or not 0 <= capacity <= n):
        raise ValueError("Capacity must be an integer from zero through the cohort size.")
    orders = (_active_order(ids, timing, tie), _active_order(ids, budget, tie))
    seen = np.zeros(n, dtype=bool)
    cursors = [0, 0]
    out = []
    while len(out) < capacity:
        preferred = len(out) % 2
        for lane in (preferred, 1 - preferred):
            order = orders[lane]
            while cursors[lane] < len(order) and seen[order[cursors[lane]]]:
                cursors[lane] += 1
            if cursors[lane] < len(order):
                i = order[cursors[lane]]
                seen[i] = True
                out.append(i)
                cursors[lane] += 1
                break
        else:
            rest = np.flatnonzero(~seen)
            out.extend(rest[np.lexsort((ids[rest], tie[rest]))][:capacity - len(out)])
            break
    return np.asarray(out, dtype=int)


def reciprocal_tender_scores(ids, budget_scores, timing_scores, *, tie_key=None):
    """Fuse directional rankings with fixed RRF k=60; equal lane scores have equal average rank.

    A record without an active direction gets no contribution from that lane. Stable
    tie resolution is applied by the caller after combining the lane contributions.
    """
    ids, budget, timing, tie = _inputs(ids, budget_scores, timing_scores, tie_key)
    fused = np.zeros(len(ids), dtype=float)
    for lane in (budget, timing):
        order = _active_order(ids, lane, tie)
        if not len(order):
            continue
        boundaries = np.r_[0, np.flatnonzero(np.diff(lane[order]) != 0.0) + 1, len(order)]
        # Given zero-based start and exclusive stop, midpoint of one-based ranks.
        for start, stop in zip(boundaries[:-1], boundaries[1:]):
            fused[order[start:stop]] += 1.0 / (RRF_OFFSET + (start + 1 + stop) / 2.0)
    return fused
