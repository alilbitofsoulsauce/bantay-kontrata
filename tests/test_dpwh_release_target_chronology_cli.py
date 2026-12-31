"""Read-only operator command tests against real disposable DPWH target editions."""
import copy
from contextlib import redirect_stderr, redirect_stdout
import gzip
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

import dpwh_release_target_chronology_audit as engine
from dpwh_release_chronology_fixture import START, BEFORE, AFTER, csv_bytes, seal, sha
from release_bundle import json_bytes
from test_dpwh_release_target_chronology_audit import FIELDS, SCHEMA, PRIVATE, target, inventory, partition
from test_dpwh_release_completion_chronology_cli import OLD_RAW, OLD_REPORT_SHA
from tools.audit_dpwh_release_target_chronology import main as command_main


TOOLS = Path(__file__).resolve().parents[1] / "tools"
COMMAND, OLD = TOOLS/"audit_dpwh_release_target_chronology.py", TOOLS/"audit_dpwh_completion_chronology.py"
ERROR = {"status":"error","error":"invalid_or_unverified_original"}
USAGE = {"status":"error","error":"invalid_arguments"}


class DpwhReleaseTargetChronologyCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = TemporaryDirectory(prefix="synthetic-dpwh-target-cli-")
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)
        cls.member = target("TARGET-ONLY", status="", title='Tagum City "fictional",\r\nculvert', actual=PRIVATE)
        cls.actual = target("ACTUAL-ONLY", end=AFTER, actual=BEFORE)
        cls.equal = target("EQUAL", end=START, actual=AFTER)
        cls.missing = target("MISSING-TARGET", end="", actual=BEFORE)
        cls.outside = target("OUTSIDE", title=PRIVATE+"\r\noutside", actual=PRIVATE)
        cls.outside["source_url"]=PRIVATE
        cls.rows=[cls.outside,cls.member,cls.actual,cls.equal,cls.missing]
        cls.raw=csv_bytes(cls.rows)
        cls.original=cls.root/"original synthetic.csv"
        cls.original.write_bytes(cls.raw)
        cls.selected=[cls.member,cls.actual,cls.equal,cls.missing]
        cls.edition,cls.rid=seal(cls.root,"selected",cls.selected,sha(cls.raw),input_rows=len(cls.rows))
        cls.release_root=cls.edition.parents[1]

    def invoke(self,*args,tool=COMMAND):
        before=inventory(self.root)
        env={k:v for k,v in os.environ.items() if not k.startswith("BANTAY_")}
        env.update(BANTAY_RELEASE_ROOT=str(self.root/"environment-is-not-selected"),
                   BANTAY_DB_PATH=str(self.root/"must-not-create-review.sqlite3"))
        run=subprocess.run([sys.executable,"-I","-B","-S",str(tool),*map(str,args)],
                           cwd=self.root,env=env,capture_output=True,timeout=60)
        self.assertEqual(inventory(self.root),before)
        for forbidden in (os.fsencode(self.root), PRIVATE.encode("ascii"), b"Traceback", b"OUTSIDE"):
            self.assertNotIn(forbidden,run.stdout+run.stderr)
        return run

    def args(self,*,original=None,release_id=None,root=None):
        return ["--original",self.original if original is None else original,
                "--release-root", self.release_root if root is None else root,
                "--release-id",self.rid if release_id is None else release_id]

    def invalid(self,*args,usage=False):
        run=self.invoke(*args)
        self.assertEqual((run.returncode,run.stdout),(2 if usage else 1,b""))
        expected=USAGE if usage else ERROR
        self.assertEqual(json.loads(run.stderr),expected)
        self.assertEqual(run.stderr.replace(b"\r\n",b"\n"),
                         json.dumps(expected,separators=(",",":")).encode("ascii")+b"\n")

    def success(self,*args):
        run=self.invoke(*args)
        self.assertEqual((run.returncode,run.stderr),(0,b""))
        doc=json.loads(run.stdout)
        self.assertEqual((doc["schema"],doc["scope"]),(SCHEMA,"verified_release_projection"))
        partition(self,doc)
        return run,doc

    def make_release(self,name,rows,**kwargs):
        return seal(self.root,name,rows,kwargs.pop("original_sha",sha(self.raw)),
                    input_rows=len(self.rows),**kwargs)

    def test_exact_selected_literal_target_cells_explicit_release_and_not_actual_or_active(self):
        other,other_id=self.make_release("active-other",[self.actual,self.equal])
        self.assertNotEqual(other_id,self.rid)
        (self.release_root/"active.json").write_bytes(json_bytes({"release_id":other_id}))
        run,doc=self.success(*self.args())
        pinned,pinned_doc=self.success(*self.args(),"--expected-sha256",sha(self.raw))
        self.assertEqual((pinned.stdout,pinned_doc),(run.stdout,doc))
        manifest=json.loads((self.edition/"manifest.json").read_bytes())
        self.assertEqual(doc["release"],{
            "release_id":self.rid,"snapshot_id":manifest["snapshot_id"],
            "provenance_sha256":manifest["files"]["data/provenance.json"],
            "projection_sha256":manifest["files"]["data/tagum_dpwh.csv"],
        })
        self.assertEqual(doc["source"],{"sha256":sha(self.raw),"format":"csv"})
        c=doc["coverage"]
        self.assertEqual([c[k] for k in ("source_rows","projection_rows","out_of_scope_ids","assessed_ids",
                                       "lead_ids","no_reversal_ids","unassessed_ids")],[5,4,1,3,1,2,1])
        lead,=doc["leads"]
        self.assertEqual(lead,{"dpwh_contract_id":"TARGET-ONLY","source_csv_row":3,
                               "source_sha256":sha(self.raw),"raw_cells":{f:self.member[f] for f in FIELDS}})
        self.assertEqual(list(lead["raw_cells"]),list(FIELDS))
        self.assertNotIn("actual_end_date",doc["projection_fields"])
        self.assertNotIn("actual_end_date",lead["raw_cells"])
        _,other_doc=self.success(*self.args(release_id=other_id))
        self.assertEqual(other_doc["release"]["release_id"],other_id)
        self.assertEqual((other_doc["coverage"]["assessed_ids"],other_doc["leads"]),(2,[]))

    def test_old_file_and_sealed_actual_command_byte_parity_role_isolation(self):
        old_original=self.root/"frozen-legacy-file.csv"
        old_original.write_bytes(OLD_RAW)
        stock=self.invoke("--original",old_original,tool=OLD)
        self.assertEqual((stock.returncode,stock.stderr),(0,b""))
        self.assertEqual(sha256(stock.stdout.replace(b"\r\n",b"\n")).hexdigest(),OLD_REPORT_SHA)
        self.assertEqual(json.loads(stock.stdout)["scope"],"supplied_file")
        # Exact role isolation in a real sealed edition: target-only row and
        # actual-only row have different evidence and cannot substitute.
        # The target-only source status is blank, so actual route abstains.
        before=self.invoke(*self.args(),tool=OLD)
        self.assertEqual((before.returncode,before.stderr),(0,b""))
        old=json.loads(before.stdout)
        self.assertEqual(old["schema"],"dpwh-release-completion-chronology/v1")
        self.assertEqual([r["dpwh_contract_id"] for r in old["leads"]],["ACTUAL-ONLY","MISSING-TARGET"])
        for lead,row in zip(old["leads"],[self.actual,self.missing],strict=True):
            self.assertEqual(lead["raw_cells"],{k:row[k] for k in
                             ("dpwh_contract_id","title","status","start_date","actual_end_date")})
        _,new=self.success(*self.args())
        self.assertEqual([r["dpwh_contract_id"] for r in new["leads"]],["TARGET-ONLY"])
        after=self.invoke(*self.args(),"--expected-sha256",sha(self.raw),tool=OLD)
        self.assertEqual((after.returncode,after.stderr,after.stdout),(0,b"",before.stdout))
        self.assertEqual(self.invoke("--original",old_original,tool=OLD).stdout,stock.stdout)

    def test_require_explicit_single_safe_local_paths_and_lowercase_digests(self):
        for args in (["--original",self.original],
                     ["--release-root",self.release_root,"--release-id",self.rid],
                     ["--original",self.original,"--release-id",self.rid],
                     ["--original",self.original,"--release-root",self.release_root],
                     [*self.args(),"--original",self.original],
                     [*self.args(),"--release-root",self.release_root],
                     [*self.args(),"--release-id",self.rid],
                     [*self.args(),"--expected-sha256",sha(self.raw),"--expected-sha256",sha(self.raw)],
                     ["--original",self.original,"--release-ro",self.release_root,"--release-id",self.rid],
                     [*self.args(),"--active",PRIVATE]):
            with self.subTest(args=len(args)):
                self.invalid(*args,usage=True)
        for value in ("", "bad", "A"*64, "../"+PRIVATE):
            self.invalid(*self.args(release_id=value),usage=True)
            self.invalid(*self.args(),"--expected-sha256",value,usage=True)
        for path in ("", "-", "https://example.invalid/"+PRIVATE, "file:///private",
                     "//invalid.example/share/source",r"\\invalid.example\share\source",
                     str(self.root/".."/self.root.name/self.original.name)):
            self.invalid(*self.args(original=path),usage=True)
        for path in ("https://example.invalid/"+PRIVATE, "//invalid.example/share/releases",
                     str(self.release_root/".."/self.release_root.name)):
            self.invalid(*self.args(root=path),usage=True)

    def test_gzip_exact_container_repack_wrong_release_pin_and_no_fallback(self):
        compressed=self.root/"exact.csv.gz"
        compressed.write_bytes(gzip.compress(self.raw,mtime=0))
        zipped_id=sha(compressed.read_bytes())
        _,rid=self.make_release("gzip",self.selected,original_sha=zipped_id)
        run,doc=self.success(*self.args(original=compressed,release_id=rid),
                             "--expected-sha256",zipped_id)
        self.assertEqual(doc["source"],{"sha256":zipped_id,"format":"gzip"})
        self.assertEqual([r["dpwh_contract_id"] for r in doc["leads"]],["TARGET-ONLY"])
        renamed=self.root/"byte-exact-copy.txt"
        renamed.write_bytes(compressed.read_bytes())
        alias,_=self.success(*self.args(original=renamed,release_id=rid))
        self.assertEqual(alias.stdout,run.stdout)
        for args in (self.args(original=compressed),self.args(release_id=rid),
                     [*self.args(),"--expected-sha256",zipped_id],
                     [*self.args(original=compressed,release_id=rid),"--expected-sha256",sha(self.raw)],
                     self.args(original=self.root/"not-found.csv"),self.args(release_id="0"*64),
                     self.args(root=self.edition)):
            self.invalid(*args)
        compressed.write_bytes(gzip.compress(self.raw,mtime=2026))
        self.invalid(*self.args(original=compressed,release_id=rid))

    def test_valid_seal_but_unassessed_or_mismatched_is_not_clean_or_leaked(self):
        changed=dict(self.member,target_end_date=AFTER,title=PRIVATE)
        absent=target("ABSENT-RAW",title=PRIVATE)
        _,rid=self.make_release("no-assessed",[changed,self.missing,absent])
        _,doc=self.success(*self.args(release_id=rid))
        self.assertEqual(doc["leads"],[])
        c=doc["coverage"]
        self.assertEqual([c[k] for k in ("projection_rows","assessed_ids","unassessed_ids",
                   "projection_tuple_mismatch_ids","requested_ids_not_present","unbound_projection_ids")],
                   [3,0,1,1,1,2])
        for name,opts in (("missing-provenance",{"omit_provenance":True}),
                          ("missing-projection",{"omit_projection":True}),
                          ("invalid-source-pin",{"original_sha":PRIVATE}),
                          ("wrong-source-pin",{"original_sha":"0"*64})):
            _,rid=self.make_release(name,self.selected,**opts)
            self.invalid(*self.args(release_id=rid))
        edition,rid=self.make_release("damaged-release",self.selected[::-1])
        # Content-identical release installation may return the same seal ID;
        # damage only a demonstrably different synthetic edition.
        self.assertNotEqual(rid,self.rid)
        member=edition/"data/provenance.json"
        member.write_bytes(member.read_bytes()+b" ")
        self.invalid(*self.args(release_id=rid))

    def test_cli_rejects_engine_schema_drift_without_exposing_extra_fields(self):
        # The real verifier is used to obtain a valid report. A transport
        # boundary must still not emit additional cells even if a future
        # producer accidentally returns them.
        genuine=engine.audit_dpwh_release_target_chronology(
            self.original,release_root=self.release_root,release_id=self.rid)
        for kind in ("extra-report","extra-cell","actual-role","false-zero","unsafe-status","invalid-row"):
            damaged=copy.deepcopy(genuine)
            if kind=="extra-report":
                damaged["private"]=PRIVATE
            elif kind=="extra-cell":
                damaged["leads"][0]["raw_cells"]["actual_end_date"]=PRIVATE
            elif kind=="actual-role":
                damaged["projection_fields"]=[*FIELDS[:-1],"actual_end_date"]
            elif kind=="false-zero":
                damaged["coverage"]["assessed_ids"]=0
            elif kind=="unsafe-status":
                damaged["leads"][0]["raw_cells"]["status"]="\ufffd"
            else:
                damaged["leads"][0]["source_csv_row"]=1
            out,err=StringIO(),StringIO()
            with mock.patch.object(engine,"audit_dpwh_release_target_chronology",return_value=damaged), \
                    redirect_stdout(out),redirect_stderr(err):
                result=command_main(list(map(str,self.args())))
            self.assertEqual((result,out.getvalue(),json.loads(err.getvalue())),(1,"",ERROR))
            self.assertNotIn(PRIVATE,err.getvalue())


if __name__=="__main__":
    unittest.main()
