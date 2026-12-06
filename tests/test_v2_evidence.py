from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile
import unittest

from evidence_cases import RELATIVE_EVIDENCE_PATH, load_evidence_cases


DATA = Path(__file__).resolve().parents[1] / "data"
SOURCE_URL = (
    "https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/"
    "PrintableBidNoticeAbstractUI.aspx?refid=11424537"
)


class EvidenceCasesTests(unittest.TestCase):
    def setUp(self):
        self.cases = load_evidence_cases(DATA)
        self.by_id = {case["id"]: case for case in self.cases}

    def test_official_notice_separates_submission_opening_and_portal_close(self):
        packet = self.by_id["tagum-11424537"]
        self.assertEqual(packet["official_reference"], "11424537")
        self.assertEqual(packet["source_url"], SOURCE_URL)
        self.assertEqual(packet["source_checked_on"], "2026-12-06")
        by_role = {item["role"]: item for item in packet["timeline"]}
        self.assertEqual(by_role["bid_submission"]["value"], "2024-11-25T17:00:00+08:00")
        self.assertEqual(by_role["bid_opening"]["value"], "2024-11-26T09:00:00+08:00")
        self.assertEqual(by_role["portal_close"]["value"], "2024-11-26T09:00:00+08:00")
        self.assertEqual(
            datetime.fromisoformat(by_role["portal_close"]["value"])
            - datetime.fromisoformat(by_role["bid_submission"]["value"]),
            timedelta(hours=16),
        )
        self.assertEqual(packet["evidence_outcome"], "documented_discrepancy")

    def test_lot_budgets_are_not_award_ratios(self):
        packet = self.by_id["tagum-11424537"]
        self.assertEqual([lot["amount_php"] for lot in packet["lot_budgets"]], [323791, 702876])
        self.assertEqual(sum(lot["amount_php"] for lot in packet["lot_budgets"]), 1026667)
        for item in packet["timeline"] + packet["lot_budgets"]:
            self.assertEqual(item["source_url"], SOURCE_URL)
            self.assertTrue(item["source_section"])
            self.assertTrue(item["excerpt"])
        self.assertIn("does not establish a lot-to-award pairing", packet["source_limit"])
        self.assertNotIn("model_score", packet)
        self.assertNotIn("reviewer_disposition", packet)

    def test_missing_evidence_example_does_not_invent_official_facts(self):
        packet = self.by_id["unlinked-award-example"]
        self.assertEqual(packet["evidence_outcome"], "not_assessable")
        self.assertEqual(packet["source_type"], "synthetic_example")
        for key in ("official_reference", "source_url", "source_version", "source_checked_on"):
            self.assertIsNone(packet[key])
        self.assertEqual(packet["timeline"], [])
        self.assertEqual(packet["lot_budgets"], [])
        self.assertIn("No actual award or supplier", packet["source_limit"])

    def test_legacy_dataset_can_omit_curated_packets(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(load_evidence_cases(Path(directory)), [])

    def test_malformed_packets_do_not_publish(self):
        def set_field(index, field, value):
            return lambda packets: packets[index].__setitem__(field, value)

        def set_event_field(index, field, value):
            return lambda packets: packets[0]["timeline"][index].__setitem__(field, value)

        invalid = {
            "duplicate case": lambda packets: packets.append(packets[0]),
            "adding a model verdict": set_field(0, "model_score", 0.78),
            "inventing an award reference": set_field(1, "official_reference", "11424537"),
            "changing an unresolved case to resolved": set_field(1, "evidence_outcome", "documented_discrepancy"),
            "non-government source": set_field(0, "source_url", "https://philgeps.gov.ph.example.com/"),
            "mismatched evidence source": set_event_field(0, "source_url", SOURCE_URL + "1"),
            "missing UTC offset": set_event_field(0, "value", "2024-11-25T17:00:00"),
            "duplicate observation": set_event_field(0, "role", "bid_opening"),
            "no actual deadline conflict": set_event_field(0, "value", "2024-11-26T09:00:00+08:00"),
            "boolean masquerading as budget": lambda packets: packets[0]["lot_budgets"][0].__setitem__("amount_php", True),
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / RELATIVE_EVIDENCE_PATH
            path.parent.mkdir()
            for label, mutate in invalid.items():
                with self.subTest(label=label):
                    altered = deepcopy(self.cases)
                    mutate(altered)
                    path.write_text(json.dumps(altered), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "Invalid evidence cases"):
                        load_evidence_cases(root)
            path.write_text('[{"id":"one", "id":"two"}]', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate field"):
                load_evidence_cases(root)


if __name__ == "__main__":
    unittest.main()
