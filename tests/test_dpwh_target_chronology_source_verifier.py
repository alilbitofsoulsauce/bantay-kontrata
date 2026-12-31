"""Exact replay of target-date DPWH metadata locators against real sealed fixtures.

The old actual-end role and the recorded target-end role remain independent.
No live data, online resource, viewer dashboard, or precomputed audit supplies
source cells. All fixtures and input mutations are disposable synthetic files.
"""
import copy
import gzip
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import dpwh_chronology_source_verifier as actual_verifier
import dpwh_target_chronology_source_verifier as verifier
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology
import dpwh_release_target_chronology_audit as target_engine
from dpwh_release_target_chronology_audit import audit_dpwh_release_target_chronology
from dpwh_release_chronology_fixture import (
    AFTER, BEFORE, START, FIELDS as ORIGINAL_FIELDS, PROJECTION_FIELDS,
    csv_bytes, project, provenance_for, seal, sha,
)
from release_bundle import DASHBOARD_PATH, MANIFEST_NAME, MODEL_INPUT_NAME, verify_release

FIELDS = ["dpwh_contract_id", "title", "status", "start_date", "target_end_date"]
ACTUAL_FIELDS = FIELDS[:-1] + ["actual_end_date"]
SCHEMA = "bantay-dpwh-target-chronology-source-locator/v1"
ACTUAL_SCHEMA = "bantay-dpwh-chronology-source-locator/v1"
DIGESTS = ("source_sha256", "source_release_id", "source_snapshot_id",
           "source_provenance_sha256", "source_projection_sha256")
KEYS = ("schema", "dpwh_contract_id", "source_csv_row", *DIGESTS, "source_format", "fields")
PRIVATE = "UNRELATED_SYNTHETIC_TARGET_PRIVATE_TOKEN"
LIMIT = 16 * 1024


class DPWHTargetChronologySourceVerifierTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="synthetic-dpwh-target-locator-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

        def p(key, *, target=BEFORE, end=AFTER, **kw):
            return project(key, target=target, end=end, **kw)

        self.outside = p("OUTSIDE", title=PRIVATE + ', "quoted"\r\nrecord')
        self.first = p("007", title='Literal Tagum &amp; "quoted",\r\n second line 🏗', status="")
        self.second = p("7", title="Different literal number", status="NA", end="malformed")
        self.upper = p("CASE-X", title="Case-sensitive source ID", status="Ongoing", end="")
        self.lower = p("case-x", target=AFTER, end=BEFORE)
        self.both = p("BOTH", end="2024-02-28")
        self.actual_only = p("ACTUAL-ONLY", target=AFTER, end=BEFORE)
        self.same_day = p("EQUAL", target=START, end=BEFORE)
        self.partial = p("INCOMPLETE", target="", end=BEFORE)
        self.unsafe = p("UNSAFE", status="bad\u200bstatus")
        self.bad_title = p("BAD-TITLE", title="N/A")
        self.duplicate = p("DUP", status="Cancelled")
        self.tuple_conflict = p("CONFLICT", end=BEFORE)
        self.long = p("A" * 235, title="𠀀" * 4096, status="🏗" * 256)
        self.none_match = p("DUP-NOMATCH", title="Unpreferred raw title")
        self.invalid_id = p("unknown", title=PRIVATE)
        self.absent = p("ABSENT")
        for field in ("source_url", "province", "location_psgc"):
            self.first[field] = PRIVATE + "-not-a-requested-cell"
        self.raw = [
            self.outside, self.first, self.second, self.upper, self.lower, self.both,
            self.actual_only, self.same_day, self.partial, self.unsafe, self.bad_title,
            self.duplicate, dict(self.duplicate, title="Rival exact ID"),
            self.tuple_conflict, self.long,
            self.none_match, dict(self.none_match, title="Other unpreferred title"), self.invalid_id,
        ]
        self.curated = [
            self.absent, dict(self.none_match, title="Third unmatched title"), self.long,
            dict(self.tuple_conflict, target_end_date=AFTER), self.duplicate, self.bad_title,
            self.unsafe, self.partial, self.same_day, self.actual_only, self.both,
            self.lower, self.upper, self.second, self.first,
        ]
        self.original = self.root / "original source.csv"
        self.original.write_bytes(csv_bytes(self.raw))
        self.edition, self.rid = self.make_seal("selected", self.curated, self.original)
        self.release_root = self.edition.parents[1]
        self.locator = self.root / "source locator.json"

    def make_seal(self, name, rows, original, **kwargs):
        edition, rid = seal(self.root, name, rows, sha(original.read_bytes()),
                            input_rows=len(self.raw), **kwargs)
        self.assertEqual(sha((edition / MANIFEST_NAME).read_bytes()), rid)
        verify_release(edition, rid)
        return edition, rid

    def tree(self):
        # Reads may affect atime; neither content nor write timestamps may change.
        return {
            p.relative_to(self.root): (p.lstat().st_mtime_ns,
                os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None)
            for p in self.root.rglob("*")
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
            "source_release_id": rid, "source_snapshot_id": manifest["snapshot_id"],
            "source_provenance_sha256": sha((edition / "data/provenance.json").read_bytes()),
            "source_projection_sha256": sha((edition / "data/tagum_dpwh.csv").read_bytes()),
            "source_format": fmt, "fields": FIELDS[:],
        }

    def payload(self, locator):
        self.locator.write_bytes(json.dumps(locator, ensure_ascii=False).encode("utf-8"))

    def invoke(self, *, original=None, release_root=None, locator_file=None):
        before = self.tree()
        try:
            return verifier.verify_dpwh_target_source_row(
                self.original if original is None else original,
                release_root=self.release_root if release_root is None else release_root,
                locator_file=self.locator if locator_file is None else locator_file,
            )
        finally:
            self.assertEqual(self.tree(), before)

    def verify(self, loc, **kwargs):
        before = copy.deepcopy(loc)
        self.payload(loc)
        result = self.invoke(**kwargs)
        self.assertEqual(loc, before)
        return result

    def matched(self, loc, row, **kwargs):
        result = self.verify(loc, **kwargs)
        self.assertEqual(result, {"schema_version": 1, "status": "matched", "locator": loc,
                                  "cells": {f: row[f] for f in FIELDS}})
        self.assertEqual(list(result["locator"]), list(KEYS))
        self.assertEqual(list(result["cells"]), FIELDS)
        self.assertNotIn(PRIVATE, json.dumps(result))
        self.assertNotIn(str(self.root), json.dumps(result))
        return result

    def withheld(self, loc, status="mismatch", **kwargs):
        self.assertEqual(self.verify(loc, **kwargs), {"schema_version": 1, "status": status})

    def invalid_bytes(self, raw, **kwargs):
        self.locator.write_bytes(raw)
        with self.assertRaises(ValueError) as error:
            self.invoke(**kwargs)
        self.sanitized(error.exception)

    def sanitized(self, err):
        msg = str(err)
        self.assertNotIn(PRIVATE, msg)
        self.assertNotIn(str(self.root), msg)
        self.assertNotIn(self.first["title"], msg)
        self.assertEqual(msg, "Invalid DPWH target chronology source locator or input path.")

    def audit(self, *, original=None, edition=None, rid=None):
        return audit_dpwh_release_target_chronology(
            self.original if original is None else original,
            release_root=(self.edition if edition is None else edition).parents[1],
            release_id=self.rid if rid is None else rid,
        )

    def test_exact_selected_target_rows_only_and_literal_status_and_id(self):
        report = self.audit()
        positives = [(self.first,3),(self.second,4),(self.upper,5),(self.both,7),(self.long,16)]
        self.assertEqual([(x["dpwh_contract_id"],x["source_csv_row"]) for x in report["leads"]],
                         [(row["dpwh_contract_id"],ordinal) for row,ordinal in positives])
        self.assertEqual(report["coverage"], {
            "source_rows":18,"unbound_rows":1,"bound_ids":15,"duplicate_rows":2,
            "out_of_scope_ids":1,"ambiguous_ids":1,"unassessed_ids":3,"no_reversal_ids":3,
            "lead_ids":5,"projection_tuple_mismatch_ids":2,"assessed_ids":8,
            "requested_ids_not_present":1,"projection_rows":15,"unbound_projection_ids":3,
        })
        for i,(row,ordinal) in enumerate(positives):
            with self.subTest(key=row["dpwh_contract_id"]):
                got=self.matched(self.loc(row,ordinal),row)
                self.assertEqual(got["cells"],report["leads"][i]["raw_cells"])
                # The selected five source cells, not another lead, optional
                # field, normalized status, or actual-completion role.
                self.assertNotIn("actual_end_date",got["cells"])
                for other,_ in positives:
                    if other is not row:
                        self.assertNotIn(other["title"],got["cells"].values())
        self.assertEqual(self.matched(self.loc(),self.first)["cells"]["status"],"")
        self.assertEqual(self.matched(self.loc(self.second,4),self.second)["cells"]["status"],"NA")
        self.assertEqual(self.matched(self.loc(self.upper,5),self.upper)["cells"]["status"],"Ongoing")
        renamed=self.root/"renamed without extension"
        renamed.write_bytes(self.original.read_bytes())
        self.matched(self.loc(),self.first,original=renamed)
        self.assertEqual(self.audit(),report)

    def test_separate_actual_role_and_target_role_locators(self):
        target_before = self.audit()
        actual_before = audit_dpwh_release_completion_chronology(
            self.original,release_root=self.release_root,release_id=self.rid)
        self.assertIn("ACTUAL-ONLY",[lead["dpwh_contract_id"] for lead in actual_before["leads"]])
        self.assertNotIn("ACTUAL-ONLY",[lead["dpwh_contract_id"] for lead in target_before["leads"]])
        self.assertNotIn("007",[lead["dpwh_contract_id"] for lead in actual_before["leads"]])
        self.assertNotEqual(self.both["target_end_date"],self.both["actual_end_date"])
        for row,ordinal in ((self.actual_only,8),(self.both,7)):
            loc=self.loc(row,ordinal)
            old={**loc,"schema":ACTUAL_SCHEMA,"fields":ACTUAL_FIELDS}
            self.payload(old)
            before=self.tree()
            actual=actual_verifier.verify_dpwh_source_row(self.original,release_root=self.release_root,locator_file=self.locator)
            self.assertEqual(actual,{"schema_version":1,"status":"matched","locator":old,
                                     "cells":{f:row[f] for f in ACTUAL_FIELDS}})
            self.assertEqual(self.tree(),before)
            with self.assertRaises(ValueError) as error:self.invoke()
            self.sanitized(error.exception)
            self.payload(loc)
            with self.assertRaises(ValueError):
                actual_verifier.verify_dpwh_source_row(self.original,release_root=self.release_root,locator_file=self.locator)
        self.withheld(self.loc(self.actual_only,8))
        self.matched(self.loc(self.both,7),self.both)
        self.assertEqual(self.audit(),target_before)
        self.assertEqual(audit_dpwh_release_completion_chronology(
            self.original,release_root=self.release_root,release_id=self.rid),actual_before)

    def test_valid_target_only_headers_and_ignored_actual_role(self):
        for role in ("source","projection","both"):
            source_fields=tuple(f for f in ORIGINAL_FIELDS if f!="actual_end_date" or role=="projection")
            projection_fields=tuple(f for f in PROJECTION_FIELDS if f!="actual_end_date" or role=="source")
            original=self.root/("target-only-"+role)
            original.write_bytes(csv_bytes(self.raw,fields=source_fields))
            rows=[dict(r,actual_end_date="changed unrelated actual role") for r in self.curated]
            edition,rid=self.make_seal("sealed-target-only-"+role,rows,original,
                                      projection_bytes=csv_bytes(rows,fields=projection_fields))
            self.matched(self.loc(original=original,edition=edition,rid=rid),self.first,original=original)
        # Target role cannot borrow actual-end header, even on a genuine seal.
        source_fields=tuple(f for f in ORIGINAL_FIELDS if f!="target_end_date")
        original=self.root/"actual-only"
        original.write_bytes(csv_bytes(self.raw,fields=source_fields))
        edition,rid=self.make_seal("sealed-actual-only",self.curated,original)
        self.withheld(self.loc(original=original,edition=edition,rid=rid),"unavailable",original=original)

    def test_nonlead_ambiguity_unbound_mismatch_and_relocated_locator_are_withheld(self):
        attempts=[(self.outside,2),(self.lower,6),(self.actual_only,8),(self.same_day,9),
                  (self.partial,10),(self.unsafe,11),(self.bad_title,12),(self.duplicate,13),
                  (self.duplicate,14),(self.tuple_conflict,15),(self.none_match,17),
                  (self.none_match,18),(self.absent,20)]
        loc=self.loc()
        for row,ordinal in attempts:
            with self.subTest(id=row["dpwh_contract_id"],ordinal=ordinal):
                self.withheld(self.loc(row,ordinal))
        for changes in ({"source_csv_row":2},{"source_csv_row":4},{"source_csv_row":1000001},
                        {"dpwh_contract_id":"7"},{"dpwh_contract_id":"CASE-X"},
                        {"dpwh_contract_id":"case-x"},{"dpwh_contract_id":"007-OTHER"},
                        {"source_csv_row":7,"dpwh_contract_id":"7"}):
            with self.subTest(changes=changes):self.withheld({**loc,**changes})

    def test_actual_container_bytes_and_explicit_independent_source_release(self):
        frozen=self.original.read_bytes()
        zipped=self.root/"exact gzip no extension"
        zipped.write_bytes(gzip.compress(frozen,mtime=7))
        ed,rid=self.make_seal("gzip",self.curated,zipped)
        loc=self.loc(original=zipped,edition=ed,rid=rid,fmt="gzip")
        self.matched(loc,self.first,original=zipped)
        self.withheld({**loc,"source_format":"csv"},original=zipped)
        repacked=self.root/"repacked"
        repacked.write_bytes(gzip.compress(frozen,mtime=17))
        self.assertNotEqual(sha(zipped.read_bytes()),sha(repacked.read_bytes()))
        self.assertEqual(gzip.decompress(repacked.read_bytes()),frozen)
        changed=self.root/"changed-other-row"
        changed.write_bytes(frozen.replace(PRIVATE.encode(),b"X"+PRIVATE.encode()[1:],1))
        self.assertEqual(len(changed.read_bytes()),len(frozen))
        for supplied in (self.original,repacked,changed,self.root/"missing"):
            self.withheld(loc,"unavailable",original=supplied)
        self.withheld({**loc,"source_sha256":sha(repacked.read_bytes())},"unavailable",original=repacked)
        # Same exact original and selected row, different projection order and
        # source snapshot: only a locator naming that separate seal may match.
        other,other_id=self.make_seal("other",list(reversed(self.curated)),self.original,
                                     dashboard_projects=[self.first,self.second])
        current=self.loc()
        another=self.loc(edition=other,rid=other_id)
        self.assertNotEqual(current["source_release_id"],another["source_release_id"])
        self.assertNotEqual(current["source_snapshot_id"],another["source_snapshot_id"])
        self.assertNotEqual(current["source_projection_sha256"],another["source_projection_sha256"])
        (self.release_root/"active.json").write_text(json.dumps({"release_id":other_id}),encoding="utf-8")
        self.matched(current,self.first)
        self.matched(another,self.first)
        self.withheld({**current,"source_release_id":other_id})
        for field in DIGESTS:
            wrong="f"*64 if current[field]!="f"*64 else "e"*64
            self.withheld({**current,field:wrong},"unavailable" if field in ("source_sha256","source_release_id") else "mismatch")
        self.withheld({**current,"source_format":"gzip"})
        # A derived viewer snapshot (a different valid-looking digest) cannot
        # stand in for the selected source release snapshot.
        self.withheld({**current,"source_snapshot_id":sha(b"private viewer dashboard")})
        self.withheld(current,"unavailable",release_root=self.root/"not a release root")

    def test_tampered_seal_malformed_header_and_metadata_never_fall_back(self):
        loc=self.loc()
        for rel in ("data/provenance.json","data/tagum_dpwh.csv",MANIFEST_NAME,MODEL_INPUT_NAME,DASHBOARD_PATH):
            p=self.edition/rel
            frozen=p.read_bytes()
            try:
                p.write_bytes(frozen+b"\n")
                with self.subTest(mutated=rel):self.withheld(loc,"unavailable")
            finally:p.write_bytes(frozen)
        self.matched(loc,self.first)
        provenance=provenance_for(self.curated,sha(self.original.read_bytes()),input_rows=len(self.raw))
        provenance["dpwh"]["rows_written"]=True
        for name,rows,kwargs in (
            ("bad-meta",self.curated,{"provenance_override":provenance}),
            ("duplicate-projection",self.curated+[self.first],{"dashboard_projects":self.curated}),
            ("double-target",self.curated,{"projection_bytes":csv_bytes(self.curated,fields=PROJECTION_FIELDS+("target_end_date",))}),
            ("shadow-target",self.curated,{"projection_bytes":csv_bytes(self.curated,fields=PROJECTION_FIELDS+("targetenddate",))}),
            ("missing-target",self.curated,{"projection_bytes":csv_bytes(self.curated,fields=tuple(f for f in PROJECTION_FIELDS if f!="target_end_date"))}),
            ("optional-mismatch",self.curated,{"projection_bytes":csv_bytes(self.curated,fields=tuple(f for f in PROJECTION_FIELDS if f!="type_of_work"))}),
            ("missing-projection",self.curated,{"omit_projection":True}),
            ("missing-provenance",self.curated,{"omit_provenance":True}),
        ):
            with self.subTest(name=name):
                ed,rid=self.make_seal(name,rows,self.original,**kwargs)
                # A missing digest cannot be invented from a viewer. Construct
                # a well-shaped locator with available metadata; replay fails
                # at verified source-seal inspection, regardless of that pin.
                manifest=verify_release(ed,rid)
                bad={**loc,"source_release_id":rid,"source_snapshot_id":manifest["snapshot_id"],
                     "source_provenance_sha256":manifest["files"].get("data/provenance.json",loc["source_provenance_sha256"]),
                     "source_projection_sha256":manifest["files"].get("data/tagum_dpwh.csv",loc["source_projection_sha256"])}
                self.withheld(bad,"unavailable")

    def test_schema_exact_json_duplicate_keys_nonfinite_and_wrong_role(self):
        loc=self.loc()
        variants=[
            {"schema":ACTUAL_SCHEMA},{"schema":"bantay-dpwh-target-chronology-source-locator/v2"},
            {"fields":ACTUAL_FIELDS},{"fields":FIELDS[::-1]},{"fields":FIELDS[:-1]},
            {"fields":FIELDS+["actual_end_date"]},{"fields":FIELDS[:-1]+["title"]},
            {"fields":"|".join(FIELDS)},{"fields":None},{"fields":[*FIELDS[:-1],7]},
            {"dpwh_contract_id":7},{"dpwh_contract_id":True},{"dpwh_contract_id":""},
            {"dpwh_contract_id":" 007"},{"dpwh_contract_id":"007 "},{"dpwh_contract_id":"UNKNOWN"},
            {"dpwh_contract_id":"A"*236},{"dpwh_contract_id":"A--B"},{"dpwh_contract_id":"a/b"},
            {"source_csv_row":True},{"source_csv_row":False},{"source_csv_row":"3"},
            {"source_csv_row":3.0},{"source_csv_row":0},{"source_csv_row":1},{"source_csv_row":1000002},
            {"source_format":"CSV"},{"source_format":"zip"},{"source_format":None},
            {"raw_cells":{"title":PRIVATE}},{"dashboard_snapshot_id":"a"*64},{"source_url":PRIVATE},{"extra":PRIVATE},
        ]
        for key in DIGESTS:
            variants.extend(({key:"F"*64},{key:"f"*63},{key:42},{key:None},{key:"g"*64}))
        for update in variants:
            with self.subTest(update=update):
                self.invalid_bytes(json.dumps({**loc,**update}).encode("utf-8"))
        for missing in loc:
            with self.subTest(missing=missing):
                self.invalid_bytes(json.dumps({k:v for k,v in loc.items() if k!=missing}).encode("utf-8"))
        body=json.dumps(loc,separators=(",",":")).encode("utf-8")
        for invalid in [b"",b"[]",b"null",b"{",body+b"{}",b"\xef\xbb\xbf"*2+body,
                        body[:-1]+b',"source_csv_row":3}',body[:-1]+b',"source_csv_row":4}',
                        body[:-1]+b',"schema":"'+SCHEMA.encode()+b'"}',
                        body.replace(b'"source_csv_row":3',b'"source_csv_row":NaN'),
                        body.replace(b'"source_csv_row":3',b'"source_csv_row":Infinity'),
                        body.replace(b'"source_csv_row":3',b'"source_csv_row":3e0'),
                        body.replace(b'"source_csv_row":3',b'"source_csv_row":1e999'),
                        body.replace(b'"source_csv_row":3',b'"source_csv_row":'+b"9"*4400),
                        b'{"private":"\xff"}',b"["*1500+b"0"+b"]"*1500]:
            with self.subTest(prefix=invalid[:36]):self.invalid_bytes(invalid)

    def test_locator_bound_optional_bom_exact_bytes_and_local_paths(self):
        loc=self.loc()
        body=json.dumps(dict(reversed(list(loc.items()))),separators=(",",":")).encode("utf-8")
        self.assertLess(len(body),LIMIT)
        exact=body+b" "*(LIMIT-len(body))
        self.locator.write_bytes(exact)
        self.assertEqual(self.invoke(),{"schema_version":1,"status":"matched","locator":loc,
                                        "cells":{f:self.first[f] for f in FIELDS}})
        self.invalid_bytes(exact+b" ")
        self.locator.write_bytes(b"\xef\xbb\xbf"+exact[:-3])
        self.assertEqual(self.invoke(),{"schema_version":1,"status":"matched","locator":loc,
                                        "cells":{f:self.first[f] for f in FIELDS}})
        self.invalid_bytes(b"\xef\xbb\xbf"+exact[:-2])
        self.payload(loc)
        nested=self.root/"nested"
        nested.mkdir()
        for role,filename in (("original",self.original.name),("release_root",self.release_root.name),("locator_file",self.locator.name)):
            args={role:str(nested/".."/filename)}
            with self.subTest(role=role),self.assertRaises(ValueError) as error:self.invoke(**args)
            self.sanitized(error.exception)
        for role in ("original","locator_file","release_root"):
            for spelling in ("-","https://example.invalid/"+PRIVATE,"//server/share/"+PRIVATE,
                             "C:relative", "path:stream",b"bytes",7,"a"*4097):
                with self.subTest(role=role,spelling=str(spelling)[:25]),self.assertRaises(ValueError) as error:
                    self.invoke(**{role:spelling})
                self.sanitized(error.exception)
        with self.assertRaises(ValueError):self.invoke(locator_file=nested)
        with self.assertRaises(ValueError):self.invoke(locator_file=self.root/"missing locator")
        self.withheld(loc,"unavailable",original=nested)
        self.withheld(loc,"unavailable",release_root=self.original)

    def test_audit_once_no_actual_fallback_or_invalid_locator_audit(self):
        loc=self.loc()
        with patch.object(verifier,"audit_dpwh_release_target_chronology",
                          wraps=audit_dpwh_release_target_chronology) as audit:
            self.matched(loc,self.first)
            audit.assert_called_once_with(os.fspath(self.original),release_root=os.fspath(self.release_root),
                                          release_id=self.rid,expected_sha256=loc["source_sha256"])
            audit.reset_mock()
            self.withheld({**loc,"source_csv_row":2})
            audit.assert_called_once()
            audit.reset_mock()
            self.invalid_bytes(json.dumps({**loc,"fields":ACTUAL_FIELDS}).encode("utf-8"))
            audit.assert_not_called()
        # A verifier must not fall back to the historical actual audit, even
        # when that role has a lead at the exact same row.
        self.withheld(self.loc(self.actual_only,8))

    def test_locator_capture_detects_in_read_or_post_read_drift_before_audit(self):
        loc=self.loc()
        self.payload(loc)
        # Exact before/open/after/post-path capture comparisons must each be
        # enforced. Simulate a changed mtime/identity at each stage without
        # racing or modifying the otherwise genuine locator bytes.
        match_capture=verifier._same_capture
        for failed_call in (1,2,3):
            calls=[]
            def compare(before,after):
                calls.append((before,after))
                return False if len(calls)==failed_call else match_capture(before,after)
            with self.subTest(failed_call=failed_call), \
                 patch.object(verifier,"_same_capture",side_effect=compare), \
                 patch.object(verifier,"audit_dpwh_release_target_chronology") as audit:
                with self.assertRaises(ValueError) as error:self.invoke()
                self.sanitized(error.exception)
                audit.assert_not_called()
                self.assertGreaterEqual(len(calls),failed_call)
        # The lexical path and all its ancestor checks are repeated after
        # capture, so a relocated parent cannot become a hidden second read.
        local=verifier._local_path
        calls=[]
        def local_path(path, *, directory):
            calls.append(path)
            if len(calls)==2:raise ValueError("synthetic post-read path drift "+PRIVATE)
            return local(path,directory=directory)
        with patch.object(verifier,"_local_path",side_effect=local_path), \
             patch.object(verifier,"audit_dpwh_release_target_chronology") as audit:
            with self.assertRaises(ValueError) as error:self.invoke()
            self.sanitized(error.exception);audit.assert_not_called()
        self.assertEqual(len(calls),2)
        with patch.object(target_engine,"_same_capture",return_value=False):
            self.withheld(loc,"unavailable")
        self.matched(loc,self.first)

    def test_corrupt_replay_report_cannot_supply_raw_cells(self):
        loc=self.loc()
        report=self.audit()
        variants=[
            lambda r:r.update(schema="dpwh-release-completion-chronology/v1"),
            lambda r:r.update(scope="supplied_file"),
            lambda r:r["leads"][0]["raw_cells"].update(actual_end_date=PRIVATE),
            lambda r:r["leads"][0]["raw_cells"].update(status="bad\u200bstatus"),
            lambda r:r["leads"][0]["raw_cells"].update(title=PRIVATE+"\x00"),
            lambda r:r["leads"][0]["raw_cells"].update(target_end_date=START),
            lambda r:r["leads"][0]["raw_cells"].update(target_end_date="2024-02-30"),
            lambda r:r["leads"][0]["raw_cells"].update(dpwh_contract_id="7"),
            lambda r:r["leads"][0]["raw_cells"].pop("target_end_date"),
            lambda r:r["leads"][0]["raw_cells"].update(title=42),
            lambda r:r["leads"].append(copy.deepcopy(r["leads"][0])),
            lambda r:r["leads"][1].update(source_csv_row=3),
            lambda r:r["leads"][1]["raw_cells"].update(status="bad\u200bstatus"),
            lambda r:r["leads"][1]["raw_cells"].update(actual_end_date=PRIVATE),
            lambda r:r["leads"][1].update(source_sha256="f"*64),
            lambda r:r["leads"].reverse(),
            lambda r:r["coverage"].update(assessed_ids=True),
            lambda r:r["coverage"].update(source_rows=1000001),
            lambda r:r["coverage"].update(projection_rows=r["coverage"]["projection_rows"]+1),
            lambda r:r["coverage"].update(ambiguous_ids=r["coverage"]["ambiguous_ids"]+3),
            lambda r:r["projection_fields"].reverse(),
            lambda r:r["limitations"].append(PRIVATE),
            lambda r:r.update(reviewer_check=PRIVATE),
            lambda r:r["release"].update(snapshot_id="bad"),
            lambda r:r["source"].update(extra=PRIVATE),
        ]
        for i,mutate in enumerate(variants):
            damaged=copy.deepcopy(report)
            mutate(damaged)
            with self.subTest(i=i),patch.object(verifier,"audit_dpwh_release_target_chronology",return_value=damaged) as audit:
                got=self.verify(loc)
                self.assertIn(got.get("status"),("mismatch","unavailable"),got)
                self.assertEqual(set(got),{"schema_version","status"})
                self.assertEqual(got["schema_version"],1)
                audit.assert_called_once()
        self.matched(loc,self.first)

    def test_linked_locator_is_never_followed_when_supported(self):
        self.payload(self.loc())
        link=self.root/"linked-locator"
        try:link.symlink_to(self.locator)
        except (OSError,NotImplementedError) as error:
            self.skipTest("Local symlink creation unavailable: "+type(error).__name__)
        with self.assertRaises(ValueError) as error:self.invoke(locator_file=link)
        self.sanitized(error.exception)
        source_link=self.root/"linked-original"
        source_link.symlink_to(self.original)
        self.withheld(self.loc(),"unavailable",original=source_link)


if __name__ == "__main__":
    unittest.main()
