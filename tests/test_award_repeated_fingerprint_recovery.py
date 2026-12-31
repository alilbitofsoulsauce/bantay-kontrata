"""Cold-handoff regression for exact repeated-Award locator replay.

The complete source recovery set is the original extract, its saved metadata
locator, and the two raw evidence files from the historical stage. No scored
tables, dashboard, application, database or current-stage pointer is needed.
All fixture data is synthetic.
"""
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import test_award_repeated_fingerprints_cli as records
import test_refresh_official as staging
from refresh_official import COLUMNS
from source_observations import OBSERVATIONS_FILE, sha256
from tools.audit_award_repeated_fingerprints import report


CLI = Path(__file__).resolve().parents[1] / "tools" / "verify_award_repeated_fingerprint_source_row.py"
PROV = Path("official/provenance.json")
ARCHIVE = Path("official") / OBSERVATIONS_FILE
FIELDS = [
    "award_reference", "buyer", "bid_reference", "solicitation_number",
    "notice_title", "classification", "procurement_mode", "published_date",
    "closing_date", "approved_budget_php", "line_item_number", "item_name",
    "quantity", "unit_of_measure", "item_budget_php", "award_title", "awardee",
    "award_date", "award_published_date", "contract_amount_php", "award_notice_status",
]
SELECTED = 'Synthetic café &amp; "quoted" procurement'
OUTSIDE = "SYNTHETIC_OUTSIDE_RECOVERY_ROW"


class AwardRepeatedFingerprintRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.root
        self.fresh = self.root / "independent cold handoff"
        self.fresh.mkdir()

    def tree(self):
        return {p.relative_to(self.root): (
            p.lstat().st_mtime_ns, p.lstat().st_size,
            sha256(p) if p.is_file() else None,
        ) for p in self.root.rglob("*")}

    def restore_stage(self, historical, name):
        stage = self.fresh / name
        (stage / "official").mkdir(parents=True)
        for rel in (PROV, ARCHIVE):
            shutil.copy2(historical / rel, stage / rel)
            self.assertEqual((stage / rel).read_bytes(), (historical / rel).read_bytes())
        self.assertEqual({p.relative_to(stage) for p in stage.rglob("*") if p.is_file()},
                         {PROV, ARCHIVE})
        return stage

    def replay(self, stage, original, locator):
        before = self.tree()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("BANTAY_")}
        env.update(BANTAY_DATA_DIR=str(self.fresh / "do-not-use-current-stage"),
                   BANTAY_DB_PATH=str(self.fresh / "do-not-create-review-database.sqlite3"))
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(CLI), "--stage-dir", str(stage),
             "--source-file", str(original), "--locator-file", str(locator)],
            cwd=self.fresh, env=env, capture_output=True, timeout=45,
        )
        self.assertEqual(self.tree(), before)
        for forbidden in (OUTSIDE, str(self.root), "do-not-create-review", "Traceback"):
            self.assertNotIn(forbidden.encode("utf-8"), result.stdout + result.stderr)
        return result

    def test_only_exact_raw_historical_stage_is_needed_and_reserialization_does_not_replay(self):
        row = records.record(" 00601 ", title=SELECTED)
        another = dict(row, **{"Award Reference No.": "602"})
        outside = dict(row, **{"Procuring Entity (PE)": "OTHER BUYER",
                               "Notice Title": OUTSIDE + "\r\nsecond physical line"})
        original = self.fx.source("original national extract.csv", outside, row, another)
        first, _ = self.fx.stage(self.fx.fixture_base(), original, "first historical stage", "2026Q4")
        historical, _ = self.fx.stage(first, original, "historical alias stage", "2027Q1")
        group, = report(historical)["leads"]
        self.assertEqual([m["award_reference"] for m in group["members"]], ["601", "602"])
        member = group["members"][0]
        anchor, = [a for a in member["observations"] if a["source_release"] == "2026Q4"]
        self.assertEqual(anchor["source_record_number"], "2")
        self.assertEqual(anchor["raw_award_reference"], " 00601 ")
        self.assertEqual(anchor["source_sha256"], sha256(original))
        value = {
            "schema": "bantay-award-repeated-fingerprint-source-locator/v1",
            "case_id": member["case_id"], "bid_reference": group["bid_reference"],
            "line_item_number": group["line_item_number"],
            "group_first_award_reference": group["members"][0]["award_reference"],
            "source_release": anchor["source_release"], "source_sha256": anchor["source_sha256"],
            "source_record_number": anchor["source_record_number"],
            "stage_provenance_sha256": sha256(historical / PROV),
            "stage_observation_sha256": sha256(historical / ARCHIVE),
            "fields": FIELDS,
        }
        saved = self.root / "original saved locator.json"
        saved.write_bytes((json.dumps(value, ensure_ascii=True, indent=2) + "\n").encode("ascii"))
        self.assertNotIn(b"Synthetic", saved.read_bytes())
        protected = {p: (p.lstat().st_mtime_ns, sha256(p))
                     for p in (original, saved, historical / PROV, historical / ARCHIVE)}

        # Upload/rename independently; never load a current application store or
        # rely on a retained snapshot with score artifacts.
        relocated_original = self.fresh / "renamed extract.tsv"
        relocated_locator = self.fresh / "renamed saved locator.json"
        shutil.copy2(original, relocated_original)
        shutil.copy2(saved, relocated_locator)
        with relocated_original.open(encoding="utf-8", newline="") as stream:
            raw = next(r for i, r in enumerate(csv.DictReader(stream), 1) if i == 2)
        expected = {field: raw[heading] for field in FIELDS
                    for heading, mapped in COLUMNS.items() if mapped == field}
        self.assertEqual(expected["award_reference"], " 00601 ")
        self.assertEqual(expected["notice_title"], SELECTED)

        historical_result = self.replay(historical, original, saved)
        self.assertEqual((historical_result.returncode, historical_result.stderr), (0, b""))
        self.assertEqual(json.loads(historical_result.stdout),
                         {"schema_version": 1, "status": "matched", "cells": expected})
        self.assertEqual(list(json.loads(historical_result.stdout)["cells"]), FIELDS)

        cold = self.restore_stage(historical, "exact raw stage")
        exact = self.replay(cold, relocated_original, relocated_locator)
        self.assertEqual((exact.returncode, exact.stderr, exact.stdout),
                         (0, b"", historical_result.stdout))

        for rel in (PROV, ARCHIVE):
            with self.subTest(reserialized=rel.name):
                changed = self.restore_stage(historical, "reserialized " + rel.name)
                path = changed / rel
                original_bytes = path.read_bytes()
                if rel == PROV:
                    parsed = json.loads(original_bytes)
                    new_bytes = (json.dumps(parsed, ensure_ascii=False, indent=4) + "\n").encode("utf-8")
                    self.assertEqual(json.loads(new_bytes), parsed)
                else:
                    parsed = [json.loads(line) for line in original_bytes.splitlines()]
                    new_bytes = "".join(json.dumps(r, ensure_ascii=False, separators=(", ", ": ")) + "\n"
                                        for r in parsed).encode("utf-8")
                    self.assertEqual([json.loads(line) for line in new_bytes.splitlines()], parsed)
                self.assertNotEqual(new_bytes, original_bytes)
                path.write_bytes(new_bytes)
                refused = self.replay(changed, relocated_original, relocated_locator)
                self.assertEqual((refused.returncode, refused.stderr), (1, b""))
                self.assertEqual(json.loads(refused.stdout), {"schema_version": 1, "status": "mismatch"})

        self.assertEqual({p: (p.lstat().st_mtime_ns, sha256(p)) for p in protected}, protected)
        self.assertFalse((self.fresh / "do-not-create-review-database.sqlite3").exists())


if __name__ == "__main__":
    unittest.main()
