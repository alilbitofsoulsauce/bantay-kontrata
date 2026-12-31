"""Run the exact release-bound DPWH source-row verifier in isolated processes."""
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from dpwh_release_chronology_fixture import START, csv_bytes, project, seal, sha


CLI = Path(__file__).resolve().parents[1] / "tools" / "verify_dpwh_chronology_source_row.py"
FIELDS = ["dpwh_contract_id", "title", "status", "start_date", "actual_end_date"]
SCHEMA = "bantay-dpwh-chronology-source-locator/v1"
PRIVATE = "OFF_SCOPE_FICTIONAL_MARKER_DO_NOT_OUTPUT"
SELECTED = 'Selected literal &amp; "quotation",\r\n second line \u5de5\u7a0b  '
OTHER = 'Other selected literal but not the requested record'
INVALID = {"status": "error", "error": "invalid_or_incomplete_input"}
ARGUMENTS = {"status": "error", "error": "invalid_arguments"}


class VerifyDpwhChronologySourceRowCliTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="synthetic-dpwh-source-locator-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.outside = project("OUTSIDE", title=PRIVATE + "\r\nquoted")
        self.member = project("007", title=SELECTED)
        self.other = project("7", title=OTHER)
        self.clean = project("CLEAN", end=START)
        self.duplicate = project("DUPLICATE", title="Unresolved duplicate")
        self.incomplete = project("UNASSESSED", end="")
        self.raw = csv_bytes([self.outside, self.member, self.other, self.clean,
                              self.duplicate, self.duplicate, self.incomplete])
        self.original = self.root / "original source with spaces.csv"
        self.original.write_bytes(self.raw)
        self.rows = [self.incomplete, self.clean, self.other, self.duplicate, self.member]
        self.edition, self.release_id = self.install("edition", self.rows, self.original)
        self.release_root = self.edition.parents[1]
        self.locator = self.citation(self.edition, self.release_id, self.original)
        self.locator_file = self.save(self.locator)

    def install(self, name, rows, original, *, input_rows=7, **kwargs):
        return seal(self.root, name, rows, sha(original.read_bytes()), input_rows=input_rows, **kwargs)

    def citation(self, edition, release_id, original, *, key="007", ordinal=3, fmt="csv"):
        manifest = json.loads((edition / "manifest.json").read_bytes())
        self.assertEqual(sha((edition / "manifest.json").read_bytes()), release_id)
        return {
            "schema": SCHEMA, "dpwh_contract_id": key, "source_csv_row": ordinal,
            "source_sha256": sha(original.read_bytes()), "source_format": fmt,
            "source_release_id": release_id, "source_snapshot_id": manifest["snapshot_id"],
            "source_provenance_sha256": manifest["files"]["data/provenance.json"],
            "source_projection_sha256": manifest["files"]["data/tagum_dpwh.csv"],
            "fields": FIELDS,
        }

    def save(self, value, *, name="saved locator.json"):
        path = self.root / name
        path.write_bytes(json.dumps(value, ensure_ascii=True).encode("utf-8"))
        return path

    def args(self, *, locator=None, original=None, root=None):
        return ["--locator", self.locator_file if locator is None else locator,
                "--original", self.original if original is None else original,
                "--release-root", self.release_root if root is None else root]

    def tree(self):
        return {p.relative_to(self.root): (p.lstat().st_mtime_ns,
                p.read_bytes() if p.is_file() else None) for p in self.root.rglob("*")}

    def invoke(self, *args):
        before = self.tree()
        env = {k: v for k, v in os.environ.items() if not k.startswith("BANTAY_")}
        # These cannot redirect the explicit selection or initialize review state.
        env.update(BANTAY_RELEASE_ROOT=str(self.root / "unused-release"),
                   BANTAY_DB_PATH=str(self.root / "unused-review.sqlite3"))
        run = subprocess.run([sys.executable, "-I", "-B", "-S", str(CLI), *map(str, args)],
                             cwd=self.root, env=env, capture_output=True, timeout=45)
        self.assertEqual(self.tree(), before)
        for hidden in (PRIVATE.encode(), os.fsencode(self.root), b"Traceback", b"unused-review"):
            self.assertNotIn(hidden, run.stdout + run.stderr)
        return run

    def match(self, expected_locator, row, **args):
        run = self.invoke(*self.args(**args))
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        self.assertEqual(json.loads(run.stdout), {
            "schema_version": 1, "status": "matched", "locator": expected_locator,
            "cells": {key: row[key] for key in FIELDS},
        })
        return run.stdout

    def refuse(self, *args, status=None, usage=False):
        run = self.invoke(*args)
        for marker in (b"Selected literal", OTHER.encode(), b"Unresolved duplicate",
                       b"raw_cells", b'"locator"', b'"cells"', b'"leads"', b'"coverage"'):
            self.assertNotIn(marker, run.stdout + run.stderr)
        if status is None:
            self.assertEqual((run.returncode, run.stdout, json.loads(run.stderr)),
                             (2 if usage else 1, b"", ARGUMENTS if usage else INVALID))
        else:
            self.assertEqual((run.returncode, run.stderr, json.loads(run.stdout)),
                             (1, b"", {"schema_version": 1, "status": status}))

    def test_exact_literal_row_with_leading_zero_and_no_other_lead_or_active_release(self):
        _, other_release = self.install("other release", [self.other], self.original)
        self.assertNotEqual(other_release, self.release_id)
        (self.release_root / "active.json").write_text(
            json.dumps({"release_id": other_release}), encoding="utf-8")
        first = self.match(self.locator, self.member)
        self.assertNotIn(OTHER.encode(), first)
        # Relative originals/locator/root also work; nothing is discovered implicitly.
        self.assertEqual(first, self.match(self.locator, self.member,
                         locator=self.locator_file.name, original=self.original.name,
                         root=self.release_root.name))
        raw_locator = self.locator_file.read_bytes()
        self.locator_file.write_bytes(b"\xef\xbb\xbf" + raw_locator
                                      + b" " * (16*1024-len(raw_locator)-3))
        self.assertEqual(first, self.match(self.locator, self.member))
        self.locator_file.write_bytes(self.locator_file.read_bytes() + b" ")
        self.refuse(*self.args())
        sibling = self.citation(self.edition, self.release_id, self.original, key="7", ordinal=4)
        self.save(sibling)
        second = self.match(sibling, self.other)
        self.assertNotIn(b"Selected literal", second)
        self.assertNotEqual(first, second)

    def test_every_release_identity_and_original_row_must_match(self):
        replacement = "0" * 64
        for field, value, status in (
            ("source_snapshot_id", replacement, "mismatch"),
            ("source_provenance_sha256", replacement, "mismatch"),
            ("source_projection_sha256", replacement, "mismatch"),
            ("source_release_id", replacement, "unavailable"),
            ("source_sha256", replacement, "unavailable"),
            ("source_format", "gzip", "mismatch"),
            ("dpwh_contract_id", "7", "mismatch"),
            ("dpwh_contract_id", "OUTSIDE", "mismatch"),
            ("source_csv_row", 4, "mismatch"),
            ("source_csv_row", 1000001, "mismatch"),
        ):
            with self.subTest(field=field, value=value):
                self.save(dict(self.locator, **{field: value}))
                self.refuse(*self.args(), status=status)
        for key, ordinal in (("OUTSIDE", 2), ("CLEAN", 5), ("DUPLICATE", 6),
                             ("DUPLICATE", 7), ("UNASSESSED", 8)):
            with self.subTest(key=key, ordinal=ordinal):
                self.save(dict(self.locator, dpwh_contract_id=key, source_csv_row=ordinal))
                self.refuse(*self.args(), status="mismatch")
        # An independently valid release with the same raw bytes can have a different projection.
        edition, rid = self.install("disagrees", [
            dict(self.member, title="Not the same projection"), self.other], self.original)
        self.save(self.citation(edition, rid, self.original))
        self.refuse(*self.args(), status="mismatch")

    def test_exact_gzip_container_required_and_damage_never_falls_back_to_supplied_file(self):
        original = self.root / "original.csv.gz"
        zipped = gzip.compress(self.raw, mtime=1)
        original.write_bytes(zipped)
        edition, rid = self.install("gzip edition", self.rows, original)
        locator = self.citation(edition, rid, original, fmt="gzip")
        self.save(locator)
        self.match(locator, self.member, original=original)
        self.refuse(*self.args(), status="unavailable")
        # Same decoded CSV, different container bytes.
        original.write_bytes(gzip.compress(self.raw, mtime=2))
        self.assertNotEqual(original.read_bytes(), zipped)
        self.refuse(*self.args(original=original), status="unavailable")
        original.write_bytes(zipped)
        provenance = edition / "data" / "provenance.json"
        provenance.write_bytes(provenance.read_bytes() + b" ")
        self.refuse(*self.args(original=original), status="unavailable")
        self.match(self.locator, self.member, locator=self.save(self.locator))
        self.refuse(*self.args(original=self.root / "not supplied.csv"), status="unavailable")
        self.refuse(*self.args(root=self.root / "not supplied release"), status="unavailable")

    def test_schema_is_exact_duplicates_and_raw_or_unrelated_fields_refused(self):
        for key, value in (
            ("schema", "other"), ("dpwh_contract_id", 7), ("dpwh_contract_id", " 007"),
            ("dpwh_contract_id", "unknown"), ("source_csv_row", True),
            ("source_csv_row", "3"), ("source_csv_row", 1),
            ("source_csv_row", 3.0), ("source_csv_row", 1000002),
            ("source_sha256", self.locator["source_sha256"].upper()),
            ("source_format", "zip"), ("source_release_id", "../" + PRIVATE),
            ("source_snapshot_id", "d" * 64 + "\n"),
            ("fields", list(reversed(FIELDS))), ("fields", FIELDS + ["target_end_date"]),
            ("fields", ",".join(FIELDS)), ("extra", PRIVATE), ("raw_cells", self.member),
        ):
            with self.subTest(key=key, value=value):
                self.save(dict(self.locator, **{key: value}))
                self.refuse(*self.args())
        for key in self.locator:
            with self.subTest(missing=key):
                self.save({k:v for k,v in self.locator.items() if k != key})
                self.refuse(*self.args())
        raw = json.dumps(self.locator).encode("utf-8")
        duplicate = raw[:-1] + b', "source_csv_row":3}'
        malformed = [
            duplicate, b"", b"[]", b"null",
            raw.replace(b'"source_csv_row": 3', b'"source_csv_row": NaN'),
            raw.replace(b'"source_csv_row": 3', b'"source_csv_row": Infinity'),
            raw + b"unexpected", b'{"schema":"\xff"}',
            raw + b" " * (16*1024+1-len(raw)),
        ]
        for index, contents in enumerate(malformed):
            with self.subTest(malformed=index):
                self.locator_file.write_bytes(contents)
                self.refuse(*self.args())

    def test_cli_refuses_unexpected_nested_result_contract_before_serialization(self):
        # Fault-inject an engine reply, not a public fixture or actual source.
        # Check the CLI's independent shape guard through real process streams.
        good = {"schema_version": 1, "status": "matched", "locator": self.locator,
                "cells": {key: self.member[key] for key in FIELDS}}
        script = """
import json, runpy, sys, types
reply = json.loads(sys.stdin.read())
fake = types.ModuleType("dpwh_chronology_source_verifier")
fake.verify_dpwh_source_row = lambda *a, **kw: reply
sys.modules[fake.__name__] = fake
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
        for field in ("cells", "locator"):
            with self.subTest(field=field):
                bad = dict(good, **{field: dict(good[field], unrelated=PRIVATE)})
                run = subprocess.run(
                    [sys.executable, "-I", "-B", "-S", "-c", script, str(CLI),
                     *map(str, self.args())], cwd=self.root, input=json.dumps(bad).encode("utf-8"),
                    capture_output=True, timeout=30)
                self.assertEqual((run.returncode, run.stdout, json.loads(run.stderr)),
                                 (1, b"", INVALID))
                self.assertNotIn(PRIVATE.encode(), run.stdout + run.stderr)

    def test_explicit_single_paths_and_unsafe_arguments_no_private_echo(self):
        for args in (
            (), tuple(self.args()[2:]), tuple(self.args()[:-2]),
            (*self.args(), "--locator", self.locator_file),
            (*self.args(), "--original", self.original),
            (*self.args(), "--release-root", self.release_root),
            ("--loc", self.locator_file, *self.args()[2:]),
            (*self.args()[:-2], "--release-ro", self.release_root),
            (*self.args(), "--use-active", PRIVATE),
            (*self.args(), "--release-id", PRIVATE), (*self.args(), PRIVATE),
        ):
            with self.subTest(arguments=args):
                self.refuse(*args, usage=True)
        for value in ("", "-", "https://example.invalid/" + PRIVATE,
                      "//example.invalid/share/" + PRIVATE, r"\\example.invalid\share\private",
                      "file:///private", "%s:private" % self.original.name, "\u0007"):
            for role in ("locator", "original", "root"):
                with self.subTest(path=value, role=role):
                    self.refuse(*self.args(**{role: value}))
        for value in (self.release_root, self.root / "absent-locator.json"):
            with self.subTest(locator=value):
                self.refuse(*self.args(locator=value))


if __name__ == "__main__":
    unittest.main()
