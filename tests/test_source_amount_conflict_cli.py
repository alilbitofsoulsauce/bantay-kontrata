"""Operator-facing CLI contract on private, temporary synthetic staging roots."""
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
from tools import audit_source_amount_conflicts as cli


CLI = Path(cli.__file__)
PRIVATE = "Synthetic unrelated field must not be exported"


def tree(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


class SourceAmountConflictCommandTests(unittest.TestCase):
    def parsed(self, args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                code = cli.main(list(map(str, args)))
            except SystemExit as exc:
                code = exc.code
        return code, stdout.getvalue(), stderr.getvalue()

    def rejects(self, root, args, usage=False):
        before = tree(root)
        code, out, err = self.parsed(args)
        self.assertEqual(tree(root), before)
        self.assertEqual((code, out, json.loads(err)), (
            2 if usage else 1, "", {"status": "error", "error": "invalid_arguments" if usage
                                  else "invalid_or_incomplete_stage"}))
        self.assertNotIn(PRIVATE, err)
        self.assertNotIn(str(root), err)

    def test_real_refresh_archive_to_cli_unranked_case_and_exact_logical_rows(self):
        fixture = staging.RefreshSnapshotTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        def row(award, amount, budget):
            return dict(staging.award_fields("00081", award, amount), **{
                "Approved Budget of the Contract": budget, "Award Title": PRIVATE,
                "Awardee Organization Name": PRIVATE, "Item Budget": "777.77",
            })
        first = fixture.source("source-a.csv",
            staging.source_fields("1", **{"Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "two\nlines"}),
            row("0081", " \u20b1 2,300.50 ", "10000"))
        second = fixture.source("source-b.csv", row("81", "2300.51", "10000.00"))
        one, _ = fixture.stage(fixture.fixture_base(), first, "stage-a")
        two, _ = fixture.stage(one, second, "stage-b", "2027Q1")
        # The scored award projection omits this amount-conflicted award. Its
        # equally numbered tender has a consistent budget and is a different case.
        excluded = staging.json_file(two / "official/scoring_exclusions.json")["excluded_cases"]
        self.assertTrue(any(r["case_id"] == "philgeps:award:81" and
                            r["reasons"].get("contract_amount_php") == "unresolved_disagreement" for r in excluded))
        before = tree(two)
        run = subprocess.run([sys.executable, "-B", str(CLI), "--stage-dir", str(two)],
                             cwd=fixture.root, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertEqual(tree(two), before)
        self.assertNotIn(PRIVATE, run.stdout)
        doc = json.loads(run.stdout)
        self.assertEqual(doc, cli.report(two))
        self.assertEqual(doc["coverage"]["legacy_rows"], 1)
        self.assertEqual((doc["status"], doc["coverage"]["assessed_case_fields"]), ("assessed", 2))
        lead, = doc["leads"]
        self.assertEqual((lead["case_id"], lead["field"], lead["values_centavos"]),
                         ("philgeps:award:81", "contract_amount_php", ["230050", "230051"]))
        self.assertCountEqual(
            [(o["source_sha256"], o["source_release"], o["source_record_number"], o["raw_reference"],
              o["raw_value"], o["amount_centavos"]) for o in lead["observations"]],
            [(sha256(first), "2026Q4", "2", "0081", " \u20b1 2,300.50 ", "230050"),
             (sha256(second), "2027Q1", "1", "81", "2300.51", "230051")])
        self.assertIn("No lead is not clearance", doc["limitations"])
        self.assertIn("do not establish revision order", doc["limitations"])
        self.assertIn("logical row", doc["reviewer_check"])
        self.assertEqual(tree(two), before)

    def test_missing_legacy_vs_damaged_modern_archive(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            official = root / "official"
            official.mkdir()
            manifest = official / "provenance.json"
            archive = official / "source_observations.jsonl"
            files = [{"release": "2026Q1", "source_sha256": "c" * 64,
                      "count": {"national_records": 10, "tagum_line_item_rows": 1}}]
            manifest.write_text(json.dumps({"files": files}), encoding="utf-8")
            doc = cli.report(root)
            self.assertEqual((doc["status"], doc["reason"], doc["coverage"], doc["leads"]),
                             ("unavailable", "observation_archive_unavailable", None, []))
            archive.write_text('{"example":"legacy archive unexpected"}\n', encoding="utf-8")
            self.rejects(root, ["--stage-dir", root])
            archive.unlink()
            files[0].update(value_origin="decoded_source_cells", observed_at=None)
            manifest.write_text(json.dumps({"evidence_schema_version": 1, "files": files}), encoding="utf-8")
            self.rejects(root, ["--stage-dir", root])
            archive.write_text('{"source_release":"2026Q1"}\n', encoding="utf-8")
            self.rejects(root, ["--stage-dir", root])
            archive.write_bytes(b" " * (2*1024*1024) + b"{}\n")
            self.rejects(root, ["--stage-dir", root])
            manifest.write_text('{"files":[],"files":[]}', encoding="utf-8")
            self.rejects(root, ["--stage-dir", root])

    def test_arguments_require_one_explicit_local_staging_root(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for args in ([], ["--stage", root], ["--stage-dir", root, "--stage-dir", root]):
                with self.subTest(args=args):
                    self.rejects(root, args, usage=True)
            for arg in ("", root / ".." / root.name, root / "official"):
                with self.subTest(arg=arg):
                    self.rejects(root, ["--stage-dir", arg])
