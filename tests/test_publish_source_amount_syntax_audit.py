"""Private monetary-source audit publication through the actual CLI on synthetic staged CSVs."""
import csv
import itertools
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_award_contract_period_audit as prior
import test_publish_tender_closing_clock_audit as pub
import test_refresh_official as staging
from refresh_official import AWARD_FILE, TENDER_FILE
from source_observations import OBSERVATIONS_FILE, sha256
from tools.audit_source_amount_syntax import report as amounts


FLAG = "--include-source-amount-syntax-audit"
KEY = "source_amount_syntax_audit"


class AmountSyntaxPublicationTests(unittest.TestCase):
    run_cli = staticmethod(prior.AwardPeriodPublicationTests.run_cli)
    dataset = staticmethod(prior.AwardPeriodPublicationTests.dataset)

    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        base = fx.fixture_base()

        def intake(name, contract, abc, close, other_clock):
            other = staging.source_fields("308", **{"Procuring Entity (PE)": "OTHER BUYER",
                                                    "Notice Title": "two\nlines"})
            award = staging.award_fields("301", "00501", contract)
            award.update({"Award Date": "", "Contract Effectivity Date": "20/10/2026",
                          "Contract End Date": "19/10/2026"})
            tender = staging.source_fields("00501", **{"Approved Budget of the Contract": abc,
                                                      "Closing Date": close})
            return fx.source(name, other, award, tender,
                             staging.source_fields("303", **{"Closing Date": other_clock}))

        cls.first = intake("original.csv", " 1,25.00 ", "4\u20b150.75", "19/10/2026", "19/10/2026 09:00")
        alt = intake("replacement.csv", "125.0", "450.75", "19/10/2026", "19/10/2026 09:00")
        cls.second = intake("later.csv", "125.00", "450.75", "20/10/2026", "19/10/2026 15:00")
        a, _ = fx.stage(base, cls.first, "original-a")
        b, _ = fx.stage(base, alt, "revised-a")
        cls.original, _ = fx.stage(a, cls.second, "original-b")
        cls.revised, _ = fx.stage(b, cls.second, "revised-b")

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.stage = self.tmp / "source"
        shutil.copytree(self.original, self.stage)
        # Real source reports, copy, package, ranked CSVs, validation, sealing, and activation guards.
        # Only scoring and expensive dashboard assembly use tiny synthetic substitutes.
        self.analyze = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: pub.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    def test_sixteen_independent_flag_sets_no_score_or_metric_changes(self):
        report = amounts(self.stage)
        self.assertEqual((report["schema_version"], report["status"]), (1, "assessed"))
        # Neither indexed case survives the normalized scoring projections. Their numeric
        # IDs match, but they refer to distinct rows, roles and amounts.
        for filename, id_field in ((AWARD_FILE, "award_reference"), (TENDER_FILE, "bid_reference")):
            with (self.stage / "official" / filename).open(encoding="utf-8", newline="") as f:
                self.assertNotIn("501", {r[id_field] for r in csv.DictReader(f)})
        expected = {"philgeps:award:501": ("contract_amount_php", "125.00", "2", " 1,25.00 ", "125.00"),
                    "philgeps:tender:501": ("approved_budget_php", "450.75", "3", "4\u20b150.75", "450.75")}
        self.assertCountEqual([lead["case_id"] for lead in report["leads"]], expected)
        first, second = sha256(self.first), sha256(self.second)
        for lead in report["leads"]:
            field, normalized, line, raw, ordinary = expected[lead["case_id"]]
            self.assertEqual((lead["field"], lead["normalized_value"], lead["status"]),
                             (field, normalized, "apparent_normalization_agreement"))
            self.assertCountEqual([(o["source_release"], o["source_sha256"], o["source_record_number"],
                                    o["raw_value"], o["syntax"]) for o in lead["observations"]],
                                  [("2026Q4", first, line, raw, "ambiguous_punctuation"),
                                   ("2026Q4", second, line, ordinary, "ordinary")])

        opts = [(FLAG, KEY, report), (prior.FLAG, prior.KEY, prior.periods(self.stage)),
                ("--include-tender-clock-audit", "tender_closing_clock_audit", prior.clocks(self.stage)),
                ("--include-tender-closing-date-audit", "tender_closing_date_audit", prior.dates(self.stage))]
        baseline, ids = self.dataset(None, self.stage), set()
        for n, enabled in enumerate(itertools.product((False, True), repeat=4)):
            selected = [item for item, on in zip(opts, enabled) if on]
            with self.subTest(enabled=enabled):
                out = self.tmp / f"out-{n}"
                self.run_cli("--data", self.stage, "--output", out, *(f for f, _, _ in selected))
                data = pub.payload(out / prior.HTML)
                snap = data.pop("snapshot_id")
                self.assertEqual(snap, pub.snapshot(data))
                self.assertEqual(data, {**baseline, **{k: v for _, k, v in selected}})
                ids.add(snap)
                ranked = {p.name: p.read_bytes() for p in out.glob("*.csv")}
                self.assertEqual(len(ranked), 5)
                metrics = json.loads((out / "validation.json").read_text(encoding="utf-8"))
                self.assertEqual(metrics.pop("snapshot_id"), snap)
                if n == 0:
                    plain = ranked, metrics
                else:
                    self.assertEqual((ranked, metrics), plain)
        self.assertEqual(len(ids), 16)

    def test_direct_and_sealed_reports_follow_private_fit_copy_not_changed_original(self):
        expected = amounts(self.original)
        for sealed in (False, True):
            with self.subTest(sealed=sealed):
                shutil.copytree(self.original, self.stage, dirs_exist_ok=True)
                dest = self.tmp / ("releases" if sealed else "direct")
                if sealed:
                    old_id, old = publisher.publish_release(self.stage, dest)
                    self.assertFalse((dest / "active.json").exists())

                def copy_then_change(src, dst):
                    bundle.copy_release_data(src, dst)
                    shutil.copytree(self.revised, src, dirs_exist_ok=True)

                def analyze_copy(staged):
                    self.assertNotEqual(Path(staged).resolve(), self.stage.resolve())
                    self.assertEqual(amounts(staged), expected)
                    return pub.analysis_fixture()

                with patch.object(publisher, "copy_release_data", side_effect=copy_then_change), \
                        patch.object(publisher, "analyze", side_effect=analyze_copy) as fit:
                    self.run_cli(FLAG, "--data", self.stage, "--release-root" if sealed else "--output", dest)
                fit.assert_called_once()
                self.assertEqual(amounts(self.stage)["leads"], [])
                if sealed:
                    new, = [p for p in (dest / "editions").iterdir() if p.name != old_id]
                    self.assertEqual(amounts(new / "data"), expected)
                    self.assertEqual(bundle.verify_release(new, new.name)["model_input_id"],
                                     bundle.verify_release(old, old_id)["model_input_id"])
                    self.assertEqual((new / bundle.CASE_INDEX_NAME).read_bytes(), (old / bundle.CASE_INDEX_NAME).read_bytes())
                    self.assertFalse((dest / "active.json").exists())
                    html = new / bundle.DASHBOARD_PATH
                else:
                    html = dest / prior.HTML
                self.assertEqual(pub.payload(html)[KEY], expected)

    def test_bad_or_changed_source_preflight_preserves_private_outputs_and_active_pointer(self):
        root, out = self.tmp / "releases", self.tmp / "out"
        old_id, old = publisher.publish_release(self.stage, root, activate=True)
        pointer = (root / "active.json").read_bytes()
        out.mkdir()
        (out / prior.HTML).write_bytes(b"previous dashboard")
        for bad in ("divergent copy", "malformed"):
            if bad == "malformed":
                (self.stage / "official" / OBSERVATIONS_FILE).write_text("{invalid\n", encoding="utf-8")
            copy = bundle.copy_release_data if bad == "malformed" else lambda src, dst: bundle.copy_release_data(self.revised, dst)
            for dest in (("--release-root", root, "--activate"), ("--output", out)):
                with self.subTest(bad=bad, dest=dest), patch.object(publisher, "copy_release_data", side_effect=copy):
                    self.analyze.reset_mock()
                    with self.assertRaises(ValueError):
                        self.run_cli(FLAG, "--data", self.stage, *dest)
                    self.analyze.assert_not_called()
                    self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, {prior.HTML: b"previous dashboard"})
                    self.assertEqual((root / "active.json").read_bytes(), pointer)
                    self.assertEqual(list((root / "editions").iterdir()), [old])
                    bundle.verify_release(old, old_id)

    def test_refuses_unscoped_destination_or_external_report(self):
        root, out = self.tmp / "releases", self.tmp / "out"
        for args in (("--output", out), ("--data", self.stage), ("--data", self.stage, "--release-root", root,
                     "--output", out), ("--data", self.stage, "--release-root", root, "--activate-existing",
                     "a" * 64), ("--data", self.stage, "--output", out, "external-report.json")):
            with self.subTest(args=args), patch.object(publisher, "activate_release") as activate, \
                    self.assertRaises(SystemExit) as err:
                self.run_cli(FLAG, *args)
            self.assertEqual(err.exception.code, 2)
            activate.assert_not_called()
        self.analyze.assert_not_called()
        self.assertFalse(out.exists())
        self.assertFalse(root.exists())
