"""Cross-day evidence must come from the actual refresh product, not from model rows."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_tender_closing_clock_audit as pub_fixture
import test_refresh_official as staging
from integration import build_integrated_data
from source_observations import DISAGREEMENTS_FILE, EXCLUSIONS_FILE, OBSERVATIONS_FILE, sha256
from tools.audit_tender_closing_clocks import report as clocks
from tools.audit_tender_closing_dates import report


def source(bid, closing):
    return staging.source_fields(bid, **{"Closing Date": closing})


def save(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


class TenderClosingDateAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Composition avoids collecting inherited importer tests. All files are synthetic.
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.fx = fx
        cls.base = fx.fixture_base()
        cls.first = fx.source(
            "first.csv", source("00101", "19/10/2026 09:00"),
            staging.award_fields("101", "300", "9000"), source("102", "19/10/2026 09:00"),
            source("103", ""),
        )
        cls.latest = fx.source(
            "second.csv", source("101", "20/10/2026 15:00"),
            source("102", "19/10/2026 15:00"), source("103", "19/10/2026"),
        )
        cls.one, _ = fx.stage(cls.base, cls.first, "first-stage")
        cls.two, _ = fx.stage(cls.one, cls.latest, "second-stage")

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.stage = self.tmp / "copy"
        shutil.copytree(self.two, self.stage)
        self.official = self.stage / "official"

    def test_real_refresh_cites_both_dates_and_canonical_case_without_model_membership(self):
        before = {p.relative_to(self.stage): sha256(p) for p in self.stage.rglob("*") if p.is_file()}
        result = report(self.stage)
        self.assertEqual((result["schema_version"], result["status"], result["coverage"]["comparable_tenders"]),
                         (1, "assessed", 2))  # 101 and 102. A missing cell for 103 cannot count.
        lead, = result["leads"]
        self.assertEqual((lead["case_id"], lead["bid_reference"], lead["status"]),
                         ("philgeps:tender:101", "101", "unresolved_closing_date_difference"))
        self.assertIs(lead["excluded_for_unresolved_closing_date"], True)
        self.assertEqual([x["normalized_value"] for x in lead["dates"]], ["2026-10-19", "2026-10-20"])
        rows = [[(a["source_release"], a["source_sha256"], a["source_record_number"], a["raw_value"])
                 for a in d["observations"]] for d in lead["dates"]]
        self.assertEqual(rows, [
            [("2026Q4", sha256(self.first), "1", "19/10/2026 09:00"),
             ("2026Q4", sha256(self.first), "2", "19/10/2026")],
            [("2026Q4", sha256(self.latest), "1", "20/10/2026 15:00")],
        ])
        # Absence from the scoring projection comes from the real importer, not a fixture flag.
        self.assertNotIn("101", set(build_integrated_data(self.stage).tenders.bid_reference))
        # Same-day time disagreement is a separate signal; it never creates a date lead.
        self.assertEqual([x["bid_reference"] for x in clocks(self.stage)["leads"]], ["102"])
        self.assertNotIn("withheld_award_links", json.dumps(result))
        self.assertEqual(before, {p.relative_to(self.stage): sha256(p)
                                  for p in self.stage.rglob("*") if p.is_file()})

    def test_exclusion_is_optional_case_specific_and_requires_exact_reason(self):
        file = self.official / EXCLUSIONS_FILE
        content = staging.json_file(file)
        entry, = [row for row in content["excluded_cases"] if row["case_id"] == "philgeps:tender:101"]
        entry["reasons"] = {"closing_date": "not_observed_in_extract"}
        save(file, content)
        self.assertIs(report(self.stage)["leads"][0]["excluded_for_unresolved_closing_date"], False)
        entry["reasons"] = {"closing_date": "unresolved_disagreement"}
        entry["official_reference"] = "102"
        save(file, content)
        with self.assertRaises(ValueError):
            report(self.stage)
        file.unlink()
        self.assertIs(report(self.stage)["leads"][0]["excluded_for_unresolved_closing_date"], False)

    def test_missing_sidecar_legacy_or_one_digest_are_not_assessed_zero(self):
        (self.official / DISAGREEMENTS_FILE).unlink()
        for path, reason in [(self.stage, "disagreement_sidecar_unavailable"),
                             (self.base, "observation_archive_unavailable"),
                             (self.one, "no_comparable_tenders")]:
            with self.subTest(reason=reason):
                result = report(path)
                self.assertEqual((result["status"], result["reason"], result["leads"]),
                                 ("unavailable", reason, []))
        self.assertIsNone(report(self.stage)["coverage"])
        self.assertEqual(report(self.one)["coverage"]["comparable_tenders"], 0)

    def test_source_sidecar_cannot_substitute_drop_or_forge_raw_citations(self):
        file = self.official / DISAGREEMENTS_FILE
        original = file.read_text(encoding="utf-8")
        for change in ("raw", "logical_row", "file_hash", "day", "omit_anchor", "repeat_anchor",
                       "omit_entire_disagreement"):
            with self.subTest(change=change):
                doc = json.loads(original)
                item, = [row for row in doc["disagreements"] if row["case_id"] == "philgeps:tender:101"
                         and row["field"] == "closing_date"]
                group = item["values"][0]
                row = group["observations"][0]
                if change == "raw":
                    row["raw_value"] = "19/10/2026 09:01"  # Even the same normalized day must bind.
                elif change == "logical_row":
                    row["source_record_number"] = "99"
                elif change == "file_hash":
                    row["source_sha256"] = "0" * 64
                elif change == "day":
                    group["normalized_value"] = "2026-10-18"
                elif change == "omit_anchor":
                    group["observations"].pop()
                elif change == "repeat_anchor":
                    group["observations"].append(dict(row))
                else:
                    doc["disagreements"].remove(item)
                save(file, doc)
                with self.assertRaises(ValueError):
                    report(self.stage)

    def test_different_clocks_on_same_day_only_are_assessed_without_date_lead(self):
        alternate = self.fx.source("same-day.csv", source("102", "19/10/2026 15:00"))
        # Same file hash is not used twice; the decoded date agrees between distinct files.
        stable, _ = self.fx.stage(self.one, alternate, "same-day-stage")
        result = report(stable)
        self.assertEqual((result["status"], result["coverage"]["comparable_tenders"], result["leads"]),
                         ("assessed", 1, []))
        self.assertEqual([x["bid_reference"] for x in clocks(stable)["leads"]], ["102"])

    def test_within_file_disagreement_and_relabelled_identical_bytes_do_not_suffice(self):
        ambiguous = self.fx.source("ambiguous.csv", source("101", "19/10/2026"),
                                   source("101", "20/10/2026"), source("102", "19/10/2026"))
        first, _ = self.fx.stage(self.base, ambiguous, "intra-file")
        repeated, _ = self.fx.stage(first, ambiguous, "aliased", "2027Q1")
        for path in (first, repeated):
            with self.subTest(path=path.name):
                result = report(path)
                self.assertEqual(result["leads"], [])
                self.assertEqual(result["status"], "unavailable")
                self.assertEqual(result["coverage"]["comparable_tenders"], 0)

    def test_legacy_projection_does_not_create_an_independent_date(self):
        # 100 already has a 19th as a legacy projection. Only one authoritative source records the 20th.
        alternate = self.fx.source("legacy-diff.csv", source("100", "20/10/2026"), source("102", "19/10/2026"))
        stage, _ = self.fx.stage(self.base, alternate, "legacy-diff")
        self.assertTrue(any(e["case_id"] == "philgeps:tender:100" and e["field"] == "closing_date"
                            for e in staging.json_file(stage / "official" / DISAGREEMENTS_FILE)["disagreements"]))
        self.assertEqual((report(stage)["status"], report(stage)["leads"]), ("unavailable", []))

    def test_direct_publication_options_independent_same_scores_and_export_bytes(self):
        clock_key, date_key = "tender_closing_clock_audit", "tender_closing_date_audit"
        archive = self.official / OBSERVATIONS_FILE
        self.assertTrue(archive.is_file())
        day, clock = report(self.stage), clocks(self.stage)
        def baseline(analysis, root):
            return {"tender": {"records": [{"bid_reference": "902", "anomaly_score": 0.7}]},
                    "model_inputs": bundle.model_inputs(root, publisher.ROOT)}
        def run(out, flags):
            with patch.object(sys, "argv", ["publish_dashboard.py", "--data", str(self.stage),
                                            "--output", str(out), *flags]), \
                    redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                publisher.main()
        with patch.object(publisher, "analyze", side_effect=lambda _: pub_fixture.analysis_fixture()), \
                patch.object(publisher, "dashboard_data", side_effect=baseline):
            ref_csv = None
            ids = set()
            for n, (flags, additions) in enumerate([
                ([], {}), (["--include-tender-clock-audit"], {clock_key: clock}),
                (["--include-tender-closing-date-audit"], {date_key: day}),
                (["--include-tender-clock-audit", "--include-tender-closing-date-audit"],
                 {clock_key: clock, date_key: day}),
            ]):
                with self.subTest(flags=flags):
                    out = self.tmp / f"out{n}"
                    run(out, flags)
                    data = pub_fixture.payload(out / "Bantay_Kontrata_Dashboard.html")
                    identity = data.pop("snapshot_id")
                    self.assertEqual(identity, pub_fixture.snapshot(data))
                    ids.add(identity)
                    self.assertEqual(data, {**baseline(None, self.stage), **additions})
                    current = {p.name: p.read_bytes() for p in out.glob("*.csv")}
                    self.assertEqual(len(current), 5)
                    if ref_csv is None:
                        ref_csv = current
                    else:
                        self.assertEqual(current, ref_csv)
            self.assertEqual(len(ids), 4)
            # Corrupt a cited anchor after successful builds. Preserve pre-existing output untouched.
            file = self.official / DISAGREEMENTS_FILE
            content = staging.json_file(file)
            delta = next(x for x in content["disagreements"] if x["field"] == "closing_date")
            delta["values"][0]["observations"][0]["raw_value"] = "20/10/2026 23:59"
            save(file, content)
            prior = self.tmp / "out3"
            prior_bytes = {p.name: p.read_bytes() for p in prior.iterdir()}
            with self.assertRaises(ValueError):
                run(prior, ["--include-tender-closing-date-audit"])
            self.assertEqual(prior_bytes, {p.name: p.read_bytes() for p in prior.iterdir()})


if __name__ == "__main__":
    unittest.main()
