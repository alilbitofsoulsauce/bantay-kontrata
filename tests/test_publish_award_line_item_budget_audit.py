"""Private Award-vs-item-budget publication against genuine synthetic refresh stages."""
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
import test_award_line_item_budgets_cli as fixture
import test_publish_tender_closing_clock_audit as synthetic
from refresh_official import COLUMNS, LINE_FILE
from source_observations import OBSERVATIONS_FILE, sha256
from tools import audit_award_line_item_budgets as cli
from tools import audit_award_notice_budget as notice_cli
from tools import audit_award_ntp_chronology as legacy_cli
from tools import audit_award_repeated_fingerprints as repeated_cli


FLAG = "--include-award-line-item-budget-audit"
KEY = "award_line_item_budget_audit"
BINDING = "award_line_item_budget_binding"
REPEATED_FLAG = "--include-award-repeated-fingerprint-audit"
REPEATED_KEY = "award_repeated_fingerprint_audit"
REPEATED_BINDING = "award_repeated_fingerprint_binding"
LEGACY_FLAG = "--include-award-ntp-chronology-audit"
LEGACY_KEY = "award_ntp_chronology_audit"
PROV = "official/provenance.json"
ARCHIVE = "official/" + OBSERVATIONS_FILE
MERGED = "official/" + LINE_FILE
HTML = "Bantay_Kontrata_Dashboard.html"
PRIVATE = "UNRELATED_FOREIGN_PRIVATE_ITEM_BUDGET_OBJECT"


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
            for p in root.rglob("*")}


def raw_variant(path):
    original = path.read_bytes()
    altered = (original.replace(b"\r\n", b"\n") if b"\r\n" in original else
               original.replace(b"\n", b"\r\n"))
    if original == altered or original.replace(b"\r\n", b"\n") != altered.replace(b"\r\n", b"\n"):
        raise AssertionError("Expected a raw-only newline change")
    return altered


