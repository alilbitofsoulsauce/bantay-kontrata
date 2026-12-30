"""Verify the operator command against synthetic source CSVs, not projected tables."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from test_tender_line_item_budget_cli import fingerprint


CLI = Path(__file__).resolve().parents[1] / "tools" / "audit_tender_line_item_notice_budgets.py"
PRIVATE = "UNRELATED_SYNTHETIC_AWARD_VALUE"


def line(bid, item, abc, budget, **overrides):
    return staging.source_fields(bid, **{
        "Notice Title": "Pumps and spares", "Solicitation No.": "PR-SYN",
        "Line Item No": item, "Item Name": 'Valve, series "A" &amp; fittings',
        "UOM": "piece", "Quantity": "2", "Item Budget": budget,
        "Approved Budget of the Contract": abc,
        "Award Reference No.": "8811", "Contract Amount": "999,999.99",
        "Awardee Organization Name": PRIVATE, "Award Title": PRIVATE, **overrides,
    })


class TenderLineItemNoticeBudgetCommandTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.base = self.fx.fixture_base()

    def invoke(self, *args, error=None, code=0):
        before = fingerprint(self.fx.root)
        proc = subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)], cwd=self.fx.root,
                              capture_output=True, encoding="utf-8", timeout=45)
        self.assertEqual(fingerprint(self.fx.root), before, "CLI wrote to input, stage or cwd")
        output = proc.stdout + proc.stderr
        self.assertNotIn(PRIVATE, output)
        self.assertNotIn(str(self.fx.root), output)
        self.assertEqual(proc.returncode, code, output)
        if error:
            self.assertEqual(proc.stdout, "")
            self.assertEqual(json.loads(proc.stderr), {"status": "error", "error": error})
            return
        self.assertEqual(proc.stderr, "")
        return json.loads(proc.stdout)

    def test_one_cent_same_row_original_cells_alias_and_nonwinning_history(self):
        # A national off-buyer row spans two physical lines. The eligible row
        # is logical row 2. Its award identifier happens to equal the Tender ID.
        a = self.fx.source("a.csv",
            line("8811", "1", "1", "999999", **{
                "Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "foreign\r\nrow"}),
            line(" 008811 ", "1", " 9,000.00 ", " 9,000.01 "),
            line("8811", "2", "9000", "50", **{"Item Name": "Spare"}),
            line("8812", "1", "100", "100"))
        b = self.fx.source("b.csv", line("8811", "1", "9000", "8999"))
        first, _ = self.fx.stage(self.base, a, "first", "2026Q4")
        alias, _ = self.fx.stage(first, a, "alias", "2027Q1")
        final, _ = self.fx.stage(alias, b, "last", "2027Q2")
        for filename in (staging.LINE_FILE, staging.TENDER_FILE, staging.AWARD_FILE):
            # Manually poison the local synthetic projection. It is not an
            # input and cannot provide a fallback or override historical rows.
            (final / "official" / filename).write_text(PRIVATE, encoding="utf-8")
        single, aliased, history = (self.invoke("--stage-dir", s) for s in (first, alias, final))
        for doc in (single, aliased, history):
            self.assertEqual((doc["schema_version"], doc["status"]), (1, "assessed"))
            c = doc["coverage"]
            self.assertEqual((c["flagged_line_item_files"], c["flagged_line_item_pairs"], c["flagged_tenders"]),
                             (1, 1, 1))
            lead, = doc["leads"]
            self.assertEqual((lead["case_id"], lead["line_item_number"], lead["status"]),
                             ("philgeps:tender:8811", "1", "recorded_item_budget_above_notice_abc"))
        self.assertEqual(single["coverage"]["assessed_line_item_files"], 3)
        self.assertEqual(aliased["coverage"]["assessed_line_item_files"], 3)
        self.assertEqual(history["coverage"]["assessed_line_item_files"], 4)
        with a.open(encoding="utf-8", newline="") as handle:
            original = list(csv.DictReader(handle))[1]
        self.assertEqual(len(history["leads"]), 1)
        observations = history["leads"][0]["observations"]
        self.assertCountEqual([(o["source_release"], o["source_sha256"], o["source_record_number"])
                               for o in observations],
                              [(q, sha256(a), "2") for q in ("2026Q4", "2027Q1")])
        manifest = staging.json_file(final / "official" / "provenance.json")
        observed_at = {(entry["release"], entry["source_sha256"]): entry.get("observed_at")
                       for entry in manifest["files"]}
        for o in observations:
            self.assertEqual(o["observed_at"], observed_at[(o["source_release"], o["source_sha256"])])
            self.assertEqual((o["item_budget_centavos"], o["approved_budget_centavos"]), ("900001", "900000"))
            for key, heading in (("raw_bid_reference", "Bid Reference No."),
                                ("raw_line_item_number", "Line Item No"),
                                ("raw_notice_title", "Notice Title"), ("raw_classification", "Classification"),
                                ("raw_solicitation_number", "Solicitation No."), ("raw_item_name", "Item Name"),
                                ("raw_unit_of_measure", "UOM"), ("raw_quantity", "Quantity"),
                                ("raw_approved_budget_php", "Approved Budget of the Contract"),
                                ("raw_item_budget_php", "Item Budget")):
                self.assertEqual(o[key], original[heading])
        self.assertNotIn(sha256(b), json.dumps(observations))
        guidance = history["reviewer_check"].lower()
        for term in ("original", "logical row", "applicable issued notice", "schedule", "addenda"):
            self.assertIn(term, guidance)
        for term in ("does not sum", "unit price", "corruption", "not clearance"):
            self.assertIn(term, history["limitations"].lower())

    def test_individual_lines_below_abc_are_not_summed_and_equal_is_not_an_exceedance(self):
        source = self.fx.source("independent.csv",
            line("8831", "1", "100.00", "70.01"),
            line("8831", "2", "100.00", "70.00", **{"Item Name": "Cable"}),
            line("8832", "1", "100.00", "100.00"))
        stage, _ = self.fx.stage(self.base, source, "separate_lines")
        doc = self.invoke("--stage-dir", stage)
        self.assertEqual((doc["status"], doc["coverage"]["assessed_line_item_files"], doc["leads"]),
                         ("assessed", 3, []))

    def test_missing_one_role_is_not_a_clean_assessment_or_a_cross_file_comparison(self):
        first, _ = self.fx.stage(self.base, self.fx.source("a.csv", line("8841", "1", "", "150")), "first")
        second, _ = self.fx.stage(first, self.fx.source("b.csv", line("8841", "1", "100", "")), "second")
        doc = self.invoke("--stage-dir", second)
        self.assertEqual((doc["status"], doc["coverage"]["assessed_line_item_files"], doc["leads"]),
                         ("unavailable", 0, []))

    def test_legacy_is_unavailable_and_damaged_stages_emit_only_sanitized_error(self):
        old = self.invoke("--stage-dir", self.base)
        self.assertEqual((old["status"], old["reason"], old["coverage"], old["leads"]),
                         ("unavailable", "observation_archive_unavailable", None, []))
        a = self.fx.source("a.csv", line("8842", "1", "10", "10.01"))
        first, _ = self.fx.stage(self.base, a, "modern")
        alias, _ = self.fx.stage(first, a, "alias", "2027Q1")
        f = alias / "official" / OBSERVATIONS_FILE
        baseline = f.read_bytes()
        rows = [json.loads(row) for row in baseline.splitlines()]
        next(row for row in rows if row["source_release"] == "2027Q1")["values"]["approved_budget_php"] = "1"
        f.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        self.invoke("--stage-dir", alias, error="invalid_or_incomplete_stage", code=1)
        f.write_bytes(baseline + b'{"bad":1,"bad":2}\n')
        self.invoke("--stage-dir", alias, error="invalid_or_incomplete_stage", code=1)
        f.unlink()
        self.invoke("--stage-dir", alias, error="invalid_or_incomplete_stage", code=1)

    def test_only_one_explicit_stage_root_and_no_path_or_argument_leak(self):
        for args, code in (((), 2), (("--stage-dir", self.base, "--stage-dir", self.base), 2),
                           (("--stage", self.base), 2), (("--stage-dir", self.fx.root / PRIVATE), 1)):
            with self.subTest(args=args):
                self.invoke(*args, error="invalid_arguments" if code == 2 else "invalid_or_incomplete_stage",
                            code=code)
