"""The DPWH recorded-budget check uses source fields, not scoring inputs."""
from __future__ import annotations

import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

import xai_engine as xai


CHECK = "dpwh_recorded_cost_above_abc"
ID = "dpwh_contract_id"
COST = "contract_cost_php"
ABC = "abc_php"


def _source(contract, cost, abc, **extra):
    return {ID: contract, COST: cost, ABC: abc, **extra}


def _checks(kind, row):
    return {item["code"]: item for item in xai.statutory_procurement_checks(kind, row)}


class DPWHRecordedBudgetLeadTests(unittest.TestCase):
    def test_exact_cents_above_tolerance_is_a_check_to_reconcile_documents(self):
        frame = pd.DataFrame([
            _source("DPWH-ABOVE", "115.00", "100.00", cost_abc_ratio_feat=0.9),
            _source("DPWH-ONE-CENT-ABOVE", "100.06", "100.00"),
            _source("DPWH-BOUNDARY", "100.05", "100.00"),
            _source("DPWH-SLIGHTLY-ABOVE", "100.04", "100.00"),
            _source("DPWH-EQUAL", "100.00", "100.00"),
            _source("DPWH-UNDER", "90.00", "100.00"),
        ])
        leads = xai._dpwh_recorded_cost_leads(frame)
        self.assertEqual(set(leads), {"DPWH-ABOVE", "DPWH-ONE-CENT-ABOVE"})
        check = leads["DPWH-ABOVE"]
        self.assertEqual((check["code"], check["status"], check["severity"]), (CHECK, "signal", "review"))
        self.assertIn("Recorded contract cost", check["title"])
        self.assertIn("recorded ABC", check["title"])
        for item in ("DPWH-ABOVE", "₱115.00", "₱100.00", "₱15.00"):
            self.assertIn(item, check["detail"])
        self.assertIn("wrongdoing", check["detail"].lower())
        self.assertRegex(check["detail"].lower(), r"paid|payment")
        self.assertRegex(check["document_to_check"].lower(), r"amend|variation")
        for index in (2, 3, 4):
            self.assertIn("tight_abc_margin", _checks("dpwh", frame.iloc[index].to_dict()))
        self.assertNotIn("tight_abc_margin", _checks("dpwh", frame.iloc[0].to_dict()))

    def test_unknown_or_invalid_source_fields_are_not_recorded_discrepancies(self):
        rows = []
        for i, bad in enumerate((None, "", "not an amount", pd.NA, np.nan,
                                 np.inf, -np.inf, 0, -1, True, np.bool_(True), "100.001")):
            rows.extend((_source(f"DPWH-INVALID-COST-{i}", bad, "100.00"),
                         _source(f"DPWH-INVALID-ABC-{i}", "115.00", bad)))
        rows.extend([
            {ID: "DPWH-RATIO-ONLY", "cost_abc_ratio": 1.5, "cost_abc_ratio_feat": 1.5},
            {ID: "DPWH-ID-ONLY"},
            {COST: "115.00", ABC: "100.00"},
            _source("", "115.00", "100.00"),
            _source(None, "115.00", "100.00"),
            _source(np.nan, "115.00", "100.00"),
        ])
        self.assertEqual(xai._dpwh_recorded_cost_leads(pd.DataFrame(rows, dtype=object)), {})
        self.assertEqual(xai._dpwh_recorded_cost_leads(pd.DataFrame([{ID: "DPWH-ID-ONLY"}])), {})
        self.assertEqual(xai._dpwh_recorded_cost_leads(pd.DataFrame([{COST: 115, ABC: 100}])), {})

    def test_duplicate_contract_identity_is_ambiguous_even_if_other_row_is_incomplete(self):
        rows = [
            _source("DPWH-DUP", "115.00", "100.00"),
            _source("DPWH-DUP", None, None),
            _source("DPWH-EXACT", "115.00", "100.00"),
        ]
        for ordered in (rows, list(reversed(rows))):
            with self.subTest(rows=ordered):
                self.assertEqual(set(xai._dpwh_recorded_cost_leads(pd.DataFrame(ordered))), {"DPWH-EXACT"})

    def test_standalone_drafts_and_other_domains_do_not_gain_this_recorded_lead(self):
        row = _source("DPWH-DRAFT", "115.00", "100.00", approved_budget_php=100,
                      observed_official_award_total_php=115, contract_amount=115,
                      award_export_abc_php=100, budget_evidence={
                          "comparability": "verified_same_scope",
                          "scope_id": "fictional-lot",
                          "source_url": "https://example.test/lot",
                          "source_locator": "Lot 1",
                          "amount_php": 115,
                          "budget_php": 100,
                      })
        for kind in ("award", "tender", "dpwh"):
            with self.subTest(kind=kind):
                self.assertNotIn(CHECK, _checks(kind, row))

    def test_real_screen_attaches_only_the_source_lead_and_whatif_does_not(self):
        source_rows = []
        for year in (2022, 2023, 2024):
            for i in range(3):
                contract = f"DPWH-{year}-{i}"
                abc = 1_000_000 + 12_500 * (year - 2022 + i)
                cost = (None if (year, i) == (2024, 2) else
                        abc + 25_000 if (year, i) == (2024, 1) else abc - 1_000 * i)
                source_rows.append(_source(
                    contract, cost, abc, infra_year=year, barangay="Synthetic",
                    cost_abc_ratio=1.25 if cost is None else cost / abc, type_of_work="Fixture",
                    variance_days=3 * i, start_date=f"{year}-01-01", target_end_date=f"{year}-03-01",
                ))
        source = pd.DataFrame(source_rows)
        with (
            patch.object(xai, "TREES", 5),
            patch.object(xai, "compute_counterfactual_recourse", return_value=None),
            patch.object(xai, "compute_2d_decision_surface", return_value={}),
        ):
            screen = xai.run_dpwh_screen(source)
        records = {row[ID]: row for row in screen["records"]}
        self.assertEqual(
            {key for key, row in records.items() if CHECK in {c["code"] for c in row["statutory_flags"]}},
            {"DPWH-2024-1"},
        )
        self.assertEqual(records["DPWH-2024-1"]["statutory_flags"], records["DPWH-2024-1"]["statutory_checks"])
        self.assertGreater(records["DPWH-2024-2"]["cost_abc_ratio_feat"], 1)
        self.assertIsNone(records["DPWH-2024-2"][COST])

        engine = xai.LiveXAIEngine()
        with (
            patch.object(engine, "ensure_loaded"),
            patch.object(engine, "_screen_and_id_col", return_value=(screen, screen["processed"], ID)),
            patch.object(engine, "_explain_single", return_value=(np.zeros(5), 0.0, np.zeros(5))),
        ):
            simulated = engine.simulate_whatif({
                "kind": "dpwh", "record_id": "DPWH-2024-0", "overrides": {"cost_abc_ratio": 1.25},
            })
        self.assertEqual(simulated["scope"], "model_input_sensitivity")
        self.assertEqual(simulated["feature_vector"][0], 1.25)
        self.assertNotIn("statutory_checks", simulated)
        self.assertNotIn("statutory_flags", simulated)


if __name__ == "__main__":
    unittest.main()
