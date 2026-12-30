"""Detached review CSV provenance tests; synthetic local rows, no downloads or navigation."""
import csv
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
LEGACY_COLUMNS = [
    "snapshot_id", "case_id", "queue", "title", "record_date", "bid_reference",
    "official_award_reference", "amount_or_budget_php", "isolation_forest_score",
    "above_cutoff", "review_status", "reviewer", "official_notice_url", "evidence_url",
    "notes", "updated_at_utc", "evidence_ref",
]
TYPED_COLUMNS = [
    "dpwh_contract_id", "snapshot_source_url", "snapshot_source_kind", "record_date_role", "amount_role",
]
LEGACY = "https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=99001101"
MODERN = "https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/99001102"
DPWH = "https://transparency.dpwh.gov.ph/projects/SYNTH-PROJECT-01"
REVIEW_URL = "https://example.invalid/synthetic-reviewer-document"
REVIEW_REF = "Manual worksheet, page 4"
REVIEW_NOTE = 'Handwritten note: "compare both dates".\nNot independent evidence.'
UPDATED = "2026-11-17T08:30:00.000Z"

FIXTURES = [
    ("award:synthetic-a", "award", {
        "title": "Award, synthetic", "award_date": "2026-05-12", "published_date": "2026-05-01",
        "bid_reference": "99001101", "official_award_reference": "77332211",
        "official_notice_link": LEGACY, "contract_amount": 95, "approved_budget_php": 160,
    }),
    ("tender:99001102", "tender", {
        "title": "Tender, synthetic", "published_date": "2026-05-03", "bid_reference": "99001102",
        "official_award_reference": "77556611", "official_notice_link": MODERN,
        "approved_budget_php": 150, "contract_amount": 900, "abc_php": 800,
    }),
    ("dpwh:SYNTH-PROJECT-01", "dpwh", {
        "title": "Project, synthetic", "dpwh_contract_id": "SYNTH-PROJECT-01",
        "official_award_reference": "77001122", "start_date": "2026-06-01", "infra_year": 2025,
        "source_url": DPWH, "official_notice_link": LEGACY,
        "contract_cost_php": 80, "abc_php": 100,
    }),
    ("dpwh:SYNTH-PROJECT-02", "dpwh", {
        "title": "Year-only project, synthetic", "dpwh_contract_id": "SYNTH-PROJECT-02",
        "infra_year": 2025, "official_notice_link": LEGACY,
        "contract_cost_php": None, "abc_php": 100,
    }),
    ("dpwh:SYNTH-ZERO", "dpwh", {
        "title": "Recorded zero cost, synthetic", "dpwh_contract_id": "SYNTH-ZERO",
        "contract_cost_php": 0, "abc_php": 100,
    }),
    ("dpwh:SYNTH-NONFINITE", "dpwh", {
        "title": "Invalid cost, recorded budget, synthetic", "dpwh_contract_id": "SYNTH-NONFINITE",
        "abc_php": 125,
    }),
    ("dpwh:SYNTH-UNAVAILABLE", "dpwh", {
        "title": "No numeric project amounts, synthetic", "dpwh_contract_id": "SYNTH-UNAVAILABLE",
        "abc_php": "150", "contract_amount": 700,
    }),
    ("award:synthetic-linked-budget-only", "award", {
        "title": "No recorded Award amount, synthetic", "official_award_reference": "77332212",
        "bid_reference": "99001101", "official_notice_link": LEGACY,
        "contract_amount": None, "approved_budget_php": 180,
    }),
    ("award:synthetic-missing", "award", {
        "title": "Award without direct evidence", "official_award_reference": "77112333",
        "bid_reference": "99001101", "source_url": LEGACY,
    }),
    ("tender:99001103", "tender", {
        "title": "Tender link points at another reference", "bid_reference": "99001103",
        "published_date": "2026-07-10", "official_notice_link": LEGACY,
        "source_url": "https://philgeps.gov.ph/Indexes/getFormerOpportunities",
        "approved_budget_php": None, "contract_amount": 90, "contract_cost_php": 80, "abc_php": 100,
    }),
    ("tender:99001104", "tender", {
        "title": "Generic search is not an exact tender", "bid_reference": "99001104",
        "published_date": "2026-07-11", "official_notice_link": "https://philgeps.gov.ph/Indexes/index",
    }),
    ("award:synthetic-mixed-date", "award", {
        "title": "Award without recorded award date", "official_award_reference": "77001155",
        "published_date": "2026-07-12",
    }),
]