class PublishAwardLineItemBudgetTests(unittest.TestCase):
    def setUp(self):
        # Use the real refresh/import path, not a fabricated valid-looking report.
        self.fx = fixture.AwardLineItemBudgetsCommandTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root, self.base = self.fx.root, self.fx.base
        self.a, self.b, self.a_rows, self.b_rows, _, self.stage = self.fx.main_stage()
        for name in (PROV, ARCHIVE):
            path = self.stage / name
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.expected = cli.report(self.stage)
        self.out = self.root / "line-budget-private"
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
        # Only Award 610 is scored. Award 720 is source-only and must not
        # acquire a score or a synthetic row. Tender 610 is a different role.
        return {
            "award": {"records": [{"record_id": "A-1", "official_award_reference": "610",
                                   "anomaly_score": 0.85}]},
            "tender": {"records": [{"bid_reference": "610", "anomaly_score": 0.7}]},
            "projects": [], "dpwh": {"metrics": {"n_flags": 0}}, "evidence_cases": [],
            "model_inputs": bundle.model_inputs(root, publisher.ROOT),
        }

    @staticmethod
    def binding(stage, schema="award-line-item-budget-binding/v1"):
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
        return {"schema": schema, "provenance_sha256": sha256(stage / PROV),
                "observation_sha256": sha256(stage / ARCHIVE),
                "model_provenance_text_sha256": text_sha(stage / PROV),
                "model_observation_text_sha256": text_sha(stage / ARCHIVE), "editions": editions}

    def run_cli(self, *args):
        with patch.object(sys, "argv", ["publish_dashboard.py", *map(str, args)]), \
                redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            publisher.main()

    def private(self, stage=None, output=None):
        self.run_cli(FLAG, "--data", self.stage if stage is None else stage,
                     "--output", self.out if output is None else output)

    def unchanged_artifacts(self, ordinary, private, additions):
        a, b = tree(ordinary), tree(private)
        self.assertEqual(set(a), set(b))
        self.assertEqual(len(a), 7)
        names = [n for n in a if n.endswith(".csv")]
        self.assertEqual(len(names), 5)
        self.assertEqual([a[n] for n in names], [b[n] for n in names])
        base, derived = synthetic.payload(ordinary / HTML), synthetic.payload(private / HTML)
        for key, value in additions.items():
            self.assertNotIn(key, base)
            self.assertEqual(derived.pop(key), value)
        aa, bb = base.pop("snapshot_id"), derived.pop("snapshot_id")
        self.assertNotEqual(aa, bb)
        self.assertEqual(base, derived)
        self.assertEqual(aa, synthetic.snapshot(base))
        self.assertEqual(bb, synthetic.snapshot({**derived, **additions}))
        v1, v2 = json.loads(a["validation.json"]), json.loads(b["validation.json"])
        self.assertEqual((v1.pop("snapshot_id"), v2.pop("snapshot_id")), (aa, bb))
        self.assertEqual(v1, v2)
        return a, b

    def test_exact_source_leads_binding_and_default_legacy_private_rank_parity(self):
        wanted = self.binding(self.stage)
        self.assertNotEqual(wanted["provenance_sha256"], wanted["model_provenance_text_sha256"])
        self.assertNotEqual(wanted["observation_sha256"], wanted["model_observation_text_sha256"])
        fake = copy.deepcopy(self.expected)
        fake["leads"][0]["raw_cells"]["awardee"] = PRIVATE
        for key, value in ((KEY, fake), (BINDING, {**wanted, "unrelated": PRIVATE})):
            # A named file is not an API for supplying a private report.
            for parent in (self.stage, self.stage / "official"):
                (parent / (key + ".json")).write_bytes(bundle.json_bytes(value))
        before = tree(self.stage)
        ordinary, legacy, short, repeated, notice = (self.root / name for name in (
            "ordinary", "legacy", "legacy-short", "repeated-private", "notice-private"))
        self.run_cli("--data", self.stage, "--output", ordinary)
        self.private()
        stock, derived = self.unchanged_artifacts(ordinary, self.out, {KEY: self.expected, BINDING: wanted})
        doc = synthetic.payload(self.out / HTML)
        self.assertEqual(doc[BINDING]["model_provenance_text_sha256"], doc["model_inputs"]["data"][PROV])
        self.assertEqual(doc[BINDING]["model_observation_text_sha256"], doc["model_inputs"]["data"][ARCHIVE])
        self.assertEqual(set(doc[BINDING]), {"schema", "provenance_sha256", "observation_sha256",
            "model_provenance_text_sha256", "model_observation_text_sha256", "editions"})
        self.assertEqual([e["retained_rows"] for e in wanted["editions"]], [1, 9, 6, 9])
        self.assertEqual(sum(e["retained_rows"] for e in wanted["editions"]), 25)
        self.assertEqual([e["source_sha256"] for e in wanted["editions"][1:]],
                         [sha256(self.a), sha256(self.b), sha256(self.a)])
        self.assertTrue(all(set(e) == {"release", "source_sha256", "value_origin", "retained_rows",
            "national_records", "raw_field_count", "unavailable_optional_fields", "observed_at"}
            for e in wanted["editions"]))
        old = wanted["editions"][0]
        self.assertEqual((old["value_origin"], old["national_records"], old["raw_field_count"],
                          old["unavailable_optional_fields"], old["observed_at"]),
                         ("legacy_csv_projection", None, None, None, None))
        first, second = doc[KEY]["leads"]
        self.assertEqual([(x["case_id"], x["tender_case_id"], x["line_item_number"], x["difference_centavos"])
                          for x in (first, second)], [("philgeps:award:610", "philgeps:tender:610", "1", "1"),
                            ("philgeps:award:720", "philgeps:tender:720", "1", "1")])
        self.assertEqual((first["item_budget_centavos"], first["contract_amount_centavos"],
                          first["approved_budget_centavos"], first["raw_cells"]["quantity"]),
                         ("2000000", "2000001", "10000000", "2"))
        self.assertEqual((second["item_budget_centavos"], second["contract_amount_centavos"],
                          second["approved_budget_centavos"]), ("9999999", "10000000", "10000000"))
        self.assertEqual([(o["source_release"], o["source_record_number"]) for o in first["observations"]],
                         [(q, n) for q in (fixture.RELEASE, fixture.ALIAS) for n in ("2", "3")])
        self.assertEqual([(o["source_release"], o["source_record_number"]) for o in second["observations"]],
                         [(fixture.LATER, "2")])
        self.assertEqual(doc["award"]["records"], self.dataset(None, self.stage)["award"]["records"])
        self.assertEqual(doc["tender"]["records"], self.dataset(None, self.stage)["tender"]["records"])
        for marker in (PRIVATE, fixture.PRIVATE, str(self.root), self.a.name, self.b.name):
            self.assertNotIn(marker.encode(), derived[HTML])
        for name, body in derived.items():
            if name != HTML:
                self.assertNotIn(PRIVATE.encode(), body)

        self.run_cli(LEGACY_FLAG, "--data", self.stage, "--output", legacy)
        self.run_cli("--include-award-ntp-chronology", "--data", self.stage, "--output", short)
        self.unchanged_artifacts(ordinary, legacy, {LEGACY_KEY: legacy_cli.report(self.stage)})
        self.assertEqual(tree(legacy), tree(short))
        self.run_cli(REPEATED_FLAG, "--data", self.stage, "--output", repeated)
        self.unchanged_artifacts(ordinary, repeated, {
            REPEATED_KEY: repeated_cli.report(self.stage),
            REPEATED_BINDING: self.binding(self.stage, "award-repeated-fingerprint-binding/v1")})
        self.run_cli("--include-award-notice-budget-audit", "--data", self.stage, "--output", notice)
        old_report = notice_cli.report(self.stage)
        self.assertEqual([x["award_reference"] for x in old_report["leads"]], ["660"])
        self.unchanged_artifacts(ordinary, notice, {"award_notice_budget_audit": old_report})
        for path in (ordinary, legacy, repeated, notice):
            old = synthetic.payload(path / HTML)
            self.assertNotIn(KEY, old)
            self.assertNotIn(BINDING, old)
        prior_root = self.root / "prior-sealed"
        self.run_cli(LEGACY_FLAG, "--data", self.stage, "--release-root", prior_root, "--activate")
        release, rid, _ = bundle.active_release(prior_root)
        saved = synthetic.payload(release / bundle.DASHBOARD_PATH)
        self.assertEqual(saved[LEGACY_KEY], legacy_cli.report(self.stage))
        self.assertNotIn(KEY, saved)
        self.assertNotIn(BINDING, saved)
        self.assertEqual(bundle.verify_release(release, rid)["snapshot_id"], saved["snapshot_id"])
        self.run_cli("--data", self.stage, "--output", ordinary)
        self.assertEqual(tree(ordinary), stock)
        self.assertEqual(tree(self.stage), before)

    def test_exact_exclusive_args_and_prior_pointer_untouched(self):
        groups = ([FLAG], ["--data", self.stage], ["--output", self.out])
        args = [x for g in groups for x in g]
        prior = self.root / "old-root"
        prior.mkdir()
        (prior / "active.json").write_bytes(b'{"previous":"preserve"}')
        before = tree(self.stage), tree(prior)
        invalid_args = [
            [x for j, g in enumerate(groups) if j != i for x in g] for i in (1, 2)
        ] + [args + group for group in groups]
        invalid_args += [[short if x == full else x for x in args] for full, short in (
            (FLAG, "--include-award-line-item-budget"), ("--data", "--dat"), ("--output", "--out"))]
        alternatives = (
            REPEATED_FLAG, "--include-award-ntp-contract-end-chronology-audit", LEGACY_FLAG,
            "--include-award-notice-budget-audit", "--include-award-publication-chronology-audit",
            "--include-award-bid-reference-audit", "--include-award-contract-period-audit",
            "--include-source-amount-syntax-audit", "--include-source-amount-conflict-audit",
            "--include-awardee-name-conflict-audit", "--include-award-status-context",
            "--include-tender-clock-audit", "--include-tender-closing-date-audit",
            "--include-tender-notice-order-audit", "--include-award-tender-chronology-audit",
            "--include-tender-procurement-mode-audit", "--include-tender-line-item-quantity-audit",
            "--include-tender-line-item-budget-audit", "--include-tender-line-item-notice-budget-audit",
            "--include-dpwh-release-completion-chronology-audit", "--include-dpwh-release-target-chronology-audit",
        )
        invalid_args += [args + [option] for option in alternatives]
        invalid_args += [args + list(option) for option in (
            ("--release-root", prior), ("--release-root", prior, "--activate"), ("--activate",),
            ("--release-root", prior, "--activate-existing", "a" * 64),
            ("--activate-existing", "a" * 64),
            ("--dpwh-original", self.a), ("--dpwh-source-release-root", prior),
            ("--dpwh-source-release-id", "a" * 64))]
        for n, bad in enumerate(invalid_args):
            with self.subTest(n=n), self.assertRaises(SystemExit) as err:
                self.run_cli(*bad)
            self.assertEqual(err.exception.code, 2)
        for raw in ("", "https://example.invalid/" + PRIVATE, "//remote/share/" + PRIVATE,
                    "C:relative", self.root / "x" / ".." / self.stage.name, "-"):
            for name in ("stage", "output"):
                with self.subTest(raw=raw, argument=name), self.assertRaises(SystemExit) as err:
                    self.private(**{name: raw})
                self.assertEqual(err.exception.code, 2)
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())
        self.assertEqual((tree(self.stage), tree(prior)), before)

    def test_forbidden_outputs_nonregular_inventory_and_real_cli_diagnostics(self):
        existing, empty = self.root / PRIVATE, self.root / "empty"
        existing.mkdir()
        (existing / HTML).write_bytes(b"prior reviewer output, preserve")
        empty.mkdir()
        before = tree(self.root)
        for output in (existing, empty, self.stage / "inside", self.root / "missing" / "new"):
            with self.subTest(output=output.name), self.assertRaises((ValueError, OSError, SystemExit)):
                self.private(output=output)
            self.assertEqual(tree(self.root), before)
        # Do not try writing to a real checkout even as a regression control.
        fake = self.root / "fake-checkout"
        fake.mkdir()
        for name in ("dashboard_template.html", "review_workflow.js", *bundle.MODEL_SOURCES):
            shutil.copyfile(publisher.ROOT / name, fake / name)
        before = tree(fake)
        with patch.object(publisher, "ROOT", fake), self.assertRaises((ValueError, OSError, SystemExit)):
            self.private(output=fake / "new")
        self.assertEqual(tree(fake), before)
        bad_input = self.stage / "official" / "nonregular.json"
        bad_input.mkdir()
        try:
            with self.assertRaises(ValueError):
                self.private()
        finally:
            bad_input.rmdir()
        # Test alias boundaries where this filesystem permits native symlinks.
        alias_data, alias_out = self.root / "alias-data", self.root / "alias-output"
        try:
            alias_data.symlink_to(self.stage, target_is_directory=True)
            alias_out.symlink_to(existing, target_is_directory=True)
        except (OSError, NotImplementedError):
            pass
        else:
            for stage, output in ((alias_data, self.out), (self.stage, alias_out / "new")):
                with self.assertRaises((ValueError, OSError, SystemExit)):
                    self.private(stage=stage, output=output)
            self.assertFalse((existing / "new").exists())
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())
        script = publisher.ROOT / "publish_dashboard.py"
        for arguments, code in (
            ((FLAG, "--data", self.base, "--output", self.out), 1),
            ((FLAG, "--data", self.stage, "--output", existing), 1),
            ((FLAG, "--data", self.stage, "--output", self.out, REPEATED_FLAG), 2),
        ):
            result = subprocess.run([sys.executable, "-B", str(script), *map(str, arguments)],
                cwd=self.root, capture_output=True, encoding="utf-8", timeout=60)
            self.assertEqual((result.returncode, result.stdout), (code, ""))
            self.assertEqual(json.loads(result.stderr), {"status": "error", "error":
                "invalid_arguments" if code == 2 else "private_award_line_item_budget_build_failed"})
            self.assertNotIn(str(self.root), result.stderr)
            self.assertNotIn(PRIVATE, result.stderr)
        self.assertEqual(tree(existing), {HTML: b"prior reviewer output, preserve"})
        self.assertFalse(self.out.exists())

    def test_raw_transport_drift_before_and_during_copy_refused_before_fit(self):
        strict = bundle.model_inputs(self.stage, publisher.ROOT)
        before = tree(self.stage)
        for name in (PROV, ARCHIVE, MERGED):
            path = self.stage / name
            original, changed = path.read_bytes(), raw_variant(path)
            try:
                path.write_bytes(changed)
                self.assertEqual(cli.report(self.stage), self.expected)
                self.assertEqual(bundle.model_inputs(self.stage, publisher.ROOT), strict)
            finally:
                path.write_bytes(original)
            for phase in ("precopy", "copy"):
                def change(src, dst):
                    if phase == "precopy":
                        path.write_bytes(changed)
                    bundle.copy_release_data(src, dst)
                    if phase == "copy":
                        (Path(dst) / name).write_bytes(changed)
                try:
                    with self.subTest(name=name, phase=phase), patch.object(publisher,
                            "copy_release_data", side_effect=change), self.assertRaises(ValueError):
                        self.private()
                finally:
                    path.write_bytes(original)
                self.fit.assert_not_called()
                self.assertFalse(self.out.exists())
                self.assertEqual(tree(self.stage), before)

    def test_inventory_change_and_inconsistent_report_refused_before_fit(self):
        before = tree(self.stage)
        for variant in ("added", "removed"):
            def change(src, dst):
                bundle.copy_release_data(src, dst)
                if variant == "added":
                    (Path(dst) / "official" / "extra.json").write_bytes(b"{}")
                else:
                    (Path(dst) / "tagum_dpwh.csv").unlink()
            with self.subTest(variant=variant), patch.object(publisher, "copy_release_data",
                    side_effect=change), self.assertRaises(ValueError):
                self.private()
        real_report = cli.report
        path = self.stage / ARCHIVE
        original, changed = path.read_bytes(), raw_variant(path)
        def report_then_drift(root):
            doc = real_report(root)
            if Path(root) == self.stage:
                path.write_bytes(changed)
            return doc
        try:
            with patch.object(cli, "report", side_effect=report_then_drift), self.assertRaises(ValueError):
                self.private()
        finally:
            path.write_bytes(original)
        def disagree(root):
            doc = real_report(root)
            if Path(root) != self.stage:
                doc["reviewer_check"] = PRIVATE
            return doc
        with patch.object(cli, "report", side_effect=disagree), self.assertRaises(ValueError):
            self.private()
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())
        self.assertEqual(tree(self.stage), before)

    def test_frozen_copy_remains_authority_after_explicit_stage_changes(self):
        wanted, before = self.binding(self.stage), tree(self.stage)
        path = self.stage / ARCHIVE
        original = path.read_bytes()
        captured = {}
        def copy_then_change(src, dst):
            bundle.copy_release_data(src, dst)
            captured["root"] = Path(dst)
            path.write_bytes(b"not the frozen fit copy\n")
        def fit(root):
            self.assertEqual(Path(root), captured["root"])
            self.assertNotEqual(Path(root).resolve(), self.stage.resolve())
            self.assertEqual((Path(root) / ARCHIVE).read_bytes(), original)
            self.assertEqual(cli.report(root), self.expected)
            self.assertEqual(self.binding(root), wanted)
            return self.analysis()
        try:
            with patch.object(publisher, "copy_release_data", side_effect=copy_then_change), \
                    patch.object(publisher, "analyze", side_effect=fit) as called:
                self.private()
            called.assert_called_once()
            result = synthetic.payload(self.out / HTML)
            self.assertEqual(result[KEY], self.expected)
            self.assertEqual(result[BINDING], wanted)
            self.assertNotEqual(path.read_bytes(), original)
        finally:
            path.write_bytes(original)
        self.assertEqual(tree(self.stage), before)

    def test_postfit_assembly_and_real_scratch_render_raw_drift_prevent_publication(self):
        before = tree(self.stage)
        render = publisher._publish
        for name in (PROV, ARCHIVE, MERGED):
            for phase in ("fit", "assembly", "render"):
                with self.subTest(name=name, phase=phase):
                    rendered = []
                    def change(root):
                        path = Path(root) / name
                        path.write_bytes(raw_variant(path))
                    def fit(root):
                        if phase == "fit":
                            change(root)
                        return self.analysis()
                    def assemble(analysis, root):
                        doc = self.dataset(analysis, root)
                        if phase == "assembly":
                            change(root)
                        return doc
                    def scratch(analysis, output, data_dir, shell, **kwargs):
                        actual = render(analysis, output, data_dir, shell, **kwargs)
                        self.assertTrue(actual.is_file())
                        self.assertEqual(len(tree(Path(output))), 7)
                        self.assertEqual(synthetic.payload(actual)[KEY], self.expected)
                        self.assertEqual(synthetic.payload(actual)[BINDING], self.binding(self.stage))
                        if phase == "render":
                            change(data_dir)
                        rendered.append(True)
                        return actual
                    with patch.object(publisher, "analyze", side_effect=fit) as called, \
                            patch.object(publisher, "dashboard_data", side_effect=assemble), \
                            patch.object(publisher, "_publish", side_effect=scratch), self.assertRaises(ValueError):
                        self.private()
                    called.assert_called_once()
                    self.assertEqual(rendered, [True] if phase == "render" else [])
                    self.assertFalse(self.out.exists())
                    self.assertFalse(list(self.root.glob(".bantay-private-*")))
                    self.assertEqual(tree(self.stage), before)

    def test_malformed_cli_report_and_unbound_citations_refused_before_fit(self):
        mutations = {
            "schema": lambda doc, lead: doc.update(schema_version=True),
            "status": lambda doc, lead: doc.update(status="unavailable"),
            "unknown": lambda doc, lead: doc.update(unrelated=PRIVATE),
            "coverage": lambda doc, lead: doc["coverage"].update(flagged_digest_awards=90),
            "role": lambda doc, lead: lead.update(case_id="philgeps:tender:610"),
            "cents": lambda doc, lead: lead.update(difference_centavos="2"),
            "amount": lambda doc, lead: lead["raw_cells"].update(item_budget_php="20000.01"),
            "support": lambda doc, lead: lead.update(other_recorded_budgeted_line_count=999),
            "digest": lambda doc, lead: lead.update(source_sha256="f" * 64),
            "line": lambda doc, lead: lead.update(line_item_number="2"),
            "missing_alias": lambda doc, lead: lead["observations"].pop(),
            "extra_raw": lambda doc, lead: lead["raw_cells"].update(unrelated=PRIVATE),
            "guidance": lambda doc, lead: doc.update(limitations=PRIVATE),
        }
        for name, mutate in mutations.items():
            bad = copy.deepcopy(self.expected)
            mutate(bad, bad["leads"][0])
            with self.subTest(name=name), patch.object(cli, "report", return_value=bad), self.assertRaises(ValueError):
                self.private()
            self.fit.assert_not_called()
            self.assertFalse(self.out.exists())

    def test_model_descriptor_exact_shape_inventory_and_two_text_pins(self):
        wanted = self.binding(self.stage)
        for name in ("schema", "raw-provenance", "raw-observation", "missing-provenance",
                     "missing-observation", "missing-input", "extra-input", "bad-input",
                     "wrong-other-input", "missing-code", "bad-code", "wrong-code", "extra-top", "non-object"):
            def assemble(analysis, root):
                doc = self.dataset(analysis, root)
                model = doc["model_inputs"]
                if name == "schema":
                    model["schema"] = PRIVATE
                elif name == "raw-provenance":
                    model["data"][PROV] = wanted["provenance_sha256"]
                elif name == "raw-observation":
                    model["data"][ARCHIVE] = wanted["observation_sha256"]
                elif name == "missing-provenance":
                    del model["data"][PROV]
                elif name == "missing-observation":
                    del model["data"][ARCHIVE]
                elif name == "missing-input":
                    del model["data"][MERGED]
                elif name == "extra-input":
                    model["data"]["official/unrelated.json"] = "f" * 64
                elif name == "bad-input":
                    model["data"][MERGED] = "F" * 64
                elif name == "wrong-other-input":
                    pin = model["data"][MERGED]
                    model["data"][MERGED] = ("0" if pin[0] != "0" else "1") + pin[1:]
                elif name == "missing-code":
                    model["scoring_code"].pop(next(iter(model["scoring_code"])))
                elif name == "bad-code":
                    model["scoring_code"][next(iter(model["scoring_code"]))] = None
                elif name == "wrong-code":
                    key = next(iter(model["scoring_code"]))
                    pin = model["scoring_code"][key]
                    model["scoring_code"][key] = ("0" if pin[0] != "0" else "1") + pin[1:]
                elif name == "extra-top":
                    model["unrelated"] = PRIVATE
                else:
                    doc["model_inputs"] = []
                return doc
            with self.subTest(name=name), patch.object(publisher, "dashboard_data",
                    side_effect=assemble), self.assertRaises(ValueError):
                self.private()
            self.assertFalse(self.out.exists())
        self.private()
        self.assertEqual(synthetic.payload(self.out / HTML)[BINDING], wanted)

    def test_reserved_report_and_binding_injection_and_mixed_embedded_evidence_refused(self):
        forged = copy.deepcopy(self.expected)
        forged["leads"][0]["raw_cells"]["notice_title"] = PRIVATE
        prior = self.root / "prior-output"
        prior.mkdir()
        (prior / HTML).write_bytes(b"old output")
        before = tree(self.stage), tree(prior)
        for field, value in ((KEY, forged), (BINDING, {**self.binding(self.stage), "provenance_sha256": "f" * 64})):
            bad = {**self.dataset(None, self.stage), field: value}
            with self.assertRaises(ValueError):
                publisher.publish(self.analysis(), prior, self.stage, dataset=bad)
            def assemble(analysis, root):
                return {**self.dataset(analysis, root), field: value}
            with patch.object(publisher, "dashboard_data", side_effect=assemble):
                with self.assertRaises(ValueError):
                    publisher.publish(self.analysis(), prior, self.stage)
                for route, flags in (("default", ()), ("legacy", (LEGACY_FLAG,)),
                                     ("old-private", (REPEATED_FLAG,)), ("new-private", (FLAG,)),
                                     ("old-other-private", ("--include-award-ntp-contract-end-chronology-audit",)),
                                     ("sealed", None)):
                    output = self.root / (route + "-" + field)
                    with self.subTest(field=field, route=route), self.assertRaises(ValueError):
                        if flags is None:
                            publisher.publish_release(self.stage, output, activate=False)
                        else:
                            self.run_cli(*flags, "--data", self.stage, "--output", output)
                    if flags is None:
                        self.assertFalse((output / "active.json").exists())
                        self.assertFalse((output / "editions").exists() and any((output / "editions").iterdir()))
                    else:
                        self.assertFalse(output.exists())
        for field in (REPEATED_KEY, REPEATED_BINDING, LEGACY_KEY, "award_notice_budget_audit",
                      "tender_line_item_budget_audit", "dpwh_release_completion_chronology_audit",
                      "dpwh_release_target_chronology_audit", "dpwh_release_target_chronology_binding"):
            with self.subTest(mixed=field), patch.object(publisher, "dashboard_data",
                    side_effect=lambda analysis, root: {**self.dataset(analysis, root), field: {}}), \
                    self.assertRaises(ValueError):
                self.private()
            self.assertFalse(self.out.exists())
        self.assertEqual((tree(self.stage), tree(prior)), before)

    def test_versioned_assessed_zero_unavailable_and_header_attestation_distinct(self):
        for status, assessed in (("Posted", 1), ("Cancel", 0)):
            raw = self.fx.fx.source("zero-" + status + ".csv",
                fixture.row("951", "951", item="30000.00", contract="30000.00", status=status),
                fixture.tender("951"))
            stage, _ = self.fx.fx.stage(self.base, raw, "zero-stage-" + status)
            report = cli.report(stage)
            output, ordinary = self.root / ("zero-private-" + status), self.root / ("zero-default-" + status)
            self.private(stage=stage, output=output)
            self.run_cli("--data", stage, "--output", ordinary)
            self.unchanged_artifacts(ordinary, output, {KEY: report, BINDING: self.binding(stage)})
            self.assertEqual((report["status"], report["leads"], report["coverage"]["assessed_digest_awards"]),
                             ("assessed" if assessed else "unavailable", [], assessed))
        headings = [name for name in COLUMNS if name != "Calendar Type"]
        rows = [{k: v for k, v in row.items() if k != "Calendar Type"} for row in (
            fixture.row("961", "961", item="29999.99", contract="30000.00"),
            fixture.tender("961"))]
        raw = staging.csv_file(self.root / "known-layout.csv", headings, rows)
        stage, _ = self.fx.fx.stage(self.base, raw, "known-layout")
        report = cli.report(stage)
        self.assertEqual([lead["award_reference"] for lead in report["leads"]], ["961"])
        self.assertNotIn("calendar_type", report["leads"][0]["fingerprint_fields"])
        lay = self.root / "known-layout-private"
        self.private(stage=stage, output=lay)
        bound = synthetic.payload(lay / HTML)
        self.assertEqual(bound[KEY], report)
        self.assertEqual(bound[BINDING], self.binding(stage))
        source, = [e for e in bound[BINDING]["editions"] if e["source_sha256"] == sha256(raw)]
        self.assertEqual((source["raw_field_count"], source["unavailable_optional_fields"]),
                         (len(COLUMNS) - 1, ["calendar_type"]))
        manifest_path = stage / PROV
        manifest = staging.json_file(manifest_path)
        selected, = [e for e in manifest["files"] if e["source_sha256"] == sha256(raw)]
        selected["count"].pop("national_records")
        manifest_path.write_bytes(bundle.json_bytes(manifest))
        report = cli.report(stage)
        self.assertEqual((report["status"], report["leads"], report["coverage"]["header_unattested_award_rows"]),
                         ("unavailable", [], 1))
        lost = self.root / "unknown-count-private"
        self.private(stage=stage, output=lost)
        doc = synthetic.payload(lost / HTML)
        self.assertEqual(doc[KEY], report)
        self.assertEqual(doc[BINDING], self.binding(stage))
        source, = [e for e in doc[BINDING]["editions"] if e["source_sha256"] == sha256(raw)]
        self.assertIsNone(source["national_records"])

    def test_unversioned_or_broken_archive_and_prior_outputs_preserved(self):
        self.assertEqual(cli.report(self.base)["coverage"], None)
        with self.assertRaises(ValueError):
            self.private(stage=self.base)
        for name, bad in ((PROV, None), (ARCHIVE, None), (ARCHIVE, b'{"duplicate":1,"duplicate":2}\n'),
                          (PROV, b'{"files":[],"files":[]}')):
            path = self.stage / name
            original = path.read_bytes()
            try:
                if bad is None:
                    path.unlink()
                else:
                    path.write_bytes(bad)
                before = tree(self.stage)
                with self.subTest(name=name, bad=bad), self.assertRaises(ValueError):
                    self.private()
                self.assertEqual(tree(self.stage), before)
            finally:
                path.write_bytes(original)
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_actual_render_failure_and_late_destination_replacement_fail_closed(self):
        before = tree(self.stage)
        def partial(analysis, output, data_dir, shell, **kwargs):
            (Path(output) / HTML).write_bytes(b"incomplete scratch output")
            raise OSError("synthetic disk failure")
        with patch.object(publisher, "_publish", side_effect=partial), self.assertRaises(OSError):
            self.private()
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob(".bantay-private-*")))
        def occupy(_):
            self.out.mkdir()
            (self.out / "sentinel.txt").write_bytes(PRIVATE.encode())
            return self.analysis()
        with patch.object(publisher, "analyze", side_effect=occupy), self.assertRaises((OSError, ValueError)):
            self.private()
        self.assertEqual(tree(self.out), {"sentinel.txt": PRIVATE.encode()})
        current, moved = self.root / "parent", self.root / "moved"
        current.mkdir()
        (current / "old.txt").write_bytes(b"old parent")
        def replace(_):
            current.rename(moved)
            current.mkdir()
            (current / "new.txt").write_bytes(b"new parent")
            return self.analysis()
        output = current / "new-output"
        with patch.object(publisher, "analyze", side_effect=replace), self.assertRaises((OSError, ValueError)):
            self.private(output=output)
        self.assertFalse(output.exists())
        self.assertEqual(tree(current), {"new.txt": b"new parent"})
        self.assertEqual(tree(moved), {"old.txt": b"old parent"})
        self.assertEqual(tree(self.stage), before)


if __name__ == "__main__":
    unittest.main()
