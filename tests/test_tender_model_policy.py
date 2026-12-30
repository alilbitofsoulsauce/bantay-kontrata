"""Release contract tests for independent, immutable historical tender rankings."""
from copy import deepcopy
import json
import unittest

import numpy as np
import pandas as pd

from benchmark_peer_tail import stable_tie_keys
from peer_tail import PeerTail
from tender_model_policy import VERSION, _tie_keys, build_tender_model_comparison


def fixture(n=60):
    group, views = {}, {}
    keys = ("budget_log_ratio", "window_log_ratio", "prior_mode_share")
    for index, stage in enumerate(("Training", "Calibration", "Evaluation")):
        v = np.linspace(-1, 1, n)
        matrix = np.column_stack([v, -v, np.linspace(0, 100, n)])
        if stage == "Evaluation":
            matrix[:12, :2] = [2.0, -2.0]   # Positive directional tie, outside both supports.
            matrix[12:20, :2] = [-1.0, 1.0]  # Entirely inactive.
        frame = pd.DataFrame(matrix, columns=keys)
        frame["bid_reference"] = [str((index + 1) * 10000 + i) for i in range(n)]
        frame["published_day"] = pd.date_range(f"{2024 + index}-04-01", periods=n)
        frame["split"] = stage
        group[stage], views[stage] = frame, matrix.copy()
    return {"groups": group, "views": views, "features": dict.fromkeys(keys),
            "eval": group["Evaluation"].assign(review=True, anomaly_score=1.0)}


