"""Regression gates for v2's point-in-time and evidence-limited scoring."""
from pathlib import Path
import json
import tempfile
import unittest

import numpy as np
import pandas as pd

from app import create_app
from screen import FEATURES
from tender_screen import TENDER_FEATURES
from xai_engine import LiveXAIEngine, _engineer_dpwh_features, budget_comparability, statutory_procurement_checks


class EvidenceGateTests(unittest.TestCase):
    def test_unaligned_multilot_budget_and_export_values_are_never_ratios(self):
        tender = {"approved_budget_php": 2_000, "observed_official_award_total_php": 1_998}
        award = {"contract_amount": 700, "award_export_abc_php": 700}
        for kind, row in (("award", award), ("tender", tender)):
            with self.subTest(kind=kind):
                self.assertIsNone(budget_comparability(kind, row)["ratio"])
                checks = {item["code"]: item for item in statutory_procurement_checks(kind, row)}
                self.assertNotIn("tight_abc_margin", checks)
                self.assertEqual(checks["budget_scope_unverified"]["status"], "not_assessable")
        tender["budget_evidence"] = {
            "comparability": "verified_same_scope", "scope_id": "fixture-lot-1",
            "amount_php": 1_998, "budget_php": 2_000,
            "source_url": "https://example.test/notice", "source_locator": "Lot 1",
        }
        self.assertAlmostEqual(budget_comparability("tender", tender)["ratio"], 0.999)
        check = statutory_procurement_checks("tender", tender)[0]
        self.assertEqual(check["code"], "tight_abc_margin")
        self.assertNotIn("competitive price discount", check["detail"])

    def test_short_notice_and_price_band_never_select_a_legal_regime(self):
        checks = statutory_procurement_checks("tender", {
            "procurement_mode": "Small Value Procurement",
            "approved_budget_php": 920_000,
            "notice_window_days": 1,
        })
        checks_by_code = {item["code"]: item for item in checks}
        self.assertEqual(checks_by_code["svp_rule_applicability"]["status"], "not_assessable")
        self.assertEqual(checks_by_code["compressed_bid_window"]["status"], "not_assessable")
        self.assertFalse(any("ra12009" in item["code"] for item in checks))


class PointInTimeLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = LiveXAIEngine()
        cls.engine.ensure_loaded()
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.client = create_app(
            db_path=Path(cls.directory.name) / "test.sqlite",
            xai_engine=cls.engine,
        ).test_client()

    def post(self, kind, payload):
        response = self.client.post("/api/xai/score-" + kind, json=payload)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True)[:400])
        result = response.get_json()
        json.dumps(result, allow_nan=False)
        return result

    def test_api_abstains_outside_observed_history_and_rejects_conflicting_dates(self):
        award = {"award_date": "2010-03-15", "contract_amount": 1000, "awardee_name": "[Fictional] A"}
        tender = {"published_date": "2050-06-15", "approved_budget_php": 5000,
                  "notice_window_days": 10, "procurement_mode": "Public Bidding", "classification": "Goods"}
        for kind, payload in (("award", award), ("tender", tender)):
            result = self.post(kind, payload)
            self.assertEqual(result["scoring_status"], "insufficient_history")
            self.assertEqual(result["history"]["peer_count"], 0)
            self.assertIsNone(result["anomaly_score"])
            self.assertIsNone(result["review"])
            self.assertEqual(result["peers"], [])
        tender["closing_date"] = "2050-06-19"
        res = self.client.post("/api/xai/score-tender", json=tender)
        self.assertEqual(res.status_code, 400)

    def test_award_live_and_batch_match_under_append_only_future_data(self):
        screen = self.engine.award_screen
        row = screen["eval"].iloc[len(screen["eval"]) // 2]
        payload = {"award_date": row.award_date.date().isoformat(),
                   "awardee_name": row.awardee_name, "category": row.category,
                   "contract_amount": float(row.contract_amount)}
        live = self.post("award", payload)
        self.assertEqual(live["scoring_status"], "scored")
        np.testing.assert_allclose(live["feature_vector"], row[list(FEATURES)].to_numpy(dtype=float), atol=5e-7)
        self.assertTrue(all(peer["award_date"] < payload["award_date"] for peer in live["peers"]))
        original = screen["processed"]
        try:
            fabricated = original.iloc[[-1]].copy()
            fabricated.loc[:, "award_date"] = pd.Timestamp("2030-01-01")
            fabricated.loc[:, "contract_amount"] = 999_999_999
            screen["processed"] = pd.concat([original, fabricated], ignore_index=True)
            after = self.post("award", payload)
            self.assertEqual(live["feature_vector"], after["feature_vector"])
            self.assertEqual(live["anomaly_score"], after["anomaly_score"])
            self.assertEqual(live["peers"], after["peers"])
        finally:
            screen["processed"] = original

    def test_tender_live_and_batch_match_and_presets_are_fictional(self):
        screen = self.engine.tender_screen
        row = screen["eval"].iloc[len(screen["eval"]) // 2]
        payload = {"published_date": row.published_day.date().isoformat(),
                   "procurement_mode": row.procurement_mode, "classification": row.classification,
                   "approved_budget_php": float(row.approved_budget_php),
                   "notice_window_days": int(row.notice_window_days)}
        live = self.post("tender", payload)
        self.assertEqual(live["scoring_status"], "scored")
        np.testing.assert_allclose(live["feature_vector"], row[list(TENDER_FEATURES)].to_numpy(dtype=float), atol=5e-7)
        self.assertTrue(all(peer["published_date"] < payload["published_date"] for peer in live["peers"]))
        presets = self.client.get("/api/xai/meta").get_json()["presets"]
        self.assertTrue(presets)
        for preset in presets:
            self.assertTrue(preset["fictional"])
            self.assertTrue(preset["payload"]["fictional"])
            if preset["kind"] == "award":
                self.assertTrue(preset["payload"]["awardee_name"].startswith("[Fictional]"))

    def test_dpwh_strict_holdout_and_unobserved_delay(self):
        dpwh = self.engine.dpwh_screen
        groups = dpwh["groups"]
        keys = [set(groups[name]["dpwh_contract_id"]) for name in ("Training", "Calibration", "Evaluation")]
        self.assertTrue(all(not a & b for i, a in enumerate(keys) for b in keys[i + 1:]))
        self.assertEqual(len(dpwh["eval"]), 60)
        self.assertEqual(len(dpwh["views"]["Evaluation"]), 60)
        self.assertEqual(len(dpwh["records"]), 336)
        self.assertEqual(len(dpwh["views"]["All"]), 336)
        missing = [row for row in dpwh["records"] if row["variance_days"] is None]
        for row in missing:
            self.assertEqual(row["delay_status"], "unknown")
            self.assertNotIn("dpwh_schedule_delay", {item["code"] for item in row["statutory_checks"]})

    def test_dpwh_missing_values_use_training_and_ignore_a_later_edition_row(self):
        def project(cid, year, variance, abc):
            return {"dpwh_contract_id": cid, "infra_year": year, "variance_days": variance, "abc_php": abc,
                    "contract_cost_php": None, "cost_abc_ratio": None, "type_of_work": "Drainage",
                    "barangay": "Fixture", "start_date": f"{year}-01-01", "target_end_date": f"{year}-03-10"}
        train = project("learn", 2020, 13, 100_000)
        target = project("target", 2024, None, 500_000)
        future = project("future", 2030, 900, 999_999_999)
        original = _engineer_dpwh_features(pd.DataFrame([train, target]), None, training_ids={"learn"})
        extended = _engineer_dpwh_features(pd.DataFrame([train, target, future]), None, training_ids={"learn"})
        row = original.iloc[1]
        self.assertEqual(row["delay_status"], "unknown")
        self.assertTrue(pd.isna(row["variance_days"]))
        self.assertEqual(row["variance_days_feat"], 13)
        self.assertEqual(row["barangay_project_density"], 1)
        pd.testing.assert_series_equal(row, extended.iloc[1])

    def test_whatif_rejects_edits_to_historical_vendor_and_mode(self):
        for kind, overrides in (("award", {"vendor_share_pct": 99}), ("tender", {"prior_mode_share": 99})):
            result = self.client.post("/api/xai/whatif", json={"kind": kind, "overrides": overrides})
            self.assertEqual(result.status_code, 400)
