"""A shared agency solicitation label does not identify a particular notice's deadline.

These synthetic extracts contain no bidding step or addendum evidence. The
chronology screen must keep the exact award/bid row and abstain when its
references or dates are ambiguous.
"""
import unittest

import test_refresh_official as staging
from source_observations import sha256
from tools.audit_award_tender_chronology import report


def notice(bid, closing, award=None):
    row = (staging.source_fields(bid) if award is None
           else staging.award_fields(bid, award, "15000"))
    row.update({"Solicitation No.": "SYN-AGENCY-77", "Notice Title": "Same synthetic title",
                "Closing Date": closing})
    if award is not None:
        row["Award Date"] = "15/10/2026"
    return row


class AssociatedNoticeChronologyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = staging.RefreshSnapshotTests()
        cls.fx.setUp()
        cls.addClassCleanup(cls.fx.doCleanups)
        cls.base = cls.fx.fixture_base()
        cls.original = cls.fx.source("initial.csv", notice("00901", "19/10/2026", "00501"))
        cls.initial, _ = cls.fx.stage(cls.base, cls.original, "initial")
        cls.initial_report = report(cls.initial)

    def branch(self, name, *rows):
        incoming = self.fx.source(name + ".csv", *rows)
        stage, _ = self.fx.stage(self.initial, incoming, name, quarter="2027Q1")
        decoded = staging.incoming_observations(stage, "2027Q1")
        self.assertEqual(len(decoded), len(rows))
        self.assertTrue(all(x["values"]["solicitation_number"] == "SYN-AGENCY-77" for x in decoded))
        return report(stage)

    def test_other_notice_same_solicitation_cannot_change_exact_comparison(self):
        (lead,) = self.initial_report["leads"]
        (row,) = lead["observations"]
        self.assertEqual((lead["status"], lead["case_id"], lead["tender_case_id"]),
                         ("recorded_award_before_closing", "philgeps:award:501", "philgeps:tender:901"))
        self.assertEqual((row["source_sha256"], row["source_record_number"],
                          row["raw_award_reference"], row["raw_bid_reference"],
                          row["raw_award_date"], row["raw_closing_date"]),
                         (sha256(self.original), "1", "00501", "00901", "15/10/2026", "19/10/2026"))
        for name, dates in [("early", ["10/10/2026"]), ("late", ["28/10/2026"]),
                            ("blank", [""]), ("conflicted", ["10/10/2026", "28/10/2026"])]:
            with self.subTest(name=name):
                r = self.branch(name, *(notice("00902", closing) for closing in dates))
                self.assertEqual(r["coverage"]["assessed_awards"], 1)
                self.assertEqual(r["leads"], [lead])

    def test_actual_conflict_on_selected_id_withholds_lead(self):
        for name, other in [("same-bid", notice("901", "28/10/2026")),
                            ("same-award", notice("902", "28/10/2026", "501"))]:
            with self.subTest(name=name):
                r = self.branch(name, other)
                self.assertEqual((r["status"], r["coverage"]["ambiguous_awards"],
                                  r["coverage"]["assessed_awards"], r["leads"]),
                                 ("unavailable", 1, 0, []))

    def test_missing_original_close_never_filled_from_other_notice(self):
        f = self.fx.source("missing.csv", notice("00901", "", "00501"),
                           notice("00902", "28/10/2026"))
        stage, _ = self.fx.stage(self.base, f, "missing")
        r = report(stage)
        self.assertEqual((r["status"], r["coverage"]["unassessed_awards"],
                          r["coverage"]["assessed_awards"], r["leads"]),
                         ("unavailable", 1, 0, []))


if __name__ == "__main__":
    unittest.main()
