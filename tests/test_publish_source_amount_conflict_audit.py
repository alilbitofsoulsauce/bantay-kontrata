"""A private financial source comparison must be bound to the scored stage, never inferred from rankings."""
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
import test_publish_award_status_context as siblings
import test_publish_award_contract_period_audit as period
import test_publish_tender_closing_clock_audit as pub
import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from tools.audit_source_amount_conflicts import report


FLAG = "--include-source-amount-conflict-audit"
KEY = "source_amount_conflict_audit"
OPTIONS = ((FLAG, KEY, "amount_conflicts", report), *siblings.OPTIONS)
RAW = "000000000000000000000000501"
AMOUNT = " \u20b1 1,000.01 "


class SourceAmountConflictPublicationTests(unittest.TestCase):
    run_cli = staticmethod(period.AwardPeriodPublicationTests.run_cli)
    dataset = staticmethod(period.AwardPeriodPublicationTests.dataset)

    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.legacy = fx.fixture_base()

        def row(bid, award, amount, budget):
            return {**staging.award_fields(bid, award, amount), "Approved Budget of the Contract": budget}

        def intake(name, amount):
            return fx.source(name, staging.source_fields("7", **{"Procuring Entity (PE)": "OTHER",
                                                               "Notice Title": "two\nlines"}),
                             row("00501", RAW, amount, " 1,900.10 "))
        cls.first = intake("first.csv", AMOUNT)
        revised = intake("revised.csv", "1000.01")
        cls.second = fx.source("second.csv", row("501", "501", "1000.02", "1850.10"))
        same = fx.source("same.csv", row("501", "501", "1000.01", "1900.10"))
        a, _ = fx.stage(cls.legacy, cls.first, "a")
        b, _ = fx.stage(cls.legacy, revised, "b")
        cls.original, _ = fx.stage(a, cls.second, "original", "2027Q1")
        cls.revised, _ = fx.stage(b, cls.second, "revised", "2027Q1")
        cls.same, _ = fx.stage(a, same, "same", "2027Q1")

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.stage = self.tmp / "stage"
        shutil.copytree(self.original, self.stage)
        self.fit = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: pub.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    def test_exact_cli_to_dashboard_separate_roles_opt_ins_and_no_ranking_change(self):
        expected = {opt[1]: opt[3](self.stage) for opt in OPTIONS}
        cli = Path(publisher.__file__).parent / "tools" / "audit_source_amount_conflicts.py"
        result = subprocess.run([sys.executable, "-I", "-B", str(cli), "--stage-dir", str(self.stage)],
                                capture_output=True, check=True, encoding="utf-8", timeout=30)
        self.assertEqual(json.loads(result.stdout), expected[KEY])
        by_case = {s["case_id"]: s for s in expected[KEY]["leads"]}
        self.assertEqual(set(by_case), {"philgeps:award:501", "philgeps:tender:501"})
        for kind, field, vals, raw in (
                ("award", "contract_amount_php", ["100001", "100002"], (RAW, AMOUNT, "1000.02")),
                ("tender", "approved_budget_php", ["185010", "190010"], ("00501", " 1,900.10 ", "1850.10"))):
            lead = by_case["philgeps:" + kind + ":501"]
            self.assertEqual((lead["field"], lead["values_centavos"]), (field, vals))
            self.assertCountEqual([(x["source_release"], x["source_sha256"], x["source_record_number"],
                                    x["raw_reference"], x["raw_value"]) for x in lead["observations"]],
                                  [("2026Q4", sha256(self.first), "2", raw[0], raw[1]),
                                   ("2027Q1", sha256(self.second), "1", "501", raw[2])])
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

    def test_legacy_unavailable_and_assessed_zero_remain_distinct(self):
        out = self.tmp / "out"
        for stage, status in ((self.legacy, "unavailable"), (self.same, "assessed")):
            with self.subTest(status=status):
                self.run_cli(FLAG, "--data", stage, "--output", out)
                data = pub.payload(out / period.HTML)[KEY]
                self.assertEqual(data, report(stage))
                self.assertEqual((data["status"], data["leads"]), (status, []))
                if status == "unavailable":
                    self.assertIsNone(data["coverage"])
                else:
                    self.assertEqual(data["coverage"]["assessed_case_fields"], 2)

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
                self.assertEqual([r["values_centavos"] for r in changed["leads"]],
                                 [r["values_centavos"] for r in expected["leads"]])
                self.assertNotEqual(changed["leads"], expected["leads"])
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
        for broken in ("divergent", "missing", "malformed"):
            def changed_copy(src, dst):
                bundle.copy_release_data(self.revised if broken == "divergent" else src, dst)
                archive = Path(dst) / "official" / OBSERVATIONS_FILE
                if broken == "missing":
                    archive.unlink()
                elif broken == "malformed":
                    archive.write_text("{bad\n", encoding="utf-8")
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
