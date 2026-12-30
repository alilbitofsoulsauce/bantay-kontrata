"""Exercise the read-only Award publication chronology command on synthetic staged source files."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from tools import audit_award_publication_chronology as cli
from tools.audit_tender_closing_clocks import _MAX_ROW


CLI = Path(cli.__file__)
PRIVATE = "UNRELATED_PRIVATE_TEST_TITLE"


def tree(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


def source_row(bid, award, day, publication):
    fields = staging.award_fields(bid, award, "500")
    # Every row has an earlier Tender publication and NTP; neither is Award publication.
    fields.update({"Award Title": PRIVATE, "Award Date": day, "Published Date(Award)": publication,
                   "Published Date": "01/10/2026", "Notice to Proceed Date": "02/10/2026"})
    return fields


class AwardPublicationChronologyCommandTests(unittest.TestCase):
    def invalid(self, root, args, usage=False):
        before = tree(root)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli.main(list(map(str, args)))
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(tree(root), before)
        self.assertEqual((code, out.getvalue(), json.loads(err.getvalue())),
                         (2 if usage else 1, "",
                          {"status": "error", "error": "invalid_arguments" if usage
                           else "invalid_or_incomplete_stage"}))
        self.assertNotIn(PRIVATE, err.getvalue())
        self.assertNotIn(str(root), err.getvalue())

    def test_decoded_source_rows_retained_aliases_and_no_merged_or_other_date_substitution(self):
        fixture = staging.RefreshSnapshotTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        # First national record is out of scope and contains a quoted newline.
        # The genuine reversal is logical record 2, not its physical line number.
        a = fixture.source("a.csv",
            staging.source_fields("1", **{"Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "two\nlines"}),
            source_row("610", " 00610 ", "21/10/2026", "20/10/2026"),
            source_row("92", "611", "19/10/2026", "20/10/2026"),
            source_row("93", "612", "21/10/2026", ""),
            source_row("94", "613", "20/10/2026", "20/10/2026"),
            source_row("610", "614", "21/10/2026", ""),
            staging.source_fields("610", **{"Published Date": "15/10/2026"}))
        # Same merged dates as 610, but no single source cell pair for 612.
        b = fixture.source("b.csv", source_row("93", "612", "", "20/10/2026"))
        s1, _ = fixture.stage(fixture.fixture_base(), a, "one")
        s2, _ = fixture.stage(s1, b, "two", "2027Q1")
        s3, _ = fixture.stage(s2, a, "alias", "2027Q2")
        official = s3 / "official"
        # Only the fixed manifest/archive are inputs, even for unscored records.
        for name in ("scoring_exclusions.json", "source_disagreements.json", "tagum_philgeps_awards.csv"):
            (official / name).write_text(PRIVATE, encoding="utf-8")
        before = tree(fixture.root)
        run = subprocess.run([sys.executable, "-B", str(CLI), "--stage-dir", str(s3)],
                             cwd=fixture.root, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertNotIn(PRIVATE, run.stdout)
        doc = json.loads(run.stdout)
        self.assertEqual(doc, cli.report(s3))
        self.assertEqual(tree(fixture.root), before)
        self.assertEqual((doc["status"], doc["coverage"]["legacy_rows"], doc["coverage"]["bound_awards"],
                          doc["coverage"]["assessed_awards"]), ("assessed", 1, 5, 3))
        lead, = doc["leads"]
        self.assertEqual((lead["case_id"], lead["award_date"], lead["award_published_date"], lead["status"]),
                         ("philgeps:award:610", "2026-10-21", "2026-10-20", "recorded_award_publication_before_award"))
        self.assertCountEqual(
            [(o["source_release"], o["source_sha256"], o["source_record_number"], o["raw_award_reference"],
              o["raw_award_date"], o["raw_award_published_date"]) for o in lead["observations"]],
            [(release, sha256(a), "2", " 00610 ", "21/10/2026", "20/10/2026")
             for release in ("2026Q4", "2027Q2")])
        self.assertIn("dated award decision", doc["reviewer_check"])
        self.assertIn("contemporaneous publication evidence", doc["reviewer_check"])
        self.assertIn("publication channel", doc["reviewer_check"])
        self.assertIn("not actual portal posting", doc["limitations"])
        self.assertIn("No lead is not clearance", doc["limitations"])
        # The order of the archive and manifest isn't evidence of chronology.
        manifest, archive = official / "provenance.json", official / OBSERVATIONS_FILE
        parsed = staging.json_file(manifest)
        parsed["files"].reverse()
        manifest.write_text(json.dumps(parsed), encoding="utf-8")
        archive.write_bytes(b"".join(reversed(archive.read_bytes().splitlines(keepends=True))))
        reordered = tree(fixture.root)
        self.assertEqual(cli.report(s3), doc)
        self.assertEqual(tree(fixture.root), reordered)

    def test_real_stage_with_extra_or_alternate_heading_abstains_in_either_order(self):
        fixture = staging.RefreshSnapshotTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        base = fixture.fixture_base()
        # Canonical heading is exact and required; an extra unmapped heading
        # might be benign, contradictory, or a second candidate date. The
        # staged archive preserves mapped fields, not the discarded headings.
        cols = list(staging.COLUMNS)
        alt = "Publish Date(Award)"
        i = cols.index("Published Date(Award)")
        def extra(name, fields, *rows):
            return staging.csv_file(fixture.root / name, fields, rows)
        canonical = fixture.source("canonical.csv",
            source_row("610", "610", "21/10/2026", "20/10/2026"),
            source_row("611", "611", "21/10/2026", "20/10/2026"))
        exact, _ = fixture.stage(base, canonical, "canonical")
        self.assertEqual([l["case_id"] for l in cli.report(exact)["leads"]],
                         ["philgeps:award:610", "philgeps:award:611"])
        before = extra("alternate-before.csv", cols[:i] + [alt] + cols[i:],
            {**source_row("610", "610", "21/10/2026", "20/10/2026"), alt: "22/10/2026"},
            {**source_row("612", "612", "21/10/2026", "20/10/2026"), alt: "20/10/2026"})
        after = extra("alternate-after.csv", cols[:i+1] + [alt] + cols[i+1:],
            {**source_row("613", "613", "21/10/2026", "20/10/2026"), alt: "22/10/2026"})
        updated = extra("updated.csv", cols + ["Last Updated"],
            {**source_row("614", "614", "21/10/2026", "20/10/2026"), "Last Updated": "23/10/2026"})
        # Supported optional column omission and explicit alias for an unrelated
        # mapped heading do not create an extra, unrecorded heading.
        optional = "Procurement Category"
        renamed = "Funding Source"
        alias_cols = ["Source of Funds" if c == renamed else c for c in cols if c != optional]
        alias_row = source_row("615", "615", "21/10/2026", "20/10/2026")
        alias_row["Source of Funds"] = alias_row.pop(renamed, "")
        alias_row.pop(optional, None)
        supported = extra("supported.csv", alias_cols, alias_row)
        stage = exact
        for n, path in enumerate((before, after, updated, supported)):
            stage, _ = fixture.stage(stage, path, "header-"+str(n), "2027Q"+str(n+1))
        original = tree(fixture.root)
        doc = cli.report(stage)
        self.assertEqual(tree(fixture.root), original)
        self.assertEqual([l["case_id"] for l in doc["leads"]],
                         ["philgeps:award:611", "philgeps:award:615"])
        coverage = doc["coverage"]
        self.assertEqual((coverage["bound_awards"], coverage["assessed_awards"],
                          coverage["unassessed_awards"], coverage["ambiguous_awards"],
                          coverage["header_unattested_award_rows"], coverage["header_unattested_awards"]),
                         (6, 2, 4, 0, 4, 4))
        self.assertIn("extra unmapped column headings", doc["limitations"])

    def test_manifest_header_metadata_and_publication_projection_integrity(self):
        fixture = staging.RefreshSnapshotTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        source = fixture.source("source.csv",
            source_row("610", "610", "21/10/2026", "20/10/2026"))
        stage, _ = fixture.stage(fixture.fixture_base(), source, "first")
        stage, _ = fixture.stage(stage, source, "alias", "2027Q1")
        official = stage / "official"
        manifest, archive = official / "provenance.json", official / OBSERVATIONS_FILE
        original_manifest, original_archive = manifest.read_bytes(), archive.read_bytes()
        baseline = cli.report(stage)
        self.assertEqual(len(baseline["leads"]), 1)
        # One alias is missing the otherwise correct metadata. Even though
        # both rows have literal dates, the shared header cannot be attested.
        for name in ("raw_field_count", "unavailable_optional_fields"):
            with self.subTest(missing=name):
                doc = json.loads(original_manifest)
                entry = next(e for e in doc["files"] if e["release"] == "2027Q1")
                del entry[name]
                manifest.write_text(json.dumps(doc), encoding="utf-8")
                result = cli.report(stage)
                self.assertEqual(result["leads"], [])
                self.assertEqual((result["coverage"]["header_unattested_award_rows"],
                                  result["coverage"]["header_unattested_awards"],
                                  result["coverage"]["unassessed_awards"]), (2, 1, 1))
        for name, value in (("raw_field_count", True),
                            ("raw_field_count", len(staging.COLUMNS) - 1),
                            ("raw_field_count", len(staging.COLUMNS) + 1),
                            ("unavailable_optional_fields", ["procurement_category"]),
                            ("unavailable_optional_fields", ["unknown_heading"])):
            with self.subTest(field=name, value=value):
                doc = json.loads(original_manifest)
                entry = next(e for e in doc["files"] if e["release"] == "2027Q1")
                entry[name] = value
                manifest.write_text(json.dumps(doc), encoding="utf-8")
                self.invalid(stage, ["--stage-dir", stage])
        manifest.write_bytes(original_manifest)
        # Forged projections are archive integrity failures even when raw
        # canonical date cells remain untouched; identical lies across release
        # aliases cannot bypass per-row projection validation.
        for field, value in (("award_published_date", "2026-10-22"),
                             ("published_date", None),
                             ("award_published_date", PRIVATE)):
            with self.subTest(projection=field, value=value):
                rows = [json.loads(line) for line in original_archive.splitlines()]
                for entry in rows:
                    if entry["value_origin"] == "decoded_source_cells":
                        entry["publication_dates"][field] = value
                archive.write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf-8")
                self.invalid(stage, ["--stage-dir", stage])
        archive.write_bytes(original_archive)
        self.assertEqual(cli.report(stage), baseline)

    def test_legacy_unavailable_is_not_assessed_or_invented_from_csv(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            official = root / "official"
            official.mkdir()
            entry = {"release": "2026Q1", "source_sha256": "c" * 64, "count": {"tagum_line_item_rows": 3}}
            manifest = official / "provenance.json"
            manifest.write_text(json.dumps({"files": [entry]}), encoding="utf-8")
            (official / "tagum_philgeps_awards.csv").write_text(PRIVATE, encoding="utf-8")
            before = tree(root)
            result = cli.report(root)
            self.assertEqual((result["status"], result["reason"], result["coverage"], result["leads"]),
                             ("unavailable", "observation_archive_unavailable", None, []))
            self.assertEqual(tree(root), before)
            (official / OBSERVATIONS_FILE).write_text("{}\n", encoding="utf-8")
            self.invalid(root, ["--stage-dir", root])
            (official / OBSERVATIONS_FILE).unlink()
            entry["value_origin"] = "decoded_source_cells"
            manifest.write_text(json.dumps({"files": [entry]}), encoding="utf-8")
            self.invalid(root, ["--stage-dir", root])

    def test_damaged_versioned_manifest_and_archive_are_sanitized(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            official = root / "official"
            official.mkdir()
            entry = {"release": "2026Q1", "source_sha256": "c" * 64,
                     "value_origin": "decoded_source_cells", "observed_at": None,
                     "count": {"tagum_line_item_rows": 1, "national_records": 2}}
            manifest, archive = official / "provenance.json", official / OBSERVATIONS_FILE
            manifest.write_text(json.dumps({"files": [entry], "evidence_schema_version": 1}), encoding="utf-8")
            self.invalid(root, ["--stage-dir", root])
            for raw in (b"", b"\xff", b'{"duplicate":0,"duplicate":1}', b'{"number":1e999}',
                        b" " * (_MAX_ROW + 1) + b"{}", ('{"bad":"' + PRIVATE + '"}').encode()):
                archive.write_bytes(raw)
                with self.subTest(size=len(raw)):
                    self.invalid(root, ["--stage-dir", root])
            for raw in ('{"files":[],"files":[]}', json.dumps({"files": [entry], "evidence_schema_version": True}),
                        '{"ignored":1e999,"files":[]}'):
                manifest.write_text(raw, encoding="utf-8")
                self.invalid(root, ["--stage-dir", root])

    def test_explicit_root_only_and_no_path_echo(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            official = root / "official"
            official.mkdir()
            for args in ([], ["--stage", root], ["--stage-dir", root, "--stage-dir", root],
                         ["--source-file", PRIVATE]):
                with self.subTest(args=args):
                    self.invalid(root, args, usage=True)
            for value in ("", root / ".." / root.name, official, official / "provenance.json"):
                with self.subTest(value=value):
                    self.invalid(root, ["--stage-dir", value])