class HistoricalTenderModels(unittest.TestCase):
    def test_replay_checks_delivered_rankings_and_explanations_including_ties(self):
        from publish_dashboard import snapshot_tender_policy
        from tools.verify_xai import verify_tender_lenses
        result = fixture()
        bundle = snapshot_tender_policy(result)
        report = verify_tender_lenses(bundle, result)
        self.assertEqual(report["capacity"], 3)
        self.assertEqual(report["checked_rows"], 60)
        self.assertEqual(report["mixed"]["cutoff_equal_records"], 12)
        self.assertEqual(report["timing"]["tie_break_dependent_slots"], 3)
        for channel, field, wrong in [
            ("mixed", "rank", 0), ("timing", "queued", 1), ("timing", "score", .111),
            (None, "timing_contribution", .2), (None, "leading_channel", "none"),
            (None, "outside_training_support", False),
        ]:
            changed = deepcopy(bundle)
            row = changed["by_reference"]["30000"]
            (row[channel] if channel else row)[field] = wrong
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_tender_lenses(changed, result)
        changed = dict(bundle, source_sha256={})
        with self.assertRaises(ValueError):
            verify_tender_lenses(changed, result)

    def test_exact_frozen_transform_and_capacity_for_each_lens(self):
        r = fixture()
        bundle = build_tender_model_comparison(r)
        self.assertEqual((bundle["version"], bundle["status"], bundle["eligible_count"], bundle["capacity"]),
                         (VERSION, "ready", 60, 3))
        self.assertEqual(bundle["periods"]["calibration"]["start"], "2025-04-01")
        self.assertIn("not a verified", bundle["limitations"])
        out = PeerTail.fit("tender", r["views"]["Training"], r["views"]["Calibration"]).rank(r["views"]["Evaluation"])
        rows = [bundle["by_reference"][i] for i in r["groups"]["Evaluation"].bid_reference]
        for lens, channel in (("mixed", "score"), ("timing", "focused")):
            self.assertEqual({a[lens]["rank"] for a in rows}, set(range(1,61)))
            np.testing.assert_array_equal([a[lens]["score"] for a in rows], out[channel])
            self.assertEqual(sum(a[lens]["queued"] for a in rows), 3)
        active = rows[0]
        self.assertEqual(active["leading_channel"], "tied")
        self.assertTrue(active["outside_training_support"])
        self.assertEqual(active["budget_contribution"], active["timing_contribution"])
        for a in rows:
            self.assertAlmostEqual(a["budget_contribution"] + a["timing_contribution"], a["mixed"]["score"])
            self.assertGreaterEqual(a["budget_percentile"], 0)
            self.assertLessEqual(a["timing_percentile"], 100)
        self.assertEqual(rows[12]["leading_channel"], "none")
        self.assertFalse(rows[12]["timing"]["active"])
        json.dumps(bundle, allow_nan=False)

    def test_inactive_direction_never_fills_capacity(self):
        r = fixture()
        r["groups"]["Evaluation"].loc[:, ["budget_log_ratio", "window_log_ratio"]] = [-1, 1]
        r["views"]["Evaluation"][:, :2] = [-1, 1]
        d = build_tender_model_comparison(r)
        self.assertEqual(d["capacity"], 3)
        for row in d["by_reference"].values():
            self.assertEqual(row["leading_channel"], "none")
            for lens in (row["mixed"], row["timing"]):
                self.assertFalse(lens["active"] or lens["queued"])
                self.assertEqual(lens["score"], 0.0)
        self.assertEqual(len(d["by_reference"]), 60)

    def test_reordering_is_inert_and_identity_is_hash_based(self):
        r = fixture()
        expected = build_tender_model_comparison(r)
        for label in r["groups"]:
            seq = np.random.default_rng(111).permutation(len(r["groups"][label]))
            r["groups"][label] = r["groups"][label].iloc[seq].reset_index(drop=True)
            r["views"][label] = r["views"][label][seq]
        self.assertEqual(expected, build_tender_model_comparison(r))
        ids = r["groups"]["Evaluation"].bid_reference.to_numpy(dtype=str)
        np.testing.assert_equal(_tie_keys(ids), stable_tie_keys(ids, 0, 0))

    def test_appended_future_observations_do_not_refit_reference_or_change_existing_scores(self):
        r = fixture()
        before = build_tender_model_comparison(r)["by_reference"]
        frame, view = r["groups"]["Evaluation"], r["views"]["Evaluation"]
        row = frame.iloc[[0]].copy()
        row.loc[:, "bid_reference"] = "40001"
        row.loc[:, "published_day"] = pd.Timestamp("2026-12-01")
        r["groups"]["Evaluation"] = pd.concat([frame, row], ignore_index=True)
        r["views"]["Evaluation"] = np.vstack([view, view[[0]]])
        after = build_tender_model_comparison(r)["by_reference"]
        for ref, a in before.items():
            self.assertEqual(a["mixed"]["score"], after[ref]["mixed"]["score"])
            self.assertEqual(a["timing"]["score"], after[ref]["timing"]["score"])
            self.assertEqual(a["leading_channel"], after[ref]["leading_channel"])

    def test_no_change_to_incumbent_or_input_frames(self):
        r = fixture()
        snapshot = deepcopy(r)
        base = build_tender_model_comparison(r)
        for stage in r["groups"]:
            pd.testing.assert_frame_equal(r["groups"][stage], snapshot["groups"][stage])
            np.testing.assert_equal(r["views"][stage], snapshot["views"][stage])
        pd.testing.assert_frame_equal(r["eval"], snapshot["eval"])
        r["eval"]["review"] = False
        r["eval"]["anomaly_score"] = -100.0
        self.assertEqual(base, build_tender_model_comparison(r))

    def test_invalid_identity_schema_and_date_fail_closed(self):
        for problem in ("noncanonical", "duplicate", "overlap", "alignment", "missing", "changed_features", "short_fit"):
            with self.subTest(problem=problem):
                r = fixture()
                f = r["groups"]["Evaluation"]
                if problem == "noncanonical": f.loc[0, "bid_reference"] = "=100"
                elif problem == "duplicate": f.loc[0, "bid_reference"] = r["groups"]["Training"].iloc[0].bid_reference
                elif problem == "overlap": f.loc[0, "published_day"] = r["groups"]["Calibration"].iloc[-1].published_day
                elif problem == "alignment": r["views"]["Evaluation"][0, 0] += 3.0
                elif problem == "missing": del r["groups"]["Calibration"]
                elif problem == "changed_features": r["features"] = dict.fromkeys(reversed(r["features"]))
                elif problem == "short_fit":
                    r["groups"]["Training"] = r["groups"]["Training"].iloc[:10]
                    r["views"]["Training"] = r["views"]["Training"][:10]
                rejected = build_tender_model_comparison(r)
                self.assertEqual(rejected["status"], "unavailable")
                self.assertEqual(rejected["by_reference"], {})
                self.assertEqual(rejected["capacity"], 0)
                self.assertNotIn("=100", rejected["reason"])

    def test_nonfinite_evaluation_is_absent_not_falsely_cleared(self):
        r = fixture()
        f = r["groups"]["Evaluation"]
        f.loc[0, "budget_log_ratio"] = np.nan
        r["views"]["Evaluation"][0, 0] = np.nan
        output = build_tender_model_comparison(r)
        self.assertEqual((output["eligible_count"], output["excluded_evaluation_count"]), (59,1))
        self.assertNotIn(f.iloc[0].bid_reference, output["by_reference"])
        self.assertEqual(output["periods"]["evaluation"]["count"], 60)
        self.assertEqual(output["status"], "ready")


if __name__ == "__main__":
    unittest.main()
