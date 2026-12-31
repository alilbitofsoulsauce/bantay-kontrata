"""Saved review navigation must open only its exact current typed review case.

Exercises the shipped workflow, authoritative DPWH selector, real source
chronology report readers and queue filter, and actual review form/draft
callbacks. Synthetic sealed DPWH fixtures and in-memory notes only. Queue
rendering is isolated so wrong selection or a stale DOM marker can be forced.
"""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import dpwh_release_chronology_fixture as fx
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology
from dpwh_release_target_chronology_audit import audit_dpwh_release_target_chronology
import publish_dashboard as publisher
from release_bundle import json_bytes, model_inputs

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
TARGET = "dpwh_release_target_chronology_audit"
BINDING = "dpwh_release_target_chronology_binding"
ACTUAL = "dpwh_release_completion_chronology_audit"

HARNESS = r"""
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const html=fs.readFileSync(process.argv[2],"utf8");
const workflow=fs.readFileSync(path.join(path.dirname(process.argv[2]),"review_workflow.js"),"utf8");
function part(text,from,to){
 const a=text.indexOf(from),b=text.indexOf(to,a+from.length);assert(a>=0&&b>a,from+" -> "+to);return text.slice(a,b);
}
const source=[
 part(html,"function projectFilter(","function drawDpwhChronology("),
 part(html,"function readDpwhTargetChronology(","function drawDpwhTargetChronology("),
 workflow.slice(0,workflow.indexOf("function loadStoredReviewToken(")),
 part(workflow,"function loadReviews(","function persistReviews("),
 part(workflow,"function reviewNeedsEvidence(","function sortedReviews(")
].join("\n");
const clone=structuredClone, actual="dpwh_release_completion_chronology_audit",target="dpwh_release_target_chronology_audit";
const all=e=>[e,...(e.children||[]).flatMap(all)];
const cls=(e,k)=>String(e.className||"").split(/\s+/).includes(k);
const keys={dpwh:"dpwh_contract_id",award:"record_id",tender:"bid_reference"};
const sections={dpwh:"infrastructure",award:"awards",tender:"tenders"};
const selected=(w,kind)=>kind==="dpwh"?w.scope.projectState.selected:w.views[kind].state.selected;
function world(input){
 const data=clone(input),ids=new Map(),events=new Map(),trace=[],initialReviews={};
 const document={activeElement:null,documentElement:{dataset:{reviewStore:"local",reviewMode:"private"}},getElementById:k=>id(k)};
 let body;
 function make(tag,txt="",className=""){
  let literal=String(txt??"");
  const e={tag,tagName:tag.toUpperCase(),className,children:[],dataset:{},attrs:{},hidden:false,disabled:false,
   checked:false,value:"",open:false,parentElement:null,
   append(...items){for(let x of items){if(typeof x==="string")x=make("#text",x);x.parentElement=this;this.children.push(x);}},
   appendChild(x){this.append(x);return x;},
   replaceChildren(...items){this.textContent="";this.append(...items);},
   remove(){if(this.parentElement){const p=this.parentElement;p.children=p.children.filter(x=>x!==this);this.parentElement=null;}},
   setAttribute(k,v){this.attrs[k]=String(v);},getAttribute(k){return this.attrs[k]??null;},removeAttribute(k){delete this.attrs[k];},
   contains(x){return all(this).includes(x);},
   closest(q){for(let e=this;e;e=e.parentElement){if(q==="[hidden]"&&e.hidden)return e;if(q[0]==="."&&cls(e,q.slice(1)))return e;}return null;},
   get classList(){return {contains:k=>cls(this,k),add:k=>{this.className+=" "+k;}};},
   querySelector(q){return all(this).slice(1).find(x=>match(x,q))||null;},
   querySelectorAll(q){return all(this).slice(1).filter(x=>match(x,q));},
   focus(){document.activeElement=this;trace.push(["focus",this.tag,this.textContent]);},
   scrollIntoView(){trace.push(["scroll",this.tag,this.textContent]);},
   addEventListener(k,cb){this["on"+k]=cb;},removeEventListener(k){delete this["on"+k];},
   get elements(){const controls=all(this).slice(1).filter(x=>["input","select","textarea","button"].includes(x.tag));
     for(const x of controls)if(x.name)controls[x.name]=x;return controls;},
   get textContent(){return literal+this.children.map(x=>x.textContent).join("");},
   set textContent(s){literal=String(s??"");for(const c of this.children)c.parentElement=null;this.children=[];},
   get isConnected(){return body===this||Boolean(this.parentElement?.isConnected);}
  };
  return e;
 }
 const match=(x,q)=>q==="*"|| (q[0]==="."?cls(x,q.slice(1)):q[0]==="#"?x.id===q.slice(1):q==="[hidden]"?x.hidden:x.tag===q);
 body=make("body");
 function id(k){
  if(!ids.has(k)){
   const e=make("div");e.id=k;e.value=k==="dpwhSort"?"recent":"";
   if(k==="infrastructure"||k==="awards"||k==="tenders")e.hidden=true;
   ids.set(k,e);
   const kind=Object.keys(sections).find(x=>k===x+"Inspector");
   if(kind)id(sections[kind]).append(e);else body.append(e);
  }return ids.get(k);
 }
 const node=(tag,s="",c="")=>make(tag,s,c);
 const option=(control,label,value)=>{const o=make("option",label);o.value=value;control.append(o);return o;};
 document.createElement=t=>make(t);
 const currentRows=kind=>kind==="dpwh"?data.projects:data[kind].records;
 const views={};
 for(const kind of Object.keys(keys)){
   const state={page:0,selected:null,lens:kind==="tender"?"active-lens":"active-award-sort",month:"2026-01"};
   views[kind]={key:keys[kind],tabId:sections[kind]+"-tab",inspector:kind+"Inspector",verb:sections[kind],state,
      records:()=>currentRows(kind),filter:()=>currentRows(kind).slice().reverse()};
   for(const d of currentRows(kind)){
    const k=kind+":"+d[keys[kind]];
    initialReviews[k]={key:k,status:"reviewed",reviewer:"SYN",evidence_ref:"REF-"+k,evidence_url:"",
       notes:"Note for "+k,updated_at:"2026-01-01T00:00:00Z"};
   }
 }
 const projectState={selected:null,page:0};views.dpwh.state=projectState;
 for(const [kind,section] of Object.entries(sections)){id(section+"-tab").dataset.section=section;id(kind+"Inspector");}
 id("saved-tab").dataset.section="saved";id("saved").hidden=false;
 const fault={mode:"",filter:false};
 const scope={data,document,id,node,option,reviewViews:views,projectState,projectPageSize:2,reviewPageSize:2,initialReviews,
   dpwhHasScores:true,dpwhScoreAvailable:d=>Boolean(d.review),clean:v=>String(v??"").toLowerCase(),
   matchesReviewStatus:kind=>!id(kind+"ReviewStatus").value,isDpwhReviewEnabled:()=>true,
   drawTimeline:()=>trace.push(["timeline"]),showReviewCase:k=>{trace.push(["case",k]);if(fault.mode==="replace-after-case"){const p=id(k+"Inspector").querySelector(".review-entry");if(p)p.reviewCaseSummary=make("summary","different");}
    if(fault.mode==="stale-after-case")data[k].records=data[k].records.map(x=>clone(x));
    if(fault.mode==="mobile-reveal")id(k+"Inspector").hidden=false;},
   showReviewQueue:(k,o)=>{trace.push(["queue",k,o]);if(o?.focusSearch)id(k+"Search").focus();},
   window:{addEventListener:(k,v)=>events.set(k,v),removeEventListener:k=>events.delete(k)},
   selectTab:(tab,focus,options)=>{
     trace.push(["tab",tab.id,options??null]);
     for(const section of [...Object.values(sections),"saved"])id(section).hidden=section!==tab.dataset.section;
     if(tab.dataset.section==="infrastructure"&&!options?.skipInfrastructureRender)scope.renderProjects();
   },
   renderProjects:(focusKey,prepared)=>{
     const rows=prepared??run("projectFilter()");
     trace.push(["renderDPWH",focusKey??null,Array.from(rows,d=>d.dpwh_contract_id),projectState.page,prepared!==undefined]);
     let d=rows.find(x=>x.dpwh_contract_id===projectState.selected)||rows[projectState.page*2]||rows[0]||null;
     draw("dpwh",d);
   },
   renderReview:(kind,key,fromClick,preserveCase,nativeTenderSearch,prepared,exactOnly)=>{
     const rows=prepared?.filtered??views[kind].filter();
     trace.push(["renderReview",kind,key,Array.from(rows,d=>d[keys[kind]]),views[kind].state.page,exactOnly===true,Boolean(prepared)]);
     let d=rows.find(x=>x[keys[kind]]===key)||((exactOnly===true)?null:rows[0]);
     draw(kind,d);
   }};
 vm.createContext(scope);vm.runInContext(source,scope);const run=s=>vm.runInContext(s,scope);
 views.dpwh.filter=()=>run("projectFilter()");
 run("reviewLog=new Map(Object.entries(initialReviews));");
 function draw(kind,d){
  const state=kind==="dpwh"?projectState:views[kind].state,p=id(kind+"Inspector");
  if(fault.mode==="wrong-selection")d=currentRows(kind).find(x=>x!==d)||null;
  if(fault.mode==="wrong-type"){state.selected=Number(d?.[keys[kind]]);}
  else state.selected=d?.[keys[kind]]??null;
  p.replaceChildren();
  if(d)scope.drawCaseReview(p,kind,d);
  const panel=p.querySelector(".review-entry");
  if(!panel)return;
  if(fault.mode==="wrong-marker")panel.dataset.reviewCaseKey=kind+":different";
  if(fault.mode==="wrong-object")panel.reviewCaseRecord=clone(d);
  if(fault.mode==="missing-marker")delete panel.dataset.reviewCaseKey;
  if(fault.mode==="detached-panel")panel.remove();
  if(fault.mode==="detached-summary")panel.querySelector("summary")?.remove();
  if(fault.mode==="detached-form")panel.querySelector("form")?.remove();
  if(fault.mode==="wrong-summary-marker")panel.reviewCaseSummary=make("summary","different");
  if(fault.mode==="wrong-form-marker")panel.reviewCaseForm=make("form");
  if(fault.mode==="hidden-panel")panel.hidden=true;
  if(fault.mode==="hidden-inspector")p.hidden=true;
  if(fault.mode==="wrong-ancestor"){p.remove();body.append(p);}
  if(fault.mode==="stale-after-render")run("reviewRecords.delete("+JSON.stringify(kind+":"+d[keys[kind]])+")");
  if(fault.mode==="duplicate-panel")scope.drawCaseReview(p,kind,d);
  if(fault.mode==="mobile-reveal")p.hidden=true;
 }
 const anchor=make("button","Saved list origin");body.append(anchor);anchor.focus();trace.length=0;
 return {data,scope,views,id,trace,run,document,anchor,fault,events,
  registry:run("reviewRecords"),drafts:run("reviewDrafts"),saved:run("loadReviews()"),
  open(key){scope.openSavedReview(key);},resetTrace(){anchor.focus();trace.length=0;},
  panel(kind){return id(kind+"Inspector").querySelector(".review-entry");},
  filters(){return Array.from(run("projectFilter()"),d=>d.dpwh_contract_id);},
  flag(name,value=true){id(name).checked=value;},
  note(kind){return this.panel(kind)?.querySelector("form")?.elements.notes;},
  exact(kind,key,{draft=false}={}){
   assert.equal(selected(this,kind),key,"exact selected literal "+kind+":"+key);
   const panel=this.panel(kind);assert(panel?.isConnected&&panel.open,"exact review panel open");
   assert.equal(panel.dataset.reviewCaseKey,kind+":"+key);
   assert.equal(panel.reviewCaseRecord,currentRows(kind).find(x=>x[keys[kind]]===key));
   const summary=panel.querySelector("summary"),form=panel.querySelector("form");
   assert(summary?.isConnected&&form?.isConnected);assert.equal(document.activeElement,summary,"focus exact summary");
   const note=(draft?this.drafts.get(kind+":"+key).fields:this.saved.get(kind+":"+key)).notes;
   assert.equal(form.elements.notes.value,note,"exact note/draft, not another role");
  }};
}
const cost="dpwhCostAboveAbc",old="dpwhChronologyOnly",planned="dpwhTargetChronologyOnly";
const noFocus=w=>assert(!w.trace.some(x=>x[0]==="focus"&&x[1]==="summary"),"must not focus another review summary");
const noNav=w=>{assert(!w.trace.some(x=>["tab","renderDPWH","renderReview","case"].includes(x[0])),"no navigation for stale/ambiguous identity");noFocus(w);};
"""


