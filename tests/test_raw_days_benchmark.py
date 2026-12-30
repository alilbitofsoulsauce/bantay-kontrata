"""Synthetic oracle for the raw-calendar comparator, separate from production rankings."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from benchmark_peer_tail import make_scenarios
import benchmark_tender_policy as policy
from tender_screen import TENDER_FEATURES


class RawCalendarBenchmarkTests(unittest.TestCase):
    def test_raw_days_reverse_peer_relative_order_and_keep_calendar_ties(self):
        days = np.array([2, 4, 2])
        peers = np.array([2, 20, 8])
        raw = policy.raw_short_interval_scores(days)
        relative = -np.log10(days / peers)
        np.testing.assert_array_equal(raw, [-2, -4, -2])
        self.assertGreater(raw[0], raw[1])
        self.assertLess(relative[0], relative[1])

        labels = np.array([False, False, True])
        # Both two-day records tie. Row 2 wins by its lower tie key, not its peer ratio.
        tie_key = np.array([20, 0, 10])
        fixed = policy.evaluate_one(labels, raw, tie_key, capacities=(0.34,))
        metric = fixed["at_capacity"]["0.34"]
        self.assertEqual((metric["budget"], metric["mean_hits"], metric["cutoff_tie_count"]),
                         (1, 1.0, 2.0))
        perm = [2, 0, 1]
        self.assertEqual(policy.evaluate_one(labels[perm], raw[perm], tie_key[perm],
                                             capacities=(0.34,)), fixed)

    def test_absolute_scenario_days_floor_and_keep_alignment_without_changing_features(self):
        actual = np.array([1, 7, 3, 5, 2])
        peers = np.array([5, 3, 10, 20, 1])
        frame = pd.DataFrame({"notice_window_days": actual}, index=[70, 4, 55, 2, 33])
        x = np.column_stack([
            np.linspace(-0.6, 0.6, 5), np.log10(actual / peers),
            np.arange(5), np.arange(5) * 10, np.arange(5) + 4,
        ])
        before = x.copy()
        cases = make_scenarios("tender", frame, x)
        expectations = [
            ("Budget ×2", 2, [0, 1, 2, 3, 4], [1, 7, 3, 5, 2]),
            ("Budget ×4", 4, [0, 1, 2, 3, 4], [1, 7, 3, 5, 2]),
            ("Window ÷1.5", 1, [1, 2, 3, 4], [4, 2, 3, 1]),
            ("Window ÷2", 1, [1, 2, 3, 4], [3, 1, 2, 1]),
            ("Budget ×2 and window ÷2", 2, [1, 2, 3, 4], [3, 1, 2, 1]),
            ("Budget ×4 and window ÷2", 4, [1, 2, 3, 4], [3, 1, 2, 1]),
        ]
        self.assertEqual(len(cases), len(expectations))
        for case, (label, factor, idx, edited_days) in zip(cases, expectations, strict=True):
            with self.subTest(case=label):
                self.assertEqual(case.label, label)
                np.testing.assert_array_equal(case.eligible, idx)
                np.testing.assert_array_equal(case.synthetic_window_days, edited_days)
                np.testing.assert_array_equal(policy.raw_short_interval_scores(
                    case.synthetic_window_days,
                ), -np.asarray(edited_days))
                np.testing.assert_allclose(case.synthetic[:, 0], before[idx, 0] + np.log10(factor))
                np.testing.assert_allclose(
                    case.synthetic[:, 1], np.log10(np.asarray(edited_days) / peers[idx]), atol=1e-14,
                )
                np.testing.assert_array_equal(case.synthetic[:, 2:], before[idx, 2:])
        np.testing.assert_array_equal(frame.notice_window_days, actual)
        np.testing.assert_array_equal(x, before)

    def test_award_scenarios_keep_the_existing_three_argument_contract(self):
        from benchmark_peer_tail import Scenario

        plain = Scenario("custom", np.array([0]), np.zeros((1, 5)))
        self.assertIsNone(plain.synthetic_window_days)
        row = pd.DataFrame({"recent_other_vendors": [12], "prior_award_count": [30]})
        cases = make_scenarios("award", row, np.zeros((1, 5)))
        self.assertEqual(len(cases), 7)
        self.assertTrue(all(case.synthetic_window_days is None for case in cases))

    def test_invalid_absolute_days_fail_instead_of_coercing_or_ranking(self):
        for malformed in (None, [0], [-1], [2.5], [float("nan")], [float("inf")],
                          [True], ["2"], [[2, 4]]):
            with self.subTest(malformed=malformed):
                with self.assertRaisesRegex(ValueError, r"(?i)(day|interval)"):
                    policy.raw_short_interval_scores(malformed)

    def test_run_benchmark_feeds_raw_days_and_edited_days_to_the_full_cohort_replay(self):
        # Model stubs keep this a data-routing regression: each non-raw score
        # remains a known function of the unchanged prior feature matrix.
        n = 31
        rows = []
        absolute = np.array([2, 4, 1, 7, 3, 5, 2] + [8] * (n - 7))
        peers = np.array([2, 20, 5, 14, 3, 19, 8] + [4] * (n - 7))
        for year, split in enumerate(("Training", "Calibration", "Evaluation"), 2024):
            for index, day in enumerate(pd.date_range(f"{year}-04-01", periods=n)):
                rows.append({
                    "published_day": day, "bid_reference": str(year * 100 + index), "split": split,
                    "notice_window_days": absolute[index],
                    **dict(zip(TENDER_FEATURES, (
                        index / n, np.log10(absolute[index] / peers[index]), index, 10 + index, 7,
                    ), strict=True)),
                })
        frame = pd.DataFrame(rows).sample(frac=1, random_state=57)
        reference = frame[frame["split"] == "Evaluation"].sort_values(["published_day", "bid_reference"])
        normal_x = reference[list(TENDER_FEATURES)].to_numpy(dtype=float)
        reference_ids = reference["bid_reference"].to_numpy(dtype=str)

        def old_nonraw(matrix):
            return dict(
                mixed_peer_tail=matrix[:, 1] + 15, timing_only=-matrix[:, 1] + 16,
                upper_budget_only=matrix[:, 0], tail_union=20 + matrix[:, 0],
                isolation_forest=matrix[:, 2] + 40, extended_isolation_forest=matrix[:, 3] + 50,
            )

        peer = SimpleNamespace(rank=lambda matrix: {
            k: old_nonraw(matrix)[source] for k, source in
            (("score", "mixed_peer_tail"), ("focused", "timing_only"), ("union", "tail_union"))
        })
        forest = SimpleNamespace(score_samples=lambda x: -old_nonraw(x)["isolation_forest"])
        scaler = SimpleNamespace(fit=lambda _x: scaler, transform=lambda x: x)
        extended = SimpleNamespace(score=lambda x: (old_nonraw(x)["extended_isolation_forest"], None))
        replayed = []

        def observe(case, ids, natural, changed, index):
            replayed.append(case.label)
            np.testing.assert_array_equal(ids, reference_ids)
            np.testing.assert_array_equal(natural["raw_short_interval"], -absolute)
            edited_days = absolute[case.eligible].copy()
            if not case.label.startswith("Budget") or " and " in case.label:
                divisor = 1.5 if case.label.endswith("1.5") else 2.0
                edited_days = np.maximum(1, np.floor(edited_days / divisor)).astype(int)
            np.testing.assert_array_equal(changed["raw_short_interval"], -edited_days)
            self.assertEqual(set(natural), set(changed))
            self.assertEqual(len(natural), 7)
            for method, old_scores in old_nonraw(normal_x).items():
                np.testing.assert_array_equal(natural[method], old_scores)
                np.testing.assert_array_equal(changed[method], old_nonraw(case.synthetic)[method])
            return {"by_injection_rate": {str(rate): {"status": "unavailable"}
                                         for rate in policy.INJECTION_RATES}}

        with TemporaryDirectory(prefix="raw-days-benchmark-") as temp, \
             patch.object(policy, "build_integrated_data", return_value=SimpleNamespace(tenders=frame)), \
             patch.object(policy, "tender_features", side_effect=lambda x: x), \
             patch.object(policy.PeerTail, "fit", return_value=peer), \
             patch.object(policy, "new_iforest", return_value=SimpleNamespace(fit=lambda _x: forest)), \
             patch.object(policy, "RobustScaler", return_value=scaler), \
             patch.object(policy, "ExtendedForest", return_value=extended), \
             patch.object(policy, "replay_case", side_effect=observe):
            result = policy.run_benchmark(Path(temp))
        self.assertEqual(len(replayed), 6)
        self.assertEqual(result["protocol"], "tender-full-cohort-replay-v2")
        self.assertEqual(result["periods"]["Evaluation"]["count"], n)


if __name__ == "__main__":
    unittest.main()
