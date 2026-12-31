"""Actual operator-command tests for exact Award NTP/end source-row replay."""
import json
from pathlib import Path
from shutil import copytree
import subprocess
import sys
import unittest

from test_award_ntp_contract_end_locator_verifier import (
    ALIAS, AUDIT, CASE, FIELDS, LATER, NTP_FIELDS, OLD, PRIVATE, PUBLICATION_FIELDS,
    archive_path, fixture, literal_cells, locator, manifest_path, rows, save_rows,
)
from test_source_row_verifier import fingerprints


TOOLS = Path(__file__).resolve().parents[1] / "tools"
SINGLE, BATCH = TOOLS / "verify_source_row.py", TOOLS / "verify_source_rows.py"
ERROR = {"status": "error", "error": "invalid_or_incomplete_input"}
ARG_ERROR = {"status": "error", "error": "invalid_arguments"}


class AwardNtpContractEndLocatorCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.x = fixture(cls)

    def invoke(self, command, *args):
        before = fingerprints(self.x.root)
        observed = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(command), *map(str, args)],
                                  cwd=self.x.root, capture_output=True, encoding="utf-8", timeout=90)
        self.assertEqual(fingerprints(self.x.root), before)
        for forbidden in (str(self.x.root), PRIVATE, "OTHER BUYER", "Fictional Supplier", "Traceback"):
            self.assertNotIn(forbidden, observed.stdout + observed.stderr)
        return observed

    def document(self, name, doc):
        if isinstance(doc, (Path, str)):
            return doc
        path = self.x.root / name
        path.write_bytes(json.dumps(doc).encode("ascii") if isinstance(doc, dict) else doc)
        return path

    def single(self, stage, source, loc, status, cells=None):
        path = self.document("single-locator.json", loc)
        run = self.invoke(SINGLE, "--stage-dir", stage, "--source-file", source, "--locator-file", path)
        self.assertEqual(run.returncode, int(status != "matched"), run.stderr)
        if status == "error":
            self.assertEqual(run.stdout, "")
            self.assertEqual(json.loads(run.stderr), ERROR)
        else:
            self.assertEqual(run.stderr, "")
            result = json.loads(run.stdout)
            self.assertEqual(result, {"schema_version": 1, "status": status,
                                      **({"cells": cells} if cells is not None else {})})
            if cells is not None:
                self.assertEqual(list(result["cells"]), list(cells))
        return run

    def batch(self, stage, pairs):
        params, expected = [], []
        for i, (loc, source, status, echo, cells) in enumerate(pairs, 1):
            params += ["--pair", self.document("pair-%d.json" % i, loc), source]
            expected.append({"index": i, "status": status, **({"locator": echo} if echo is not None else {}),
                             **({"cells": cells} if cells is not None else {})})
        run = self.invoke(BATCH, "--stage-dir", stage, *params)
        self.assertEqual((run.returncode, run.stderr),
                         (int(any(e["status"] != "matched" for e in expected)), ""))
        actual = json.loads(run.stdout)
        self.assertEqual(actual, {"schema_version": 1, "results": expected})
        for row in actual["results"]:
            if row["status"] == "matched":
                self.assertEqual(list(row["cells"]), row["locator"]["fields"])
            else:
                self.assertNotIn("cells", row)
        return run

    def test_single_replays_literal_five_cells_and_alias_only_not_wrong_original(self):
        x = self.x
        doc = {**locator(x.a), "dashboard_snapshot_id": "ab"*32}
        renamed = x.root / "renamed-source.csv"
        renamed.write_bytes(x.a.read_bytes())
        self.single(x.aliased, renamed, doc, "matched", literal_cells(x.a, 2))
        alias = locator(x.a, 3, ALIAS)
        self.single(x.aliased, x.a, alias, "matched", literal_cells(x.a, 3))
        self.single(x.first, x.a, alias, "mismatch")
        self.single(x.base, x.a, doc, "unavailable")
        self.single(x.aliased, x.root / "no-source-here.csv", doc, "unavailable")
        renamed.write_bytes(x.a.read_bytes().replace(PRIVATE.encode(), PRIVATE.lower().encode()))
        self.assertEqual(renamed.stat().st_size, x.a.stat().st_size)
        self.single(x.aliased, renamed, doc, "mismatch")

    def test_mixed_batch_order_prior_ntp_and_publication_single_byte_parity(self):
        x = self.x
        old = locator(x.a, 6, case="philgeps:award:602", audit="award_ntp_chronology_audit", fields=NTP_FIELDS)
        pub = locator(x.a, 6, case="philgeps:award:602", audit="award_publication_chronology_audit",
                      fields=PUBLICATION_FIELDS)
        # Existing actual legacy single route and matching mixed batch must
        # expose their own three ordered fields, never the new five.
        run = self.single(x.aliased, x.a, old, "matched", literal_cells(x.a, 6, NTP_FIELDS))
        legacy_bytes = json.dumps({"schema_version": 1, "status": "matched",
                                   "cells": literal_cells(x.a, 6, NTP_FIELDS)},
                                  allow_nan=False, ensure_ascii=True, indent=2) + "\n"
        self.assertEqual(run.stdout, legacy_bytes)
        positives = ((old, x.a, literal_cells(x.a, 6, NTP_FIELDS)),
                     (locator(x.a, 3, ALIAS), x.a, literal_cells(x.a, 3)),
                     (pub, x.a, literal_cells(x.a, 6, PUBLICATION_FIELDS)),
                     (locator(x.b, 1, LATER), x.b, literal_cells(x.b, 1)),
                     (locator(x.a), x.a, literal_cells(x.a, 2)))
        self.batch(x.aliased, [(d, f, "matched", d, c) for d, f, c in positives])
        # No role/case substitution even for an actual row in a valid digest.
        miss = [(locator(x.a, row), x.a) for row in (1, 4, 5, 6, 7)] + [
            (locator(x.b, 1, LATER), x.a), (locator(x.a, release=LATER), x.a)]
        self.batch(x.aliased, [(d, f, "mismatch", d, None) for d, f in miss] +
                   [(old, x.a, "matched", old, literal_cells(x.a, 6, NTP_FIELDS))])

    def test_same_original_mutated_sibling_and_invalid_stage_cli_no_source_leakage(self):
        x = self.x
        stage = copytree(x.aliased, x.root / "falsified-stage")
        changed = rows(stage)
        for event in changed:
            if event["source_sha256"] == locator(x.a)["source_sha256"] and event["source_record_number"] == "4":
                event["values"]["award_title"] = PRIVATE + " changed non-cited companion"
        save_rows(stage, changed)
        doc, other = locator(x.a), locator(x.b, 1, LATER)
        self.single(stage, x.a, doc, "mismatch")
        self.batch(stage, [(doc, x.a, "mismatch", doc, None),
                           (other, x.b, "matched", other, literal_cells(x.b, 1))])
        # Versioned archive invalidity or missing file is a sanitized input
        # problem, not assessed zero. Do not emit the malicious JSON field.
        with archive_path(stage).open("ab") as out:
            out.write(('{"private":"' + PRIVATE + '","private":0}\n').encode("ascii"))
        self.single(stage, x.a, doc, "error")
        self.batch(stage, [(doc, x.a, "error", doc, None)])
        archive_path(stage).unlink()
        self.single(stage, x.a, doc, "error")
        # Restore only synthetic scratch, then corrupt manifest key uniqueness.
        save_rows(stage, changed)
        raw = manifest_path(stage).read_bytes()
        manifest_path(stage).write_bytes(b'{"files":"' + PRIVATE.encode() + b'",' + raw.lstrip()[1:])
        self.batch(stage, [(doc, x.a, "error", doc, None)])

    def test_exact_16kib_boundary_bom_duplicate_keys_nonfinite_and_malformed_metadata(self):
        x = self.x
        doc = locator(x.a)
        raw = json.dumps(doc).encode("ascii")
        payload = b"\xef\xbb\xbf" + raw
        paths = []
        for size in (16383, 16384, 16385):
            path = x.root / ("locator-%d.json" % size)
            path.write_bytes(payload.ljust(size, b" "))
            self.assertEqual(path.stat().st_size, size)
            paths.append(path)
        invalid = [paths[-1], rb'{"\u0073ource_record_number":"' + PRIVATE.encode() + b'",'+raw[1:],
                   b"\xef\xbb\xbf\xef\xbb\xbf" + raw, b"\xff" + raw,
                   b'{"schema_version":NaN}', b'{"schema_version":1e999}', b"[]",
                   {**doc, "raw_award_reference": PRIVATE}, {**doc, "fields": list(FIELDS)[::-1]},
                   {**doc, "source_record_number": 2}, {**doc, "schema_version": True},
                   {**doc, "candidate_case_id": "philgeps:tender:601"},
                   {**doc, "case_id": "philgeps:tender:601", "selection_key": "philgeps:tender:601"}]
        matches = [(paths[0], x.a, "matched", doc, literal_cells(x.a, 2)),
                   (paths[1], x.a, "matched", doc, literal_cells(x.a, 2))]
        self.batch(x.first, [(d, x.a, "error", None, None) for d in invalid] + matches)
        self.single(x.first, x.a, paths[1], "matched", literal_cells(x.a, 2))
        self.single(x.first, x.a, paths[-1], "error")
        self.single(x.first, x.a, invalid[1], "error")

    def test_cli_arguments_and_local_path_refusals_are_generic(self):
        x = self.x
        doc = locator(x.a)
        path = self.document("actual-locator.json", doc)
        args = ["--stage-dir", x.first, "--source-file", x.a, "--locator-file", path]
        for tool, malformed in ((SINGLE, [*args, "--source-file", x.a]),
                                (SINGLE, ["--stage", x.first, *args[2:]]),
                                (BATCH, ["--stage-dir", x.first]),
                                (BATCH, ["--stage-dir", x.first, *["--pair", path, x.a]*17])):
            run = self.invoke(tool, *malformed)
            self.assertEqual((run.returncode, run.stdout, json.loads(run.stderr)), (2, "", ARG_ERROR))
        self.single(x.first, x.a, str(x.root / ".." / x.root.name / path.name), "error")
        self.single("https://invalid.example/" + PRIVATE, x.a, doc, "error")
        self.batch(x.first, [(doc, "https://invalid.example/" + PRIVATE, "error", doc, None),
                             (doc, str(x.root / ".." / x.root.name / x.a.name), "error", doc, None),
                             (doc, x.root, "error", doc, None),
                             (str(x.root / ".." / x.root.name / path.name), x.a, "error", None, None),
                             (path, x.a, "matched", doc, literal_cells(x.a, 2))])
        # Test actual final-node symlinks whenever available; never follow a
        # substitute to the exact bytes even though its target is in scratch.
        linked_source, linked_doc = x.root / "source-link.csv", x.root / "locator-link.json"
        try:
            linked_source.symlink_to(x.a)
            linked_doc.symlink_to(path)
        except (OSError, NotImplementedError):
            return
        self.batch(x.first, [(doc, linked_source, "error", doc, None),
                             (linked_doc, x.a, "error", None, None)])
        self.single(x.first, linked_source, doc, "error")


if __name__ == "__main__":
    unittest.main()
