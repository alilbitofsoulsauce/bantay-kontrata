"""Private target-end chronology publication is bound to exact selected source inputs."""
from contextlib import redirect_stderr, redirect_stdout
import copy
import gzip
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import dpwh_release_chronology_fixture as fx
import dpwh_release_target_chronology_audit as target_engine
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology
import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_tender_closing_clock_audit as synthetic


FLAG = "--include-dpwh-release-target-chronology-audit"
KEY = "dpwh_release_target_chronology_audit"
BINDING = "dpwh_release_target_chronology_binding"
OLD_FLAG = "--include-dpwh-release-completion-chronology-audit"
OLD_KEY = "dpwh_release_completion_chronology_audit"
PROVENANCE, PROJECTION = "provenance.json", "tagum_dpwh.csv"
HTML = "Bantay_Kontrata_Dashboard.html"
FIELDS = ("dpwh_contract_id", "title", "status", "start_date", "target_end_date")
OUTSIDE = "PRIVATE_SYNTHETIC_OUTSIDE_SCOPE_RAW_TITLE"
FOREIGN = "UNVERIFIED_INJECTED_DPWH_TITLE"
TITLE = 'Fictional Tagum City, "bridge"\r\nsecond line &amp; project'


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def normalized_sha(path):
    # Independent expectation using exactly the model-input text-digest
    # convention, not the raw sealed projection digest.
    return fx.sha(path.read_text(encoding="utf-8").encode("utf-8"))


class DPWHPrivateTargetChronologyPublisherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory(prefix="synthetic-publish-target-")))
        self.original = self.tmp / "national.csv.gz"
        self.rows = [
            fx.project("SYN-OUT", title=OUTSIDE+"\r\noutside", target=fx.BEFORE),
            fx.project("007", title=TITLE, status="", target=fx.BEFORE, end=fx.AFTER),
            fx.project("7", title="Tagum fictional pumps", status="NA", target=fx.BEFORE, end=fx.BEFORE),
            fx.project("ACTUAL-ONLY", target=fx.AFTER, end=fx.BEFORE),
            fx.project("SYN-EQUAL", target=fx.START, end=fx.AFTER),
            fx.project("SYN-UNKNOWN", target="", end=""),
        ]
        self.raw = gzip.compress(fx.csv_bytes(self.rows), mtime=0)
        self.original.write_bytes(self.raw)
        # Exact source ordinals refer to the national original, not this
        # deliberately reordered projection or the sealed dashboard's rows.
        self.projected = list(reversed(self.rows[1:]))
        self.edition, self.rid = fx.seal(self.tmp, "packet", self.projected, fx.sha(self.raw),
                                         input_rows=len(self.rows), dashboard_projects=[self.rows[0]])
        self.root = self.edition.parents[1]
        self.stage = self.tmp/"curated-input"
        shutil.copytree(self.edition/"data",self.stage)
        self.out = self.tmp/"private-review"
        self.expected = target_engine.audit_dpwh_release_target_chronology(
            self.original,release_root=self.root,release_id=self.rid)
        self.old_report = audit_dpwh_release_completion_chronology(
            self.original,release_root=self.root,release_id=self.rid)
        # Use real Pandas projection normalization/serialization in dataset
        # assembly while substituting only expensive fitting and unrelated XAI
        # construction. Blank and the literal NA become model JSON null;
        # source proof must retain their distinct literal observations.
        self.fit = self.enterContext(patch.object(publisher,"analyze",
                                                   side_effect=lambda _:synthetic.analysis_fixture()))
        self.assemble = self.enterContext(patch.object(publisher,"dashboard_data",side_effect=self.dataset))

    def dataset(self, _, data_dir):
        frame = publisher.pd.read_csv(Path(data_dir)/PROJECTION,dtype={"dpwh_contract_id":str})
        projects = publisher.records(frame)
        for i,row in enumerate(projects):
            row.update(anomaly_score=0.123+i/100,extended_score=0.2,
                       planned_duration_days=180,review=False,feature_vector=[1.0,2.0])
        return {"award":{"records":[{"record_id":"007","anomaly_score":0.85}]},
                "tender":{"records":[{"bid_reference":"7","anomaly_score":0.7}]},
                "projects":projects,
                "dpwh":{"metrics":{"n_flags":0}},
                "model_inputs":bundle.model_inputs(Path(data_dir),publisher.ROOT)}

    @staticmethod
    def run_cli(*args):
        out,err=StringIO(),StringIO()
        with patch.object(sys,"argv",["publish_dashboard.py",*map(str,args)]), \
                redirect_stdout(out),redirect_stderr(err):
            publisher.main()
        return out.getvalue(),err.getvalue()

    def flags(self, flag=FLAG):
        return [flag,"--dpwh-original",self.original,"--dpwh-source-release-root",self.root,
                "--dpwh-source-release-id",self.rid]

    def publish_private(self,dest=None,flag=FLAG):
        return self.run_cli(*self.flags(flag),"--data",self.stage,"--output",self.out if dest is None else dest)

    def expected_binding(self):
        release=self.expected["release"]
        return {"schema":"dpwh-release-target-chronology-binding/v1",
                "source_release_id":release["release_id"],
                "source_snapshot_id":release["snapshot_id"],
                "source_provenance_sha256":release["provenance_sha256"],
                "source_projection_sha256":release["projection_sha256"],
                "model_provenance_text_sha256":normalized_sha(self.stage/PROVENANCE),
                "model_projection_text_sha256":normalized_sha(self.stage/PROJECTION)}

    def assert_unchanged_base(self,candidate,baseline):
        cand=copy.deepcopy(candidate)
        ordinary=copy.deepcopy(baseline)
        for key in (KEY,BINDING,OLD_KEY):
            cand.pop(key,None)
        snap_a,snap_b=cand.pop("snapshot_id"),ordinary.pop("snapshot_id")
        self.assertEqual(cand,ordinary)
        self.assertNotEqual(snap_a,snap_b)
        return snap_a,snap_b

    def test_verified_private_binding_literal_blank_and_na_without_model_rewrite_or_rank_change(self):
        other,other_id=fx.seal(self.tmp,"other",[self.rows[4]],fx.sha(self.raw),input_rows=len(self.rows))
        (self.root/"active.json").write_bytes(bundle.json_bytes({"release_id":other_id}))
        before=files(self.root),files(self.stage),self.original.read_bytes()
        expected_model=self.dataset(None,self.stage)
        self.publish_private()
        private=synthetic.payload(self.out/HTML)
        self.assertEqual(private[KEY],self.expected)
        self.assertEqual(private[BINDING],self.expected_binding())
        self.assertEqual(private["snapshot_id"],synthetic.snapshot({k:v for k,v in private.items() if k!="snapshot_id"}))
        self.assertEqual(private[BINDING]["source_snapshot_id"],bundle.verify_release(self.edition,self.rid)["snapshot_id"])
        self.assertNotEqual(private["snapshot_id"],private[BINDING]["source_snapshot_id"])
        self.assertEqual(private[BINDING]["model_projection_text_sha256"],
                         private["model_inputs"]["data"][PROJECTION])
        self.assertEqual(private[BINDING]["model_provenance_text_sha256"],
                         private["model_inputs"]["data"][PROVENANCE])
        self.assertNotEqual(private[BINDING]["source_projection_sha256"],private[BINDING]["model_projection_text_sha256"])
        leads=private[KEY]["leads"]
        self.assertEqual(leads,[{"dpwh_contract_id":row["dpwh_contract_id"],"source_csv_row":i+2,
                                 "source_sha256":fx.sha(self.raw),"raw_cells":{k:row[k] for k in FIELDS}}
                                for i,row in enumerate(self.rows) if i in (1,2)])
        self.assertEqual(list(leads[0]["raw_cells"]),list(FIELDS))
        self.assertEqual([d["raw_cells"]["status"] for d in leads],["","NA"])
        model={p["dpwh_contract_id"]:p for p in private["projects"]}
        self.assertIsNone(model["007"]["status"])
        self.assertIsNone(model["7"]["status"])
        self.assertEqual([model[k]["planned_duration_days"] for k in ("007","7")],[180,180])
        self.assertEqual(private["projects"],expected_model["projects"])
        self.assertNotIn(OLD_KEY,private)
        self.assertNotIn(OUTSIDE.encode(),(self.out/HTML).read_bytes())
        self.assertEqual((files(self.root),files(self.stage),self.original.read_bytes()),before)
        # Ordinary and existing private actual-completion output stay isolated.
        plain=self.tmp/"ordinary"
        self.run_cli("--data",self.stage,"--output",plain)
        plain_data=synthetic.payload(plain/HTML)
        self.assertNotIn(KEY,plain_data)
        self.assertNotIn(BINDING,plain_data)
        self.assertNotIn(OLD_KEY,plain_data)
        self.assertNotIn(self.rid.encode(),(plain/HTML).read_bytes())
        src_snap,plain_snap=self.assert_unchanged_base(private,plain_data)
        old=self.tmp/"actual-completion"
        self.publish_private(old,flag=OLD_FLAG)
        old_data=synthetic.payload(old/HTML)
        self.assertEqual(old_data[OLD_KEY],self.old_report)
        self.assertEqual([o["dpwh_contract_id"] for o in old_data[OLD_KEY]["leads"]],["ACTUAL-ONLY"])
        self.assertNotIn(KEY,old_data);self.assertNotIn(BINDING,old_data)
        old_snap,_=self.assert_unchanged_base(old_data,plain_data)
        all_files=[files(p) for p in (plain,self.out,old)]
        self.assertTrue(all(set(x)==set(all_files[0]) for x in all_files))
        self.assertEqual(len(all_files[0]),7)
        ranked=[k for k in all_files[0] if k.endswith(".csv")]
        self.assertEqual(len(ranked),5)
        for name in ranked:
            self.assertEqual([x[name] for x in all_files],[all_files[0][name]]*3)
        metrics=[json.loads(x["validation.json"]) for x in all_files]
        self.assertEqual([d.pop("snapshot_id") for d in metrics],[plain_snap,src_snap,old_snap])
        self.assertEqual(metrics,[metrics[0]]*3)
        # Repeating old/default builds with new fresh destinations yields
        # byte-identical output to their first build, not a new schema leak.
        old_again=self.tmp/"actual-completion-again"
        self.publish_private(old_again,flag=OLD_FLAG)
        self.assertEqual(files(old_again),all_files[2])
        self.run_cli("--data",self.stage,"--output",plain)
        self.assertEqual(files(plain),all_files[0])

    def test_flag_and_every_explicit_argument_exactly_once_no_other_audit_or_activation(self):
        groups=[[FLAG],["--dpwh-original",self.original],["--dpwh-source-release-root",self.root],
                ["--dpwh-source-release-id",self.rid],["--data",self.stage],["--output",self.out]]
        args=[v for g in groups for v in g]
        before=files(self.root),files(self.stage)
        for i,group in enumerate(groups):
            for bad in ([v for j,g in enumerate(groups) if i!=j for v in g],args+group):
                with self.subTest(option=group[0],count=len(bad)),self.assertRaises(SystemExit) as error:
                    self.run_cli(*bad)
                self.assertEqual(error.exception.code,2)
        for i,short in enumerate(("--include-dpwh-release-target-chronology","--dpwh-orig",
                                   "--dpwh-source-release-ro","--dpwh-source-release-i","--dat","--out")):
            shortened=[g[:] for g in groups]
            shortened[i][0]=short
            with self.subTest(short=short),self.assertRaises(SystemExit) as error:
                self.run_cli(*(v for g in shortened for v in g))
            self.assertEqual(error.exception.code,2)
        for other in (OLD_FLAG,"--include-award-ntp-contract-end-chronology-audit",
                      "--include-award-ntp-chronology-audit","--include-tender-clock-audit",
                      "--include-tender-line-item-notice-budget-audit"):
            with self.subTest(other=other),self.assertRaises(SystemExit) as error:
                self.run_cli(*args,other)
            self.assertEqual(error.exception.code,2)
        for tail in (["--release-root",self.root],["--release-root",self.root,"--activate"],
                     ["--release-root",self.root,"--activate-existing",self.rid],["--activate"]):
            with self.subTest(tail=tail),self.assertRaises(SystemExit) as error:
                self.run_cli(*args,*tail)
            self.assertEqual(error.exception.code,2)
        self.fit.assert_not_called()
        self.assertFalse(self.out.exists())
        self.assertEqual((files(self.root),files(self.stage)),before)

    def test_explicit_local_path_validation_and_existing_or_protected_destinations(self):
        existing=self.tmp/"existing"
        existing.mkdir()
        (existing/"notes.txt").write_bytes(b"existing reviewer work")
        empty=self.tmp/"empty";empty.mkdir()
        non_dir=self.tmp/"existing-file";non_dir.write_bytes(b"keep")
        before=files(self.root),files(self.stage),files(existing),non_dir.read_bytes()
        for out in (existing,empty,non_dir,self.tmp/"missing-parent"/"out",
                    self.stage/"out",self.root/"out",self.edition/"dashboard"/"out"):
            with self.subTest(output=out),self.assertRaises((ValueError,SystemExit,OSError)):
                self.publish_private(out)
            self.fit.assert_not_called()
            self.assertEqual((files(self.root),files(self.stage),files(existing),non_dir.read_bytes()),before)
        self.assertEqual(list(empty.iterdir()),[])
        for path in ("https://example.invalid/private","//invalid.example/share/source",
                     str(self.tmp/".."/self.tmp.name/self.out.name)):
            with self.subTest(path=path),self.assertRaises((ValueError,SystemExit)):
                self.publish_private(path)
        # Simulate a repository boundary inside scratch rather than risking
        # writing any actual project-owned file if the guard regresses.
        fake_repo=self.tmp/"mock-repo";fake_repo.mkdir()
        shell=publisher._load_dashboard_shell()
        with patch.object(publisher,"ROOT",fake_repo),patch.object(publisher,"_load_dashboard_shell",return_value=shell):
            with self.assertRaises((ValueError,SystemExit)):
                self.publish_private(fake_repo/"private")
        self.assertEqual(list(fake_repo.iterdir()),[])
        # Physical symlink/reparse alias must not circumvent the source-root
        # boundary. CI may lack permission to make a link; all prior controls
        # still ran.
        alias=self.tmp/"root-link"
        try:
            alias.symlink_to(self.root,target_is_directory=True)
        except (OSError,NotImplementedError):
            pass
        else:
            with self.assertRaises((ValueError,SystemExit,OSError)):
                self.publish_private(alias/"new-output")
        self.fit.assert_not_called()
        self.assertEqual((files(self.root),files(self.stage),files(existing),non_dir.read_bytes()),before)

    def test_wrong_container_release_root_or_selected_edition_before_fit(self):
        plain=self.tmp/"same-decoded.csv";plain.write_bytes(gzip.decompress(self.raw))
        recompressed=self.tmp/"repacked.gz";recompressed.write_bytes(gzip.compress(plain.read_bytes(),mtime=2026))
        before=files(self.root)
        for source,root,rid in ((plain,self.root,self.rid),(recompressed,self.root,self.rid),
                                (self.original,self.root,"0"*64),
                                (self.original,self.tmp/"not-an-edition-root",self.rid),
                                (self.original,self.edition,self.rid)):
            with self.subTest(source=source.name,rid=rid),self.assertRaises((ValueError,SystemExit)):
                self.run_cli(FLAG,"--dpwh-original",source,"--dpwh-source-release-root",root,
                             "--dpwh-source-release-id",rid,"--data",self.stage,"--output",self.out)
            self.fit.assert_not_called()
            self.assertFalse(self.out.exists())
        self.assertEqual(files(self.root),before)

    def line_ending_alteration(self,name):
        pristine=(self.stage/name).read_bytes()
        altered=(fx.csv_bytes(self.projected,fields=fx.PROJECTION_FIELDS,newline="\n")
                 if name==PROJECTION else pristine.replace(b"\n",b"\r\n"))
        self.assertNotEqual(pristine,altered)
        self.assertEqual(pristine.decode().replace("\r\n","\n"),altered.decode().replace("\r\n","\n"))
        return pristine,altered

    def test_preflight_and_actual_scoring_copy_raw_bytes_not_just_normalized_model_digest(self):
        before=files(self.root)
        for name in (PROJECTION,PROVENANCE):
            pristine,altered=self.line_ending_alteration(name)
            for point in ("preflight","copy"):
                with self.subTest(name=name,point=point):
                    def copy_files(src,dst):
                        bundle.copy_release_data(src,dst)
                        if point=="copy":
                            (Path(dst)/name).write_bytes(altered)
                    try:
                        if point=="preflight":
                            (self.stage/name).write_bytes(altered)
                        with patch.object(publisher,"copy_release_data",side_effect=copy_files), \
                                self.assertRaises((ValueError,SystemExit)):
                            self.publish_private()
                        self.fit.assert_not_called()
                        self.assertFalse(self.out.exists())
                    finally:
                        (self.stage/name).write_bytes(pristine)
        self.assertEqual(files(self.root),before)

    def test_private_scoring_copy_pinned_after_fit_assembly_and_actual_scratch_render(self):
        before=files(self.root),files(self.stage)
        real_publish=publisher._publish
        for name in (PROVENANCE,PROJECTION):
            _,altered=self.line_ending_alteration(name)
            for point in ("fit","assembly","render"):
                with self.subTest(name=name,point=point):
                    def fit(root):
                        result=synthetic.analysis_fixture()
                        if point=="fit":
                            (Path(root)/name).write_bytes(altered)
                        return result
                    def assemble(analysis,root):
                        dataset=self.dataset(analysis,root)
                        if point=="assembly":
                            (Path(root)/name).write_bytes(altered)
                        return dataset
                    def render(analysis,output,data_dir,shell,**kwargs):
                        result=real_publish(analysis,output,data_dir,shell,**kwargs)
                        if point=="render":
                            self.assertTrue((output/HTML).is_file())
                            (Path(data_dir)/name).write_bytes(altered)
                        return result
                    with patch.object(publisher,"analyze",side_effect=fit) as called, \
                            patch.object(publisher,"dashboard_data",side_effect=assemble), \
                            patch.object(publisher,"_publish",side_effect=render), \
                            self.assertRaises((ValueError,SystemExit)):
                        self.publish_private()
                    called.assert_called_once()
                    self.assertFalse(self.out.exists())
                    self.assertEqual(list(self.tmp.glob(".bantay-private-*")),[])
        self.assertEqual((files(self.root),files(self.stage)),before)

    def test_original_stage_after_exact_copy_not_used_for_model_or_binding(self):
        captured={}
        real_stage=self.stage/PROJECTION
        def copy_then_change(src,dst):
            bundle.copy_release_data(src,dst)
            captured["dst"]=Path(dst)
            (Path(src)/PROJECTION).write_bytes(b"not the scoring input anymore\n")
        def fit(root):
            self.assertEqual(Path(root),captured["dst"])
            self.assertNotEqual(Path(root).resolve(),self.stage.resolve())
            self.assertEqual(fx.sha((Path(root)/PROJECTION).read_bytes()),self.expected["release"]["projection_sha256"])
            self.assertEqual(fx.sha((Path(root)/PROVENANCE).read_bytes()),self.expected["release"]["provenance_sha256"])
            return synthetic.analysis_fixture()
        wanted=self.expected_binding()
        before=files(self.root)
        with patch.object(publisher,"copy_release_data",side_effect=copy_then_change), \
                patch.object(publisher,"analyze",side_effect=fit) as called:
            self.publish_private()
        called.assert_called_once()
        actual=synthetic.payload(self.out/HTML)
        self.assertEqual(actual[KEY],self.expected)
        self.assertEqual(actual[BINDING],wanted)
        self.assertEqual(real_stage.read_bytes(),b"not the scoring input anymore\n")
        self.assertEqual(files(self.root),before)

    def test_reject_report_or_binding_injection_in_every_untrusted_dataset_path(self):
        forged=copy.deepcopy(self.expected)
        forged["leads"][0]["raw_cells"]["title"]=FOREIGN
        binding=self.expected_binding()
        binding["source_snapshot_id"]="0"*64
        for key,value in ((KEY,forged),(BINDING,binding)):
            # A foreign JSON input file does not authorize loading that object.
            (self.stage/(key+".json")).write_bytes(bundle.json_bytes(value))
        ordinary=self.tmp/"ordinary-ignore"
        self.run_cli("--data",self.stage,"--output",ordinary)
        self.assertNotIn(KEY,synthetic.payload(ordinary/HTML))
        self.assertNotIn(BINDING,synthetic.payload(ordinary/HTML))
        self.publish_private()
        self.assertEqual(synthetic.payload(self.out/HTML)[KEY],self.expected)
        self.assertNotIn(FOREIGN.encode(),(self.out/HTML).read_bytes())

        before=files(self.root)
        existing=self.tmp/"prior-output";existing.mkdir()
        (existing/HTML).write_bytes(b"existing reviewer output")
        for field,value in ((KEY,forged),(BINDING,binding)):
            bad={**self.dataset(None,self.stage),field:value}
            with self.subTest(field=field,route="direct-api"),self.assertRaises(ValueError):
                publisher.publish(synthetic.analysis_fixture(),existing,self.stage,dataset=bad)
            self.assertEqual(files(existing),{HTML:b"existing reviewer output"})
            def assemble(analysis,root):
                return {**self.dataset(analysis,root),field:value}
            for name in ("default","private","old-actual","sealed"):
                dest=self.tmp/(name+"-injected-"+field)
                with self.subTest(field=field,route=name),\
                        patch.object(publisher,"dashboard_data",side_effect=assemble),\
                        self.assertRaises((ValueError,SystemExit)):
                    if name=="sealed":
                        publisher.publish_release(self.stage,dest,activate=False)
                    elif name=="private":
                        self.publish_private(dest)
                    elif name=="old-actual":
                        self.publish_private(dest,flag=OLD_FLAG)
                    else:
                        self.run_cli("--data",self.stage,"--output",dest)
                if name=="sealed":
                    self.assertFalse((dest/"active.json").exists())
                    self.assertFalse((dest/"editions").exists() and any((dest/"editions").iterdir()))
                else:
                    self.assertFalse(dest.exists())
            self.assertEqual(files(self.root),before)

    def test_report_envelope_release_and_every_literal_lead_bound_before_fitting(self):
        for variant in ("schema","scope","release","source-snapshot","source-digest",
                        "raw-projection-sha","raw-provenance-sha","source-format","projection-fields",
                        "coverage","ordinal","duplicate","out-of-scope","title","status","start","target"):
            with self.subTest(variant=variant):
                bad=copy.deepcopy(self.expected)
                lead=bad["leads"][0]
                if variant=="schema":bad["schema"]="wrong-schema"
                elif variant=="scope":bad["scope"]="supplied_file"
                elif variant=="release":bad["release"]["release_id"]="0"*64
                elif variant=="source-snapshot":bad["release"]["snapshot_id"]="0"*64
                elif variant=="source-digest":
                    bad["source"]["sha256"]="0"*64
                    for obs in bad["leads"]:obs["source_sha256"]="0"*64
                elif variant=="raw-projection-sha":bad["release"]["projection_sha256"]="0"*64
                elif variant=="raw-provenance-sha":bad["release"]["provenance_sha256"]="0"*64
                elif variant=="source-format":bad["source"]["format"]="unknown"
                elif variant=="projection-fields":bad["projection_fields"]=list(FIELDS)
                elif variant=="coverage":bad["coverage"]["assessed_ids"]+=1
                elif variant=="ordinal":lead["source_csv_row"]=1
                elif variant=="duplicate":
                    other=bad["leads"][1]
                    other["dpwh_contract_id"]=lead["dpwh_contract_id"]
                    other["raw_cells"]=copy.deepcopy(lead["raw_cells"])
                elif variant=="out-of-scope":
                    lead["dpwh_contract_id"]="SYN-OUT"
                    lead["raw_cells"]["dpwh_contract_id"]="SYN-OUT"
                elif variant=="title":lead["raw_cells"]["title"]=FOREIGN
                elif variant=="status":lead["raw_cells"]["status"]="NA"
                elif variant=="start":lead["raw_cells"]["start_date"]=fx.AFTER
                elif variant=="target":lead["raw_cells"]["target_end_date"]="2024-02-28"
                with patch.object(target_engine,"audit_dpwh_release_target_chronology",return_value=bad), \
                        self.assertRaises((ValueError,SystemExit)):
                    self.publish_private()
                self.fit.assert_not_called()
                self.assertFalse(self.out.exists())

    def test_selected_manifest_change_after_actual_report_is_refused_before_fit(self):
        manifest=self.edition/bundle.MANIFEST_NAME
        pristine=manifest.read_bytes()
        real_audit=target_engine.audit_dpwh_release_target_chronology
        calls=[]
        def audit_then_change(*args,**kwargs):
            report=real_audit(*args,**kwargs)
            manifest.write_bytes(pristine+b" ")
            calls.append(True)
            return report
        try:
            with patch.object(target_engine,"audit_dpwh_release_target_chronology",side_effect=audit_then_change), \
                    self.assertRaises((ValueError,SystemExit)):
                self.publish_private()
            self.assertEqual(calls,[True])
            self.fit.assert_not_called()
            self.assertFalse(self.out.exists())
            self.assertEqual(manifest.read_bytes(),pristine+b" ")
        finally:
            manifest.write_bytes(pristine)

    def test_modern_project_identity_set_and_model_binding_cannot_be_substituted(self):
        variants=("lead-missing","nonlead-missing","foreign","duplicate","numeric","normalized",
                  "legacy-only","empty-modern","wrong-projection-model-sha","missing-provenance-model-sha",
                  "wrong-model-descriptor","existing-actual-report","existing-award-report","projects-object","malformed-project")
        for variant in variants:
            with self.subTest(variant=variant):
                def assemble(analysis,root):
                    dataset=self.dataset(analysis,root)
                    projects=dataset["projects"]
                    index=next(i for i,p in enumerate(projects) if p["dpwh_contract_id"]=="007")
                    if variant=="lead-missing":projects.pop(index)
                    elif variant=="nonlead-missing":projects.pop(next(i for i,p in enumerate(projects)
                                                                    if p["dpwh_contract_id"]=="SYN-EQUAL"))
                    elif variant=="foreign":projects.append({**projects[index],"dpwh_contract_id":"NEW-ID"})
                    elif variant=="duplicate":projects.append(copy.deepcopy(projects[index]))
                    elif variant=="numeric":projects[index]["dpwh_contract_id"]=7
                    elif variant=="normalized":projects[index]["dpwh_contract_id"]="7"
                    elif variant=="legacy-only":dataset["dpwh"]["records"]=dataset.pop("projects")
                    elif variant=="empty-modern":
                        dataset["dpwh"]["records"]=projects
                        dataset["projects"]=[]
                    elif variant=="wrong-projection-model-sha":dataset["model_inputs"]["data"][PROJECTION]="0"*64
                    elif variant=="missing-provenance-model-sha":dataset["model_inputs"]["data"].pop(PROVENANCE)
                    elif variant=="wrong-model-descriptor":dataset["model_inputs"]["schema"]="not-a-model-descriptor"
                    elif variant=="existing-actual-report":dataset[OLD_KEY]=self.old_report
                    elif variant=="existing-award-report":dataset["award_ntp_contract_end_chronology_audit"]={}
                    elif variant=="projects-object":dataset["projects"]={"rows":projects}
                    else:projects[index]=None
                    return dataset
                with patch.object(publisher,"dashboard_data",side_effect=assemble),self.assertRaises((ValueError,SystemExit)):
                    self.publish_private()
                self.assertFalse(self.out.exists())
        # Model-row order and the separate model context need not mirror raw
        # source text. Keep both typed exact IDs and source-literal report.
        def reordered(analysis,root):
            dataset=self.dataset(analysis,root)
            dataset["projects"].reverse()
            dataset["dpwh"]["records"]=[copy.deepcopy(dataset["projects"][0])]
            dataset["projects"][0]["title"]="MODEL DISPLAY CONTEXT"
            return dataset
        with patch.object(publisher,"dashboard_data",side_effect=reordered):
            self.publish_private()
        actual=synthetic.payload(self.out/HTML)
        self.assertEqual(actual[KEY],self.expected)
        self.assertEqual(actual["projects"][0]["title"],"MODEL DISPLAY CONTEXT")
        self.assertEqual(actual[BINDING],self.expected_binding())

    def test_incomplete_render_and_late_exclusive_destination_never_replace_prior_output(self):
        def partial(analysis,output,data_dir,shell,**kwargs):
            (Path(output)/HTML).write_bytes(b"incomplete scratch output")
            raise OSError("synthetic write failure")
        with patch.object(publisher,"_publish",side_effect=partial),self.assertRaises(OSError):
            self.publish_private()
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.tmp.glob(".bantay-private-*")),[])
        def reserved(_):
            self.out.mkdir()
            (self.out/"reviewer.txt").write_bytes(b"another reviewer owns this destination")
            return synthetic.analysis_fixture()
        with patch.object(publisher,"analyze",side_effect=reserved),self.assertRaises((ValueError,SystemExit,OSError)):
            self.publish_private()
        self.assertEqual(files(self.out),{"reviewer.txt":b"another reviewer owns this destination"})
        self.assertEqual(list(self.tmp.glob(".bantay-private-*")),[])

    def test_zero_leads_can_be_assessed_nonreversal_or_entirely_unassessed(self):
        for target,assessed,unassessed in ((fx.START,1,0),("",0,1)):
            with self.subTest(target=target):
                self.projected=[fx.project("SYN-SAME",status="",target=target)]
                data=fx.csv_bytes(self.projected)
                self.original=self.tmp/f"raw-{assessed}.csv"
                self.original.write_bytes(data)
                self.edition,self.rid=fx.seal(self.tmp,f"zero-{assessed}",self.projected,fx.sha(data))
                self.stage=self.tmp/f"stage-{assessed}"
                shutil.copytree(self.edition/"data",self.stage)
                self.expected=target_engine.audit_dpwh_release_target_chronology(
                    self.original,release_root=self.root,release_id=self.rid)
                dest=self.tmp/f"private-{assessed}"
                self.publish_private(dest)
                doc=synthetic.payload(dest/HTML)
                self.assertEqual(doc[KEY],self.expected)
                self.assertEqual(doc[KEY]["leads"],[])
                c=doc[KEY]["coverage"]
                self.assertEqual((c["projection_rows"],c["assessed_ids"],c["no_reversal_ids"],
                                  c["unassessed_ids"],c["unbound_projection_ids"]),(1,assessed,assessed,unassessed,0))
                self.assertEqual(doc[BINDING],self.expected_binding())


if __name__=="__main__":
    unittest.main()
