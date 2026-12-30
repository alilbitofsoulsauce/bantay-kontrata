"""The classification sensitivity experiment must preserve eligibility and chronology."""
import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from screen import fit_screen
from tender_screen import TENDER_FEATURES
from tools.audit_tender_sensitivity import fit_without_class_share, selection_counts, synthetic_replay


class TenderSensitivityTests(unittest.TestCase):
    def test_queue_seats_are_distinct_from_flags_and_ties_use_reference(self):
        rows = pd.DataFrame({
            "bid_reference": ["103", "102", "101", "104"],
            "classification": ["Works", "Goods", "Works", "Services"],
            "anomaly_score": [.8, .7, .7, .2], "extended_score": [.25, .8, .3, .6],
            "review": [True, True, True, False], "extended_review": [False, True, False, False],
            "budget_peer_group": ["Same mode", "All city tenders", "Same mode and classification", "Same mode"],
            "top_tree_shap": [TENDER_FEATURES["prior_class_share"], None, "Other", None],
        })
        result = selection_counts(rows, 2)
        self.assertEqual(result, selection_counts(rows.iloc[::-1], 2))
        self.assertEqual(result["Works"], {
            "records": 2, "if_flags": 2, "eif_flags": 0, "if_top_k": 2, "eif_top_k": 0,
            "if_top_k_led_by_class_share": 1,
            "budget_fallbacks": 1, "if_flags_using_budget_fallback": 1,
        })
        self.assertEqual(result["Services"]["eif_top_k"], 1)
        self.assertEqual(result["Services"]["if_flags_using_budget_fallback"], 0)
        self.assertEqual(result["Goods"]["budget_fallbacks"], 1)
        self.assertEqual(result["Goods"]["if_top_k"], 0)

    def test_same_records_and_independent_calibration_after_removing_only_one_feature(self):
        rng = np.random.default_rng(42)
        frame = pd.DataFrame(rng.normal(size=(323, 5)), columns=TENDER_FEATURES)
        frame["split"] = np.repeat(["Training", "Calibration", "Evaluation"], [257, 33, 33])
        frame["bid_reference"] = [str(i) for i in range(100, 423)]
        frame["notice_window_days"] = 10
        frame.loc[[0, 257, 290], "prior_class_share"] = np.nan
        with patch("screen.TREES", 10):
            original = fit_screen(frame, TENDER_FEATURES, "Budget-only baseline")
            reduced = fit_without_class_share(original)
        self.assertEqual(list(reduced["features"]), [k for k in TENDER_FEATURES if k != "prior_class_share"])
        for phase in original["groups"]:
            self.assertEqual(len(reduced["groups"][phase]), 256 if phase == "Training" else 32)
            self.assertEqual(original["groups"][phase].bid_reference.tolist(),
                             reduced["groups"][phase].bid_reference.tolist())
            np.testing.assert_array_equal(reduced["views"][phase], original["views"][phase][:, [0, 1, 2, 4]])
        cal_scores = -reduced["forest"].score_samples(reduced["views"]["Calibration"])
        self.assertEqual(reduced["cutoffs"]["Isolation Forest"], np.quantile(cal_scores, .95, method="higher"))
        self.assertEqual(original["forest"].n_features_in_, 5)
        self.assertLess(max(reduced["path_errors"]), 1e-8)
        report = synthetic_replay(original, reduced, trials=2)
        self.assertEqual((report["scenarios"], report["edits_per_trial"], report["capacity"]), (6, 1, 2))
        for name in ("if", "if_without_class_share", "mixed", "timing"):
            self.assertTrue(0 <= report["methods"][name]["macro"]["recall_at_k"] <= 1)
        self.assertNotIn("bid_reference", json.dumps(report, allow_nan=False))


if __name__ == "__main__":
    unittest.main()
