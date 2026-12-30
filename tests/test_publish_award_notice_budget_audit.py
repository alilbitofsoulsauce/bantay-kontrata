"""Publish a same-row monetary lead without turning missing award totals into evidence."""
import csv
import itertools
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_award_contract_period_audit as period
import test_publish_source_amount_syntax_audit as money
import test_publish_tender_notice_order_audit as notice
import test_publish_award_tender_chronology_audit as chronology
import test_publish_tender_closing_clock_audit as pub
import test_refresh_official as staging
from integration import build_integrated_data
from refresh_official import AWARD_FILE
from source_observations import OBSERVATIONS_FILE, sha256
from tools.audit_award_notice_budget import report as budget


FLAG = "--include-award-notice-budget-audit"
KEY = "award_notice_budget_audit"
RAW_AMOUNT = " \u20b1\t1,200.01 "
RAW_BUDGET = "001200.0"
ABC = "Approved Budget of the Contract"


class AwardNoticeBudgetPublicationTests(unittest.TestCase):
    run_cli = staticmethod(period.AwardPeriodPublicationTests.run_cli)
    dataset = staticmethod(period.AwardPeriodPublicationTests.dataset)

    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        base = fx.fixture_base()

        def intake(name, raw):
            return fx.source(name,
                staging.source_fields("999", **{"Procuring Entity (PE)": "OTHER BUYER",
                                                "Notice Title": "Unrelated\nsynthetic title"}),
                {**staging.award_fields("00901", "00501", raw), ABC: RAW_BUDGET, "Award Date": "",
                 "Item Budget": "99999"},
                {**staging.award_fields("901", "BROKEN", "5"), ABC: "1,200.00"},
                staging.source_fields("00501", **{"Published Date": "20/10/2026 15:00",
                                                  "Closing Date": "20/10/2026 09:00"}),
                {**staging.award_fields("302", "00601", "1,25.00"), "Award Date": "17/10/2026",
                 "Contract Effectivity Date": "20/10/2026", "Contract End Date": "19/10/2026"},
                staging.source_fields("303", **{"Closing Date": "19/10/2026 09:00"}),
                staging.source_fields("304", **{"Closing Date": "19/10/2026"}))

        cls.legacy = base
        cls.first = intake("first.csv", RAW_AMOUNT)
        other = intake("revision.csv", "1200.01")  # same finding/count; different token + digest
        second = fx.source("second.csv",
            {**staging.award_fields("302", "00601", "125.00"), "Award Date": "",
             "Contract Effectivity Date": "20/10/2026", "Contract End Date": "19/10/2026"},
            staging.source_fields("303", **{"Closing Date": "19/10/2026 15:00"}),
            staging.source_fields("304", **{"Closing Date": "20/10/2026"}))
        a, _ = fx.stage(base, cls.first, "edition-a")
        b, _ = fx.stage(base, other, "edition-b")
        cls.original, _ = fx.stage(a, second, "original")
        cls.revised, _ = fx.stage(b, second, "revised")

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.stage = self.tmp / "staged"
        shutil.copytree(self.original, self.stage)
        # Only fit and expensive model assembly are replaced. Reports, copy, packaging,
        # rankings export, snapshot identity and release verification run normally.
        self.fit = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: pub.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    def test_all_128_flag_sets_exact_payload_and_ranked_artifact_parity(self):
        result = budget(self.stage)
        self.assertEqual((result["schema_version"], result["status"]), (1, "assessed"))
        lead, = result["leads"]
        self.assertEqual((lead["case_id"], lead["award_reference"], lead["tender_case_id"],
                          lead["bid_reference"], lead["status"], lead["contract_amount_centavos"],
                          lead["approved_budget_centavos"], lead["difference_centavos"]),
                         ("philgeps:award:501", "501", "philgeps:tender:901", "901",
                          "recorded_award_above_notice_budget", "120001", "120000", "1"))
        obs, = lead["observations"]
        self.assertEqual((obs["source_release"], obs["source_sha256"], obs["source_record_number"],
                          obs["raw_award_reference"], obs["raw_bid_reference"],
                          obs["raw_contract_amount"], obs["raw_approved_budget"]),
                         ("2026Q4", sha256(self.first), "2", "00501", "00901", RAW_AMOUNT, RAW_BUDGET))
        tender = build_integrated_data(self.stage).tenders.set_index("bid_reference").loc["901"]
        self.assertEqual(tender.award_aggregate_status, "incomplete_due_to_unresolved_awards")
        self.assertTrue(pd.isna(tender.observed_official_award_total_php))
        self.assertTrue(pd.isna(tender.observed_award_total_to_abc))
        with (self.stage / "official" / AWARD_FILE).open(encoding="utf-8", newline="") as f:
            self.assertNotIn("501", {r["award_reference"] for r in csv.DictReader(f)})
        flags = [(FLAG, KEY, result),
                 (chronology.FLAG, chronology.KEY, chronology.chronology(self.stage)),
                 (money.FLAG, money.KEY, money.amounts(self.stage)),
                 (period.FLAG, period.KEY, period.periods(self.stage)),
                 ("--include-tender-clock-audit", "tender_closing_clock_audit", period.clocks(self.stage)),
                 ("--include-tender-closing-date-audit", "tender_closing_date_audit", period.dates(self.stage)),
                 (notice.FLAG, notice.KEY, notice.notice_order(self.stage))]
        # The identically numbered tender has its own chronology lead but is NOT award 501's bid.
        self.assertEqual(flags[-1][2]["leads"][0]["case_id"], "philgeps:tender:501")
        base, snapshots, plain = self.dataset(None, self.stage), set(), None
        # Reuse the output path to catch stale flags and avoid keeping 128 scratch dashboards.
        for n, enabled in enumerate(itertools.product((False, True), repeat=len(flags))):
            chosen = [entry for entry, on in zip(flags, enabled) if on]
            with self.subTest(enabled=[f for f, _, _ in chosen]):
                out = self.tmp / "out"
                self.run_cli("--data", self.stage, "--output", out, *(f for f, _, _ in chosen))
                data = pub.payload(out / period.HTML)
                snap = data.pop("snapshot_id")
                self.assertEqual(data, {**base, **{key: obj for _, key, obj in chosen}})
                self.assertEqual(pub.snapshot(data), snap)
                snapshots.add(snap)
                ranked = {p.name: p.read_bytes() for p in out.glob("*.csv")}
                self.assertEqual(len(ranked), 5)
                metrics = json.loads((out / "validation.json").read_text(encoding="utf-8"))
                self.assertEqual(metrics.pop("snapshot_id"), snap)
                if n == 0:
                    plain = ranked, metrics
                else:
                    self.assertEqual((ranked, metrics), plain)
        self.assertEqual(len(snapshots), 128)

    def test_valid_legacy_without_archive_is_unavailable_not_assessed_zero(self):
        # No archive: it is still meaningful to include the explicit unavailable report.
        out = self.tmp / "legacy-output"
        self.run_cli(FLAG, "--data", self.legacy, "--output", out)
        result = pub.payload(out / period.HTML)[KEY]
        self.assertEqual(result, budget(self.legacy))
        self.assertEqual((result["status"], result["coverage"], result["leads"]),
                         ("unavailable", None, []))

    def test_original_mutation_after_copy_does_not_change_render_or_fit(self):
        expected, alternate = budget(self.original), budget(self.revised)
        self.assertEqual(expected["coverage"], alternate["coverage"])
        self.assertEqual([r["case_id"] for r in expected["leads"]], [r["case_id"] for r in alternate["leads"]])
        self.assertNotEqual(expected, alternate)
        for sealed in (False, True):
            with self.subTest(sealed=sealed):
                shutil.copytree(self.original, self.stage, dirs_exist_ok=True)
                dest = self.tmp / ("editions-root" if sealed else "out")
                if sealed:
                    old_id, old = publisher.publish_release(self.stage, dest)

                def copy_then_change_original(src, dst):
                    bundle.copy_release_data(src, dst)
                    shutil.copytree(self.revised, src, dirs_exist_ok=True)

                def verify_fit_copy(root):
                    self.assertNotEqual(Path(root).resolve(), self.stage.resolve())
                    self.assertEqual(budget(root), expected)
                    return pub.analysis_fixture()

                with patch.object(publisher, "copy_release_data", side_effect=copy_then_change_original), \
                        patch.object(publisher, "analyze", side_effect=verify_fit_copy) as fit:
                    self.run_cli(FLAG, "--data", self.stage, "--release-root" if sealed else "--output", dest)
                fit.assert_called_once()
                self.assertEqual(budget(self.stage), alternate)
                if sealed:
                    new, = [p for p in (dest / "editions").iterdir() if p.name != old_id]
                    self.assertEqual(budget(new / "data"), expected)
                    self.assertEqual(bundle.verify_release(new, new.name)["model_input_id"],
                                     bundle.verify_release(old, old_id)["model_input_id"])
                    self.assertEqual((new / bundle.CASE_INDEX_NAME).read_bytes(), (old / bundle.CASE_INDEX_NAME).read_bytes())
                    self.assertFalse((dest / "active.json").exists())
                    html = new / bundle.DASHBOARD_PATH
                else:
                    html = dest / period.HTML
                self.assertEqual(pub.payload(html)[KEY], expected)

    def test_divergent_or_malformed_sources_do_not_fit_or_replace_existing_outputs(self):
        root, out = self.tmp / "releases", self.tmp / "out"
        old_id, old = publisher.publish_release(self.stage, root, activate=True)
        pointer = (root / "active.json").read_bytes()
        out.mkdir()
        (out / period.HTML).write_bytes(b"known previous dashboard")
        for bad in ("different source, same lead count", "malformed archive"):
            if bad == "malformed archive":
                (self.stage / "official" / OBSERVATIONS_FILE).write_text("{invalid\n", encoding="utf-8")
                copy_data = bundle.copy_release_data
            else:
                copy_data = lambda src, dst: bundle.copy_release_data(self.revised, dst)
            for dest in (("--release-root", root, "--activate"), ("--output", out)):
                with self.subTest(bad=bad, dest=dest), patch.object(publisher, "copy_release_data", side_effect=copy_data):
                    self.fit.reset_mock()
                    with self.assertRaises(ValueError):
                        self.run_cli(FLAG, "--data", self.stage, *dest)
                    self.fit.assert_not_called()
                    self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()},
                                     {period.HTML: b"known previous dashboard"})
                    self.assertEqual((root / "active.json").read_bytes(), pointer)
                    self.assertEqual(list((root / "editions").iterdir()), [old])
                    bundle.verify_release(old, old_id)

    def test_scope_requires_explicit_data_and_one_destination_never_activate_existing(self):
        out, root = self.tmp / "out", self.tmp / "releases"
        for args in (("--output", out), ("--release-root", root), ("--data", self.stage),
                     ("--data", self.stage, "--output", out, "--release-root", root),
                     ("--data", self.stage, "--release-root", root, "--activate-existing", "a" * 64),
                     ("--data", self.stage, "--output", out, "external-report.json")):
            with self.subTest(args=args), patch.object(publisher, "activate_release") as activate:
                with self.assertRaises(SystemExit) as err:
                    self.run_cli(FLAG, *args)
                self.assertEqual(err.exception.code, 2)
                activate.assert_not_called()
        self.fit.assert_not_called()
        self.assertFalse(out.exists())
        self.assertFalse(root.exists())
