"""Regression tests for same-row award/tender chronology and exact private comparison print routing."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")

HARNESS = r"""
const assert=require("node:assert/strict"),vm=require("node:vm");
const html=require("node:fs").readFileSync(process.argv[2],"utf8");
const period="awardContractPeriodAudit", clock="tenderClockAudit", dates="tenderClosingDateAudit";
const amount="sourceAmountSyntaxAudit", notice="tenderNoticeOrderAudit", order="awardTenderChronologyAudit";
const snap="b571d4e298fa6007".repeat(4);
const prep="PREPARED_CASE_SENTINEL", priv="UNSAVED_PRIVATE_SENTINEL";
function section(start,end){
  const a=html.indexOf(start),b=html.indexOf(end,a+start.length);
  assert(a>=0 && b>a,start);return html.slice(a,b);
}
const code=[
  section("const evidencePackets =", "/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET"),
  section("const unverifiedEvidenceTitle =", "/* ---------- PRINTABLE MODEL TRIAGE DOSSIER"),
  section("function selectTab(", "tabs.forEach((tab, index)"),
  section("/* ---------- SOURCE-ONLY TENDER CLOSING-TIME AUDIT","/* ---------- INITIALIZATION & EVENT WIRING"),
].join("\n");

const stamp="2026-12-23T07:08:09.345Z";
function observation(rel,digest,n,award,bid,awarded,close,ts=stamp) {
  return {source_release:rel,source_sha256:digest.repeat(64),source_record_number:n,observed_at:ts,
    raw_award_reference:award,raw_bid_reference:bid,raw_award_date:awarded,raw_closing_date:close};
}
const counts={source_rows:5,decoded_rows:4,legacy_rows:1,unusable_award_rows:0,unlinked_rows:0,incomplete_rows:0,
  indeterminate_rows:0,comparable_rows:4,bound_awards:3,ambiguous_awards:0,assessed_awards:3,unassessed_awards:0};
const emptyCounts=()=>Object.fromEntries(Object.keys(counts).map(k=>[k,0]));
function lead(a,b,os){return {case_id:"philgeps:award:"+a,award_reference:a,
    tender_case_id:"philgeps:tender:"+b,bid_reference:b,status:"recorded_award_before_closing",observations:os};}
