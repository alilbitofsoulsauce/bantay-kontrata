"""Public CLI contract for exact, local Award publication chronology source locators."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256


TOOLS = Path(__file__).resolve().parents[1] / "tools"
SINGLE = TOOLS / "verify_source_row.py"
BATCH = TOOLS / "verify_source_rows.py"
CASE = "philgeps:award:610"
FIELDS = ["award_reference", "award_date", "award_published_date"]
NTP_FIELDS = ["award_reference", "award_date", "notice_to_proceed_date"]
RAW2 = [" 00610 ", "20/10/2026 12:05 AM", " 19/10/2026 23:59:59 "]
RAW3 = ["0610", "20/10/2026", "19/10/2026"]
PRIVATE = "UNSELECTED_PRIVATE_MARKER"
BAD = {"status": "error", "error": "invalid_or_incomplete_input"}


def row(raw):
    ref, award, publication = raw
    return {**staging.award_fields("610", ref, "500"),
            "Award Date": award, "Published Date(Award)": publication,
            "Published Date": "01/10/2026", "Notice to Proceed Date": "18/10/2026",
            "Award Title": PRIVATE}


class AwardPublicationLocatorCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.root = fx.root
        base = fx.fixture_base()
        cls.original = fx.source(PRIVATE + ".csv",
            staging.source_fields("99", **{"Procuring Entity (PE)": "OTHER BUYER",
                                          "Notice Title": "outside\r\nthis review"}),
            row(RAW2), row(RAW3), row(["611", "20/10/2026", "21/10/2026"]))
        first, _ = fx.stage(base, cls.original, "first")
        cls.stage, _ = fx.stage(first, cls.original, "alias", "2027Q1")
        # A real edition contains an extra, competing publication heading. Its
        # presence also vetoes the clean citation for the same Award in this stage.
        alt = "Publish Date(Award)"
        cls.extra = staging.csv_file(fx.root / "extra.csv", [*staging.COLUMNS, alt],
            [{**row(RAW2), alt: "21/10/2026"}])
        cls.unattested, _ = fx.stage(cls.stage, cls.extra, "extra-stage", "2027Q2")
        cls.loc = dict(schema_version=1, source_system="philgeps_quarterly",
            audit="award_publication_chronology_audit", selection_key=CASE, case_id=CASE,
            source_release="2026Q4", source_sha256=sha256(cls.original),
            source_record_number="2", fields=FIELDS)

    def locator(self, name, doc):
        path = self.root / name
        path.write_bytes(json.dumps(doc).encode("utf-8"))
        return path

    def cli(self, command, *args):
        def fingerprint():
            return {p.relative_to(self.root): (sha256(p), p.stat().st_mtime_ns)
                    for p in self.root.rglob("*") if p.is_file()}
        before = fingerprint()
        run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(command), *map(str, args)],
                             cwd=self.root, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(fingerprint(), before)
        for secret in (PRIVATE, "OTHER BUYER", "outside", str(self.root), "Traceback"):
            self.assertNotIn(secret, run.stdout + run.stderr)
        return run

    def single(self, locator, original, stage):
        return self.cli(SINGLE, "--stage-dir", stage, "--source-file", original, "--locator-file", locator)

    def batch(self, stage, pairs):
        return self.cli(BATCH, "--stage-dir", stage,
                        *(arg for loc, src in pairs for arg in ("--pair", loc, src)))

    def assert_result(self, run, code, document):
        self.assertEqual((run.returncode, run.stdout, run.stderr),
                         (code, json.dumps(document, indent=2) + "\n", ""))

    def test_single_exact_literal_cells_wrong_original_row_or_release(self):
        loc = self.locator("current.json", {**self.loc, "dashboard_snapshot_id": "e"*64})
        renamed = self.root / "renamed.dat"
        renamed.write_bytes(self.original.read_bytes())
        self.assert_result(self.single(loc, renamed, self.stage), 0,
                           {"schema_version": 1, "status": "matched",
                            "cells": dict(zip(FIELDS, RAW2, strict=True))})
        changed = self.root / "same-size.csv"
        changed.write_bytes(renamed.read_bytes().replace(b"23:59:59", b"23:59:58", 1))
        self.assertEqual(changed.stat().st_size, renamed.stat().st_size)
        self.assertNotEqual(sha256(changed), sha256(renamed))
        for desc, doc, source, status in [
                ("wrong-file", self.loc, changed, "mismatch"),
                ("missing-file", self.loc, self.root / "absent.csv", "unavailable"),
                ("other-buyer", {**self.loc, "source_record_number": "1"}, renamed, "mismatch"),
                ("sibling-award", {**self.loc, "source_record_number": "4"}, renamed, "mismatch"),
                ("unknown-release", {**self.loc, "source_release": "2027Q4"}, renamed, "mismatch")]:
            with self.subTest(desc=desc):
                path = self.locator(desc + ".json", doc)
                self.assert_result(self.single(path, source, self.stage), 1,
                                   {"schema_version": 1, "status": status})

    def test_reverse_mixed_batch_preserves_row_order_role_and_failed_pair_isolation(self):
        alias = {**self.loc, "source_record_number": "3", "source_release": "2027Q1"}
        ntp = {**self.loc, "audit": "award_ntp_chronology_audit", "fields": NTP_FIELDS}
        series = [
            (alias, self.original, dict(zip(FIELDS, RAW3, strict=True))),
            (self.loc, self.extra, None),
            (ntp, self.original, dict(zip(NTP_FIELDS, [*RAW2[:2], "18/10/2026"], strict=True))),
            (self.loc, self.original, dict(zip(FIELDS, RAW2, strict=True)))]
        expected, pairs = [], []
        for i, (doc, src, cells) in enumerate(series, 1):
            pairs.append((self.locator(f"batch-{i}.json", doc), src))
            expected.append({"index": i, "status": "mismatch" if cells is None else "matched",
                             "locator": doc, **({} if cells is None else {"cells": cells})})
        self.assert_result(self.batch(self.stage, pairs), 1, {"schema_version": 1, "results": expected})

    def test_schema_role_privacy_and_locator_size_boundary(self):
        cap = self.locator("cap.json", self.loc)
        cap.write_bytes((b"\xef\xbb\xbf" + cap.read_bytes()).ljust(16384, b" "))
        over = self.root / "over.json"
        over.write_bytes(cap.read_bytes() + b" ")
        duplicate = self.root / "duplicate.json"
        duplicate.write_bytes(b'{"case_id":"'+ PRIVATE.encode() +b'",'+json.dumps(self.loc).encode()[1:])
        bad = [duplicate, over, *(self.locator(f"bad-{i}.json", {**self.loc, **extra})
               for i, extra in enumerate([
                   {"case_id": "philgeps:tender:610", "selection_key": "philgeps:tender:610"},
                   {"fields": ["award_reference", "award_date", "published_date"]},
                   {"fields": FIELDS[::-1]}, {"schema_version": True},
                   {"raw_award_published_date": PRIVATE}, {"candidate_case_id": "philgeps:tender:610"},
                   {"selection_key": CASE+"|award_published_date"}, {"source_record_number": 2}]))]
        bad_run = self.single(over, self.original, self.stage)
        self.assertEqual((bad_run.returncode, bad_run.stdout, json.loads(bad_run.stderr)), (1, "", BAD))
        pairs = [(path, self.original) for path in [*bad, cap]]
        expected = [{"index": i, "status": "error"} for i in range(1, len(bad)+1)]
        expected.append({"index": len(pairs), "status": "matched", "locator": self.loc,
                         "cells": dict(zip(FIELDS, RAW2, strict=True))})
        self.assert_result(self.batch(self.stage, pairs), 1, {"schema_version": 1, "results": expected})

    def test_extra_heading_and_forged_width_never_return_source_cells(self):
        unsafe = {**self.loc, "source_release": "2027Q2", "source_sha256": sha256(self.extra),
                  "source_record_number": "1"}
        path = self.locator("extra-header.json", unsafe)
        clean = self.locator("previously-valid.json", self.loc)
        for loc, src in ((path, self.extra), (clean, self.original)):
            run = self.single(loc, src, self.unattested)
            self.assert_result(run, 1, {"schema_version": 1, "status": "mismatch"})
        forged = shutil.copytree(self.unattested, self.root / "forged-width")
        manifest = forged / "official" / "provenance.json"
        doc = json.loads(manifest.read_bytes())
        entry, = [e for e in doc["files"] if e["release"] == "2027Q2"]
        self.assertEqual(entry["raw_field_count"], len(staging.COLUMNS)+1)
        entry["raw_field_count"] -= 1
        manifest.write_text(json.dumps(doc), encoding="utf-8")
        self.assert_result(self.single(path, self.extra, forged), 1,
                           {"schema_version": 1, "status": "mismatch"})

    def test_drifted_archive_projection_sanitizes_errors_in_both_processes(self):
        stage = shutil.copytree(self.stage, self.root / "drifted")
        archive = stage / "official" / OBSERVATIONS_FILE
        rows = [json.loads(line) for line in archive.read_bytes().splitlines()]
        changed = 0
        for record in rows:
            if record["source_sha256"] == self.loc["source_sha256"] and record["source_record_number"] == "2":
                record["publication_dates"]["award_published_date"] = PRIVATE
                changed += 1
        self.assertEqual(changed, 2)  # corrupt *both* alias projections, keeping their literal dates intact
        archive.write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf-8")
        path = self.locator("drift.json", self.loc)
        run = self.single(path, self.original, stage)
        self.assertEqual((run.returncode, run.stdout, json.loads(run.stderr)), (1, "", BAD))
        self.assert_result(self.batch(stage, [(path, self.original)]), 1,
                           {"schema_version": 1, "results": [{"index": 1, "status": "error", "locator": self.loc}]})


if __name__ == "__main__":
    unittest.main()