@unittest.skipUnless(NODE, "Node.js required for shipped dashboard JavaScript")
class SavedReviewExactNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory(prefix="synthetic-exact-saved-navigation-")
        cls.addClassCleanup(scratch.cleanup)
        root = Path(scratch.name)

        def p(key, end=fx.AFTER, target=fx.AFTER, **kw):
            return fx.project(key, end=end, target=target, **kw)

        rows = [
            p("007", end=fx.BEFORE, target=fx.BEFORE),
            p("7"),
            p("ACTUAL", end=fx.BEFORE),
            p("TARGET", target=fx.BEFORE),
            p("COST"),
            p("Case-X"),
            p("case-x"),
        ]
        original = root / "original.csv"
        raw = fx.csv_bytes(rows)
        original.write_bytes(raw)
        edition, rid = fx.seal(root,"source",rows,fx.sha(raw),input_rows=len(rows))
        args = dict(release_root=edition.parents[1],release_id=rid)
        actual = audit_dpwh_release_completion_chronology(original,**args)
        target = audit_dpwh_release_target_chronology(original,**args)
        assert [x["dpwh_contract_id"] for x in actual["leads"]] == ["007","ACTUAL"]
        assert [x["dpwh_contract_id"] for x in target["leads"]] == ["007","TARGET"]
        binding, ids = publisher._target_scoring_binding(edition/"data",target)
        assert ids == {r["dpwh_contract_id"] for r in rows}
        projects = []
        for row in rows:
            row = dict(row,review=False)
            if row["dpwh_contract_id"] in ("007","COST"):
                row["statutory_flags"]=[{"code":"dpwh_recorded_cost_above_abc","status":"signal"}]
            projects.append(row)
        role_ids = ["007","7","R-2","R-3","R-4","Case-X","case-x"]
        common = {"projects":projects,"dpwh":{"records":[],"recorded_cost_check_available":True},
                  "award":{"records":[{"record_id":key,"title":f"Award {key}"} for key in role_ids]},
                  "tender":{"records":[{"bid_reference":key,"title":f"Tender {key}"} for key in role_ids]},
                  "model_inputs":model_inputs(edition/"data",ROOT)}
        cls.fixtures={}
        for name,extra in (("plain",{}),("actual",{ACTUAL:actual}),("target",{TARGET:target,BINDING:binding})):
            payload={**common,**extra}
            payload["snapshot_id"]=fx.sha(json_bytes(payload).rstrip(b"\n"))
            cls.fixtures[name]=payload

    def js(self,body):
        script="const fixtures="+json.dumps(self.fixtures,ensure_ascii=True)+";\n"+HARNESS+body
        result=subprocess.run([NODE,"-",str(ROOT/"dashboard_template.html")],input=script,cwd=ROOT,
                              encoding="utf-8",capture_output=True,timeout=45)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_cost_only_default_and_actual_target_filters_clear_only_when_hiding_saved_case(self):
        self.js(r"""
const normal=world(fixtures.plain);
normal.flag(cost);assert.deepEqual(normal.filters().sort(),["007","COST"]);
normal.open("dpwh:007");normal.exact("dpwh","007");assert(normal.id(cost).checked);
normal.open("dpwh:7");normal.exact("dpwh","7");assert(!normal.id(cost).checked);
for(const [fixture,filter,other,lead] of [["actual",old,"TARGET","ACTUAL"],["target",planned,"ACTUAL","TARGET"]]){
 const w=world(fixtures[fixture]);
 w.flag(filter);assert.deepEqual(w.filters().sort(),["007",lead].sort());
 w.open("dpwh:"+lead);w.exact("dpwh",lead);assert(w.id(filter).checked);
 w.open("dpwh:"+other);w.exact("dpwh",other);assert(!w.id(filter).checked);
 // Matching combined filters remain; opening a case that matches only one
 // clears the incompatible other one, not both.
 w.flag(filter);w.flag(cost);assert.deepEqual(w.filters(),["007"]);
 w.open("dpwh:007");w.exact("dpwh","007");assert(w.id(filter).checked&&w.id(cost).checked);
 w.open("dpwh:"+lead);w.exact("dpwh",lead);assert(w.id(filter).checked&&!w.id(cost).checked);
 w.flag(cost);w.open("dpwh:COST");w.exact("dpwh","COST");assert(!w.id(filter).checked&&w.id(cost).checked);
 w.flag(filter);w.open("dpwh:7");w.exact("dpwh","7");assert(!w.id(filter).checked&&!w.id(cost).checked);
 for(const event of w.trace.filter(e=>e[0]==="renderDPWH"))assert(event[4],"same prepared queue used to render");
}
const unavailable=world(fixtures.plain);unavailable.data.dpwh.recorded_cost_check_available=false;
unavailable.flag(cost);unavailable.flag(old);unavailable.flag(planned);
unavailable.open("dpwh:7");unavailable.exact("dpwh","7");
assert(unavailable.id(cost).checked,"inert unavailable cost checkbox need not be cleared");
assert(!unavailable.id(old).checked&&!unavailable.id(planned).checked);
""")

    def test_award_and_tender_active_order_exact_page_and_typed_role(self):
        self.js(r"""
const w=world(fixtures.plain);
for(const kind of ["award","tender"]){
 const lens=w.views[kind].state.lens;
 w.views[kind].state.page=0;w.id(kind+"ReviewStatus").value="follow_up";w.id(kind+"XaiFilter").value="filter";
 w.id(kind+"Search").value="hides exact row";w.open(kind+":007");w.exact(kind,"007");
 const trace=w.trace.filter(e=>e[0]==="renderReview").at(-1);
 assert.equal(trace[1],kind);assert.equal(trace[2],"007");assert.equal(trace[4],3,"filtered order, not source archive index");
 assert(trace[5]&&trace[6],"exact-only prepared filtered queue, no fallback");
 assert.deepEqual(trace[3],w.data[kind].records.map(r=>r[keys[kind]]).reverse());
 assert.equal(w.views[kind].state.lens,lens);assert.equal(w.id(kind+"Search").value,"");
 assert.equal(w.id(kind+"ReviewStatus").value,"");assert.equal(w.id(kind+"XaiFilter").value,"");
 w.open(kind+":7");w.exact(kind,"7");assert.equal(w.views[kind].state.page,2);
}
w.open("dpwh:007");w.exact("dpwh","007");
for(const kind of Object.keys(keys))for(const key of ["Case-X","case-x"]){w.open(kind+":"+key);w.exact(kind,key);}
assert.equal(w.saved.get("award:007").notes,"Note for award:007");
assert.equal(w.saved.get("tender:007").notes,"Note for tender:007");
assert.equal(w.saved.get("dpwh:007").notes,"Note for dpwh:007");
""")

    def test_stale_replaced_duplicate_or_wrong_type_source_and_filtered_rows_never_navigate(self):
        self.js(r"""
for(const kind of Object.keys(keys)){
 const getRows=w=>kind==="dpwh"?w.data.projects:w.data[kind].records;
 for(const reason of ["removed","replaced","duplicate","numeric-only","wrong-key","wrong-kind","stale-registry","filtered-absent","filtered-clone","filtered-duplicate"]){
  const w=world(fixtures.plain),rows=getRows(w),k=keys[kind],key=kind+":007",d=rows.find(x=>x[k]==="007");
  const i=rows.indexOf(d);
  if(reason==="removed")rows.splice(i,1);
  if(reason==="replaced")rows[i]=clone(d);
  if(reason==="duplicate")rows.push(clone(d));
  if(reason==="numeric-only")rows[i]={...d,[k]:7};
  if(reason==="wrong-key")w.registry.set(key,{kind,d:rows.find(x=>x[k]==="7")});
  if(reason==="wrong-kind")w.registry.set(key,{kind:kind==="award"?"tender":"award",d:w.data[kind==="award"?"tender":"award"].records[0]});
  if(reason==="stale-registry")w.registry.delete(key);
  if(reason.startsWith("filtered")){
   if(kind==="dpwh"){
    // Override the already extracted filter in the VM to emulate a stale
    // prepared queue while the authoritative registry still contains d.
    w.scope.forcedRows=reason==="filtered-absent"?rows.filter(x=>x!==d):
      reason==="filtered-clone"?rows.map(x=>x===d?clone(x):x):[...rows,clone(d)];
    w.run("projectFilter=()=>forcedRows");
   }else w.views[kind].filter=()=>reason==="filtered-absent"?rows.filter(x=>x!==d):
     reason==="filtered-clone"?rows.map(x=>x===d?clone(x):x):[...rows,clone(d)];
  }
  w.open(key);noNav(w);
 }
 // Numeric 7 is not the string "7". Having a numeric-looking sibling does
 // not invalidate the one literal typed row, nor allow its registry replacement.
 const valid=world(fixtures.plain),rows=getRows(valid),d=rows.find(x=>x[keys[kind]]==="7");
 rows.push({...d,[keys[kind]]:7});
 valid.open(kind+":7");valid.exact(kind,"7");
 const bad=world(fixtures.plain),num={...getRows(bad).find(x=>x[keys[kind]]==="7"),[keys[kind]]:7};
 getRows(bad).push(num);bad.registry.set(kind+":7",{kind,d:num});bad.open(kind+":7");noNav(bad);
}
const w=world(fixtures.plain);w.data.dpwh.records=[{dpwh_contract_id:"orphan"}];w.open("dpwh:007");noNav(w);
const absent=world(fixtures.plain);absent.open("award:missing");absent.open("tender:missing");absent.open("dpwh:missing");noNav(absent);
""")

    def test_wrong_render_selection_or_stale_marker_never_focuses_other_review(self):
        self.js(r"""
for(const kind of Object.keys(keys))for(const mode of ["wrong-selection","wrong-type","wrong-marker","wrong-object","missing-marker","detached-panel","detached-summary","detached-form","wrong-summary-marker","wrong-form-marker","hidden-panel","hidden-inspector","wrong-ancestor","stale-after-render","duplicate-panel",...(kind==="dpwh"?[]:["replace-after-case","stale-after-case"])]){
 const w=world(fixtures.plain);w.fault.mode=mode;w.open(kind+":007");noFocus(w);
 const panel=w.panel(kind);
 if(panel)assert(!panel.open,"do not open unverified review panel "+kind+" "+mode);
 if(["wrong-marker","wrong-object","missing-marker","wrong-summary-marker","wrong-form-marker","duplicate-panel"].includes(mode))assert(!w.trace.some(x=>x[0]==="case"),"no heading navigation for ambiguous/misdirected panel");
}
for(const kind of ["award","tender"]){
 const w=world(fixtures.plain);w.fault.mode="mobile-reveal";w.open(kind+":007");w.exact(kind,"007");
 const absent=world(fixtures.plain);absent.fault.mode="detached-panel";absent.open(kind+":007");noFocus(absent);
 assert(absent.trace.some(x=>x[0]==="case"&&x[1]===kind),"exact selected heading remains available when review panel absent");
}
""")

    def test_actual_form_marker_and_dirty_drafts_stay_with_exact_role_on_saved_navigation(self):
        self.js(r"""
const w=world(fixtures.target);
for(const kind of Object.keys(keys)){
 w.open(kind+":007");w.exact(kind,"007");
 const panel=w.panel(kind),form=panel.querySelector("form"),notes=form.elements.notes;
 notes.value="Unsaved private draft "+kind;form.oninput({target:notes});
 assert.equal(w.drafts.get(kind+":007").fields.notes,notes.value);
 assert.equal(panel.dataset.reviewState,"draft");
 assert(w.events.has("beforeunload"));
}
w.flag(planned);w.flag(cost);
w.open("dpwh:7");w.exact("dpwh","7");assert(!w.id(planned).checked&&!w.id(cost).checked);
for(const kind of Object.keys(keys)){
 w.open(kind+":007");w.exact(kind,"007",{draft:true});
 assert.equal(w.panel(kind).dataset.reviewState,"draft");
 assert.equal(w.saved.get(kind+":007").notes,"Note for "+kind+":007","no silent save");
}
assert.equal(w.drafts.size,3);assert(w.events.has("beforeunload"));
const before=JSON.stringify(Array.from(w.drafts));
w.data.award.records=w.data.award.records.map(cloneRow=>clone(cloneRow));
w.resetTrace();w.open("award:007");noNav(w);
assert.equal(JSON.stringify(Array.from(w.drafts)),before,"stale navigation does not discard drafts");
""")


if __name__ == "__main__":
    unittest.main()
