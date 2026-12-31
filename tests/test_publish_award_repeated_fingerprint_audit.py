"""Private repeated Award fingerprint publication on an actual synthetic refresh stage."""
from contextlib import redirect_stderr, redirect_stdout
import copy
import hashlib
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import publish_dashboard as publisher
import release_bundle as bundle
import test_refresh_official as staging
import test_award_repeated_fingerprints_cli as fixture
import test_publish_tender_closing_clock_audit as synthetic
from refresh_official import COLUMNS, LINE_FILE
from source_observations import OBSERVATIONS_FILE, sha256
from tools import audit_award_repeated_fingerprints as cli
from tools import audit_award_ntp_contract_end_chronology as old_cli
from tools import audit_award_ntp_chronology as legacy_cli


FLAG = "--include-award-repeated-fingerprint-audit"
KEY = "award_repeated_fingerprint_audit"
BINDING = "award_repeated_fingerprint_binding"
OLD_FLAG = "--include-award-ntp-contract-end-chronology-audit"
OLD_KEY = "award_ntp_contract_end_chronology_audit"
LEGACY_FLAG = "--include-award-ntp-chronology-audit"
LEGACY_KEY = "award_ntp_chronology_audit"
PROV = "official/provenance.json"
ARCHIVE = "official/" + OBSERVATIONS_FILE
MERGED = "official/" + LINE_FILE
HTML = "Bantay_Kontrata_Dashboard.html"
FOREIGN = "FOREIGN_PRIVATE_SYNTHETIC_OBJECT_NOT_SOURCE_EVIDENCE"


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
            for p in root.rglob("*")}


def raw_variant(path):
    original = path.read_bytes()
    altered = (original.replace(b"\r\n", b"\n") if b"\r\n" in original else
               original.replace(b"\n", b"\r\n"))
    if altered == original:
        raise AssertionError("fixture needs an actual byte change")
    normalize = lambda data: data.decode("utf-8").replace("\r\n", "\n")
    if normalize(altered) != normalize(original):
        raise AssertionError("fixture must preserve normalized text")
    return original, altered


class PublishAwardRepeatedFingerprintTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.root
        self.base = self.fx.fixture_base()
        row = fixture.record
        self.a = self.fx.source("a-private-input.csv",
            row("999", bid="999", title=fixture.HIDDEN + "\r\nprior physical row",
                **{"Procuring Entity (PE)": "OTHER BUYER"}),
            row(" 00601 "), row("602"), row("601"), row("701", bid="710", title=fixture.HIDDEN),
            row("801", bid="810", title=fixture.HIDDEN, status="Cancel"),
            fixture.tender_only(row("")))
        self.b = self.fx.source("b-private-input.csv", row("702", bid="710", title=fixture.HIDDEN))
        first, _ = self.fx.stage(self.base, self.a, "first-stage", "2026Q4")
        second, _ = self.fx.stage(first, self.b, "second-stage", "2027Q1")
        self.stage, _ = self.fx.stage(second, self.a, "aliased-stage", "2027Q2")
        # Use valid CRLF transport for the two actual staged proof files.
        # The raw hashes then visibly differ from normalized model text hashes.
        for name in (PROV, ARCHIVE):
            path = self.stage / name
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.expected = cli.report(self.stage)
        self.out = self.root / "private-view"
        self.fit = self.enterContext(patch.object(publisher, "analyze",
            side_effect=lambda _: self.analysis()))
        self.assemble = self.enterContext(patch.object(publisher, "dashboard_data",
            side_effect=self.dataset))

    @staticmethod
    def analysis():
        result = synthetic.analysis_fixture()
        result["tender"]["eval"].at[0, "bid_reference"] = "610"
        return result

    def dataset(self, analysis, root):
        # Exactly one member is in the scored Award table. The raw evidence
        # is allowed to include the other typed Award; never invent a score,
        # row or note target solely from a source reference.
        return {
            "award": {"records": [{"record_id": "A-1", "official_award_reference": "601",
                                  "anomaly_score": 0.85}]},
            "tender": {"records": [{"bid_reference": "610", "anomaly_score": 0.7}]},
            "projects": [], "dpwh": {"metrics": {"n_flags": 0}}, "evidence_cases": [],
            "model_inputs": bundle.model_inputs(root, publisher.ROOT),
        }

    def expected_binding(self, stage=None):
        stage = self.stage if stage is None else stage
        manifest = staging.json_file(stage / PROV)
        editions = []
        for e in sorted(manifest["files"], key=lambda x: (x["release"], x["source_sha256"])):
            editions.append({
                "release": e["release"], "source_sha256": e["source_sha256"],
                "value_origin": e.get("value_origin", "legacy_csv_projection"),
                "retained_rows": e["count"]["tagum_line_item_rows"],
                "national_records": e["count"].get("national_records"),
                "raw_field_count": e.get("raw_field_count"),
                "unavailable_optional_fields": e.get("unavailable_optional_fields"),
                "observed_at": e.get("observed_at"),
            })
        text_sha = lambda p: hashlib.sha256(p.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
        return {
            "schema": "award-repeated-fingerprint-binding/v1",
            "provenance_sha256": sha256(stage / PROV),
            "observation_sha256": sha256(stage / ARCHIVE),
            "model_provenance_text_sha256": text_sha(stage / PROV),
            "model_observation_text_sha256": text_sha(stage / ARCHIVE),
            "editions": editions,
        }

    def run_cli(self, *args):
        with patch.object(sys, "argv", ["publish_dashboard.py", *map(str, args)]), \
                redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            publisher.main()

    def publish_private(self, *, data=None, output=None):
        self.run_cli(FLAG, "--data", self.stage if data is None else data,
                     "--output", self.out if output is None else output)

    def parity(self, ordinary, modified, addition):
        a, b = tree(ordinary), tree(modified)
        self.assertEqual(set(a), set(b))
        self.assertEqual(len(a), 7)
        ranks = {name: body for name, body in a.items() if name.endswith(".csv")}
        self.assertEqual(len(ranks), 5)
        self.assertEqual(ranks, {name: b[name] for name in ranks})
        base, result = synthetic.payload(ordinary / HTML), synthetic.payload(modified / HTML)
        for key, value in addition.items():
            self.assertNotIn(key, base)
            self.assertEqual(result.pop(key), value)
        a_id, b_id = base.pop("snapshot_id"), result.pop("snapshot_id")
        self.assertNotEqual(a_id, b_id)
        self.assertEqual(base, result)
        self.assertEqual(a_id, synthetic.snapshot(base))
        self.assertEqual(b_id, synthetic.snapshot({**result, **addition}))
        old, new = json.loads(a["validation.json"]), json.loads(b["validation.json"])
        self.assertEqual((old.pop("snapshot_id"), new.pop("snapshot_id")), (a_id, b_id))
        self.assertEqual(old, new)
        return a, b

    def test_actual_private_report_minimal_binding_and_stock_old_ranked_artifact_parity(self):
        wanted = self.expected_binding()
        self.assertNotEqual(wanted["provenance_sha256"], wanted["model_provenance_text_sha256"])
        self.assertNotEqual(wanted["observation_sha256"], wanted["model_observation_text_sha256"])
        foreign_report = copy.deepcopy(self.expected)
        foreign_report["leads"][0]["raw_cells"]["awardee"] = FOREIGN
        foreign_binding = {**wanted, "observation_sha256": "f" * 64, "path": FOREIGN}
        for field, value in ((KEY, foreign_report), (BINDING, foreign_binding)):
            # The reserved key's similarly named JSON is not an input API.
            (self.stage / (field + ".json")).write_bytes(bundle.json_bytes(value))
            (self.stage / "official" / (field + ".json")).write_bytes(bundle.json_bytes(value))
        before = tree(self.stage)
        ordinary, old, legacy, short = (self.root / n for n in
                                       ("ordinary", "old-private", "legacy", "legacy-short"))
        self.run_cli("--data", self.stage, "--output", ordinary)
        self.publish_private()
        original, private = self.parity(ordinary, self.out, {KEY: self.expected, BINDING: wanted})
        payload = synthetic.payload(self.out / HTML)
        self.assertEqual(payload[BINDING]["model_provenance_text_sha256"], payload["model_inputs"]["data"][PROV])
        self.assertEqual(payload[BINDING]["model_observation_text_sha256"], payload["model_inputs"]["data"][ARCHIVE])
        self.assertEqual(set(payload[BINDING]), {
            "schema", "provenance_sha256", "observation_sha256", "model_provenance_text_sha256",
            "model_observation_text_sha256", "editions",
        })
        editions = payload[BINDING]["editions"]
        self.assertEqual(len(editions), 4)
        self.assertEqual((editions[0]["value_origin"], editions[0]["retained_rows"],
                          editions[0]["national_records"], editions[0]["raw_field_count"],
                          editions[0]["unavailable_optional_fields"], editions[0]["observed_at"]),
                         ("legacy_csv_projection", 1, None, None, None, None))
        self.assertEqual([e["source_sha256"] for e in editions[1:]],
                         [sha256(self.a), sha256(self.b), sha256(self.a)])
        self.assertEqual([e["retained_rows"] for e in editions], [1, 6, 1, 6])
        self.assertEqual(sum(e["retained_rows"] for e in editions), self.expected["coverage"]["source_rows"])
        self.assertTrue(all(set(e) == {"release", "source_sha256", "value_origin", "retained_rows",
            "national_records", "raw_field_count", "unavailable_optional_fields", "observed_at"} for e in editions))
        lead, = payload[KEY]["leads"]
        self.assertEqual((lead["tender_case_id"], lead["line_item_number"], lead["source_sha256"]),
                         ("philgeps:tender:610", "1", sha256(self.a)))
        self.assertEqual([m["case_id"] for m in lead["members"]], ["philgeps:award:601", "philgeps:award:602"])
        self.assertEqual([[(o["source_release"], o["source_record_number"]) for o in m["observations"]]
                          for m in lead["members"]],
                         [[(q, n) for q in ("2026Q4", "2027Q2") for n in ("2", "4")],
                          [(q, "3") for q in ("2026Q4", "2027Q2")]])
        self.assertEqual(payload["award"]["records"], self.dataset(None, self.stage)["award"]["records"])
        self.assertEqual(payload["tender"]["records"], self.dataset(None, self.stage)["tender"]["records"])
        for marker in (FOREIGN, fixture.HIDDEN, str(self.root), self.a.name, self.b.name):
            self.assertNotIn(marker.encode("utf-8"), private[HTML])
        for name, body in private.items():
            if name != HTML:
                self.assertNotIn(FOREIGN.encode(), body)

        self.run_cli(OLD_FLAG, "--data", self.stage, "--output", old)
        prior = old_cli.report(self.stage)
        self.assertEqual([x["award_reference"] for x in prior["leads"]], ["601", "602", "701", "702"])
        self.parity(ordinary, old, {OLD_KEY: prior})
        self.run_cli(LEGACY_FLAG, "--data", self.stage, "--output", legacy)
        self.run_cli("--include-award-ntp-chronology", "--data", self.stage, "--output", short)
        self.parity(ordinary, legacy, {LEGACY_KEY: legacy_cli.report(self.stage)})
        self.assertEqual(tree(legacy), tree(short))
        for output in (ordinary, old, legacy, short):
            doc = synthetic.payload(output / HTML)
            self.assertNotIn(KEY, doc)
            self.assertNotIn(BINDING, doc)

        # Existing sealed publication remains available only for its earlier
        # authorized options, not this new direct-only private evidence.
        prior_root = self.root / "prior-sealed"
        self.run_cli(LEGACY_FLAG, "--data", self.stage, "--release-root", prior_root, "--activate")
        edition, rid, _ = bundle.active_release(prior_root)
        sealed = synthetic.payload(edition / bundle.DASHBOARD_PATH)
        self.assertEqual(sealed[LEGACY_KEY], legacy_cli.report(self.stage))
        self.assertNotIn(KEY, sealed)
        self.assertNotIn(BINDING, sealed)
        self.assertEqual(bundle.verify_release(edition, rid)["snapshot_id"], sealed["snapshot_id"])
        self.run_cli("--data", self.stage, "--output", ordinary)
        self.assertEqual(tree(ordinary), original)
        self.assertEqual(tree(self.stage), before)

    def test_new_opt_in_exact_once_exclusive_private_local_paths(self):
        groups = ([FLAG], ["--data", self.stage], ["--output", self.out])
        all_args = [x for g in groups for x in g]
        sent = self.root / "previous-release"
        sent.mkdir()
        (sent / "active.json").write_bytes(b'{"prior":"untouched"}')
        before = tree(sent), tree(self.stage)
        for i in (1, 2):
            with self.subTest(omit=groups[i][0]), self.assertRaises(SystemExit) as err:
                self.run_cli(*(x for j, g in enumerate(groups) if i != j for x in g))
            self.assertEqual(err.exception.code, 2)
        for group in groups:
            with self.subTest(duplicate=group[0]), self.assertRaises(SystemExit) as err:
                self.run_cli(*all_args, *group)
            self.assertEqual(err.exception.code, 2)
        for full, short in ((FLAG, "--include-award-repeated-fingerprint"), ("--data", "--dat"),
                            ("--output", "--out")):
            with self.subTest(short=short), self.assertRaises(SystemExit) as err:
                self.run_cli(*(short if x == full else x for x in all_args))
            self.assertEqual(err.exception.code, 2)
        alternatives = (
            "--include-tender-clock-audit", "--include-tender-closing-date-audit",
            "--include-award-contract-period-audit", "--include-source-amount-syntax-audit",
            "--include-source-amount-conflict-audit", "--include-awardee-name-conflict-audit",
            "--include-tender-procurement-mode-audit", "--include-tender-line-item-quantity-audit",
            "--include-tender-line-item-budget-audit", "--include-tender-line-item-notice-budget-audit",
            LEGACY_FLAG, OLD_FLAG, "--include-award-publication-chronology-audit",
            "--include-tender-notice-order-audit", "--include-award-tender-chronology-audit",
            "--include-award-notice-budget-audit", "--include-award-bid-reference-audit",
            "--include-award-status-context", "--include-dpwh-release-completion-chronology-audit",
            "--include-dpwh-release-target-chronology-audit",
        )
        extras = [(flag,) for flag in alternatives] + [
            ("--release-root", sent), ("--release-root", sent, "--activate"), ("--activate",),
            ("--release-root", sent, "--activate-existing", "a" * 64),
            ("--activate-existing", "a" * 64), ("--dpwh-original", self.stage / "none.csv"),
            ("--dpwh-source-release-root", sent), ("--dpwh-source-release-id", "a" * 64),
        ]
        for extra in extras:
            with self.subTest(extra=extra[0]), self.assertRaises(SystemExit) as err:
                self.run_cli(*all_args, *extra)
            self.assertEqual(err.exception.code, 2)
        nested = self.root / "nested"
        nested.mkdir()
        for value in ("", "https://example.invalid/" + FOREIGN, "//server/share/" + FOREIGN,
                      "C:relative", nested / ".." / self.stage.name, "-"):
            for where in ("data", "output"):
                with self.subTest(path=value, where=where), self.assertRaises(SystemExit) as err:
                    self.publish_private(**{where: value})
                self.assertEqual(err.exception.code, 2)
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())
        self.assertEqual((tree(sent), tree(self.stage)), before)

    def test_actual_process_preflight_refusals_never_disclose_private_paths(self):
        # Exercise the real __main__ adapter on definitely invalid inputs, so
        # no model fit can run in this subprocess or on bundled review data.
        occupied = self.root / FOREIGN
        occupied.mkdir()
        (occupied / HTML).write_bytes(b"existing artifact")
        before = tree(self.root)
        script = publisher.ROOT / "publish_dashboard.py"
        cases = [
            ((FLAG, "--data", self.base, "--output", self.out), 1),
            ((FLAG, "--data", self.stage, "--output", occupied), 1),
            ((FLAG, "--data", self.stage, "--output", self.out, FLAG), 2),
        ]
        for args, code in cases:
            with self.subTest(code=code, args=args[0]):
                result = subprocess.run([sys.executable, "-B", str(script), *map(str, args)],
                    cwd=self.root, capture_output=True, encoding="utf-8", timeout=45)
                self.assertEqual((result.returncode, result.stdout), (code, ""))
                self.assertEqual(json.loads(result.stderr), {"status": "error", "error":
                    "invalid_arguments" if code == 2 else "private_award_repeated_fingerprint_build_failed"})
                self.assertNotIn(str(self.root), result.stderr)
                self.assertNotIn(FOREIGN, result.stderr)
                self.assertEqual(tree(self.root), before)

    def test_existing_inside_stage_or_repo_missing_parent_and_reparse_outputs_are_refused(self):
        occupied, empty = self.root / "occupied", self.root / "existing-empty"
        occupied.mkdir()
        (occupied / HTML).write_bytes(FOREIGN.encode())
        empty.mkdir()
        before = tree(occupied), tree(empty), tree(self.stage)
        for output in (occupied, empty, self.stage / "forbidden", self.root / "missing-parent" / "new"):
            with self.subTest(output=output.name), self.assertRaises((ValueError, SystemExit, OSError)):
                self.publish_private(output=output)
            self.assertEqual((tree(occupied), tree(empty), tree(self.stage)), before)
        self.assertFalse((self.stage / "forbidden").exists())
        self.assertFalse((self.root / "missing-parent").exists())
        # Protect a disposable checkout, never try a negative write into the
        # real repository, even if a future regression bypassed the guard.
        fake = self.root / "fake-checkout"
        fake.mkdir()
        for name in ("dashboard_template.html", "review_workflow.js", *bundle.MODEL_SOURCES):
            shutil.copyfile(publisher.ROOT / name, fake / name)
        prior = tree(fake)
        with patch.object(publisher, "ROOT", fake), self.assertRaises((ValueError, SystemExit, OSError)):
            self.publish_private(output=fake / "private")
        self.assertEqual(tree(fake), prior)
        self.fit.assert_not_called()

    def test_data_and_destination_alias_nonregular_inventory_refused_before_fit(self):
        target = self.root / "real-parent"
        target.mkdir()
        stage_alias, output_alias = self.root / "data-link", self.root / "parent-link"
        try:
            stage_alias.symlink_to(self.stage, target_is_directory=True)
            output_alias.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError) as error:
            self.skipTest("Local directory symlinks unavailable: " + type(error).__name__)
        before = tree(self.stage), tree(target)
        for data, output in ((stage_alias, self.out), (self.stage, output_alias / "private")):
            with self.assertRaises((ValueError, SystemExit, OSError)):
                self.publish_private(data=data, output=output)
            self.fit.assert_not_called()
            self.assertEqual((tree(self.stage), tree(target)), before)
        invalid = self.stage / "official" / "nonregular-copy.json"
        invalid.mkdir()
        try:
            with self.assertRaises(ValueError):
                self.publish_private()
        finally:
            invalid.rmdir()
        dangling = self.stage / "official" / "dangling.json"
        dangling.symlink_to(self.root / "unavailable-source")
        try:
            with self.assertRaises(ValueError):
                self.publish_private()
        finally:
            dangling.unlink()
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())
        self.assertEqual((tree(self.stage), tree(target)), before)

    def test_raw_proof_and_merged_crlf_drift_before_or_in_frozen_copy_prevents_fit(self):
        before = tree(self.stage)
        descriptor = bundle.model_inputs(self.stage, publisher.ROOT)
        for name in (PROV, ARCHIVE, MERGED):
            path = self.stage / name
            good, changed = raw_variant(path)
            # Parser output and normalized descriptor alone cannot prove
            # that the scoring copy contains the exact pinned stage bytes.
            path.write_bytes(changed)
            self.assertEqual(cli.report(self.stage), self.expected)
            self.assertEqual(bundle.model_inputs(self.stage, publisher.ROOT), descriptor)
            path.write_bytes(good)
            for phase in ("before-copy", "actual-copy"):
                with self.subTest(name=name, phase=phase):
                    def mutate_copy(src, dst):
                        if phase == "before-copy":
                            path.write_bytes(changed)
                        bundle.copy_release_data(src, dst)
                        if phase == "actual-copy":
                            (Path(dst) / name).write_bytes(changed)
                    try:
                        with patch.object(publisher, "copy_release_data", side_effect=mutate_copy), \
                                self.assertRaises(ValueError):
                            self.publish_private()
                    finally:
                        path.write_bytes(good)
                    self.fit.assert_not_called()
                    self.assertFalse(self.out.exists())
                    self.assertEqual(tree(self.stage), before)

    def test_inventory_drift_or_report_change_rejected_before_fit(self):
        before = tree(self.stage)
        for operation in ("add", "remove"):
            def changed_copy(src, dst):
                bundle.copy_release_data(src, dst)
                if operation == "add":
                    (Path(dst) / "official" / "new-copied-input.json").write_bytes(b"{}")
                else:
                    (Path(dst) / "tagum_dpwh.csv").unlink()
            with self.subTest(operation=operation), patch.object(publisher, "copy_release_data",
                    side_effect=changed_copy), self.assertRaises(ValueError):
                self.publish_private()
            self.fit.assert_not_called()
            self.assertFalse(self.out.exists())

        path = self.stage / ARCHIVE
        good, changed = raw_variant(path)
        real_report = cli.report
        def report_then_drift(root):
            result = real_report(root)
            if Path(root) == self.stage:
                path.write_bytes(changed)
            return result
        try:
            with patch.object(cli, "report", side_effect=report_then_drift), self.assertRaises(ValueError):
                self.publish_private()
        finally:
            path.write_bytes(good)
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())

        def inconsistent_report(root):
            result = real_report(root)
            if Path(root) != self.stage:
                result["reviewer_check"] = FOREIGN
            return result
        with patch.object(cli, "report", side_effect=inconsistent_report) as called, self.assertRaises(ValueError):
            self.publish_private()
        self.assertGreaterEqual(called.call_count, 2)
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())
        self.assertEqual(tree(self.stage), before)

    def test_source_after_verified_copy_not_used_for_binding_or_model(self):
        path = self.stage / ARCHIVE
        raw = path.read_bytes()
        wanted, before = self.expected_binding(), tree(self.stage)
        captured = {}
        def copy_then_mutate_explicit(src, dst):
            bundle.copy_release_data(src, dst)
            captured["root"] = Path(dst)
            path.write_bytes(b"the explicit source is no longer the frozen scoring copy\n")
        def analyze(root):
            self.assertEqual(Path(root), captured["root"])
            self.assertNotEqual(Path(root).resolve(), self.stage.resolve())
            self.assertEqual((Path(root) / ARCHIVE).read_bytes(), raw)
            self.assertEqual(cli.report(root), self.expected)
            self.assertEqual(self.expected_binding(root), wanted)
            return self.analysis()
        try:
            with patch.object(publisher, "copy_release_data", side_effect=copy_then_mutate_explicit), \
                    patch.object(publisher, "analyze", side_effect=analyze) as called:
                self.publish_private()
            called.assert_called_once()
            doc = synthetic.payload(self.out / HTML)
            self.assertEqual(doc[KEY], self.expected)
            self.assertEqual(doc[BINDING], wanted)
            self.assertNotEqual(path.read_bytes(), raw)
        finally:
            path.write_bytes(raw)
        self.assertEqual(tree(self.stage), before)

    def test_postfit_assembly_and_actual_render_raw_drift_fails_without_destination(self):
        before = tree(self.stage)
        real_render = publisher._publish
        for name in (PROV, ARCHIVE, MERGED):
            for phase in ("fit", "assemble", "render"):
                with self.subTest(name=name, phase=phase):
                    rendered = []
                    def mutate(root):
                        path = Path(root) / name
                        path.write_bytes(raw_variant(path)[1])
                    def analyze(root):
                        if phase == "fit":
                            mutate(root)
                        return self.analysis()
                    def assemble(analysis, root):
                        result = self.dataset(analysis, root)
                        if phase == "assemble":
                            mutate(root)
                        return result
                    def render(analysis, output, data_dir, shell, **kwargs):
                        dashboard = real_render(analysis, output, data_dir, shell, **kwargs)
                        self.assertTrue(dashboard.is_file())
                        self.assertEqual(len(tree(Path(output))), 7)
                        if phase == "render":
                            self.assertEqual(synthetic.payload(dashboard)[KEY], self.expected)
                            self.assertEqual(synthetic.payload(dashboard)[BINDING], self.expected_binding())
                            mutate(data_dir)
                        rendered.append(True)
                        return dashboard
                    with patch.object(publisher, "analyze", side_effect=analyze) as called, \
                            patch.object(publisher, "dashboard_data", side_effect=assemble), \
                            patch.object(publisher, "_publish", side_effect=render), self.assertRaises(ValueError):
                        self.publish_private()
                    called.assert_called_once()
                    self.assertEqual(rendered, [True] if phase == "render" else [])
                    self.assertFalse(self.out.exists())
                    self.assertFalse(list(self.root.glob(".bantay-private-*")))
                    self.assertEqual(tree(self.stage), before)

    def test_forged_report_envelope_or_citation_from_adapter_is_refused_prefit(self):
        for variant in ("schema", "status", "extra", "reason", "coverage", "digest",
                        "typed-member", "missing-alias", "extra-raw-cell", "guidance"):
            with self.subTest(variant=variant):
                bad = copy.deepcopy(self.expected)
                lead = bad["leads"][0]
                if variant == "schema":
                    bad["schema_version"] = True
                elif variant == "status":
                    bad["status"] = "unavailable"
                elif variant == "extra":
                    bad["foreign"] = FOREIGN
                elif variant == "reason":
                    bad["reason"] = "observation_archive_unavailable"
                elif variant == "coverage":
                    bad["coverage"]["assessed_digest_awards"] += 1
                elif variant == "digest":
                    lead["source_sha256"] = "f" * 64
                elif variant == "typed-member":
                    lead["members"][0]["case_id"] = "philgeps:tender:601"
                elif variant == "missing-alias":
                    lead["members"][1]["observations"].pop()
                elif variant == "extra-raw-cell":
                    lead["raw_cells"]["unrelated"] = FOREIGN
                else:
                    bad["reviewer_check"] = FOREIGN
                with patch.object(cli, "report", return_value=bad), self.assertRaises(ValueError):
                    self.publish_private()
                self.fit.assert_not_called()
                self.assertFalse(self.out.exists())

    def test_new_mode_refuses_preembedded_other_private_or_old_audits(self):
        for field in (
            OLD_KEY, LEGACY_KEY, "award_notice_budget_audit", "award_status_context",
            "award_contract_period_audit", "tender_closing_clock_audit",
            "tender_line_item_quantity_audit", "tender_line_item_budget_audit",
            "dpwh_release_completion_chronology_audit", "dpwh_release_target_chronology_audit",
            "dpwh_release_target_chronology_binding",
        ):
            with self.subTest(field=field), patch.object(publisher, "dashboard_data",
                    side_effect=lambda analysis, root: {**self.dataset(analysis, root), field: {}}), \
                    self.assertRaises(ValueError):
                self.publish_private()
            self.assertFalse(self.out.exists())

    def test_model_descriptor_cannot_be_replaced_by_raw_hash_or_missing_fields(self):
        wanted = self.expected_binding()
        for variant in ("wrong-schema", "non-object", "wrong-provenance", "wrong-observation",
                        "missing-provenance", "missing-observation", "missing-other-input", "extra-input",
                        "bad-other-sha", "missing-code", "invalid-code-sha", "extra-descriptor-field"):
            with self.subTest(variant=variant):
                def assemble(analysis, root):
                    result = self.dataset(analysis, root)
                    model = result["model_inputs"]
                    if variant == "wrong-schema":
                        model["schema"] = "not-a-descriptor"
                    elif variant == "non-object":
                        result["model_inputs"] = None
                    elif variant == "wrong-provenance":
                        model["data"][PROV] = wanted["provenance_sha256"]
                    elif variant == "wrong-observation":
                        model["data"][ARCHIVE] = wanted["observation_sha256"]
                    elif variant == "missing-provenance":
                        del model["data"][PROV]
                    elif variant == "missing-observation":
                        del model["data"][ARCHIVE]
                    elif variant == "missing-other-input":
                        del model["data"][MERGED]
                    elif variant == "extra-input":
                        model["data"]["official/extra.json"] = "f" * 64
                    elif variant == "bad-other-sha":
                        model["data"][MERGED] = "F" * 64
                    elif variant == "missing-code":
                        model["scoring_code"].pop(next(iter(model["scoring_code"])))
                    elif variant == "invalid-code-sha":
                        model["scoring_code"][next(iter(model["scoring_code"]))] = None
                    else:
                        model["extra"] = FOREIGN
                    return result
                with patch.object(publisher, "dashboard_data", side_effect=assemble), self.assertRaises(ValueError):
                    self.publish_private()
                self.assertFalse(self.out.exists())
        # Source-only Award members do not require a fabricated scored record.
        self.publish_private()
        doc = synthetic.payload(self.out / HTML)
        self.assertEqual(doc[BINDING], wanted)
        self.assertEqual([r["official_award_reference"] for r in doc["award"]["records"]], ["601"])

    def test_reserved_report_or_binding_injection_all_untrusted_publication_routes(self):
        forged = copy.deepcopy(self.expected)
        forged["leads"][0]["raw_cells"]["notice_title"] = FOREIGN
        forged_binding = {**self.expected_binding(), "provenance_sha256": "f" * 64}
        prior = self.root / "previous-artifacts"
        prior.mkdir()
        (prior / HTML).write_bytes(b"existing reviewer artifact")
        stage_before, prior_before = tree(self.stage), tree(prior)
        for field, value in ((KEY, forged), (BINDING, forged_binding)):
            bad = {**self.dataset(None, self.stage), field: value}
            with self.subTest(key=field, route="public-api"), self.assertRaises(ValueError):
                publisher.publish(self.analysis(), prior, self.stage, dataset=bad)
            self.assertEqual(tree(prior), prior_before)
            def assemble(analysis, root):
                return {**self.dataset(analysis, root), field: value}
            with patch.object(publisher, "dashboard_data", side_effect=assemble):
                # dataset=None is a separate untrusted assembler path.
                with self.assertRaises(ValueError):
                    publisher.publish(self.analysis(), prior, self.stage)
                self.assertEqual(tree(prior), prior_before)
                for route in ("default", "legacy", "old-private", "new-private", "sealed"):
                    output = self.root / (route + "-" + field)
                    with self.subTest(field=field, route=route), self.assertRaises(ValueError):
                        if route == "sealed":
                            publisher.publish_release(self.stage, output, activate=False)
                        else:
                            flags = {
                                "default": (), "legacy": (LEGACY_FLAG,), "old-private": (OLD_FLAG,),
                                "new-private": (FLAG,),
                            }[route]
                            self.run_cli(*flags, "--data", self.stage, "--output", output)
                    if route == "sealed":
                        self.assertFalse((output / "active.json").exists())
                        self.assertFalse((output / "editions").exists() and any((output / "editions").iterdir()))
                    else:
                        self.assertFalse(output.exists())
            self.assertEqual(tree(prior), prior_before)
            self.assertEqual(tree(self.stage), stage_before)

    def test_versioned_assessed_zero_and_unavailable_distinct_from_missing_stage(self):
        for status, assessed in (("Posted", 1), ("Cancel", 0)):
            stage, _ = self.fx.stage(self.base, self.fx.source("zero-" + status + ".csv",
                fixture.record("951", status=status)), "zero-stage-" + status)
            expected = cli.report(stage)
            output, ordinary = self.root / ("zero-view-" + status), self.root / ("zero-stock-" + status)
            self.publish_private(data=stage, output=output)
            self.run_cli("--data", stage, "--output", ordinary)
            self.parity(ordinary, output, {KEY: expected, BINDING: self.expected_binding(stage)})
            report = synthetic.payload(output / HTML)[KEY]
            self.assertEqual((report["status"], report["leads"], report["coverage"]["assessed_digest_awards"]),
                             ("assessed" if assessed else "unavailable", [], assessed))
        self.fit.reset_mock()
        unavailable = cli.report(self.base)
        self.assertEqual((unavailable["status"], unavailable["coverage"]), ("unavailable", None))
        with self.assertRaises(ValueError):
            self.publish_private(data=self.base)
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())
        for name, corrupt in ((PROV, None), (ARCHIVE, None), (ARCHIVE, b'{"duplicate":1,"duplicate":2}\n'),
                              (PROV, b'{"files":[],"files":[]}')):
            with self.subTest(name=name, corrupt=corrupt):
                path = self.stage / name
                raw = path.read_bytes()
                try:
                    if corrupt is None:
                        path.unlink()
                    else:
                        path.write_bytes(corrupt)
                    before = tree(self.stage)
                    with self.assertRaises(ValueError):
                        self.publish_private()
                    self.fit.assert_not_called()
                    self.assertFalse(self.out.exists())
                    self.assertEqual(tree(self.stage), before)
                finally:
                    path.write_bytes(raw)

    def test_optional_heading_and_unattested_national_count_bound_without_inventing_scope(self):
        headings = [name for name in COLUMNS if name != "Calendar Type"]
        rows = [{k: v for k, v in fixture.record(ref).items() if k != "Calendar Type"}
                for ref in ("961", "962")]
        raw = staging.csv_file(self.root / "known-layout.csv", headings, rows)
        stage, _ = self.fx.stage(self.base, raw, "known-layout")
        expected = cli.report(stage)
        self.assertEqual(len(expected["leads"]), 1)
        self.assertNotIn("calendar_type", expected["leads"][0]["fingerprint_fields"])
        first = self.root / "known-layout-view"
        self.publish_private(data=stage, output=first)
        doc = synthetic.payload(first / HTML)
        self.assertEqual(doc[KEY], expected)
        wanted = self.expected_binding(stage)
        self.assertEqual(doc[BINDING], wanted)
        source, = [entry for entry in wanted["editions"] if entry["source_sha256"] == sha256(raw)]
        self.assertEqual((source["raw_field_count"], source["unavailable_optional_fields"]),
                         (len(COLUMNS) - 1, ["calendar_type"]))

        # A valid versioned manifest without national record count does not
        # establish the complete source anchors. Keep the null metadata and
        # explicit unavailable report; do not turn it into an assessed zero.
        manifest_path = stage / PROV
        manifest = staging.json_file(manifest_path)
        selected, = [entry for entry in manifest["files"] if entry["source_sha256"] == sha256(raw)]
        selected["count"].pop("national_records")
        manifest_path.write_bytes(bundle.json_bytes(manifest))
        expected = cli.report(stage)
        self.assertEqual((expected["status"], expected["leads"]), ("unavailable", []))
        self.assertEqual(expected["coverage"]["header_unattested_award_rows"], 2)
        output = self.root / "unattested-national-view"
        self.publish_private(data=stage, output=output)
        doc = synthetic.payload(output / HTML)
        self.assertEqual(doc[KEY], expected)
        self.assertEqual(doc[BINDING], self.expected_binding(stage))
        bound, = [entry for entry in doc[BINDING]["editions"] if entry["source_sha256"] == sha256(raw)]
        self.assertIsNone(bound["national_records"])

    def test_incomplete_render_and_late_destination_races_preserve_prior_outputs(self):
        before = tree(self.stage)
        def partial(analysis, output, data_dir, shell, **kwargs):
            (Path(output) / HTML).write_bytes(b"incomplete scratch artifact")
            raise OSError("synthetic write failure")
        with patch.object(publisher, "_publish", side_effect=partial), self.assertRaises(OSError):
            self.publish_private()
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob(".bantay-private-*")))
        def reserve(_):
            self.out.mkdir()
            (self.out / "private-notes.txt").write_bytes(FOREIGN.encode())
            return self.analysis()
        with patch.object(publisher, "analyze", side_effect=reserve), self.assertRaises((OSError, ValueError)):
            self.publish_private()
        self.assertEqual(tree(self.out), {"private-notes.txt": FOREIGN.encode()})
        self.assertEqual(tree(self.stage), before)
        parent, moved = self.root / "parent", self.root / "moved-parent"
        parent.mkdir()
        (parent / "original.txt").write_bytes(b"old parent")
        def replace_parent(_):
            parent.rename(moved)
            parent.mkdir()
            (parent / "new.txt").write_bytes(b"new parent")
            return self.analysis()
        output = parent / "new-view"
        with patch.object(publisher, "analyze", side_effect=replace_parent), self.assertRaises((OSError, ValueError)):
            self.publish_private(output=output)
        self.assertFalse(output.exists())
        self.assertEqual(tree(parent), {"new.txt": b"new parent"})
        self.assertEqual(tree(moved), {"original.txt": b"old parent"})
        self.assertEqual(tree(self.stage), before)


if __name__ == "__main__":
    unittest.main()