function report(){
 // Both canonical numeric IDs occur in both roles, but never interchangeably.
 const dated=observation("2026Q1","a","17"," 00501 ","0509","19/10/2026","20/10/2026");
 const alias={...dated,source_release:"2026Q2",observed_at:null};
 const clocked=observation("2026Q3","b","42","000509"," 000501 "," 9/11/2026 2:59:59 PM ","9/11/2026 15:00",null);
 return {schema_version:1,status:"assessed",coverage:{...counts},leads:[lead("501","509",[dated,alias]),lead("509","501",[clocked])]};
}
const all=n=>typeof n==="string"?[]:[n,...n.children.flatMap(all)];
const rendered=n=>typeof n==="string"?n:[n.textContent,...n.children.map(rendered)].join(" ");
const text=n=>rendered(n).replace(/\s+/g," ").trim();
function world(input){
  const nodes=new Map(),events={},prints=[];
  const document={activeElement:null};
  function node(tag,txt="",css=""){
    const at=new Map(),handlers={};
    const n={tag,tagName:tag.toUpperCase(),id:"",classes:new Set(css.split(" ")),dataset:{},children:[],textContent:String(txt),
      hidden:false,open:false,value:"",parentElement:null,disabled:false,
      classList:{add(...a){a.forEach(v=>n.classes.add(v));}},
      get isConnected(){return this.id==="evidence"||!!this.parentElement?.isConnected;},
      getAttribute:k=>at.get(k)??null,setAttribute(k,v){at.set(k,String(v));if(k==="id")this.id=String(v);},
      querySelector(s){return all(this).slice(1).find(x=>s.startsWith("#")?x.id===s.slice(1):s.startsWith(".")?x.classes.has(s.slice(1)):x.tag===s)||null;},
      contains(item){return all(this).includes(item);},
      append(...items){items.forEach(x=>{if(typeof x!=="string")x.parentElement=this;this.children.push(x);});},
      replaceChildren(...items){this.children.forEach(x=>{if(typeof x!=="string")x.parentElement=null;});
        this.children=[];this.textContent="";this.append(...items);},
      remove(){if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(x=>x!==this);this.parentElement=null;},
      addEventListener(k,f){(handlers[k]??=[]).push(f);},
      fire(k){const e={type:k,target:this}; this["on"+k]?.(e);(handlers[k]||[]).forEach(fn=>fn(e));},
      focus(){document.activeElement=this;for(let p=this;p;p=p.parentElement)p.fire("focusin");},
      set innerHTML(v){assert.fail("audit cells must be text");},
    };return n;
  }
  function id(k){for(const v of nodes.values()){const x=all(v).find(n=>n.id===k);if(x)return x;}
    if(!nodes.has(k)){const n=node(k.endsWith("Select")?"select":"div");n.id=k;nodes.set(k,n);}return nodes.get(k);}
  id("evidence").append(id("evidenceQueue"),id("evidenceCase"));
  for(const kind of [clock,dates,period,amount,notice,order]){
    id("evidence").append(id(kind));id(kind).append(node("summary"),id(kind+"Status"),id(kind+"Picker"),id(kind+"Detail"));
    id(kind+"Picker").append(id(kind+"Select"));
  }
  const data={snapshot_id:snap,evidence_cases:[{id:"qa",title:prep,summary:"Training case",source_type:"synthetic_example",reviewer_prompt:"Check elsewhere",source_limit:"Fixture"}]};
  // This scored-independent tender happens to have the same numeric reference as the award.
  const tenderAnchor=(digest,raw)=>({source_release:"2026Q4",source_sha256:digest.repeat(64),
    source_record_number:"919",observed_at:null,raw_value:raw});
  const citations=[tenderAnchor("c","10/11/2026 10:00:17"),tenderAnchor("d","10/11/2026 16:00")];
  data.tender_closing_clock_audit={schema_version:1,status:"assessed",coverage:{source_rows:2,decoded_rows:2,legacy_rows:0,unusable_bid_rows:0,date_only_rows:0,unusable_clock_rows:0,explicit_clock_rows:2,ambiguous_digest_groups:0,comparable_tender_days:1},
    leads:[{status:"unresolved_clock_difference",case_id:"philgeps:tender:501",bid_reference:"501",closing_date:"2026-11-10",observations:citations}]};
  data.tender_closing_date_audit={schema_version:1,status:"assessed",coverage:{comparable_tenders:1},
    leads:[{status:"unresolved_closing_date_difference",case_id:"philgeps:tender:501",bid_reference:"501",
      excluded_for_unresolved_closing_date:true,dates:[
        {normalized_value:"2026-11-10",observations:citations},
        {normalized_value:"2026-11-11",observations:[tenderAnchor("0","11/11/2026")]}]}]};
  data.award_contract_period_audit={schema_version:1,status:"assessed",coverage:{source_rows:1,decoded_rows:1,legacy_rows:0,
    unusable_award_rows:0,incomplete_period_rows:0,complete_period_rows:1,ambiguous_awards:0,assessed_awards:1},
    leads:[{case_id:"philgeps:award:501",award_reference:"501",status:"recorded_reversed_contract_period",
      effectivity_date:"2026-12-20",end_date:"2026-12-09",observations:[{source_release:"2026Q4",source_sha256:"e".repeat(64),
        source_record_number:"4321",observed_at:null,raw_effectivity_date:"20/12/2026",raw_end_date:"09/12/2026"}]}]};
  data.tender_notice_order_audit={schema_version:1,status:"assessed",coverage:{source_rows:1,decoded_rows:1,legacy_rows:0,
    unusable_bid_rows:0,incomplete_rows:0,indeterminate_rows:0,comparable_rows:1,bound_tenders:1,ambiguous_tenders:0,
    assessed_tenders:1,unassessed_tenders:0},leads:[{case_id:"philgeps:tender:501",bid_reference:"501",status:"recorded_closing_before_publication",
    observations:[{source_release:"2026Q4",source_sha256:"f".repeat(64),source_record_number:"123",observed_at:null,
      raw_published_date:"07/02/2026",raw_closing_date:"01/02/2026"}]}]};
  if(input!==undefined)data.award_tender_chronology_audit=input;
  // Neither the screen nor print may consult the scored Awards/Tender rows, saved notes, or browser storage.
  for(const k of ["award","tender","projects","model","saved_reviews","ranking","xai"])Object.defineProperty(data,k,{get(){assert.fail("read model data."+k);}});
  const tabs=["evidence","tenders"].map((k,i)=>{const t=node("button");t.dataset.section=k;t.setAttribute("aria-selected",!i);return t;});
  const ctx={id,node,data,tabs,document,URL,FICTIONAL_NOTICE:"Fictional",number:new Intl.NumberFormat("en-PH"),
    option(s,t,v){const o=node("option",t);o.value=v;s.append(o);},
    drawEvidenceWorksheet(e){e.append(node("p",priv));},
    window:{addEventListener(k,f){events[k]=f;},scrollTo(){},print(){prints.push(text(id("printDossier")));}}};
  for(const k of ["reviewLog","localStorage","sessionStorage","fetch"])Object.defineProperty(ctx,k,{get(){assert.fail("read private "+k);}});
  vm.runInNewContext(code+"\ninitializeEvidenceWorkspace();renderTenderClockAudit();renderTenderClosingDateAudit();renderAwardContractPeriodAudit();renderSourceAmountSyntaxAudit();renderTenderNoticeOrderAudit();renderAwardTenderChronologyAudit();initializeSourcePrintScope();",ctx);
  const select=id(order+"Select"),detail=id(order+"Detail"),picker=id(order+"Picker"),status=id(order+"Status");
  const choose=(v,kind=order)=>{const s=id(kind+"Select");s.value=v;s.focus();s.fire("change");};
  const open=(kind=order,want=true)=>{id(kind).open=want;id(kind).fire("toggle");};
  const before=()=>{events.beforeprint();return text(id("printDossier"));};
  const after=()=>{events.afterprint();assert.equal(text(id("printDossier")),"");};
  const tab=i=>vm.runInNewContext("selectTab(tabs["+i+"])",ctx);
  const click=(kind=order)=>{const b=id(kind+"Detail").querySelector("button");assert(b,"exact selection can print");
    const n=prints.length;b.fire("click");assert.equal(prints.length,n+1);return prints.at(-1);};
  return {id,select,detail,picker,status,choose,open,before,after,tab,click};
}
function neutral(f){
 const out=f.before();assert(out);
 assert.doesNotMatch(out,/philgeps:(?:award|tender):|20\/10\/2026|2:59:59 PM|10:00:17|20\/12\/2026|PREPARED_CASE_SENTINEL|UNSAVED_PRIVATE_SENTINEL/);
}
function exact(n,l,other){
 const out=text(n);
 assert(out.includes(l.case_id));assert(out.includes(l.tender_case_id));assert(out.includes(snap));
 assert(!out.includes(other.case_id));if(other.tender_case_id!==l.tender_case_id)assert(!out.includes(other.tender_case_id));
 for(const o of other.observations)assert(!out.includes(o.source_sha256));
 for(const token of [prep,priv,"10:00:17","20/12/2026","07/02/2026"])assert(!out.includes(token),token);
 assert.match(out,/Award Date \(raw cell\)/i);
 assert.match(out,/Award Reference No\. \(raw cell\)/i);assert.match(out,/Bid Reference No\. \(raw cell\)/i);assert.match(out,/Closing Date \(raw cell\)/i);
 assert.match(out,/does not establish|not (?:proof|establish)|does not prove/i);
 assert(!all(n).some(e=>e.tag==="a"),"do not invent a notice, supplement or source URL");
 for(const o of l.observations){
   const cite=all(n).find(e=>e.tag==="li" && text(e).includes(o.source_release) && text(e).includes(o.source_sha256));
   assert(cite,"exact source edition and digest");
   for(const raw of [o.raw_award_reference,o.raw_bid_reference,o.raw_award_date,o.raw_closing_date])
      assert(all(cite).some(e=>e.textContent.includes(raw)), "raw source cell including punctuation and whitespace: "+JSON.stringify(raw));
   assert.match(text(cite),new RegExp("row[^0-9]{0,20}"+o.source_record_number+"(?:[^0-9]|$)","i"));
   if(o.observed_at)assert(text(cite).includes(o.observed_at));
   else assert.match(text(cite),/not recorded|unavailable|not available/i);
 }
}
"""

@unittest.skipUnless(NODE, "Node.js is required for the dashboard JS regression")
class AwardTenderChronologyViewTests(unittest.TestCase):
    def check(self, checks):
        proc = subprocess.run([NODE, "-", str(ROOT / "dashboard_template.html")],
                              input=HARNESS + checks, encoding="utf-8", capture_output=True,
                              cwd=ROOT, timeout=25)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_unscored_awards_keep_both_reference_roles_and_same_row_cells_on_screen_and_print(self):
        self.check(r"""
