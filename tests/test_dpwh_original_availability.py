"""Exact original-byte availability for explicitly selected synthetic DPWH seals."""
from collections import Counter
import gzip
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import dpwh_completion_chronology_audit as raw_audit
import dpwh_original_availability as available
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology
from dpwh_release_chronology_fixture import csv_bytes, project, provenance_for, seal, sha
from release_bundle import DASHBOARD_PATH, MANIFEST_NAME, MODEL_INPUT_NAME, verify_release


PRIVATE = "UNRELATED_SYNTHETIC_AVAILABILITY_TEXT"
MATCH = "byte_match"
MISS = "byte_mismatch"
UNKNOWN = "unavailable"


class DPWHOriginalAvailabilityTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix="dpwh-availability-fixture-")
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.rows = [project("SYN-00510", title=PRIVATE + ', "quoted"\r\nrow')]
        self.raw = csv_bytes(self.rows)
        self.plain = self.scratch / (PRIVATE + "-original.csv")
        self.plain.write_bytes(self.raw)
        self.original = self.scratch / (PRIVATE + "-original.csv.gz")
        self.original.write_bytes(gzip.compress(self.raw, mtime=7))
        self.edition, self.rid = self.seal("selected", self.original)
        self.release_root = self.edition.parents[1]

    def seal(self, name, original, **kwargs):
        path, rid = seal(self.scratch, name, self.rows, sha(original.read_bytes()), **kwargs)
        self.assertEqual(sha((path / MANIFEST_NAME).read_bytes()), rid)
        verify_release(path, rid)
        return path, rid

    def tree(self):
        return {
            p.relative_to(self.scratch): (
                p.lstat().st_mtime_ns,
                os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None
            ) for p in self.scratch.rglob("*")
        }

    def check(self, candidates, *, root=None, rid=None):
        before = self.tree()
        try:
            return available.check_dpwh_original_availability(
                release_root=self.release_root if root is None else root,
                release_id=self.rid if rid is None else rid,
                candidates=candidates,
            )
        finally:
            self.assertEqual(self.tree(), before)

    def expected(self, edition=None, rid=None, original=None):
        edition = self.edition if edition is None else edition
        rid = self.rid if rid is None else rid
        original = self.original if original is None else original
        manifest = verify_release(edition, rid)
        return {
            "release_id": rid,
            "snapshot_id": manifest["snapshot_id"],
            "provenance_sha256": sha((edition / "data/provenance.json").read_bytes()),
        }, sha(original.read_bytes())

    def check_report(self, result, statuses, *, edition=None, rid=None, original=None):
        release, expected_sha = self.expected(edition, rid, original)
        self.assertEqual(set(result), {
            "schema", "release", "expected_source_sha256", "coverage", "candidates", "limitations",
        })
        self.assertEqual(result["schema"], "dpwh-original-availability/v1")
        self.assertEqual(result["release"], release)
        self.assertEqual(result["expected_source_sha256"], expected_sha)
        self.assertEqual(result["coverage"], {
            "candidates": len(statuses),
            MATCH: statuses.count(MATCH),
            MISS: statuses.count(MISS),
            UNKNOWN: statuses.count(UNKNOWN),
        })
        expected = [{"ordinal": i, "status": s} for i, s in enumerate(statuses, 1)]
        self.assertEqual(result["candidates"], expected)
        self.assertTrue(all(type(c["ordinal"]) is int for c in result["candidates"]))
        self.assertTrue(all(type(v) is int for v in result["coverage"].values()))
        self.assertIsInstance(result["limitations"], list)
        self.assertTrue(result["limitations"])
        self.assertTrue(all(isinstance(s, str) and s for s in result["limitations"]))
        serialized = json.dumps(result, ensure_ascii=False)
        self.assertNotIn(PRIVATE, serialized)
        self.assertNotIn(str(self.scratch), serialized)
        self.assertNotIn("SYN-00510", serialized)

    def invalid(self, candidates, **kwargs):
        # Reject the entire invalid request before reading even the first valid
        # candidate. A failed seal cannot fall back to caller-selected bytes.
        with patch.object(available, "_candidate_status",
                          side_effect=AssertionError("Unexpected candidate read")) as inspect:
            with self.assertRaises(ValueError) as err:
                self.check(candidates, **kwargs)
            inspect.assert_not_called()
        self.assertNotIn(PRIVATE, str(err.exception))
        self.assertNotIn(str(self.scratch), str(err.exception))

    def test_position_only_results_require_exact_container_bytes(self):
        exact_copy = self.scratch / "renamed without any extension"
        exact_copy.write_bytes(self.original.read_bytes())
        recompressed = self.scratch / "same text differently packed"
        recompressed.write_bytes(gzip.compress(self.raw, mtime=42))
        self.assertEqual(gzip.decompress(recompressed.read_bytes()), self.raw)
        self.assertNotEqual(sha(recompressed.read_bytes()), sha(self.original.read_bytes()))
        alternate = self.scratch / "same size other content"
        frozen = self.original.read_bytes()
        # A harmless change to the gzip timestamp changes its container digest.
        alternate.write_bytes(frozen[:4] + bytes([frozen[4] ^ 1]) + frozen[5:])
        self.assertEqual(alternate.stat().st_size, self.original.stat().st_size)
        self.assertEqual(gzip.decompress(alternate.read_bytes()), self.raw)
        empty = self.scratch / "empty.csv"
        empty.touch()
        subdir = self.scratch / "folder not an original file"
        subdir.mkdir()
        missing = self.scratch / (PRIVATE + "-missing.csv")
        candidates = [self.original, self.plain, exact_copy, recompressed, alternate,
                      missing, self.original, empty, subdir]
        result = self.check(candidates)
        self.check_report(result, [MATCH, MISS, MATCH, MISS, MISS, UNKNOWN, MATCH, UNKNOWN, UNKNOWN])
        serialized = json.dumps(result)
        for path in (self.plain, recompressed, alternate):
            self.assertNotIn(sha(path.read_bytes()), serialized,
                             "mismatched candidate hashes are not public evidence")
        # All supplied positions survive, even two references to the same file.
        self.assertEqual(self.check(tuple(candidates)), result)

    def test_explicit_release_not_active_and_no_default_fallback(self):
        other, other_id = self.seal("other-release", self.plain)
        self.assertNotEqual(other_id, self.rid)
        (self.release_root / "active.json").write_bytes(
            json.dumps({"release_id": other_id}).encode("utf-8"))
        original_selected = self.check([self.plain, self.original])
        self.check_report(original_selected, [MISS, MATCH])
        other_selected = self.check([self.plain, self.original], rid=other_id)
        self.check_report(other_selected, [MATCH, MISS], edition=other, rid=other_id, original=self.plain)
        self.assertNotEqual(original_selected["release"], other_selected["release"])
        self.invalid([self.original], rid="0" * 64)
        self.invalid([self.original], rid="F" * 64)
        self.invalid([self.original], root=self.scratch / "missing release root")
        # A directly supplied edition path is not the explicit repository root.
        self.invalid([self.original], root=self.edition)

    def test_counts_all_unavailable_and_path_spellings_are_strict(self):
        candidates = [self.original] * 16
        self.check_report(self.check(candidates), [MATCH] * 16)
        missing = self.scratch / "not-present"
        self.check_report(self.check([missing, missing]), [UNKNOWN, UNKNOWN])
        self.check_report(self.check([self.plain]), [MISS])
        for value in ([], (), [self.original] * 17, str(self.original),
                      {str(self.original): True}, True, None, iter([self.original])):
            with self.subTest(value=type(value).__name__):
                self.invalid(value)
        local = self.scratch / "spelling"
        local.mkdir()
        # All these invalid spellings are confined to the synthetic scratch folder
        # or checked lexically by the request. No actual external host lookup.
        for value in ("", "-", 5, None, b"local", "contains\x00nul",
                      str(local / ".." / self.original.name), str(self.original) + ":extra"):
            with self.subTest(value=value):
                self.invalid([self.original, value])
        self.invalid([self.original], root=str(local / ".." / self.release_root.name))

    def test_replay_requires_a_pinned_valid_seal_and_provenance_descriptor(self):
        digest = sha(self.original.read_bytes())
        bad = [
            {"dpwh": {"sha256": "F" * 64}},
            {"dpwh": {"sha256": "a" * 63}},
            {"dpwh": {"sha256": None}},
            {"dpwh": []}, {"other": {"sha256": digest}}, {"dpwh": {}},
            {"dpwh": {"source": PRIVATE}},
            b'{"dpwh":',
            b'{"dpwh":{"sha256":"' + digest.encode("ascii") + b'","sha256":"' + digest.encode("ascii") + b'"}}',
            b'{"dpwh":{"sha256":"' + digest.encode("ascii") + b'","other":NaN}}',
            b'{"dpwh":{"sha256":"' + digest.encode("ascii") + b'","\\u0073ha256":"' + digest.encode("ascii") + b'"}}',
        ]
        for i, metadata in enumerate(bad):
            with self.subTest(provenance=i):
                edition, rid = self.seal("invalid-provenance-" + str(i), self.original,
                                         provenance_override=metadata)
                self.invalid([self.original], rid=rid)
        for i, model_override in enumerate((
            lambda model: model["data"].pop("provenance.json"),
            lambda model: model["data"].update({"provenance.json": "0" * 64}),
        )):
            with self.subTest(descriptor=i):
                edition, rid = self.seal("bad-descriptor-" + str(i), self.original,
                                         model_override=model_override)
                self.invalid([self.original], rid=rid)
        _, rid = self.seal("missing-provenance", self.original, omit_provenance=True)
        self.invalid([self.original], rid=rid)
        # The model descriptor has a normalized text digest; the report must
        # still pin the actual provenance container bytes from the manifest.
        metadata = provenance_for(self.rows, digest)
        crlf = (json.dumps(metadata, indent=2) + "\n").replace("\n", "\r\n").encode("utf-8")
        self.assertNotEqual(sha(crlf), sha(crlf.replace(b"\r\n", b"\n")))
        edition, rid = self.seal("sealed-provenance-crlf", self.original, provenance_override=crlf)
        self.assertEqual((edition / "data/provenance.json").read_bytes(), crlf)
        self.check_report(self.check([self.original], rid=rid), [MATCH], edition=edition, rid=rid)

    def test_damaged_manifest_or_any_sealed_artifact_never_reads_candidates(self):
        for rel in (MANIFEST_NAME, MODEL_INPUT_NAME, DASHBOARD_PATH,
                    "data/provenance.json", "data/tagum_dpwh.csv"):
            path = self.edition / rel
            raw = path.read_bytes()
            # Newline-only damage is not the exact selected seal, even if a
            # particular consumer could normalize it to identical text.
            try:
                path.write_bytes(raw + b"\n")
                with self.subTest(changed=rel):
                    self.invalid([self.original])
            finally:
                path.write_bytes(raw)
        self.check_report(self.check([self.original]), [MATCH])

    def test_byte_match_does_not_parse_or_establish_reviewer_evidence(self):
        malformed = self.scratch / "not a decodable CSV or gzip"
        malformed.write_bytes(b"\xff\xfe\x1f\x8b" + PRIVATE.encode("ascii"))
        edition, rid = self.seal("malformed-original", malformed)
        with patch.object(raw_audit, "_original_bytes", side_effect=AssertionError("Not a parser")), \
                patch.object(raw_audit, "_record_reader", side_effect=AssertionError("No CSV parsing")):
            result = self.check([malformed], rid=rid)
        self.check_report(result, [MATCH], edition=edition, rid=rid, original=malformed)
        with self.assertRaises(ValueError):
            audit_dpwh_release_completion_chronology(malformed, release_root=self.release_root,
                                                     release_id=rid)
        # The selected seal must have its own exact DPWH projection and
        # agreeing model descriptor, but availability still does not decode
        # projection rows or establish that chronology replay is possible.
        edition, rid = self.seal("no-projection", self.original, omit_projection=True)
        self.invalid([self.original], rid=rid)
        for i, mutate in enumerate((
            lambda model: model["data"].pop("tagum_dpwh.csv"),
            lambda model: model["data"].update({"tagum_dpwh.csv": "0" * 64}),
        )):
            edition, rid = self.seal("bad-projection-descriptor-" + str(i), self.original,
                                     model_override=mutate)
            self.invalid([self.original], rid=rid)
        edition, rid = self.seal("sealed-unparseable-projection", self.original,
                                 projection_bytes=b"wrong,projection\r\nragged\r\n")
        self.check_report(self.check([self.original], rid=rid), [MATCH], edition=edition, rid=rid)
        with self.assertRaises(ValueError):
            audit_dpwh_release_completion_chronology(self.original, release_root=self.release_root,
                                                     release_id=rid)

    def test_each_candidate_is_opened_once_bounded_and_empty_not_matched(self):
        exact = self.original.read_bytes()
        too_large = self.scratch / "just over allowed bound"
        too_large.write_bytes(exact + b"\n")
        exact_copy = self.scratch / "at bound"
        exact_copy.write_bytes(exact)
        empty = self.scratch / "empty-original"
        empty.write_bytes(b"")
        real_open, real_fdopen = os.open, os.fdopen
        calls = Counter()
        requests, returned = Counter(), Counter()
        watched = {self.original, exact_copy, too_large, empty}
        identities = {(p.stat().st_dev, p.stat().st_ino): p for p in watched}
        def capture_open(path, *args, **kwargs):
            p = Path(path)
            if p in watched:
                calls[p] += 1
            return real_open(path, *args, **kwargs)

        class CountedStream:
            def __init__(self, stream, path):
                self.stream, self.path = stream, path
            def __enter__(self):
                return self
            def __exit__(self, *args):
                self.stream.close()
            def fileno(self):
                return self.stream.fileno()
            def read(self, n):
                self.assert_bound(n)
                requests[self.path] += n
                value = self.stream.read(n)
                returned[self.path] += len(value)
                return value
            @staticmethod
            def assert_bound(n):
                if not 1 <= n <= 9:
                    raise AssertionError("Candidate read exceeded the bounded block")

        def capture_fdopen(fd, *args, **kwargs):
            stream = real_fdopen(fd, *args, **kwargs)
            info = os.fstat(fd)
            p = identities.get((info.st_dev, info.st_ino))
            return CountedStream(stream, p) if p is not None else stream

        # The exact positive limit is accepted, +1 and zero bytes are
        # unavailable before an open. A small block forces a streaming read.
        with patch.object(available, "MAX_SOURCE_BYTES", len(exact)), \
                patch.object(available, "_BLOCK", 9), \
                patch.object(available.os, "open", side_effect=capture_open), \
                patch.object(available.os, "fdopen", side_effect=capture_fdopen), \
                patch.object(raw_audit, "_original_bytes", side_effect=AssertionError("No eager raw read")):
            result = self.check([self.original, too_large, exact_copy, empty, self.original])
        self.check_report(result, [MATCH, UNKNOWN, MATCH, UNKNOWN, MATCH])
        self.assertEqual(calls, Counter({self.original: 2, exact_copy: 1}))
        self.assertEqual(requests, Counter({self.original: 2 * (len(exact) + 1), exact_copy: len(exact) + 1}))
        self.assertEqual(returned, Counter({self.original: 2 * len(exact), exact_copy: len(exact)}))
        edition, rid = self.seal("correct-zero-pin", empty)
        self.check_report(self.check([empty], rid=rid), [UNKNOWN], edition=edition, rid=rid, original=empty)

    def test_changed_open_identity_or_timestamp_withholds_only_that_position(self):
        changed = self.scratch / "mutable synthetic candidate"
        changed.write_bytes(self.original.read_bytes())
        info = changed.stat()
        real_fstat = os.fstat
        for attr in ("st_ino", "st_mtime_ns", "st_size"):
            seen = []
            def changed_stat(fd):
                value = real_fstat(fd)
                if os.path.samestat(value, info):
                    seen.append(1)
                    if len(seen) >= 2:
                        # Deterministic identity/length/mtime drift observation
                        # after reading the actual original descriptor. This
                        # does not alter any input or require a timing race.
                        fields = {name: getattr(value, name) for name in dir(value)
                                  if name.startswith("st_")}
                        fields[attr] += 1
                        return SimpleNamespace(**fields)
                return value

            with self.subTest(changed=attr), patch.object(available.os, "fstat", side_effect=changed_stat):
                result = self.check([changed, self.original])
                self.assertGreaterEqual(len(seen), 2)
                self.check_report(result, [UNKNOWN, MATCH])

        real_path_stat = available._path_stat
        checked = []
        def different_current_path(path, directory):
            value = real_path_stat(path, directory)
            if path == changed and not directory:
                checked.append(1)
                if len(checked) >= 2:
                    fields = {name: getattr(value, name) for name in dir(value) if name.startswith("st_")}
                    fields["st_ino"] += 1
                    return SimpleNamespace(**fields)
            return value
        with patch.object(available, "_path_stat", side_effect=different_current_path):
            result = self.check([changed, self.original])
            self.assertGreaterEqual(len(checked), 2)
            self.check_report(result, [UNKNOWN, MATCH])

    def test_symlink_candidates_and_parent_aliases_when_supported(self):
        symbolic = self.scratch / "source-link"
        directory = self.scratch / "source-dir"
        directory.mkdir()
        child = directory / "exact-original"
        child.write_bytes(self.original.read_bytes())
        alias = self.scratch / "parent-link"
        try:
            symbolic.symlink_to(self.original)
            alias.symlink_to(directory, target_is_directory=True)
        except (NotImplementedError, OSError) as err:
            self.skipTest("This platform does not grant local symlink creation: " + type(err).__name__)
        self.check_report(self.check([symbolic, alias / child.name, child, self.original]),
                          [UNKNOWN, UNKNOWN, MATCH, MATCH])


if __name__ == "__main__":
    unittest.main()
