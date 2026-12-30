"""Regression tests for exact same-row award versus notice-budget evidence and exact private comparison print routing."""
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
const amount="sourceAmountSyntaxAudit", notice="tenderNoticeOrderAudit", chrono="awardTenderChronologyAudit", order="awardNoticeBudgetAudit";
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
function observation(rel,digest,n,award,bid,contract,abc,ts=stamp) {
  return {source_release:rel,source_sha256:digest.repeat(64),source_record_number:n,observed_at:ts,
    raw_award_reference:award,raw_bid_reference:bid,raw_contract_amount:contract,raw_approved_budget:abc};
}
const counts={source_rows:5,decoded_rows:4,legacy_rows:1,unusable_award_rows:0,unlinked_rows:0,incomplete_rows:0,
  comparable_rows:4,bound_awards:3,ambiguous_awards:0,assessed_awards:3,unassessed_awards:0};
const emptyCounts=()=>Object.fromEntries(Object.keys(counts).map(k=>[k,0]));
function lead(a,b,ca,abc,delta,os){return {case_id:"philgeps:award:"+a,award_reference:a,
    tender_case_id:"philgeps:tender:"+b,bid_reference:b,status:"recorded_award_above_notice_budget",
    contract_amount_centavos:ca,approved_budget_centavos:abc,difference_centavos:delta,observations:os};}
