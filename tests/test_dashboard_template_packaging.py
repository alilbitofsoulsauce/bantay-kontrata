"""Regression tests for literal, fail-closed assembly of the offline dashboard."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pandas as pd

import publish_dashboard as publisher


WORKFLOW = "__REVIEW_WORKFLOW__"
DATA = "__DASHBOARD_DATA__"


def analysis_fixture():
    award = {field: None for field in publisher.AWARD_EXPORT}
    award.update(record_id="A-1", anomaly_score=0.5)
    tender = {field: None for field in publisher.TENDER_EXPORT}
    tender.update(bid_reference="T-1", published_date="2026-01-02", anomaly_score=0.5)
    links = pd.DataFrame({"case_id": []})
    return {
        "award_rows": pd.DataFrame([award]),
        "tender": {"eval": pd.DataFrame([tender])},
        "data": SimpleNamespace(award_register=links, award_links=links, unresolved_links=links),
        "metrics": {},
    }


class DashboardTemplatePackagingTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.template = self.root / "dashboard_template.html"
        self.workflow = self.root / "review_workflow.js"
        self.workflow.write_text("// synthetic workflow", encoding="utf-8")
        self.enterContext(patch.object(publisher, "ROOT", self.root))

    def test_bad_marker_count_preserves_existing_outputs_and_creates_no_new_output(self):
        out = self.root / "published"
        out.mkdir()
        sentinels = {
            "Bantay_Kontrata_Dashboard.html": b"previous dashboard",
            "validation.json": b"previous validation",
        }
        for name, content in sentinels.items():
            (out / name).write_bytes(content)
        fresh = self.root / "never-created"
        for bad, good in ((WORKFLOW, DATA), (DATA, WORKFLOW)):
            for count in (0, 2):
                self.template.write_text(good + bad * count, encoding="utf-8")
                for destination in (out, fresh):
                    with self.subTest(marker=bad, count=count, destination=destination.name):
                        with self.assertRaises(ValueError) as error:
                            publisher.publish({}, destination, dataset={})
                        self.assertIn(bad, str(error.exception))
                        self.assertIn(str(count), str(error.exception))
                        self.assertFalse(fresh.exists())
                        self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, sentinels)

    def test_overlapping_spellings_are_not_independent_slots(self):
        out = self.root / "output"
        for first, second in ((WORKFLOW, DATA), (DATA, WORKFLOW)):
            for shared in (1, 2):
                cases = (
                    first + second[shared:],
                    first + first[shared:] + "|" + second,
                )
                for content in cases:
                    with self.subTest(template=content):
                        self.template.write_text(content, encoding="utf-8")
                        with self.assertRaises(ValueError):
                            publisher.publish({}, out, dataset={})
                        self.assertFalse(out.exists())

    def test_adjacent_non_overlapping_slots_are_valid(self):
        for first, second in ((WORKFLOW, DATA), (DATA, WORKFLOW)):
            with self.subTest(order=first):
                self.template.write_text(first + second, encoding="utf-8")
                out = self.root / "synthetic"
                html = publisher.publish(analysis_fixture(), out, dataset={}).read_text(encoding="utf-8")
                identity = json.loads((out / "validation.json").read_text(encoding="utf-8"))["snapshot_id"]
                data = '{"snapshot_id":"' + identity + '"}'
                fragments = {DATA: data, WORKFLOW: "// synthetic workflow"}
                self.assertEqual(html, fragments[first] + fragments[second])

    def test_direct_cli_rejects_bad_template_before_analysis(self):
        self.template.write_text(DATA, encoding="utf-8")
        out = self.root / "output"
        with (
            patch.object(sys, "argv", ["publish_dashboard.py", "--output", str(out)]),
            patch.object(publisher, "analyze") as analyze,
            self.assertRaisesRegex(ValueError, WORKFLOW),
        ):
            publisher.main()
        analyze.assert_not_called()
        self.assertFalse(out.exists())

    def test_release_rejects_bad_template_before_staging_or_activation(self):
        self.template.write_text(WORKFLOW, encoding="utf-8")
        releases = self.root / "releases"
        with (
            patch.object(publisher, "copy_release_data") as stage_inputs,
            patch.object(publisher, "activate_release") as activate,
            self.assertRaisesRegex(ValueError, DATA),
        ):
            publisher.publish_release(self.root / "unused-input", releases, activate=True)
        stage_inputs.assert_not_called()
        activate.assert_not_called()
        self.assertFalse(releases.exists())

    def test_activating_an_existing_release_does_not_need_a_template(self):
        releases = self.root / "releases"
        with (
            patch.object(sys, "argv", ["publish_dashboard.py", "--release-root",
                                       str(releases), "--activate-existing", "prior-release"]),
            patch.object(publisher, "activate_release") as activate,
            patch("builtins.print"),
        ):
            publisher.main()
        activate.assert_called_once_with(releases, "prior-release")

    def test_only_original_slots_expand_in_either_order_and_json_round_trips(self):
        # Backslashes and marker names in either input are literal text, not substitutions.
        workflow = rf'const sample = "{DATA} {WORKFLOW} \\1";'
        self.workflow.write_text(workflow, encoding="utf-8")
        original = {"text": rf"café <value> {DATA} {WORKFLOW} \1"}
        identity = sha256(json.dumps(original, ensure_ascii=True, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()
        expected_data = {**original, "snapshot_id": identity}
        analysis = analysis_fixture()
        for a, b in ((WORKFLOW, DATA), (DATA, WORKFLOW)):
            with self.subTest(order=a):
                self.template.write_text(f"HEAD|{a}|{b}|END", encoding="utf-8")
                out = self.root / "synthetic"
                html = publisher.publish(analysis, out, dataset=original).read_text(encoding="utf-8")
                start, first, second, end = html.split("|")
                self.assertEqual((start, end), ("HEAD", "END"))
                fragments = {a: first, b: second}
                self.assertEqual(fragments[WORKFLOW], workflow)
                self.assertNotIn("<", fragments[DATA])
                self.assertIn(r"\u003cvalue>", fragments[DATA])
                self.assertEqual(json.loads(fragments[DATA]), expected_data)
                self.assertEqual(json.loads((out / "validation.json").read_text(encoding="utf-8")),
                                 {"snapshot_id": identity})
                self.assertNotIn("snapshot_id", original)


if __name__ == "__main__":
    unittest.main()
