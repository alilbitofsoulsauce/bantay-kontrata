"""Deterministic contract tests for the trial-only ranking and comparator."""
import json
import unittest

import numpy as np

from benchmark_peer_tail import fixed_budget_metrics, stable_tie_keys
from peer_tail import PeerTail, midrank_percentile


class PeerTailTests(unittest.TestCase):
    def setUp(self):
        self.awards = np.column_stack((np.arange(-8, 9), np.arange(17), np.arange(17)))
        self.tenders = np.column_stack((np.arange(0, 17), np.arange(0, 17)))
        self.award = PeerTail.fit("award", self.awards, self.awards[::2])
        self.tender = PeerTail.fit("tender", self.tenders, self.tenders[::2])

    def test_exact_additive_explanation_and_blind_ranks(self):
        item = self.award.explain(np.array([7.0, 15.0, 13.0]))
        self.assertAlmostEqual(sum(row["contribution_to_score"] for row in item["channels"]), item["score"])
        self.assertEqual(len(item["features"]), 3)
        self.assertIn("not a probability", item["limitations"])
        json.dumps(item, allow_nan=False)

    def test_directional_sanity_and_coherent_vendor_burst(self):
        a = self.award.rank(np.array([[0, 8, 8], [7, 8, 8], [-7, 8, 8], [0, 14, 8], [0, 14, 14]]))
        self.assertGreater(a["score"][1], a["score"][0])
        self.assertAlmostEqual(a["score"][1], a["score"][2])
        self.assertAlmostEqual(a["score"][3], a["score"][0])
        self.assertGreater(a["score"][4], a["score"][3])
        self.assertGreater(a["union"][3], a["score"][3])
        b = self.tender.rank(np.array([[8, 8], [15, 8], [8, 1], [15, 1], [1, 15]]))
        self.assertGreater(b["score"][1], b["score"][0])
        self.assertGreater(b["score"][2], b["score"][0])
        self.assertGreater(b["score"][3], max(b["score"][1], b["score"][2]))
        self.assertEqual(b["score"][4], 0.0)

    def test_appended_evaluation_rows_dont_change_first_assessment(self):
        x = np.array([[10.0, 5.0]])
        future = np.array([[500.0, -500.0], [-9.0, 9.0]])
        self.assertEqual(self.tender.rank(x)["score"][0], self.tender.rank(np.vstack((x, future)))["score"][0])
        self.assertTrue(self.tender.rank(future)["outside_training_support"][0, 0])

    def test_abstains_on_invalid_inputs(self):
        for x in (np.array([[np.nan, 5.0]]), np.array([[5.0, np.inf]]), np.array([1.0, 2.0])):
            with self.assertRaisesRegex(ValueError, "finite two-dimensional"):
                self.tender.rank(x)

    def test_tied_ranks_use_seeded_stable_id_not_source_order(self):
        ids = np.array(["tender:id-Z", "tender:id-A", "tender:id-C", "tender:id-X"])
        labels = np.array([False, True, True, False])
        scores = np.array([1.0, 1.0, 1.0, 1.0])
        order = np.array([3, 1, 0, 2])
        original = fixed_budget_metrics(labels, scores, stable_tie_keys(ids, 0, 0), 2)
        shuffled = fixed_budget_metrics(labels[order], scores[order], stable_tie_keys(ids[order], 0, 0), 2)
        self.assertEqual(original, shuffled)
        self.assertEqual(original["cutoff_tie_count"], 4)

    def test_midrank_is_bounded_and_preserves_ties(self):
        ref = np.array([0.0, 0.0, 0.0, 5.0])
        ranks = midrank_percentile(ref, np.array([-1.0, 0.0, 0.0, 10.0]))
        self.assertGreater(ranks[0], 0.0)
        self.assertEqual(ranks[1], ranks[2])
        self.assertLess(ranks[-1], 1.0)
        self.assertTrue(np.all(ranks[:-1] <= ranks[1:]))


if __name__ == "__main__":
    unittest.main()
