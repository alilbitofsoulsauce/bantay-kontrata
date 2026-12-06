"""Research-only transparent procurement ranking; not a fraud or compliance classifier."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Tail:
    key: str
    column: int
    direction: str


TACTICS = {
    "award": (
        Tail("amount_vs_peers", 0, "two_sided"),
        Tail("prior_vendor_share", 1, "upper"),
        Tail("prior_vendor_category_count", 2, "upper"),
    ),
    "tender": (
        Tail("budget_vs_peers", 0, "upper"),
        Tail("posting_interval_vs_peers", 1, "lower"),
    ),
}
CHANNELS = {
    "award": ("amount", "vendor_share_and_count"),
    "tender": ("budget", "short_posting_interval"),
}
SECONDARY_WEIGHT = 0.10


def _checked(x: np.ndarray, min_columns: int) -> np.ndarray:
    a = np.asarray(x, dtype=float)
    if a.ndim != 2 or a.shape[1] < min_columns or not np.all(np.isfinite(a)):
        raise ValueError("Expected a finite two-dimensional feature matrix.")
    return a


def midrank_percentile(sorted_reference: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Midrank ties; finite-sample smoothing bounds estimates away from certainty."""
    ref = np.asarray(sorted_reference, dtype=float)
    lo = np.searchsorted(ref, values, side="left")
    hi = np.searchsorted(ref, values, side="right")
    return (lo + hi + 1) / (2 * (len(ref) + 1))


@dataclass(frozen=True)
class PeerTail:
    kind: str
    centers: np.ndarray
    training_tails: tuple[np.ndarray, ...]
    calibration_percentiles: tuple[np.ndarray, ...]

    @staticmethod
    def _tail_values(x: np.ndarray, tail: Tail, center: float) -> np.ndarray:
        observed = x[:, tail.column]
        if tail.direction == "two_sided":
            return np.abs(observed - center)
        if tail.direction == "upper":
            return np.maximum(observed - center, 0.0)
        return np.maximum(center - observed, 0.0)

    @classmethod
    def fit(cls, kind: str, training: np.ndarray, calibration: np.ndarray) -> PeerTail:
        if kind not in TACTICS:
            raise ValueError(f"Unsupported model kind: {kind!r}.")
        specs = TACTICS[kind]
        min_columns = max(t.column for t in specs) + 1
        train = _checked(training, min_columns)
        cal = _checked(calibration, min_columns)
        if min(len(train), len(cal)) < 2:
            raise ValueError("Training and calibration each require at least two observations.")
        centers = np.median(train[:, [t.column for t in specs]], axis=0)
        refs, cal_refs = [], []
        for spec, center in zip(specs, centers):
            reference = np.sort(cls._tail_values(train, spec, center))
            rank = midrank_percentile(reference, cls._tail_values(cal, spec, center))
            refs.append(reference)
            cal_refs.append(np.sort(rank))
        return cls(kind, centers, tuple(refs), tuple(cal_refs))

    def percentiles(self, values: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return training percentiles, calibration-relative percentiles and outside-support indicators."""
        specs = TACTICS[self.kind]
        x = _checked(values, max(t.column for t in specs) + 1)
        train_pct = np.empty((len(x), len(specs)))
        cal_pct = np.empty_like(train_pct)
        outside = np.empty(train_pct.shape, dtype=bool)
        for i, (spec, center, reference, cal_reference) in enumerate(
            zip(specs, self.centers, self.training_tails, self.calibration_percentiles)
        ):
            tail_value = self._tail_values(x, spec, center)
            train_pct[:, i] = midrank_percentile(reference, tail_value)
            cal_pct[:, i] = np.where(tail_value > 0.0, midrank_percentile(cal_reference, train_pct[:, i]), 0.0)
            outside[:, i] = tail_value > reference[-1]
        return train_pct, cal_pct, outside

    def rank(self, values: np.ndarray) -> dict[str, np.ndarray]:
        """Expose three comparators and two channel contributions on the same features."""
        train, cal, outside = self.percentiles(values)
        if self.kind == "award":
            channels = np.stack((cal[:, 0], np.minimum(cal[:, 1], cal[:, 2])), axis=1)
        else:
            channels = cal.copy()
        lead = np.argmax(channels, axis=1)
        weights = np.full(channels.shape, SECONDARY_WEIGHT)
        weights[np.arange(len(channels)), lead] = 1.0
        contributions = channels * weights / (1.0 + SECONDARY_WEIGHT)
        return {
            "score": contributions.sum(axis=1),
            "union": cal.max(axis=1),
            "focused": cal[:, -1],
            "train_percentiles": train,
            "calibration_percentiles": cal,
            "outside_training_support": outside,
            "channels": channels,
            "contributions": contributions,
        }

    def explain(self, row: np.ndarray) -> dict:
        """Additive explanation of this scalar score, explicitly not a risk probability."""
        out = self.rank(np.asarray(row, dtype=float).reshape(1, -1))
        return {
            "method": "PeerTail experimental",
            "kind": self.kind,
            "score": float(out["score"][0]),
            "limitations": (
                "This is a queue ranking, not a probability of wrongdoing, confirmation of a deadline, "
                "or a legal determination. An outside-support value is not extrapolated past its reference range."
            ),
            "features": [
                {
                    "feature": spec.key,
                    "direction": spec.direction,
                    "training_reference_center": float(self.centers[i]),
                    "training_tail_percentile": float(out["train_percentiles"][0, i]),
                    "calibration_tail_percentile": float(out["calibration_percentiles"][0, i]),
                    "outside_training_support": bool(out["outside_training_support"][0, i]),
                }
                for i, spec in enumerate(TACTICS[self.kind])
            ],
            "channels": [
                {
                    "channel": name,
                    "relative_rarity": float(out["channels"][0, i]),
                    "contribution_to_score": float(out["contributions"][0, i]),
                }
                for i, name in enumerate(CHANNELS[self.kind])
            ],
        }
