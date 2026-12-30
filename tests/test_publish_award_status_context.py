"""Private recorded status context is opt-in; it must never alter the financial or scoring outputs."""
from itertools import product
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_award_bid_reference_audit as links
import test_publish_award_contract_period_audit as period
import test_publish_tender_closing_clock_audit as pub
import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from tools.audit_award_status_context import report


FLAG = "--include-award-status-context"
KEY = "award_status_context"
OPTIONS = ((FLAG, KEY, "award_status", report), *links.FLAGS)
RAW = "000000000000000000000000501"


class AwardStatusPublicationTests(unittest.TestCase):
    run_cli = staticmethod(period.AwardPeriodPublicationTests.run_cli)
    dataset = staticmethod(period.AwardPeriodPublicationTests.dataset)

    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.legacy = fx.fixture_base()

        def row(award, bid, amount, label, **extra):
            return {**staging.award_fields(bid, award, amount), "Award Notice Status": label,
                    "Approved Budget of the Contract": "100,000.00", **extra}

        def intake(name, ref):
            return fx.source(name, row("7", "6", "50", "Cancel", **{"Procuring Entity (PE)": "OTHER",
                                                                       "Notice Title": "two\nlines"}),
                             row(ref, "00901", "80,000.00", "Cancel"), row("502", "901", "90,000.00", "Posted"),
                             row("901", "501", "0.00", "Cancel", **{"Award Date": ""}))
        cls.first = intake("first.csv", RAW)
        revised = intake("revised.csv", "00501")
        cls.second = fx.source("second.csv", row("501", "901", "80000", "Posted"))
        a, _ = fx.stage(cls.legacy, cls.first, "a")
        b, _ = fx.stage(cls.legacy, revised, "b")
        cls.original, _ = fx.stage(a, cls.second, "original")
        cls.revised, _ = fx.stage(b, cls.second, "revised")
        posted = fx.source("posted.csv", row("500", "901", "90,000.00", "Posted"))
        cls.posted, _ = fx.stage(cls.legacy, posted, "posted")

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.stage = self.tmp / "stage"
        shutil.copytree(self.original, self.stage)
        self.fit = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: pub.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    def test_enabled_switches_dispatch_without_leaking_status_context(self):
        out = self.tmp / "out"
        with patch.object(publisher, "_load_dashboard_shell", return_value=("", "")), \
                patch.object(publisher, "_publish", return_value=out / period.HTML) as plain, \
                patch.object(publisher, "_publish_audited_dashboard",
                             return_value=(pub.analysis_fixture(), out / period.HTML)) as staged:
            for enabled in product((False, True), repeat=len(OPTIONS)):
                on = [opt for opt, active in zip(OPTIONS, enabled) if active]
                with self.subTest(enabled=enabled):
                    plain.reset_mock()
                    staged.reset_mock()
                    self.run_cli("--data", self.stage, "--output", out, *(opt[0] for opt in on))
                    if on:
                        plain.assert_not_called()
                        staged.assert_called_once()
                        call = staged.call_args
                        self.assertEqual(call.args, (self.stage, out, ("", "")))
                        self.assertEqual({k for k, active in call.kwargs.items() if active}, {opt[2] for opt in on})
                    else:
                        plain.assert_called_once()
                        staged.assert_not_called()

    def test_exact_cli_context_and_unchanged_ranked_artifacts_for_single_and_combined_builds(self):
        expected = {opt[1]: opt[3](self.stage) for opt in OPTIONS}
        cli = Path(publisher.__file__).parent / "tools" / "audit_award_status_context.py"
        run = subprocess.run([sys.executable, "-I", "-B", str(cli), "--stage-dir", str(self.stage)],
                             capture_output=True, check=True, encoding="utf-8", timeout=30)
        self.assertEqual(json.loads(run.stdout), expected[KEY])
        self.assertNotIn("leads", expected[KEY])
        a, b = expected[KEY]["contexts"]
        self.assertEqual((a["case_id"], a["tender_case_id"], b["case_id"], b["tender_case_id"]),
                         ("philgeps:award:501", "philgeps:tender:901", "philgeps:award:901", "philgeps:tender:501"))
        def cells(record):
            return {(r["source_sha256"], r["source_record_number"], r["raw_award_reference"],
                     r["raw_bid_reference"], r["raw_contract_amount"], r["raw_award_notice_status"])
                    for r in record["observations"]}
        self.assertEqual(cells(a), {(sha256(self.first), "2", RAW, "00901", "80,000.00", "Cancel"),
                                    (sha256(self.second), "1", "501", "901", "80000", "Posted")})
        self.assertEqual(cells(b), {(sha256(self.first), "4", "901", "501", "0.00", "Cancel")})
        # Real artifact I/O for the default, the new switch alone/paired with each
        # sibling, all siblings without the new switch, and all switches together.
        all_ids = frozenset(range(len(OPTIONS)))
        choices = {frozenset(), frozenset({0}), all_ids, all_ids - {0}}
        choices.update(frozenset({0, i}) for i in range(1, len(OPTIONS)))
        out, snapshots = self.tmp / "out", set()
        base = self.dataset(None, self.stage)
        for selected in sorted(choices, key=lambda s: (len(s), sorted(s))):
            with self.subTest(selected=sorted(selected)):
                self.run_cli("--data", self.stage, "--output", out, *(OPTIONS[i][0] for i in sorted(selected)))
                html = out / period.HTML
                data = pub.payload(html)
                sid = data.pop("snapshot_id")
                self.assertEqual(data, {**base, **{OPTIONS[i][1]: expected[OPTIONS[i][1]] for i in selected}})
                self.assertEqual(sid, pub.snapshot(data))
                snapshots.add(sid)
                ranked = {p.name: p.read_bytes() for p in out.glob("*.csv")}
                self.assertEqual(len(ranked), 5)
                metrics = staging.json_file(out / "validation.json")
                self.assertEqual(metrics.pop("snapshot_id"), sid)
                if not selected:
                    plain = ranked, metrics
                    self.assertNotIn(RAW.encode("ascii"), html.read_bytes())
                    self.assertNotIn(sha256(self.first).encode("ascii"), html.read_bytes())
                else:
                    self.assertEqual((ranked, metrics), plain)
        self.assertEqual(len(snapshots), len(choices))

    def test_unavailable_legacy_is_not_an_assessed_empty_result(self):
        out = self.tmp / "out"
        for root, status in ((self.legacy, "unavailable"), (self.posted, "assessed")):
            with self.subTest(status=status):
                self.run_cli(FLAG, "--data", root, "--output", out)
                data = pub.payload(out / period.HTML)[KEY]
                self.assertEqual(data, report(root))
                self.assertEqual((data["status"], data["contexts"]), (status, []))
                if root == self.legacy:
                    self.assertIsNone(data["coverage"])
                else:
                    self.assertEqual(data["coverage"]["assessed_awards"], 1)

    def test_same_staged_copy_used_for_fit_and_report_not_replaced_original(self):
        expected = report(self.original)
        for sealed in (False, True):
            with self.subTest(sealed=sealed):
                shutil.copytree(self.original, self.stage, dirs_exist_ok=True)
                dest = self.tmp / ("releases" if sealed else "out")
                if sealed:
                    old_id, old = publisher.publish_release(self.stage, dest)

                def copy_then_mutate(src, dst):
                    bundle.copy_release_data(src, dst)
                    shutil.copytree(self.revised, src, dirs_exist_ok=True)

                def checked_fit(root):
                    self.assertNotEqual(Path(root).resolve(), self.stage.resolve())
                    self.assertEqual(report(root), expected)
                    return pub.analysis_fixture()

                with patch.object(publisher, "copy_release_data", side_effect=copy_then_mutate), \
                        patch.object(publisher, "analyze", side_effect=checked_fit) as fit:
                    self.run_cli(FLAG, "--data", self.stage, "--release-root" if sealed else "--output", dest)
                fit.assert_called_once()
                changed = report(self.stage)
                self.assertEqual(changed["coverage"], expected["coverage"])
                self.assertNotEqual(changed["contexts"], expected["contexts"])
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

    def test_divergent_citations_or_broken_archive_fail_before_fit_or_publication(self):
        dest, out = self.tmp / "releases", self.tmp / "out"
        old_id, old = publisher.publish_release(self.stage, dest, activate=True)
        pointer = (dest / "active.json").read_bytes()
        out.mkdir()
        (out / period.HTML).write_bytes(b"untouched")
        for broken in (False, True):
            def changed_copy(src, dst):
                bundle.copy_release_data(src if broken else self.revised, dst)
                if broken:
                    (Path(dst) / "official" / OBSERVATIONS_FILE).write_text("{bad\n", encoding="utf-8")
            for target in (("--release-root", dest, "--activate"), ("--output", out)):
                with self.subTest(broken=broken, target=target), \
                        patch.object(publisher, "copy_release_data", side_effect=changed_copy):
                    self.fit.reset_mock()
                    with self.assertRaises(ValueError):
                        self.run_cli(FLAG, "--data", self.stage, *target)
                    self.fit.assert_not_called()
                    self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, {period.HTML: b"untouched"})
                    self.assertEqual((dest / "active.json").read_bytes(), pointer)
                    self.assertEqual(list((dest / "editions").iterdir()), [old])
                    bundle.verify_release(old, old_id)

    def test_paths_are_explicit_and_no_foreign_report_is_accepted(self):
        out, root = self.tmp / "out", self.tmp / "releases"
        for args in (("--data", self.stage), ("--output", out), ("--release-root", root),
                     ("--data", self.stage, "--output", out, "--release-root", root),
                     ("--data", self.stage, "--output", out, "external.json"),
                     ("--data", self.stage, "--release-root", root, "--activate-existing", "a" * 64),
                     ("--data", self.stage, "--output", out, "--activate")):
            with self.subTest(args=args), patch.object(publisher, "activate_release") as activate:
                with self.assertRaises(SystemExit) as err:
                    self.run_cli(FLAG, *args)
                self.assertEqual(err.exception.code, 2)
                activate.assert_not_called()
        self.fit.assert_not_called()
        self.assertFalse(root.exists())
        self.assertFalse(out.exists())
