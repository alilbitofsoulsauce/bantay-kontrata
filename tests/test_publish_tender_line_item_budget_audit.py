"""Private line-budget observations must follow the exact stage used for fitting."""
import csv
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_tender_line_item_quantity_audit as quantity
import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from test_tender_line_item_budget_cli import HEADINGS, PRIVATE, line
from tools.audit_tender_line_item_budgets import report


FLAG = "--include-tender-line-item-budget-audit"
KEY = "tender_line_item_budget_audit"
HTML = quantity.HTML
HARNESS = quantity.HARNESS


class TenderLineItemBudgetPublicationTests(unittest.TestCase):
    run_cli = staticmethod(quantity.TenderLineItemQuantityPublisherTests.run_cli)
    dataset = staticmethod(quantity.TenderLineItemQuantityPublisherTests.dataset)

    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.legacy = fx.fixture_base()
        ref = "88001"
        gear = ' Gear, model "A" &amp; set '
        foreign = line(ref, "1", "unrelated", "10", "123", **{
            "Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "quoted\r\nmultiline row"})
        def make_a(filename, budget):
            return fx.source(filename, foreign,
                line(" 0088001 ", "1", gear, "010.000", budget),
                line(ref, "2", "Valve", "2", "4,000.00"),
                line(ref, "3", "Tray", "1", "50"))
        cls.first = make_a("a.csv", " 6,000.00 ")
        cls.second = fx.source("b.csv", line(ref, "2", "Valve", "02.0", "3999.99"),
            line(ref, "3", "Tray", "2", "50.01"), line(ref, "1", gear, "10", "6000.01"))
        def assemble(source, name):
            first, _ = fx.stage(cls.legacy, source, name + "-a")
            alias, _ = fx.stage(first, source, name + "-alias", "2027Q1")
            return fx.stage(alias, cls.second, name + "-b")[0]
        cls.original = assemble(cls.first, "original")
        cls.revised = assemble(make_a("a2.csv", "6000"), "revised")
        one, _ = fx.stage(cls.legacy, fx.source("z1.csv", line(ref, "7", "Plate", "2", "150.0")), "z1")
        cls.zero, _ = fx.stage(one, fx.source("z2.csv", line(ref, "7", "Plate", "02.0", "150")), "z2")

    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.stage = self.tmp / "input"
        shutil.copytree(self.original, self.stage)
        # Exercise the real entrypoint, publish and release writers, snapshot
        # sealing and activation, with only fitting / dashboard base data stubbed.
        self.fit = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: HARNESS.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    def test_two_budget_questions_have_original_nine_cells_and_no_quantity_crossfeed(self):
        out = self.tmp / "out"
        self.run_cli(FLAG, quantity.FLAG, "--data", self.stage, "--output", out)
        data = HARNESS.payload(out / HTML)
        self.assertEqual(data[KEY], report(self.stage))
        self.assertEqual(data[quantity.KEY], quantity.report(self.stage))
        self.assertEqual([l["line_item_number"] for l in data[quantity.KEY]["leads"]], ["3"])
        d = data[KEY]
        self.assertEqual((d["status"], d["coverage"]["flagged_tenders"], d["coverage"]["flagged_line_item_pairs"],
                          d["coverage"]["ambiguous_line_item_pairs"]), ("assessed", 1, 2, 1))
        expected = {}
        for path, release in ((self.first, "2026Q4"), (self.second, "2026Q4"), (self.first, "2027Q1")):
            digest = sha256(path)
            with path.open(encoding="utf-8", newline="") as f:
                for rownum, row in enumerate(csv.DictReader(f), 1):
                    if row["Procuring Entity (PE)"] != staging.BUYER or row["Line Item No"] == "3":
                        continue
                    self.assertEqual((row["Approved Budget of the Contract"], row["Contract Amount"]),
                                     ("10,000.00", "9,500.00"))
                    key = (row["Line Item No"], release, digest, str(rownum))
                    expected[key] = {k: row[h] for k, h in HEADINGS.items()}
        self.assertEqual(len(expected), 6)
        expected_cents = {"1": ["600000", "600001"], "2": ["399999", "400000"]}
        self.assertCountEqual([l["line_item_number"] for l in d["leads"]], expected_cents.keys())
        seen = []
        for lead in d["leads"]:
            number = lead["line_item_number"]
            self.assertEqual((lead["case_id"], lead["field"], lead["status"], lead["values_centavos"]),
                ("philgeps:tender:88001", "item_budget_php", "different_recorded_item_budgets", expected_cents[number]))
            for o in lead["observations"]:
                key = (number, o["source_release"], o["source_sha256"], o["source_record_number"])
                seen.append(key)
                self.assertEqual({k: v for k, v in o.items() if k.startswith("raw_")}, expected[key])
        self.assertCountEqual(seen, expected.keys())
        self.assertNotIn(PRIVATE, (out / HTML).read_text(encoding="utf-8"))

    def test_independent_switches_preserve_rankings_metrics_and_default_artifact_bytes(self):
        out = self.tmp / "out"
        opts = ((FLAG, KEY, report), (quantity.FLAG, quantity.KEY, quantity.report))
        ids, baseline = {}, None
        for chosen in ((), (0,), (1,), (0, 1), ()):
            with self.subTest(chosen=chosen):
                self.run_cli("--data", self.stage, "--output", out, *(opts[i][0] for i in chosen))
                data = HARNESS.payload(out / HTML)
                sid = data.pop("snapshot_id")
                self.assertEqual(data, {**self.dataset(None, self.stage),
                                        **{opts[i][1]: opts[i][2](self.stage) for i in chosen}})
                self.assertEqual(sid, HARNESS.snapshot(data))
                self.assertEqual(ids.setdefault(chosen, sid), sid)
                files = {p.name: p.read_bytes() for p in out.iterdir() if p.is_file()}
                rankings = {k: v for k, v in files.items() if k.endswith(".csv")}
                self.assertEqual(len(rankings), 5)
                metrics = staging.json_file(out / "validation.json")
                self.assertEqual(metrics.pop("snapshot_id"), sid)
                if baseline is None:
                    baseline = files, rankings, metrics
                self.assertEqual((rankings, metrics), baseline[1:])
                if not chosen:
                    self.assertEqual(files, baseline[0])
                    self.assertNotIn(sha256(self.first).encode(), files[HTML])
        self.assertEqual(len(set(ids.values())), 4)

    def test_legacy_missing_is_not_an_assessed_zero(self):
        out = self.tmp / "out"
        for stage, status, n in ((self.legacy, "unavailable", None), (self.zero, "assessed", 1)):
            with self.subTest(status=status):
                self.run_cli(FLAG, "--data", stage, "--output", out)
                r = HARNESS.payload(out / HTML)[KEY]
                self.assertEqual(r, report(stage))
                self.assertEqual((r["status"], r["leads"], (r["coverage"] or {}).get("assessed_line_item_pairs")),
                                 (status, [], n))

    def test_only_opted_in_requires_unicode_15_before_fit_or_installation(self):
        with patch("unicodedata.unidata_version", "16.0.0"):
            for flag in ("--output", "--release-root"):
                dest = self.tmp / flag.strip("-")
                with self.subTest(flag=flag), self.assertRaisesRegex(ValueError, "Unicode 15"):
                    self.run_cli(FLAG, "--data", self.stage, flag, dest)
                self.fit.assert_not_called()
                self.assertFalse(dest.exists())
            out = self.tmp / "plain"
            self.run_cli("--data", self.stage, "--output", out)
            self.assertNotIn(KEY, HARNESS.payload(out / HTML))

    def test_direct_and_sealed_use_the_scoring_copy_not_the_replaced_original(self):
        expected, revised = report(self.original), report(self.revised)
        self.assertEqual(expected["coverage"], revised["coverage"])
        self.assertEqual([l["values_centavos"] for l in expected["leads"]],
                         [l["values_centavos"] for l in revised["leads"]])
        self.assertNotEqual(expected["leads"][0]["observations"], revised["leads"][0]["observations"])
        def change_after_copy(src, dst):
            bundle.copy_release_data(src, dst)
            shutil.copytree(self.revised, src, dirs_exist_ok=True)
        def fit_copy(root):
            self.assertNotEqual(Path(root).resolve(), self.stage.resolve())
            self.assertEqual(report(root), expected)
            return HARNESS.analysis_fixture()
        for flag in ("--output", "--release-root"):
            with self.subTest(flag=flag):
                dest = self.tmp / flag.strip("-")
                shutil.copytree(self.original, self.stage, dirs_exist_ok=True)
                if flag == "--release-root":
                    old_id, old = publisher.publish_release(self.stage, dest)
                with patch.object(publisher, "copy_release_data", side_effect=change_after_copy), \
                        patch.object(publisher, "analyze", side_effect=fit_copy) as fit:
                    self.run_cli(FLAG, "--data", self.stage, flag, dest)
                fit.assert_called_once()
                self.assertEqual(report(self.stage), revised)
                if flag == "--release-root":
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

    def test_same_cents_wrong_original_or_damaged_copy_cannot_publish_or_activate(self):
        out, dest = self.tmp / "out", self.tmp / "release"
        out.mkdir()
        (out / HTML).write_bytes(b"keep previous dashboard")
        old_id, old = publisher.publish_release(self.stage, dest, activate=True)
        pointer = (dest / "active.json").read_bytes()
        for damage in ("same cents different literal", "missing", "malformed"):
            def wrong_copy(src, dst):
                bundle.copy_release_data(self.revised if damage == "same cents different literal" else src, dst)
                archive = Path(dst) / "official" / OBSERVATIONS_FILE
                if damage == "missing":
                    archive.unlink()
                if damage == "malformed":
                    with archive.open("ab") as f:
                        f.write(b'{"duplicate":1,"duplicate":2}\n')
            for args in (("--output", out), ("--release-root", dest, "--activate")):
                with self.subTest(damage=damage, args=args), patch.object(publisher, "copy_release_data", side_effect=wrong_copy):
                    self.fit.reset_mock()
                    with self.assertRaises(ValueError):
                        self.run_cli(FLAG, "--data", self.stage, *args)
                    self.fit.assert_not_called()
                    self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, {HTML: b"keep previous dashboard"})
                    self.assertEqual((dest / "active.json").read_bytes(), pointer)
                    self.assertEqual(list((dest / "editions").iterdir()), [old])
                    bundle.verify_release(old, old_id)

    def test_private_build_requires_explicit_single_compatible_source_and_destination(self):
        out, dest = self.tmp / "out", self.tmp / "release"
        for args in (("--data", self.stage), ("--output", out), ("--release-root", dest),
                     ("--data", self.stage, "--output", out, "--release-root", dest),
                     ("--data", self.stage, "--output", out, "--activate"),
                     ("--data", self.stage, "--release-root", dest, "--activate-existing", "f" * 64),
                     ("--data", self.stage, "--output", out, "external-report.json")):
            with self.subTest(args=args), patch.object(publisher, "activate_release") as activate:
                with self.assertRaises(SystemExit) as err:
                    self.run_cli(FLAG, *args)
                self.assertEqual(err.exception.code, 2)
                activate.assert_not_called()
        self.fit.assert_not_called()
        self.assertFalse(out.exists())
        self.assertFalse(dest.exists())
