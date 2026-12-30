"""Opt-in award-period publication must not broaden the scoring or source-evidence scope."""
from contextlib import redirect_stderr, redirect_stdout
import csv
from io import StringIO
import itertools
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_tender_closing_clock_audit as pub
import test_refresh_official as staging
from refresh_official import AWARD_FILE
from source_observations import OBSERVATIONS_FILE, sha256
from tools.audit_award_contract_periods import report as periods
from tools.audit_tender_closing_clocks import report as clocks
from tools.audit_tender_closing_dates import report as dates


FLAG = "--include-award-contract-period-audit"
KEY = "award_contract_period_audit"
HTML = "Bantay_Kontrata_Dashboard.html"


class AwardPeriodPublicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        base = fx.fixture_base()

        def intake(filename, end):
            other = staging.source_fields("305", **{"Procuring Entity (PE)": "OTHER BUYER",
                                                    "Notice Title": "two\nlines"})
            award = staging.award_fields("301", "00501", "10000")
            award.update({"Award Date": "", "Contract Effectivity Date": "20/10/2026 09:05",
                          "Contract End Date": end})
            return fx.source(filename, other, award,
                             staging.source_fields("302", **{"Closing Date": "19/10/2026 09:00"}),
                             staging.source_fields("303", **{"Closing Date": "19/10/2026 09:00"}))

        cls.first = intake("original.csv", " 19/10/2026 ")
        revised = intake("replacement.csv", "21/10/2026")
        second = fx.source("other.csv",
                           staging.source_fields("302", **{"Closing Date": "19/10/2026 15:00"}),
                           staging.source_fields("303", **{"Closing Date": "20/10/2026 15:00"}))
        a, _ = fx.stage(base, cls.first, "original")
        b, _ = fx.stage(base, revised, "replacement")
        cls.original, _ = fx.stage(a, second, "source")
        cls.revised, _ = fx.stage(b, second, "new-source")

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.stage = self.tmp / "stage"
        shutil.copytree(self.original, self.stage)
        # Exercise actual CLI, report readers, snapshot identity, ranked CSV, sealing and pointer paths.
        # Only fitting and expensive model assembly are replaced with tiny fictional results.
        self.analyze = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: pub.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    @staticmethod
    def dataset(_, root):
        return {"award": {"records": [{"record_id": "A-1", "anomaly_score": 0.85}]},
                "tender": {"records": [{"bid_reference": "902", "anomaly_score": 0.7}]},
                "model_inputs": bundle.model_inputs(root, publisher.ROOT)}

    @staticmethod
    def run_cli(*args):
        with patch.object(sys, "argv", ["publish_dashboard.py", *map(str, args)]), \
                redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            publisher.main()

    def test_eight_flag_combinations_exact_report_and_unchanged_ranked_outputs(self):
        period = periods(self.stage)
        lead, = period["leads"]
        self.assertEqual((lead["case_id"], lead["effectivity_date"], lead["end_date"]),
                         ("philgeps:award:501", "2026-10-20", "2026-10-19"))
        row, = lead["observations"]
        self.assertEqual((row["source_sha256"], row["source_record_number"],
                          row["raw_effectivity_date"], row["raw_end_date"]),
                         (sha256(self.first), "2", "20/10/2026 09:05", " 19/10/2026 "))
        with (self.stage / "official" / AWARD_FILE).open(encoding="utf-8", newline="") as f:
            self.assertNotIn("501", {a["award_reference"] for a in csv.DictReader(f)})
        opts = [(FLAG, KEY, period), ("--include-tender-clock-audit", "tender_closing_clock_audit", clocks(self.stage)),
                ("--include-tender-closing-date-audit", "tender_closing_date_audit", dates(self.stage))]
        baseline = self.dataset(None, self.stage)
        ids, plain_csv, plain_metrics = set(), None, None
        for n, enabled in enumerate(itertools.product((False, True), repeat=3)):
            selected = [item for item, on in zip(opts, enabled) if on]
            with self.subTest(enabled=enabled):
                out = self.tmp / f"out{n}"
                self.run_cli("--data", self.stage, "--output", out, *(flag for flag, _, _ in selected))
                payload = pub.payload(out / HTML)
                snap = payload.pop("snapshot_id")
                self.assertEqual(snap, pub.snapshot(payload))
                self.assertEqual(payload, {**baseline, **{key: obj for _, key, obj in selected}})
                ids.add(snap)
                current = {p.name: p.read_bytes() for p in out.glob("*.csv")}
                self.assertEqual(len(current), 5)
                metrics = json.loads((out / "validation.json").read_text(encoding="utf-8"))
                self.assertEqual(metrics.pop("snapshot_id"), snap)
                if n == 0:
                    plain_csv, plain_metrics = current, metrics
                else:
                    self.assertEqual((current, metrics), (plain_csv, plain_metrics))
        self.assertEqual(len(ids), 8)

    def test_sealed_edition_uses_same_stage_for_report_and_analysis_and_never_autoactivates(self):
        root = self.tmp / "releases"
        old_id, old = publisher.publish_release(self.stage, root)
        expected = periods(self.stage)

        def copy_then_replace_original(src, dst):
            bundle.copy_release_data(src, dst)
            shutil.copytree(self.revised, src, dirs_exist_ok=True)

        checked = []
        def analyze_checked(staged):
            self.assertNotEqual(Path(staged), self.stage)
            self.assertEqual(periods(staged), expected)
            checked.append(staged)
            return pub.analysis_fixture()

        self.analyze.side_effect = analyze_checked
        with patch.object(publisher, "copy_release_data", side_effect=copy_then_replace_original):
            self.run_cli(FLAG, "--data", self.stage, "--release-root", root)
        self.assertEqual(len(checked), 1)
        sealed, = [p for p in (root / "editions").iterdir() if p.name != old_id]
        self.assertEqual(bundle.verify_release(sealed, sealed.name)["model_input_id"],
                         bundle.verify_release(old, old.name)["model_input_id"])
        self.assertEqual(pub.payload(sealed / bundle.DASHBOARD_PATH)[KEY], expected)
        self.assertEqual(periods(sealed / "data"), expected)
        self.assertEqual(periods(self.stage)["leads"], [])
        self.assertFalse((root / "active.json").exists())
        self.assertEqual((old / bundle.CASE_INDEX_NAME).read_bytes(), (sealed / bundle.CASE_INDEX_NAME).read_bytes())

    def test_malformed_or_divergent_source_rejected_before_fit_output_or_activation(self):
        root, out = self.tmp / "releases", self.tmp / "out"
        old_id, _ = publisher.publish_release(self.stage, root, activate=True)
        pointer = (root / "active.json").read_bytes()
        out.mkdir()
        (out / HTML).write_bytes(b"previous dashboard")

        def different_copy(src, dst):
            bundle.copy_release_data(self.revised, dst)

        for bad in ("divergent-copy", "malformed"):
            if bad == "malformed":
                (self.stage / "official" / OBSERVATIONS_FILE).write_text("{bad\n", encoding="utf-8")
            copy = different_copy if bad == "divergent-copy" else bundle.copy_release_data
            for dest in (("--release-root", root, "--activate"), ("--output", out)):
                with self.subTest(bad=bad, dest=dest), patch.object(publisher, "copy_release_data", side_effect=copy):
                    self.analyze.reset_mock()
                    with self.assertRaises(ValueError):
                        self.run_cli(FLAG, "--data", self.stage, *dest)
                    self.analyze.assert_not_called()
                    self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, {HTML: b"previous dashboard"})
                    self.assertEqual((root / "active.json").read_bytes(), pointer)
                    self.assertEqual([p.name for p in (root / "editions").iterdir()], [old_id])

    def test_requires_exactly_one_explicit_destination_and_no_foreign_report_input(self):
        root, out = self.tmp / "releases", self.tmp / "out"
        for args in [("--output", out), ("--data", self.stage), ("--data", self.stage, "--output", out,
                    "--release-root", root), ("--data", self.stage, "--release-root", root, "--activate-existing",
                    "a" * 64), ("--data", self.stage, "--output", out, "external-report.json")]:
            with self.subTest(args=args), patch.object(publisher, "activate_release") as activate, \
                    self.assertRaises(SystemExit) as err:
                self.run_cli(FLAG, *args)
            self.assertEqual(err.exception.code, 2)
            activate.assert_not_called()
        self.analyze.assert_not_called()
        self.assertFalse(out.exists())
        self.assertFalse(root.exists())
