"""Replay selected DPWH chronology rows through a real sealed synthetic edition."""
import copy
import gzip
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import dpwh_chronology_source_verifier as verifier
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology
from dpwh_release_chronology_fixture import (
    BEFORE, START, PROJECTION_FIELDS, csv_bytes, project, provenance_for, seal, sha,
)
from release_bundle import DASHBOARD_PATH, MANIFEST_NAME, MODEL_INPUT_NAME, verify_release


FIELDS = ["dpwh_contract_id", "title", "status", "start_date", "actual_end_date"]
SCHEMA = "bantay-dpwh-chronology-source-locator/v1"
PRIVATE = "UNRELATED_SYNTHETIC_SECRET_TOKEN"
LIMIT = 16 * 1024


class DPWHChronologySourceVerifierTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="dpwh-locator-fixture-")
        self.addCleanup(tmp.cleanup)
        self.scratch = Path(tmp.name)
        self.other = project("OUTSIDE", title=PRIVATE + ', "quoted"\r\nrecord')
        self.first = project("007", title='Tagum City "literal", \r\n &amp; \u5de5\u7a0b')
        self.second = project("A-LEAD9", title="Tagum City OTHER_SYNTHETIC_LEAD")
        self.same_number = project("7", title=PRIVATE + "-same-numeric-value")
        self.equal = project("EQUAL", end=START)
        self.incomplete = project("INCOMPLETE", end="", target=BEFORE)
        self.duplicate = project("DUPLICATE")
        self.tuple_conflict = project("CONFLICT", title="Synthetic old tuple")
        self.first["source_url"] = PRIVATE + "-field-not-requested"
        self.raw = [
            self.other, self.first, self.second, self.same_number, self.equal, self.incomplete,
            self.duplicate, dict(self.duplicate, status="Ongoing"), self.tuple_conflict,
        ]
        self.curated = [
            self.equal, self.second, self.duplicate, self.incomplete, self.first,
            dict(self.tuple_conflict, type_of_work="Different synthetic work scope"),
            project("ABSENT"),
        ]
        self.original = self.scratch / "original source.csv"
        self.original.write_bytes(csv_bytes(self.raw))
        self.edition, self.rid = self.make_seal("selected", self.curated, self.original)
        self.release_root = self.edition.parents[1]
        self.locator_file = self.scratch / "locator.json"

    def make_seal(self, name, rows, original, **kwargs):
        edition, rid = seal(self.scratch, name, rows, sha(original.read_bytes()),
                            input_rows=len(self.raw), **kwargs)
        self.assertEqual(sha((edition / "manifest.json").read_bytes()), rid)
        verify_release(edition, rid)
        return edition, rid

    def tree(self):
        return {
            p.relative_to(self.scratch): (
                p.lstat().st_mtime_ns,
                os.readlink(p) if p.is_symlink() else
                p.read_bytes() if p.is_file() else None
            ) for p in self.scratch.rglob("*")
        }

    def loc(self, row=None, ordinal=3, *, original=None, edition=None, rid=None, fmt="csv"):
        row = self.first if row is None else row
        original = self.original if original is None else original
        edition = self.edition if edition is None else edition
        rid = self.rid if rid is None else rid
        manifest = verify_release(edition, rid)
        return {
            "schema": SCHEMA, "dpwh_contract_id": row["dpwh_contract_id"],
            "source_csv_row": ordinal, "source_sha256": sha(original.read_bytes()),
            "source_format": fmt, "source_release_id": rid,
            "source_snapshot_id": manifest["snapshot_id"],
            "source_provenance_sha256": sha((edition / "data/provenance.json").read_bytes()),
            "source_projection_sha256": sha((edition / "data/tagum_dpwh.csv").read_bytes()),
            "fields": FIELDS[:],
        }

    def payload(self, locator):
        self.locator_file.write_bytes(json.dumps(locator, ensure_ascii=False).encode("utf-8"))

    def invoke(self, *, original=None, root=None, locator_file=None):
        before = self.tree()
        try:
            return verifier.verify_dpwh_source_row(
                self.original if original is None else original,
                release_root=self.release_root if root is None else root,
                locator_file=self.locator_file if locator_file is None else locator_file,
            )
        finally:
            self.assertEqual(self.tree(), before)

    def verify(self, locator, **kwargs):
        prior = copy.deepcopy(locator)
        self.payload(locator)
        actual = self.invoke(**kwargs)
        self.assertEqual(locator, prior)
        return actual

    def match(self, locator, row, **kwargs):
        result = self.verify(locator, **kwargs)
        self.assertEqual(result, {
            "schema_version": 1, "status": "matched", "locator": locator,
            "cells": {f: row[f] for f in FIELDS},
        })
        self.assertNotIn(PRIVATE, json.dumps(result))
        return result

    def no_match(self, locator, status="mismatch", **kwargs):
        self.assertEqual(self.verify(locator, **kwargs), {"schema_version": 1, "status": status})

    def invalid(self, raw, **kwargs):
        self.locator_file.write_bytes(raw)
        with self.assertRaises(ValueError) as err:
            self.invoke(**kwargs)
        self.assertNotIn(PRIVATE, str(err.exception))
        self.assertNotIn(str(self.scratch), str(err.exception))

    def report(self, *, original=None, edition=None, rid=None):
        return audit_dpwh_release_completion_chronology(
            self.original if original is None else original,
            release_root=(self.edition if edition is None else edition).parents[1],
            release_id=self.rid if rid is None else rid,
        )

    def test_exact_original_logical_row_and_only_five_cells(self):
        before = self.report()
        self.assertEqual(
            [(lead["dpwh_contract_id"], lead["source_csv_row"]) for lead in before["leads"]],
            [("007", 3), ("A-LEAD9", 4)],
        )
        self.assertEqual(
            [before["coverage"][k] for k in (
                "lead_ids", "no_reversal_ids", "unassessed_ids", "ambiguous_ids",
                "projection_tuple_mismatch_ids", "requested_ids_not_present", "out_of_scope_ids",
            )],
            [2, 1, 1, 1, 1, 1, 2],
        )
        loc = self.loc()
        first = self.match(loc, self.first)
        self.assertNotIn(self.second["title"], json.dumps(first))
        self.assertEqual(first["cells"], before["leads"][0]["raw_cells"])
        self.assertEqual(first["cells"]["dpwh_contract_id"], "007")
        second = self.match(self.loc(self.second, 4), self.second)
        self.assertEqual(second["cells"], before["leads"][1]["raw_cells"])
        self.assertNotIn("007", second["cells"].values())
        renamed = self.scratch / "renamed without extension"
        renamed.write_bytes(self.original.read_bytes())
        self.assertEqual(self.match(loc, self.first, original=renamed), first)
        self.assertEqual(self.report(), before)

    def test_raw_container_encoding_digest_and_source_format(self):
        frozen = self.original.read_bytes()
        exact = self.scratch / "exact"
        exact.write_bytes(gzip.compress(frozen, mtime=9))
        edition, rid = self.make_seal("compressed", self.curated, exact)
        loc = self.loc(original=exact, edition=edition, rid=rid, fmt="gzip")
        result = self.match(loc, self.first, original=exact)
        self.assertEqual(result["cells"], self.report(original=exact, edition=edition, rid=rid)["leads"][0]["raw_cells"])
        self.no_match({**loc, "source_format": "csv"}, original=exact)
        different_gzip = self.scratch / "recompressed"
        different_gzip.write_bytes(gzip.compress(frozen, mtime=22))
        self.assertNotEqual(exact.read_bytes(), different_gzip.read_bytes())
        self.assertEqual(gzip.decompress(exact.read_bytes()), gzip.decompress(different_gzip.read_bytes()))
        for supplied in (different_gzip, self.original):
            with self.subTest(supplied=supplied.name):
                self.no_match(loc, "unavailable", original=supplied)
                self.no_match({**loc, "source_sha256": sha(supplied.read_bytes())}, "unavailable", original=supplied)

        modified = self.scratch / "same-length-other-row"
        changed = frozen.replace(b"UNRELATED_SYNTHETIC_SECRET_TOKEN", b"UNRELATED_SYNTHETIC_SECRET_XOKEN", 1)
        self.assertEqual(len(changed), len(frozen))
        self.assertNotEqual(sha(changed), sha(frozen))
        modified.write_bytes(changed)
        self.no_match(self.loc(), "unavailable", original=modified)
        self.no_match(self.loc(), "unavailable", original=self.scratch / "missing.csv")

    def test_forged_or_relocated_row_never_cites_other_lead_or_nonlead(self):
        loc = self.loc()
        for row, ordinal in (
            (self.other, 2), (self.same_number, 5), (self.equal, 6),
            (self.incomplete, 7), (self.duplicate, 8), (self.duplicate, 9),
            (self.tuple_conflict, 10), (project("ABSENT"), 11),
        ):
            with self.subTest(id=row["dpwh_contract_id"], ordinal=ordinal):
                self.no_match(self.loc(row, ordinal))
        for variant in (
            {**loc, "source_csv_row": 2},
            {**loc, "source_csv_row": 4},
            {**loc, "source_csv_row": 5},
            {**loc, "source_csv_row": 1000001},
            {**loc, "dpwh_contract_id": "7"},
            {**loc, "dpwh_contract_id": "A-LEAD9"},
            {**loc, "dpwh_contract_id": "a-lead9"},
        ):
            with self.subTest(variant=variant):
                self.no_match(variant)

    def test_explicit_release_identity_and_each_metadata_pin(self):
        expected = self.loc()
        second_edition, second_id = self.make_seal(
            "another-seal", list(reversed(self.curated)), self.original,
            dashboard_projects=[self.first, self.equal],
        )
        self.assertNotEqual(second_id, self.rid)
        other_loc = self.loc(edition=second_edition, rid=second_id)
        self.assertNotEqual(expected["source_projection_sha256"], other_loc["source_projection_sha256"])
        self.assertNotEqual(expected["source_snapshot_id"], other_loc["source_snapshot_id"])
        (self.release_root / "active.json").write_text(json.dumps({"release_id": second_id}), encoding="utf-8")
        self.match(expected, self.first)
        # Same raw national file and same exact cell tuple are insufficient:
        # every source edition digest in the original locator has to agree.
        self.no_match({**expected, "source_release_id": second_id})
        self.match(other_loc, self.first)
        for key in ("source_snapshot_id", "source_provenance_sha256", "source_projection_sha256"):
            with self.subTest(pin=key):
                wrong = "f" * 64
                if wrong == expected[key]:
                    wrong = "e" * 64
                self.no_match({**expected, key: wrong})
        for key in ("source_sha256", "source_release_id"):
            with self.subTest(pin=key):
                wrong = "f" * 64
                if wrong == expected[key]:
                    wrong = "e" * 64
                self.no_match({**expected, key: wrong}, "unavailable")

    def test_changed_sealed_files_and_bad_bound_data_never_fall_back(self):
        loc = self.loc()
        for rel in ("data/provenance.json", "data/tagum_dpwh.csv", MANIFEST_NAME,
                    MODEL_INPUT_NAME, DASHBOARD_PATH):
            path = self.edition / rel
            self.assertTrue(path.is_file(), rel)
            data = path.read_bytes()
            try:
                path.write_bytes(data + b"\n")
                with self.subTest(changed=rel):
                    self.no_match(loc, "unavailable")
            finally:
                path.write_bytes(data)
        self.match(loc, self.first)
        invalid_provenance = provenance_for(self.curated, sha(self.original.read_bytes()),
                                            input_rows=len(self.raw))
        invalid_provenance["dpwh"]["rows_written"] = True
        for label, rows, kwargs in (
            ("bad-meta", self.curated, {"provenance_override": invalid_provenance}),
            ("duplicate-project", self.curated + [self.first], {"dashboard_projects": self.curated}),
            ("malformed-project", self.curated,
             {"projection_bytes": csv_bytes(self.curated, fields=PROJECTION_FIELDS + ("actual_end_date",))}),
        ):
            with self.subTest(edition=label):
                edition, rid = self.make_seal(label, rows, self.original, **kwargs)
                self.no_match(self.loc(edition=edition, rid=rid), "unavailable")

    def test_locator_schema_and_json_are_exact(self):
        loc = self.loc()
        invalid = [
            {"schema": "bantay-dpwh-chronology-source-locator/v2"},
            {"dpwh_contract_id": ""}, {"dpwh_contract_id": " 007"}, {"dpwh_contract_id": 7},
            {"dpwh_contract_id": "unknown"}, {"dpwh_contract_id": "A" * 236},
            {"source_csv_row": True}, {"source_csv_row": "3"}, {"source_csv_row": 3.0},
            {"source_csv_row": 0}, {"source_csv_row": 1}, {"source_csv_row": 1000002},
            {"source_format": "CSV"}, {"source_format": "zip"},
            {"fields": FIELDS[:-1]}, {"fields": FIELDS[::-1]}, {"fields": FIELDS + ["source_url"]},
            {"fields": FIELDS[:-1] + ["title"]},
            {"fields": "|".join(FIELDS)}, {"fields": None},
            {"raw_cells": {"title": PRIVATE}}, {"dashboard_snapshot_id": "a" * 64}, {"extra": PRIVATE},
        ]
        for digest in ("source_sha256", "source_release_id", "source_snapshot_id",
                       "source_provenance_sha256", "source_projection_sha256"):
            invalid.extend(({digest: "F" * 64}, {digest: "f" * 63}, {digest: 42}))
        for update in invalid:
            with self.subTest(update=update):
                self.invalid(json.dumps({**loc, **update}).encode("utf-8"))
        for missing in loc:
            with self.subTest(missing=missing):
                self.invalid(json.dumps({k: v for k, v in loc.items() if k != missing}).encode("utf-8"))
        body = json.dumps(loc, separators=(",", ":")).encode("utf-8")
        for raw in (
            b"", b"[]", b"null", b"{", b"\xef\xbb\xbf" * 2 + body, body + b"{}",
            body[:-1] + b',"source_csv_row":3}',
            body[:-1] + b',"source_csv_row":4}',
            body.replace(b'"source_csv_row":3', b'"source_csv_row":3e0'),
            body.replace(b'"source_csv_row":3', b'"source_csv_row":NaN'),
            body.replace(b'"source_csv_row":3', b'"source_csv_row":1e999'),
            b'{"private":"\xff"}',
            b"[" * 1500 + b"0" + b"]" * 1500,
        ):
            with self.subTest(json_prefix=raw[:48]):
                self.invalid(raw)

    def test_locator_size_bound_and_local_file_only(self):
        loc = self.loc()
        body = json.dumps(loc, separators=(",", ":")).encode("utf-8")
        self.assertLess(len(body), LIMIT)
        at_limit = body + b" " * (LIMIT - len(body))
        self.locator_file.write_bytes(at_limit)
        self.assertEqual(self.invoke(), {
            "schema_version": 1, "status": "matched", "locator": loc,
            "cells": {f: self.first[f] for f in FIELDS},
        })
        self.invalid(at_limit + b" ")
        self.locator_file.write_bytes(b"\xef\xbb\xbf" + at_limit[:-3])
        self.assertEqual(self.invoke(), {
            "schema_version": 1, "status": "matched", "locator": loc,
            "cells": {f: self.first[f] for f in FIELDS},
        })
        self.invalid(b"\xef\xbb\xbf" + at_limit[:-2])
        self.payload(loc)
        # Preserve the caller's original path spelling when rejecting '..'.
        nested = self.scratch / "nested"
        nested.mkdir()
        for role, path in (
            ("locator_file", str(nested / ".." / self.locator_file.name)),
            ("original", str(nested / ".." / self.original.name)),
            ("root", str(nested / ".." / self.release_root.name)),
        ):
            with self.subTest(role=role), self.assertRaises(ValueError) as err:
                self.invoke(**{role: path})
            self.assertNotIn(str(self.scratch), str(err.exception))
        # A directory is not a bounded locator document.
        with self.assertRaises(ValueError):
            self.invoke(locator_file=nested)

    def test_replay_runs_the_complete_release_audit_once_per_valid_request(self):
        loc = self.loc()
        with patch.object(verifier, "audit_dpwh_release_completion_chronology",
                          wraps=audit_dpwh_release_completion_chronology) as full_audit:
            self.match(loc, self.first)
            full_audit.assert_called_once_with(
                os.fspath(self.original), release_root=os.fspath(self.release_root),
                release_id=self.rid, expected_sha256=loc["source_sha256"],
            )
            full_audit.reset_mock()
            self.no_match({**loc, "source_csv_row": 2})
            full_audit.assert_called_once()
            full_audit.reset_mock()
            self.invalid(json.dumps({**loc, "raw_cells": {"title": PRIVATE}}).encode("utf-8"))
            full_audit.assert_not_called()

    def test_locator_symlink_not_followed_when_platform_permits(self):
        self.payload(self.loc())
        link = self.scratch / "other-locator.json"
        try:
            link.symlink_to(self.locator_file)
        except (OSError, NotImplementedError) as err:
            self.skipTest("Local symlink creation unavailable: " + type(err).__name__)
        with self.assertRaises(ValueError):
            self.invoke(locator_file=link)


if __name__ == "__main__":
    unittest.main()
