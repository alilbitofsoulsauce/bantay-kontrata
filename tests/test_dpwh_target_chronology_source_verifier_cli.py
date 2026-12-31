"""Real-process regression tests for the distinct DPWH target chronology locator."""
import copy
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from dpwh_release_chronology_fixture import (
    START, BEFORE, AFTER, FIELDS as ORIGINAL_FIELDS, csv_bytes, project, seal, sha,
)
from release_bundle import json_bytes


TOOLS = Path(__file__).resolve().parents[1] / "tools"
CLI = TOOLS / "verify_dpwh_target_chronology_source_row.py"
OLD = TOOLS / "verify_dpwh_chronology_source_row.py"
SCHEMA = "bantay-dpwh-target-chronology-source-locator/v1"
ACTUAL_SCHEMA = "bantay-dpwh-chronology-source-locator/v1"
FIELDS = ["dpwh_contract_id", "title", "status", "start_date", "target_end_date"]
ACTUAL_FIELDS = [*FIELDS[:-1], "actual_end_date"]
PRIVATE = "OFF_SCOPE_SYNTHETIC_DO_NOT_OUTPUT"
SELECTED = 'Selected raw &amp; "quoted",\r\n second line \u5de5\u7a0b  '
OTHER = "Other selected but not the requested raw title"
DUPLICATE = "Unresolved repeated raw title"
INVALID = {"status":"error","error":"invalid_or_incomplete_input"}
ARGUMENTS = {"status":"error","error":"invalid_arguments"}


def target(key, *, status="Completed", target_end=BEFORE, actual_end=AFTER, **extra):
    return project(key,status=status,target=target_end,end=actual_end,**extra)


class DpwhTargetChronologySourceVerifierCliTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(prefix="synthetic-dpwh-target-locator-cli-")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.outside=target("OUTSIDE",title=PRIVATE+'\r\n"quoted national row"')
        self.member=target("007",status="",title=SELECTED)
        self.other=target("7",status="NA",title=OTHER,actual_end=BEFORE)
        self.actual=target("ACTUAL-ONLY",target_end=AFTER,actual_end=BEFORE)
        self.both=target("BOTH",target_end=BEFORE,actual_end="2024-02-28")
        self.equal=target("EQUAL",target_end=START,actual_end=AFTER)
        self.duplicate=target("DUP",title=DUPLICATE)
        self.unknown=target("UNASSESSED",status="Ongoing",target_end="")
        self.rows=[self.outside,self.member,self.other,self.actual,self.both,self.equal,
                   self.duplicate,self.duplicate,self.unknown]
        self.raw=csv_bytes(self.rows)
        self.original=self.root/"national original with spaces.csv"
        self.original.write_bytes(self.raw)
        self.projected=[self.unknown,self.both,self.equal,self.duplicate,self.actual,self.other,self.member]
        self.edition,self.release_id=self.install("selected",self.projected,self.original)
        self.release_root=self.edition.parents[1]
        self.locator=self.citation(self.edition,self.release_id,self.original)
        self.locator_file=self.save(self.locator)

    def install(self,name,rows,original,**kwargs):
        return seal(self.root,name,rows,sha(original.read_bytes()),
                    input_rows=kwargs.pop("input_rows",len(self.rows)),**kwargs)

    def citation(self,edition,rid,original,*,key="007",ordinal=3,fmt="csv",actual=False):
        manifest_bytes=(edition/"manifest.json").read_bytes()
        self.assertEqual(sha(manifest_bytes),rid)
        manifest=json.loads(manifest_bytes)
        return {"schema":ACTUAL_SCHEMA if actual else SCHEMA,"dpwh_contract_id":key,
                "source_csv_row":ordinal,"source_sha256":sha(original.read_bytes()),"source_format":fmt,
                "source_release_id":rid,"source_snapshot_id":manifest["snapshot_id"],
                "source_provenance_sha256":manifest["files"]["data/provenance.json"],
                "source_projection_sha256":manifest["files"]["data/tagum_dpwh.csv"],
                "fields":ACTUAL_FIELDS if actual else FIELDS}

    def save(self,value,*,name="saved locator.json"):
        path=self.root/name
        path.write_bytes(json.dumps(value,ensure_ascii=True).encode("ascii") if not isinstance(value,bytes) else value)
        return path

    def args(self,*,locator=None,original=None,root=None):
        return ["--locator",self.locator_file if locator is None else locator,
                "--original",self.original if original is None else original,
                "--release-root",self.release_root if root is None else root]

    def tree(self):
        return {p.relative_to(self.root):(p.lstat().st_mtime_ns,p.read_bytes() if p.is_file() else None)
                for p in self.root.rglob("*")}

    def invoke(self,*args,tool=CLI,script=None,reply=None):
        before=self.tree()
        env={k:v for k,v in os.environ.items() if not k.startswith("BANTAY_")}
        env.update(BANTAY_RELEASE_ROOT=str(self.root/"unused-release"),
                   BANTAY_DB_PATH=str(self.root/"unused-review.sqlite3"))
        command=[sys.executable,"-I","-B","-S"]
        if script is not None:
            command.extend(("-c",script))
        command.extend((str(tool),*map(str,args)))
        run=subprocess.run(command,cwd=self.root,env=env,capture_output=True,timeout=45,
                           **({"input":json.dumps(reply).encode("ascii")} if script is not None else {}))
        self.assertEqual(self.tree(),before)
        for hidden in (PRIVATE.encode("ascii"),os.fsencode(self.root),b"Traceback",b"unused-review"):
            self.assertNotIn(hidden,run.stdout+run.stderr)
        return run

    def match(self,expected,row,*,tool=CLI,**args):
        run=self.invoke(*self.args(**args),tool=tool)
        self.assertEqual((run.returncode,run.stderr),(0,b""))
        fields=ACTUAL_FIELDS if tool==OLD else FIELDS
        doc=json.loads(run.stdout)
        self.assertEqual(doc,{"schema_version":1,"status":"matched","locator":expected,
                              "cells":{k:row[k] for k in fields}})
        self.assertEqual(list(doc["cells"]),fields)
        self.assertEqual(set(doc),{"schema_version","status","locator","cells"})
        return run.stdout

    def refuse(self,*args,tool=CLI,status=None,usage=False):
        run=self.invoke(*args,tool=tool)
        for forbidden in (b"Selected raw",OTHER.encode("ascii"),DUPLICATE.encode("ascii"),
                          b'"cells"',b'"locator"',b'"leads"',b'"coverage"'):
            self.assertNotIn(forbidden,run.stdout+run.stderr)
        if status is None:
            expected=ARGUMENTS if usage else INVALID
            self.assertEqual((run.returncode,run.stdout,json.loads(run.stderr)),
                             (2 if usage else 1,b"",expected))
            self.assertEqual(run.stderr.replace(b"\r\n",b"\n"),
                             json.dumps(expected,separators=(",",":")).encode("ascii")+b"\n")
        else:
            self.assertEqual((run.returncode,run.stderr,json.loads(run.stdout)),
                             (1,b"",{"schema_version":1,"status":status}))

    def test_exact_selected_literal_target_cells_and_logical_row_with_active_elsewhere(self):
        _,other_id=self.install("active-other",[self.other],self.original)
        self.assertNotEqual(other_id,self.release_id)
        (self.release_root/"active.json").write_bytes(json_bytes({"release_id":other_id}))
        first=self.match(self.locator,self.member)
        self.assertNotIn(OTHER.encode("ascii"),first)
        self.assertNotIn(b"actual_end_date",first)
        self.assertEqual(json.loads(first)["cells"]["status"],"")
        self.assertEqual(first,self.match(self.locator,self.member,locator=self.locator_file.name,
             original=self.original.name,root=self.release_root.name))
        # A renamed file with the same exact bytes is the same container, not
        # a different source. The locator carries no original filename/path.
        alias=self.root/"byte-identical copy.txt";alias.write_bytes(self.original.read_bytes())
        self.assertEqual(first,self.match(self.locator,self.member,original=alias))
        sibling=self.citation(self.edition,self.release_id,self.original,key="7",ordinal=4)
        self.save(sibling)
        second=self.match(sibling,self.other)
        self.assertNotIn(b"Selected raw",second)
        self.assertEqual(json.loads(second)["cells"]["status"],"NA")
        self.assertNotEqual(first,second)

    def test_role_isolation_and_old_actual_process_byte_parity(self):
        actual=self.citation(self.edition,self.release_id,self.original,key="ACTUAL-ONLY",ordinal=5,actual=True)
        old_before=self.match(actual,self.actual,tool=OLD,locator=self.save(actual))
        self.refuse(*self.args(),tool=CLI)  # old actual schema cannot become target
        target_but_actual_only=self.citation(self.edition,self.release_id,self.original,key="ACTUAL-ONLY",ordinal=5)
        self.save(target_but_actual_only)
        self.refuse(*self.args(),status="mismatch")
        self.refuse(*self.args(),tool=OLD)
        self.save(self.locator)
        self.match(self.locator,self.member)
        self.refuse(*self.args(),tool=OLD)
        wrong_role={**self.locator,"schema":ACTUAL_SCHEMA,"fields":ACTUAL_FIELDS}
        self.save(wrong_role)
        self.refuse(*self.args(),tool=OLD,status="mismatch")
        self.refuse(*self.args())  # valid old shape still foreign to new route
        # A record can qualify under both audits, but the exact fifth cell
        # and its locator schema have distinct meanings and values.
        both=self.citation(self.edition,self.release_id,self.original,key="BOTH",ordinal=6)
        new_bytes=self.match(both,self.both,locator=self.save(both))
        old_both={**both,"schema":ACTUAL_SCHEMA,"fields":ACTUAL_FIELDS}
        old_bytes=self.match(old_both,self.both,tool=OLD,locator=self.save(old_both))
        self.assertEqual(json.loads(new_bytes)["cells"]["target_end_date"],BEFORE)
        self.assertEqual(json.loads(old_bytes)["cells"]["actual_end_date"],"2024-02-28")
        self.assertNotIn(b"actual_end_date",new_bytes)
        self.assertNotIn(b"target_end_date",old_bytes)
        self.assertEqual(old_before,self.match(actual,self.actual,tool=OLD,locator=self.save(actual)))

    def test_exact_metadata_selected_release_and_only_genuine_unique_joint_lead(self):
        zero="0"*64
        edits=(
            ("source_release_id",zero,"unavailable"),("source_sha256",zero,"unavailable"),
            ("source_snapshot_id",zero,"mismatch"),("source_provenance_sha256",zero,"mismatch"),
            ("source_projection_sha256",zero,"mismatch"),("source_format","gzip","mismatch"),
            ("source_csv_row",4,"mismatch"),("source_csv_row",1000001,"mismatch"),
            ("dpwh_contract_id","7","mismatch"),("dpwh_contract_id","OUTSIDE","mismatch"),
        )
        for key,value,status in edits:
            with self.subTest(key=key,value=value):
                self.save({**self.locator,key:value})
                self.refuse(*self.args(),status=status)
        for key,ordinal in (("OUTSIDE",2),("ACTUAL-ONLY",5),("EQUAL",7),
                            ("DUP",8),("DUP",9),("UNASSESSED",10)):
            loc=self.citation(self.edition,self.release_id,self.original,key=key,ordinal=ordinal)
            self.save(loc)
            self.refuse(*self.args(),status="mismatch")
        # Same original bytes, independently sealed projection. Metadata from
        # one edition is never upgraded to the other edition by similarity.
        edition,rid=self.install("resealed-order",self.projected[::-1],self.original)
        self.assertNotEqual(rid,self.release_id)
        self.save({**self.locator,"source_release_id":rid})
        self.refuse(*self.args(),status="mismatch")
        exact=self.citation(edition,rid,self.original)
        self.match(exact,self.member,locator=self.save(exact))
        # A different literal target projection with the same raw actual row
        # is not a verified target lead; the existing actual route remains valid.
        changed=dict(self.both,target_end_date=AFTER)
        edition,rid=self.install("different-target-projection",[changed],self.original)
        loc=self.citation(edition,rid,self.original,key="BOTH",ordinal=6)
        self.save(loc)
        self.refuse(*self.args(),status="mismatch")
        old=self.citation(edition,rid,self.original,key="BOTH",ordinal=6,actual=True)
        self.match(old,self.both,tool=OLD,locator=self.save(old))

    def test_exact_gzip_container_malformed_target_header_and_damaged_seal_never_fallback(self):
        zipped=self.root/"original.csv.gz"
        compressed=gzip.compress(self.raw,mtime=1);zipped.write_bytes(compressed)
        edition,rid=self.install("gzip-release",self.projected,zipped)
        loc=self.citation(edition,rid,zipped,fmt="gzip")
        self.save(loc)
        self.match(loc,self.member,original=zipped)
        self.refuse(*self.args(),status="unavailable")
        zipped.write_bytes(gzip.compress(self.raw,mtime=2))
        self.assertNotEqual(zipped.read_bytes(),compressed)
        self.refuse(*self.args(original=zipped),status="unavailable")
        zipped.write_bytes(compressed)
        provenance=edition/"data/provenance.json"
        provenance.write_bytes(provenance.read_bytes()+b" ")
        self.refuse(*self.args(original=zipped),status="unavailable")
        # Actual chronology can still be verified for an original with the
        # actual role but without a target-end header. Target must fail closed.
        no_target=self.root/"missing-target-header.csv"
        no_target.write_bytes(csv_bytes(self.rows,fields=[f for f in ORIGINAL_FIELDS if f!="target_end_date"]))
        edition,rid=self.install("missing-target-header",self.projected,no_target)
        loc=self.citation(edition,rid,no_target,key="BOTH",ordinal=6)
        self.save(loc)
        self.refuse(*self.args(original=no_target),status="unavailable")
        old=self.citation(edition,rid,no_target,key="BOTH",ordinal=6,actual=True)
        self.match(old,self.both,tool=OLD,locator=self.save(old),original=no_target)
        self.save(self.locator)
        self.match(self.locator,self.member)
        self.refuse(*self.args(original=self.root/"no-original.csv"),status="unavailable")
        self.refuse(*self.args(root=self.root/"no-release"),status="unavailable")

    def test_exact_locator_schema_size_bom_and_malformed_duplicate_json_no_leak(self):
        raw=json.dumps(self.locator,ensure_ascii=True).encode("ascii")
        for prefix in (b"",b"\xef\xbb\xbf"):
            for size in (16383,16384,16385):
                with self.subTest(bom=bool(prefix),size=size):
                    contents=(prefix+raw).ljust(size,b" ")
                    self.assertEqual(len(contents),size)
                    self.save(contents)
                    if size<=16384:self.match(self.locator,self.member)
                    else:self.refuse(*self.args())
        for key,value in (
            ("schema",ACTUAL_SCHEMA),("dpwh_contract_id",7),("dpwh_contract_id"," 007"),
            ("dpwh_contract_id","unknown"),("source_csv_row",True),("source_csv_row","3"),
            ("source_csv_row",1),("source_csv_row",3.0),("source_csv_row",1000002),
            ("source_sha256",self.locator["source_sha256"].upper()),("source_format","zip"),
            ("source_release_id","../"+PRIVATE),("source_snapshot_id","d"*64+"\n"),
            ("fields",ACTUAL_FIELDS),("fields",list(reversed(FIELDS))),("fields",FIELDS+["actual_end_date"]),
            ("fields",",".join(FIELDS)),("extra",PRIVATE),("raw_cells",self.member),
        ):
            with self.subTest(key=key,value=value):
                self.save({**self.locator,key:value})
                self.refuse(*self.args())
        for key in self.locator:
            with self.subTest(missing=key):
                self.save({k:v for k,v in self.locator.items() if k!=key})
                self.refuse(*self.args())
        for contents in (
            raw[:-1]+b',"source_csv_row":3}',rb'{"\u0073chema":"'+PRIVATE.encode("ascii")+b'",'+raw[1:],
            b"",b"[]",b"null",b'{"schema":"\xff"}',b"\xef\xbb\xbf\xef\xbb\xbf"+raw,
            raw.replace(b'"source_csv_row": 3',b'"source_csv_row": NaN'),
            raw.replace(b'"source_csv_row": 3',b'"source_csv_row": Infinity'),
            raw.replace(b'"source_csv_row": 3',b'"source_csv_row": 3e0'),raw+b"unexpected",
        ):
            with self.subTest(length=len(contents)):
                self.save(contents);self.refuse(*self.args())

    def test_exact_explicit_arguments_and_unsafe_local_paths_sanitized(self):
        for malformed in ([],self.args()[2:],self.args()[:-2],
                          [*self.args(),"--locator",self.locator_file],
                          [*self.args(),"--original",self.original],
                          [*self.args(),"--release-root",self.release_root],
                          ["--loc",self.locator_file,*self.args()[2:]],
                          [*self.args()[:-2],"--release-ro",self.release_root],
                          [*self.args(),"--use-active",PRIVATE],
                          [*self.args(),"--release-id",PRIVATE],[*self.args(),PRIVATE]):
            self.refuse(*malformed,usage=True)
        for path in ("","-","https://invalid.example/"+PRIVATE,"//invalid.example/share/private",
                     r"\\invalid.example\share\private","file:///private","private:stream","\u0007",
                     str(self.root/".."/self.root.name)):
            for role in ("locator","original","root"):
                with self.subTest(path=path,role=role):
                    self.refuse(*self.args(**{role:path}))
        for bad in (self.release_root,self.root/"missing-locator.json"):
            self.refuse(*self.args(locator=bad))
        # Don't follow a substitute file/path even when the target is inside
        # this disposable fixture. Some CI Windows runners deny symlink creation.
        linked_locator,linked_original=self.root/"linked-locator.json",self.root/"linked-original.csv"
        try:
            linked_locator.symlink_to(self.locator_file)
            linked_original.symlink_to(self.original)
        except (OSError,NotImplementedError):
            return
        self.refuse(*self.args(locator=linked_locator))
        self.refuse(*self.args(original=linked_original),status="unavailable")

    def test_cli_independent_result_guard_never_emits_wrong_role_or_extra_cells(self):
        # Use the real CLI as a subprocess with only the engine result
        # fault-injected. A valid control must pass before malformed responses.
        good={"schema_version":1,"status":"matched","locator":self.locator,
              "cells":{k:self.member[k] for k in FIELDS}}
        script=r"""
import json, pathlib, runpy, sys
reply=json.loads(sys.stdin.read())
program=pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0,str(program.parents[1]))
import dpwh_target_chronology_source_verifier as engine
engine.verify_dpwh_target_source_row=lambda *a,**kw: reply
sys.argv=sys.argv[1:]
runpy.run_path(str(program),run_name="__main__")
"""
        control=self.invoke(*self.args(),script=script,reply=good)
        self.assertEqual((control.returncode,control.stderr,json.loads(control.stdout)),(0,b"",good))
        for variant in ("extra-top","extra-cell","extra-locator","old-role","wrong-id","bad-status",
                        "nonreversal","wrong-anchor","wrong-schema","missing-cells","bool-version",
                        "mismatch-with-cells","unavailable-with-locator"):
            with self.subTest(variant=variant):
                reply=copy.deepcopy(good)
                if variant=="extra-top":reply["unrelated"]=PRIVATE
                elif variant=="extra-cell":reply["cells"]["actual_end_date"]=PRIVATE
                elif variant=="extra-locator":reply["locator"]["unknown"]=PRIVATE
                elif variant=="old-role":reply["locator"]["fields"]=ACTUAL_FIELDS
                elif variant=="wrong-id":reply["cells"]["dpwh_contract_id"]="7"
                elif variant=="bad-status":reply["cells"]["status"]="\ufffd"
                elif variant=="nonreversal":reply["cells"]["target_end_date"]=START
                elif variant=="wrong-anchor":reply["locator"]["source_csv_row"]=True
                elif variant=="wrong-schema":reply["locator"]["schema"]=ACTUAL_SCHEMA
                elif variant=="missing-cells":reply.pop("cells")
                elif variant=="bool-version":reply["schema_version"]=True
                elif variant=="mismatch-with-cells":reply={"schema_version":1,"status":"mismatch","cells":reply["cells"]}
                else:reply={"schema_version":1,"status":"unavailable","locator":reply["locator"]}
                observed=self.invoke(*self.args(),script=script,reply=reply)
                self.assertEqual((observed.returncode,observed.stdout,json.loads(observed.stderr)),(1,b"",INVALID))


if __name__=="__main__":
    unittest.main()
