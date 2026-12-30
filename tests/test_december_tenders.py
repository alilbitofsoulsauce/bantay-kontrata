"""Offline controls for the observed December 2026 mPhilGEPS experiment."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from tools.replay_december_tenders import (
    CAPTURE, build_cases, load_capture, original_interval, request_payload,
)
from tender_screen import TENDER_FEATURES


class DecemberTenderTests(unittest.TestCase):
    def test_source_identity_and_both_boards(self):
        rows = load_capture()
        self.assertEqual(len(rows), 174)
        self.assertEqual(len({row["ref"] for row in rows}), 174)
        dates = [row["published_date"] for row in rows]
        self.assertEqual(dates[-1], "2026-12-23")
        self.assertEqual(sum(d >= "2026-12-01" for d in dates), 79)
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "modified.json"
            bad.write_bytes(CAPTURE.read_bytes().replace(b"321316.75", b"321316.76"))
            with self.assertRaisesRegex(ValueError, "digest"):
                load_capture(bad)

    def test_context_excludes_same_day_future_and_non_scoring_fields(self):
        rows = load_capture()
        cases = build_cases(rows)
        self.assertEqual(len(cases), 79)
        self.assertEqual(cases.prior_tender_count.min(), 95)
        self.assertEqual(cases.prior_tender_count.max(), 170)
        self.assertEqual(set(build_cases(rows, fixed=True).prior_tender_count), {95})
        changed = deepcopy(rows)
        for row in changed:
            if row["published_date"] >= "2026-12-02" and row["ref"] != "177265":
                row["approved_budget_php"] = "999999999.00"
            row.pop("schedule", None)
            row["listing"] = "open"
            row["supplements"] = 0
        other = build_cases(changed[::-1])
        cols = list(TENDER_FEATURES)
        np.testing.assert_array_equal(cases.loc["177265", cols].values, other.loc["177265", cols].values)
        self.assertEqual(set(request_payload(rows[-1])), {
            "published_date", "closing_date", "procurement_mode", "classification", "approved_budget_php",
        })

    def test_original_deadline_is_a_separate_sensitivity_input(self):
        rows = load_capture()
        record = next(r for r in rows if r["ref"] == "189454")
        cases = build_cases(rows)
        self.assertEqual(cases.loc["189454", "notice_window_days"], 9)
        self.assertEqual(original_interval(record), 8)
        self.assertEqual(request_payload(record)["closing_date"], "2026-12-15")
        self.assertIsNone(original_interval(rows[-1]))
        altered = deepcopy(record)
        altered["schedule"]["approved_submission"] = "2026-12-16T09:00"
        with self.assertRaises(ValueError):
            original_interval(altered)

    def test_no_scores_for_duplicates_or_unsupported_history(self):
        rows = load_capture()
        with self.assertRaises(ValueError):
            build_cases(rows + rows[-1:])
        with self.assertRaises(ValueError):
            build_cases(rows[-79:])


if __name__ == "__main__":
    unittest.main()