assert(html.includes('for="awardTenderChronologyAuditSelect"'),"native select needs a label");
const r=report(),f=world(r);f.open();assert.equal(f.picker.hidden,false);
assert.deepEqual(f.select.children.filter(o=>o.value).map(o=>o.value).sort(),r.leads.map(l=>l.case_id).sort());
assert.match(text(f.status),/2/);assert.match(text(f.status),/3/);
for(const i of [0,1,0]){
 const l=r.leads[i],other=r.leads[1-i];f.choose(l.case_id);exact(f.detail,l,other);
 f.detail.append(priv);
 const out=f.click();assert.match(out,/Award-before-closing audit: source comparison/i);assert(!out.includes(priv));
 assert(f.before().includes(l.case_id));exact(f.id("printDossier"),l,other);f.after();
}
""")

    def test_coverage_absent_unavailable_no_comparable_and_assessed_zero_stay_distinct(self):
        self.check(r"""
const base={schema_version:1,status:"unavailable",leads:[]};
const none=world(),legacy=world({...base,coverage:null,reason:"observation_archive_unavailable"});
const unassessed=world({...base,coverage:{...emptyCounts(),source_rows:2,decoded_rows:2,incomplete_rows:1,
  indeterminate_rows:1,bound_awards:2,unassessed_awards:2}});
