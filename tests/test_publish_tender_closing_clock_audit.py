"""Opt-in clock evidence is tied to the scoring input copy; no real procurement data."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pandas as pd

import publish_dashboard as publisher
import release_bundle as bundle
from tools.audit_tender_closing_clocks import report as audit_report


KEY = "tender_closing_clock_audit"
MARKER = '<script id="dataset" type="application/json">'


def snapshot(data):
    return sha256(json.dumps(data, separators=(",", ":"), sort_keys=True,
                             ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def payload(path):
    html = path.read_text(encoding="utf-8")
    return json.loads(html.split(MARKER, 1)[1].split("</script>", 1)[0])


def analysis_fixture():
    award = dict.fromkeys(publisher.AWARD_EXPORT)
    award.update(record_id="A-1", anomaly_score=0.85)
    tend = dict.fromkeys(publisher.TENDER_EXPORT)
    tend.update(bid_reference="902", published_date="2026-01-02", anomaly_score=0.7)
    awards, tenders = pd.DataFrame([award]), pd.DataFrame([tend])
    links = pd.DataFrame({"key": []})
    return {"award_rows": awards, "award": {"eval": awards}, "tender": {"eval": tenders},
            "dpwh": {"eval": []}, "data": SimpleNamespace(award_register=links, award_links=links,
                                                           unresolved_links=links),
            "metrics": {kind: {"n_flags": 0} for kind in ("award", "tender", "dpwh")}}


def write_stage(root, changed=False):
    official = root / "official"
    official.mkdir(parents=True, exist_ok=True)
    entries, events = [], []
    for index, digest in enumerate(("a" * 64, "b" * 64)):
        raw = "19/10/2026 " + ("15:00" if index and not changed else "09:00")
        entry = {"release": "2026Q4", "source_sha256": digest, "count": {"tagum_line_item_rows": 1},
                 "value_origin": "decoded_source_cells", "observed_at": "2026-11-01T00:00:00Z"}
        entries.append(entry)
        events.append({"source_release": entry["release"], "source_sha256": digest,
                       "source_record_number": "1", "case_ids": {"tender": "philgeps:tender:101"},
                       "value_origin": entry["value_origin"], "observed_at": entry["observed_at"],
                       "values": {"bid_reference": "101", "closing_date": raw}})
    (official / "provenance.json").write_text(
        json.dumps({"evidence_schema_version": 1, "files": entries}), encoding="utf-8")
    (official / "source_observations.jsonl").write_text(
        "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")


class TenderClockPublicationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.src = self.base / "stage"
        write_stage(self.src)
        self.shell = self.base / "code"
        self.shell.mkdir()
        (self.shell / "dashboard_template.html").write_text(
            MARKER + "__DASHBOARD_DATA__</script>\n__REVIEW_WORKFLOW__", encoding="utf-8")
        (self.shell / "review_workflow.js").write_text("// QA only", encoding="utf-8")
        for name in bundle.MODEL_SOURCES:
            (self.shell / name).write_text("# Synthetic model source\n", encoding="utf-8")
        self.enterContext(patch.object(publisher, "ROOT", self.shell))
        self.analysis = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: analysis_fixture()))
        self.assemble = self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.base_dataset))

    def base_dataset(self, analysis, root):
        return {"tender": {"records": [{"bid_reference": "902", "anomaly_score": 0.7}]},
                "model_inputs": bundle.model_inputs(root, self.shell)}

    def run_cli(self, *args):
        with patch.object(sys, "argv", ["publish_dashboard.py", *map(str, args)]), \
                redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            publisher.main()

    def test_direct_default_bytes_and_opt_in_at_same_root_preserve_ranked_exports(self):
        # A normalized-data caller can still render the legacy payload exactly.
        plain, candidate, reference = [self.base / name for name in ("plain", "candidate", "reference")]
        self.run_cli("--data", self.src, "--output", plain)
        base = self.base_dataset(None, self.src)
        publisher.publish(analysis_fixture(), reference, self.src, dataset=base)
        for file in reference.iterdir():
            self.assertEqual((plain / file.name).read_bytes(), file.read_bytes())
        self.run_cli("--include-tender-clock-audit", "--data", self.src, "--output", candidate)
        plain_data = payload(plain / "Bantay_Kontrata_Dashboard.html")
        final_data = payload(candidate / "Bantay_Kontrata_Dashboard.html")
        self.assertNotIn(KEY, plain_data)
        expected = audit_report(self.src)
        self.assertEqual(len(expected["leads"]), 1)
        self.assertEqual(final_data[KEY], expected)
        final_id = final_data.pop("snapshot_id")
        self.assertEqual(final_id, snapshot(final_data))
        self.assertNotEqual(final_id, plain_data.pop("snapshot_id"))
        self.assertEqual(final_data.pop(KEY), expected)
        self.assertEqual(final_data, plain_data)
        self.assertEqual([row["bid_reference"] for row in final_data["tender"]["records"]], ["902"])
        ranked = list(candidate.glob("*.csv"))
        self.assertEqual(len(ranked), 5)
        for csv in ranked:
            self.assertEqual(csv.read_bytes(), (plain / csv.name).read_bytes())
        old_metrics, new_metrics = (json.loads((out / "validation.json").read_text(encoding="utf-8"))
                                    for out in (plain, candidate))
        self.assertEqual(new_metrics.pop("snapshot_id"), final_id)
        self.assertEqual(old_metrics.pop("snapshot_id"), snapshot(base))
        self.assertEqual(old_metrics, new_metrics)

    def test_sealed_report_uses_immutable_copied_source_not_late_original(self):
        root = self.base / "local-seal"
        plain_id, plain = publisher.publish_release(self.src, root)
        expected = audit_report(self.src)

        def real_copy_then_revise_original(source, destination):
            bundle.copy_release_data(source, destination)
            write_stage(source, changed=True)

        with patch.object(publisher, "copy_release_data", side_effect=real_copy_then_revise_original):
            self.run_cli("--data", self.src, "--release-root", root, "--include-tender-clock-audit")
        new, = [p for p in (root / "editions").iterdir() if p.name != plain_id]
        manifest = bundle.verify_release(new, new.name)
        old_manifest = bundle.verify_release(plain, plain_id)
        self.assertFalse((root / "active.json").exists())
        self.assertNotEqual(manifest["snapshot_id"], old_manifest["snapshot_id"])
        self.assertEqual(manifest["model_input_id"], old_manifest["model_input_id"])
        self.assertEqual((new / bundle.MODEL_INPUT_NAME).read_bytes(), (plain / bundle.MODEL_INPUT_NAME).read_bytes())
        self.assertEqual((new / bundle.CASE_INDEX_NAME).read_bytes(), (plain / bundle.CASE_INDEX_NAME).read_bytes())
        self.assertEqual(audit_report(self.src)["leads"], [])
        self.assertEqual(audit_report(new / "data"), expected)
        result = payload(new / bundle.DASHBOARD_PATH)
        self.assertEqual(result[KEY], expected)
        for csv in (new / "dashboard").glob("*.csv"):
            self.assertEqual(csv.read_bytes(), (plain / "dashboard" / csv.name).read_bytes())

    def test_changed_clock_evidence_in_copy_aborts_without_writing_or_installing(self):
        def divergent_copy(source, destination):
            bundle.copy_release_data(source, destination)
            write_stage(destination, changed=True)

        out, releases = self.base / "out", self.base / "releases"
        with patch.object(publisher, "copy_release_data", side_effect=divergent_copy):
            for args in (("--output", out), ("--release-root", releases, "--activate")):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    self.run_cli("--include-tender-clock-audit", "--data", self.src, *args)
        self.assertFalse(out.exists())
        self.assertFalse((releases / "editions").exists())
        self.assertFalse((releases / "active.json").exists())
        self.assertEqual(len(audit_report(self.src)["leads"]), 1)

    def test_legacy_unavailable_is_explicit_and_not_a_zero_assessment(self):
        official = self.src / "official"
        (official / "source_observations.jsonl").unlink()
        (official / "provenance.json").write_text(json.dumps({"files": [
            {"release": "2025Q1", "source_sha256": "e"*64, "count": {"tagum_line_item_rows": 0}}
        ]}), encoding="utf-8")
        out = self.base / "out"
        self.run_cli("--include-tender-clock-audit", "--data", self.src, "--output", out)
        report = payload(out / "Bantay_Kontrata_Dashboard.html")[KEY]
        self.assertEqual((report["status"], report["coverage"], report["leads"]), ("unavailable", None, []))

    def test_invalid_archive_preserves_existing_output_and_installed_active_release(self):
        out, releases = self.base / "out", self.base / "releases"
        out.mkdir()
        previous = out / "Bantay_Kontrata_Dashboard.html"
        previous.write_bytes(b"previous")
        old_id, _ = publisher.publish_release(self.src, releases, activate=True)
        pointer = (releases / "active.json").read_bytes()
        (self.src / "official" / "source_observations.jsonl").unlink()
        for args in (("--output", out), ("--release-root", releases, "--activate")):
            with self.subTest(args=args), self.assertRaises((OSError, ValueError, SystemExit)):
                self.run_cli("--include-tender-clock-audit", "--data", self.src, *args)
        self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, {previous.name: b"previous"})
        self.assertEqual([p.name for p in (releases / "editions").iterdir()], [old_id])
        self.assertEqual((releases / "active.json").read_bytes(), pointer)

    def test_cli_refuses_unscoped_or_ambiguous_clock_builds_before_effect(self):
        for args in [("--output", self.base / "scratch"),
                     ("--data", self.src),
                     ("--data", self.src, "--release-root", self.base / "seal", "--activate-existing", "f"*64),
                     ("--data", self.src, "--output", self.base / "scratch", "--release-root", self.base / "seal"),
                     ("--data", self.src, "--output", self.base / "scratch", "arbitrary.json")]:
            with self.subTest(args=args), patch.object(publisher, "activate_release") as activate, \
                    self.assertRaises(SystemExit) as error:
                self.run_cli("--include-tender-clock-audit", *args)
            self.assertEqual(error.exception.code, 2)
            activate.assert_not_called()
        self.analysis.assert_not_called()
        self.assertFalse((self.base / "scratch").exists())
        self.assertFalse((self.base / "seal").exists())


if __name__ == "__main__":
    unittest.main()
