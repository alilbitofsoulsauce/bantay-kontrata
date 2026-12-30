"""Run the procurement-mode CLI against private synthetic source editions, including excluded bids."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import test_refresh_official as staging
from source_observations import DISAGREEMENTS_FILE, EXCLUSIONS_FILE, OBSERVATIONS_FILE, sha256
from tools import audit_tender_procurement_modes as cli


CLI = Path(cli.__file__)
PRIVATE = "UNRELATED_PRIVATE_TEST_SENTINEL"
RULES = "Implementing Rules and Regulations"
FUNDING = "Government of the Philippines (GOP)"
INSTRUMENT = "Budget for the Contract Approved by the Sanggunian"


def tree(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


def row(bid, mode, **override):
    return staging.source_fields(bid, **{
        "Procurement Mode": mode, "Applicable Procurement Rules": RULES, "Funding Source": FUNDING,
        "Funding Instrument": INSTRUMENT, "Solicitation No.": "LOCAL-1", "Procurement Category": "Goods",
        "Business Category": "Office Equipment", "Notice Title": "Fixture supplies",
        "Award Title": PRIVATE, **override})


class TenderProcurementModeCliTests(unittest.TestCase):
    def snapshot(self):
        f = staging.RefreshSnapshotTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        return f

    def invalid(self, root, args, usage=False):
        before = tree(root)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli.main(list(map(str, args)))
            except SystemExit as exc:
                code = exc.code
        self.assertEqual((code, out.getvalue(), json.loads(err.getvalue())),
                         (2 if usage else 1, "", {"status": "error", "error":
                          "invalid_arguments" if usage else "invalid_or_incomplete_stage"}))
        self.assertEqual(tree(root), before)
        self.assertNotIn(str(root), err.getvalue())
        self.assertNotIn(PRIVATE, err.getvalue())

    def test_same_release_different_files_match_exact_excluded_tender_not_generic_differences(self):
        f = self.snapshot()
        one = f.source("one.csv",
                       row("5", "Public Bidding", **{"Procuring Entity (PE)": "Other buyer",
                                                     "Notice Title": "quoted\nmultiline"}),
                       row(" 00701 ", "Public Bidding"),
                       row("702", "Negotiated Procurement - Small Value Procurement"),
                       row("703", "Public Bidding", **{"Applicable Procurement Rules": ""}))
        two = f.source("two.csv", row("701", "Direct Contracting"), row("702", "Small Value Procurement"),
                       row("703", "Direct Contracting"))
        first, _ = f.stage(f.fixture_base(), one, "first")
        second, _ = f.stage(first, two, "second")  # Same nominal quarter, different bytes.
        stage, _ = f.stage(second, one, "alias", "2027Q1")
        official = stage / "official"
        exclusion = staging.json_file(official / EXCLUSIONS_FILE)["excluded_cases"]
        self.assertTrue(any(e["case_id"] == "philgeps:tender:701" and
                            e["reasons"].get("procurement_mode") == "unresolved_disagreement"
                            for e in exclusion))
        # None of these derived sources establishes the original label or applicable context.
        for name in (EXCLUSIONS_FILE, DISAGREEMENTS_FILE, staging.TENDER_FILE):
            (official / name).write_text(PRIVATE, encoding="utf-8")
        before = tree(f.root)
        run = subprocess.run([sys.executable, "-B", str(CLI), "--stage-dir", str(stage)],
                             cwd=f.root, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertNotIn(PRIVATE, run.stdout)
        self.assertNotIn(str(f.root), run.stdout)
        doc = json.loads(run.stdout)
        self.assertEqual(doc, cli.report(stage))
        self.assertEqual(tree(f.root), before)
        self.assertEqual(doc["status"], "assessed")
        lead, = doc["leads"]
        self.assertEqual(lead["case_id"], "philgeps:tender:701")
        self.assertCountEqual([(o["source_release"], o["source_sha256"], o["source_record_number"],
                                o["raw_bid_reference"], o["raw_procurement_mode"])
                               for o in lead["observations"]],
                              [(q, sha256(one), "2", " 00701 ", "Public Bidding")
                               for q in ("2026Q4", "2027Q1")] +
                              [("2026Q4", sha256(two), "1", "701", "Direct Contracting")])
        self.assertTrue(all((o["raw_applicable_procurement_rules"], o["raw_funding_source"],
                             o["raw_funding_instrument"]) == (RULES, FUNDING, INSTRUMENT)
                            for o in lead["observations"]))
        self.assertIn("dated supplements", doc["reviewer_check"])
        self.assertIn("No lead is not clearance", doc["limitations"])
        manifest, archive = official / "provenance.json", official / OBSERVATIONS_FILE
        editions = json.loads(manifest.read_bytes())
        editions["files"].reverse()
        manifest.write_text(json.dumps(editions), encoding="utf-8")
        archive.write_bytes(b"".join(reversed(archive.read_bytes().splitlines(keepends=True))))
        reordered = tree(f.root)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["--stage-dir", str(stage)]), 0)
        self.assertEqual(out.getvalue(), run.stdout)
        self.assertEqual(tree(f.root), reordered)
        with archive.open("ab") as dest:
            dest.write(('{"private":"' + PRIVATE + '","private":0}\n').encode())
        self.invalid(f.root, ["--stage-dir", stage])

    def test_unsupported_context_never_promotes_generic_positive(self):
        f = self.snapshot()
        one = f.source("one.csv", row("701", "Public Bidding", **{"Applicable Procurement Rules": ""}))
        two = f.source("two.csv", row("701", "Direct Contracting"))
        s1, _ = f.stage(f.fixture_base(), one, "s1")
        s2, _ = f.stage(s1, two, "s2")
        before = tree(f.root)
        doc = cli.report(s2)
        self.assertEqual((doc["status"], doc["leads"], doc["coverage"]["assessed_tenders"]),
                         ("unavailable", [], 0))
        self.assertEqual(tree(f.root), before)

    def test_unversioned_archive_absence_is_not_zero_or_authority_to_use_ranked_data(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            official = root / "official"
            official.mkdir()
            entry = {"release": "2026Q2", "source_sha256": "a" * 64, "count": {"tagum_line_item_rows": 1}}
            manifest = official / "provenance.json"
            manifest.write_text(json.dumps({"files": [entry]}), encoding="utf-8")
            (official / DISAGREEMENTS_FILE).write_text(PRIVATE, encoding="utf-8")
            before = tree(root)
            doc = cli.report(root)
            self.assertEqual((doc["status"], doc["reason"], doc["leads"], doc["coverage"]),
                             ("unavailable", "observation_archive_unavailable", [], None))
            self.assertEqual(tree(root), before)
            (official / OBSERVATIONS_FILE).write_text("{}", encoding="utf-8")
            self.invalid(root, ["--stage-dir", root])
            (official / OBSERVATIONS_FILE).unlink()
            entry["value_origin"] = "decoded_source_cells"
            manifest.write_text(json.dumps({"files": [entry]}), encoding="utf-8")
            self.invalid(root, ["--stage-dir", root])

    def test_malformed_stage_argument_and_duplicate_keys_are_never_echoed(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            official = root / "official"
            official.mkdir()
            manifest = official / "provenance.json"
            manifest.write_text('{"files":[],"files":[]}', encoding="utf-8")
            self.invalid(root, ["--stage-dir", root])
            for args in ([], ["--stage", root], ["--stage-dir", root, "--stage-dir", root],
                         ["--source-file", PRIVATE]):
                self.invalid(root, args, usage=True)
            for bad in ("", root / ".." / root.name, official, manifest):
                self.invalid(root, ["--stage-dir", bad])
