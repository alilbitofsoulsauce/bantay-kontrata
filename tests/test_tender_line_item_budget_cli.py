"""Exercise the item-level budget audit via its operator-facing command and original CSVs."""
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE


CLI = Path(__file__).resolve().parents[1] / "tools" / "audit_tender_line_item_budgets.py"
PRIVATE = "PRIVATE_SYNTHETIC_AWARD_OR_WORKSHEET_VALUE"
HEADINGS = {
    "raw_bid_reference": "Bid Reference No.", "raw_line_item_number": "Line Item No",
    "raw_notice_title": "Notice Title", "raw_classification": "Classification",
    "raw_solicitation_number": "Solicitation No.", "raw_item_name": "Item Name",
    "raw_unit_of_measure": "UOM", "raw_quantity": "Quantity",
    "raw_item_budget_php": "Item Budget",
}


def line(ref, number, name, qty, budget, **other):
    return staging.source_fields(ref, **{
        "Award Reference No.": "77777", "Award Date": "21/10/2026",
        "Approved Budget of the Contract": "10,000.00", "Contract Amount": "9,500.00",
        "Awardee Organization Name": PRIVATE, "Award Title": PRIVATE,
        "Notice Title": "Supply of tools &amp; parts", "Solicitation No.": "",
        "Line Item No": number, "Item Name": name, "UOM": "piece",
        "Quantity": qty, "Item Budget": budget, **other,
    })


def fingerprint(root):
    # Include names, exact bytes and last-write times, not access times.
    return {p.relative_to(root): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest()
                                  if p.is_file() else None) for p in root.rglob("*")}


class TenderLineItemBudgetCommandTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.base = self.fx.fixture_base()

    def invoke(self, *args, error=None, code=0):
        before = fingerprint(self.fx.root)
        run = subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)], cwd=self.fx.root,
                             capture_output=True, encoding="utf-8", timeout=45)
        self.assertEqual(fingerprint(self.fx.root), before, "audit must not write to stage, originals or cwd")
        self.assertEqual(run.returncode, code, run.stderr)
        self.assertNotIn(PRIVATE, run.stdout + run.stderr)
        self.assertNotIn(str(self.fx.root), run.stdout + run.stderr)
        if error is not None:
            self.assertEqual(run.stdout, "")
            self.assertEqual(json.loads(run.stderr), {"status": "error", "error": error})
            return
        self.assertEqual(run.stderr, "")
        return json.loads(run.stdout)

    def test_one_cent_differences_replay_nine_cells_per_line_despite_unchanged_notice_and_award(self):
        # Two sibling lines have different recorded budgets in two editions.
        # Every row retains the same ABC and award amount; neither is line evidence.
        gear, valve = ' Gear, model "A" &amp; set ', "Valve body"
        foreign = line("88001", "1", PRIVATE, "9", "123", **{
            "Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "foreign\r\nmultiline"})
        a = self.fx.source("a.csv", foreign, line(" 0088001 ", "1", gear, "010.000", " 6,000.00 "),
                           line("88001", "2", valve, "2", "4,000.00"))
        b = self.fx.source("b.csv", line("88001", "2", valve, "02.00", "3999.99"), foreign,
                           line("88001", "1", gear, "10", "6000.01"))
        first, _ = self.fx.stage(self.base, a, "first", "2026Q4")
        alias, _ = self.fx.stage(first, a, "alias", "2027Q1")
        second, _ = self.fx.stage(alias, b, "second", "2026Q4")
        # Projected tables are deliberately unusable: only manifest and archive
        # can be used to select rows. They must never become a fallback source.
        for filename in (staging.LINE_FILE, staging.TENDER_FILE, staging.AWARD_FILE):
            (second / "official" / filename).write_text(PRIVATE, encoding="utf-8")
        alias_doc = self.invoke("--stage-dir", alias)
        self.assertEqual((alias_doc["leads"], alias_doc["coverage"]["assessed_line_item_pairs"]), ([], 0))
        doc = self.invoke("--stage-dir", second)
        self.assertEqual((doc["schema_version"], doc["status"]), (1, "assessed"))
        c = doc["coverage"]
        self.assertEqual((c["legacy_rows"], c["assessed_line_item_pairs"], c["flagged_line_item_pairs"],
                          c["flagged_tenders"]), (1, 2, 2, 1))
        raw_by_key = {}
        for release, path in (("2026Q4", a), ("2027Q1", a), ("2026Q4", b)):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            with path.open(encoding="utf-8", newline="") as f:
                for rownum, cells in enumerate(csv.DictReader(f), 1):
                    if cells["Procuring Entity (PE)"] != staging.BUYER:
                        continue
                    self.assertEqual((cells["Approved Budget of the Contract"], cells["Contract Amount"]),
                                     ("10,000.00", "9,500.00"))
                    raw_by_key[(cells["Line Item No"], release, digest, str(rownum))] = {
                        k: cells[h] for k, h in HEADINGS.items()}
        self.assertEqual(len(raw_by_key), 6)
        expected = {"1": ["600000", "600001"], "2": ["399999", "400000"]}
        self.assertCountEqual([l["line_item_number"] for l in doc["leads"]], expected.keys())
        found = []
        for lead in doc["leads"]:
            n = lead["line_item_number"]
            self.assertEqual((lead["case_id"], lead["field"], lead["status"], lead["values_centavos"]),
                             ("philgeps:tender:88001", "item_budget_php", "different_recorded_item_budgets", expected[n]))
            for o in lead["observations"]:
                key = (n, o["source_release"], o["source_sha256"], o["source_record_number"])
                found.append(key)
                self.assertEqual({k: v for k, v in o.items() if k.startswith("raw_")}, raw_by_key[key])
        self.assertCountEqual(found, raw_by_key.keys(), "retain alias citations without inflating lines")
        self.assertIn("schedule", doc["reviewer_check"].lower())
        self.assertIn("supplement", doc["reviewer_check"].lower())
        self.assertIn("corruption", doc["limitations"].lower())

    def test_noncomparable_inputs_are_not_reported_as_clean_equal_budgets(self):
        supported = line("911", "1", "Cable", "3", "300.00")
        first, _ = self.fx.stage(self.base, self.fx.source("a.csv", supported), "first")
        # A genuine second digest, with a literal equal quantity: budget is
        # equal in cents. The case is assessed with no budget difference.
        eq = line("911", "1", "Cable", "03.000", "300")
        second, _ = self.fx.stage(first, self.fx.source("b.csv", eq), "equal")
        ok = self.invoke("--stage-dir", second)
        self.assertEqual((ok["status"], ok["coverage"]["assessed_line_item_pairs"], ok["leads"]),
                         ("assessed", 1, []))
        # A positive budget difference alone no longer suffices once the
        # requested quantity changes. No cherry-picking the first two editions.
        changed = line("911", "1", "Cable", "4", "301")
        third, _ = self.fx.stage(second, self.fx.source("c.csv", changed), "changed")
        different = self.invoke("--stage-dir", third)
        self.assertEqual((different["status"], different["coverage"]["assessed_line_item_pairs"],
                          different["coverage"]["ambiguous_line_item_pairs"], different["leads"]),
                         ("unavailable", 0, 1, []))

    def test_missing_source_is_not_a_zero_and_corrupted_archive_yields_no_partial_json(self):
        old = self.invoke("--stage-dir", self.base)
        self.assertEqual((old["status"], old["reason"], old["coverage"], old["leads"]),
                         ("unavailable", "observation_archive_unavailable", None, []))
        first, _ = self.fx.stage(self.base, self.fx.source("a.csv", line("811", "1", "Tray", "1", "100")), "first")
        second, _ = self.fx.stage(first, self.fx.source("b.csv", line("811", "1", "Tray", "1", "101")), "second")
        archive = second / "official" / OBSERVATIONS_FILE
        # Corruption after otherwise valid records cannot return an earlier
        # finding, raw cells, local paths, or untrusted text in stderr.
        with archive.open("ab") as f:
            f.write(('{"' + PRIVATE + '": 1, "' + PRIVATE + '": 2}\n').encode("ascii"))
        self.invoke("--stage-dir", second, error="invalid_or_incomplete_stage", code=1)
        archive.unlink()
        self.invoke("--stage-dir", second, error="invalid_or_incomplete_stage", code=1)

    def test_changed_alias_budget_rejects_stage_instead_of_counting_a_third_edition(self):
        a = self.fx.source("a.csv", line("812", "1", "Tray", "1", "10.00"))
        first, _ = self.fx.stage(self.base, a, "first")
        second, _ = self.fx.stage(first, self.fx.source("b.csv", line("812", "1", "Tray", "1", "10.01")), "second")
        alias, _ = self.fx.stage(second, a, "alias", "2027Q2")
        archive = alias / "official" / OBSERVATIONS_FILE
        rows = [json.loads(s) for s in archive.read_bytes().splitlines()]
        next(r for r in rows if r["source_release"] == "2027Q2")["values"]["item_budget_php"] = "10.02"
        archive.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        self.invoke("--stage-dir", alias, error="invalid_or_incomplete_stage", code=1)

    def test_explicit_root_only_and_no_leaked_argument_or_path(self):
        for args, code in ((("--stage-dir", self.base, "--stage-dir", self.base), 2),
                           (("--stage", self.base), 2),
                           (("--stage-dir", self.fx.root / PRIVATE), 1)):
            with self.subTest(args=args):
                self.invoke(*args, error="invalid_arguments" if code == 2 else "invalid_or_incomplete_stage", code=code)
