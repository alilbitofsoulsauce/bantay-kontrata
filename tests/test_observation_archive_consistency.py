"""Restaging must not turn contradictory archive metadata into usable audit evidence."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

import test_refresh_official as staging
from refresh_official import write_snapshot
from source_observations import OBSERVATIONS_FILE, sha256
from tools import audit_award_contract_periods as period


def fingerprint(root):
    return {path.relative_to(root): (sha256(path), path.stat().st_mtime_ns)
            for path in root.rglob("*") if path.is_file()}


class ObservationArchiveConsistencyTests(unittest.TestCase):
    def setUp(self):
        fx = self.fx = staging.RefreshSnapshotTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        self.base = fx.fixture_base()
        record = staging.award_fields("101", "501", "100.00")
        record.update({"Contract Effectivity Date": "20/10/2026", "Contract End Date": "19/10/2026"})
        self.source = fx.source("q4.csv", record, staging.source_fields("888", **{
            "Procuring Entity (PE)": "Fictional other buyer",
        }))
        stage, _ = fx.stage(self.base, self.source, "first")
        self.attempt = 0
        self.select_stage(stage)

    def select_stage(self, stage):
        self.stage = stage
        official = stage / "official"
        self.manifest = official / "provenance.json"
        self.archive = official / OBSERVATIONS_FILE
        self.manifest_text = self.manifest.read_text(encoding="utf-8")
        self.archive_text = self.archive.read_text(encoding="utf-8")

    def change_row(self, transform, release="2026Q4"):
        lines = []
        for line in self.archive_text.splitlines():
            event = json.loads(line)
            if event["source_release"] == release:
                transform(event)
                line = json.dumps(event)
            lines.append(line)
        self.archive.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def assert_blocked(self, check_cli=False, quarter="2026Q4"):
        before = fingerprint(self.fx.root)
        self.attempt += 1
        target = self.fx.root / f"fresh-parent-{self.attempt}" / "replay"
        if check_cli:
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                result = period.main(["--stage-dir", str(self.stage)])
            self.assertEqual(result, 1)
            self.assertEqual(stdout.getvalue(), "")
            self.assertEqual(json.loads(stderr.getvalue()), {
                "status": "error", "error": "invalid_or_incomplete_stage",
            })
        # Exercise the real writer, even on its exact-edition/idempotent path.
        with self.assertRaises(ValueError):
            write_snapshot(self.stage, self.source, quarter, staging.SOURCE, target)
        self.assertFalse(target.parent.exists(), "rejection must precede output creation")
        self.assertEqual(fingerprint(self.fx.root), before)

    def test_present_archive_requires_supported_integer_schema(self):
        for marker in ("absent", 0, 2, True, 1.0, "1", None):
            with self.subTest(marker=repr(marker)):
                manifest = json.loads(self.manifest_text)
                if marker == "absent":
                    del manifest["evidence_schema_version"]
                else:
                    manifest["evidence_schema_version"] = marker
                self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
                self.assert_blocked(check_cli=True)

    def test_observation_provenance_must_be_explicit_and_match_its_edition(self):
        for release, field, value, remove in (
            ("2026Q4", "value_origin", "legacy_csv_projection", False),
            ("2026Q4", "value_origin", None, True),
            ("2026Q4", "observed_at", "2001-01-01T00:00:00Z", False),
            ("2026Q4", "observed_at", None, True),
            ("2026Q3", "value_origin", "decoded_source_cells", False),
            ("2026Q3", "observed_at", None, True),  # Missing is not explicit JSON null.
        ):
            with self.subTest(release=release, field=field, value=value, remove=remove):
                def change(event):
                    if remove:
                        del event[field]
                    else:
                        event[field] = value
                self.change_row(change, release)
                self.assert_blocked(check_cli=True)

    def test_case_identifiers_and_publication_dates_must_describe_raw_cells(self):
        for field, value in (
            ("case_ids", {"tender": "philgeps:tender:101", "award": "philgeps:award:502"}),
            ("case_ids", {"tender": "philgeps:tender:501", "award": "philgeps:award:501"}),
            ("case_ids", {}),
            ("publication_dates", {"published_date": "2026-10-02", "award_published_date": None}),
            ("publication_dates", {"published_date": "2026-10-01", "award_published_date": "2026-10-21"}),
            ("publication_dates", {}),
        ):
            with self.subTest(field=field, value=value):
                self.change_row(lambda row: row.update({field: value}))
                # The period CLI does not validate every field used by other audit tools.
                self.assert_blocked()
        for field in ("case_ids", "publication_dates"):
            with self.subTest(missing=field):
                self.change_row(lambda row: row.pop(field))
                self.assert_blocked()

    def test_ambiguous_json_is_never_parsed_last_key_wins(self):
        # Last occurrences match the genuine record: a permissive decoder loses the conflict.
        cases = (
            (self.manifest, self.manifest_text, '"evidence_schema_version": 1',
             '"evidence_schema_version":2,"evidence_schema_version": 1'),
            (self.archive, self.archive_text, '"value_origin":"decoded_source_cells"',
             '"value_origin":"legacy_csv_projection","value_origin":"decoded_source_cells"'),
            (self.archive, self.archive_text, '"bid_reference":"101"',
             '"bid_reference":"999","bid_reference":"101"'),
        )
        for path, source, original, replacement in cases:
            with self.subTest(path=path.name, field=original):
                self.manifest.write_text(self.manifest_text, encoding="utf-8")
                self.archive.write_text(self.archive_text, encoding="utf-8")
                self.assertEqual(source.count(original), 1, "must alter exactly the intended field")
                path.write_text(source.replace(original, replacement), encoding="utf-8")
                self.assert_blocked(check_cli=True)

    def test_nonfinite_json_cannot_be_carried_into_a_new_stage(self):
        for token in ("NaN", "-Infinity", "Infinity", "1e999"):
            with self.subTest(token=token):
                # Use a manifest extension, not a known-typed field: reject malformed JSON
                # numbers at ingestion rather than crashing during publication of the next stage.
                content = self.manifest_text.replace("{", '{"synthetic_extension":' + token + ",", 1)
                self.manifest.write_text(content, encoding="utf-8")
                self.assert_blocked(check_cli=token != "1e999")

    def test_decoded_release_aliases_require_identical_source_cells_and_row_sets(self):
        # Same CSV digest can appear in different releases, with independently recorded
        # import timestamps. Only its decoded physical rows must match.
        with patch("refresh_official.utc_now", return_value="2028-02-01T10:00:00Z"):
            alias, _ = self.fx.stage(self.stage, self.source, "alias", quarter="2027Q1")
        self.select_stage(alias)
        q4, = staging.incoming_observations(alias, "2026Q4")
        q1, = staging.incoming_observations(alias, "2027Q1")
        self.assertEqual(q4["source_sha256"], q1["source_sha256"])
        self.assertNotEqual(q4["observed_at"], q1["observed_at"])
        before = fingerprint(alias)
        replay, _ = self.fx.stage(alias, self.source, "alias-replay")
        self.assertEqual((replay / "official" / OBSERVATIONS_FILE).read_bytes(), self.archive.read_bytes())
        self.assertEqual(fingerprint(alias), before)
        lead, = period.report(replay)["leads"]
        self.assertEqual([o["source_release"] for o in lead["observations"]], ["2026Q4", "2027Q1"])

        # notice_title is outside this period audit's projection; preservation still matters.
        self.change_row(lambda row: row["values"].update(notice_title="different decoded title"), "2027Q1")
        self.assert_blocked()
        # Row 2 is within national_records and counts still match, but it belongs to another buyer.
        self.change_row(lambda row: row.update(source_record_number="2"), "2027Q1")
        self.assert_blocked(check_cli=True)

    def test_same_supplied_bytes_cannot_validate_edited_decoded_source_cells_or_locator(self):
        # The supplied CSV really is available here and hashes to the retained digest.
        # The original reversal is auditable, but changing only end_date leaves internal
        # metadata consistent. An archive-only report cannot authenticate such cells.
        original, = period.report(self.stage)["leads"]
        self.assertEqual(original["case_id"], "philgeps:award:501")
        q4, = staging.incoming_observations(self.stage)
        self.assertEqual(q4["source_sha256"], sha256(self.source))

        for field, value in (("contract_end_date", "21/10/2026"),
                             ("notice_title", "edited archive-only title")):
            self.change_row(lambda event: event["values"].update({field: value}))
            report = period.report(self.stage)
            self.assertEqual(report["coverage"]["assessed_awards"], 1)
            if field == "contract_end_date":
                self.assertEqual(report["leads"], [])
            for quarter in ("2026Q4", "2027Q1"):
                with self.subTest(field=field, quarter=quarter):
                    self.assert_blocked(quarter=quarter)
        # Same row count and valid physical bound are insufficient if the original source
        # really locates this selected buyer on a different row.
        self.change_row(lambda event: event.update(source_record_number="2"))
        for quarter in ("2026Q4", "2027Q1"):
            with self.subTest(locator="2", quarter=quarter):
                self.assert_blocked(quarter=quarter)

        self.archive.write_text(self.archive_text, encoding="utf-8")
        # Logical JSON equality suffices for fresh staging; the existing writer emits
        # canonical bytes. Neither aliases nor repeated editions can relabel the old row.
        before = fingerprint(self.stage)
        for quarter in ("2026Q4", "2027Q1"):
            with self.subTest(valid_quarter=quarter):
                out, summary = self.fx.stage(self.stage, self.source, f"valid-{quarter}", quarter=quarter)
                self.assertEqual(staging.incoming_observations(out, "2026Q4"), [q4])
                self.assertEqual(summary["exact_edition_already_present"], quarter == "2026Q4")
        self.assertEqual(fingerprint(self.stage), before)

    def test_release_label_matches_staged_ascii_contract(self):
        self.assert_blocked(quarter="20\u0662\u0666Q4")

    def test_flat_legacy_and_intact_mixed_archive_replay_without_relabelling(self):
        self.assertEqual(period.report(self.base)["status"], "unavailable")
        q3, = staging.incoming_observations(self.stage, "2026Q3")
        q4, = staging.incoming_observations(self.stage, "2026Q4")
        self.assertEqual((q3["value_origin"], q3["observed_at"]), ("legacy_csv_projection", None))
        self.assertEqual(q4["value_origin"], "decoded_source_cells")
        self.assertTrue(q4["observed_at"])
        self.assertEqual(q4["source_sha256"], sha256(self.source))
        self.assertEqual(q4["case_ids"], {"tender": "philgeps:tender:101", "award": "philgeps:award:501"})
        self.assertEqual(q4["publication_dates"], {"published_date": "2026-10-01", "award_published_date": None})
        prior = fingerprint(self.stage)
        intake = sha256(self.source), self.source.stat().st_mtime_ns
        replay, summary = self.fx.stage(self.stage, self.source, "replay")
        self.assertTrue(summary["exact_edition_already_present"])
        self.assertEqual((replay / "official" / OBSERVATIONS_FILE).read_bytes(), self.archive.read_bytes())
        self.assertEqual(fingerprint(self.stage), prior)
        self.assertEqual((sha256(self.source), self.source.stat().st_mtime_ns), intake)
        original_report = period.report(self.stage)
        self.assertEqual([lead["case_id"] for lead in original_report["leads"]], ["philgeps:award:501"])
        self.assertEqual(period.report(replay), original_report)
