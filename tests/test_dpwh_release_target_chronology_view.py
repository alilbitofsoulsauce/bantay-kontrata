"""Private release-bound DPWH target-date evidence in the shipped reviewer UI.

Synthetic original containers, real installed release seals, actual target and
actual-end audit engines, publisher binding, and production CSV-to-JSON
inference. The Node harness executes the shipped queue, reader, inspector,
navigation and print functions; unrelated map/model drawing is stubbed.
"""
import gzip
import itertools
import json
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import unittest

import pandas as pd

import dpwh_release_chronology_fixture as fx
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology
from dpwh_release_target_chronology_audit import audit_dpwh_release_target_chronology
import publish_dashboard as publisher
from release_bundle import json_bytes, model_inputs

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
FEATURE = "dpwh_release_target_chronology_audit"
BINDING = "dpwh_release_target_chronology_binding"
ACTUAL = "dpwh_release_completion_chronology_audit"
TARGET_FIELDS = ("dpwh_contract_id", "title", "status", "start_date", "target_end_date")


HARNESS = r"""
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const html=fs.readFileSync(process.argv[2],"utf8");
const workflow=fs.readFileSync(require("node:path").join(require("node:path").dirname(process.argv[2]),"review_workflow.js"),"utf8");
const savedStart=workflow.indexOf("function openSavedReview("),savedEnd=workflow.indexOf("function sortedReviews(",savedStart);
const rosterStart=workflow.indexOf("const recordsForReviewKind ="),rosterEnd=workflow.indexOf("const reviewRecords =",rosterStart);
assert(savedStart>=0&&savedEnd>savedStart&&rosterStart>=0&&rosterEnd>rosterStart);
const savedOpen=workflow.slice(rosterStart,rosterEnd)+"\n"+workflow.slice(savedStart,savedEnd);
function part(a,b){
 const i=html.indexOf(a),j=html.indexOf(b,i+a.length);assert(i>=0&&j>i,a+" -> "+b);return html.slice(i,j);
}
const parts=[
 part("const DPWH_SCORE_UNAVAILABLE","const recordMaps"),
 part("let explicitPrint = null;","function evidenceSource("),
 part("function exactDpwhProjectLink(","function evidenceTime("),
 part("function requestPrint(","/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET"),
 part("function jumpToRecord(","const COMPARATOR_GROUPS"),
 part("function selectTab(","tabs.forEach("),
 part("function resetDpwhFilters(","const CHOROPLETH_PALETTES"),savedOpen
].join("\n");
const F="dpwh_release_target_chronology_audit", B="dpwh_release_target_chronology_binding",
 A="dpwh_release_completion_chronology_audit",D="dpwhTargetChronology", clone=structuredClone;
const decode=s=>String(s??"").replaceAll("&lt;","<").replaceAll("&gt;",">").replaceAll("&amp;","&");
const all=e=>[e,...(e.children||[]).flatMap(all)];
const cls=(e,k)=>String(e.className||"").split(/\s+/).includes(k);
const cards=(e,role="target")=>all(e).filter(x=>cls(x,role==="target"?"dpwh-target-chronology-card":"dpwh-chronology-card"));
function world(input,demo=false){
 const data=clone(input), map=new Map(),events=new Map();
 const document={activeElement:null,createElement:t=>make(t),getElementById:k=>id(k)};
 let body;
 function make(tag,value="",className=""){
  let literal=String(value);
  const e={tag,className,children:[],dataset:{},attrs:{},hidden:false,disabled:false,checked:false,value:"",parentElement:null,
   append(...items){for(let x of items){if(typeof x==="string")x=make("#text",x);x.parentElement=this;this.children.push(x);}},
   appendChild(x){this.append(x);return x;},
   replaceChildren(...items){this.textContent="";this.append(...items);},
   remove(){if(this.parentElement){const p=this.parentElement;p.children=p.children.filter(x=>x!==this);this.parentElement=null;}},
   setAttribute(k,v){this.attrs[k]=String(v);},getAttribute(k){return this.attrs[k]??null;},
   contains(x){return all(this).includes(x);},
   closest(q){for(let e=this;e;e=e.parentElement){if(q==="[hidden]"&&e.hidden)return e;if(q[0]==="."&&cls(e,q.slice(1)))return e;}return null;},
   get classList(){return {contains:k=>cls(this,k),add:k=>{this.className+=" "+k;}};},
   querySelector(q){if(q.startsWith("option"))return this.option??=make("option");
    return all(this).find(x=>q[0]==="."?cls(x,q.slice(1)):q[0]==="#"?x.id===q.slice(1):x.tag===q)||null;},
   querySelectorAll(q){return all(this).slice(1).filter(x=>q==="*"|| (q[0]==="."?cls(x,q.slice(1)):x.tag===q));},
   focus(){document.activeElement=this;},scrollIntoView(){},addEventListener(k,cb){this["on"+k]=cb;},
   get textContent(){return literal+this.children.map(x=>x.textContent).join("");},
   set textContent(s){literal=String(s??"");for(const c of this.children)c.parentElement=null;this.children=[];},
   get isConnected(){return body===this||Boolean(this.parentElement?.isConnected);}
  };
  return e;
 }
 body=make("body");
 function id(k){
  if(!map.has(k)){
   const e=make("div");e.id=k;e.value=k==="dpwhSort"?"recent":"";
   if(["evidence","saved","awards","tenders",D+"Controls","dpwhChronologyControls"].includes(k))e.hidden=true;
   map.set(k,e);
   const parent=k==="awardInspector"?id("awards"):k==="tenderInspector"?id("tenders"):
     (k.startsWith("dpwh")&&!k.endsWith("tab")?id("infrastructure"):body);
   parent.append(e);
  }return map.get(k);
 }
 const node=(tag,s="",c="")=>make(tag,decode(s),c);
 const addCell=(p,s,c="")=>{const n=node("td",s,c);p.append(n);return n;};
 let printer=null,prints=0,other=null;
 const tabs=["infrastructure","saved","awards","tenders","evidence"].map(section=>{
  const t=id(section+"-tab");t.dataset.section=section;t.setAttribute("aria-selected",String(section==="infrastructure"));return t;
 });
 const legacy=data.projects?.length?data.projects:data.dpwh?.records??[];
 const recordMaps={dpwh:new Map(legacy.map(x=>[x.dpwh_contract_id,x])),
   award:new Map(data.award.records.map(x=>[x.record_id,x])),tender:new Map(data.tender.records.map(x=>[x.bid_reference,x]))};
 const noop=()=>{};
 const projectState={page:0,selected:"007"};
 const reviewViews={dpwh:{state:projectState,key:"dpwh_contract_id",tabId:"infrastructure-tab",inspector:"dpwhInspector",filter:()=>scope.projectFilter()},
  award:{state:{},key:"record_id",tabId:"awards-tab",inspector:"awardInspector",filter:()=>data.award.records},
  tender:{state:{},key:"bid_reference",tabId:"tenders-tab",inspector:"tenderInspector",filter:()=>data.tender.records}};
 const reviewRecords=new Map();for(const [kind,records] of Object.entries(recordMaps))for(const [key,d] of records)reviewRecords.set(kind+":"+key,{kind,d});
 // A synthetic review editor still owns the exact typed row and attached
 // summary/form refs created by the real drawCaseReview contract.
 const reviewPanel=(p,kind,d)=>{
   const key=kind+":"+d[reviewViews[kind].key];
   const panel=node("details","","review-entry"),summary=node("summary","Review "+key),form=node("form");
   panel.open=false;panel.dataset.reviewCaseKey=key;panel.reviewCaseRecord=d;
   panel.reviewCaseSummary=summary;panel.reviewCaseForm=form;
   panel.append(summary,form);p.append(panel);
 };
 const scope={data,document,id,node,addCell,tabs,recordMaps,reviewRecords,reviewViews,publicReviewDemo:demo,selectedEvidence:null,
  projectState,projectPageSize:10,polygons:[],URL,structuredClone,
  signed:String,money:{format:String},number:{format:String},pct:String,numOr:(v,b)=>v??b,
  clean:v=>String(v??"").toLowerCase(),matchesReviewStatus:()=>true,pageText:()=>"",
  paintQueueStatuses:noop,drawMap:noop,reviewKey:(k,d)=>k+":"+d[reviewViews[k].key],drawCaseReview:reviewPanel,
  externalLink:(s,u)=>{const a=node("a",s);a.href=u;return a;},
  factBlock:rows=>node("dl",rows.map(r=>r.slice(0,2).join(":")).join(" ")),
  drawCaseHeading:(p,k,d,title)=>p.append(node("h2",title,"case-heading")),
  drawCaseActions:(p,k,d,cb)=>{const b=node("button","Print");p.append(b);printer=cb;},
  GUARDRAIL_TEXT:"Model score is a screening signal",drawDualForestCard:(p)=>p.append(node("p","Computed model context")),
  drawVerificationAndStatutory:noop,drawWaterfallSection:noop,drawFourModeAttribution:noop,
  drawRecourseAndWhatIf:noop,drawPeerComparators:noop,
  populatePrintDossier:(k,d,m,t,sub,facts)=>id("printDossier").replaceChildren(node("h1","Computed brief"),node("h2",t),scope.factBlock(facts)),
  renderSavedReviews:noop,resetReviewFilters:noop,drawTimeline:noop,showReviewCase:noop,showReviewQueue:noop,
  renderReview:(k,r)=>{other={kind:k,id:r};reviewViews[k].state.selected=r;const p=id(reviewViews[k].inspector);p.replaceChildren();reviewPanel(p,k,recordMaps[k].get(r));},reviewPageSize:10,
  window:{addEventListener:(k,v)=>events.set(k,v),print:()=>prints++,scrollTo:noop}};
 vm.createContext(scope);vm.runInContext(parts,scope);const run=s=>vm.runInContext(s,scope);
 const frozen=JSON.stringify(data);function render(){run("renderProjects()");}render();assert.equal(JSON.stringify(data),frozen);
 return {data,scope,id,run,render,document,tabs,other:()=>other,options:()=>Array.from(run("projectFilter()"),r=>r.dpwh_contract_id),
  choose(k){scope.projectState.selected=k;render();},only(b=true){id(D+"Only").checked=b;render();},
  tab(section,skip=false){scope.selectTab(id(section+"-tab"),false,{skipInfrastructureRender:skip});},
  jump(kind,key){scope.jumpToRecord(kind,key);},openSaved(key){scope.openSavedReview(key);},print(){assert.equal(typeof printer,"function");scope.requestPrint(printer);assert(prints);},
  before(){events.get("beforeprint")();return id("printDossier");},
  after(){events.get("afterprint")();},inspector:()=>id("dpwhInspector")};
}
const primary=fixtures.primary, r=primary[F], first=r.leads.find(l=>l.dpwh_contract_id==="007");
const fields=["dpwh_contract_id","title","status","start_date","target_end_date"];
const verify=(root,report,lead)=>{
 const list=cards(root);assert.equal(list.length,1);const c=list[0],copy=c.textContent;
 assert.match(copy,/Recorded target end precedes recorded start/);
 assert.match(copy,/source discrepancy|source-cell|source comparison/i);
 assert.match(copy,/revised|approved schedules|extensions/i);
 assert.doesNotMatch(copy,/confirmed (?:corruption|delay|wrongdoing)|Recorded actual end precedes/i);
 const raw=all(c).find(e=>cls(e,"dpwh-target-chronology-cells"));assert(raw);
 assert.equal(raw.children.length,10);const pairs=[];
 for(let i=0;i<5;i++){assert.equal(raw.children[i*2].tag,"dt");assert.equal(raw.children[i*2+1].tag,"dd");pairs.push(raw.children[i*2+1].textContent);}
 assert.deepEqual(pairs,fields.map(k=>lead.raw_cells[k]));
 if(lead.raw_cells.status==="")assert.match(raw.children[4].textContent,/empty/i);
 assert.match(raw.children[8].textContent,/target/i);assert.doesNotMatch(raw.children[8].textContent,/actual/i);
 const source=all(c).find(e=>cls(e,"dpwh-target-chronology-source"));assert(source);
 const idx=source.children.findIndex(x=>x.tag==="dt"&&/logical.*(?:row|record)/i.test(x.textContent));
 assert(idx>=0);assert.equal(source.children[idx+1].textContent,String(lead.source_csv_row));
 for(const token of [...Object.values(report.release),...Object.values(report.source)])assert(copy.includes(token),"exact source metadata "+token);
 assert(!all(c).some(e=>["a","img","script","textarea"].includes(e.tag)||cls(e,"source-locator-save")),"no invented target links/locator/raw HTML");
 assert(!copy.includes("OUTSIDE RAW ONLY"));assert(!copy.includes("AWARD COLLISION"));assert(!copy.includes("TENDER COLLISION"));
};
const noTarget=(root,report=r)=>{
 assert.equal(cards(root).length,0);assert.doesNotMatch(root.textContent,/Recorded target end precedes recorded start|Source target chronology evidence/i);
 // The caller may intentionally display the separate actual-end audit of the same release;
 // its release digest is checked separately rather than forbidden universally.
 assert(!all(root).some(e=>cls(e,"dpwh-target-chronology-source")));
 if(!cards(root,"actual").length)for(const token of [...Object.values(report.release),report.source.sha256])assert(!root.textContent.includes(token));
};
"""


