"""Tests for the independent contextual bivariate tender challenger."""
import json
import unittest

import numpy as np
import pandas as pd

from contextual_tender_ranker import _orthant_counts, fit_contextual_tender


def reference() -> pd.DataFrame:
    margins = np.linspace(-1.0, 1.0, 70)
    return pd.DataFrame({
        "budget_log_ratio": np.r_[margins, margins],
        "window_log_ratio": np.r_[-margins, margins],
        "mode_group": ["open"] * 70 + ["quoted"] * 70,
        "classification": ["goods"] * 70 + ["services"] * 70,
    })


def query(items) -> pd.DataFrame:
    return pd.DataFrame(items, columns=["budget_log_ratio", "window_log_ratio", "mode_group", "classification"])


class ContextualTenderTests(unittest.TestCase):
    def setUp(self):
        self.train = reference()
        self.calibration = self.train.iloc[::2].copy()
        self.model = fit_contextual_tender(self.train, self.calibration)

    def test_joint_counts_weight_equality_in_both_dimensions(self):
        ref = np.array([[0., 0.], [0., 1.], [1., 0.], [1., 1.]])
        actual = _orthant_counts(ref, np.array([[0., 0.], [2., 2.]]))
        np.testing.assert_equal(actual, np.array([[3., 3., 2.25], [0., 0., 0.]]))

    def test_different_dependence_is_detected_at_equal_margins(self):
        cases = query([(0.5, -0.5, "open", "goods"), (0.5, -0.5, "quoted", "services")])
        coupled, anticoupled = self.model.explain(cases)
        self.assertAlmostEqual(coupled["tail_masses"]["budget"], anticoupled["tail_masses"]["budget"])
        self.assertAlmostEqual(coupled["tail_masses"]["short_window"], anticoupled["tail_masses"]["short_window"])
        self.assertGreater(anticoupled["score"], coupled["score"])
        self.assertLess(anticoupled["tail_masses"]["joint"], coupled["tail_masses"]["joint"])

    def test_directional_monotonicity_and_exact_accounting(self):
        axis = [-2, -0.75, -0.25, 0.0, 0.25, 0.75, 2]
        cases = query([(b, -w, "open", "goods") for b in axis for w in axis])
        scores = self.model.score(cases).reshape((len(axis), len(axis)))
        self.assertTrue(np.all(np.diff(scores, axis=0) >= -1e-12))
        self.assertTrue(np.all(np.diff(scores, axis=1) >= -1e-12))
        for i, row in enumerate(self.model.explain(cases)):
            self.assertAlmostEqual(row["score"], self.model.score(cases)[i], places=12)
            self.assertAlmostEqual(row["score"], sum(row["contributions"].values()), places=12)
            self.assertTrue(all(amount >= -1e-12 for amount in row["contributions"].values()))
            json.dumps(row, allow_nan=False)

    def test_frozen_references_and_calibration_diagnostic_only(self):
        cases = query([(0.30, -0.60, "open", "goods"), (2., -2., "quoted", "services")])
        alternate_calibration = self.calibration.copy()
        alternate_calibration.loc[:, "budget_log_ratio"] += 100
        other = fit_contextual_tender(self.train.sample(frac=1, random_state=11), alternate_calibration)
        np.testing.assert_array_equal(self.model.score(cases), other.score(cases))
        np.testing.assert_array_equal(self.model.score(cases)[::-1], self.model.score(cases.iloc[::-1]))
        np.testing.assert_array_equal(self.model.score(cases.iloc[:1]), self.model.score(cases)[:1])
        self.assertIsNotNone(self.model.calibration_report["diagnostic_cutoff"])
        self.assertTrue(self.model.explain(cases)[1]["outside_training_support"])

    def test_shrunk_known_context_and_explicit_abstentions(self):
        cases = query([
            (0.5, -0.5, " OPEN ", " Services "),
            (0.5, -0.5, "unseen mode", "goods"),
            (0.5, -0.5, "open", "unseen class"),
            (0.5, -0.5, "open", None),
            (0.5, np.inf, "open", "goods"),
        ])
        items = self.model.explain(cases)
        self.assertEqual(items[0]["context_scope"], "mode_shrunk")
        self.assertEqual(items[0]["training_counts"]["mode_classification"], 0)
        self.assertEqual([item["reason"] for item in items[1:]], [
            "unseen_mode_group", "unseen_classification", "missing_context", "nonfinite_input",
        ])
        self.assertTrue(np.isnan(self.model.score(cases)[1:]).all())
        for item in items[1:]:
            self.assertIsNone(item["score"])
            self.assertIsNone(item["tail_masses"])

    def test_no_same_day_training_and_calibration_overlap_or_thin_reference(self):
        first = self.train.assign(published_day=pd.Timestamp("2024-01-01"))
        conflict = self.calibration.assign(published_day=pd.Timestamp("2024-01-01 23:59"))
        with self.assertRaisesRegex(ValueError, "later"):
            fit_contextual_tender(first, conflict)
        with self.assertRaisesRegex(ValueError, "complete contextual training"):
            fit_contextual_tender(self.train.iloc[:10], self.calibration)


if __name__ == "__main__":
    unittest.main()
