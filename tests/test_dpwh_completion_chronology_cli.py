"""Process-level checks on fictional DPWH originals. No release or reviewer store is used."""
import csv
import gzip
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


CLI = Path(__file__).resolve().parents[1] / "tools" / "audit_dpwh_completion_chronology.py"
COLS = ("dpwh_contract_id", "title", "status", "start_date", "actual_end_date",
        "target_end_date", "source_url")
HIDDEN = "UNRELATED_FICTIONAL_CELL_NOT_FOR_OUTPUT"
TITLE = 'Pump station, "West" (phase II)'


def csv_bytes(rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\r\n")
    writer.writerow(COLS)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def row(key, actual, *, title=TITLE, status="Completed", start="2026-06-10"):
    # Every target is before the start: using it as a fallback would create false leads.
    return [key, title, status, start, actual, "2026-06-01", HIDDEN]


class DpwhCompletionChronologyCliTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="synthetic-dpwh-completion-cli-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.original = self.base / "fictional works.csv"
        self.raw = csv_bytes([
            row("", "", title="unrelated\r\nmultiline"), row("SYN-001", "2026-06-09"),
            row("SYN-EQUAL", "2026-06-10"), row("SYN-LATER", "2026-06-12"),
            row("SYN-MISSING", ""), row("SYN-ACTIVE", "2026-06-09", status="Ongoing"),
            row("SYN-BAD", "2026-02-30"), row("SYN-NOSTART", "2026-06-09", start=""),
            row("SYN-DUP", "2026-06-09"), row("SYN-DUP", "2026-06-09"),
        ])
        self.original.write_bytes(self.raw)

    def tree(self):
        return {p.relative_to(self.base): (p.lstat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in self.base.rglob("*")}

    def invoke(self, *args):
        before = self.tree()
        env = {k: v for k, v in os.environ.items() if not k.startswith("BANTAY_")}
        env.update(BANTAY_RELEASE_ROOT=str(self.base / "unused-release"),
                   BANTAY_DB_PATH=str(self.base / "unused-review.sqlite3"))
        run = subprocess.run([sys.executable, "-I", "-B", "-S", str(CLI), *map(str, args)],
                             cwd=self.base, env=env, capture_output=True, timeout=30)
        self.assertEqual(self.tree(), before)
        self.assertNotIn(HIDDEN.encode(), run.stdout + run.stderr)
        self.assertNotIn(os.fsencode(self.base), run.stdout + run.stderr)
        self.assertNotIn(b"Traceback", run.stdout + run.stderr)
        return run

    def success(self, *args):
        run = self.invoke(*args)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        return json.loads(run.stdout)

    def invalid(self, *args, usage=False):
        run = self.invoke(*args)
        self.assertEqual((run.returncode, run.stdout), (2 if usage else 1, b""))
        self.assertEqual(json.loads(run.stderr), {
            "status": "error", "error": "invalid_arguments" if usage else "invalid_or_unverified_original",
        })

    def test_exact_logical_row_and_only_five_cells_in_supplied_file(self):
        digest = sha256(self.raw).hexdigest()
        report = self.success("--original", self.original.name)
        self.assertEqual(report, self.success("--original", self.original, "--expected-sha256", digest))
        self.assertEqual((report["schema"], report["scope"], report["source"]["format"],
                          report["source"]["sha256"]),
                         ("dpwh-completion-chronology/v1", "supplied_file", "csv", digest))
        self.assertTrue(report["limitations"])
        self.assertTrue(report["reviewer_check"])
        c = report["coverage"]
        self.assertEqual([c[k] for k in ("source_rows", "unbound_rows", "bound_ids", "ambiguous_ids",
                                         "unassessed_ids", "assessed_ids", "no_reversal_ids", "lead_ids")],
                         [10, 1, 8, 1, 4, 3, 2, 1])
        lead, = report["leads"]
        # Header is logical row 1; a previous multiline record is logical row 2.
        self.assertEqual((lead["dpwh_contract_id"], lead["source_csv_row"], lead["source_sha256"]),
                         ("SYN-001", 3, digest))
        with self.original.open(encoding="utf-8", newline="") as stream:
            cited = list(csv.DictReader(stream))[lead["source_csv_row"] - 2]
        self.assertEqual(lead["raw_cells"], {k: cited[k] for k in COLS[:5]})
        limits = " ".join(report["limitations"]).lower()
        for phrase in ("supplied file", "authenticity", "release", "geographic", "payment", "wrongdoing"):
            self.assertIn(phrase, limits)
        self.assertIn("signed notice to proceed", report["reviewer_check"].lower())

    def test_gzip_identical_rows_do_not_share_original_digest(self):
        a = self.base / "first.csv.gz"
        b = self.base / "second.csv.gz"
        a.write_bytes(gzip.compress(self.raw, mtime=1))
        b.write_bytes(gzip.compress(self.raw, mtime=2))
        digests = [sha256(p.read_bytes()).hexdigest() for p in (self.original, a, b)]
        self.assertEqual(len(set(digests)), 3)
        reports = [self.success("--original", p, "--expected-sha256", d)
                   for p, d in zip((self.original, a, b), digests)]
        self.assertEqual([r["source"]["format"] for r in reports], ["csv", "gzip", "gzip"])
        self.assertEqual([r["source"]["sha256"] for r in reports], digests)
        self.assertEqual([r["leads"][0]["source_sha256"] for r in reports], digests)
        self.assertEqual([r["leads"][0]["raw_cells"] for r in reports], [reports[0]["leads"][0]["raw_cells"]] * 3)
        for p, wrong in ((self.original, digests[1]), (a, digests[0]), (a, digests[2])):
            with self.subTest(name=p.name, digest=wrong):
                self.invalid("--original", p, "--expected-sha256", wrong)

    def test_wrong_digest_or_incomplete_input_has_no_partial_rows(self):
        for supplied in ("", sha256(self.raw).hexdigest().upper(), "0" * 64, HIDDEN):
            with self.subTest(supplied=supplied):
                self.invalid("--original", self.original, "--expected-sha256", supplied)
        # Malformed tails after a valid lead must invalidate the whole result.
        tails = [self.raw + b'"unterminated', self.raw + b"extra,short\r\n", self.raw + b"\xff",
                 gzip.compress(self.raw, mtime=0)[:-5], gzip.compress(self.raw, mtime=0) + b"trailing"]
        for idx, raw in enumerate(tails):
            with self.subTest(ix=idx):
                path = self.base / f"bad-{idx}.csv"
                path.write_bytes(raw)
                self.invalid("--original", path)
        shadow = self.raw.replace(b"start_date,actual_end_date", b"start_date,start_date", 1)
        self.original.write_bytes(shadow)
        self.invalid("--original", self.original)

    def test_only_one_explicit_local_original_never_active_release_or_remote(self):
        for args in ((), ("--orig", self.original), ("--original", self.original, "--original", self.original),
                     ("--original", self.original, "--expected-sha256", "a" * 64, "--expected-sha256", "a" * 64),
                     ("--original", self.original, "--release", self.base), ("--original", self.original, HIDDEN)):
            with self.subTest(args=args):
                self.invalid(*args, usage=True)
        for value in ("", "-", "https://example.invalid/" + HIDDEN, "file:///not-a-source.csv",
                      "//example.invalid/share/synthetic.csv", r"\\example.invalid\share\synthetic.csv",
                      r"\\.\pipe\invalid", "original.csv:stream", self.base / HIDDEN, self.base):
            with self.subTest(value=value):
                self.invalid("--original", value)


if __name__ == "__main__":
    unittest.main()