function report(){
 const x=observation("2026Q1","a","17"," 00501 ","0509"," ₱ 90,071,992,547,409.93 ","90071992547409.92");
 const alias={...x,source_release:"2026Q2",observed_at:null};
 const y=observation("2026Q3","b","42","000509"," 000501 ","1,000.25"," 890\t",null);
 return {schema_version:1,status:"assessed",coverage:{...counts},leads:[
    lead("501","509","9007199254740993","9007199254740992","1",[x,alias]),
    lead("509","501","100025","89000","11025",[y])]};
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
  for(const kind of [clock,dates,period,amount,notice,chrono,order]){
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
  data.award_tender_chronology_audit={schema_version:1,status:"assessed",coverage:{source_rows:1,decoded_rows:1,legacy_rows:0,
    unusable_award_rows:0,unlinked_rows:0,incomplete_rows:0,indeterminate_rows:0,comparable_rows:1,bound_awards:1,
    ambiguous_awards:0,assessed_awards:1,unassessed_awards:0},leads:[{case_id:"philgeps:award:501",award_reference:"501",
    tender_case_id:"philgeps:tender:509",bid_reference:"509",status:"recorded_award_before_closing",
    observations:[{source_release:"2026Q3",source_sha256:"c".repeat(64),source_record_number:"5331",observed_at:null,
      raw_award_date:"03/04/2026",raw_closing_date:"04/04/2026",raw_award_reference:"501",raw_bid_reference:"509"}]}]};
  if(input!==undefined)data.award_notice_budget_audit=input;
  // Neither the screen nor print may consult the scored Awards/Tender rows, saved notes, or browser storage.
  for(const k of ["award","tender","projects","model","saved_reviews","ranking","xai"])Object.defineProperty(data,k,{get(){assert.fail("read model data."+k);}});
  const tabs=["evidence","tenders"].map((k,i)=>{const t=node("button");t.dataset.section=k;t.setAttribute("aria-selected",!i);return t;});
  const ctx={id,node,data,tabs,document,URL,FICTIONAL_NOTICE:"Fictional",number:new Intl.NumberFormat("en-PH"),
    option(s,t,v){const o=node("option",t);o.value=v;s.append(o);},
    drawEvidenceWorksheet(e){e.append(node("p",priv));},
    window:{addEventListener(k,f){events[k]=f;},scrollTo(){},print(){prints.push(text(id("printDossier")));}}};
  for(const k of ["reviewLog","localStorage","sessionStorage","fetch"])Object.defineProperty(ctx,k,{get(){assert.fail("read private "+k);}});
  vm.runInNewContext(code+"\ninitializeEvidenceWorkspace();renderTenderClockAudit();renderTenderClosingDateAudit();renderAwardContractPeriodAudit();renderSourceAmountSyntaxAudit();renderTenderNoticeOrderAudit();renderAwardTenderChronologyAudit();renderAwardNoticeBudgetAudit();initializeSourcePrintScope();",ctx);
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
 assert.doesNotMatch(out,/philgeps:(?:award|tender):|90,071,992,547,409|1,000\.25|10:00:17|03\/04\/2026|PREPARED_CASE_SENTINEL|UNSAVED_PRIVATE_SENTINEL/);
}
function pesos(cents){
 const s=cents.padStart(3,"0"),d=s.slice(0,-2),tail=s.slice(-2);
 const groups=[];for(let i=d.length;i>0;i-=3)groups.push(d.slice(Math.max(0,i-3),i));
 return "₱"+groups.reverse().join(",")+"."+tail;
}
function exact(n,l,other){
 const out=text(n);
 for(const s of [l.case_id,l.tender_case_id,snap])assert(out.includes(s),s);
 assert(!out.includes(other.case_id));if(other.tender_case_id!==l.tender_case_id)assert(!out.includes(other.tender_case_id));
 for(const o of other.observations)assert(!out.includes(o.source_sha256));
 for(const token of [prep,priv,"10:00:17","03/04/2026"])assert(!out.includes(token),token);
 assert(!all(n).some(e=>e.tag==="a"),"no invented award, tender or amendment link");
 for(const [label,k] of [["Recorded Contract Amount","contract_amount_centavos"],["Notice-level ABC","approved_budget_centavos"],
     ["Numerical difference","difference_centavos"]])assert(out.includes(label+": "+pesos(l[k])),label+" should be exact");
 for(const label of ["Award Reference No.","Bid Reference No.","Contract Amount","Approved Budget of the Contract"])
   assert(out.includes(label+" (raw cell)"),label);
 assert.match(out,/scope|lot/i);assert.match(out,/does not|cannot|not (?:proof|evidence|an? )/i);
 for(const o of l.observations){
   const li=all(n).find(e=>e.tag==="li" && text(e).includes(o.source_release) && text(e).includes(o.source_sha256));
   assert(li,"exact release and file digest");
   for(const raw of [o.raw_award_reference,o.raw_bid_reference,o.raw_contract_amount,o.raw_approved_budget])
     assert(all(li).some(e=>e.textContent===raw),"literal cells including whitespace and grouping");
   assert.match(text(li),new RegExp("row[^0-9]{0,20}"+o.source_record_number+"(?:[^0-9]|$)","i"));
   if(o.observed_at)assert(text(li).includes(o.observed_at));else assert.match(text(li),/not recorded|unavailable|not available/i);
 }
}
function invalid(r,why){
 const f=world(r);assert(f.picker.hidden,why);assert(!f.select.children.some(o=>o.value),why);
 assert.match(text(f.status),/incomplete|unsupported|malformed|invalid/i,why);assert(!text(f.detail),why);neutral(f);
}
"""

@unittest.skipUnless(NODE, "Node.js is required for dashboard JS regression")
class AwardNoticeBudgetViewTests(unittest.TestCase):
    def check(self, checks):
        proc = subprocess.run([NODE, "-", str(ROOT / "dashboard_template.html")],
                              input=HARNESS + checks, encoding="utf-8", capture_output=True,
                              cwd=ROOT, timeout=25)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_unscored_awards_keep_four_raw_cells_and_exact_role_amounts_in_screen_and_print(self):
        self.check(r"""
assert(html.includes('for="awardNoticeBudgetAuditSelect"'),"native select must be labelled");
const r=report(),f=world(r);f.open();assert(!f.picker.hidden);
assert.deepEqual(f.select.children.filter(o=>o.value).map(o=>o.value).sort(),r.leads.map(l=>l.case_id).sort());
assert.match(text(f.status),/2/);assert.match(text(f.status),/3/);
for(const i of [0,1,0]){
 const l=r.leads[i],other=r.leads[1-i];f.choose(l.case_id);exact(f.detail,l,other);
 f.detail.append(priv);const out=f.click();assert.match(out,/award versus notice budget audit: source comparison/i);
 assert(!out.includes(priv));assert(f.before().includes(l.case_id));exact(f.id("printDossier"),l,other);f.after();
}
""")

    def test_absent_legacy_no_comparable_assessed_zero_and_malformed_are_distinct(self):
        self.check(r"""
const base={schema_version:1,status:"unavailable",leads:[]};
const none=world(),legacy=world({...base,coverage:null,reason:"observation_archive_unavailable"});
const unknown=world({...base,coverage:{...emptyCounts(),source_rows:2,decoded_rows:2,incomplete_rows:1,
  unlinked_rows:1,bound_awards:2,unassessed_awards:2}});
const zero=world({...base,status:"assessed",coverage:{...emptyCounts(),source_rows:1,decoded_rows:1,
  comparable_rows:1,bound_awards:1,assessed_awards:1}});
const bad=world({...base,status:"assessed",coverage:{...emptyCounts()}});
assert.match(text(none.status),/not included/i);assert.match(text(legacy.status),/archive.*unavailable/i);
assert.match(text(unknown.status),/no .*comparable|no .*assess/i);
assert.match(text(zero.status),/no .*above|no .*lead/i);
assert.match(text(bad.status),/incomplete|unsupported|malformed|invalid/i);
const states=[none,legacy,unknown,zero,bad];assert.equal(new Set(states.map(f=>text(f.status))).size,5);
for(const f of states){assert(f.picker.hidden);assert(!f.select.children.some(o=>o.value));assert(!text(f.detail));neutral(f);}
""")

    def test_arbitrary_length_centavos_adjacent_role_ids_and_single_cent_at_precision_boundary(self):
        self.check(r"""
const r=report(),[a,b]=r.leads,h="9007199254740992",k="9007199254740993";
for(const [l,award,bid] of [[a,h,k],[b,k,h]]){
 Object.assign(l,{award_reference:award,case_id:"philgeps:award:"+award,bid_reference:bid,tender_case_id:"philgeps:tender:"+bid});
 for(const o of l.observations)Object.assign(o,{raw_award_reference:" 0"+award+" ",raw_bid_reference:"00"+bid});
}
const zeros="0".repeat(4500),nines="9".repeat(4500);
a.contract_amount_centavos="1"+zeros+"00";a.approved_budget_centavos=nines+"99";a.difference_centavos="1";
for(const o of a.observations){o.raw_contract_amount="1"+zeros+".00";o.raw_approved_budget=nines+".99";}
const f=world(r);assert(!f.picker.hidden);f.open();f.choose(a.case_id);exact(f.detail,a,b);
f.click();exact(f.id("printDossier"),a,b);f.after();
for(const m of [x=>x.leads[0].contract_amount_centavos+="0",x=>x.leads[0].approved_budget_centavos=x.leads[0].contract_amount_centavos,
 x=>x.leads[0].difference_centavos="0",x=>x.leads[0].observations[0].raw_award_reference="0"+k]){
 const copy=structuredClone(r);m(copy);invalid(copy,"adjacent-large mismatch");
}
""")

    def test_raw_grammar_strict_comparison_and_role_wide_consistency(self):
        self.check(r"""
for(const token of ["",null,"N/A","0","0.00","-1","1e3","0.001","1,00.25","₱ 1 000.25","1₱000.25",
    "1.000,25","+1000.25","1000.250","1\n000.25","１０００.２５","1000.25\n"]){
 const r=report();r.leads[1].observations[0].raw_contract_amount=token;invalid(r,"unsupported amount");
}
for(const [field,value] of [["contract_amount_centavos",100025],["approved_budget_centavos","089000"],
    ["difference_centavos","11024"],["difference_centavos","-11025"],["contract_amount_centavos","100025.00"]]){
 const r=report();r.leads[1][field]=value;invalid(r,field);
}
for(const [raw,cents] of [["890","89000"],["889.99","88999"]]){
 const r=report();r.leads[1].observations[0].raw_contract_amount=raw;r.leads[1].contract_amount_centavos=cents;invalid(r,"not above");
}
// Multiple awards can share one notice budget; distinct award amounts remain independent.
const s=report(),[a,b]=s.leads;
b.bid_reference=a.bid_reference;b.tender_case_id=a.tender_case_id;
b.contract_amount_centavos="9007199254740995";b.approved_budget_centavos=a.approved_budget_centavos;b.difference_centavos="3";
Object.assign(b.observations[0],{raw_bid_reference:"0509",raw_contract_amount:"90,071,992,547,409.95",raw_approved_budget:"90071992547409.92"});
const f=world(s);assert(!f.picker.hidden);f.open();f.choose(b.case_id);exact(f.detail,b,a);
// Each individual subtraction remains internally correct; the shared ABC is now inconsistent.
b.observations[0].raw_approved_budget="90071992547409.91";b.approved_budget_centavos="9007199254740991";b.difference_centavos="4";invalid(s,"conflicting bid ABC");
""")

    def test_corrupt_roles_aliases_citations_timestamps_and_denominators_abstain(self):
        self.check(r"""
for(const [why,m] of Object.entries({
 swapped:r=>r.leads[0].case_id="philgeps:tender:501", swappedBid:r=>r.leads[0].tender_case_id="philgeps:award:509",
 wrongBid:r=>r.leads[0].bid_reference="501", wrongAward:r=>r.leads[1].observations[0].raw_award_reference="501",
 rawBid:r=>r.leads[1].observations[0].raw_bid_reference="509", badKey:r=>r.leads[0].award_reference="0501",
 falseStatus:r=>r.leads[0].status="verified_overpayment", dupAward:r=>r.leads[1]={...r.leads[0]},
 dupAnchor:r=>r.leads[0].observations[1]={...r.leads[0].observations[0]},
 wrongRawAlias:r=>r.leads[0].observations[1].raw_contract_amount="90071992547409.93",
 wrongBudgetAlias:r=>r.leads[0].observations[1].raw_approved_budget="₱90071992547409.92",
 wrongAwardAlias:r=>r.leads[0].observations[1].raw_award_reference="501", wrongBidAlias:r=>r.leads[0].observations[1].raw_bid_reference="509",
 sharedRow:r=>Object.assign(r.leads[1].observations[0],{source_release:"2026Q1",source_sha256:"a".repeat(64),source_record_number:"17"}),
 badDigest:r=>r.leads[1].observations[0].source_sha256="g".repeat(64), badRow:r=>r.leads[1].observations[0].source_record_number="01",
 badRelease:r=>r.leads[1].observations[0].source_release="2026Q0", missingStamp:r=>delete r.leads[1].observations[0].observed_at,
 badStamp:r=>r.leads[1].observations[0].observed_at="2026-02-30T00:00:00Z", noAnchors:r=>r.leads[1].observations=[],
 badPartition:r=>r.coverage.source_rows++, badRows:r=>r.coverage.incomplete_rows++, badBound:r=>r.coverage.unassessed_awards++,
 badRange:r=>r.coverage.comparable_rows="4", beyondRows:r=>{r.coverage.bound_awards+=10;r.coverage.unassessed_awards+=10},
 tooManyAnchors:r=>{r.coverage.source_rows=3;r.coverage.decoded_rows=2;r.coverage.comparable_rows=2;r.coverage.bound_awards=2;r.coverage.assessed_awards=2;},
 unknownVersion:r=>r.schema_version=0
})){const r=report();m(r);invalid(r,why);}
const r=report(),b=r.leads[1].observations[0];Object.assign(b,{source_release:"2026Q1",source_sha256:"a".repeat(64),observed_at:stamp});
r.leads[1].observations.push({...b,source_release:"2026Q2",observed_at:null});
r.coverage.source_rows++;r.coverage.decoded_rows++;r.coverage.comparable_rows++;
assert(!world(r).picker.hidden);b.observed_at=null;invalid(r,"inconsistent edition stamp");b.observed_at=stamp;
r.leads[1].observations.pop();invalid(r,"missing alias row");
""")

    def test_exact_token_endings_and_role_specific_outer_whitespace(self):
        self.check(r"""
for(const sep of ["\n","\r","\r\n","\u2028","\u2029"]){
 // Unlike raw IDs subject to Python str.strip(), monetary tokens permit only
 // ordinary space and horizontal tab padding. Do not strip a line break.
 for(const [label,transform] of Object.entries({
   rawContract:(b,o)=>o.raw_contract_amount="1,000.25"+sep,
   rawABC:(b,o)=>o.raw_approved_budget="890"+sep,
   sourceRelease:(b,o)=>o.source_release+=sep,
   sourceDigest:(b,o)=>o.source_sha256+=sep,
   sourceRecord:(b,o)=>o.source_record_number+=sep,
   importTime:(b,o)=>o.observed_at=stamp+sep,
   canonicalAward:(b,o)=>{b.award_reference+=sep;b.case_id="philgeps:award:"+b.award_reference;},
   canonicalBid:(b,o)=>{b.bid_reference+=sep;b.tender_case_id="philgeps:tender:"+b.bid_reference;},
   canonicalAmount:b=>b.contract_amount_centavos+=sep,
   canonicalBudget:b=>b.approved_budget_centavos+=sep,
   canonicalDifference:b=>b.difference_centavos+=sep,
 })){
  const r=report(),b=r.leads[1];transform(b,b.observations[0]);invalid(r,label);
 }
 const r=report(),b=r.leads[1],o=b.observations[0];
 o.raw_award_reference=sep+"000509"+sep;o.raw_bid_reference=sep+"00501"+sep;
 const f=world(r);assert(!f.picker.hidden);f.open();f.choose(b.case_id);exact(f.detail,b,r.leads[0]);
}
""")

    def test_explicit_source_print_never_substitutes_another_panel_or_saved_notes(self):
        self.check(r"""
const [a,b]=report().leads;
for(const change of ["switch","switch-back","clear","collapse","collapse-reopen","tab","tab-return"]){
 const f=world(report());f.open();f.choose(a.case_id);neutral(f);f.after();f.click();
 if(change.startsWith("switch"))f.choose(b.case_id);if(change==="switch-back")f.choose(a.case_id);
 if(change==="clear")f.choose("");if(change.startsWith("collapse"))f.open(order,false);if(change==="collapse-reopen")f.open(order,true);
 if(change.startsWith("tab"))f.tab(1);if(change==="tab-return")f.tab(0);neutral(f);f.after();
}
const f=world(report()),prepared=f.id("evidenceQueue").children[0];
prepared.fire("click");assert(f.before().includes(prep));f.after();
f.open();f.choose(a.case_id);neutral(f);f.after();f.open(order,false);neutral(f);f.after();
for(const [kind,selection,mark] of [[clock,"philgeps:tender:501|2026-11-10","10:00:17"],
 [period,"philgeps:award:501","20/12/2026"],[notice,"philgeps:tender:501","07/02/2026"],[chrono,"philgeps:award:501","03/04/2026"]]){
 f.open(kind);f.choose(selection,kind);neutral(f);f.after();f.click(kind);assert(f.before().includes(mark));assert(!f.before().includes("90,071,992,547,409"));f.after();
 f.open(kind,false);f.open();f.choose(b.case_id);f.click();exact(f.id("printDossier"),b,a);f.after();f.open(order,false);
}
""")


if __name__ == "__main__":
    unittest.main()
