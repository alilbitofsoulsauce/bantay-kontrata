"""An exported TreeSHAP lead must match what the delivered path effects support."""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from publish_dashboard import _dpwh_model_view, export_ranked, model_view
from screen import FEATURES, fit_screen, path_adjustment, scenario_amount
from xai_engine import run_dpwh_screen
from tools.verify_xai import verify_screen


class ExportedAttributionTests(unittest.TestCase):
    def test_ranked_csv_and_dashboard_follow_the_emitted_tree_shap_vote(self):
        # Identical training inputs keep every evaluation row at the cutoff.
        frame = pd.DataFrame(0.0, columns=list(FEATURES), index=range(256 + 60))
        frame["split"] = ["Training"] * 256 + ["Calibration"] * 30 + ["Evaluation"] * 30
        frame["record_id"] = frame.index.astype(str)
        frame["award_date"] = pd.date_range("2024-01-01", periods=len(frame))
        frame["category"] = "Fixture"
        frame["peer_scope"] = "Category"
        frame.loc[286:288, "peer_scope"] = "Citywide fallback"
        frame.loc[286:, "amount_log_ratio"] = 0.12345678912345

        # Inject a tie, a tie after delivery rounding, and a unique leader.
        # Each row retains the constant forest's path length.
        effects = np.zeros((30, 5))
        effects[0, :3] = [-0.2, -0.2, 0.4]
        effects[1, :3] = [-0.20000004, -0.2, 0.40000004]
        effects[2, :3] = [0.1, -0.2, 0.1]
        with patch("screen.explain_paths", return_value=(effects, path_adjustment(256), np.zeros(30))):
            fitted = fit_screen(frame, FEATURES, "Amount-only baseline")

        fields = ["record_id", "award_date", "peer_scope", "anomaly_score", "review", "extended_review", "top_tree_shap"]
        rows = fitted["eval"]
        view = model_view("award", fitted, {}, rows, fields, "award_date", "record_id", "category", scenario_amount)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "ranked.csv"
            export_ranked(rows, fields, "record_id", path)
            with path.open(encoding="utf-8", newline="") as stream:
                labels = {r["record_id"]: r["top_tree_shap"] for r in csv.DictReader(stream)}

        records = {r["record_id"]: r for r in view["records"]}
        report = verify_screen("award", view, view["records"], fitted)
        self.assertEqual(report["checked_rows"], len(rows))
        self.assertEqual(report["no_unique_shap_lead"], 29)
        self.assertEqual(report["by_peer_scope"]["Citywide fallback"], {
            "rows": 3, "if_flags": 0, "eif_flags": 0, "both": 0,
        })
        for name, invalid in (("review", True), ("review", 0), ("rank", 1), ("top_tree_shap", "invented"),
                              ("peer_scope", "Category"),
                              ("tree_shap", [0.0] * 5), ("feature_vector", [0.0] * 5),
                              ("extended_score", 0.99), ("exiffi", [0.1] * 5)):
            with self.subTest(field=name), patch.dict(records["288"], {name: invalid}):
                with self.assertRaises(ValueError):
                    verify_screen("award", view, view["records"], fitted)
        with self.subTest(check="features"):
            self.assertEqual(records["286"]["feature_vector"], fitted["views"]["Evaluation"][0].tolist())
        with self.subTest(check="global contrast requires both groups"):
            self.assertIsNone(view["global_diffi"])
        for key, status in zip(rows.record_id[:4], ["tied", "tied", "eligible", "non_directional"]):
            record = records[key]
            vote = record["consensus"]
            self.assertEqual(vote["method_status"]["tree_shap"], status)
            lead = vote["method_tops"]["tree_shap"]
            with self.subTest(status=status, record=key):
                self.assertEqual((record["top_tree_shap"], labels[key]), (lead, lead or ""))

    def test_dpwh_constant_training_data_has_no_score_raising_feature(self):
        projects = pd.DataFrame([
            dict(dpwh_contract_id=f"{year}-{i}", infra_year=year, barangay="Fixture",
                 type_of_work="Drainage", contract_cost_php=99_000, abc_php=100_000,
                 cost_abc_ratio=0.99, variance_days=1, start_date=f"{year}-01-01",
                 target_end_date=f"{year}-01-30")
            for year in (2022, 2023, 2024) for i in range(3)
        ])
        with patch("xai_engine.TREES", 5):
            screen = run_dpwh_screen(projects)
        records = screen["records"]
        with self.subTest(check="global contrast requires both groups"):
            self.assertIsNone(screen["global_xai"]["global_diffi"])
        with self.subTest(check="missing vector must not become five zeros"):
            records[0]["dpwh_contract_id"] = "unlinked"
            with self.assertRaises((KeyError, ValueError)):
                _dpwh_model_view(screen, {})
        for record in records:
            self.assertEqual(record["tree_shap"], [0.0] * 5)
            vote = record["consensus"]
            self.assertEqual(vote["method_status"]["tree_shap"], "non_directional")
            self.assertEqual(record["top_tree_shap"], vote["method_tops"]["tree_shap"])


if __name__ == "__main__":
    unittest.main()
