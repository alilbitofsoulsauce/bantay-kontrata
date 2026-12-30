"""End-to-end, read-only Tender requested-quantity checks on synthetic source files."""
from contextlib import redirect_stderr, redirect_stdout
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from tools import audit_tender_line_item_quantities as cli


CLI = Path(cli.__file__)
PRIVATE = "UNRELATED_SYNTHETIC_PRIVATE_VALUE"


def line(bid, quantity, number="1", name="Aluminum tray", unit="piece", **overrides):
    return staging.source_fields(bid, **{
        "Line Item No": number, "Item Name": name, "Quantity": quantity, "UOM": unit,
        "Solicitation No.": "RFQ-20", "Notice Title": "Kitchen supplies",
        "Award Title": PRIVATE, **overrides,
    })


def tree(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


class TenderLineItemQuantityCommandTests(unittest.TestCase):
    def setUp(self):
        self.f = staging.RefreshSnapshotTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.base = self.f.fixture_base()

    def invalid(self, args, *, usage=False):
        before = tree(self.f.root)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli.main(list(map(str, args)))
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(tree(self.f.root), before)
        self.assertEqual((code, out.getvalue(), json.loads(err.getvalue())),
                         (2 if usage else 1, "", {"status": "error", "error":
                          "invalid_arguments" if usage else "invalid_or_incomplete_stage"}))
        self.assertNotIn(PRIVATE, err.getvalue())
        self.assertNotIn(str(self.f.root), err.getvalue())

    def test_process_citations_replay_original_rows_not_merged_values_or_sibling_lines(self):
        # A non-Tagum multiline CSV record means the item's national logical record is
        # 2 in a.csv and 3 in b.csv, not its physical line number or its staged offset.
        other = staging.source_fields("7", **{"Procuring Entity (PE)": "OTHER BUYER",
                                              "Notice Title": "two\nlines"})
        a = self.f.source("a.csv", other, line(" 00610 ", " 010.00 "),
                          line("610", "99", "2", name="Steel tray"),
                          line("611", "12", "1"), line("620", "1"))
        b = self.f.source("b.csv", line("611", "10", "2"), other, line("610", "\t12.0"),
                          line("610", "99.00", "2", name="Steel tray"),
                          line("620", "01.000"))
        first, _ = self.f.stage(self.base, a, "first")
        alias_only, _ = self.f.stage(first, a, "alias-only", "2027Q1")
        self.assertEqual(cli.report(alias_only)["coverage"]["assessed_line_item_pairs"], 0)
        second, _ = self.f.stage(alias_only, b, "second", "2027Q2")
        # Only the manifest and observation archive are inputs. Misleading
        # projected or merged rows cannot manufacture or erase a line lead.
        for filename in ("tagum_philgeps_line_items.csv", "tagum_philgeps_tenders.csv"):
            (second / "official" / filename).write_text(PRIVATE, encoding="utf-8")
        before = tree(self.f.root)
        run = subprocess.run([sys.executable, "-B", str(CLI), "--stage-dir", str(second)],
                             cwd=self.f.root, capture_output=True, encoding="utf-8", timeout=45)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertNotIn(PRIVATE, run.stdout)
        doc = json.loads(run.stdout)
        self.assertEqual(doc, cli.report(second))
        self.assertEqual(tree(self.f.root), before)
        self.assertEqual(doc["status"], "assessed")
        c = doc["coverage"]
        self.assertEqual((c["legacy_rows"], c["assessed_line_item_pairs"], c["flagged_line_item_pairs"],
                          c["flagged_tenders"]), (1, 3, 1, 1))
        lead, = doc["leads"]
        self.assertEqual((lead["case_id"], lead["line_item_number"], lead["field"], lead["status"],
                          lead["quantities"]), ("philgeps:tender:610", "1", "quantity",
                          "different_recorded_quantities", ["10", "12"]))
        paths = {("2026Q4", sha256(a)): a, ("2027Q1", sha256(a)): a, ("2027Q2", sha256(b)): b}
        self.assertCountEqual([(o["source_release"], o["source_sha256"], o["source_record_number"])
                               for o in lead["observations"]],
                              [(release, digest, "2" if path == a else "3")
                               for (release, digest), path in paths.items()])
        # Compare ALL eight cited raw cells, including padding, to an independent
        # read of the named original CSV and national logical row.
        headings = {"raw_bid_reference": "Bid Reference No.", "raw_line_item_number": "Line Item No",
                    "raw_notice_title": "Notice Title", "raw_classification": "Classification",
                    "raw_solicitation_number": "Solicitation No.", "raw_item_name": "Item Name",
                    "raw_quantity": "Quantity", "raw_unit_of_measure": "UOM"}
        for o in lead["observations"]:
            with paths[o["source_release"], o["source_sha256"]].open(encoding="utf-8", newline="") as file:
                raw = list(csv.DictReader(file))[int(o["source_record_number"]) - 1]
            self.assertEqual({k: v for k, v in o.items() if k.startswith("raw_")},
                             {k: raw[h] for k, h in headings.items()})
        for phrase in ("logical row", "dated notice item schedule", "specifications", "supplements"):
            self.assertIn(phrase, doc["reviewer_check"])
        for phrase in ("not a lot identifier", "not establish", "awarded", "delivered", "price",
                       "not clearance", "corruption"):
            self.assertIn(phrase, doc["limitations"])

    def test_context_and_line_identity_vetoes_do_not_erase_an_unrelated_pair(self):
        # Each row at right differs in quantity; none of the controls has a
        # clean like-for-like pair, except the explicit lead for bid 901.
        left = [line(str(bid), "10") for bid in range(901, 914)]
        right = [line("901", "12"), line("902", "12", name="Steel tray"),
                 line("903", "12", unit="box"), line("904", "12", **{"Notice Title": "Kitchen pans"}),
                 line("905", "12", **{"Classification": "Services"}),
                 line("906", "12", **{"Solicitation No.": ""}), line("907", "12", name=""),
                 line("908", "12", unit=""), line("909", "1,2"), line("910", ""),
                 line("911", "12", number="2"), line("912", "12"), line("913", "12")]
        # Ambiguous quantity already within the original file for 912; for 913
        # an unassignable line carries real item cells. Neither can be discarded.
        left += [line("912", "11"), line("913", "4", number="")]
        a = self.f.source("left.csv", *left)
        b = self.f.source("right.csv", *right)
        first, _ = self.f.stage(self.base, a, "v1")
        second, _ = self.f.stage(first, b, "v2")
        before = tree(self.f.root)
        report = cli.report(second)
        self.assertEqual([(l["case_id"], l["line_item_number"]) for l in report["leads"]],
                         [("philgeps:tender:901", "1")])
        c = report["coverage"]
        self.assertEqual(c["bound_line_item_pairs"], c["assessed_line_item_pairs"]
                         + c["unassessed_line_item_pairs"] + c["ambiguous_line_item_pairs"])
        self.assertEqual(c["assessed_line_item_pairs"], 1)
        self.assertEqual(tree(self.f.root), before)

    def test_unknown_heading_withholds_only_affected_lines_and_alias_tamper_is_sanitized(self):
        a = self.f.source("a.csv", line("901", "10"), line("902", "2"))
        b = self.f.source("b.csv", line("901", "12"), line("902", "3"))
        extra = "Alternate Requested Quantity"
        unknown = staging.csv_file(self.f.root / "extra.csv", [*staging.COLUMNS, extra],
                                   [{**line("902", "4"), extra: PRIVATE}])
        first, _ = self.f.stage(self.base, a, "v1")
        second, _ = self.f.stage(first, b, "v2", "2027Q1")
        third, _ = self.f.stage(second, unknown, "extra", "2027Q2")
        stage, _ = self.f.stage(third, a, "alias", "2027Q3")
        before = tree(self.f.root)
        doc = cli.report(stage)
        self.assertEqual([l["case_id"] for l in doc["leads"]], ["philgeps:tender:901"])
        self.assertEqual(doc["coverage"]["header_unattested_tenders"], 1)
        self.assertEqual(tree(self.f.root), before)
        # A fabricated value at the same release-alias/digest/logical row is
        # archive inconsistency, not a difference in purchased quantities.
        archive = stage / "official" / OBSERVATIONS_FILE
        rows = [json.loads(s) for s in archive.read_bytes().splitlines()]
        next(r for r in rows if r["source_release"] == "2027Q3")["values"]["quantity"] = PRIVATE
        archive.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        self.invalid(["--stage-dir", stage])

    def test_legacy_is_unavailable_even_with_projected_rows_and_no_fallback(self):
        before = tree(self.f.root)
        result = cli.report(self.base)
        self.assertEqual((result["status"], result["reason"], result["coverage"], result["leads"]),
                         ("unavailable", "observation_archive_unavailable", None, []))
        self.assertEqual(tree(self.f.root), before)
        (self.base / "official" / OBSERVATIONS_FILE).write_text("{}\n", encoding="utf-8")
        self.invalid(["--stage-dir", self.base])

    def test_explicit_local_root_only_and_sanitized_corrupt_inputs(self):
        for args in ([], ["--stage", self.base], ["--stage-dir", self.base, "--stage-dir", self.base],
                     ["--source-file", PRIVATE]):
            with self.subTest(args=args):
                self.invalid(args, usage=True)
        for arg in ("", self.base / ".." / self.base.name, self.base / "official", self.f.root / PRIVATE):
            with self.subTest(arg=arg):
                self.invalid(["--stage-dir", arg])
        stage, _ = self.f.stage(self.base, self.f.source("a.csv", line("901", "10")), "v1")
        manifest, archive = (stage / "official" / n for n in ("provenance.json", OBSERVATIONS_FILE))
        valid_manifest = manifest.read_bytes()
        manifest.write_text('{"files":[], "files":[]}', encoding="utf-8")
        self.invalid(["--stage-dir", stage])
        manifest.write_bytes(valid_manifest)
        archive.unlink()
        self.invalid(["--stage-dir", stage])
        for raw in (b"", b"\xff", b'{"duplicate":0,"duplicate":1}', b'{"n":1e999}',
                    ('{"private":"' + PRIVATE + '"}').encode()):
            with self.subTest(raw=raw):
                archive.write_bytes(raw)
                self.invalid(["--stage-dir", stage])
