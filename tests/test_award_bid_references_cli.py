"""Exercise the award-to-bid reference command on disposable, source-anchored stages."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from refresh_official import BUYER, COLUMNS, date_from_source, identifier_tables, number_id
from source_observations import write_observations


CLI = Path(__file__).resolve().parents[1] / "tools" / "audit_award_bid_references.py"
A, B = "a" * 64, "b" * 64
STAMP = "2026-11-01T00:00:00Z"
PRIVATE = "UNRELATED_TABLE_OR_CELL_DO_NOT_ECHO"
AWARD = "philgeps:award:81"
BIDS = ["philgeps:tender:7", "philgeps:tender:12"]


class AwardBidReferenceCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="synthetic-award-bids-")
        self.addCleanup(tmp.cleanup)
        self.stage = Path(tmp.name)
        self.official = self.stage / "official"
        self.official.mkdir()
        self.manifest = self.official / "provenance.json"
        self.archive = self.official / "source_observations.jsonl"
        self.sidecar = self.official / "scoring_exclusions.json"

    def stage_editions(self, editions, *, award_date="01/10/2026"):
        files, rows = [], []
        for release, digest, records in editions:
            files.append({"release": release, "source_sha256": digest, "observed_at": STAMP,
                          "value_origin": "decoded_source_cells",
                          "count": {"national_records": 150, "tagum_line_item_rows": len(records)}})
            for number, award, bid in records:
                cells = dict.fromkeys(COLUMNS.values(), "")
                cells.update(buyer=BUYER, award_reference=award, bid_reference=bid, award_date=award_date,
                             awardee="Synthetic Recipient", contract_amount_php="5", award_title=PRIVATE)
                rows.append(dict(cells, source_record_number=number, source_release=release, source_sha256=digest))
        frame = pd.DataFrame(rows)
        self.manifest.write_text(json.dumps({"evidence_schema_version": 1, "files": files}), encoding="utf-8")
        write_observations(self.archive, frame, list(COLUMNS.values()), files, number_id, date_from_source)
        # No projection or disagreement table may substitute for the decoded evidence.
        for name in ("tagum_philgeps_tenders.csv", "tagum_philgeps_awards.csv", "source_disagreements.json"):
            (self.official / name).write_text(PRIVATE, encoding="utf-8")
        return frame

    @staticmethod
    def pair():
        return [("2026Q3", A, [("11", "0081", "0007")]), ("2026Q4", B, [("2", "81", "12")])]

    def put_receipt(self, receipt):
        self.sidecar.write_text(json.dumps(receipt), encoding="utf-8")

    def invoke(self, *args):
        def tree():
            return {p.relative_to(self.stage): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in self.stage.rglob("*")}
        before = tree()
        run = subprocess.run([sys.executable, "-I", "-B", str(CLI), *map(str, args)], cwd=self.stage,
                             capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(before, tree())
        self.assertNotIn(PRIVATE, run.stdout + run.stderr)
        return run

    def success(self):
        run = self.invoke("--stage-dir", self.stage)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        return json.loads(run.stdout)

    def invalid(self, *args, usage=False):
        run = self.invoke(*args)
        self.assertEqual((run.returncode, run.stdout), (2 if usage else 1, ""))
        self.assertEqual(json.loads(run.stderr), {
            "status": "error", "error": "invalid_arguments" if usage else "invalid_or_incomplete_stage",
        })
        self.assertNotIn(str(self.stage), run.stderr)

    def test_exact_raw_pairs_and_staged_withholding_without_selecting_a_tender(self):
        rows = self.stage_editions(self.pair())
        _, awards, _, receipt = identifier_tables(rows)
        self.assertEqual(awards.bid_reference.tolist(), [""])
        self.assertEqual(len(receipt["withheld_award_links"]), 1)
        self.put_receipt(receipt)
        r = self.success()
        self.assertEqual((r["schema_version"], r["status"], r["coverage"]["assessed_awards"]), (1, "assessed", 1))
        lead, = r["leads"]
        expected = []
        for (release, digest, records), tender_case in zip(self.pair(), BIDS):
            number, raw_award, raw_bid = records[0]
            expected.append({"tender_case_id": tender_case, "bid_reference": tender_case.rsplit(":", 1)[1],
                             "observations": [{"source_release": release, "source_sha256": digest,
                                               "source_record_number": number, "observed_at": STAMP,
                                               "raw_award_reference": raw_award, "raw_bid_reference": raw_bid}]})
        self.assertEqual(lead, {"case_id": AWARD, "award_reference": "81",
                               "status": "conflicting_recorded_bid_references",
                               "withholding_receipt": "matched", "candidates": expected})
        self.assertIn("correct tender", r["limitations"])
        self.assertIn("No lead is not clearance", r["limitations"])
        self.assertIn("original award", r["reviewer_check"])

    def test_unprojected_award_survives_absent_empty_or_inexact_link_receipt(self):
        rows = self.stage_editions(self.pair(), award_date="")
        _, awards, _, receipt = identifier_tables(rows)
        self.assertTrue(awards.empty)
        self.assertEqual(receipt["withheld_award_links"], [])
        source, = self.success()["leads"]
        self.assertEqual(source["withholding_receipt"], "not_verified")
        for candidates in (None, [BIDS[0]], [*BIDS, "philgeps:tender:70"]):
            with self.subTest(candidates=candidates):
                if candidates is not None:
                    receipt["withheld_award_links"] = [{"status": "unresolved_disagreement", "award_case_id": AWARD,
                                                        "candidate_tender_case_ids": candidates}]
                self.put_receipt(receipt)
                self.assertEqual(self.success()["leads"], [source])

    def test_aliases_preserve_anchors_and_do_not_establish_comparability(self):
        editions = self.pair()
        alias = "2025Q4", A, editions[0][2]
        self.stage_editions([editions[0], alias])
        r = self.success()
        self.assertEqual((r["status"], r["coverage"]["assessed_awards"], r["leads"]), ("unavailable", 0, []))
        self.stage_editions([*editions, alias])
        r = self.success()
        lead, = r["leads"]
        self.assertEqual(r["coverage"]["assessed_awards"], 1)
        self.assertEqual([(a["source_release"], a["source_sha256"], a["source_record_number"])
                          for a in lead["candidates"][0]["observations"]], [("2025Q4", A, "11"), ("2026Q3", A, "11")])

    def test_assessed_zero_is_not_sparse_invalid_or_single_file_disagreement(self):
        self.stage_editions([("2026Q3", A, [("1", "81", "007"), ("2", "82", "7"), ("3", "83", "7"),
                                          ("4", "84", "7"), ("5", "84", "12")]),
                            ("2026Q4", B, [("6", "81", "7"), ("7", "82", ""), ("8", "83", "UNKNOWN-ID"),
                                          ("9", "84", "12")])])
        r = self.success()
        self.assertEqual((r["status"], r["leads"]), ("assessed", []))
        self.assertEqual([r["coverage"][k] for k in ("bound_awards", "assessed_awards", "unassessed_awards",
                         "ambiguous_awards", "invalid_bid_awards", "within_digest_conflict_awards")], [4, 1, 1, 2, 1, 1])

    def test_legacy_unavailable_distinct_from_missing_modern_and_invalid_archives(self):
        self.invalid("--stage-dir", self.stage)
        self.manifest.write_text(json.dumps({"files": [{"release": "2026Q4", "source_sha256": B,
                                 "count": {"tagum_line_item_rows": 1}}]}), encoding="utf-8")
        r = self.success()
        self.assertEqual((r["status"], r["reason"], r["coverage"], r["leads"]),
                         ("unavailable", "observation_archive_unavailable", None, []))
        self.archive.write_text("{}\n", encoding="utf-8")
        self.invalid("--stage-dir", self.stage)
        self.stage_editions(self.pair())
        original = self.archive.read_bytes()
        self.archive.unlink()
        self.invalid("--stage-dir", self.stage)
        rows = list(map(json.loads, original.splitlines()))
        rows[0]["case_ids"]["award"] = "philgeps:award:80"
        self.archive.write_text("\n".join(map(json.dumps, rows)) + "\n", encoding="utf-8")
        self.invalid("--stage-dir", self.stage)

    def test_invalid_optional_json_and_arguments_emit_only_sanitized_error(self):
        self.stage_editions(self.pair())
        self.sidecar.write_text('{"schema_version":1,"schema_version":1}', encoding="utf-8")
        self.invalid("--stage-dir", self.stage)
        self.invalid("--stage-dir", self.stage / ".." / self.stage.name)
        self.invalid("--stage-dir", self.official)
        self.invalid("--stage-dir", "")
        self.invalid("--stage", self.stage, usage=True)
        self.invalid("--stage-dir", self.stage, "--stage-dir", self.stage, usage=True)
        self.invalid(usage=True)


if __name__ == "__main__":
    unittest.main()
