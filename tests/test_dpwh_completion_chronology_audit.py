"""Synthetic original-file checks; no dashboard, fitted model, live records, or network."""

import csv
import gzip
import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import dpwh_completion_chronology_audit as chronology


FIELDS = (
    "dpwh_contract_id", "title", "status", "start_date", "target_end_date",
    "actual_end_date", "variance_days_feat", "component",
)
START, BEFORE, AFTER = "2024-03-01", "2024-02-29", "2024-03-02"


def project(key, *, title="Fictional culvert", status="Completed",
            start=START, end=BEFORE, target=AFTER, component="1"):
    # An earlier target and a negative model feature must never substitute for actual end.
    return [key, title, status, start, target, end, "-888", component]


def csv_bytes(rows, *, fields=FIELDS, newline="\r\n"):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator=newline)
    writer.writerow(fields)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


class OriginalCompletionChronologyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.originals = {}

    def supplied(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        self.originals[path] = data
        return path

    def tearDown(self):
        # Rejection, hashing, and gzip decoding must not rewrite inputs or create sidecars.
        self.assertEqual(set(self.root.iterdir()), set(self.originals))
        for path, expected in self.originals.items():
            self.assertEqual(path.read_bytes(), expected, path.name)

    def test_source_dates_not_target_model_or_status_guess(self):
        rows = [
            project("S-01"), project("S-02", end=START), project("S-03", end=AFTER),
            project("S-04", end="", target=BEFORE), project("S-05", start=""),
            project("S-06", status="Ongoing"), project("S-07", status=""),
            project("S-08", status="completed"), project("S-09", end="2023-02-29"),
            project("S-10", end="2024-02-29T00:00:00"), project("S-11", end="2024-02-29 "),
            project("S-12", end="\uff12\uff10\uff12\uff14-02-29"),
            project("S-13", start="2024-02-30"), project("S-14", title=""),
            project("S-15", start="0000-03-01"), project("S-16", end="29/02/2024"),
        ]
        raw = csv_bytes(rows)
        report = chronology.audit_dpwh_completion_chronology(self.supplied("input.csv", raw))
        self.assertEqual(report["scope"], "supplied_file")
        self.assertEqual(report["source"]["sha256"], sha(raw))
        self.assertEqual(report["source"]["format"], "csv")
        self.assertEqual([lead["dpwh_contract_id"] for lead in report["leads"]], ["S-01"])
        coverage = report["coverage"]
        for key, expected in {
            "source_rows": 16, "bound_ids": 16, "assessed_ids": 3, "lead_ids": 1,
            "no_reversal_ids": 2, "unassessed_ids": 13, "ambiguous_ids": 0, "unbound_rows": 0,
        }.items():
            self.assertEqual(coverage[key], expected, key)

    def test_exact_cells_logical_rows_and_container_digest(self):
        preface = 'Other "component", east\r\nand west'
        title = 'Tulay ng Niyog, "Habag" \u2014 \u5de5\u7a0b'
        rows = [project("A-100", title=preface, end=START), project("0007-A", title=title)]
        raw = csv_bytes(rows)
        for name, source, fmt in (
            ("work.csv", raw, "csv"), ("work.csv.gz", gzip.compress(raw, mtime=0), "gzip"),
            ("repacked.csv.gz", gzip.compress(raw, mtime=17), "gzip"),
            ("lf.csv", csv_bytes(rows, newline="\n"), "csv"),
        ):
            with self.subTest(name=name):
                report = chronology.audit_dpwh_completion_chronology(
                    self.supplied(name, source), expected_sha256=sha(source)
                )
                self.assertEqual(report["scope"], "supplied_file")
                self.assertEqual(report["source"]["format"], fmt)
                self.assertEqual(report["source"]["sha256"], sha(source))
                self.assertEqual(len(report["leads"]), 1)
                lead = report["leads"][0]
                self.assertEqual((lead["dpwh_contract_id"], lead["source_csv_row"]), ("0007-A", 3))
                self.assertEqual(lead["source_sha256"], sha(source))
                self.assertEqual(lead["raw_cells"], {
                    "dpwh_contract_id": "0007-A", "title": title, "status": "Completed",
                    "start_date": START, "actual_end_date": BEFORE,
                })
        self.assertEqual(len({sha(data) for data in self.originals.values()}), 4)
        # Target end and model features are neither evidence nor eligibility requirements.
        minimal = csv_bytes([["T-1", title, "Completed", START, BEFORE]],
                            fields=("dpwh_contract_id", "title", "status", "start_date", "actual_end_date"))
        minimal_report = chronology.audit_dpwh_completion_chronology(self.supplied("five.csv", minimal))
        self.assertEqual([x["dpwh_contract_id"] for x in minimal_report["leads"]], ["T-1"])

    def test_duplicates_and_components_withheld_before_eligibility(self):
        rows = [
            project("IDEM"), project("IDEM"), project("PAIR", start=""), project("PAIR", end=""),
            project("DIFF", component="1"), project("DIFF", title="Another component",
                                                     status="Ongoing", component="2"),
            project("OUT", title="A different location"), project("UNIQUE"),
            project(""), project(" PAD"), project("I\u200bD"), project("I\ufffdD"),
        ]
        source = self.supplied("national.csv", csv_bytes(rows))
        selected = frozenset(["IDEM", "PAIR", "DIFF", "ABSENT", "UNIQUE"])
        report = chronology.audit_dpwh_completion_chronology(source, contract_ids=selected)
        self.assertEqual(report["scope"], "supplied_file_selected_ids")
        self.assertEqual([x["dpwh_contract_id"] for x in report["leads"]], ["UNIQUE"])
        for key, expected in {
            "source_rows": 12, "bound_ids": 5, "out_of_scope_ids": 1, "ambiguous_ids": 3,
            "unassessed_ids": 0, "assessed_ids": 1, "lead_ids": 1, "no_reversal_ids": 0,
            "requested_ids_not_present": 1, "unbound_rows": 4, "duplicate_rows": 3,
        }.items():
            self.assertEqual(report["coverage"][key], expected, key)
        c = report["coverage"]
        self.assertEqual(c["source_rows"], c["unbound_rows"] + c["bound_ids"] + c["duplicate_rows"])

    def test_no_cross_file_or_within_file_partial_merge(self):
        halves = [project("C-12", end="", target=BEFORE), project("C-12", start="")]
        for pos, half in enumerate(halves):
            path = self.supplied(f"edition-{pos}.csv", csv_bytes([half]))
            report = chronology.audit_dpwh_completion_chronology(path)
            self.assertEqual(report["coverage"]["unassessed_ids"], 1)
            self.assertEqual(report["coverage"]["assessed_ids"], 0)
            self.assertEqual(report["leads"], [])
        for pos, order in enumerate((halves, list(reversed(halves)))):
            path = self.supplied(f"both-{pos}.csv", csv_bytes(order))
            report = chronology.audit_dpwh_completion_chronology(path)
            self.assertEqual(report["coverage"]["ambiguous_ids"], 1)
            self.assertEqual(report["coverage"]["assessed_ids"], 0)
            self.assertEqual(report["leads"], [])

    def test_bad_late_row_or_ambiguous_headings_reject_entire_input(self):
        row = project("VALID")
        good = csv_bytes([row])
        invalid = {
            "ragged-short": csv_bytes([row, row[:-1]]),
            "ragged-long": csv_bytes([row, row + ["extra"]]),
            "broken-quoted-record": good + b'"unterminated\r\n',
            "not-utf8": good + b"\xff\r\n",
            "missing-actual": csv_bytes([row[:-1]], fields=FIELDS[:5] + FIELDS[6:]),
            "duplicate-actual": csv_bytes([row + [BEFORE]], fields=FIELDS + ("actual_end_date",)),
            "case-shadow": csv_bytes([row + [BEFORE]], fields=FIELDS + ("Actual_End_Date",)),
            "space-shadow": csv_bytes([row + [BEFORE]], fields=FIELDS + ("actual_end_date ",)),
            "unicode-shadow": csv_bytes([row + [BEFORE]], fields=FIELDS + ("\u0430ctual_end_date",)),
        }
        for name, data in invalid.items():
            with self.subTest(name=name):
                path = self.supplied(name + ".csv", data)
                with self.assertRaises(ValueError):
                    chronology.audit_dpwh_completion_chronology(path)

    def test_gzip_integrity_byte_limits_and_expected_digest(self):
        raw = csv_bytes([project("SYN")])
        compressed = gzip.compress(raw, mtime=0)
        path = self.supplied("input.csv.gz", compressed)
        for digest in (sha(raw), "not-a-digest", sha(gzip.compress(raw, mtime=99))):
            with self.subTest(digest=digest):
                with self.assertRaises(ValueError):
                    chronology.audit_dpwh_completion_chronology(path, expected_sha256=digest)
        for suffix, data in (("truncated", compressed[:-3]), ("two-members", compressed * 2),
                             ("extra-bytes", compressed + b"junk")):
            with self.subTest(suffix=suffix):
                damaged = self.supplied(suffix + ".csv.gz", data)
                with self.assertRaises(ValueError):
                    chronology.audit_dpwh_completion_chronology(damaged)
        for key, cap in (("MAX_SOURCE_BYTES", len(compressed) - 1),
                         ("MAX_DECODED_BYTES", len(raw) - 1)):
            with self.subTest(limit=key), mock.patch.object(chronology, key, cap):
                with self.assertRaises(ValueError):
                    chronology.audit_dpwh_completion_chronology(path)

    def test_explicit_selection_preserves_exact_ids_and_does_not_claim_a_release(self):
        source = self.supplied("subset.csv", csv_bytes([project("007"), project("7")]))
        report = chronology.audit_dpwh_completion_chronology(
            source, expected_sha256=sha(self.originals[source]), contract_ids=frozenset(["007"])
        )
        self.assertEqual(report["scope"], "supplied_file_selected_ids")
        self.assertEqual(report["coverage"]["out_of_scope_ids"], 1)
        self.assertEqual([lead["dpwh_contract_id"] for lead in report["leads"]], ["007"])
        self.assertNotIn("release_id", report["source"])


if __name__ == "__main__":
    unittest.main()
