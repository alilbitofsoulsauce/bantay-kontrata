"""Exercise the optional award-period panel and its exact, private-state-free print flow."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")

HARNESS = r"""
const assert=require("node:assert/strict"),vm=require("node:vm");
const html=require("node:fs").readFileSync(process.argv[1],"utf8");
const period="awardContractPeriodAudit", clock="tenderClockAudit", dates="tenderClosingDateAudit";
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
function row(i, start, end, digest="b"){
  return {source_release:"2026Q4",source_sha256:digest.repeat(64),source_record_number:String(i),
    observed_at:"2026-12-22T05:00:00Z",raw_effectivity_date:start,raw_end_date:end};
}
function report(){
  const coverage={source_rows:9,decoded_rows:8,legacy_rows:1,unusable_award_rows:1,incomplete_period_rows:1,
    complete_period_rows:6,ambiguous_awards:1,assessed_awards:3};
  // 2 reversed awards, 1 non-reversed, 1 ambiguous. Award 501 has two exact source citations.
  // The material below need not have a corresponding scored model record.
  const mk=(id,start,end,rows)=>({case_id:"philgeps:award:"+id,award_reference:id,
    status:"recorded_reversed_contract_period",effectivity_date:start,end_date:end,observations:rows});
  return {schema_version:1,status:"assessed",coverage,leads:[
    mk("501","2026-10-20","2026-10-19",[row(17,"20/10/2026 9:00 AM","19/10/2026"),row(42,"20/10/2026","19/10/2026 19:05","a")]),
    mk("825","2026-12-11","2026-12-01",[row(32,"11/12/2026","1/12/2026 15:01")]),
  ]};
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
  for(const kind of [clock,dates,period]){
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
  if(input!==undefined)data.award_contract_period_audit=input;
  // Neither the screen nor print may consult the scored Awards/Tender rows, saved notes, or browser storage.
  for(const k of ["award","tender","projects","model"])Object.defineProperty(data,k,{get(){assert.fail("read model data."+k);}});
  const tabs=["evidence","tenders"].map((k,i)=>{const t=node("button");t.dataset.section=k;t.setAttribute("aria-selected",!i);return t;});
  const ctx={id,node,data,tabs,document,URL,FICTIONAL_NOTICE:"Fictional",number:new Intl.NumberFormat("en-PH"),
    option(s,t,v){const o=node("option",t);o.value=v;s.append(o);},
    drawEvidenceWorksheet(e){e.append(node("p",priv));},
    window:{addEventListener(k,f){events[k]=f;},scrollTo(){},print(){prints.push(text(id("printDossier")));}}};
  for(const k of ["reviewLog","localStorage","sessionStorage"])Object.defineProperty(ctx,k,{get(){assert.fail("read private "+k);}});
  vm.runInNewContext(code+"\ninitializeEvidenceWorkspace();renderTenderClockAudit();renderTenderClosingDateAudit();renderAwardContractPeriodAudit();initializeSourcePrintScope();",ctx);
  const select=id(period+"Select"), detail=id(period+"Detail"),picker=id(period+"Picker"), status=id(period+"Status");
  const choose=v=>{select.value=v;select.focus();select.fire("change");};
  const open=(kind=period,want=true)=>{id(kind).open=want;id(kind).fire("toggle");};
  const before=()=>{events.beforeprint();return text(id("printDossier"));};
  const after=()=>{events.afterprint();assert.equal(text(id("printDossier")),"");};
  const tab=i=>vm.runInNewContext("selectTab(tabs["+i+"])",ctx);
  const click=()=>{const b=detail.querySelector("button");assert(b,"chosen source can print");const count=prints.length;b.fire("click");assert.equal(prints.length,count+1);return prints.at(-1);};
  return {id,select,detail,picker,status,choose,open,before,after,tab,click,prints};
}
function neutral(f){const s=f.before();assert(s);assert.doesNotMatch(s,/philgeps:(?:award|tender):|PREPARED_CASE_SENTINEL|UNSAVED_PRIVATE_SENTINEL|20\/10\/2026|11\/12\/2026/);}
function exact(n,lead){
  const out=text(n);for(const part of [lead.case_id,snap,lead.effectivity_date,lead.end_date])assert(out.includes(part),part);
  assert.match(out,/signed contract/i);assert.match(out,/amendment/i);assert.match(out,/not|cannot|doesn.t/i);
  assert(!all(n).some(x=>x.tag==="a"),"no award or tender URL in the period report");
  assert.doesNotMatch(out,/philgeps:tender:501|10:00:17|https?:\/\/|PREPARED_CASE_SENTINEL|UNSAVED_PRIVATE_SENTINEL|anomaly score\s*[:=]\s*\d/i);
  const lis=all(n).filter(e=>e.tag==="li").map(text);assert.equal(lis.length,lead.observations.length);
  for(const o of lead.observations){
    const citation=lis.find(s=>s.includes(o.source_sha256)&&s.includes(o.raw_effectivity_date)&&s.includes(o.raw_end_date));
    assert(citation,"same-row date pair and original digest");
    for(const part of [o.source_release,o.observed_at])assert(citation.includes(part),part);
    assert.match(citation,new RegExp("row[^0-9]{0,20}"+o.source_record_number+"(?:[^0-9]|$)","i"));
  }
}
"""

@unittest.skipUnless(NODE, "Node.js is required to execute the audit view")
class AwardPeriodAuditViewTests(unittest.TestCase):
    def run_js(self, checks):
        proc = subprocess.run([NODE, "-e", HARNESS + checks, str(ROOT / "dashboard_template.html")],
                              capture_output=True, encoding="utf-8", timeout=20, cwd=ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_exact_unscored_award_and_explicit_print_are_same_row_and_case(self):
        self.run_js(r"""
assert(html.includes('for="awardContractPeriodAuditSelect"'),"native picker has explicit label");
const r=report(),f=world(r);f.open();
assert.equal(f.picker.hidden,false);
assert.deepEqual(f.select.children.filter(n=>n.value).map(n=>n.value),r.leads.map(l=>l.case_id));
for(const i of [1,0,1]){
  const l=r.leads[i], other=r.leads[1-i];
  f.choose(l.case_id);exact(f.detail,l);assert(!text(f.detail).includes(other.case_id));
  f.detail.append(priv);
  const printed=f.click();assert(printed.includes(l.case_id));assert(!printed.includes(other.case_id));
  assert(!printed.includes(priv));assert(f.before().includes(l.case_id));
  exact(f.id("printDossier"),l);assert(!text(f.id("printDossier")).includes(other.case_id));f.after();
}
""")

    def test_absent_unavailable_ambiguous_and_assessed_zero_have_no_selectable_lead(self):
        self.run_js(r"""
const empty={source_rows:0,decoded_rows:0,legacy_rows:0,unusable_award_rows:0,incomplete_period_rows:0,
  complete_period_rows:0,ambiguous_awards:0,assessed_awards:0};
const unavailable=world({schema_version:1,status:"unavailable",reason:"observation_archive_unavailable",coverage:null,leads:[]});
const ambiguous=world({schema_version:1,status:"unavailable",coverage:{...empty,source_rows:2,decoded_rows:2,complete_period_rows:2,ambiguous_awards:1},leads:[]});
const zero=world({schema_version:1,status:"assessed",coverage:{...empty,source_rows:3,decoded_rows:3,complete_period_rows:3,assessed_awards:3},leads:[]});
const absent=world(undefined);
assert.match(text(absent.status),/not included/i);assert.match(text(unavailable.status),/unavailable/i);
assert.match(text(ambiguous.status),/unavailable|no .*assess/i);
assert.match(text(zero.status),/no |0 /i);assert.match(text(zero.status),/3/);
assert.equal(new Set([absent,unavailable,ambiguous,zero].map(f=>text(f.status))).size,4);
for(const f of [absent,unavailable,ambiguous,zero]){
  assert(f.picker.hidden);assert(!f.select.children.some(n=>n.value));assert.equal(text(f.detail),"");
  neutral(f);f.after();
}
""")

    def test_inconsistent_or_duplicate_evidence_is_not_displayed(self):
        self.run_js(r"""
for(const alter of [
  r=>r.leads[0].case_id="philgeps:tender:501",
  r=>r.leads[0].observations[0].raw_end_date="18/10/2026",
  r=>r.leads[0].observations[0].raw_effectivity_date+=" junk",
  r=>r.leads[0].observations[1]={...r.leads[0].observations[0]},
  r=>r.leads[1].observations[0].source_sha256="?",
  r=>r.leads[0].end_date=r.leads[0].effectivity_date,
  r=>r.coverage.complete_period_rows=0,
  r=>r.leads.push(r.leads[0]),
]){
 const r=report();alter(r);const f=world(r);assert(f.picker.hidden);assert(!f.select.children.some(n=>n.value));
 assert.match(text(f.status),/invalid|incomplete|unsupported|malformed/i);
 assert.equal(text(f.detail),"");neutral(f);
}
""")

    def test_delayed_and_ambient_print_never_substitute_another_case(self):
        self.run_js(r"""
const r=report(),[a,b]=r.leads;
for(const change of ["switch","clear","close","tab","switch-back","close-open","tab-return"]){
 const f=world(r);f.open();f.choose(a.case_id);neutral(f);f.after();f.click();
 if(change.startsWith("switch"))f.choose(b.case_id);
 if(change==="switch-back")f.choose(a.case_id);
 if(change==="clear")f.choose("");
 if(change.startsWith("close"))f.open(period,false);
 if(change==="close-open")f.open(period,true);
 if(change.startsWith("tab"))f.tab(1);
 if(change==="tab-return")f.tab(0);
 neutral(f);f.after();
}
const f=world(r);
const prepared=f.id("evidenceQueue").children[0];
prepared.fire("click");assert(f.before().includes(prep));f.after();
f.open();f.choose(b.case_id);neutral(f);f.after();f.open(period,false);neutral(f);f.after();
prepared.fire("click");assert(f.before().includes(prep));f.after();
for(const kind of [clock,dates]){
 f.open(kind);
 const sel=f.id(kind+"Select");sel.focus();sel.value=kind===clock?"philgeps:tender:501|2026-11-10":"philgeps:tender:501";sel.fire("change");
 neutral(f);f.after();
 const b=f.id(kind+"Detail").querySelector("button");assert(b);b.fire("click");
 const out=f.before();assert(out.includes("philgeps:tender:501"));assert(out.includes("10:00:17"));
 assert(!out.includes("philgeps:award:501"));f.after();f.open(kind,false);
 f.open();f.choose(a.case_id);f.click();exact(f.id("printDossier"),a);f.after();f.open(period,false);
}
""")

if __name__ == "__main__":
    unittest.main()
