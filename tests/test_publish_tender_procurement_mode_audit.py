"""The mode comparison is a private opt-in, not a score or a merged Tender field."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_award_ntp_chronology_audit as ntp
import test_publish_source_amount_conflict_audit as pub
import test_refresh_official as staging
import test_tender_procurement_mode_cli as fixture
from source_observations import EXCLUSIONS_FILE, OBSERVATIONS_FILE, sha256
from tools.audit_tender_procurement_modes import report


FLAG = "--include-tender-procurement-mode-audit"
KEY = "tender_procurement_mode_audit"
RAW = " 00701 "
TITLE = " A &amp; B <synthetic> "
HTML = pub.period.HTML


class TenderModePublicationTests(unittest.TestCase):
    run_cli = staticmethod(pub.SourceAmountConflictPublicationTests.run_cli)
    dataset = staticmethod(pub.SourceAmountConflictPublicationTests.dataset)

    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.legacy = fx.fixture_base()

        def row(ref, label):
            return fixture.row(ref, label, **{"Notice Title": TITLE})

        def first(name, raw_ref):
            return fx.source(name, fixture.row("5", "Public Bidding", **{
                "Procuring Entity (PE)": "OTHER", "Notice Title": "two\nlines"}),
                row(raw_ref, "Public Bidding"), row("702", "Small Value Procurement"))
        cls.first = first("first.csv", RAW)
        cls.second = fx.source("second.csv", row("701", "Direct Contracting"),
                               row("702", "Negotiated Procurement - Small Value Procurement"))
        a, _ = fx.stage(cls.legacy, cls.first, "a")
        b, _ = fx.stage(cls.legacy, first("changed.csv", "701"), "b")
        cls.original, _ = fx.stage(a, cls.second, "original")
        cls.changed, _ = fx.stage(b, cls.second, "changed")
        same = fx.source("matching.csv", row("701", "Public Bidding"))
        cls.same, _ = fx.stage(a, same, "matching")

    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.stage = self.tmp / "input"
        shutil.copytree(self.original, self.stage)
        self.fit = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: pub.pub.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    def test_independent_flags_exact_cells_excluded_tender_and_default_parity(self):
        expected = report(self.stage)
        lead, = expected["leads"]
        self.assertEqual(lead["case_id"], "philgeps:tender:701")
        self.assertEqual(lead["labels"], ["Direct Contracting", "Public Bidding"])
        self.assertTrue(all(r["raw_notice_title"] == TITLE for r in lead["observations"]))
        self.assertCountEqual([(r["source_release"], r["source_sha256"], r["source_record_number"],
                                r["raw_bid_reference"], r["raw_procurement_mode"]) for r in lead["observations"]],
                              [("2026Q4", sha256(self.first), "2", RAW, "Public Bidding"),
                               ("2026Q4", sha256(self.second), "1", "701", "Direct Contracting")])
        excluded = staging.json_file(self.stage / "official" / EXCLUSIONS_FILE)["excluded_cases"]
        self.assertEqual({x["case_id"] for x in excluded if x["reasons"].get("procurement_mode") ==
                          "unresolved_disagreement"}, {"philgeps:tender:701", "philgeps:tender:702"})
        all_options = [(FLAG, KEY, expected), (ntp.FLAG, ntp.KEY, ntp.report(self.stage)),
                       (ntp.names.FLAG, ntp.names.KEY, ntp.names.report(self.stage)),
                       *((f, k, fn(self.stage)) for f, k, _, fn in pub.OPTIONS)]
        ids = tuple(range(len(all_options)))
        choices = [(), (0,), *((0, i) for i in ids[1:]), ids[1:], ids]
        snapshots = set()
        out = self.tmp / "direct"
        for selected in choices:
            with self.subTest(selected=selected):
                self.run_cli("--data", self.stage, "--output", out, *(all_options[i][0] for i in selected))
                data = pub.pub.payload(out / HTML)
                sid = data.pop("snapshot_id")
                self.assertEqual(data, {**self.dataset(None, self.stage),
                                        **{all_options[i][1]: all_options[i][2] for i in selected}})
                self.assertEqual(sid, pub.pub.snapshot(data))
                snapshots.add(sid)
                ranks = {p.name: p.read_bytes() for p in out.glob("*.csv")}
                self.assertEqual(len(ranks), 5)
                metrics = staging.json_file(out / "validation.json")
                self.assertEqual(metrics.pop("snapshot_id"), sid)
                if not selected:
                    self.assertNotIn(sha256(self.first).encode("ascii"), (out / HTML).read_bytes())
                    baseline = ranks, metrics
                else:
                    self.assertEqual((ranks, metrics), baseline)
        self.assertEqual(len(snapshots), len(choices))

    def test_only_flagged_publication_requires_pinned_unicode(self):
        with patch("unicodedata.unidata_version", "16.0.0"):
            out = self.tmp / "out"
            with self.assertRaisesRegex(ValueError, "Unicode 15"):
                self.run_cli(FLAG, "--data", self.stage, "--output", out)
            self.fit.assert_not_called()
            self.assertFalse(out.exists())
            self.run_cli("--data", self.stage, "--output", out)
            self.assertNotIn(KEY, pub.pub.payload(out / HTML))

    def test_legacy_and_assessed_zero_have_distinct_coverage(self):
        out = self.tmp / "out"
        for stage, status in ((self.legacy, "unavailable"), (self.same, "assessed")):
            with self.subTest(status=status):
                self.run_cli(FLAG, "--data", stage, "--output", out)
                d = pub.pub.payload(out / HTML)[KEY]
                self.assertEqual(d, report(stage))
                self.assertEqual((d["status"], d["leads"]), (status, []))
                self.assertEqual((d["coverage"] or {}).get("assessed_tenders"), 1 if status == "assessed" else None)

    def test_direct_and_sealed_use_same_frozen_stage_not_replaced_original(self):
        expected = report(self.original)
        self.assertNotEqual(expected["leads"], report(self.changed)["leads"])

        def mutate_after_copy(src, dst):
            bundle.copy_release_data(src, dst)
            shutil.copytree(self.changed, src, dirs_exist_ok=True)

        def checked_fit(root):
            self.assertNotEqual(Path(root).resolve(), self.stage.resolve())
            self.assertEqual(report(root), expected)
            return pub.pub.analysis_fixture()

        for target in ("--output", "--release-root"):
            with self.subTest(target=target):
                shutil.copytree(self.original, self.stage, dirs_exist_ok=True)
                dest = self.tmp / target.strip("-")
                if target == "--release-root":
                    old_id, old = publisher.publish_release(self.stage, dest)
                with patch.object(publisher, "copy_release_data", side_effect=mutate_after_copy), \
                        patch.object(publisher, "analyze", side_effect=checked_fit) as fit:
                    self.run_cli(FLAG, "--data", self.stage, target, dest)
                fit.assert_called_once()
                self.assertEqual(report(self.stage), report(self.changed))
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
                self.assertEqual(pub.pub.payload(html)[KEY], expected)

    def test_inconsistent_or_missing_staged_evidence_cannot_overwrite_or_activate(self):
        out, dest = self.tmp / "out", self.tmp / "release"
        old_id, old = publisher.publish_release(self.stage, dest, activate=True)
        pointer = (dest / "active.json").read_bytes()
        out.mkdir()
        (out / HTML).write_bytes(b"untouched")

        for damaged in ("different literal", "missing", "malformed"):
            def copy(src, dst):
                bundle.copy_release_data(self.changed if damaged == "different literal" else src, dst)
                archive = Path(dst) / "official" / OBSERVATIONS_FILE
                if damaged == "missing":
                    archive.unlink()
                elif damaged == "malformed":
                    archive.write_text("{bad", encoding="utf-8")
            for args in (("--output", out), ("--release-root", dest, "--activate")):
                with self.subTest(damaged=damaged, args=args), patch.object(publisher, "copy_release_data", side_effect=copy):
                    self.fit.reset_mock()
                    with self.assertRaises(ValueError):
                        self.run_cli(FLAG, "--data", self.stage, *args)
                    self.fit.assert_not_called()
                    self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, {HTML: b"untouched"})
                    self.assertEqual((dest / "active.json").read_bytes(), pointer)
                    self.assertEqual(list((dest / "editions").iterdir()), [old])
                    bundle.verify_release(old, old_id)

    def test_no_external_report_or_implicit_stage_or_destination(self):
        out, dest = self.tmp / "out", self.tmp / "release"
        for args in (("--data", self.stage), ("--output", out), ("--release-root", dest),
                     ("--data", self.stage, "--output", out, "--release-root", dest),
                     ("--data", self.stage, "--output", out, "external.json"),
                     ("--data", self.stage, "--release-root", dest, "--activate-existing", "f"*64),
                     ("--data", self.stage, "--output", out, "--activate")):
            with self.subTest(args=args), patch.object(publisher, "activate_release") as activate:
                with self.assertRaises(SystemExit) as err:
                    self.run_cli(FLAG, *args)
                self.assertEqual(err.exception.code, 2)
                activate.assert_not_called()
        self.fit.assert_not_called()
        self.assertFalse(out.exists())
        self.assertFalse(dest.exists())
