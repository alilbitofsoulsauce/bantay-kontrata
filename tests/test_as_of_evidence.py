"""Synthetic exact captures for the as-seen tender freeze gate."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import blind_tender_review as blind


TARGET = "90000000000000000001"
CONTROL = "90000000000000000002"
EARLY_CAPTURE = "2026-09-05T19:59:00Z"
CUT_PHT = "2026-09-06T04:00:00+08:00"
CUT_UTC = "2026-09-05T20:00:00Z"
LATE_CAPTURE = "2026-09-10T01:00:00Z"


def dashboard_bytes(window):
    payload = {
        "tender": {"records": [
            {"bid_reference": TARGET, "notice_title": "[Synthetic] amendment target", "rank": 2,
             "published_date": "2026-09-01", "closing_date": f"2026-09-{1 + window:02d}",
             "notice_window_days": window},
            {"bid_reference": CONTROL, "notice_title": "[Synthetic] comparison", "rank": 1,
             "published_date": "2026-09-06", "closing_date": "2026-09-12",
             "notice_window_days": 6},
        ]},
        "tender_model_comparison": {"by_reference": {
            TARGET: {"timing": {"active": True, "rank": 1 if window == 4 else 2}},
            CONTROL: {"timing": {"active": True, "rank": 2 if window == 4 else 1}},
        }},
    }
    raw = blind.canonical({**payload, "snapshot_id": blind.digest(payload)})
    return (b'<!doctype html><title>Synthetic evidence fixture</title>'
            b'<script id="dataset" type="application/json">'
            + raw + b"</script>\n")


def receipt_for(payload, captured_at=EARLY_CAPTURE):
    # A test declaration, not a source publication time or third-party timestamp.
    return {"schema_version": 1, "stage": "tender", "dataset_sha256": payload["snapshot_id"],
            "captured_at": captured_at}


class AsSeenTenderEvidenceTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="synthetic-as-seen-evidence-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.old = self.write_dashboard("old.html", dashboard_bytes(4))
        self.new = self.write_dashboard("new.html", dashboard_bytes(8))

    def write_dashboard(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return blind.load_dashboard(path)

    def freeze(self, payload, receipt, cutoff=CUT_UTC, as_of="2026-09-06"):
        return blind.review_snapshot_from_dashboard(
            payload, as_of, "timing", observation_receipt=receipt, observation_cutoff=cutoff,
        )

    def test_original_queue_is_eligible_but_later_amendment_cannot_be_substituted(self):
        for payload, expected in ((self.old, 4), (self.new, 8)):
            row = payload["tender"]["records"][0]
            self.assertEqual(row["published_date"], "2026-09-01")
            self.assertEqual(row["notice_window_days"], expected)
        early = receipt_for(self.old)
        late = receipt_for(self.new, LATE_CAPTURE)
        before = deepcopy((self.old, self.new, early, late))

        frozen = self.freeze(self.old, early)
        self.assertEqual((frozen["schema_version"], frozen["evidence_mode"]), (2, "as_seen"))
        self.assertEqual(frozen["challenger_ids"], [TARGET, CONTROL])
        self.assertEqual(frozen["incumbent_ids"], [CONTROL, TARGET])
        self.assertEqual(frozen["dataset_sha256"], self.old["snapshot_id"])
        self.assertEqual(frozen["observation_receipt"], early)
        with self.assertRaises(ValueError):
            self.freeze(self.new, late)  # genuine capture, unavailable at the older cutoff
        with self.assertRaises(ValueError):
            self.freeze(self.new, early)  # old receipt cannot bind a different edition

        later = self.freeze(self.new, late, "2026-09-10T01:01:00Z", as_of="2026-09-10")
        self.assertEqual(later["challenger_ids"], [CONTROL, TARGET])
        self.assertNotEqual(later["dataset_sha256"], frozen["dataset_sha256"])
        self.assertEqual((self.old, self.new, early, late), before)

    def test_canonical_dashboard_digest_covers_unselected_data_and_rejects_stale_digests(self):
        expected = self.freeze(self.old, receipt_for(self.old))
        # The receipt covers the canonical dataset, not incidental HTML formatting.
        repackaged = self.write_dashboard("repackaged.html", b"\n" + dashboard_bytes(4) + b"\n")
        self.assertEqual(self.freeze(repackaged, receipt_for(self.old)), expected)

        edited = deepcopy(self.old)
        edited["tender"]["records"][1]["notice_title"] = "[Synthetic] changed title, same ranks"
        with self.assertRaises(ValueError):
            self.freeze(edited, receipt_for(self.old))  # old checksum cannot describe altered payload
        edited["snapshot_id"] = blind.digest({k: v for k, v in edited.items() if k != "snapshot_id"})
        self.assertNotEqual(edited["snapshot_id"], self.old["snapshot_id"])
        with self.assertRaises(ValueError):
            self.freeze(edited, receipt_for(self.old))  # valid re-seal still needs its own receipt

    def test_offset_equivalence_cutoff_equality_and_manila_calendar_date_are_separate(self):
        early = receipt_for(self.old)
        utc = self.freeze(self.old, early, CUT_UTC)
        manila = self.freeze(self.old, early, CUT_PHT)
        self.assertEqual(utc, manila)
        self.assertEqual(utc["observation_cutoff"], CUT_UTC)
        # A record dated September 6 Manila is not excluded by the September 5 UTC date.
        self.assertEqual(utc["as_of"], "2026-09-06")
        self.assertIn(CONTROL, utc["eligible_ids"])
        boundary = self.freeze(self.old, receipt_for(self.old, captured_at=CUT_UTC))
        self.assertEqual(boundary["observation_receipt"]["captured_at"], CUT_UTC)
        with self.assertRaises(ValueError):
            self.freeze(self.old, early, as_of="2026-09-07")
        prior_only = deepcopy(self.old)
        prior_only["tender"]["records"][1].update(published_date="2026-09-05", closing_date="2026-09-11")
        prior_only["snapshot_id"] = blind.digest({
            k: v for k, v in prior_only.items() if k != "snapshot_id"
        })
        # Both printed dates pass the old check; v2 independently requires the
        # label to equal the observation cutoff's Manila civil date.
        self.assertEqual(blind.review_snapshot_from_dashboard(
            prior_only, "2026-09-05", "timing",
        )["schema_version"], 1)
        with self.assertRaises(ValueError):
            self.freeze(prior_only, receipt_for(prior_only), as_of="2026-09-05")
        # A later fractional observation within the same second cannot pass.
        with self.assertRaises(ValueError):
            self.freeze(self.old, receipt_for(self.old, "2026-09-05T19:59:59.900000Z"),
                        "2026-09-05T19:59:59.850000Z")
        for bad in ("2026-09-06", "2026-09-06T04:00:00", "2026-09-05T20:00:00-00:00"):
            with self.subTest(cutoff=bad), self.assertRaises(ValueError):
                self.freeze(self.old, early, bad)

    def test_missing_unknown_or_malformed_receipts_never_promote_retrospective_snapshot(self):
        early = receipt_for(self.old)
        for kwargs in ({"observation_receipt": early}, {"observation_cutoff": CUT_UTC}):
            with self.subTest(partial=kwargs), self.assertRaises(ValueError):
                blind.review_snapshot_from_dashboard(self.old, "2026-09-06", "timing", **kwargs)
        for bad in (
            {}, [], {k: v for k, v in early.items() if k != "captured_at"},
            dict(early, captured_at=None), dict(early, captured_at="unknown"),
            dict(early, captured_at="2026-09-05T19:59:00"),
            dict(early, captured_at="2026-09-06T03:59:00+08:00"),
            dict(early, dataset_sha256="0" * 64), dict(early, schema_version=True),
            dict(early, stage="award"), dict(early, extra="unsupported"),
        ):
            with self.subTest(receipt=bad), self.assertRaises(ValueError):
                self.freeze(self.old, bad)

    def test_legacy_snapshot_retains_exact_shape_and_draw_cannot_cross_evidence_modes(self):
        legacy = blind.review_snapshot_from_dashboard(self.old, "2026-09-06", "timing")
        self.assertEqual(legacy, {
            "schema_version": 1, "stage": "tender", "as_of": "2026-09-06",
            "dataset_sha256": self.old["snapshot_id"], "eligible_ids": [TARGET, CONTROL],
            "incumbent_ids": [CONTROL, TARGET], "challenger_ids": [TARGET, CONTROL],
        })
        seen = self.freeze(self.old, receipt_for(self.old))
        seed = "e" * 64
        old_key = blind.draw(legacy, 1, 2, seed)
        seen_key = blind.draw(seen, 1, 2, seed)
        self.assertNotEqual(old_key["snapshot_sha256"], seen_key["snapshot_sha256"])
        self.assertEqual(blind.draw(seen, 1, 2, seed), seen_key)
        self.assertEqual({row["bid_reference"] for row in blind.worksheet(seen_key)}, {TARGET, CONTROL})
        self.assertTrue(all(tuple(row) == blind.CSV_FIELDS for row in blind.worksheet(seen_key)))
        with self.assertRaises(ValueError):
            blind.summarize(seen, old_key, blind.worksheet(old_key))
        with self.assertRaises(ValueError):
            blind.summarize(legacy, seen_key, blind.worksheet(seen_key))


if __name__ == "__main__":
    unittest.main()
