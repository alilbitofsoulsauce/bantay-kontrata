"""Private requested-quantity reports must be computed on the exact scored input copy."""
import csv
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_tender_procurement_mode_audit as mode
import test_refresh_official as staging
from test_tender_line_item_quantity_cli import line
from source_observations import OBSERVATIONS_FILE, sha256
from tools.audit_tender_line_item_quantities import report


FLAG = "--include-tender-line-item-quantity-audit"
KEY = "tender_line_item_quantity_audit"
HTML = mode.HTML
HARNESS = mode.pub.pub
RAW = " \t010.50 "
HEADERS = {
    "raw_bid_reference": "Bid Reference No.", "raw_line_item_number": "Line Item No",
    "raw_notice_title": "Notice Title", "raw_classification": "Classification",
    "raw_solicitation_number": "Solicitation No.", "raw_item_name": "Item Name",
    "raw_unit_of_measure": "UOM", "raw_quantity": "Quantity",
}


class TenderLineItemQuantityPublisherTests(unittest.TestCase):
    run_cli = staticmethod(mode.TenderModePublicationTests.run_cli)
    dataset = staticmethod(mode.TenderModePublicationTests.dataset)

    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.legacy = fx.fixture_base()

        def first(name, spelling):
            return fx.source(name, staging.source_fields("8", **{
                "Procuring Entity (PE)": "OTHER", "Notice Title": "two\nphysical lines"}),
                line(" 00701 ", spelling), line("701", "3", "2", name="Steel tray"),
                line("702", "1"), line("703", "1"), line("704", "001"))
        cls.first = first("first.csv", RAW)
        cls.second = fx.source("second.csv",
            line("701", "12"), line("701", "2", "2", name="Steel tray"),
            line("702", "2", unit="kg"), line("703", "2"), line("704", "1.00"))
        # 703 looks like a lead in the first two editions. An unprojected heading
        # on a third row leaves 703's line identity unknown, not clean or flagged.
        extra = "Alternate Line Item Number"
        unknown = staging.csv_file(fx.root / "unknown.csv", [*staging.COLUMNS, extra],
                                   [{**staging.source_fields("703"), extra: "1"}])
        def assemble(first_path, prefix):
            a, _ = fx.stage(cls.legacy, first_path, prefix + "-a")
            b, _ = fx.stage(a, cls.second, prefix + "-b", "2027Q1")
            return fx.stage(b, unknown, prefix + "-c", "2027Q2")[0]

        cls.original = assemble(cls.first, "original")
        cls.revised = assemble(first("revised.csv", "10.500"), "revised")
        a, _ = fx.stage(cls.legacy, fx.source("zero-a.csv", line("704", "001")), "zero-a")
        cls.zero, _ = fx.stage(a, fx.source("zero-b.csv", line("704", "1.00")), "zero-b")

    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.stage = self.tmp / "input"
        shutil.copytree(self.original, self.stage)
        # Use the real CLI/report, staging, snapshots, CSV writers, release manifest
        # and activation pointer; replace only costly fitting/data assembly.
        self.fit = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: HARNESS.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    def test_multiline_tender_keeps_exact_eight_cells_without_context_or_header_false_leads(self):
        out = self.tmp / "out"
        self.run_cli(FLAG, "--data", self.stage, "--output", out)
        result = HARNESS.payload(out / HTML)[KEY]
        self.assertEqual(result, report(self.stage))
        leads = {(l["case_id"], l["line_item_number"]): l for l in result["leads"]}
        self.assertEqual(len(result["leads"]), 2)
        self.assertEqual(set(leads), {("philgeps:tender:701", "1"), ("philgeps:tender:701", "2")})
        c = result["coverage"]
        self.assertEqual(tuple(c[k] for k in ("flagged_tenders", "flagged_line_item_pairs",
                         "assessed_line_item_pairs", "header_unattested_tenders")), (1, 2, 3, 1))
        self.assertEqual(c["bound_line_item_pairs"],
                         c["assessed_line_item_pairs"] + c["unassessed_line_item_pairs"] + c["ambiguous_line_item_pairs"])
        originals = {sha256(self.first): ("2026Q4", self.first), sha256(self.second): ("2027Q1", self.second)}
        for n, quantities in (("1", ["10.5", "12"]), ("2", ["2", "3"])):
            lead = leads["philgeps:tender:701", n]
            self.assertEqual((lead["field"], lead["status"], lead["quantities"]),
                             ("quantity", "different_recorded_quantities", quantities))
            self.assertCountEqual([(r["source_sha256"], r["source_record_number"]) for r in lead["observations"]],
                                  [(sha256(self.first), str(int(n) + 1)), (sha256(self.second), n)])
            for obs in lead["observations"]:
                edition, path = originals[obs["source_sha256"]]
                self.assertEqual(obs["source_release"], edition)
                with path.open(encoding="utf-8", newline="") as f:
                    exact = list(csv.DictReader(f))[int(obs["source_record_number"]) - 1]
                self.assertEqual({k: v for k, v in obs.items() if k.startswith("raw_")},
                                 {k: exact[h] for k, h in HEADERS.items()})

    def test_default_rerun_and_independent_switch_preserve_all_ranked_exports(self):
        out = self.tmp / "out"
        options = ((FLAG, KEY, report), (mode.FLAG, mode.KEY, mode.report))
        snapshots = {}
        for opts in ((), (0,), (1,), (0, 1), ()):
            with self.subTest(opts=opts):
                self.run_cli("--data", self.stage, "--output", out, *(options[i][0] for i in opts))
                data = HARNESS.payload(out / HTML)
                sid = data.pop("snapshot_id")
                self.assertEqual(data, {**self.dataset(None, self.stage),
                                        **{options[i][1]: options[i][2](self.stage) for i in opts}})
                self.assertEqual(sid, HARNESS.snapshot(data))
                self.assertEqual(snapshots.setdefault(opts, sid), sid)
                metrics = staging.json_file(out / "validation.json")
                self.assertEqual(metrics.pop("snapshot_id"), sid)
                ranks = {p.name: p.read_bytes() for p in out.glob("*.csv")}
                self.assertEqual(len(ranks), 5)
                if not snapshots.keys() - {()}:
                    baseline = ranks, metrics
                self.assertEqual((ranks, metrics), baseline)
                if not opts:
                    self.assertNotIn(sha256(self.first).encode("ascii"), (out / HTML).read_bytes())
        self.assertEqual(len(set(snapshots.values())), 4)

    def test_assessed_zero_and_legacy_unavailable_are_distinct(self):
        out = self.tmp / "out"
        for path, status in ((self.zero, "assessed"), (self.legacy, "unavailable")):
            with self.subTest(status=status):
                self.run_cli(FLAG, "--data", path, "--output", out)
                d = HARNESS.payload(out / HTML)[KEY]
                self.assertEqual(d, report(path))
                self.assertEqual((d["status"], d["leads"]), (status, []))
                if path == self.zero:
                    self.assertEqual(d["coverage"]["assessed_line_item_pairs"], 1)
                else:
                    self.assertIsNone(d["coverage"])

    def test_unicode15_only_for_opted_in_builds_and_before_any_fit(self):
        with patch("unicodedata.unidata_version", "16.0.0"):
            for target in ("--output", "--release-root"):
                dest = self.tmp / target.strip("-")
                with self.subTest(target=target), self.assertRaisesRegex(ValueError, "Unicode 15"):
                    self.run_cli(FLAG, "--data", self.stage, target, dest)
                self.fit.assert_not_called()
                self.assertFalse(dest.exists())
            self.run_cli("--data", self.stage, "--output", self.tmp / "plain")
            self.assertNotIn(KEY, HARNESS.payload(self.tmp / "plain" / HTML))

    def test_direct_and_sealed_fit_the_frozen_copy_even_if_original_changes(self):
        expected, revised = report(self.original), report(self.revised)
        self.assertEqual(expected["coverage"], revised["coverage"])
        self.assertEqual([l["quantities"] for l in expected["leads"]], [l["quantities"] for l in revised["leads"]])
        self.assertNotEqual(expected["leads"][0]["observations"], revised["leads"][0]["observations"])

        def mutate_original(src, dst):
            bundle.copy_release_data(src, dst)
            shutil.copytree(self.revised, src, dirs_exist_ok=True)

        def checked_fit(root):
            self.assertNotEqual(Path(root).resolve(), self.stage.resolve())
            self.assertEqual(report(root), expected)
            return HARNESS.analysis_fixture()

        for target in ("--output", "--release-root"):
            with self.subTest(target=target):
                dest = self.tmp / target.strip("-")
                shutil.copytree(self.original, self.stage, dirs_exist_ok=True)
                if target == "--release-root":
                    old_id, old = publisher.publish_release(self.stage, dest)
                    self.assertNotIn(KEY, HARNESS.payload(old / bundle.DASHBOARD_PATH))
                with patch.object(publisher, "copy_release_data", side_effect=mutate_original), \
                        patch.object(publisher, "analyze", side_effect=checked_fit) as fit:
                    self.run_cli(FLAG, "--data", self.stage, target, dest)
                fit.assert_called_once()
                self.assertEqual(report(self.stage), revised)
                if target == "--output":
                    html = dest / HTML
                else:
                    new, = (p for p in (dest / "editions").iterdir() if p != old)
                    self.assertEqual(report(new / "data"), expected)
                    self.assertEqual(bundle.verify_release(new, new.name)["model_input_id"],
                                     bundle.verify_release(old, old_id)["model_input_id"])
                    self.assertEqual((new / bundle.CASE_INDEX_NAME).read_bytes(), (old / bundle.CASE_INDEX_NAME).read_bytes())
                    self.assertFalse((dest / "active.json").exists())
                    html = new / bundle.DASHBOARD_PATH
                self.assertEqual(HARNESS.payload(html)[KEY], expected)

    def test_bad_archive_header_or_changed_literal_cannot_publish_or_activate(self):
        out, dest = self.tmp / "out", self.tmp / "release"
        old_id, old = publisher.publish_release(self.stage, dest, activate=True)
        pointer = (dest / "active.json").read_bytes()
        out.mkdir()
        (out / HTML).write_bytes(b"existing dashboard")
        for damage in ("raw quantity spelling", "missing", "malformed", "header omitted", "header invalid"):
            def damage_copy(src, dst):
                bundle.copy_release_data(self.revised if damage == "raw quantity spelling" else src, dst)
                archive = Path(dst) / "official" / OBSERVATIONS_FILE
                if damage == "missing":
                    archive.unlink()
                elif damage == "malformed":
                    archive.write_bytes(b"{bad json\n")
                elif damage.startswith("header "):
                    path = archive.with_name("provenance.json")
                    doc = staging.json_file(path)
                    ed = next(e for e in doc["files"] if e["source_sha256"] == sha256(self.first))
                    if damage == "header omitted":
                        del ed["raw_field_count"]
                    else:
                        ed["raw_field_count"] = True
                    path.write_text(json.dumps(doc), encoding="utf-8")

            for args in (("--output", out), ("--release-root", dest, "--activate")):
                with self.subTest(damage=damage, args=args), patch.object(publisher, "copy_release_data", side_effect=damage_copy):
                    self.fit.reset_mock()
                    with self.assertRaises(ValueError):
                        self.run_cli(FLAG, "--data", self.stage, *args)
                    self.fit.assert_not_called()
                    self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, {HTML: b"existing dashboard"})
                    self.assertEqual((dest / "active.json").read_bytes(), pointer)
                    self.assertEqual(list((dest / "editions").iterdir()), [old])
                    bundle.verify_release(old, old_id)

    def test_private_build_requires_explicit_source_and_destination_no_external_report(self):
        out, dest = self.tmp / "out", self.tmp / "sealed"
        for args in (("--data", self.stage), ("--output", out), ("--release-root", dest),
                     ("--data", self.stage, "--output", out, "--release-root", dest),
                     ("--data", self.stage, "--output", out, "arbitrary-report.json"),
                     ("--data", self.stage, "--output", out, "--activate"),
                     ("--data", self.stage, "--release-root", dest, "--activate-existing", "f" * 64)):
            with self.subTest(args=args), patch.object(publisher, "activate_release") as activate:
                with self.assertRaises(SystemExit) as err:
                    self.run_cli(FLAG, *args)
                self.assertEqual(err.exception.code, 2)
                activate.assert_not_called()
        self.fit.assert_not_called()
        self.assertFalse(out.exists())
        self.assertFalse(dest.exists())
