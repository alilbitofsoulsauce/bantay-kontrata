"""Synthetic exact raw-to-curated binding through real sealed release verification."""

import gzip
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import dpwh_release_completion_chronology_audit as bound
from dpwh_release_chronology_fixture import (
    AFTER, BEFORE, START, PROJECTION_FIELDS, csv_bytes, project, provenance_for, seal, sha,
)
from release_bundle import MANIFEST_NAME, verify_release


class ReleaseCompletionChronologyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="synthetic-release-completion-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def tree(self):
        return {p.relative_to(self.root).as_posix(): (
            p.stat().st_mtime_ns, p.read_bytes()
        ) if p.is_file() else None for p in self.root.rglob("*")}

    def raw(self, rows, name="national.csv", *, compressed=False, newline="\r\n"):
        path = self.root / name
        raw = csv_bytes(rows, newline=newline)
        path.write_bytes(gzip.compress(raw, mtime=0) if compressed else raw)
        return path

    def seal(self, name, rows, original, **kwargs):
        path, rid = seal(self.root, name, rows, sha(original.read_bytes()), **kwargs)
        # This tests the genuine exact-byte seal rather than a mocked successful verification.
        self.assertEqual(sha((path / MANIFEST_NAME).read_bytes()), rid)
        manifest = verify_release(path, rid)
        if not kwargs.get("omit_projection"):
            self.assertEqual(manifest["files"]["data/tagum_dpwh.csv"],
                             sha((path / "data/tagum_dpwh.csv").read_bytes()))
        return path, rid

    def inspect(self, original, release, rid, **kwargs):
        before = self.tree()
        try:
            return bound.audit_dpwh_release_completion_chronology(
                original, release_root=release.parents[1], release_id=rid, **kwargs
            )
        finally:
            self.assertEqual(self.tree(), before)

    def assert_partition(self, report):
        c = report["coverage"]
        self.assertEqual(c["source_rows"], c["unbound_rows"] + c["duplicate_rows"] + c["bound_ids"])
        self.assertEqual(c["assessed_ids"], c["lead_ids"] + c["no_reversal_ids"])
        self.assertEqual(c["unbound_projection_ids"],
                         c["projection_tuple_mismatch_ids"] + c["requested_ids_not_present"])
        self.assertEqual(c["projection_rows"], c["assessed_ids"] + c["unassessed_ids"] +
                         c["ambiguous_ids"] + c["unbound_projection_ids"])
        self.assertEqual(c["bound_ids"], c["out_of_scope_ids"] + c["assessed_ids"] +
                         c["unassessed_ids"] + c["ambiguous_ids"] + c["projection_tuple_mismatch_ids"])

    def test_sealed_projection_order_not_raw_ordinal_or_dashboard_scope(self):
        preface = project("OUT", title='Other province, "two"\r\nsegments')
        lead = project("007", title='Tagum City "fictional,"\r\n \u5de5\u7a0b')
        clean = project("A-CLEAN", end=START)
        unknown = project("A-UNKNOWN", end="", target=BEFORE)
        case_collision = project("7", title="Different nationwide record")
        original = self.raw([preface, lead, case_collision, clean, unknown], compressed=True)
        # The sorted curated projection is deliberately not the original national order.
        curated = [unknown, clean, lead]
        release, rid = self.seal("edition", curated, original, input_rows=5,
                                 dashboard_projects=[preface, case_collision])
        # Active pointer selecting another release must not alter explicit release binding.
        other, other_id = self.seal("other", [], original, input_rows=5)
        (other.parents[1] / "active.json").write_text('{"release_id":"'+other_id+'"}', encoding="utf-8")
        report = self.inspect(original, release, rid, expected_sha256=sha(original.read_bytes()))
        self.assertEqual(report["schema"], "dpwh-release-completion-chronology/v1")
        self.assertEqual(report["scope"], "verified_release_projection")
        self.assertEqual(report["source"], {"sha256": sha(original.read_bytes()), "format": "gzip"})
        self.assertEqual(report["release"], {
            "release_id": rid, "snapshot_id": verify_release(release, rid)["snapshot_id"],
            "provenance_sha256": sha((release / "data/provenance.json").read_bytes()),
            "projection_sha256": sha((release / "data/tagum_dpwh.csv").read_bytes()),
        })
        self.assertEqual(len(report["leads"]), 1)
        citation = report["leads"][0]
        self.assertEqual((citation["dpwh_contract_id"], citation["source_csv_row"]), ("007", 3))
        self.assertEqual(citation["source_sha256"], sha(original.read_bytes()))
        self.assertEqual({k: citation["raw_cells"][k] for k in
                          ("dpwh_contract_id", "title", "status", "start_date", "actual_end_date")}, {
            "dpwh_contract_id": "007", "title": lead["title"], "status": "Completed",
            "start_date": START, "actual_end_date": BEFORE,
        })
        for key, value in {"source_rows": 5, "projection_rows": 3, "bound_ids": 5,
                           "out_of_scope_ids": 2, "assessed_ids": 2, "lead_ids": 1,
                           "no_reversal_ids": 1, "unassessed_ids": 1, "unbound_projection_ids": 0}.items():
            self.assertEqual(report["coverage"][key], value, key)
        self.assert_partition(report)

    def test_exact_raw_and_curated_tuple_binding_includes_clean_and_lead_cases(self):
        raw = [
            project("M-LEAD"), project("M-CLEAN", end=AFTER),
            project("M-TITLE", title="Tagum City old name"),
            project("M-ROLE", end=BEFORE), project("M-URL"),
            project("M-WORK"), project("M-DATE"),
            project("D-GOOD"), project("D-GOOD", status="Ongoing"),
            project("D-BAD", title="old"), project("D-BAD", title="older"),
            project("VALID"), project("VALID-CLEAN", end=AFTER),
        ]
        curated = [
            dict(raw[0], actual_end_date=AFTER), dict(raw[1], actual_end_date=BEFORE),
            dict(raw[2], title="Tagum City new name"), dict(raw[3], status="completed"),
            dict(raw[4], source_url="fictional-link"), dict(raw[5], type_of_work="Other"),
            dict(raw[6], start_date="2024-03-01T00:00:00"), raw[7],
            project("D-BAD", title="not in raw"), project("ABSENT"),
            raw[-2], raw[-1],
        ]
        original = self.raw(raw)
        release, rid = self.seal("disagrees", curated, original, input_rows=len(raw))
        report = self.inspect(original, release, rid)
        self.assertEqual([x["dpwh_contract_id"] for x in report["leads"]], ["VALID"])
        for key, expected in {
            "source_rows": 13, "duplicate_rows": 2, "bound_ids": 11, "projection_rows": 12,
            "projection_tuple_mismatch_ids": 8, "requested_ids_not_present": 1,
            "unbound_projection_ids": 9, "ambiguous_ids": 1, "assessed_ids": 2,
            "no_reversal_ids": 1, "lead_ids": 1,
        }.items():
            self.assertEqual(report["coverage"][key], expected, key)
        self.assert_partition(report)

    def test_duplicate_invalid_or_shadowed_projection_rejected(self):
        raw = [project("A"), project("B")]
        original = self.raw(raw)
        for label, rows, data in (
            ("duplicate", [raw[0], raw[0]], None),
            ("unbound-id", [dict(raw[0], dpwh_contract_id="")], None),
            ("padded-id", [dict(raw[0], dpwh_contract_id=" A")], None),
            ("case-shadow", raw, csv_bytes(raw, fields=PROJECTION_FIELDS + ("Actual_End_Date",))),
            ("double-heading", raw, csv_bytes(raw, fields=PROJECTION_FIELDS + ("actual_end_date",))),
            ("missing-role", raw, csv_bytes(raw, fields=tuple(f for f in PROJECTION_FIELDS if f != "actual_end_date"))),
            ("ragged", raw, csv_bytes(raw, fields=PROJECTION_FIELDS) + b"RAGGED,row\r\n"),
        ):
            with self.subTest(label=label):
                # Test the chronology projection parser itself, not the
                # independent duplicate-dashboard-ID seal guard.
                release, rid = self.seal(label, rows, original, input_rows=2, projection_bytes=data,
                                         dashboard_projects=raw)
                with self.assertRaises(ValueError):
                    self.inspect(original, release, rid)

    def test_source_pin_is_container_not_parsed_text_or_normalized_hash(self):
        rows = [project("A")]
        original = self.raw(rows, "exact.csv.gz", compressed=True)
        release, rid = self.seal("correct-pin", rows, original)
        self.assertEqual(len(self.inspect(original, release, rid)["leads"]), 1)
        raw = self.raw(rows, "decompressed.csv")
        repacked = self.root / "repacked.csv.gz"
        repacked.write_bytes(gzip.compress(raw.read_bytes(), mtime=22))
        for other in (raw, repacked, self.root / "does-not-exist.csv"):
            with self.subTest(original=other.name), self.assertRaises(ValueError):
                self.inspect(other, release, rid)
        with self.assertRaises(ValueError):
            self.inspect(original, release, rid, expected_sha256=sha(raw.read_bytes()))
        same_file_lf = self.raw(rows, "lf.csv", newline="\n")
        plain, plain_id = self.seal("plain-pin", rows, raw)
        with self.assertRaises(ValueError):
            self.inspect(same_file_lf, plain, plain_id)
        with self.assertRaises(ValueError):
            self.inspect(raw, plain, "0" * 64)

    def test_malformed_bound_metadata_and_model_inputs_descriptor_rejected(self):
        rows = [project("A")]
        original = self.raw(rows)
        digest = sha(original.read_bytes())
        def altered(**changes):
            record = provenance_for(rows, digest)
            record["dpwh"].update(changes)
            return record
        metadata = [
            {"dpwh": {}}, {"dpwh": []}, altered(sha256="not-a-digest"),
            altered(sha256="0" * 64), altered(rows_written=True),
            altered(rows_written=2), altered(input_rows=2),
            b'{"dpwh":{"sha256":"'+digest.encode()+b'","sha256":"'+digest.encode()+b'"}}',
            b'{"dpwh":',
        ]
        for i, invalid in enumerate(metadata):
            with self.subTest(provenance=i):
                release, rid = self.seal(f"bad-meta-{i}", rows, original, provenance_override=invalid)
                with self.assertRaises(ValueError):
                    self.inspect(original, release, rid)
        for i, mutator in enumerate((
            lambda model: model["data"].pop("tagum_dpwh.csv"),
            lambda model: model["data"].pop("provenance.json"),
            lambda model: model["data"].update({"tagum_dpwh.csv": "0" * 64}),
            lambda model: model["data"].update({"provenance.json": "0" * 64}),
        )):
            with self.subTest(model_inputs=i):
                release, rid = self.seal(f"bad-descriptor-{i}", rows, original, model_override=mutator)
                with self.assertRaises(ValueError):
                    self.inspect(original, release, rid)

    def test_missing_bound_artifacts_or_postseal_changes_never_fall_back(self):
        rows = [project("A")]
        original = self.raw(rows)
        for i, kwargs in enumerate(({"omit_projection": True}, {"omit_provenance": True},
                                    {"omit_projection": True, "omit_provenance": True})):
            with self.subTest(missing=i):
                # Dashboard has the same project, and an original file is available.
                release, rid = self.seal(f"missing-{i}", rows, original, **kwargs)
                with self.assertRaises(ValueError):
                    self.inspect(original, release, rid)
        release, rid = self.seal("damaged", rows, original)
        target = release / "data/tagum_dpwh.csv"
        target.write_bytes(target.read_bytes().replace(b"\r\n", b"\n"))
        # The descriptor's normalized model-input digest is unchanged, but the seal is not.
        with self.assertRaises(ValueError):
            self.inspect(original, release, rid)

    def test_postverification_file_swap_detected_before_binding(self):
        rows = [project("A")]
        original = self.raw(rows)
        for filename in ("tagum_dpwh.csv", "provenance.json"):
            with self.subTest(filename=filename):
                release, rid = self.seal("race-" + filename, rows, original)
                target = release / "data" / filename
                before = target.read_bytes()
                changed = (before.replace(b"\r\n", b"\n") if filename.endswith(".csv")
                           else before + b"\n")
                self.assertNotEqual(before, changed)
                swaps = []
                def verify_then_swap(*args, **kwargs):
                    manifest = verify_release(*args, **kwargs)
                    target.write_bytes(changed)
                    swaps.append(True)
                    return manifest
                with mock.patch.object(bound, "verify_release", side_effect=verify_then_swap):
                    with self.assertRaises(ValueError):
                        bound.audit_dpwh_release_completion_chronology(
                            original, release_root=release.parents[1], release_id=rid
                        )
                self.assertTrue(swaps)
                self.assertEqual(target.read_bytes(), changed)
                target.write_bytes(before)
                self.assertEqual(len(self.inspect(original, release, rid)["leads"]), 1)


if __name__ == "__main__":
    unittest.main()
