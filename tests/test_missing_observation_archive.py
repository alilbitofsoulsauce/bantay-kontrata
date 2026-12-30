"""A spreadsheet-safe CSV projection cannot replace an edition's decoded cells."""
import csv
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import stat
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_refresh_official as staging
from refresh_official import LINE_FILE, write_snapshot
from source_observations import OBSERVATIONS_FILE, sha256
from tools import audit_award_bid_references as audit


def fingerprint(root):
    return {p.relative_to(root): (sha256(p), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


class MissingObservationArchiveTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.base = self.fx.fixture_base()
        self.intake = self.fx.source(
            "edition.csv",
            staging.source_fields("101", **{"Notice Title": "- Synthetic lot"}),
            staging.source_fields("102", **{"Notice Title": "'- Synthetic lot"}),
        )

    def versioned(self):
        first, _ = self.fx.stage(self.base, self.intake, "first")
        return first

    def assert_rejected(self, base):
        before = fingerprint(self.fx.root)
        destination = self.fx.root / "fresh-output-parent" / "later"
        with self.assertRaisesRegex(ValueError, "source_observations[.]jsonl"):
            write_snapshot(base, self.intake, "2026Q4", staging.SOURCE, destination)
        self.assertFalse(destination.parent.exists(), "a failed stage must not create output")
        self.assertEqual(fingerprint(self.fx.root), before)

    def test_missing_versioned_archive_cannot_replay_a_csv_projection(self):
        first = self.versioned()
        (first / "official" / OBSERVATIONS_FILE).unlink()
        self.assert_rejected(first)
        # A reviewer tool reading the damaged input directly must not return an empty audit.
        before = fingerprint(self.fx.root)
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = audit.main(["--stage-dir", str(first)])
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(json.loads(err.getvalue()), {
            "status": "error", "error": "invalid_or_incomplete_stage",
        })
        self.assertEqual(fingerprint(self.fx.root), before)

    def test_schema_marker_alone_requires_archive_even_without_decoded_edition(self):
        path = self.base / "official" / "provenance.json"
        manifest = staging.json_file(path)
        for marker in (1, None):
            with self.subTest(marker=marker):
                manifest["evidence_schema_version"] = marker
                path.write_text(json.dumps(manifest), encoding="utf-8")
                self.assert_rejected(self.base)

    def test_unversioned_manifest_with_decoded_or_unknown_origin_cannot_bootstrap(self):
        first = self.versioned()
        (first / "official" / OBSERVATIONS_FILE).unlink()
        path = first / "official" / "provenance.json"
        manifest = staging.json_file(path)
        del manifest["evidence_schema_version"]
        edition, = (e for e in manifest["files"] if e["release"] == "2026Q4")
        for origin in ("decoded_source_cells", "future_unknown_origin", None):
            with self.subTest(origin=origin):
                edition["value_origin"] = origin
                path.write_text(json.dumps(manifest), encoding="utf-8")
                self.assert_rejected(first)

    def test_present_directory_is_not_a_missing_legacy_archive(self):
        archive = self.base / "official" / OBSERVATIONS_FILE
        archive.mkdir()
        before = fingerprint(self.fx.root)
        destination = self.fx.root / "fresh-output-parent" / "later"
        with self.assertRaisesRegex(ValueError, "regular file"):
            write_snapshot(self.base, self.intake, "2026Q4", staging.SOURCE, destination)
        self.assertTrue(archive.is_dir())
        self.assertFalse(destination.parent.exists())
        self.assertEqual(fingerprint(self.fx.root), before)

    def test_reparse_or_inaccessible_archive_cannot_fall_back_to_csv(self):
        # Model Windows' regular-looking reparse entry without requiring link privileges.
        archive = self.base / "official" / OBSERVATIONS_FILE
        archive.write_bytes(b"must not read or replace this")
        before = fingerprint(self.fx.root)
        destination = self.fx.root / "fresh-output-parent" / "later"
        real_lstat = Path.lstat
        for denied in (False, True):
            def restricted_lstat(path):
                if path != archive:
                    return real_lstat(path)
                if denied:
                    raise PermissionError("synthetic lstat access denied")
                return SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=0x400)

            with self.subTest(access_denied=denied), patch.object(Path, "lstat", restricted_lstat):
                error, message = (PermissionError, "access denied") if denied else (ValueError, "regular file")
                with self.assertRaisesRegex(error, message):
                    write_snapshot(self.base, self.intake, "2026Q4", staging.SOURCE, destination)
            self.assertFalse(destination.parent.exists())
            self.assertEqual(fingerprint(self.fx.root), before)

    def test_genuine_unversioned_base_preserves_legacy_provenance(self):
        path = self.base / "official" / "provenance.json"
        manifest = staging.json_file(path)
        for index, explicit in enumerate((False, True)):
            with self.subTest(explicit_legacy_origin=explicit):
                if explicit:
                    manifest["files"][0]["value_origin"] = "legacy_csv_projection"
                    path.write_text(json.dumps(manifest), encoding="utf-8")
                before = fingerprint(self.base)
                intake = (sha256(self.intake), self.intake.stat().st_mtime_ns)
                output, _ = self.fx.stage(self.base, self.intake, f"legacy-{index}")
                legacy, = staging.incoming_observations(output, "2026Q3")
                self.assertEqual(legacy["value_origin"], "legacy_csv_projection")
                self.assertEqual(legacy["source_sha256"], manifest["files"][0]["source_sha256"])
                self.assertEqual(legacy["source_record_number"], "1")
                self.assertIsNone(legacy["observed_at"])
                self.assertEqual(legacy["values"]["notice_title"], "Refresh test fixture")
                self.assertEqual(fingerprint(self.base), before)
                self.assertEqual((sha256(self.intake), self.intake.stat().st_mtime_ns), intake)

    def test_intact_archive_preserves_both_decoded_spellings_despite_csv_collision(self):
        first = self.versioned()
        with (first / "official" / LINE_FILE).open(encoding="utf-8-sig", newline="") as stream:
            projected = [row["notice_title"] for row in csv.DictReader(stream)
                         if row["source_release"] == "2026Q4"]
        self.assertEqual(projected, ["'- Synthetic lot", "'- Synthetic lot"])
        before = fingerprint(first)
        intake = (sha256(self.intake), self.intake.stat().st_mtime_ns)
        updated, summary = self.fx.stage(first, self.intake, "replay")
        self.assertTrue(summary["exact_edition_already_present"])
        original = staging.incoming_observations(first)
        retained = staging.incoming_observations(updated)
        self.assertEqual(retained, original)
        self.assertEqual([
            (r["source_record_number"], r["case_ids"]["tender"], r["values"]["notice_title"],
             r["value_origin"], r["source_sha256"]) for r in retained
        ], [
            ("1", "philgeps:tender:101", "- Synthetic lot", "decoded_source_cells", intake[0]),
            ("2", "philgeps:tender:102", "'- Synthetic lot", "decoded_source_cells", intake[0]),
        ])
        self.assertEqual(fingerprint(first), before)
        self.assertEqual((sha256(self.intake), self.intake.stat().st_mtime_ns), intake)