const zero=world({...base,status:"assessed",coverage:{...emptyCounts(),source_rows:1,decoded_rows:1,
  comparable_rows:1,bound_awards:1,assessed_awards:1}});
const bad=world({...base,status:"assessed",coverage:{...emptyCounts()}});
assert.match(text(none.status),/not included/i);assert.match(text(legacy.status),/archive.*unavailable/i);
assert.match(text(unassessed.status),/no .*comparable|no .*assess/i);
assert.match(text(zero.status),/no (?:recorded |supported )?(?:award.*before|lead|.*award.*preced)/i);
assert.match(text(bad.status),/invalid|incomplete|unsupported|malformed/i);
assert.equal(new Set([none,legacy,unassessed,zero,bad].map(f=>text(f.status))).size,5);
for(const f of [none,legacy,unassessed,zero,bad]){
 assert(f.picker.hidden);assert(!f.select.children.some(o=>o.value));assert(!text(f.detail));neutral(f);f.after();
}
""")

    def test_same_row_strict_chronology_and_bid_wide_consistency(self):
        self.check(r"""
const invalid=r=>{const f=world(r);assert(f.picker.hidden);assert.match(text(f.status),/invalid|incomplete|unsupported|malformed/i);
 assert(!text(f.detail));neutral(f);f.after();};
