"""Focused tests for diversified full-cohort queue replay (research only)."""
import unittest
from unittest.mock import patch

import numpy as np

from benchmark_peer_tail import Scenario
import benchmark_tender_challengers as bench
from diverse_tender_queue import reciprocal_tender_scores, select_diverse_tender_queue


class DiverseTenderQueueTests(unittest.TestCase):
    def test_even_capacity_guarantees_half_each_when_disjoint(self):
        ids = np.array(["a", "b", "c", "d", "e", "f"])
        budget = [10, 9, 8, 0, 0, 0]
        timing = [0, 0, 0, 7, 8, 9]
        order = select_diverse_tender_queue(ids, budget, timing, 4)
        self.assertEqual(ids[order].tolist(), ["f", "a", "e", "b"])

    def test_overlap_deduplicates_and_exhausted_lane_yields(self):
        ids = np.array(["a", "b", "c", "d"])
        order = select_diverse_tender_queue(ids, [3, 2, 0, 0], [3, 0, 1, 0], 4)
        self.assertEqual(ids[order].tolist(), ["a", "b", "c", "d"])
        order = select_diverse_tender_queue(ids, [0, 0, 0, 0], [3, 0, 1, 0], 2)
        self.assertEqual(ids[order].tolist(), ["a", "c"])

    def test_queue_prefix_and_ties_invariant_to_input_order(self):
        ids = np.array(["a", "b", "c", "d", "e", "f"])
        budget = np.array([1, 1, 0, 0, 0, 0])
        timing = np.array([1, 1, 1, 1, 1, 1])
        p = np.array([3, 2, 5, 4, 1, 0])
        base = select_diverse_tender_queue(ids, budget, timing, 6)
        shuffled = select_diverse_tender_queue(ids[p], budget[p], timing[p], 3)
        self.assertEqual(ids[base[:3]].tolist(), ids[p][shuffled].tolist())
        forced_collision = select_diverse_tender_queue(ids, budget, timing, 2, tie_key=np.zeros(6, dtype=np.uint64))
        self.assertEqual(ids[forced_collision].tolist(), ["a", "b"])

    def test_reciprocal_fusion_keeps_lane_ties_and_rewards_joint_signal(self):
        scores = reciprocal_tender_scores(["only budget", "only timing", "both", "inactive"],
                                         [2, 0, 2, 0], [0, 2, 2, 0])
        self.assertGreater(scores[2], scores[0])
        self.assertEqual(scores[0], scores[1])
        self.assertEqual(scores[3], 0.0)

    def test_rejects_duplicate_misaligned_or_unsafe_input(self):
        for ids, a, b, cap in [(["a", "a"],[1, 1],[2, 2],1), (["a"],[1, 2],[1],1),
                               (["a"],[1],[1],2), (["a"],[-1],[1],1), (["a"],[1],[np.nan],1)]:
            with self.subTest(ids=ids, a=a, b=b, cap=cap), self.assertRaises(ValueError):
                select_diverse_tender_queue(ids, a, b, cap)


class BenchmarkChallengerTests(unittest.TestCase):
    def test_abstaining_does_not_gain_ap_or_shorten_denominator(self):
        ids = np.array(["a", "b", "c", "d"])
        labels = np.array([True, True, False, False])
        ranking = bench.ranked_scores(ids, [np.nan, 0.7, np.nan, np.nan], np.arange(4))
        stats = bench.top_metrics(ranking, labels, 2)
        self.assertEqual(stats["precision_per_slot"], 0.5)
        self.assertEqual(stats["recall_at_k"], 0.5)
        self.assertEqual(stats["rank_average_precision"], 0.5)
        self.assertEqual(stats["scored_fraction"], 0.25)

    def test_prevalence_geometry_does_not_shorten_queue_and_mixed_is_disjoint(self):
        ids = np.array([str(i) for i in range(100)])
        scenarios = [Scenario(name, np.arange(11, 23), np.zeros((12, 2))) for name in
                     ("Budget ×2", "Budget ×4", "Window ÷1.5", "Window ÷2",
                      "Budget ×2 and window ÷2", "Budget ×4 and window ÷2")]
        old = {name: np.ones(100) for name in (*bench.SCALAR_METHODS, "budget_lane")}
        old["isolation_forest"][11:23] = 0
        changed = [{name: np.zeros(12) for name in old} for _ in scenarios]
        with patch.object(bench, "TRIALS", 2):
            out = bench.replay(ids, old, scenarios, changed)
        mixed = out["mixed_equal"]["by_prevalence"]["0.1"]
        self.assertEqual(mixed["review_capacity"], 5)
        self.assertEqual(mixed["edits_per_trial"], 10)
        self.assertEqual(sum(mixed["family_edit_counts"].values()), 10)
        self.assertEqual(out["mixed_equal"]["mutation_eligible"], 12)
        self.assertEqual(mixed["methods"]["isolation_forest"]["hits"], 0)
        self.assertEqual(mixed["methods"]["isolation_forest"]["reviewed"], 5)
        self.assertEqual(mixed["methods"]["isolation_forest"]["scored_fraction"], 1)

    def test_largest_remainder_preserves_budget(self):
        for m in range(1, 40):
            c = bench.mixture_counts(m, (2, 1, 1))
            self.assertEqual(int(c.sum()), m)
            self.assertGreaterEqual(c[0], c[1])


if __name__ == "__main__":
    unittest.main()