@unittest.skipUnless(NODE, "Node.js required for shipped dashboard JavaScript")
class DPWHReleaseTargetChronologyViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory(prefix="synthetic-target-chronology-view-")
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)
        cls.fixtures = {}

        def fixture(name, raw, projected, *, optional=("type_of_work", "source_url"),
                    compressed=False, actual=True, scored=False):
            source_fields = tuple(f for f in fx.FIELDS if f not in ("type_of_work", "source_url") or f in optional)
            projection_fields = tuple(f for f in fx.PROJECTION_FIELDS if f not in ("type_of_work", "source_url") or f in optional)
            original = cls.root / (name + ".csv")
            content = fx.csv_bytes(raw, fields=source_fields)
            if compressed:
                content = gzip.compress(content, mtime=0)
            original.write_bytes(content)
            edition, rid = fx.seal(cls.root, name, projected, fx.sha(content), input_rows=len(raw),
                                   projection_bytes=fx.csv_bytes(projected, fields=projection_fields))
            kwargs = dict(release_root=edition.parents[1], release_id=rid)
            report = audit_dpwh_release_target_chronology(original, **kwargs)
            inputs = edition / "data"
            # Real publisher binding and the identical source CSV parser + record
            # JSON conversion used by analyze() / the actual model view.
            binding, exact_ids = publisher._target_scoring_binding(inputs, report)
            assert exact_ids == {row["dpwh_contract_id"] for row in projected}
            frame = pd.read_csv(inputs / "tagum_dpwh.csv", dtype={"dpwh_contract_id": str})
            rows = publisher.records(frame)
            if scored:
                row = next(x for x in rows if x["dpwh_contract_id"] == "007")
                row.update(anomaly_score=.8, extended_score=.71, review=True, extended_review=True,
                           feature_vector=[.1]*5, tree_path_length=1.5, tree_shap=[-.1]*5,
                           local_diffi=[.2]*5, exiffi=[.2]*5)
            model = {"records": []}
            if scored:
                model.update(features=["f"+str(i) for i in range(5)],
                             cutoffs={"Isolation Forest":.5,"Extended Isolation Forest":.5},
                             tree_base=1.5,path_c=1.1)
            payload = {FEATURE:report, BINDING:binding, "model_inputs":model_inputs(inputs, ROOT),
                       "projects":rows, "dpwh":model,
                       "award":{"records":[{"record_id":"007","title":"AWARD COLLISION"}]},
                       "tender":{"records":[{"bid_reference":"007","title":"TENDER COLLISION"}]}}
            payload["snapshot_id"] = fx.sha(json_bytes(payload).rstrip(b"\n"))
            cls.fixtures[name] = payload
            if actual:
                cls.fixtures[name+"-actual"] = audit_dpwh_release_completion_chronology(original, **kwargs)
            return report, rows

        def p(key, target=fx.BEFORE, **kw):
            return fx.project(key, target=target, **kw)

        a = p("007", title='Literal &amp; <img> "one",\r\nsecond line 🏗', status="", end=fx.AFTER)
        b = p("7", title="Distinct contract seven", status="NA", end="")
        both = p("BOTH",title="Two separate date comparisons", end=fx.BEFORE)
        ongoing = p("ONGOING",status="Ongoing",end="malformed actual")
        old = p("ACTUAL-ONLY", target=fx.AFTER)
        equal = p("EQUAL",target=fx.START,end=fx.START)
        partial = p("INCOMPLETE",target="",end="")
        duplicate = p("DUPLICATE")
        mismatch = p("MISMATCH",title="Mismatched original")
        absent = p("ABSENT")
        outside = p("OUT",title="OUTSIDE RAW ONLY")
        raw = [outside,a,b,both,ongoing,old,equal,partial,duplicate,dict(duplicate,title="Rival"),mismatch]
        projected = [absent, dict(mismatch,title="Different projected title"),duplicate,partial,equal,old,ongoing,both,b,a]
        r, rows = fixture("primary",raw,projected,compressed=True,scored=True)
        assert [(l["dpwh_contract_id"],l["source_csv_row"]) for l in r["leads"]] == [("007",3),("7",4),("BOTH",5),("ONGOING",6)]
        assert [row["status"] for row in rows if row["dpwh_contract_id"] in ("007","7")] == [None,None]
        assert cls.fixtures["primary"]["snapshot_id"] != r["release"]["snapshot_id"]

        q = p("NO-REVERSAL",target=fx.AFTER)
        fixture("zero",[q],[q],actual=False)
        q = p("UNKNOWN-DATE",target="",end=fx.BEFORE)
        fixture("unassessed",[q],[q],actual=False)
        q = p("BAD-TUPLE")
        fixture("unbound",[q],[dict(q,target_end_date=fx.AFTER)],actual=False)
        fixture("empty",[],[],actual=False)
        numeric = [p("N-1",title="0012",status="01"),p("N-2",title="17.5",status="42")]
        _, numeric_rows = fixture("numeric",numeric,numeric,actual=False)
        assert numeric_rows[0]["title"] == 12.0 and numeric_rows[0]["status"] == 1
        bools = [p("BOOL-1",status="True"),p("BOOL-2",status="False")]
        _, bool_rows = fixture("boolean",bools,bools,actual=False)
        assert bool_rows[0]["status"] is True
        # Legitimate literal status categories, malformed display cells, strict
        # dates and target/actual role independence across genuine reports.
        statuses = ["","NA","Unknown","Completed","completed","Completed ","Cancelled","Ongoing",
                    " \t ", "literal &amp; \r\n contextual", "x"*256,"🏗"*256,
                    "x"*257,"x\u200b", "\ufffd", "valid\x00malformed", "𑂽"]
        dates = [fx.BEFORE,fx.START,fx.AFTER,"0001-01-01","9999-12-31","2023-02-29","2024-3-01",
                 "", "2024-03-01\x00invalid", "2024-03-01T00:00:00"]
        matrix = []
        for i,(status,target,start) in enumerate(itertools.product(statuses,dates,dates[1:5])):
            matrix.append(p(f"M-{i:04}",target=target,status=status,start=start,
                            end=dates[i%len(dates)]))
        for i,title in enumerate(("x"," ", "NULL","N/A","valid\x00tail","x\u200b",
                                  "x\ufffd","a"*4096,"a"*4097,"🏗"*4096,"🏗"*4097)):
            matrix.append(p(f"TITLE-{i}",title=title))
        random.Random(21).shuffle(matrix)
        for i, optional in enumerate(((),("type_of_work",),("source_url",),("type_of_work","source_url"))):
            report, normalized = fixture("matrix-"+str(i),matrix,list(reversed(matrix)),optional=optional,compressed=bool(i%2),actual=False)
            literal_by_id = {row["dpwh_contract_id"]:row for row in matrix}
            withheld = [row for row in normalized if "\x00" in literal_by_id[row["dpwh_contract_id"]]["status"]
                         ]
            assert withheld, "raw unsafe status fixture present irrespective of CSV inference"
            assert not {row["dpwh_contract_id"] for row in withheld} & {lead["dpwh_contract_id"] for lead in report["leads"]}

    def js(self, body):
        program = "const fixtures=" + json.dumps(self.fixtures, ensure_ascii=True) + ";\n" + HARNESS + body
        result = subprocess.run([NODE, "-", str(ROOT / "dashboard_template.html")],
                                input=program,cwd=ROOT,encoding="utf-8",capture_output=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_filtered_queue_and_exact_raw_cells_in_scored_unscored_print(self):
        self.js(r"""
const w=world(primary);assert.equal(w.id(D+"Controls").hidden,false);assert.equal(w.id(D+"Only").disabled,false);
w.only();assert.deepEqual(w.options().sort(),["007","7","BOTH","ONGOING"]);
assert.match(w.id("dpwhTable").textContent,/Recorded target end before start/);
assert.match(w.id("dpwhTable").textContent,/Not scored/);
for(const lead of r.leads){
 w.choose(lead.dpwh_contract_id);verify(w.inspector(),r,lead);w.print();verify(w.before(),r,lead);
 if(lead.dpwh_contract_id==="007"){
  assert.match(w.inspector().textContent,/Computed model context/);assert.match(w.before().textContent,/Computed brief/);
 }else assert.match(w.before().textContent,/DPWH source brief/);
 const source=all(cards(w.before())[0]).find(e=>cls(e,"dpwh-target-chronology-source"));
 const v=source.children.findIndex(e=>e.tag==="dt"&&/Viewing dashboard snapshot ID/.test(e.textContent));
 const src=source.children.findIndex(e=>e.tag==="dt"&&/Source release.*dashboard snapshot ID/.test(e.textContent));
 assert(v>=0&&src>=0);assert.equal(source.children[v+1].textContent,primary.snapshot_id);assert.equal(source.children[src+1].textContent,r.release.snapshot_id);assert.notEqual(primary.snapshot_id,r.release.snapshot_id);
 assert.equal(cards(w.before(),"actual").length,0);w.after();assert.equal(w.id("printDossier").textContent,"");
}
w.only(false);
for(const other of ["EQUAL","INCOMPLETE","MISMATCH","DUPLICATE","ABSENT","ACTUAL-ONLY"]){
 w.choose(other);noTarget(w.inspector());assert.match(w.inspector().textContent,/does not say whether this particular contract was assessed/i);
 w.print();noTarget(w.before());w.after();
}
assert(!w.id("dpwhTable").textContent.includes("OUTSIDE RAW ONLY"));
""")

    def test_actual_only_and_target_only_remain_distinct(self):
        self.js(r"""
const actualReport=fixtures["primary-actual"], old=clone(primary);
delete old[F];delete old[B];old[A]=actualReport;
for(const k of ["ACTUAL-ONLY","BOTH"]){
 const w=world(old);w.choose(k);assert.equal(cards(w.inspector(),"actual").length,1);
 noTarget(w.inspector());assert(w.id(D+"Controls").hidden);
 assert.match(cards(w.inspector(),"actual")[0].textContent,/Recorded actual end precedes recorded start/);
}
const combined=clone(primary);combined[A]=actualReport;
const w=world(combined);assert.equal(w.run("dpwhTargetChronologyView()"),null);
assert(w.id(D+"Only").disabled);w.choose("ACTUAL-ONLY");noTarget(w.inspector());
assert.equal(cards(w.inspector(),"actual").length,1);
const target=world(primary);target.choose("ACTUAL-ONLY");noTarget(target.inspector());
target.choose("BOTH");verify(target.inspector(),r,r.leads.find(x=>x.dpwh_contract_id==="BOTH"));
assert.equal(cards(target.inspector(),"actual").length,0);
""")

    def test_publisher_binding_and_report_shape_refuse_mismatches_and_impossible_coverage(self):
        self.js(r"""
const mutations=[
 d=>d[F].schema="dpwh-release-completion-chronology/v1",d=>d[F].scope="supplied_file",
 d=>d[F].release.release_id="a".repeat(64),d=>d[F].release.snapshot_id="b".repeat(64),
 d=>d[F].release.projection_sha256="0".repeat(64),d=>d[F].release.provenance_sha256="0".repeat(64),
 d=>d[F].source.format="zip",d=>d[F].source.sha256="0".repeat(64),
 d=>d[F].projection_fields[4]="actual_end_date",d=>d[F].projection_fields.reverse(),
 d=>d[F].limitations[0]="forged",d=>d[F].reviewer_check="verdict",
 d=>d[F].leads[0].source_csv_row=1,d=>d[F].leads[0].source_csv_row=d[F].coverage.source_rows+2,
 d=>d[F].leads[0].source_sha256="0".repeat(64),d=>d[F].leads[0].raw_cells.dpwh_contract_id="7",
 d=>d[F].leads[0].dpwh_contract_id="7",d=>d[F].leads[0].raw_cells.title+="changed",
 d=>d[F].leads[0].raw_cells.target_end_date=d[F].leads[0].raw_cells.start_date,
 d=>d[F].leads[0].raw_cells.actual_end_date="2024-02-29",d=>delete d[F].leads[0].raw_cells.target_end_date,
 d=>d[F].leads[0].raw_cells.status="bad\u0000status",d=>d[F].leads[0].raw_cells.status="x".repeat(257),
 d=>d[F].leads[0].raw_cells.start_date="2024-02-30",d=>d[F].leads.reverse(),
 d=>d[F].coverage.source_rows++,d=>d[F].coverage.projection_rows++,d=>d[F].coverage.assessed_ids--,
 d=>d[F].coverage.lead_ids++,d=>d[F].coverage.ambiguous_ids=-1,d=>d[F].coverage.unassessed_ids=true,
 d=>d[F].coverage.duplicate_rows=0,d=>d[F].coverage.unbound_projection_ids++,
 d=>d[B].schema="other",d=>delete d[B].source_snapshot_id,d=>d[B].other="extra",
 d=>d[B].source_release_id="0".repeat(64),d=>d[B].source_snapshot_id="0".repeat(64),
 d=>d[B].source_provenance_sha256="0".repeat(64),d=>d[B].source_projection_sha256="0".repeat(64),
 d=>d[B].model_provenance_text_sha256="0".repeat(64),d=>d[B].model_projection_text_sha256="0".repeat(64),
 d=>d.model_inputs.data["tagum_dpwh.csv"]="0".repeat(64),d=>d.model_inputs.data["provenance.json"]="0".repeat(64),
 d=>d.model_inputs.schema="old",d=>delete d.model_inputs,d=>delete d[B],d=>delete d[F],d=>d.snapshot_id="old",
 d=>d.projects.find(x=>x.dpwh_contract_id==="007").title="other",
 d=>d.projects.find(x=>x.dpwh_contract_id==="007").target_end_date="2024-03-02",
 d=>d.projects.find(x=>x.dpwh_contract_id==="ONGOING").status="Completed",
 d=>d.projects.find(x=>x.dpwh_contract_id==="007").dpwh_contract_id="NOT-007",
 d=>d.projects.find(x=>x.dpwh_contract_id==="007").dpwh_contract_id=7,
];
for(const [i,mutate] of mutations.entries()){
 const d=clone(primary);mutate(d);const w=world(d);
 assert.equal(w.run("dpwhTargetChronologyView()"),null,"invalid case "+i);
 assert(w.id(D+"Only").disabled,"invalid filter "+i);assert.match(w.id(D+"Status").textContent,/unavailable|could not be validated/i);
 w.only();assert(!w.id(D+"Only").checked);assert.equal(w.options().length,d.projects.filter(x=>typeof x.dpwh_contract_id==="string").length);
 noTarget(w.inspector());w.print();noTarget(w.before());w.after();
}
const impossible=clone(fixtures.numeric);impossible[F].leads.pop();impossible[F].coverage.lead_ids--;impossible[F].coverage.no_reversal_ids++;
assert.equal(world(impossible).run("dpwhTargetChronologyView()"),null,"balanced invented nonreversal");
for(const mode of ["duplicate","orphan","legacy","empty"]){
 const d=clone(primary);
 if(mode==="duplicate")d.projects.push(clone(d.projects[0]));
 if(mode==="orphan")d.dpwh.records=[{dpwh_contract_id:"legacy-only"}];
 if(mode==="legacy"){d.dpwh.records=d.projects;delete d.projects;}
 if(mode==="empty"){d.dpwh.records=d.projects;d.projects=[];}
 const w=world(d);assert.equal(w.run("dpwhTargetChronologyView()"),null,mode);assert(w.id(D+"Only").disabled);noTarget(w.inspector());noTarget(w.before());
}
""")

    def test_default_demo_and_zero_coverage_distinctions(self):
        self.js(r"""
const plain=clone(primary);delete plain[F];delete plain[B];
for(const w of [world(plain),world(primary,true)]){
 assert(w.id(D+"Controls").hidden);assert(w.id(D+"Only").disabled);assert.equal(w.id(D+"Status").textContent,"");
 noTarget(w.inspector());w.print();noTarget(w.before());w.after();
}
const notes=[];
for(const kind of ["zero","unassessed","unbound","empty"]){
 const w=world(fixtures[kind]);assert.equal(w.id(D+"Controls").hidden,false);assert(w.id(D+"Only").disabled);
 assert(!w.id(D+"Only").checked);assert(w.run("dpwhTargetChronologyView()"));noTarget(w.inspector());
 notes.push(w.id(D+"Status").textContent);noTarget(w.before());w.after();
}
assert.notEqual(notes[0],notes[1]);assert.match(notes[0],/assessed|compared/);assert.match(notes[1],/0 assessed|none assessed|no comparison/i);
""")

    def test_real_model_scalar_and_malformed_source_matrices_are_not_false_rejected(self):
        self.js(r"""
for(const kind of ["numeric","boolean","matrix-0","matrix-1","matrix-2","matrix-3"]){
 const f=fixtures[kind],w=world(f),view=w.run("dpwhTargetChronologyView()");
 assert(view,"genuine report false-rejected "+kind);
 assert.equal(view.byId.size,f[F].leads.length,kind);
 assert.deepEqual(Array.from(view.byId.keys()),f[F].leads.map(x=>x.dpwh_contract_id));
 w.only();assert.equal(w.options().length,f[F].leads.length);
 const samples=[f[F].leads[0],f[F].leads.at(-1)].filter(Boolean);
 for(const lead of samples){w.choose(lead.dpwh_contract_id);verify(w.inspector(),f[F],lead);}
}
""")

    def test_saved_navigation_filter_reset_and_role_isolation(self):
        self.js(r"""
const w=world(primary);w.only();w.choose("007");
w.id("dpwhSearch").value="literal";w.render();assert.deepEqual(w.options(),["007"]);
w.tab("saved");w.jump("dpwh","ACTUAL-ONLY");
assert.equal(w.scope.projectState.selected,"ACTUAL-ONLY");assert(!w.id(D+"Only").checked);
assert.equal(w.id("dpwhSearch").value,"");assert.equal(w.options().length,primary.projects.length);
assert.equal(w.document.activeElement.className,"case-heading");noTarget(w.inspector());
w.jump("dpwh","7");verify(w.inspector(),r,r.leads.find(x=>x.dpwh_contract_id==="7"));
for(const kind of ["award","tender"]){
 w.choose("007");w.print();w.jump(kind,"007");assert.equal(w.other().kind,kind);assert.equal(w.other().id,"007");
 assert(w.id("infrastructure").hidden);noTarget(w.before());w.after();w.jump("dpwh","007");verify(w.inspector(),r,first);
}
w.only();w.run("resetDpwhFilters()");w.render();assert(!w.id(D+"Only").checked);
assert.equal(w.options().length,primary.projects.length);
const inp=html.match(/<input\b[^>]*id="dpwhTargetChronologyOnly"[^>]*>/i)?.[0]||"";
assert.match(inp,/type="checkbox"/i);
assert(/<label\b[^>]*for="dpwhTargetChronologyOnly"/i.test(html)||/<label\b[^>]*>\s*<input\b[^>]*id="dpwhTargetChronologyOnly"/i.test(html));
assert.match(html,/<[^>]+id="dpwhTargetChronologyControls"[^>]*\bhidden\b|<[^>]+\bhidden\b[^>]*id="dpwhTargetChronologyControls"/i);
""")

    def test_stale_selected_and_ambient_print_never_export_target_cells(self):
        self.js(r"""
const ambient=world(primary);noTarget(ambient.before());ambient.after();
for(const reason of ["case","tab","round-trip","snapshot","report","binding","cells","project","demo","hidden-card","removed-card"]){
 const w=world(primary);w.choose("007");w.print();verify(w.before(),r,first);
 if(reason==="case")w.choose("7");
 if(reason==="tab")w.tab("saved");
 if(reason==="round-trip"){w.tab("saved");w.tab("infrastructure",true);}
 if(reason==="snapshot")w.data.snapshot_id="e".repeat(64);
 if(reason==="report")w.data[F]=clone(w.data[F]);
 if(reason==="binding")w.data[B]=clone(w.data[B]);
 if(reason==="cells")w.data[F].leads[0].raw_cells.title="changed in flight";
 if(reason==="project")w.data.projects=w.data.projects.map(x=>clone(x));
 if(reason==="demo")w.scope.publicReviewDemo=true;
 if(reason==="hidden-card")cards(w.inspector())[0].hidden=true;
 if(reason==="removed-card")cards(w.inspector())[0].remove();
 noTarget(w.before());w.after();
}
""")

    def test_real_saved_review_open_clears_target_filter_only_when_it_hides_exact_case(self):
        self.js(r"""
const w=world(primary);
function reviewed(kind,key){
 const inspector=w.id(kind==="dpwh"?"dpwhInspector":kind+"Inspector"),panel=inspector.querySelector(".review-entry");
 assert(panel&&panel.open,"saved panel opened for "+kind+":"+key);
 assert.equal(w.document.activeElement,panel.querySelector("summary"));
 assert.equal(w.document.activeElement.textContent,"Review "+kind+":"+key);
}
w.only();w.choose("007");assert(w.id(D+"Only").checked);
w.tab("saved");w.openSaved("dpwh:7");
assert.equal(w.scope.projectState.selected,"7","exact saved target lead");
assert(w.id(D+"Only").checked,"keep useful target-only filter for saved lead");
verify(w.inspector(),r,r.leads.find(l=>l.dpwh_contract_id==="7"));reviewed("dpwh","7");
// The same saved navigation route must not silently select the first lead
// when the requested nonlead is excluded by the new target-only filter.
w.tab("saved");w.openSaved("dpwh:ACTUAL-ONLY");
assert.equal(w.scope.projectState.selected,"ACTUAL-ONLY","saved nonlead hidden by target-only filter");
assert(!w.id(D+"Only").checked,"clear only the filter that hides exact saved case");
assert.equal(w.options().length,primary.projects.length);noTarget(w.inspector());
reviewed("dpwh","ACTUAL-ONLY");
// Typed identity remains exact even where Award and Tender share the DPWH
// reference. Their saved navigation does not change the Infrastructure filter.
w.only();w.tab("saved");w.openSaved("award:007");reviewed("award","007");
assert.equal(w.other().kind,"award");assert(w.id("infrastructure").hidden);assert(w.id(D+"Only").checked);
w.tab("saved");w.openSaved("tender:007");reviewed("tender","007");
assert.equal(w.other().kind,"tender");assert(w.id("infrastructure").hidden);assert(w.id(D+"Only").checked);
w.tab("saved");w.openSaved("dpwh:007");reviewed("dpwh","007");verify(w.inspector(),r,first);
assert(w.id(D+"Only").checked);
w.tab("saved");w.data[B]=null;w.openSaved("dpwh:EQUAL");
assert.equal(w.scope.projectState.selected,"EQUAL");assert(!w.id(D+"Only").checked);noTarget(w.inspector());reviewed("dpwh","EQUAL");
// Combined cost and target filters: keep matching filters, clear only the
// incompatible filter(s) in the verified target build. The old routes keep
// their existing behavior.
const withCost=clone(primary);withCost.dpwh.recorded_cost_check_available=true;
withCost.projects.find(x=>x.dpwh_contract_id==="007").statutory_flags=[{code:"dpwh_recorded_cost_above_abc",status:"signal",detail:"Synthetic cost lead"}];
const c=world(withCost),cost=c.id("dpwhCostAboveAbc");
c.only();cost.checked=true;c.render();assert.deepEqual(c.options(),["007"]);
c.tab("saved");c.openSaved("dpwh:007");assert(cost.checked&&c.id(D+"Only").checked);assert.equal(c.scope.projectState.selected,"007");
c.tab("saved");c.openSaved("dpwh:7");assert(!cost.checked&&c.id(D+"Only").checked);assert.equal(c.scope.projectState.selected,"7");
cost.checked=true;c.render();c.tab("saved");c.openSaved("dpwh:ACTUAL-ONLY");
assert(!cost.checked&&!c.id(D+"Only").checked);assert.equal(c.scope.projectState.selected,"ACTUAL-ONLY");noTarget(c.inspector());
cost.checked=true;c.render();c.tab("saved");c.openSaved("dpwh:EQUAL");
assert(!cost.checked&&!c.id(D+"Only").checked);assert.equal(c.scope.projectState.selected,"EQUAL");
const plain=clone(withCost);delete plain[F];delete plain[B];const old=world(plain);
old.id("dpwhCostAboveAbc").checked=true;old.render();old.tab("saved");old.openSaved("dpwh:007");
assert(old.id("dpwhCostAboveAbc").checked);assert.equal(old.scope.projectState.selected,"007");
""")


if __name__=="__main__":
    unittest.main()
