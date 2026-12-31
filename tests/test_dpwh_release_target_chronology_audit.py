"""Synthetic source/release-bound DPWH target-end chronology regression tests."""
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import dpwh_release_target_chronology_audit as target_audit
from dpwh_release_chronology_fixture import (
    AFTER, BEFORE, START, FIELDS as RAW_FIELDS, PROJECTION_FIELDS, csv_bytes, project,
    provenance_for, seal, sha,
)
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology
from release_bundle import MANIFEST_NAME, verify_release, json_bytes


SCHEMA = "dpwh-release-target-chronology/v1"
FIELDS = ("dpwh_contract_id", "title", "status", "start_date", "target_end_date")
OPTIONAL = ("type_of_work", "source_url")
PRIVATE = "UNSELECTED_SYNTHETIC_ACTUAL_OR_OTHER_SCOPE"


def target(key, *, status="Completed", start=START, end=BEFORE, actual=AFTER, **other):
    return project(key, status=status, start=start, target=end, end=actual, **other)


def inventory(root):
    return {p.relative_to(root).as_posix(): (p.lstat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


def partition(test, report):
    c = report["coverage"]
    test.assertEqual(c["source_rows"], c["unbound_rows"] + c["bound_ids"] + c["duplicate_rows"])
    test.assertEqual(c["assessed_ids"], c["lead_ids"] + c["no_reversal_ids"])
    test.assertEqual(c["unbound_projection_ids"],
                     c["projection_tuple_mismatch_ids"] + c["requested_ids_not_present"])
    test.assertEqual(c["projection_rows"], c["assessed_ids"] + c["unassessed_ids"] +
                     c["ambiguous_ids"] + c["unbound_projection_ids"])
    test.assertEqual(c["bound_ids"], c["out_of_scope_ids"] + c["assessed_ids"] +
                     c["unassessed_ids"] + c["ambiguous_ids"] + c["projection_tuple_mismatch_ids"])


class DpwhReleaseTargetChronologyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="synthetic-dpwh-target-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def original(self, name, rows=None, *, fields=RAW_FIELDS, compressed=False, data=None):
        path = self.root / name
        raw = csv_bytes(rows, fields=fields) if data is None else data
        if compressed:
            raw = gzip.compress(raw, mtime=0)
        path.write_bytes(raw)
        return path

    def release(self, name, rows, original, **kwargs):
        path, rid = seal(self.root, name, rows, sha(original.read_bytes()), **kwargs)
        self.assertEqual(sha((path / MANIFEST_NAME).read_bytes()), rid)
        manifest = verify_release(path, rid)
        if not kwargs.get("omit_projection"):
            self.assertEqual(manifest["files"]["data/tagum_dpwh.csv"],
                             sha((path / "data/tagum_dpwh.csv").read_bytes()))
        return path, rid

    def inspect(self, original, edition, rid, **kwargs):
        before = inventory(self.root)
        try:
            return target_audit.audit_dpwh_release_target_chronology(
                original, release_root=edition.parents[1], release_id=rid, **kwargs)
        finally:
            self.assertEqual(inventory(self.root), before)

    def check_coverage(self, report, **expected):
        partition(self, report)
        for key, count in expected.items():
            self.assertEqual(report["coverage"][key], count, key)

    def assert_leads(self, doc, source, numbered):
        expected = [{"dpwh_contract_id": row["dpwh_contract_id"], "source_csv_row": ordinal,
                     "source_sha256": sha(source.read_bytes()),
                     "raw_cells": {k: row[k] for k in FIELDS}} for ordinal, row in numbered]
        self.assertEqual(doc["leads"], expected)
        for lead in doc["leads"]:
            self.assertEqual(list(lead["raw_cells"]), list(FIELDS))
        self.assertNotIn(PRIVATE, json.dumps(doc, ensure_ascii=False))

    def test_exact_target_role_status_independence_and_logical_source_rows(self):
        outside = target("OUTSIDE", title=PRIVATE+' "quoted"\r\nrow', actual=PRIVATE)
        raw = [
            outside,
            target("007", status="", title='Tagum City "fictional",\r\n\u5de5\u7a0b', actual=PRIVATE),
            target("7", status="Ongoing", actual=START),
            target("ABC", status="Cancelled", actual="not-a-date"),
            target("abc", status="Unknown", actual=""),
            target("COMPLETED", status="Completed", actual=AFTER),
            target("EQUAL", end=START, actual=BEFORE),  # actual reversal is NOT a target reversal
            target("LATER", end=AFTER, actual=BEFORE),
            target("INVALID", end="2024-2-29", actual=BEFORE),
            target("MISSING-TARGET", end="", actual=BEFORE),
            target("START-UNKNOWN", start="2024/03/01", actual=BEFORE),
        ]
        original = self.original("national.txt", raw, compressed=True)
        # Deliberately different projection order, and actual-end cells changed
        # across the entire projection. Neither can affect the target predicate.
        curated = [dict(r, actual_end_date=PRIVATE + " projected") for r in raw[:0:-1]]
        edition, rid = self.release("selected", curated, original, input_rows=len(raw),
                                    dashboard_projects=[outside])
        other, other_id = self.release("other", [raw[6]], original, input_rows=len(raw))
        self.assertNotEqual(rid, other_id)
        (other.parents[1] / "active.json").write_bytes(json_bytes({"release_id": other_id}))
        doc = self.inspect(original, edition, rid, expected_sha256=sha(original.read_bytes()))
        self.assertEqual(set(doc), {"schema", "scope", "release", "source", "projection_fields",
                                    "coverage", "leads", "limitations", "reviewer_check"})
        self.assertEqual((doc["schema"], doc["scope"]), (SCHEMA, "verified_release_projection"))
        self.assertEqual(doc["source"], {"sha256": sha(original.read_bytes()), "format": "gzip"})
        manifest = verify_release(edition, rid)
        self.assertEqual(doc["release"], {
            "release_id": rid, "snapshot_id": manifest["snapshot_id"],
            "provenance_sha256": manifest["files"]["data/provenance.json"],
            "projection_sha256": manifest["files"]["data/tagum_dpwh.csv"],
        })
        self.assertEqual(doc["projection_fields"], [*FIELDS, *OPTIONAL])
        self.assert_leads(doc, original, [(n+2, row) for n,row in enumerate(raw) if 1 <= n <= 5])
        self.assertEqual(doc["leads"][0]["source_csv_row"], 3)  # header-inclusive, not physical line
        self.assertEqual(doc["leads"][0]["raw_cells"]["status"], "")
        self.check_coverage(doc, source_rows=11, bound_ids=11, projection_rows=10, out_of_scope_ids=1,
                            lead_ids=5, no_reversal_ids=2, assessed_ids=7, unassessed_ids=3,
                            unbound_projection_ids=0, ambiguous_ids=0, duplicate_rows=0)
        other_doc = self.inspect(original, other, other_id)
        self.assert_leads(other_doc, original, [])
        self.check_coverage(other_doc, assessed_ids=1, no_reversal_ids=1, out_of_scope_ids=10)

    def test_actual_end_heading_can_be_absent_in_either_or_both_scope_files(self):
        row = target("ROLE", status="", actual=PRIVATE)
        for i, (raw_has, proj_has) in enumerate(((False,True), (True,False), (False,False))):
            with self.subTest(raw_actual=raw_has, projection_actual=proj_has):
                raw_fields = [f for f in RAW_FIELDS if raw_has or f != "actual_end_date"]
                proj_fields = [f for f in PROJECTION_FIELDS if proj_has or f != "actual_end_date"]
                source = self.original(f"actual-optional-{i}.csv", [row], fields=raw_fields)
                release, rid = self.release(f"actual-optional-{i}", [row], source,
                                            projection_bytes=csv_bytes([row], fields=proj_fields))
                doc = self.inspect(source, release, rid)
                self.assertEqual(doc["projection_fields"], [*FIELDS, *OPTIONAL])
                self.assert_leads(doc, source, [(2, row)])
                self.check_coverage(doc, assessed_ids=1, lead_ids=1)

    def test_strict_iso_dates_unsafe_title_status_and_literal_blank_or_unknown_status(self):
        good = [
            target("STAT-SPACE", status=" \t "),
            target("STAT-LOWER", status="completed"),
            target("STAT-PLACEHOLDER", status="n/a"),
            target("STAT-ZERO", status="0"),
            target("STAT-MULTILINE", status='Pending, "unknown"\r\nsecond line'),
            target("STAT-EDGE", status="x"*256),
            target("LEAP", start="2000-03-01", end="2000-02-29"),
            target("MIN-YEAR", start="0001-01-02", end="0001-01-01"),
        ]
        bad = [
            target("STAT-TOO-LONG", status="x"*257),
            target("STAT-REPLACEMENT", status="\ufffd"),
            target("STAT-FORMAT", status="Completed\u200b"),
            target("STAT-CONTROL", status="Completed\x01"),
            target("TITLE-PLACEHOLDER", title="n/a"),
            target("TITLE-EMPTY", title=" "),
            target("TITLE-FORMAT", title="Tagum \u200b work"),
            target("TITLE-LONG", title="x"*4097),
        ]
        for i, value in enumerate(("2023-02-29", "1900-02-29", "0000-01-01", "2024-02-30",
                                   "2024-00-01", "2024-02-29T00:00:00", "2024-02-29 00:00",
                                   " 2024-02-29", "2024-02-29 ", "2024-2-29", "\uff12\uff10\uff12\uff14-02-29", "-", "")):
            bad.append(target(f"RAW-BAD-{i}", end=value))
            bad.append(target(f"START-BAD-{i}", start=value))
        rows = good + bad + [target("EQUAL", end=START), target("FUTURE", start="9999-12-30", end="9999-12-31")]
        source = self.original("date-status-boundaries.csv", rows)
        edition, rid = self.release("date-status-boundaries", rows, source)
        doc = self.inspect(source, edition, rid)
        self.assert_leads(doc, source, [(n+2,r) for n,r in enumerate(good)])
        self.check_coverage(doc, source_rows=len(rows), projection_rows=len(rows), lead_ids=len(good),
                            unassessed_ids=len(bad), assessed_ids=len(good)+2, no_reversal_ids=2)

    def test_exact_scope_tuple_and_duplicate_source_identity_with_one_or_two_matching_rows(self):
        base = [target(k) for k in ("TITLE", "STATUS", "START", "TARGET", "WORK", "URL")]
        raw = base + [
            target("DUP-A"), target("DUP-A", end=AFTER),  # first exact only
            target("DUP-B", end=AFTER), target("DUP-B"),  # second exact only
            target("DUP-C"), target("DUP-C", actual=PRIVATE),  # both exact selected tuple
            target("DUP-D", status="One"), target("DUP-D", status="Two"),  # neither exact
            target("OUT"), target("OUT", actual=PRIVATE),
            target("", title=PRIVATE), target(" A", title=PRIVATE),
            target("007", status=""), target("7", status=""),
            target("Upper"), target("upper"),
            target("CLEAN", end=START, actual=BEFORE),
        ]
        curated = [
            dict(base[0], title=base[0]["title"] + " "),
            dict(base[1], status=base[1]["status"] + " "),
            dict(base[2], start_date=START + " "),
            dict(base[3], target_end_date=AFTER),
            dict(base[4], type_of_work="other"),
            dict(base[5], source_url=PRIVATE),
            raw[6], raw[9], raw[10], target("DUP-D", status="Three"),
            target("ABSENT", title=PRIVATE), *raw[-5:],
        ]
        source = self.original("duplicates-scope.csv", raw)
        edition, rid = self.release("duplicates-scope", curated, source, input_rows=len(raw))
        doc = self.inspect(source, edition, rid)
        self.assert_leads(doc, source, [(i+2,row) for i,row in enumerate(raw) if i in range(18,22)])
        self.check_coverage(doc, source_rows=23, unbound_rows=2, bound_ids=16, duplicate_rows=5,
                            projection_rows=16, out_of_scope_ids=1, ambiguous_ids=3,
                            projection_tuple_mismatch_ids=7, requested_ids_not_present=1,
                            unbound_projection_ids=8, assessed_ids=5, lead_ids=4, no_reversal_ids=1)

    def test_optional_work_and_url_header_availability_exact_but_values_never_returned(self):
        row = target("OPTIONAL", title="Tagum fictional", actual=PRIVATE)
        row["type_of_work"] = PRIVATE + " TYPE"
        row["source_url"] = PRIVATE + " URL"
        for i, missing in enumerate(((), ("type_of_work",), ("source_url",), OPTIONAL)):
            raw_fields = [f for f in RAW_FIELDS if f not in missing]
            projection_fields = [f for f in PROJECTION_FIELDS if f not in missing]
            source = self.original(f"scope-{i}.csv", [row], fields=raw_fields)
            edition, rid = self.release(f"scope-{i}", [row], source,
                                        projection_bytes=csv_bytes([row], fields=projection_fields))
            doc = self.inspect(source, edition, rid)
            self.assertEqual(doc["projection_fields"], [*FIELDS, *(f for f in OPTIONAL if f not in missing)])
            self.assert_leads(doc, source, [(2,row)])
            if missing:
                mismatch, mismatch_id = self.release(f"scope-mismatch-{i}", [row], source)
                with self.assertRaises(ValueError):
                    self.inspect(source, mismatch, mismatch_id)

    def test_missing_shadowed_ragged_and_duplicate_target_headers_in_both_files(self):
        row = target("A", actual=BEFORE)
        valid = self.original("valid.csv", [row])
        for side, fields in (("raw", RAW_FIELDS), ("projection", PROJECTION_FIELDS)):
            malformed = [
                ("target-absent", csv_bytes([row], fields=[f for f in fields if f!="target_end_date"])),
                ("status-absent", csv_bytes([row], fields=[f for f in fields if f!="status"])),
                ("target-double", csv_bytes([row], fields=[*fields,"target_end_date"])),
                ("target-case", csv_bytes([row], fields=[*fields,"Target_End_Date"])),
                ("target-shadow", csv_bytes([row], fields=[*fields,"target_enddate"])),
                ("ragged", csv_bytes([row], fields=fields) + b"ragged,row\r\n"),
                ("repeat-header", csv_bytes([row], fields=fields) + (",".join(fields)+"\r\n").encode("ascii")),
                ("invalid-utf8", csv_bytes([row], fields=fields).replace(b"fictional", b"\xff")),
            ]
            for name,data in malformed:
                slug = side + "-" + name
                with self.subTest(side=side, malformed=name):
                    if side == "raw":
                        source = self.original(slug+".csv", data=data)
                        release, rid = self.release(slug,[row],source)
                    else:
                        source = valid
                        # Invalid UTF-8 cannot be represented in the sealed
                        # text-digest model descriptor, unlike malformed CSV.
                        if name=="invalid-utf8":
                            continue
                        release, rid = self.release(slug,[row],source,projection_bytes=data)
                    with self.assertRaises(ValueError) as failure:
                        self.inspect(source,release,rid)
                    self.assertNotIn(PRIVATE,str(failure.exception))
        for i, rows in enumerate(([row,row], [dict(row,dpwh_contract_id="")], [dict(row,dpwh_contract_id=" A")])):
            release,rid=self.release(f"bad-projected-id-{i}",rows,valid,dashboard_projects=[row])
            with self.assertRaises(ValueError):
                self.inspect(valid,release,rid)

    def test_exact_container_digest_and_explicit_release_even_same_original_bytes(self):
        raw = [target("A", status=""), target("B", end=AFTER)]
        data = csv_bytes(raw)
        original = self.original("exact.gz", data=data, compressed=True)
        release,rid=self.release("exact",raw,original)
        reversed_edition,reversed_id=self.release("reversed",raw[::-1],original)
        self.assertNotEqual(rid,reversed_id)
        alias = self.root/"alias.csv"
        alias.write_bytes(original.read_bytes())
        (release.parents[1]/"active.json").write_bytes(json_bytes({"release_id":reversed_id}))
        first=self.inspect(original,release,rid)
        self.assertEqual(first,self.inspect(alias,release,rid,expected_sha256=sha(original.read_bytes())))
        second=self.inspect(alias,reversed_edition,reversed_id)
        self.assertEqual(second["leads"], first["leads"])
        self.assertNotEqual(first["release"],second["release"])
        repacked=self.original("repacked.gz",data=gzip.compress(data,mtime=22))
        plain=self.original("decompressed.csv",data=data)
        for wrong in (repacked,plain,self.root/"missing.csv"):
            with self.assertRaises(ValueError):
                self.inspect(wrong,release,rid)
        for bad_pin in ("0"*64,sha(data),sha(original.read_bytes()).upper()):
            with self.assertRaises(ValueError):
                self.inspect(original,release,rid,expected_sha256=bad_pin)
        with self.assertRaises(ValueError):
            self.inspect(original,release,"0"*64)

    def test_unverified_missing_or_malformed_artifacts_never_fall_back(self):
        row=target("SEALED")
        source=self.original("source.csv",[row])
        digest=sha(source.read_bytes())
        def meta(**changes):
            result=provenance_for([row],digest)
            result["dpwh"].update(changes)
            return result
        for i,opts in enumerate(({"omit_projection":True},{"omit_provenance":True},
                    {"provenance_override":meta(sha256="0"*64)},
                    {"provenance_override":meta(rows_written=True)},
                    {"provenance_override":meta(input_rows=2)},
                    {"provenance_override":b'{"dpwh":{"sha256":"'+digest.encode()+b'","sha256":"'+digest.encode()+b'"}}'},
                    {"model_override":lambda model:model["data"].update({"tagum_dpwh.csv":"0"*64})},
                    {"model_override":lambda model:model["data"].pop("provenance.json")})):
            with self.subTest(case=i):
                edition,rid=self.release(f"bad-seal-{i}",[row],source,**opts)
                with self.assertRaises(ValueError):
                    self.inspect(source,edition,rid)
        edition,rid=self.release("damaged",[row],source)
        projection=edition/"data/tagum_dpwh.csv"
        projection.write_bytes(projection.read_bytes().replace(b"\r\n",b"\n"))
        with self.assertRaises(ValueError):
            self.inspect(source,edition,rid)

    def test_postseal_or_original_capture_race_refuses_instead_of_returning_partial_report(self):
        row = target("RACE", status="")
        source = self.original("race.csv", [row])
        for member in ("tagum_dpwh.csv", "provenance.json"):
            edition, rid = self.release("race-" + member, [row], source)
            member_path = edition / "data" / member
            pristine = member_path.read_bytes()
            changed = pristine.replace(b"\r\n",b"\n") if member.endswith(".csv") else pristine+b" "
            self.assertNotEqual(pristine, changed)
            called = []
            def verify_then_change(*args, **kwargs):
                result = verify_release(*args, **kwargs)
                member_path.write_bytes(changed)
                called.append(True)
                return result
            with mock.patch.object(target_audit, "verify_release", side_effect=verify_then_change):
                with self.assertRaises(ValueError):
                    target_audit.audit_dpwh_release_target_chronology(
                        source, release_root=edition.parents[1], release_id=rid)
            self.assertEqual(called, [True])
            self.assertEqual(member_path.read_bytes(), changed)
            member_path.write_bytes(pristine)
            self.assert_leads(self.inspect(source,edition,rid), source, [(2,row)])

        edition,rid=self.release("race-original",[row],source)
        original_pristine=source.read_bytes()
        read_original=target_audit.raw_audit._original_bytes
        calls=[]
        def capture_then_change(path):
            frozen=read_original(path)
            source.write_bytes(original_pristine+b" ")
            calls.append(True)
            return frozen
        with mock.patch.object(target_audit.raw_audit, "_original_bytes", side_effect=capture_then_change):
            with self.assertRaises(ValueError):
                target_audit.audit_dpwh_release_target_chronology(
                    source,release_root=edition.parents[1],release_id=rid)
        self.assertEqual(calls,[True])
        source.write_bytes(original_pristine)
        self.assert_leads(self.inspect(source,edition,rid),source,[(2,row)])

    def test_actual_completion_route_not_replaced_or_mutated_by_target_comparison(self):
        raw=[target("TARGET-ONLY",status="",actual=AFTER),
             target("ACTUAL-ONLY",end=AFTER,actual=BEFORE),
             target("BOTH",actual=BEFORE),target("NEITHER",end=AFTER,actual=AFTER)]
        source=self.original("role-separation.csv",raw)
        edition,rid=self.release("role-separation",raw,source)
        args={"release_root":edition.parents[1],"release_id":rid}
        prior=audit_dpwh_release_completion_chronology(source,**args)
        before=json_bytes(prior)
        self.assertEqual(prior["schema"],"dpwh-release-completion-chronology/v1")
        old_fields=("dpwh_contract_id","title","status","start_date","actual_end_date")
        self.assertEqual(prior["projection_fields"],[*old_fields,*OPTIONAL])
        self.assertEqual(prior["leads"],[{"dpwh_contract_id":r["dpwh_contract_id"],"source_csv_row":i+2,
                                         "source_sha256":sha(source.read_bytes()),
                                         "raw_cells":{k:r[k] for k in old_fields}}
                                        for i,r in enumerate(raw) if i in (1,2)])
        self.check_coverage(prior,lead_ids=2,no_reversal_ids=1,unassessed_ids=1,assessed_ids=3)
        current=self.inspect(source,edition,rid)
        self.assert_leads(current,source,[(2,raw[0]),(4,raw[2])])
        self.check_coverage(current,lead_ids=2,no_reversal_ids=2,assessed_ids=4,unassessed_ids=0)
        self.assertEqual(json_bytes(audit_dpwh_release_completion_chronology(source,**args)),before)


if __name__ == "__main__":
    unittest.main()