for(const [awardDay,closeDay] of [
 ["20/10/2026","19/10/2026"],["20/10/2026","20/10/2026"],
 ["20/10/2026","20/10/2026 15:00"],["20/10/2026 15:00","20/10/2026 15:00:59"],
 ["20/10/2026 15:00:00","20/10/2026 15:00"],["20/10/2026 03:00:00 PM","20/10/2026 15:00:00"],
 ["29/02/2025","01/03/2025"],["20/10/2026 14:00 PM","21/10/2026"],
 ["","21/10/2026"],["19/10/2026",""],
]){
 const r=report();Object.assign(r.leads[1].observations[0],{raw_award_date:awardDay,raw_closing_date:closeDay});invalid(r);
}
// Two definite reversals separately on one award do not override contradictory awarded days.
const disputed=report();
disputed.leads[0].observations[1]=observation("2026Q2","c","19","0501","509","18/10/2026","20/10/2026");
invalid(disputed);
// Two distinct awards can share one tender; its closing cell must still agree.
const s=report(),[a,b]=s.leads;
b.bid_reference=a.bid_reference;b.tender_case_id=a.tender_case_id;
Object.assign(b.observations[0],{raw_bid_reference:"000509",raw_award_date:"18/10/2026",raw_closing_date:"20/10/2026"});
const f=world(s);assert(!f.picker.hidden);assert.equal(f.select.children.filter(o=>o.value).length,2);
f.open();f.choose(b.case_id);exact(f.detail,b,a);
b.observations[0].raw_closing_date="21/10/2026";invalid(s);
""")

    def test_misbound_roles_aliases_source_anchors_and_partitions_fail_closed(self):
        self.check(r"""
for(const [why,change] of Object.entries({
  swappedAwardID:r=>r.leads[0].case_id="philgeps:tender:501",
  swappedTenderID:r=>r.leads[0].tender_case_id="philgeps:award:509",
  wrongBid:r=>r.leads[0].tender_case_id="philgeps:tender:501",
  wrongAward:r=>r.leads[0].case_id="philgeps:award:509",
  noncanonical:r=>r.leads[0].bid_reference="0509",
  changedRawAward:r=>r.leads[1].observations[0].raw_award_reference="00501",
  changedRawTender:r=>r.leads[1].observations[0].raw_bid_reference="00509",
  fabricatedLead:r=>r.leads[0].status="confirmed_violation",
  duplicateCase:r=>r.leads[1]={...r.leads[0]},
  duplicateLocator:r=>r.leads[0].observations[1]={...r.leads[0].observations[0]},
  aliasDifferentRawBid:r=>r.leads[0].observations[1].raw_bid_reference="509",
  aliasDifferentRawAward:r=>r.leads[0].observations[1].raw_award_reference="501",
  aliasDifferentRawDate:r=>r.leads[0].observations[1].raw_award_date+=" ",
  aliasDifferentRawClose:r=>r.leads[0].observations[1].raw_closing_date+=" ",
  sameLocatorAcrossAwards:r=>Object.assign(r.leads[1].observations[0],{source_release:"2026Q1",source_sha256:"a".repeat(64),source_record_number:"17"}),
  malformedDigest:r=>r.leads[1].observations[0].source_sha256="A".repeat(64),
  malformedRow:r=>r.leads[1].observations[0].source_record_number="00",
  malformedRelease:r=>r.leads[1].observations[0].source_release="2026Q5",
  missingTimestamp:r=>delete r.leads[1].observations[0].observed_at,
  malformedTimestamp:r=>r.leads[1].observations[0].observed_at="yesterday",
  noAnchors:r=>r.leads[1].observations=[],
  brokenPartition:r=>r.coverage.source_rows++,
  wrongRowsSum:r=>r.coverage.unlinked_rows++,
  wrongBound:r=>r.coverage.ambiguous_awards++,
  overbound:r=>{r.coverage.bound_awards+=10;r.coverage.unassessed_awards+=10;},
  moreCitationsThanRows:r=>{r.coverage.source_rows=3;r.coverage.decoded_rows=2;r.coverage.comparable_rows=2;
    r.coverage.bound_awards=2;r.coverage.assessed_awards=2;},
  nonInteger:r=>r.coverage.unusable_award_rows="0",
  unknownSchema:r=>r.schema_version=7,
})){
 const r=report();change(r);const f=world(r);assert(f.picker.hidden,why);assert(!f.select.children.some(o=>o.value),why);
 assert.match(text(f.status),/invalid|incomplete|unsupported|malformed/i,why);assert(!text(f.detail),why);neutral(f);
}
""")

    def test_adjacent_large_ids_retain_both_roles_and_alias_editions_are_consistent(self):
        self.check(r"""
