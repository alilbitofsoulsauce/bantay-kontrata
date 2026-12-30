"""Staged award-to-bid conflicts are opt-in citations, not scored links."""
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
import test_publish_award_contract_period_audit as period
import test_publish_award_notice_budget_audit as budget
import test_publish_award_tender_chronology_audit as chronology
import test_publish_source_amount_syntax_audit as money
import test_publish_tender_closing_clock_audit as pub
import test_publish_tender_notice_order_audit as notice
import test_refresh_official as staging
from refresh_official import AWARD_FILE
from source_observations import EXCLUSIONS_FILE, OBSERVATIONS_FILE, sha256
from tools.audit_award_bid_references import report


FLAG = "--include-award-bid-reference-audit"
KEY = "award_bid_reference_audit"
FLAGS = (
    (FLAG, KEY, "bid_reference", report),
    ("--include-tender-clock-audit", "tender_closing_clock_audit", "clocks", period.clocks),
    ("--include-tender-closing-date-audit", "tender_closing_date_audit", "dates", period.dates),
    (period.FLAG, period.KEY, "periods", period.periods),
    (money.FLAG, money.KEY, "amounts", money.amounts),
    (notice.FLAG, notice.KEY, "notice_order", notice.notice_order),
    (chronology.FLAG, chronology.KEY, "award_chronology", chronology.chronology),
    (budget.FLAG, budget.KEY, "award_budget", budget.budget),
)


