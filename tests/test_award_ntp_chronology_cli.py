"""Exercise the read-only award/NTP chronology command on synthetic staged source files."""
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
from tools import audit_award_ntp_chronology as cli


CLI = Path(cli.__file__)
PRIVATE = "UNRELATED_PRIVATE_TEST_TITLE"


def tree(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


def source_row(bid, award, day, ntp):
    fields = staging.award_fields(bid, award, "500")
    fields.update({"Award Title": PRIVATE, "Award Date": day, "Notice to Proceed Date": ntp,
                   "Published Date(Award)": "23/10/2026", "Contract Effectivity Date": "24/10/2026"})
    return fields


class AwardNtpChronologyCommandTests(unittest.TestCase):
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
            source_row("91", " 00610 ", "21/10/2026", "20/10/2026"),
            source_row("92", "611", "19/10/2026", "20/10/2026"),
            source_row("93", "612", "21/10/2026", ""),
            source_row("94", "613", "20/10/2026", "20/10/2026"))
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
                          doc["coverage"]["assessed_awards"]), ("assessed", 1, 4, 3))
        lead, = doc["leads"]
        self.assertEqual((lead["case_id"], lead["award_date"], lead["notice_to_proceed_date"], lead["status"]),
                         ("philgeps:award:610", "2026-10-21", "2026-10-20", "recorded_ntp_before_award"))
        self.assertCountEqual(
            [(o["source_release"], o["source_sha256"], o["source_record_number"], o["raw_award_reference"],
              o["raw_award_date"], o["raw_notice_to_proceed_date"]) for o in lead["observations"]],
            [(release, sha256(a), "2", " 00610 ", "21/10/2026", "20/10/2026")
             for release in ("2026Q4", "2027Q2")])
        self.assertIn("signed Notice to Proceed", doc["reviewer_check"])
        self.assertIn("receipt", doc["limitations"])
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
                        b" " * (cli._MAX_ROW + 1) + b"{}", ('{"bad":"' + PRIVATE + '"}').encode()):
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