const r=report(),[a,b]=r.leads,h="9007199254740992",k="9007199254740993";
for(const [l,award,bid] of [[a,h,k],[b,k,h]]){
 Object.assign(l,{award_reference:award,case_id:"philgeps:award:"+award,bid_reference:bid,tender_case_id:"philgeps:tender:"+bid});
 for(const o of l.observations)Object.assign(o,{raw_award_reference:" 0"+award+" ",raw_bid_reference:"00"+bid});
}
// Both source rows recur under both release labels for one digest; each edition has its own import stamp.
const row=b.observations[0];
Object.assign(row,{source_release:"2026Q1",source_sha256:"a".repeat(64),observed_at:stamp});
b.observations.push({...row,source_release:"2026Q2",observed_at:null});
r.coverage.source_rows++;r.coverage.decoded_rows++;r.coverage.comparable_rows++;
const f=world(r);assert(!f.picker.hidden);f.open();
for(const [l,other] of [[a,b],[b,a]]){
 f.choose(l.case_id);const out=f.click();assert(out.includes(l.case_id));assert(out.includes(l.tender_case_id));
 assert(!out.includes(other.case_id));assert(!out.includes(other.tender_case_id));f.after();
}
for(const mutate of [
 x=>x.leads[1].observations[0].observed_at=null,
 x=>x.leads[1].observations.pop(),
 x=>x.leads[1].observations[0].observed_at="2026-02-30T01:02:03Z",
 x=>x.leads[1].observations[0].raw_award_reference=" 0"+h+" ",
]){
 const copy=structuredClone(r);mutate(copy);const g=world(copy);
 assert(g.picker.hidden);assert.match(text(g.status),/invalid|incomplete|unsupported|malformed/i);neutral(g);
}
""")

    def test_print_intent_invalidated_across_selection_clear_collapse_and_tabs(self):
        self.check(r"""
const [a,b]=report().leads;
for(const change of ["switch","switch-back","clear","collapse","collapse-reopen","tab","tab-return"]){
 const f=world(report());f.open();f.choose(a.case_id);neutral(f);f.after();f.click();
 if(change.startsWith("switch"))f.choose(b.case_id);
 if(change==="switch-back")f.choose(a.case_id);
 if(change==="clear")f.choose("");
 if(change.startsWith("collapse"))f.open(order,false);
 if(change==="collapse-reopen")f.open(order,true);
 if(change.startsWith("tab"))f.tab(1);
 if(change==="tab-return")f.tab(0);
 neutral(f);f.after();
}
const f=world(report()),prepared=f.id("evidenceQueue").children[0];
prepared.fire("click");assert(f.before().includes(prep));f.after();
f.open();f.choose(a.case_id);neutral(f);f.after();f.open(order,false);neutral(f);f.after();
prepared.fire("click");assert(f.before().includes(prep));f.after();
for(const [kind,selection,marker] of [[clock,"philgeps:tender:501|2026-11-10","10:00:17"],
 [dates,"philgeps:tender:501","10:00:17"],[period,"philgeps:award:501","20/12/2026"],[notice,"philgeps:tender:501","07/02/2026"]]){
 f.open(kind);f.choose(selection,kind);neutral(f);f.after();f.click(kind);
 const prior=f.before();assert(prior.includes(marker));assert(!prior.includes("19/10/2026"));assert(!prior.includes("2:59:59 PM"));f.after();
 f.open(kind,false);f.open();f.choose(b.case_id);f.click();exact(f.id("printDossier"),b,a);f.after();f.open(order,false);
}
""")


if __name__ == "__main__":
    unittest.main()