class AwardBidReferencePublicationTests(unittest.TestCase):
    run_cli = staticmethod(period.AwardPeriodPublicationTests.run_cli)
    dataset = staticmethod(period.AwardPeriodPublicationTests.dataset)

    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.legacy = fx.fixture_base()

        def row(award, bid, **extra):
            return {**staging.award_fields(bid, award, "150"), **extra}

        def intake(name, bid):
            return fx.source(name,
                row("88", "8", **{"Procuring Entity (PE)": "OTHER", "Notice Title": "two\nlines"}),
                row("0009", bid), row("503", "9", **{"Award Date": ""}),
                row("504", "0010"), row("506", "30"), row("506", "31"),
                row("507", "50"))

        cls.first = intake("first.csv", "00020")
        revised = intake("revised.csv", "000020")  # same lead IDs, different exact citation
        cls.second = fx.source("second.csv", row("9", "100"), row("0503", "020", **{"Award Date": ""}),
                               row("504", "10"), row("506", "32"), row("507", "51"), row("507", "BAD"))
        a, _ = fx.stage(cls.legacy, cls.first, "a")
        b, _ = fx.stage(cls.legacy, revised, "b")
        cls.original, _ = fx.stage(a, cls.second, "original")
        cls.revised, _ = fx.stage(b, cls.second, "revised")

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.stage = self.tmp / "stage"
        shutil.copytree(self.original, self.stage)
        self.fit = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: pub.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    def test_each_switch_combination_dispatches_the_exact_set(self):
        # Check 256 CLI combinations cheaply; exercise artifact I/O separately below.
        out = self.tmp / "out"
        example = pub.analysis_fixture()
        with patch.object(publisher, "_load_dashboard_shell", return_value=("", "")), \
             patch.object(publisher, "_publish", return_value=out / period.HTML) as plain, \
             patch.object(publisher, "_publish_audited_dashboard", return_value=(example, out / period.HTML)) as audited:
            for enabled in itertools.product((False, True), repeat=len(FLAGS)):
                with self.subTest(enabled=enabled):
                    plain.reset_mock()
                    audited.reset_mock()
                    self.run_cli("--data", self.stage, "--output", out,
                                 *(flag[0] for flag, on in zip(FLAGS, enabled) if on))
                    if not any(enabled):
                        audited.assert_not_called()
                        plain.assert_called_once()
                    else:
                        plain.assert_not_called()
                        audited.assert_called_once_with(self.stage, out, ("", ""),
                            **{flag[2]: on for flag, on in zip(FLAGS, enabled)})

    def test_private_payload_exact_anchors_and_unchanged_ranked_outputs(self):
        reports = {key: reader(self.stage) for _, key, _, reader in FLAGS}
        expected = reports[KEY]
        self.assertEqual((expected["schema_version"], expected["status"]), (1, "assessed"))
        self.assertEqual([(r["case_id"], r["withholding_receipt"]) for r in expected["leads"]],
                         [("philgeps:award:9", "matched"), ("philgeps:award:503", "not_verified")])
        with (self.stage / "official" / AWARD_FILE).open(encoding="utf-8-sig", newline="") as src:
            awards = {r["award_reference"]: r["bid_reference"] for r in csv.DictReader(src)}
        self.assertEqual(awards["9"], "")
        self.assertNotIn("503", awards)
        for lead, award, refs in zip(expected["leads"], ("9", "503"), (
                (("20", self.first, "2", "0009", "00020"), ("100", self.second, "1", "9", "100")),
                (("9", self.first, "3", "503", "9"), ("20", self.second, "2", "0503", "020")))):
            self.assertEqual(lead["award_reference"], award)
            self.assertEqual(lead["status"], "conflicting_recorded_bid_references")
            self.assertEqual(len(lead["candidates"]), len(refs))
            for candidate, (bid, source, number, raw_award, raw_bid) in zip(lead["candidates"], refs):
                self.assertEqual((candidate["tender_case_id"], candidate["bid_reference"]),
                                 ("philgeps:tender:" + bid, bid))
                obs, = candidate["observations"]
                self.assertEqual(tuple(obs[key] for key in ("source_release", "source_sha256", "source_record_number",
                                                            "raw_award_reference", "raw_bid_reference")),
                                 ("2026Q4", sha256(source), number, raw_award, raw_bid))
        # Every switch alone, each other switch paired with this one, and every
        # all-but-one collection exercise packaging without 256 complete file copies.
        indices = frozenset(range(len(FLAGS)))
        sets = ({frozenset(), indices} | {frozenset({i}) for i in indices}
                | {frozenset({0, i}) for i in indices} | {indices - {i} for i in indices})
        out = self.tmp / "out"
        plain = None
        snapshots = set()
        base = self.dataset(None, self.stage)
        for chosen in sorted(sets, key=lambda s: (len(s), sorted(s))):
            with self.subTest(chosen=sorted(chosen)):
                self.run_cli("--data", self.stage, "--output", out, *(FLAGS[i][0] for i in sorted(chosen)))
                data = pub.payload(out / period.HTML)
                snap = data.pop("snapshot_id")
                self.assertEqual(data, {**base, **{FLAGS[i][1]: reports[FLAGS[i][1]] for i in chosen}})
                self.assertEqual(snap, pub.snapshot(data))
                snapshots.add(snap)
                ranked = {p.name: p.read_bytes() for p in out.glob("*.csv")}
                self.assertEqual(len(ranked), 5)
                metrics = staging.json_file(out / "validation.json")
                self.assertEqual(metrics.pop("snapshot_id"), snap)
                if not chosen:
                    plain = (ranked, metrics)
                else:
                    self.assertEqual((ranked, metrics), plain)
        self.assertEqual(len(snapshots), len(sets))

    def test_without_receipt_and_without_archive_remain_distinct(self):
        before = report(self.stage)
        (self.stage / "official" / EXCLUSIONS_FILE).unlink()
        out = self.tmp / "out"
        self.run_cli(FLAG, "--data", self.stage, "--output", out)
        data = pub.payload(out / period.HTML)[KEY]
        self.assertEqual(data, {**before, "leads": [{**r, "withholding_receipt": "not_verified"}
                                                    for r in before["leads"]]})
        self.run_cli(FLAG, "--data", self.legacy, "--output", out)
        legacy = pub.payload(out / period.HTML)[KEY]
        self.assertEqual(legacy, report(self.legacy))
        self.assertEqual((legacy["status"], legacy["coverage"], legacy["leads"]), ("unavailable", None, []))

    def test_render_and_fit_use_the_immutable_copy_not_mutated_original(self):
        expected = report(self.original)
        for sealed in (False, True):
            with self.subTest(sealed=sealed):
                shutil.copytree(self.original, self.stage, dirs_exist_ok=True)
                dest = self.tmp / ("sealed" if sealed else "out")
                if sealed:
                    old_id, old = publisher.publish_release(self.stage, dest)
                def copy_and_mutate(src, dst):
                    bundle.copy_release_data(src, dst)
                    shutil.copytree(self.revised, src, dirs_exist_ok=True)
                    (Path(src) / "official" / EXCLUSIONS_FILE).unlink()

                def fit_copy(root):
                    self.assertNotEqual(self.stage.resolve(), Path(root).resolve())
                    self.assertEqual(report(root), expected)
                    return pub.analysis_fixture()

                with patch.object(publisher, "copy_release_data", side_effect=copy_and_mutate), \
                        patch.object(publisher, "analyze", side_effect=fit_copy) as fit:
                    self.run_cli(FLAG, "--data", self.stage, "--release-root" if sealed else "--output", dest)
                fit.assert_called_once()
                mutated = report(self.stage)
                self.assertEqual(mutated["leads"][0]["withholding_receipt"], "not_verified")
                self.assertNotEqual(mutated["leads"][0]["candidates"], expected["leads"][0]["candidates"])
                if sealed:
                    new, = [p for p in (dest / "editions").iterdir() if p != old]
                    self.assertEqual(report(new / "data"), expected)
                    self.assertEqual(bundle.verify_release(new, new.name)["model_input_id"],
                                     bundle.verify_release(old, old_id)["model_input_id"])
                    self.assertEqual((new / bundle.CASE_INDEX_NAME).read_bytes(), (old / bundle.CASE_INDEX_NAME).read_bytes())
                    self.assertFalse((dest / "active.json").exists())
                    html = new / bundle.DASHBOARD_PATH
                else:
                    html = dest / period.HTML
                self.assertEqual(pub.payload(html)[KEY], expected)

    def test_source_only_or_receipt_only_divergence_does_not_fit_or_publish(self):
        root, out = self.tmp / "releases", self.tmp / "out"
        old_id, old = publisher.publish_release(self.stage, root, activate=True)
        pointer = (root / "active.json").read_bytes()
        out.mkdir()
        (out / period.HTML).write_bytes(b"previous private build")
        for divergence in ("receipt", "source", "unreadable archive"):
            def changed_copy(src, dst):
                bundle.copy_release_data(self.revised if divergence == "source" else src, dst)
                receipt = Path(dst) / "official" / EXCLUSIONS_FILE
                if divergence == "source":
                    shutil.copyfile(Path(src) / "official" / EXCLUSIONS_FILE, receipt)
                elif divergence == "receipt":
                    doc = staging.json_file(receipt)
                    doc["withheld_award_links"] = []
                    receipt.write_text(json.dumps(doc), encoding="utf-8")
                else:
                    (Path(dst) / "official" / OBSERVATIONS_FILE).write_text("{invalid\n", encoding="utf-8")

            for dest in (("--release-root", root, "--activate"), ("--output", out)):
                with self.subTest(divergence=divergence, dest=dest), \
                        patch.object(publisher, "copy_release_data", side_effect=changed_copy):
                    self.fit.reset_mock()
                    with self.assertRaises(ValueError):
                        self.run_cli(FLAG, "--data", self.stage, *dest)
                    self.fit.assert_not_called()
                    self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()},
                                     {period.HTML: b"previous private build"})
                    self.assertEqual((root / "active.json").read_bytes(), pointer)
                    self.assertEqual(list((root / "editions").iterdir()), [old])
                    bundle.verify_release(old, old_id)

    def test_scope_requires_explicit_input_and_one_private_output(self):
        root, out = self.tmp / "releases", self.tmp / "out"
        for args in (("--output", out), ("--release-root", root), ("--data", self.stage),
                     ("--data", self.stage, "--output", out, "--release-root", root),
                     ("--data", self.stage, "--release-root", root, "--activate-existing", "a" * 64),
                     ("--data", self.stage, "--output", out, "--activate"),
                     ("--data", self.stage, "--output", out, "external-report.json")):
            with self.subTest(args=args), patch.object(publisher, "activate_release") as activate:
                with self.assertRaises(SystemExit) as err:
                    self.run_cli(FLAG, *args)
                self.assertEqual(err.exception.code, 2)
                activate.assert_not_called()
        self.fit.assert_not_called()
        self.assertFalse(root.exists())
        self.assertFalse(out.exists())
