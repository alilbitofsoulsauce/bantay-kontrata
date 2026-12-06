"""Reproducibility, privacy and integrity checks for the school-only dataset pack."""
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from tools import export_school_dataset as e


class SchoolDatasetTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="bantay-school-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "official"
        self.data.mkdir()
        self.output = self.root / "Bantay-Kontrata-Dataset.zip"
        self.tenders = [
            ("999999991", "2024-10-01", "2024-10-14", "12000.00", "Goods", "Public Bidding", "2024Q4"),
            ("999999992", "2024-10-04", "2024-11-15", "15000.00", "Civil Works", "Public Bidding", "2024Q4"),
        ]
        self.tender_fields = list(e.TENDER_INPUT) + ["notice_title", "supplier_info", "risk_tagger"]
        self.tenders = [(*r, "PERSON_PRIVATE_SENTINEL", "supplier@email.invalid", "NOT_A_LABEL") for r in self.tenders]
        self.awards = [
            ("899999991", "999999991", "2024-11-01", "2024-11-15", "5000.00", "12000.00", "Goods", "Public Bidding", "2024Q4"),
            ("899999992", "999999991", "2024-11-02", "2024-11-15", "7000.00", "12000.00", "Goods", "Public Bidding", "2024Q4"),
            ("899999993", "", "2024-11-05", "2024-11-15", "5000.00", "8000.00", "Goods", "Public Bidding", "2024Q4"),
            ("899999994", "999999999", "2024-11-08", "2024-11-15", "5000.00", "8000.00", "Goods", "Public Bidding", "2024Q4"),
        ]
        self.award_fields = list(e.AWARD_INPUT) + ["awardee"]
        self.awards = [(*r, "Some Other Private Supplier") for r in self.awards]
        self.provenance = {"publisher_portal":e.CATALOG, "buyer_filter":"CITY OF TAGUM, DAVAO DEL NORTE",
                           "files":[{"release":"2024Q4", "source_sha256":"a"*64, "source_bytes":987,
                                     "download_page":"https://drive.google.com/file/d/ab_cd-ef/view"}]}
        self.write_inputs()

    def write_inputs(self):
        (self.data/e.SOURCE["tenders"]).write_bytes(e.csv_bytes(self.tender_fields,self.tenders))
        (self.data/e.SOURCE["awards"]).write_bytes(e.csv_bytes(self.award_fields,self.awards))
        (self.data/e.SOURCE["provenance"]).write_text(json.dumps(self.provenance),encoding="utf-8")
        (self.data/"raw_human_reviews.json").write_text("notes, token, model label",encoding="utf-8")

    def test_allowlist_join_and_dates(self):
        blob, m = e.pack(self.data)
        self.assertEqual(m["counts"]["tenders"]["rows"],2)
        self.assertEqual(m["counts"]["awards"]["tender_link_status"],
                         {"linked":2,"outside_export":1,"reference_not_present":1})
        with ZipFile(io.BytesIO(blob)) as z:
            tenders = list(csv.DictReader(io.StringIO(z.read("tenders.csv").decode())))
            awards = list(csv.DictReader(io.StringIO(z.read("awards.csv").decode())))
            self.assertEqual(13, int(tenders[0]["observed_portal_days"]))
            self.assertEqual({tenders[0]["tender_key"]}, {a["linked_tender_key"] for a in awards[:2]})
            self.assertEqual("",awards[3]["linked_tender_key"])
            for key in z.namelist():
                member = z.read(key)
                for not_allowed in (b"PERSON_PRIVATE_SENTINEL", b"supplier@email.invalid", b"NOT_A_LABEL",
                                    b"Some Other Private Supplier", b"999999991", b"899999991", b"raw_human_reviews"):
                    self.assertNotIn(not_allowed, member)
            self.assertEqual(set(e.TENDER_COLUMNS), set(tenders[0]))
            self.assertEqual(set(e.AWARD_COLUMNS), set(awards[0]))

    def test_inputs_roundtrip_deterministic_and_patch_detected(self):
        blob, manifest = e.pack(self.data)
        self.assertEqual(blob,e.pack(self.data)[0])
        self.assertEqual(e.save(self.output, blob), "created")
        self.assertEqual(e.save(self.output, blob), "identical")
        self.assertEqual(e.verify(self.output), manifest)
        self.awards.reverse()
        self.write_inputs()
        other, other_m = e.pack(self.data)
        self.assertEqual(manifest["files"], other_m["files"])
        self.assertNotEqual(manifest["source_inputs"],other_m["source_inputs"])
        with self.assertRaisesRegex(ValueError,"different"):
            e.save(self.output, other)
        tampered = self.root/"bad.zip"
        with ZipFile(io.BytesIO(blob),"r") as source, ZipFile(tampered,"w") as dest:
            for n in source.namelist():
                raw = source.read(n)
                e.entry(dest, n, raw.replace(b"12000.00", b"99999.00") if n=="tenders.csv" else raw)
        with self.assertRaisesRegex(ValueError,"verification failed"):
            e.verify(tampered)

    def test_verifier_recomputes_manifest_counts_and_dates(self):
        blob, _ = e.pack(self.data)
        for field, fake in (("rows", 99_999_999), ("max_publication_date", "2099-01-01"),
                            ("rows_by_publication_year", {"2024": 999})):
            with self.subTest(field=field):
                changed = io.BytesIO()
                with ZipFile(io.BytesIO(blob), "r") as src, ZipFile(changed, "w") as dst:
                    for member in src.namelist():
                        raw = src.read(member)
                        if member == e.MANIFEST:
                            claims = json.loads(raw)
                            claims["counts"]["tenders"][field] = fake
                            raw = json.dumps(claims)
                        e.entry(dst, member, raw)
                with self.assertRaisesRegex(ValueError, "counts or date coverage"):
                    e.verify(changed)

    def test_verifier_checks_csv_columns_even_when_manifest_bytes_match(self):
        blob, manifest = e.pack(self.data)
        changed = io.BytesIO()
        with ZipFile(io.BytesIO(blob), "r") as src, ZipFile(changed, "w") as dst:
            name = "tenders.csv"
            raw = src.read(name).replace(b"tender_key,", b"unrecognized_column,", 1)
            manifest["files"][name] = {"bytes": len(raw), "sha256": e.sha(raw)}
            for member in src.namelist():
                value = raw if member == name else json.dumps(manifest) if member == e.MANIFEST else src.read(member)
                e.entry(dst, member, value)
        with self.assertRaisesRegex(ValueError, "Unexpected CSV header"):
            e.verify(changed)

    def test_unknown_category_or_source_quarter_does_not_pass_as_verified(self):
        initial = self.tenders[0]
        self.tenders[0] = (*initial[:4], "PII IN WRONG COLUMN", *initial[5:])
        self.write_inputs()
        with self.assertRaisesRegex(ValueError,"unmapped controlled"):
            e.pack(self.data)
        self.tenders[0] = (*initial[:6], "2025Q4", *initial[7:])
        self.write_inputs()
        with self.assertRaisesRegex(ValueError,"source quarter"):
            e.pack(self.data)

    def test_duplicate_identifier_and_nonpositive_interval_fail(self):
        i = self.tenders[0]
        self.tenders[1] = i
        self.write_inputs()
        with self.assertRaisesRegex(ValueError,"duplicate tender"):
            e.pack(self.data)
        self.tenders = [(*i[:2], i[1], *i[3:])]
        self.write_inputs()
        with self.assertRaisesRegex(ValueError,"nonpositive"):
            e.pack(self.data)

    def test_sealed_and_repo_output_refused(self):
        with self.assertRaisesRegex(ValueError,"checkout"):
            e.save(e.ROOT/"review"/"must-not-write.zip", b"no")
        (self.root/"active.json").write_text("{}",encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"sealed"):
            e.save(self.output, b"no")

    def test_cli_build_and_verify(self):
        script = e.ROOT/"tools"/"export_school_dataset.py"
        command = [sys.executable, "-B", str(script), "build", "--official", str(self.data), "--output", str(self.output)]
        created = json.loads(subprocess.check_output(command,text=True))
        repeated = json.loads(subprocess.check_output(command,text=True))
        verified = json.loads(subprocess.check_output([sys.executable,"-B",str(script),"verify",str(self.output)],text=True))
        self.assertEqual((created["state"],repeated["state"],verified["state"]), ("created","identical","verified"))
        self.assertEqual(created["sha256"],verified["sha256"])
        check = [sys.executable, "-B", str(script), "verify", str(self.output), "--expected-sha256"]
        match = json.loads(subprocess.check_output(check + [created["sha256"]], text=True))
        self.assertEqual(match["sha256"], created["sha256"])
        mismatch = subprocess.run(check + ["0" * 64], capture_output=True, text=True)
        self.assertEqual(mismatch.returncode, 2)
        self.assertIn("does not match the trusted SHA-256", mismatch.stderr)


if __name__ == "__main__":
    unittest.main()
