"""Publication guardrails for private, same-award recorded name comparisons."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_source_amount_conflict_audit as money
import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from tools.audit_awardee_name_conflicts import report


KEY = "awardee_name_conflict_audit"
FLAG = "--include-awardee-name-conflict-audit"
FIRST = "  North Mill Trading  "
SECOND = "South Reed Works"
REF = " 00610 "


class AwardeeNamePublicationTests(unittest.TestCase):
    run_cli = staticmethod(money.SourceAmountConflictPublicationTests.run_cli)
    dataset = staticmethod(money.SourceAmountConflictPublicationTests.dataset)

    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.legacy = fx.fixture_base()

        def row(ref, name):
            return dict(staging.award_fields("610", ref, "501"), **{"Awardee Organization Name": name})

        def first(file, name):
            return fx.source(file, staging.source_fields("4", **{
                "Procuring Entity (PE)": "OTHER", "Notice Title": "two\nlines"}),
                row(REF, name), row("611", "Another Lot"))
        cls.first = first("first.csv", FIRST)
        cls.second = fx.source("second.csv", row("610", SECOND), row("611", "Another Lot"))
        a, _ = fx.stage(cls.legacy, cls.first, "a")
        b, _ = fx.stage(cls.legacy, first("revised.csv", "North, Mill Trading"), "b")
        cls.original, _ = fx.stage(a, cls.second, "original", "2027Q1")
        cls.revised, _ = fx.stage(b, cls.second, "revised", "2027Q1")
        same = fx.source("same.csv", row("610", "North, Mill Trading"), row("611", "Another Lot"))
        cls.same, _ = fx.stage(a, same, "same", "2027Q1")

    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.stage = self.tmp / "stage"
        shutil.copytree(self.original, self.stage)
        self.fit = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: money.pub.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    def test_private_flag_exact_source_rows_independent_switches_rankings_unchanged(self):
        expected = report(self.stage)
        lead, = expected["leads"]
        self.assertEqual((lead["case_id"], lead["field"], lead["comparison_keys"]),
                         ("philgeps:award:610", "awardee", ["north mill trading", "south reed works"]))
        self.assertCountEqual([(o["source_release"], o["source_sha256"], o["source_record_number"],
                                o["raw_award_reference"], o["raw_awardee"]) for o in lead["observations"]],
                              [("2026Q4", sha256(self.first), "2", REF, FIRST),
                               ("2027Q1", sha256(self.second), "1", "610", SECOND)])
        options = [(FLAG, KEY, expected), *((f, k, fn(self.stage)) for f, k, _, fn in money.OPTIONS)]
        all_ids = tuple(range(len(options)))
        choices = [(), (0,), *((0, i) for i in all_ids[1:]), all_ids[1:], all_ids]
        ids = set()
        out = self.tmp / "out"
        for selected in choices:
            with self.subTest(selected=selected):
                self.run_cli("--data", self.stage, "--output", out, *(options[i][0] for i in selected))
                html = out / money.period.HTML
                data = money.pub.payload(html)
                sid = data.pop("snapshot_id")
                self.assertEqual(data, {**self.dataset(None, self.stage), **{options[i][1]: options[i][2] for i in selected}})
                self.assertEqual(sid, money.pub.snapshot(data))
                ids.add(sid)
                ranked = {p.name: p.read_bytes() for p in out.glob("*.csv")}
                self.assertEqual(len(ranked), 5)
                metrics = staging.json_file(out / "validation.json")
                self.assertEqual(metrics.pop("snapshot_id"), sid)
                if not selected:
                    baseline = ranked, metrics
                    self.assertNotIn(FIRST.encode("ascii"), html.read_bytes())
                    self.assertNotIn(sha256(self.first).encode("ascii"), html.read_bytes())
                else:
                    self.assertEqual((ranked, metrics), baseline)
        self.assertEqual(len(ids), len(choices))

    def test_legacy_unavailable_and_assessed_equal(self):
        out = self.tmp / "out"
        for stage, status in ((self.legacy, "unavailable"), (self.same, "assessed")):
            with self.subTest(status=status):
                self.run_cli(FLAG, "--data", stage, "--output", out)
                data = money.pub.payload(out / money.period.HTML)[KEY]
                self.assertEqual(data, report(stage))
                self.assertEqual((data["status"], data["leads"]), (status, []))
                if status == "unavailable":
                    self.assertIsNone(data["coverage"])
                else:
                    self.assertEqual(data["coverage"]["assessed_awards"], 2)

    def test_frozen_private_direct_and_sealed_stage_not_replaced_original(self):
        expected = report(self.original)
        changed = report(self.revised)
        self.assertEqual(changed["coverage"], expected["coverage"])
        self.assertEqual(changed["leads"][0]["comparison_keys"], expected["leads"][0]["comparison_keys"])
        self.assertNotEqual(changed["leads"][0]["observations"], expected["leads"][0]["observations"])

        def mutate_after_copy(src, dst):
            bundle.copy_release_data(src, dst)
            shutil.copytree(self.revised, src, dirs_exist_ok=True)

        def checked_fit(root):
            self.assertNotEqual(Path(root).resolve(), self.stage.resolve())
            self.assertEqual(report(root), expected)
            return money.pub.analysis_fixture()

        for destflag in ("--output", "--release-root"):
            with self.subTest(dest=destflag):
                shutil.copytree(self.original, self.stage, dirs_exist_ok=True)
                dest = self.tmp / destflag.strip("-")
                sealed = destflag == "--release-root"
                if sealed:
                    old_id, old = publisher.publish_release(self.stage, dest)
                with patch.object(publisher, "copy_release_data", side_effect=mutate_after_copy), \
                        patch.object(publisher, "analyze", side_effect=checked_fit) as fit:
                    self.run_cli(FLAG, "--data", self.stage, destflag, dest)
                fit.assert_called_once()
                self.assertEqual(report(self.stage), changed)
                if sealed:
                    new, = (p for p in (dest / "editions").iterdir() if p != old)
                    self.assertEqual(report(new / "data"), expected)
                    self.assertEqual(bundle.verify_release(new, new.name)["model_input_id"],
                                     bundle.verify_release(old, old_id)["model_input_id"])
                    self.assertEqual((new / bundle.CASE_INDEX_NAME).read_bytes(), (old / bundle.CASE_INDEX_NAME).read_bytes())
                    self.assertFalse((dest / "active.json").exists())
                    html = new / bundle.DASHBOARD_PATH
                else:
                    html = dest / money.period.HTML
                self.assertEqual(money.pub.payload(html)[KEY], expected)

    def test_divergent_citations_missing_or_malformed_after_copy_never_publish(self):
        dest, out = self.tmp / "releases", self.tmp / "out"
        old_id, old = publisher.publish_release(self.stage, dest, activate=True)
        pointer = (dest / "active.json").read_bytes()
        out.mkdir()
        (out / money.period.HTML).write_bytes(b"untouched")
        for broken in ("divergent raw names", "missing", "malformed"):
            def changed_copy(src, dst):
                bundle.copy_release_data(self.revised if broken == "divergent raw names" else src, dst)
                archive = Path(dst) / "official" / OBSERVATIONS_FILE
                if broken == "missing":
                    archive.unlink()
                elif broken == "malformed":
                    archive.write_bytes(b"{bad\n")
            for args in (("--output", out), ("--release-root", dest, "--activate")):
                with self.subTest(broken=broken, args=args), patch.object(publisher, "copy_release_data", side_effect=changed_copy):
                    self.fit.reset_mock()
                    with self.assertRaises(ValueError):
                        self.run_cli(FLAG, "--data", self.stage, *args)
                    self.fit.assert_not_called()
                    self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, {money.period.HTML: b"untouched"})
                    self.assertEqual((dest / "active.json").read_bytes(), pointer)
                    self.assertEqual(list((dest / "editions").iterdir()), [old])
                    bundle.verify_release(old, old_id)

    def test_unicode_version_mismatch_fails_closed_only_for_the_name_comparison(self):
        # The browser reproduces comparison keys using pinned Unicode data. A
        # different producer could silently omit names the browser would flag.
        out, dest = self.tmp / "out", self.tmp / "releases"
        with patch("unicodedata.unidata_version", "99.0.0"):
            self.run_cli("--data", self.stage, "--output", out)
            previous = {p.name: p.read_bytes() for p in out.iterdir()}
            self.fit.reset_mock()
            for destflag, path in (("--output", out), ("--release-root", dest)):
                with self.subTest(destflag=destflag), self.assertRaisesRegex(ValueError, "Unicode 15.0.0"):
                    self.run_cli(FLAG, "--data", self.stage, destflag, path)
            self.fit.assert_not_called()
            self.assertFalse(dest.exists())
            self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, previous)

    def test_explicit_stage_destination_and_no_external_report(self):
        out, dest = self.tmp / "out", self.tmp / "releases"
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
