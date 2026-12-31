"""Private direct Award NTP/end publisher: exact frozen synthetic stage, no public artifact."""
from contextlib import redirect_stderr, redirect_stdout
import copy
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

import publish_dashboard as publisher
import release_bundle as bundle
import test_refresh_official as staging
import test_award_ntp_contract_end_chronology_audit as source_fixture
import test_publish_tender_closing_clock_audit as synthetic
from refresh_official import AWARD_FILE, LINE_FILE
from source_observations import OBSERVATIONS_FILE
from tools import audit_award_ntp_contract_end_chronology as cli
from tools.audit_award_ntp_chronology import report as older_report


FLAG = "--include-award-ntp-contract-end-chronology-audit"
KEY = "award_ntp_contract_end_chronology_audit"
OLD = "--include-award-ntp-chronology-audit"
OLD_KEY = "award_ntp_chronology_audit"
HTML = "Bantay_Kontrata_Dashboard.html"
PRIVATE = "SYNTHETIC_FOREIGN_REPORT_OR_PRIOR_OUTPUT_MARKER"


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
            for p in root.rglob("*")}


class PublishAwardNtpContractEndChronologyTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.root
        self.base = self.fx.fixture_base()
        record = source_fixture.record
        d19, d20, d21, d22 = source_fixture.D19, source_fixture.D20, source_fixture.D21, source_fixture.D22
        first = self.fx.source("source-a.csv",
            record("999", d21, d20, **{"Procuring Entity (PE)": "OTHER BUYER",
                                       "Award Title": "outside scope, first\r\nphysical line"}),
            record(" 00610 ", "21/10/2026 8:05 AM", " 20/10/2026 ", bid=" 00610 "),
            record("610", d21, d20, bid="610"),
            record("611", d21, ""),  # merged dates alone do not qualify
            record("612", d19, d22, **{"Award Date": d21}),  # older NTP-before-Award flag only
            record("613", d21, d20, status="Cancel"),
            record("614", d20, d20))
        other = self.fx.source("source-b.csv", record("611", "", d20))
        a, _ = self.fx.stage(self.base, first, "first", "2026Q4")
        b, _ = self.fx.stage(a, other, "second", "2027Q1")
        self.stage, _ = self.fx.stage(b, first, "relabelled-first", "2027Q2")
        self.expected = cli.report(self.stage)
        self.out = self.root / "private-review"
        self.fit = self.enterContext(patch.object(publisher, "analyze",
                                                  side_effect=lambda _: self.analysis()))
        self.assemble = self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    @staticmethod
    def analysis():
        value = synthetic.analysis_fixture()
        value["tender"]["eval"].at[0, "bid_reference"] = "610"
        return value

    def dataset(self, _, data_dir):
        return {
            "award": {"records": [{"record_id": "A-1", "anomaly_score": 0.85}]},
            "tender": {"records": [{"bid_reference": "610", "anomaly_score": 0.7}]},
            "projects": [], "dpwh": {"metrics": {"n_flags": 0}}, "evidence_cases": [],
            "model_inputs": bundle.model_inputs(data_dir, publisher.ROOT),
        }

    def run_cli(self, *args):
        with patch.object(sys, "argv", ["publish_dashboard.py", *map(str, args)]), \
                redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            publisher.main()

    def publish_private(self, *, data=None, output=None):
        self.run_cli(FLAG, "--data", self.stage if data is None else data,
                     "--output", self.out if output is None else output)

    def artifact_parity(self, ordinary, private, *, key=KEY, expected=None):
        a, b = tree(ordinary), tree(private)
        self.assertEqual(set(a), set(b))
        self.assertEqual(len(a), 7)
        ranks = {name: body for name, body in a.items() if name.endswith(".csv")}
        self.assertEqual(len(ranks), 5)
        self.assertEqual(ranks, {name: b[name] for name in ranks})
        base, result = synthetic.payload(ordinary / HTML), synthetic.payload(private / HTML)
        self.assertNotIn(key, base)
        self.assertEqual(result.pop(key), self.expected if expected is None else expected)
        a_id, b_id = base.pop("snapshot_id"), result.pop("snapshot_id")
        self.assertNotEqual(a_id, b_id)
        self.assertEqual(base, result)
        self.assertEqual(a_id, synthetic.snapshot(base))
        self.assertEqual(b_id, synthetic.snapshot({**result, key: self.expected if expected is None else expected}))
        a_metrics, b_metrics = json.loads(a["validation.json"]), json.loads(b["validation.json"])
        self.assertEqual((a_metrics.pop("snapshot_id"), b_metrics.pop("snapshot_id")), (a_id, b_id))
        self.assertEqual(a_metrics, b_metrics)
        return a, b

    def test_actual_direct_private_report_exact_source_case_and_stock_legacy_artifacts(self):
        # A superficially valid foreign JSON is not a data source for this
        # private report. It is not among the explicitly copied scoring inputs.
        injected = copy.deepcopy(self.expected)
        injected["leads"][0]["observations"][0]["raw_contract_end_date"] = PRIVATE
        (self.stage / f"{KEY}.json").write_text(json.dumps(injected), encoding="utf-8")
        before = tree(self.stage)
        ordinary = self.root / "ordinary"
        self.run_cli("--data", self.stage, "--output", ordinary)
        self.publish_private()
        original, private = self.artifact_parity(ordinary, self.out)
        snapshot = synthetic.payload(self.out / HTML)
        lead, = snapshot[KEY]["leads"]
        self.assertEqual((lead["case_id"], lead["tender_case_id"]),
                         ("philgeps:award:610", "philgeps:tender:610"))
        self.assertEqual((lead["notice_to_proceed_date"], lead["contract_end_date"]),
                         ("2026-10-21", "2026-10-20"))
        self.assertEqual([(o["source_release"], o["source_record_number"]) for o in lead["observations"]],
                         [(q, n) for q in ("2026Q4", "2027Q2") for n in ("2", "3")])
        self.assertNotIn(PRIVATE.encode(), private[HTML])
        self.assertNotIn(source_fixture.PRIVATE.encode(), private[HTML])
        self.assertEqual([r["record_id"] for r in snapshot["award"]["records"]], ["A-1"])
        self.assertEqual([r["bid_reference"] for r in snapshot["tender"]["records"]], ["610"])

        # An unrelated established audit still acts as before, with or without
        # its accepted prior abbreviation; it never enables this new report.
        old_out, short_out = self.root / "prior-option", self.root / "prior-short-option"
        self.run_cli(OLD, "--data", self.stage, "--output", old_out)
        self.run_cli("--include-award-ntp-chronology", "--data", self.stage, "--output", short_out)
        prior = older_report(self.stage)
        self.assertEqual([l["case_id"] for l in prior["leads"]], ["philgeps:award:612"])
        self.artifact_parity(ordinary, old_out, key=OLD_KEY, expected=prior)
        self.assertEqual(tree(old_out), tree(short_out))
        self.assertNotIn(KEY, synthetic.payload(old_out / HTML))

        # The old option is still compatible with ordinary sealed publication.
        prior_root = self.root / "old-sealed"
        self.run_cli(OLD, "--data", self.stage, "--release-root", prior_root, "--activate")
        edition, rid, _ = bundle.active_release(prior_root)
        payload = synthetic.payload(edition / bundle.DASHBOARD_PATH)
        self.assertEqual(payload[OLD_KEY], prior)
        self.assertNotIn(KEY, payload)
        self.assertEqual(bundle.verify_release(edition, rid)["snapshot_id"], payload["snapshot_id"])
        self.run_cli("--data", self.stage, "--output", ordinary)
        self.assertEqual(tree(ordinary), original)
        self.assertEqual(tree(self.stage), before)

    def test_new_flag_requires_exact_unique_direct_options_and_no_other_audit_or_release(self):
        groups = ([FLAG], ["--data", self.stage], ["--output", self.out])
        sentinel_root = self.root / "prior-release"
        sentinel_root.mkdir()
        (sentinel_root / "active.json").write_bytes(b'{"opaque":"existing private pointer"}')
        before = tree(sentinel_root), tree(self.stage)
        # Without the flag this is ordinary publication, not an invalid
        # private request. Leaving off either required explicit path is invalid.
        for i in range(1, len(groups)):
            with self.subTest(omitted=groups[i][0]), self.assertRaises(SystemExit) as err:
                self.run_cli(*(item for n, group in enumerate(groups) if n != i for item in group))
            self.assertEqual(err.exception.code, 2)
        for group in groups:
            with self.subTest(duplicate=group[0]), self.assertRaises(SystemExit) as err:
                self.run_cli(*(x for g in groups for x in g), *group)
            self.assertEqual(err.exception.code, 2)
        for short in ("--include-award-ntp-contract-end-chronology", "--dat", "--out"):
            full = FLAG if short.startswith("--include") else "--data" if short == "--dat" else "--output"
            args = [short if x == full else x for g in groups for x in g]
            with self.subTest(abbreviated=short), self.assertRaises(SystemExit) as err:
                self.run_cli(*args)
            self.assertEqual(err.exception.code, 2)
        other_flags = (
            "--include-tender-clock-audit", "--include-tender-closing-date-audit",
            "--include-award-contract-period-audit", "--include-source-amount-syntax-audit",
            "--include-source-amount-conflict-audit", "--include-awardee-name-conflict-audit",
            "--include-tender-procurement-mode-audit", "--include-tender-line-item-quantity-audit",
            "--include-tender-line-item-budget-audit", "--include-tender-line-item-notice-budget-audit",
            OLD, "--include-award-publication-chronology-audit", "--include-tender-notice-order-audit",
            "--include-award-tender-chronology-audit", "--include-award-notice-budget-audit",
            "--include-award-bid-reference-audit", "--include-award-status-context",
            "--include-dpwh-release-completion-chronology-audit",
        )
        extras = [(flag,) for flag in other_flags] + [
            ("--release-root", sentinel_root), ("--release-root", sentinel_root, "--activate"),
            ("--release-root", sentinel_root, "--activate-existing", "a" * 64),
            ("--activate",), ("--activate-existing", "a" * 64),
            ("--dpwh-original", self.stage / "fake-original.csv"),
            ("--dpwh-source-release-root", sentinel_root), ("--dpwh-source-release-id", "a" * 64),
        ]
        for extra in extras:
            with self.subTest(extra=extra[0]), self.assertRaises(SystemExit) as err:
                self.run_cli(FLAG, "--data", self.stage, "--output", self.out, *extra)
            self.assertEqual(err.exception.code, 2)
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())
        self.assertEqual((tree(sentinel_root), tree(self.stage)), before)

    def test_destination_must_be_new_local_existing_parent_and_outside_input(self):
        occupied, empty = self.root / "occupied", self.root / "already-existing-empty"
        occupied.mkdir()
        (occupied / HTML).write_bytes(PRIVATE.encode())
        empty.mkdir()
        before = tree(occupied), tree(empty), tree(self.stage)
        for target in (occupied, empty, self.stage / "private", self.root / "missing-parent" / "out"):
            with self.subTest(destination=target.name), self.assertRaises((ValueError, SystemExit)):
                self.publish_private(output=target)
            self.fit.assert_not_called()
            self.assertEqual((tree(occupied), tree(empty), tree(self.stage)), before)
        self.assertFalse((self.stage / "private").exists())
        self.assertFalse((self.root / "missing-parent").exists())

        nested = self.root / "nested"
        nested.mkdir()
        for data, output in ((nested / ".." / self.stage.name, self.out),
                             (self.stage, nested / ".." / self.out.name)):
            with self.assertRaises(SystemExit) as err:
                self.publish_private(data=data, output=output)
            self.assertEqual(err.exception.code, 2)

        # Test repository protection on a disposable code root. No accidental
        # failed-negative write can put a private report in the real checkout.
        fake_repo = self.root / "fake-checkout"
        fake_repo.mkdir()
        for name in ("dashboard_template.html", "review_workflow.js", *bundle.MODEL_SOURCES):
            shutil.copyfile(publisher.ROOT / name, fake_repo / name)
        protected = fake_repo / "new-private-output"
        prior = tree(fake_repo)
        with patch.object(publisher, "ROOT", fake_repo), self.assertRaises((ValueError, SystemExit)):
            self.publish_private(output=protected)
        self.assertFalse(protected.exists())
        self.assertEqual(tree(fake_repo), prior)
        self.fit.assert_not_called()

    def test_reparse_source_or_output_parent_cannot_redirect_private_artifacts(self):
        data_alias = self.root / "data-alias"
        parent = self.root / "destination-parent"
        parent.mkdir()
        output_alias = self.root / "output-parent-alias"
        try:
            data_alias.symlink_to(self.stage, target_is_directory=True)
            output_alias.symlink_to(parent, target_is_directory=True)
        except (OSError, NotImplementedError) as err:
            self.skipTest("Local directory symlinks unavailable: " + type(err).__name__)
        before = tree(self.stage), tree(parent)
        for data, output in ((data_alias, self.out), (self.stage, output_alias / "new-review")):
            with self.assertRaises((ValueError, SystemExit)):
                self.publish_private(data=data, output=output)
            self.fit.assert_not_called()
            self.assertFalse(self.out.exists())
            self.assertEqual((tree(self.stage), tree(parent)), before)
        # A copied-name path may not silently disappear from release_data_paths
        # simply because it resolves to no regular file.
        directory = self.stage / "official" / "not-a-file.json"
        directory.mkdir()
        try:
            with self.assertRaises(ValueError):
                self.publish_private()
            self.fit.assert_not_called()
            self.assertFalse(self.out.exists())
        finally:
            directory.rmdir()
        dangling = self.stage / "official" / "dangling.json"
        dangling.symlink_to(self.root / "missing-candidate")
        try:
            with self.assertRaises(ValueError):
                self.publish_private()
            self.fit.assert_not_called()
            self.assertFalse(self.out.exists())
        finally:
            dangling.unlink()
        self.assertEqual((tree(self.stage), tree(parent)), before)

    def raw_variant(self, path):
        original = path.read_bytes()
        if b"\r\n" in original:
            changed = original.replace(b"\r\n", b"\n")
        else:
            changed = original.replace(b"\n", b"\r\n")
        self.assertNotEqual(original, changed)
        norm = lambda content: content.decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(norm(original), norm(changed))
        return original, changed

    def test_raw_archive_and_merged_csv_digest_drift_pre_copy_or_on_actual_copy_stops_before_fit(self):
        before = tree(self.stage)
        for filename in (OBSERVATIONS_FILE, LINE_FILE):
            original_path = self.stage / "official" / filename
            original, altered = self.raw_variant(original_path)
            # Prove the dangerous false sense of equality: the actual report
            # and model's normalized text digest remain equal despite raw drift.
            previous_model = bundle.model_inputs(self.stage, publisher.ROOT)
            original_path.write_bytes(altered)
            self.assertEqual(cli.report(self.stage), self.expected)
            self.assertEqual(bundle.model_inputs(self.stage, publisher.ROOT), previous_model)
            original_path.write_bytes(original)
            for where in ("explicit-stage-before-copy", "copied-stage"):
                with self.subTest(filename=filename, phase=where):
                    def frozen_copy(src, dst):
                        if where == "explicit-stage-before-copy":
                            original_path.write_bytes(altered)
                        bundle.copy_release_data(src, dst)
                        if where == "copied-stage":
                            (Path(dst) / "official" / filename).write_bytes(altered)
                    try:
                        with patch.object(publisher, "copy_release_data", side_effect=frozen_copy), \
                                self.assertRaises(ValueError):
                            self.publish_private()
                        self.fit.assert_not_called()
                        self.assertFalse(self.out.exists())
                    finally:
                        original_path.write_bytes(original)
                    self.assertEqual(tree(self.stage), before)

    def test_inventory_add_remove_or_report_read_drift_is_not_a_same_stage_copy(self):
        before = tree(self.stage)
        for operation in ("add", "remove"):
            with self.subTest(operation=operation):
                def changed_copy(src, dst):
                    bundle.copy_release_data(src, dst)
                    if operation == "add":
                        (Path(dst) / "official" / "additional-model-input.json").write_bytes(b"{}")
                    else:
                        (Path(dst) / "tagum_dpwh.csv").unlink()
                with patch.object(publisher, "copy_release_data", side_effect=changed_copy), \
                        self.assertRaises(ValueError):
                    self.publish_private()
                self.fit.assert_not_called()
                self.assertFalse(self.out.exists())

        archive = self.stage / "official" / OBSERVATIONS_FILE
        raw, changed = self.raw_variant(archive)
        real_report = cli.report
        def report_then_drift(root):
            value = real_report(root)
            if Path(root) == self.stage:
                archive.write_bytes(changed)
            return value
        try:
            with patch.object(cli, "report", side_effect=report_then_drift) as report_call, \
                    self.assertRaises(ValueError):
                self.publish_private()
            report_call.assert_called()
            self.fit.assert_not_called()
            self.assertFalse(self.out.exists())
        finally:
            archive.write_bytes(raw)
        self.assertEqual(tree(self.stage), before)

        # Even with identical file inventory, refuse a different source report
        # from the scoring copy before any fitting or artifact write.
        def inconsistent_report(root):
            value = real_report(root)
            if Path(root) != self.stage:
                value["leads"][0]["observations"][0]["raw_contract_end_date"] = PRIVATE
            return value
        with patch.object(cli, "report", side_effect=inconsistent_report) as report_call, \
                self.assertRaises(ValueError):
            self.publish_private()
        self.assertEqual(report_call.call_count, 2)
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_only_verified_frozen_copy_is_used_after_successful_copy(self):
        archive = self.stage / "official" / OBSERVATIONS_FILE
        raw = archive.read_bytes()
        baseline = tree(self.stage)
        captured = {}
        def copy_and_change_live(src, dst):
            bundle.copy_release_data(src, dst)
            captured["root"] = Path(dst)
            archive.write_bytes(b"not a valid observation archive anymore\n")
        def score(root):
            self.assertEqual(Path(root), captured["root"])
            self.assertNotEqual(Path(root).resolve(), self.stage.resolve())
            self.assertEqual((Path(root) / "official" / OBSERVATIONS_FILE).read_bytes(), raw)
            self.assertEqual(cli.report(root), self.expected)
            return self.analysis()
        try:
            with patch.object(publisher, "copy_release_data", side_effect=copy_and_change_live), \
                    patch.object(publisher, "analyze", side_effect=score) as called:
                self.publish_private()
            called.assert_called_once()
            self.assertEqual(synthetic.payload(self.out / HTML)[KEY], self.expected)
            self.assertNotEqual(archive.read_bytes(), raw)
        finally:
            archive.write_bytes(raw)
        self.assertEqual(tree(self.stage), baseline)

    def test_postfit_and_dataset_assembly_mutations_prevent_private_output(self):
        before = tree(self.stage)
        for phase, filename in (("fit", OBSERVATIONS_FILE), ("assemble", LINE_FILE)):
            with self.subTest(phase=phase):
                def fit(root):
                    if phase == "fit":
                        path = Path(root) / "official" / filename
                        path.write_bytes(self.raw_variant(path)[1])
                    return self.analysis()
                def assembled(analysis, root):
                    if phase == "assemble":
                        path = Path(root) / "official" / filename
                        path.write_bytes(self.raw_variant(path)[1])
                    return self.dataset(analysis, root)
                with patch.object(publisher, "analyze", side_effect=fit) as called, \
                        patch.object(publisher, "dashboard_data", side_effect=assembled), \
                        self.assertRaises(ValueError):
                    self.publish_private()
                called.assert_called_once()
                self.assertFalse(self.out.exists())
                self.assertEqual(tree(self.stage), before)

    def test_copied_raw_drift_during_real_scratch_render_never_reserves_private_output(self):
        before = tree(self.stage)
        render = publisher._publish
        for filename in (OBSERVATIONS_FILE, LINE_FILE):
            with self.subTest(changed=filename):
                done = []
                def render_then_drift(analysis, output, data_dir, shell, **kwargs):
                    dashboard = render(analysis, output, data_dir, shell, **kwargs)
                    self.assertTrue(dashboard.is_file())
                    self.assertEqual(len(tree(Path(output))), 7)
                    self.assertEqual(synthetic.payload(dashboard)[KEY], self.expected)
                    self.assertNotEqual(Path(data_dir).resolve(), self.stage.resolve())
                    path = Path(data_dir) / "official" / filename
                    path.write_bytes(self.raw_variant(path)[1])
                    done.append(True)
                    return dashboard
                with patch.object(publisher, "_publish", side_effect=render_then_drift), \
                        self.assertRaises(ValueError):
                    self.publish_private()
                self.assertEqual(done, [True])
                self.assertFalse(self.out.exists())
                self.assertEqual(tree(self.stage), before)

    def test_unverified_foreign_report_rejected_in_public_and_private_dataset_paths(self):
        foreign = copy.deepcopy(self.expected)
        foreign["leads"][0]["observations"][0]["raw_award_reference"] = PRIVATE
        with self.assertRaises(ValueError):
            publisher.publish(self.analysis(), self.out, self.stage,
                              dataset={**self.dataset(None, self.stage), KEY: foreign})
        self.assertFalse(self.out.exists())
        with patch.object(publisher, "dashboard_data",
                          side_effect=lambda analysis, root: {**self.dataset(analysis, root), KEY: foreign}):
            for args in ((FLAG, "--data", self.stage, "--output", self.out),
                         ("--data", self.stage, "--output", self.out)):
                with self.subTest(args=args[0]), self.assertRaises(ValueError):
                    self.run_cli(*args)
                self.assertFalse(self.out.exists())

    def test_legacy_unavailable_report_explicit_and_damaged_versioned_stage_stops_before_fit(self):
        expected = cli.report(self.base)
        self.assertEqual((expected["status"], expected["coverage"], expected["leads"]),
                         ("unavailable", None, []))
        local_private, plain = self.root / "legacy-private", self.root / "legacy-default"
        self.publish_private(data=self.base, output=local_private)
        self.run_cli("--data", self.base, "--output", plain)
        self.artifact_parity(plain, local_private, expected=expected)
        self.fit.reset_mock()
        archive = self.stage / "official" / OBSERVATIONS_FILE
        original = archive.read_bytes()
        try:
            for invalid in (None, b'{"duplicate":1,"duplicate":2}\n'):
                if invalid is None:
                    archive.unlink()
                else:
                    archive.write_bytes(invalid)
                before = tree(self.stage)
                with self.assertRaises(ValueError):
                    self.publish_private()
                self.fit.assert_not_called()
                self.assertFalse(self.out.exists())
                self.assertEqual(tree(self.stage), before)
                archive.write_bytes(original)
        finally:
            archive.write_bytes(original)

    def test_partial_render_error_and_late_exclusive_destination_collision_preserve_existing(self):
        before = tree(self.stage)
        def write_then_fail(analysis, output, data_dir, shell, **kwargs):
            (Path(output) / HTML).write_bytes(b"partial synthetic content")
            raise OSError("simulated artifact failure")
        with patch.object(publisher, "_publish", side_effect=write_then_fail), self.assertRaises(OSError):
            self.publish_private()
        self.assertFalse(self.out.exists())
        self.assertEqual(tree(self.stage), before)

        def competing_dest(_):
            self.out.mkdir()
            (self.out / "previous-notes.txt").write_bytes(PRIVATE.encode())
            return self.analysis()
        with patch.object(publisher, "analyze", side_effect=competing_dest), \
                self.assertRaises((OSError, ValueError)):
            self.publish_private()
        self.assertEqual(tree(self.out), {"previous-notes.txt": PRIVATE.encode()})
        self.assertEqual(tree(self.stage), before)

        parent = self.root / "stable-parent"
        parent.mkdir()
        (parent / "first.txt").write_bytes(b"prior parent")
        moved = self.root / "retained-old-parent"
        destination = parent / "fresh-output"
        def replace_parent(_):
            parent.rename(moved)
            parent.mkdir()
            (parent / "second.txt").write_bytes(b"new parent")
            return self.analysis()
        with patch.object(publisher, "analyze", side_effect=replace_parent), \
                self.assertRaises((ValueError, OSError)):
            self.publish_private(output=destination)
        self.assertFalse(destination.exists())
        self.assertEqual(tree(parent), {"second.txt": b"new parent"})
        self.assertEqual(tree(moved), {"first.txt": b"prior parent"})
        self.assertEqual(tree(self.stage), before)


if __name__ == "__main__":
    unittest.main()
