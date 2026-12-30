"""Private same-row Tender budgets, verified on the copy actually used for scoring."""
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
import test_publish_tender_line_item_budget_audit as budget
import test_publish_tender_line_item_quantity_audit as quantity
import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from test_tender_line_item_notice_budget_cli import PRIVATE, line
from tools.audit_tender_line_item_notice_budgets import report


FLAG = "--include-tender-line-item-notice-budget-audit"
KEY = "tender_line_item_notice_budget_audit"
HARNESS, HTML = quantity.HARNESS, quantity.HTML
FIELDS = {**budget.HEADINGS, "raw_approved_budget_php": "Approved Budget of the Contract"}


class TenderLineItemNoticeBudgetPublicationTests(unittest.TestCase):
    run_cli = staticmethod(quantity.TenderLineItemQuantityPublisherTests.run_cli)
    dataset = staticmethod(quantity.TenderLineItemQuantityPublisherTests.dataset)

    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.legacy = fx.fixture_base()
        ref = "8811"  # The unrelated Award happens to have this reference too.
        foreign = line(ref, "1", "1", "999999", **{
            "Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "foreign\r\nrow"})
        cls.source = fx.source("original.csv", foreign,
            line(" 008811 ", "1", " 1,000.00 ", " 1,000.01 "),
            line(ref, "2", "1000", "500", **{"Item Name": "Cable"}),
            line(ref, "3", "1000", "100", **{"Item Name": "Spare"}))
        # A second file removes the exceedance but does not erase the old observation.
        # Old audits ask different questions: budgets vary on 1 and 3; quantity varies on 2.
        later = fx.source("later.csv", line(ref, "1", "1000", "900"),
            line(ref, "2", "1000", "500", **{"Item Name": "Cable", "Quantity": "3"}),
            line(ref, "3", "1000", "200", **{"Item Name": "Spare"}))
        cls.first, _ = fx.stage(cls.legacy, cls.source, "first", "2026Q4")
        cls.aliased, _ = fx.stage(cls.first, cls.source, "alias", "2027Q1")
        cls.final, _ = fx.stage(cls.aliased, later, "final", "2027Q2")
        cls.zero, _ = fx.stage(cls.legacy, later, "below")
        extra = "Undocumented item budget"
        src = staging.csv_file(fx.root / "extra.csv", [*staging.COLUMNS, extra],
                               [{**line(ref, "1", "1000", "2000"), extra: "100"}])
        cls.unknown, _ = fx.stage(cls.legacy, src, "unknown")

    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.stage = self.tmp / "input"
        shutil.copytree(self.final, self.stage)
        # Keep the scoring fixture small; exercise the actual CLI parser, audit,
        # direct/release writers, snapshot binding, sealing and activation.
        self.fit = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: HARNESS.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    def test_aliased_historical_one_cent_lead_has_all_ten_original_cells(self):
        out = self.tmp / "out"
        self.run_cli(FLAG, budget.FLAG, quantity.FLAG, "--data", self.stage, "--output", out)
        data = HARNESS.payload(out / HTML)
        r = data[KEY]
        self.assertEqual(r, report(self.stage))
        lead, = r["leads"]
        self.assertEqual((lead["case_id"], lead["line_item_number"], lead["status"]),
                         ("philgeps:tender:8811", "1", "recorded_item_budget_above_notice_abc"))
        self.assertEqual(tuple(r["coverage"][k] for k in
            ("assessed_line_item_files", "flagged_line_item_files", "flagged_line_item_pairs", "flagged_tenders")),
            (6, 1, 1, 1))
        self.assertCountEqual([l["line_item_number"] for l in data[budget.KEY]["leads"]], ["1", "3"])
        self.assertEqual([l["line_item_number"] for l in data[quantity.KEY]["leads"]], ["2"])
        with self.source.open(encoding="utf-8", newline="") as f:
            row = list(csv.DictReader(f))[1]
        cited = lead["observations"]
        self.assertCountEqual([(o["source_release"], o["source_sha256"], o["source_record_number"])
                              for o in cited], [(q, sha256(self.source), "2") for q in ("2026Q4", "2027Q1")])
        for obs in cited:
            self.assertEqual((obs["item_budget_centavos"], obs["approved_budget_centavos"]), ("100001", "100000"))
            self.assertEqual({k: v for k, v in obs.items() if k.startswith("raw_")},
                             {k: row[h] for k, h in FIELDS.items()})
        self.assertNotIn(PRIVATE, (out / HTML).read_text(encoding="utf-8"))

    def test_all_eight_switch_sets_preserve_five_ranked_csvs_and_default_artifacts(self):
        out = self.tmp / "out"
        opts = [(FLAG, KEY, report), (budget.FLAG, budget.KEY, budget.report),
                (quantity.FLAG, quantity.KEY, quantity.report)]
        expected = {k: fn(self.stage) for _, k, fn in opts}
        snapshots = {}
        for on in [*itertools.product((False, True), repeat=3), (False, False, False)]:
            selected = [(flag, k) for yes, (flag, k, _) in zip(on, opts) if yes]
            with self.subTest(on=on):
                self.run_cli("--data", self.stage, "--output", out, *(flag for flag, _ in selected))
                data = HARNESS.payload(out / HTML)
                sid = data.pop("snapshot_id")
                self.assertEqual(data, {**self.dataset(None, self.stage), **{k: expected[k] for _, k in selected}})
                self.assertEqual(HARNESS.snapshot(data), sid)
                files = {p.name: p.read_bytes() for p in out.iterdir() if p.is_file()}
                ranked = {name: b for name, b in files.items() if name.endswith(".csv")}
                self.assertEqual(len(ranked), 5)
                metrics = staging.json_file(out / "validation.json")
                self.assertEqual(metrics.pop("snapshot_id"), sid)
                if not snapshots:
                    baseline = files, ranked, metrics
                self.assertEqual((ranked, metrics), baseline[1:])
                if not any(on):
                    self.assertEqual(files, baseline[0])
                    self.assertNotIn(sha256(self.source).encode(), files[HTML])
                self.assertEqual(snapshots.setdefault(on, sid), sid)
        self.assertEqual(len(set(snapshots.values())), 8)

    def test_unattested_heading_and_legacy_are_not_an_assessed_zero(self):
        out = self.tmp / "out"
        for stage, status, assessed in ((self.legacy, "unavailable", None),
                                       (self.unknown, "unavailable", 0), (self.zero, "assessed", 3)):
            with self.subTest(stage=stage.name):
                self.run_cli(FLAG, "--data", stage, "--output", out)
                r = HARNESS.payload(out / HTML)[KEY]
                self.assertEqual(r, report(stage))
                self.assertEqual((r["status"], r["leads"],
                                  (r["coverage"] or {}).get("assessed_line_item_files")), (status, [], assessed))
                if stage == self.unknown:
                    self.assertEqual(r["coverage"]["header_unattested_rows"], 1)

    def test_publisher_rechecks_exact_report_on_scoring_copy_in_both_modes(self):
        expected = report(self.stage)
        def move_original_after_copy(src, dst):
            bundle.copy_release_data(src, dst)
            # Valid but different original after snapshot capture.
            shutil.copytree(self.zero, src, dirs_exist_ok=True)
        def fit_copy(root):
            self.assertNotEqual(Path(root).resolve(), self.stage.resolve())
            self.assertEqual(report(root), expected)
            return HARNESS.analysis_fixture()
        for target in ("--output", "--release-root"):
            with self.subTest(target=target):
                shutil.copytree(self.final, self.stage, dirs_exist_ok=True)
                dest = self.tmp / target.strip("-")
                if target == "--release-root":
                    old_id, old = publisher.publish_release(self.stage, dest)
                with patch.object(publisher, "copy_release_data", side_effect=move_original_after_copy), \
                        patch.object(publisher, "analyze", side_effect=fit_copy) as fit:
                    self.run_cli(FLAG, "--data", self.stage, target, dest)
                fit.assert_called_once()
                self.assertEqual(report(self.stage)["leads"], [])
                if target == "--release-root":
                    new, = (p for p in (dest / "editions").iterdir() if p != old)
                    self.assertEqual(report(new / "data"), expected)
                    self.assertEqual(bundle.verify_release(new, new.name)["model_input_id"],
                                     bundle.verify_release(old, old_id)["model_input_id"])
                    self.assertEqual((new / bundle.CASE_INDEX_NAME).read_bytes(), (old / bundle.CASE_INDEX_NAME).read_bytes())
                    self.assertFalse((dest / "active.json").exists())
                    html = new / bundle.DASHBOARD_PATH
                else:
                    html = dest / HTML
                self.assertEqual(HARNESS.payload(html)[KEY], expected)

    def test_copy_tamper_fails_before_fit_and_preserves_previous_active_release(self):
        out, dest = self.tmp / "out", self.tmp / "sealed"
        out.mkdir()
        (out / HTML).write_bytes(b"existing dashboard")
        old_id, old = publisher.publish_release(self.stage, dest, activate=True)
        pointer = (dest / "active.json").read_bytes()
        expected = report(self.stage)
        for damage in ("same cents", "inconsistent alias", "missing", "malformed"):
            def tamper(src, dst):
                bundle.copy_release_data(src, dst)
                archive = Path(dst) / "official" / OBSERVATIONS_FILE
                if damage == "missing":
                    archive.unlink()
                elif damage == "malformed":
                    with archive.open("ab") as f:
                        f.write(b'{"duplicate":1,"duplicate":2}\n')
                else:
                    rows = [json.loads(s) for s in archive.read_bytes().splitlines()]
                    for r in rows:
                        if (r["source_sha256"] == sha256(self.source) and r["source_record_number"] == "2"
                                and (damage == "same cents" or r["source_release"] == "2027Q1")):
                            r["values"]["item_budget_php"] = "1000.01"
                    archive.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
                    if damage == "same cents":
                        # A valid report differs ONLY in the spelling on the two citations:
                        # same money, headers, apparent digests, releases, rows and coverage.
                        altered = report(dst)
                        for o in altered["leads"][0]["observations"]:
                            self.assertEqual(o["raw_item_budget_php"], "1000.01")
                            o["raw_item_budget_php"] = " 1,000.01 "
                        self.assertEqual(altered, expected)
                        witnessed_lexical_only.append(True)
            for args in (("--output", out), ("--release-root", dest, "--activate")):
                witnessed_lexical_only = []
                with self.subTest(damage=damage, args=args), patch.object(publisher, "copy_release_data", side_effect=tamper):
                    self.fit.reset_mock()
                    with self.assertRaises(ValueError):
                        self.run_cli(FLAG, "--data", self.stage, *args)
                    if damage == "same cents":
                        self.assertEqual(witnessed_lexical_only, [True])
                    self.fit.assert_not_called()
                    self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, {HTML: b"existing dashboard"})
                    self.assertEqual((dest / "active.json").read_bytes(), pointer)
                    self.assertEqual(list((dest / "editions").iterdir()), [old])
                    bundle.verify_release(old, old_id)

    def test_explicit_local_paths_and_unicode_gate_before_fit(self):
        out, dest = self.tmp / "out", self.tmp / "sealed"
        for args in (("--data", self.stage), ("--output", out), ("--release-root", dest),
                     ("--data", self.stage, "--output", out, "--release-root", dest),
                     ("--data", self.stage, "--output", out, "--activate"),
                     ("--data", self.stage, "--release-root", dest, "--activate-existing", "f" * 64)):
            with self.subTest(args=args), self.assertRaises(SystemExit) as failure:
                self.run_cli(FLAG, *args)
            self.assertEqual(failure.exception.code, 2)
        with patch("unicodedata.unidata_version", "16.0.0"):
            for args in (("--output", out), ("--release-root", dest)):
                with self.subTest(args=args), self.assertRaisesRegex(ValueError, "Unicode 15"):
                    self.run_cli(FLAG, "--data", self.stage, *args)
            self.fit.assert_not_called()
            self.assertFalse(out.exists())
            self.assertFalse(dest.exists())
            self.run_cli("--data", self.stage, "--output", out)
            self.assertNotIn(KEY, HARNESS.payload(out / HTML))
