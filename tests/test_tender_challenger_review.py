import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tender_challenger_review import contextual_order, records_for_csv, tender_references, write_csv


class ChallengerReviewTests(unittest.TestCase):
    def test_frozen_sort_has_no_invalid_and_resolves_ties(self):
        refs = tender_references(["1001", "1002", "1003", "1004", "1005"])
        scores = [0.8, np.nan, 0.8, 0.0, 0.9]
        ranked = contextual_order(refs, scores, 5)
        self.assertEqual(ranked[0], 4)
        self.assertEqual(set(ranked), {0, 2, 4})
        order = [3, 0, 4, 1, 2]
        shuffled = refs[order]
        replay = contextual_order(shuffled, np.array(scores)[order], 5)
        self.assertEqual(list(refs[ranked]), list(shuffled[replay]))

    def test_rejects_invalid_or_repeated_identifiers(self):
        for items in [["01"], ["10", "10"], ["=1+2"], ["١١"], ["bad-ref"]]:
            with self.assertRaises(ValueError):
                tender_references(items)

    def test_writes_only_safe_columns_to_new_csv(self):
        refs = tender_references(["1001"])
        details = {0: {"score": None, "budget_signal": 0.5, "timing_signal": 0.0, "context_scope": None,
                       "explanation": {"internal": "not exported"}}}
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch)/"queue.csv"
            write_csv(path, records_for_csv(refs,{0:1},details,"diverse"))
            with path.open(newline="",encoding="utf-8") as handle:
                [row] = list(csv.DictReader(handle))
            self.assertEqual(row["bid_reference"], "1001")
            self.assertEqual(row["score"], "")
            self.assertNotIn("explanation", row)
            with self.assertRaises(FileExistsError):
                write_csv(path, [])


if __name__ == "__main__":
    unittest.main()
