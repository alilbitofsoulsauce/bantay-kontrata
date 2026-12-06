"""Check the opt-in tender queue's output contract without touching the real snapshot."""
import csv
from pathlib import Path
import tempfile
import unittest

import numpy as np

from rank_peer_tail import QUEUE_COLUMNS, tender_queue, write_queue


class QueueExportTests(unittest.TestCase):
    def test_exact_budget_fields_order_and_refuses_overwrite(self):
        ids = np.array([str(i) for i in range(20)])
        ranks = {
            "score": np.arange(20) / 20,
            "channels": np.column_stack((np.arange(20) / 20, np.zeros(20))),
            "outside_training_support": np.ones((20, 2), dtype=bool),
        }
        rows = tender_queue(ids, ranks)
        self.assertEqual(rows, [{"bid_reference": "19", "score": 0.95,
                                 "leading_channel": "budget", "outside_training_support": True}])
        with tempfile.TemporaryDirectory() as scratch:
            output = Path(scratch) / "queue.csv"
            write_queue(output, rows)
            content = output.read_bytes()
            with output.open(encoding="utf-8", newline="") as fp:
                csv_rows = csv.DictReader(fp)
                self.assertEqual(tuple(csv_rows.fieldnames), QUEUE_COLUMNS)
                self.assertEqual(next(csv_rows)["bid_reference"], "19")
            with self.assertRaises(FileExistsError):
                write_queue(output, rows)
            self.assertEqual(output.read_bytes(), content)

    def test_noncanonical_or_ambiguous_holdout_ids_are_rejected(self):
        for ids in (np.array(["123", "123"]), np.array(["=1+1"])):
            with self.assertRaisesRegex(ValueError, "unique|canonical"):
                tender_queue(ids, {})


if __name__ == "__main__":
    unittest.main()
