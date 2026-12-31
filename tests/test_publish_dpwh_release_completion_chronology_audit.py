"""Public writer/original-release/actual scoring-copy contract for private DPWH leads."""
from contextlib import redirect_stderr, redirect_stdout
import gzip
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import dpwh_release_chronology_fixture as fx
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology
import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_tender_closing_clock_audit as synthetic


FLAG = "--include-dpwh-release-completion-chronology-audit"
KEY = "dpwh_release_completion_chronology_audit"
HTML = "Bantay_Kontrata_Dashboard.html"
OUTSIDE = "Private synthetic nationwide title, outside selected edition"
TITLE = "Fictional bridge, Tagum City\r\nsecond line &amp; pump"
PROVENANCE = "provenance.json"
PROJECTION = "tagum_dpwh.csv"


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class DPWHPrivateChronologyPublisherTests(unittest.TestCase):
    @staticmethod
    def run_cli(*args):
        with patch.object(sys, "argv", ["publish_dashboard.py", *map(str, args)]), \
                redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            publisher.main()

    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.original = self.tmp / "national.csv.gz"
        self.rows = [fx.project("SYN-OUT", title=OUTSIDE), fx.project("SYN-IN", title=TITLE),
                     fx.project("SYN-EQUAL", end=fx.START), fx.project("SYN-UNKNOWN", end="")]
        self.raw = gzip.compress(fx.csv_bytes(self.rows), mtime=0)
        self.original.write_bytes(self.raw)
        # The projection is reordered. The original ordinal must not become an index in it.
        self.projected = list(reversed(self.rows[1:]))
        self.edition, self.rid = fx.seal(self.tmp, "packet", self.projected, fx.sha(self.raw),
                                         input_rows=len(self.rows))
        self.root = self.edition.parent.parent
        self.stage = self.tmp / "curated-input"
        shutil.copytree(self.edition / "data", self.stage)
        self.out = self.tmp / "private-review"
        self.expected = audit_dpwh_release_completion_chronology(
            self.original, release_root=self.root, release_id=self.rid)
        # Only the expensive model fit and dataset assembly are replaced. The actual
        # parser, release verifier, original CSV reader, data-copy and artifact writers run.
        self.fit = self.enterContext(patch.object(publisher, "analyze",
                                                  side_effect=lambda _: synthetic.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    def dataset(self, _, data_dir):
        return {"award": {"records": [{"record_id": "SYN-IN", "anomaly_score": 0.85}]},
                "tender": {"records": [{"bid_reference": "902", "anomaly_score": 0.7}]},
                "projects": [{"dpwh_contract_id": r["dpwh_contract_id"], "project_name": r["title"],
                              "project_status": r["status"], "start_date": r["start_date"],
                              "actual_completion_date": r["actual_end_date"]} for r in self.projected],
                "dpwh": {"metrics": {"n_flags": 0}},
                "model_inputs": bundle.model_inputs(data_dir, publisher.ROOT)}

    def flags(self):
        return [FLAG, "--dpwh-original", self.original, "--dpwh-source-release-root", self.root,
                "--dpwh-source-release-id", self.rid]

    def publish_private(self, dest=None):
        self.run_cli(*self.flags(), "--data", self.stage, "--output", self.out if dest is None else dest)

    def test_exact_historical_row_distinct_snapshots_unchanged_exports_and_default(self):
        before = files(self.root)
        self.publish_private()
        data = synthetic.payload(self.out / HTML)
        private_snapshot = data.pop("snapshot_id")
        self.assertEqual(private_snapshot, synthetic.snapshot(data))
        r = data.pop(KEY)
        self.assertEqual(r, self.expected)
        self.assertEqual(r["release"]["release_id"], self.rid)
        source_snapshot = bundle.verify_release(self.edition, self.rid)["snapshot_id"]
        self.assertEqual(r["release"]["snapshot_id"], source_snapshot)
        self.assertNotEqual(private_snapshot, source_snapshot)
        lead, = r["leads"]
        self.assertEqual(lead, {"dpwh_contract_id": "SYN-IN", "source_csv_row": 3,
            "source_sha256": fx.sha(self.raw), "raw_cells": {
                "dpwh_contract_id": "SYN-IN", "title": TITLE, "status": "Completed",
                "start_date": fx.START, "actual_end_date": fx.BEFORE}})
        c = r["coverage"]
        self.assertEqual(tuple(c[k] for k in ("source_rows", "projection_rows", "out_of_scope_ids",
            "lead_ids", "no_reversal_ids", "unassessed_ids", "unbound_projection_ids")), (4, 3, 1, 1, 1, 1, 0))
        self.assertNotIn(OUTSIDE.encode(), (self.out / HTML).read_bytes())

        plain = self.tmp / "ordinary"
        self.run_cli("--data", self.stage, "--output", plain)
        first = files(plain)
        ordinary = synthetic.payload(plain / HTML)
        self.assertNotIn(KEY, ordinary)
        public_snapshot = ordinary.pop("snapshot_id")
        self.assertEqual(data, ordinary)
        self.assertNotEqual(private_snapshot, public_snapshot)
        self.assertNotIn(self.rid.encode(), first[HTML])
        ranks = {n: b for n, b in first.items() if n.endswith(".csv")}
        self.assertEqual(len(ranks), 5)
        private_files = files(self.out)
        self.assertEqual(set(first), set(private_files))
        self.assertEqual(ranks, {n: private_files[n] for n in ranks})
        metrics, base = (json.loads(x["validation.json"]) for x in (private_files, first))
        self.assertEqual((metrics.pop("snapshot_id"), base.pop("snapshot_id")), (private_snapshot, public_snapshot))
        self.assertEqual(metrics, base)
        self.run_cli("--data", self.stage, "--output", plain)
        self.assertEqual(files(plain), first)
        self.assertEqual((files(self.root), self.original.read_bytes()), (before, self.raw))

    def test_wrong_container_wrong_edition_or_unverified_frame_never_fit_or_render(self):
        plain = self.tmp / "national.csv"
        plain.write_bytes(gzip.decompress(self.raw))
        before = files(self.root)
        for orig, rid, root in ((plain, self.rid, self.root), (self.original, "0" * 64, self.root),
                                (self.original, self.rid, self.tmp / "no-implicit-active")):
            with self.subTest(orig=orig.name, rid=rid), self.assertRaises((ValueError, SystemExit)):
                self.run_cli(FLAG, "--dpwh-original", orig, "--dpwh-source-release-root", root,
                    "--dpwh-source-release-id", rid, "--data", self.stage, "--output", self.out)
            self.fit.assert_not_called()
            self.assertFalse(self.out.exists())
        self.assertEqual(files(self.root), before)

    def test_every_option_is_explicit_and_unbound_options_cannot_leak(self):
        groups = [[FLAG], ["--dpwh-original", self.original], ["--dpwh-source-release-root", self.root],
                  ["--dpwh-source-release-id", self.rid], ["--data", self.stage], ["--output", self.out]]
        before = files(self.root)
        for omitted in range(len(groups)):
            with self.subTest(omitted=groups[omitted][0]), self.assertRaises(SystemExit) as err:
                self.run_cli(*(x for i, group in enumerate(groups) if i != omitted for x in group))
            self.assertEqual(err.exception.code, 2)
        for duplicate in groups[:6]:
            with self.subTest(repeated=duplicate[0]), self.assertRaises(SystemExit) as err:
                self.run_cli(*(x for group in groups for x in group), *duplicate)
            self.assertEqual(err.exception.code, 2)
        for pos, abbrev in ((0, "--include-dpwh-release-completion-chronology"),
                            (1, "--dpwh-orig"), (2, "--dpwh-source-release-ro"),
                            (3, "--dpwh-source-release-i"), (4, "--dat"), (5, "--out")):
            shortened = [g[:] for g in groups]
            shortened[pos][0] = abbrev
            with self.subTest(short=abbrev), self.assertRaises(SystemExit) as err:
                self.run_cli(*(x for g in shortened for x in g))
            self.assertEqual(err.exception.code, 2)
        # The verification inputs never request a workflow or select a source on their own.
        for group in groups[1:4]:
            with self.subTest(orphan=group[0]), self.assertRaises(SystemExit) as err:
                self.run_cli("--data", self.stage, "--output", self.out, *group)
            self.assertEqual(err.exception.code, 2)
        for tail in (("--release-root", self.root), ("--release-root", self.root, "--activate"),
                     ("--release-root", self.root, "--activate-existing", self.rid),
                     ("--output", self.out, "--release-root", self.root), ("--output", self.out, "--activate")):
            with self.subTest(tail=tail), self.assertRaises(SystemExit) as err:
                self.run_cli(*self.flags(), "--data", self.stage, *tail)
            self.assertEqual(err.exception.code, 2)
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())
        self.assertEqual(files(self.root), before)

    def test_refuse_existing_dest_and_nesting_before_fit(self):
        existing = self.tmp / "keep"
        existing.mkdir()
        (existing / "previous-report.html").write_bytes(b"existing reviewer output")
        before = files(self.root), files(self.stage)
        for target in (existing, self.tmp / "absent-parent" / "out", self.stage / "out",
                       self.edition / "dashboard", self.edition / "out", self.root / "out"):
            with self.subTest(target=target), self.assertRaises((ValueError, SystemExit, OSError)):
                self.publish_private(target)
            self.fit.assert_not_called()
            self.assertEqual(files(existing), {"previous-report.html": b"existing reviewer output"})
            self.assertEqual((files(self.root), files(self.stage)), before)

    def test_explicit_stage_and_actual_scoring_copy_must_match_raw_digests(self):
        # Only record separators change; decoded fields (including a quoted CRLF
        # inside a title), normalized text hashes and the narrow lead are unchanged.
        before = files(self.root)
        for name in (PROJECTION, PROVENANCE):
            orig = (self.stage / name).read_bytes()
            altered = (fx.csv_bytes(self.projected, fields=fx.PROJECTION_FIELDS, newline="\n")
                       if name == PROJECTION else orig.replace(b"\n", b"\r\n"))
            self.assertNotEqual(altered, orig)
            self.assertEqual(altered.decode().replace("\r\n", "\n"), orig.decode().replace("\r\n", "\n"))
            for where in ("explicit stage", "scoring copy"):
                with self.subTest(name=name, where=where):
                    def copy(src, dst):
                        bundle.copy_release_data(src, dst)
                        if where == "scoring copy":
                            (Path(dst) / name).write_bytes(altered)
                    try:
                        if where == "explicit stage":
                            (self.stage / name).write_bytes(altered)
                        with patch.object(publisher, "copy_release_data", side_effect=copy), \
                                self.assertRaises((ValueError, SystemExit)):
                            self.publish_private()
                        self.fit.assert_not_called()
                        self.assertFalse(self.out.exists())
                    finally:
                        (self.stage / name).write_bytes(orig)
        self.assertEqual(files(self.root), before)

    def test_only_frozen_scoring_input_is_used_after_copy(self):
        captured = {}
        def copy_then_change_input(src, dst):
            bundle.copy_release_data(src, dst)
            captured["dst"] = Path(dst)
            (Path(src) / PROJECTION).write_bytes(b"changed after copy\n")
        def fit(root):
            self.assertEqual(Path(root), captured["dst"])
            self.assertNotEqual(Path(root).resolve(), self.stage.resolve())
            self.assertEqual(fx.sha((Path(root) / PROJECTION).read_bytes()),
                             self.expected["release"]["projection_sha256"])
            self.assertEqual(fx.sha((Path(root) / PROVENANCE).read_bytes()),
                             self.expected["release"]["provenance_sha256"])
            return synthetic.analysis_fixture()
        with patch.object(publisher, "copy_release_data", side_effect=copy_then_change_input), \
                patch.object(publisher, "analyze", side_effect=fit) as called:
            self.publish_private()
        called.assert_called_once()
        self.assertEqual(synthetic.payload(self.out / HTML)[KEY], self.expected)
        self.assertEqual((self.stage / PROJECTION).read_bytes(), b"changed after copy\n")

    def test_changed_scoring_inputs_during_fit_prevent_publication(self):
        before = files(self.root)
        def fit_then_change(root):
            result = synthetic.analysis_fixture()
            p = Path(root) / PROVENANCE
            p.write_bytes(p.read_bytes() + b"\n")
            return result
        with patch.object(publisher, "analyze", side_effect=fit_then_change) as called, \
                self.assertRaises((ValueError, SystemExit)):
            self.publish_private()
        called.assert_called_once()
        self.assertFalse(self.out.exists())
        self.assertEqual(files(self.root), before)

    def test_write_failure_and_late_destination_collision_preserve_existing_files(self):
        def render_fails(analysis, output, data_dir, shell, *, dataset):
            # Simulate a write error after the first synthetic artifact is written.
            (output / HTML).write_bytes(b"partial synthetic")
            raise OSError("simulated fixture failure")
        with patch.object(publisher, "_publish", side_effect=render_fails), self.assertRaises(OSError):
            self.publish_private()
        self.assertFalse(self.out.exists())

        def competing_output(_):
            self.out.mkdir()
            (self.out / "notes.txt").write_bytes(b"reviewer has already reserved this directory")
            return synthetic.analysis_fixture()
        with patch.object(publisher, "analyze", side_effect=competing_output), \
                self.assertRaises((OSError, ValueError, SystemExit)):
            self.publish_private()
        self.assertEqual(files(self.out), {"notes.txt": b"reviewer has already reserved this directory"})

    def test_zero_leads_is_not_zero_assessed(self):
        # Compare two new verified source editions: one recorded nonreversal
        # and one incomplete source row. Both have an empty list, not equal coverage.
        for ending, assessed, unknown in ((fx.START, 1, 0), ("", 0, 1)):
            with self.subTest(ending=ending):
                self.projected = [fx.project("SYN-SAME", end=ending)]
                raw = fx.csv_bytes(self.projected)
                self.original = self.tmp / f"national-{assessed}.csv"
                self.original.write_bytes(raw)
                self.edition, self.rid = fx.seal(self.tmp, f"packet-{assessed}", self.projected, fx.sha(raw))
                self.stage = self.tmp / f"stage-{assessed}"
                shutil.copytree(self.edition / "data", self.stage)
                out = self.tmp / f"private-{assessed}"
                self.publish_private(out)
                report = synthetic.payload(out / HTML)[KEY]
                self.assertEqual(report["leads"], [])
                cov = report["coverage"]
                self.assertEqual((cov["projection_rows"], cov["assessed_ids"], cov["no_reversal_ids"],
                                  cov["unassessed_ids"], cov["unbound_projection_ids"]),
                                 (1, assessed, assessed, unknown, 0))

    def test_foreign_report_is_not_an_input_to_ordinary_publish(self):
        # No stored JSON report, even one with superficially valid release IDs,
        # authorizes private evidence. Only the explicit verified path generates the report.
        foreign = json.loads(json.dumps(self.expected))
        foreign["leads"][0]["raw_cells"]["title"] = "SYNTHETIC UNVERIFIED ROW"
        (self.stage / f"{KEY}.json").write_text(json.dumps(foreign), encoding="utf-8")
        plain = self.tmp / "ordinary"
        self.run_cli("--data", self.stage, "--output", plain)
        self.assertNotIn(KEY, synthetic.payload(plain / HTML))
        self.publish_private()
        self.assertEqual(synthetic.payload(self.out / HTML)[KEY], self.expected)
        self.assertNotIn(b"SYNTHETIC UNVERIFIED ROW", (self.out / HTML).read_bytes())
        with self.assertRaises(ValueError):
            publisher.publish(synthetic.analysis_fixture(), self.tmp / "unverified", self.stage,
                              dataset={**self.dataset(None, self.stage), KEY: foreign})
        self.assertFalse((self.tmp / "unverified").exists())
