"""Research-only contextual tender ranking by frozen bivariate empirical tail mass."""
from __future__ import annotations

from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Mapping

import numpy as np
import pandas as pd

FEATURE_COLUMNS = ("budget_log_ratio", "window_log_ratio")
CONTEXT_COLUMNS = ("mode_group", "classification")
MIN_TRAINING_SUPPORT = 30
MIN_CALIBRATION_SUPPORT = 30
MODE_BACKOFF_WEIGHT = 40
GROUP_BACKOFF_WEIGHT = 24
REFERENCE_REVIEW_SHARE = 0.05
_MISSING_TOKENS = frozenset(("", "unknown", "not specified", "nan", "none", "<na>", "n/a"))
_MASS_KEYS = ("budget", "short_window", "joint")
_MAX_PAIRS_IN_CHUNK = 262_144


def _category(value: object) -> str:
    if not isinstance(value, str):
        return ""
    key = " ".join(value.split()).casefold()
    return "" if key in _MISSING_TOKENS else key


def _columns(frame: pd.DataFrame) -> tuple[np.ndarray, list[str], list[str]]:
    missing = set((*FEATURE_COLUMNS, *CONTEXT_COLUMNS)) - set(frame.columns)
    if missing:
        raise ValueError("Contextual tender model requires columns: " + ", ".join(sorted(missing)))
    numeric = frame.loc[:, list(FEATURE_COLUMNS)].apply(pd.to_numeric, errors="coerce")
    values = numeric.to_numpy(dtype=float, na_value=np.nan)
    oriented = values * np.array([1.0, -1.0])
    modes = [_category(value) for value in frame["mode_group"]]
    classes = [_category(value) for value in frame["classification"]]
    return oriented, modes, classes


def _frozen(values: np.ndarray) -> np.ndarray:
    clean = np.array(values, dtype=float, copy=True)
    clean.flags.writeable = False
    return clean


