"""Integration contracts: model separation, full-cohort denominators and reproducible replay."""
from hashlib import sha256
import unittest
from unittest import mock

import numpy as np

from benchmark_peer_tail import Scenario
from benchmark_tender_policy import evaluate_one, replay_case


class FullCohortReplayTests(unittest.TestCase):
    def test_ineligible_competitors_stay_in_the_queue_and_budget(self):
        ids = np.array([str(i) for i in range(20)])
        idx = np.array([1, 3, 5, 7])
        case = Scenario("edit", idx, np.ones((4, 2)))
        natural = np.full(20, 10.0)
        natural[idx] = 0
        snapshot = natural.copy()
        result = replay_case(case, ids, {"test":natural}, {"test":np.full(4, 5.0)}, 2,
                             trials=2, injection_rates=(0.1,), capacities=(0.25,))
        item = result["by_injection_rate"]["0.1"]
        self.assertEqual((result["scored"], result["mutation_eligible"], item["synthetic_per_trial"]), (20, 4, 2))
        metric = item["methods"]["test"]["at_capacity"]["0.25"]
        self.assertEqual((metric["budget"], metric["mean_hits"], metric["recall_at_k"]), (5, 0.0, 0.0))
        np.testing.assert_array_equal(natural, snapshot)

    def test_precision_and_recall_have_distinct_denominators(self):
        y = np.zeros(20, dtype=bool)
        y[-2:] = True
        result = evaluate_one(y, np.arange(20.0), np.arange(20), capacities=(0.25,))
        metric = result["at_capacity"]["0.25"]
        self.assertEqual((metric["mean_hits"], metric["precision_at_k"], metric["recall_at_k"]), (2, .4, 1.0))
        self.assertAlmostEqual(result["average_precision"], 1.)

    def test_replay_is_paired_deterministic_and_does_not_downscale_scarce_edits(self):
        ids = np.array([str(i) for i in range(20)])
        ix = np.array([3, 5])
        case = Scenario("edit", ix, np.ones((2, 2)))
        old = {"a":np.zeros(20), "b":np.zeros(20)}
        new = {"a":np.ones(2), "b":np.ones(2)}
        opts = {"trials":3, "injection_rates":(.1,.25), "capacities":(.25,)}
        a = replay_case(case, ids, old, new, 0, **opts)
        self.assertEqual(a, replay_case(case, ids, old, new, 0, **opts))
        self.assertEqual(a["by_injection_rate"]["0.25"]["status"], "unavailable")
        self.assertEqual(a["by_injection_rate"]["0.1"]["methods"]["a"],
                         a["by_injection_rate"]["0.1"]["methods"]["b"])

    def test_exactly_unique_ids_and_mutation_geometry(self):
        case = Scenario("edit", np.array([0]), np.ones((1,2)))
        with self.assertRaisesRegex(ValueError,"unique"):
            replay_case(case, np.array(["1","1"]), {"a":np.zeros(2)}, {"a":np.ones(1)}, 0)
        with self.assertRaisesRegex(ValueError,"align"):
            replay_case(case, np.array(["1","2"]), {"a":np.zeros(1)}, {"a":np.ones(1)}, 0)


class SnapshotComparatorTests(unittest.TestCase):
    def test_binds_offline_policy_sources_not_historical_live_descriptor(self):
        import publish_dashboard as publish
        from release_bundle import MODEL_SOURCES

        fitted = {"existing": object()}
        comparison = {"status":"unavailable","reason":"No eligible cases", "by_reference":{}}
        with mock.patch.object(publish, "build_tender_model_comparison", return_value=comparison) as builder:
            result = publish.snapshot_tender_policy(fitted)
        builder.assert_called_once_with(fitted)
        self.assertNotIn("source_sha256", comparison)
        self.assertEqual(result["by_reference"], {})
        for name in ("peer_tail.py", "tender_model_policy.py"):
            self.assertNotIn(name, MODEL_SOURCES)
            self.assertEqual(result["source_sha256"][name], sha256((publish.ROOT/name).read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