@unittest.skipUnless(NODE, "Node is required for detached review CSV tests.")
class ReviewCsvSourceRoleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workflow = (ROOT / "review_workflow.js").read_text(encoding="utf-8")
        template = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")

        def snippet(source, start, end):
            begin = source.index(start)
            return source[begin:source.index(end, begin)]

        context = {
            "fixtures": FIXTURES, "reviewer_url": REVIEW_URL, "reviewer_ref": REVIEW_REF,
            "reviewer_note": REVIEW_NOTE, "updated_at": UPDATED,
        }
        harness = f"const context = {json.dumps(context, ensure_ascii=True)};\n" + r"""
const data = {snapshot_id:"synthetic-snapshot-abcdef"};
const reviewRecords = new Map(context.fixtures.map(([key,kind,d])=>[key,{kind,d}]));
reviewRecords.get("dpwh:SYNTH-NONFINITE").d.contract_cost_php = Infinity;
reviewRecords.get("dpwh:SYNTH-UNAVAILABLE").d.contract_cost_php = NaN;
const reviewViews = Object.fromEntries(["award","tender","dpwh"].map(kind=>[kind,{title:d=>d.title}]));
const entries = context.fixtures.map(([key])=>({
  key,status:"needs_documents",reviewer:"Synthetic Reviewer",evidence_url:context.reviewer_url,
  evidence_ref:context.reviewer_ref,notes:context.reviewer_note,updated_at:context.updated_at,
}));
"""
        javascript = (
            harness
            + snippet(template, "function evidenceSource(", "function drawTenderSource(")
            + snippet(workflow, "const reviewStatuses =", "const reviewStorageKey =")
            + snippet(workflow, "function evidenceLink(", "function loadReviews(")
            + snippet(workflow, "function csvCell(", "function downloadReviewFile(")
            + r"""
const detached = serializeReviews(new Map(entries.map(entry=>[entry.key,entry])));
const restored = [...parseReviews(JSON.parse(detached)).values()];
process.stdout.write(JSON.stringify({csv:reviewCsv(entries),detached,restored,entries}));
"""
        )
        proc = subprocess.run([NODE], input=javascript, capture_output=True, encoding="utf-8", timeout=20)
        if proc.returncode:
            raise AssertionError(proc.stdout + proc.stderr)
        cls.result = json.loads(proc.stdout)

    def csv_rows(self):
        raw = self.result["csv"]
        self.assertTrue(raw.startswith("\ufeff"))
        self.assertTrue(raw.endswith("\r\n"))
        reader = csv.DictReader(io.StringIO(raw[1:], newline=""))
        parsed = list(reader)
        self.assertEqual(reader.fieldnames, LEGACY_COLUMNS + TYPED_COLUMNS)
        self.assertEqual([row["case_id"] for row in parsed], [key for key, _, _ in FIXTURES])
        rows = {row["case_id"]: row for row in parsed}
        self.assertTrue(all(None not in row for row in rows.values()))
        return rows

    def test_export_distinguishes_linked_tender_and_dpwh_sources_without_promoting_reviewer_evidence(self):
        rows = self.csv_rows()
        award = rows["award:synthetic-a"]
        tender = rows["tender:99001102"]
        dpwh = rows["dpwh:SYNTH-PROJECT-01"]
        self.assertEqual((award["bid_reference"], award["official_award_reference"]), ("99001101", "77332211"))
        self.assertEqual(award["dpwh_contract_id"], "")
        self.assertEqual(tender["official_award_reference"], "")
        self.assertEqual(dpwh["official_award_reference"], "")
        self.assertEqual(dpwh["dpwh_contract_id"], "SYNTH-PROJECT-01")

        for row, official, url, role in (
            (award, LEGACY, LEGACY, "linked_tender_notice"),
            (tender, MODERN, MODERN, "tender_notice"),
            (dpwh, "", DPWH, "dpwh_project_source"),
        ):
            self.assertEqual((row["official_notice_url"], row["snapshot_source_url"], row["snapshot_source_kind"]),
                             (official, url, role))
        for key in ("dpwh:SYNTH-PROJECT-02", "award:synthetic-missing", "tender:99001103", "tender:99001104"):
            with self.subTest(case=key):
                row = rows[key]
                self.assertEqual((row["official_notice_url"], row["snapshot_source_url"], row["snapshot_source_kind"]),
                                 ("", "", "unavailable"))
        for row in rows.values():
            self.assertEqual(row["evidence_url"], REVIEW_URL)
            self.assertEqual(row["evidence_ref"], REVIEW_REF)
            self.assertEqual(row["notes"], REVIEW_NOTE)
            self.assertEqual(row["updated_at_utc"], UPDATED)
        self.assertEqual(award["title"], "Award, synthetic")

    def test_record_date_labels_describe_the_selected_recorded_field_including_year_only(self):
        rows = self.csv_rows()
        for key, date, role in (
            ("award:synthetic-a", "2026-05-12", "award_date"),
            ("tender:99001102", "2026-05-03", "portal_publication_date"),
            ("dpwh:SYNTH-PROJECT-01", "2026-06-01", "project_start_date"),
            ("dpwh:SYNTH-PROJECT-02", "2025", "infrastructure_year"),
            ("award:synthetic-missing", "", "unavailable"),
            ("award:synthetic-mixed-date", "2026-07-12", "portal_publication_date"),
        ):
            with self.subTest(case=key):
                self.assertEqual((rows[key]["record_date"], rows[key]["record_date_role"]), (date, role))

    def test_record_amount_role_matches_only_finite_values_for_that_queue(self):
        rows = self.csv_rows()
        cases = (
            ("award:synthetic-a", "95", "award_amount"),
            ("award:synthetic-linked-budget-only", "", "unavailable"),
            ("award:synthetic-missing", "", "unavailable"),
            ("tender:99001102", "150", "tender_approved_budget"),
            ("tender:99001103", "", "unavailable"),
            ("dpwh:SYNTH-PROJECT-01", "80", "dpwh_contract_cost"),
            ("dpwh:SYNTH-PROJECT-02", "100", "dpwh_approved_budget"),
            ("dpwh:SYNTH-ZERO", "0", "dpwh_contract_cost"),
            ("dpwh:SYNTH-NONFINITE", "125", "dpwh_approved_budget"),
            ("dpwh:SYNTH-UNAVAILABLE", "", "unavailable"),
        )
        for key, amount, role in cases:
            with self.subTest(case=key):
                row = rows[key]
                self.assertEqual((row["amount_or_budget_php"], row["amount_role"]), (amount, role))

    def test_backup_json_preserves_previous_schema_and_reviewer_values(self):
        body = json.loads(self.result["detached"])
        self.assertEqual(body, {
            "schema": "bantay-kontrata-tagum-reviews-v1", "snapshot_id": "synthetic-snapshot-abcdef",
            "entries": self.result["entries"],
        })
        self.assertEqual(self.result["restored"], self.result["entries"])
        for entry in body["entries"]:
            self.assertEqual(set(entry), {
                "key", "status", "reviewer", "evidence_url", "evidence_ref", "notes", "updated_at",
            })


if __name__ == "__main__":
    unittest.main()
