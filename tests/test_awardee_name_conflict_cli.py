"""Exercise the awardee-name CLI on private, synthetic PhilGEPS refresh snapshots."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import test_refresh_official as staging
from source_observations import sha256
from tools import audit_awardee_name_conflicts as cli


CLI = Path(cli.__file__)
PRIVATE = "SYNTHETIC UNRELATED TITLE"


def tree(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


class AwardeeNameConflictCommandTests(unittest.TestCase):
    def rejects(self, root, args, usage=False):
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

    def test_real_staged_excluded_award_and_exact_source_rows_are_reachable(self):
        fixture = staging.RefreshSnapshotTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)

        def row(award, name):
            return dict(staging.award_fields("00081", award, "500"), **{
                "Awardee Organization Name": name, "Award Title": PRIVATE})

        # Out-of-scope row has an embedded physical newline. The cited address
        # remains logical record 2, not physical line 3 or an in-scope row offset.
        first = fixture.source("file-a.csv",
            staging.source_fields("1", **{"Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "two\nlines"}),
            row("0081", "  Café, Supply. "), row("82", "Another Lot"))
        second = fixture.source("file-b.csv", row("81", "Cafe Norte"), row("82", "Another Lot"))
        one, _ = fixture.stage(fixture.fixture_base(), first, "stage-one")
        two, _ = fixture.stage(one, second, "stage-two", "2027Q1")
        excluded = staging.json_file(two / "official/scoring_exclusions.json")["excluded_cases"]
        self.assertTrue(any(r["case_id"] == "philgeps:award:81" and
                            r["reasons"].get("awardee") == "unresolved_disagreement" for r in excluded))
        before = tree(two)
        run = subprocess.run([sys.executable, "-B", str(CLI), "--stage-dir", str(two)],
                             cwd=fixture.root, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        doc = json.loads(run.stdout)
        self.assertEqual(doc, cli.report(two))
        self.assertEqual(tree(two), before)
        self.assertNotIn(PRIVATE, run.stdout)
        self.assertNotIn("Another Lot", run.stdout)
        self.assertEqual((doc["status"], doc["coverage"]["legacy_rows"], doc["coverage"]["assessed_awards"]),
                         ("assessed", 1, 2))
        lead, = doc["leads"]
        self.assertEqual((lead["case_id"], lead["field"], lead["comparison_keys"]),
                         ("philgeps:award:81", "awardee", ["cafe norte", "café supply"]))
        self.assertCountEqual(
            [(o["source_sha256"], o["source_release"], o["source_record_number"], o["raw_award_reference"],
              o["raw_awardee"], o["comparison_key"]) for o in lead["observations"]],
            [(sha256(first), "2026Q4", "2", "0081", "  Café, Supply. ", "café supply"),
             (sha256(second), "2027Q1", "1", "81", "Cafe Norte", "cafe norte")])
        self.assertIn("logical row", doc["reviewer_check"])
        self.assertIn("supplier identifiers", doc["reviewer_check"])
        self.assertIn("do not establish revision order", doc["limitations"])
        self.assertIn("No lead is not clearance", doc["limitations"])

    def test_legacy_missing_archive_distinct_from_modern_missing_or_malformed_inputs(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            official = root / "official"
            official.mkdir()
            manifest, archive = official / "provenance.json", official / "source_observations.jsonl"
            entry = {"release": "2026Q1", "source_sha256": "c"*64,
                     "count": {"national_records": 10, "tagum_line_item_rows": 1}}
            manifest.write_text(json.dumps({"files": [entry]}), encoding="utf-8")
            before = tree(root)
            doc = cli.report(root)
            self.assertEqual((doc["status"], doc["reason"], doc["coverage"], doc["leads"]),
                             ("unavailable", "observation_archive_unavailable", None, []))
            self.assertEqual(tree(root), before)
            archive.write_text('{"raw":"' + PRIVATE + '"}\n', encoding="utf-8")
            self.rejects(root, ["--stage-dir", root])
            archive.unlink()
            entry.update(value_origin="decoded_source_cells", observed_at=None)
            manifest.write_text(json.dumps({"evidence_schema_version": 1, "files": [entry]}), encoding="utf-8")
            self.rejects(root, ["--stage-dir", root])
            for content in (b"", b"\xff", b"{}\n", b'{"a":1,"a":2}\n', b" "*(2*1024*1024) + b"{}\n"):
                archive.write_bytes(content)
                with self.subTest(length=len(content)):
                    self.rejects(root, ["--stage-dir", root])
            for text in ('{"files":[],"files":[]}', json.dumps({"evidence_schema_version": True, "files": [entry]})):
                manifest.write_text(text, encoding="utf-8")
                self.rejects(root, ["--stage-dir", root])

    def test_explicit_local_stage_root_only(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            official = root / "official"
            official.mkdir()
            (official / "provenance.json").write_text(json.dumps({
                "files": [{"release": "2026Q1", "source_sha256": "c"*64, "count": {"tagum_line_item_rows": 0}}]
            }), encoding="utf-8")
            for args in ([], ["--stage", root], ["--stage-dir", root, "--stage-dir", root]):
                with self.subTest(args=args):
                    self.rejects(root, args, usage=True)
            for arg in ("", root / ".." / root.name, official, official / "provenance.json"):
                with self.subTest(arg=arg):
                    self.rejects(root, ["--stage-dir", arg])
