"""The official notice cited by a prepared case must identify that exact case."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from evidence_cases import RELATIVE_EVIDENCE_PATH, load_evidence_cases


LEGACY = "https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid="
MODERN = "https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/"


def packet(reference, url):
    return {
        "id": "case-one", "title": "Synthetic notice", "summary": "Three stated times.",
        "source_limit": "Effective deadline unknown.", "source_label": "Test fixture",
        "reviewer_prompt": "Compare the signed notice.", "source_type": "official_notice",
        "official_reference": reference, "evidence_outcome": "documented_discrepancy",
        "source_url": url, "source_checked_on": "2026-10-21", "source_version": "Synthetic v1",
        "lot_budgets": [],
        "timeline": [dict(role=role, label=role, value=f"2026-10-20T{hour}:00:00+08:00",
                          excerpt="Synthetic source text.", evidence_note="Stated time only.",
                          source_section=role, source_url=url)
                     for role, hour in (("bid_submission", "09"), ("portal_close", "10"),
                                        ("bid_opening", "11"))],
    }


class NoticeReferenceTests(unittest.TestCase):
    def load(self, case):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / RELATIVE_EVIDENCE_PATH
            path.parent.mkdir()
            path.write_text(json.dumps([case]), encoding="utf-8")
            return load_evidence_cases(root)

    def test_both_exact_routes_preserve_entire_packet(self):
        for base in (LEGACY, MODERN):
            for reference in ("101", "9" * 30):
                case = packet(reference, base + reference)
                with self.subTest(url=case["source_url"]):
                    self.assertEqual(self.load(case), [case])

    def test_wrong_notice_abstains_even_if_all_observation_urls_agree(self):
        for base in (LEGACY, MODERN):
            for outcome in ("documented_discrepancy", "not_assessable"):
                case = packet("101", base + "102")
                case["evidence_outcome"] = outcome
                with self.subTest(base=base, outcome=outcome), self.assertRaises(ValueError):
                    self.load(case)

    def test_reference_and_route_must_be_canonical(self):
        invalid = [("101", "https://philgeps.gov.ph/"), ("101", MODERN + "101?edition=2"),
                   ("101", LEGACY + "101#details"), ("101", MODERN + "101/"),
                   ("101", MODERN + "101\n"), ("1", MODERN + "01"),
                   ("0", MODERN + "0"), ("09", LEGACY + "09"), ("１０１", MODERN + "１０１"),
                   ("1" * 31, MODERN + "1" * 31)]
        for reference, url in invalid:
            with self.subTest(reference=reference, url=url), self.assertRaises(ValueError):
                self.load(packet(reference, url))