def _orthant_counts(reference: np.ndarray, queries: np.ndarray) -> np.ndarray:
    """Weighted upper-tail counts, with half mass for equality per dimension."""
    result = np.empty((len(queries), 3), dtype=float)
    chunk = max(1, _MAX_PAIRS_IN_CHUNK // len(reference))
    for lo in range(0, len(queries), chunk):
        hi = min(lo + chunk, len(queries))
        left = queries[lo:hi, 0, None]
        right = queries[lo:hi, 1, None]
        b = (reference[None, :, 0] > left) + 0.5 * (reference[None, :, 0] == left)
        w = (reference[None, :, 1] > right) + 0.5 * (reference[None, :, 1] == right)
        result[lo:hi, 0] = b.sum(axis=1)
        result[lo:hi, 1] = w.sum(axis=1)
        result[lo:hi, 2] = (b * w).sum(axis=1)
    return result


def _pools(modes: list[str], classes: list[str], indices: np.ndarray) -> tuple[dict, dict]:
    by_mode: dict[str, list[int]] = {}
    by_group: dict[tuple[str, str], list[int]] = {}
    for index in indices:
        mode, classification = modes[index], classes[index]
        by_mode.setdefault(mode, []).append(index)
        by_group.setdefault((mode, classification), []).append(index)
    return by_mode, by_group


@dataclass(frozen=True)
class ContextualTenderRanker:
    citywide: np.ndarray
    mode_references: Mapping[str, np.ndarray]
    group_references: Mapping[tuple[str, str], np.ndarray]
    seen_classes: frozenset[str]
    calibration_report: Mapping[str, int | float | None]

    def _evaluate(self, frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, list[str], list[str], list[str | None]]:
        values, modes, classes = _columns(frame)
        reasons = []
        for row, mode, classification in zip(values, modes, classes):
            if not np.all(np.isfinite(row)):
                reasons.append("nonfinite_input")
            elif not mode or not classification:
                reasons.append("missing_context")
            elif mode not in self.mode_references:
                reasons.append("unseen_mode_group")
            elif classification not in self.seen_classes:
                reasons.append("unseen_classification")
            else:
                reasons.append(None)

        eligible = np.flatnonzero([reason is None for reason in reasons])
        masses = np.full((len(values), 3), np.nan)
        if len(eligible):
            masses[eligible] = (_orthant_counts(self.citywide, values[eligible]) + 0.5) / (len(self.citywide) + 1)
            by_mode, by_group = _pools(modes, classes, eligible)
            for mode, indices in by_mode.items():
                reference = self.mode_references[mode]
                counts = _orthant_counts(reference, values[indices])
                masses[indices] = (counts + MODE_BACKOFF_WEIGHT * masses[indices]) / (len(reference) + MODE_BACKOFF_WEIGHT)
            for group, indices in by_group.items():
                reference = self.group_references.get(group)
                if reference is None:
                    continue
                counts = _orthant_counts(reference, values[indices])
                masses[indices] = (counts + GROUP_BACKOFF_WEIGHT * masses[indices]) / (len(reference) + GROUP_BACKOFF_WEIGHT)
        return values, masses, modes, classes, reasons

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        """Score in input order. Unsupported rows remain NaN, not falsely low."""
        _, masses, _, _, _ = self._evaluate(frame)
        return -np.log10(masses[:, 2])

    def explain(self, frame: pd.DataFrame) -> list[dict]:
        """Write exact order-averaged log-rarity contributions; not causal evidence."""
        values, masses, modes, classes, reasons = self._evaluate(frame)
        city_min = self.citywide.min(axis=0)
        city_max = self.citywide.max(axis=0)
        explanations = []
        for row, mode, classification, tail, reason in zip(values, modes, classes, masses, reasons):
            m_ref = self.mode_references.get(mode)
            g_ref = self.group_references.get((mode, classification))
            counts = {
                "citywide": len(self.citywide),
                "mode": len(m_ref) if m_ref is not None else 0,
                "mode_classification": len(g_ref) if g_ref is not None else 0,
            }
            if reason is not None:
                explanations.append({
                    "status": "abstained", "reason": reason, "score": None,
                    "context_scope": None, "training_counts": counts,
                    "tail_masses": None, "contributions": None, "outside_training_support": None,
                })
                continue
            budget, window, joint = -np.log10(tail)
            budget_share = float(0.5 * (budget + (joint - window)))
            explanations.append({
                "status": "scored", "reason": None, "score": float(joint),
                "context_scope": "mode_classification_shrunk" if g_ref is not None else "mode_shrunk",
                "training_counts": counts,
                "tail_masses": dict(zip(_MASS_KEYS, map(float, tail))),
                "contributions": {"budget": budget_share, "short_window": float(joint - budget_share)},
                "outside_training_support": bool(np.any((row < city_min) | (row > city_max))),
            })
        return explanations


def _chronology_if_present(training: pd.DataFrame, calibration: pd.DataFrame) -> None:
    for name in ("published_day", "published_date"):
        if name not in training or name not in calibration:
            continue
        history = pd.to_datetime(training[name], errors="coerce")
        later = pd.to_datetime(calibration[name], errors="coerce")
        if history.isna().any() or later.isna().any():
            raise ValueError("Reference periods must use valid tender publication dates.")
        if not history.empty and not later.empty and history.max().normalize() >= later.min().normalize():
            raise ValueError("Calibration must be later than the training window.")
        return


def fit_contextual_tender(training_frame: pd.DataFrame, calibration_frame: pd.DataFrame) -> ContextualTenderRanker:
    """Fit the reference only on train, and use calibration for a diagnostic cutoff."""
    _chronology_if_present(training_frame, calibration_frame)
    values, modes, classes = _columns(training_frame)
    included = np.flatnonzero(np.isfinite(values).all(axis=1) & np.array([bool(m and c) for m, c in zip(modes, classes)], dtype=bool))
    if len(included) < MIN_TRAINING_SUPPORT:
        raise ValueError(f"Need {MIN_TRAINING_SUPPORT} complete contextual training rows.")
    mode_indices, group_indices = _pools(modes, classes, included)
    model = ContextualTenderRanker(
        _frozen(values[included]),
        MappingProxyType({mode: _frozen(values[indices]) for mode, indices in mode_indices.items()}),
        MappingProxyType({group: _frozen(values[indices]) for group, indices in group_indices.items()}),
        frozenset(classes[index] for index in included),
        MappingProxyType({}),
    )
    scores = model.score(calibration_frame)
    usable = scores[np.isfinite(scores)]
    cutoff = (
        float(np.quantile(usable, 1 - REFERENCE_REVIEW_SHARE, method="higher"))
        if len(usable) >= MIN_CALIBRATION_SUPPORT
        else None
    )
    return replace(model, calibration_report=MappingProxyType({
        "training_rows_used": len(included),
        "training_rows_excluded": len(training_frame) - len(included),
        "calibration_rows": len(scores),
        "calibration_rows_scored": len(usable),
        "reference_review_share": REFERENCE_REVIEW_SHARE,
        "diagnostic_cutoff": cutoff,
    }))
