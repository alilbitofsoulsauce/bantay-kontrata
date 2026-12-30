"""Exercise the actual source-audit pickers, print buttons and browser print lifecycle."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")

FIXTURE = r"""
const assert = require("node:assert/strict"), vm = require("node:vm");
const source = require("node:fs").readFileSync(process.argv[1],"utf8");
function block(a,b) {
  const i=source.indexOf(a), j=source.indexOf(b,i+a.length);
  assert(i>=0 && j>i,a); return source.slice(i,j);
}
const code=[
  block("const evidencePackets =", "/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET"),
  block("const unverifiedEvidenceTitle =", "/* ---------- PRINTABLE MODEL TRIAGE DOSSIER"),
  block("function selectTab(", "tabs.forEach((tab, index)"),
  block("/* ---------- SOURCE-ONLY TENDER CLOSING-TIME AUDIT", "/* ---------- INITIALIZATION & EVENT WIRING"),
].join("\n");
const snap="0123456789abcdef".repeat(4), prep="PREPARED_PACKET_SENTINEL";
const clock="tenderClockAudit", dates="tenderClosingDateAudit", caseId=n=>"philgeps:tender:"+n;
const rows=(prefix, start)=>[0,1].map(i=>({raw_value:prefix+" <source> & "+i,
  source_release:"2026Q"+(3+i),source_record_number:String(start+i),
  source_sha256:(i?"b":"a").repeat(64),observed_at:i?null:"2026-11-30T09:15:00Z"}));
const clockLead=(day,start)=>({status:"unresolved_clock_difference",bid_reference:"101",case_id:caseId(101),
  closing_date:day,observations:rows("",start).map((r,i)=>({...r,
    raw_value:day.split("-").reverse().join("/")+(i?" 15:00:23":" 09:00:17")}))});
const dateLead=(bid,start)=>({status:"unresolved_closing_date_difference",bid_reference:bid,case_id:caseId(bid),
  excluded_for_unresolved_closing_date:true,dates:rows("other dates "+bid,start).map((row,i)=>({
    normalized_value:i?"2026-11-30":"2026-11-28",observations:[{...row,
      source_sha256:(i?"e":"d").repeat(64),raw_value:(i?"30/11/2026 ":"28/11/2026 ")+row.raw_value}]}))});
const timeCases=[clockLead("2026-10-19",1010),clockLead("2026-10-20",2020)];
const dateCases=[dateLead("101",3030),dateLead("404",4040)];
const all=n=>typeof n==="string"?[]:[n,...n.children.flatMap(all)];
const text=n=>typeof n==="string"?n:[n.textContent,...n.children.map(text)].join(" ").replace(/\s+/g," ").trim();
function world(){
  const elements=new Map(), events=new Map(), printCalls=[];
  const document={activeElement:null};
  function node(tag,txt="",className=""){
    const handlers=new Map(), attrs=new Map(), classes=new Set(className.split(" "));
    const n={tag,tagName:tag.toUpperCase(),dataset:{},textContent:String(txt),className,classes,children:[],attrs,
      hidden:false,open:false,value:"",disabled:false,id:"",parentElement:null,
      classList:{add(...vv){vv.forEach(v=>classes.add(v));}},
      append(...vv){for(const v of vv)if(typeof v!=="string")v.parentElement=this;this.children.push(...vv);},
      replaceChildren(...vv){this.children.forEach(v=>{if(typeof v!=="string")v.parentElement=null;});
        this.children=[];this.textContent="";this.append(...vv);},
      get isConnected(){return this.id==="evidence"||!!this.parentElement?.isConnected;},
      contains(other){return all(this).includes(other);},
      querySelector(sel){return all(this).slice(1).find(v=>sel[0]==="#"?v.id===sel.slice(1):
        sel[0]==="."?v.classes.has(sel.slice(1)):v.tag===sel)||null;},
      remove(){if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(v=>v!==this);this.parentElement=null;},
      focus(){document.activeElement=this;for(let p=this;p;p=p.parentElement)p.fire("focusin");},
      getAttribute(k){return attrs.get(k)??null;},
      setAttribute(k,v){attrs.set(k,String(v));if(k==="id")this.id=String(v);},
      addEventListener(k,v){handlers.set(k,[...(handlers.get(k)||[]),v]);},
      fire(k){const ev={type:k,target:this};this["on"+k]?.(ev);for(const fn of handlers.get(k)||[])fn(ev);},
      set innerHTML(_){assert.fail("source cells must stay literal text");}};
    return n;
  }
  const id=k=>{
    for(const item of elements.values()){const found=all(item).find(x=>x.id===k);if(found)return found;}
    if(!elements.has(k)){const item=node(k.endsWith("Select")?"select":"div");item.id=k;elements.set(k,item);}
    return elements.get(k);
  };
  id("evidence").append(id("evidenceQueue"),id("evidenceCase"));
  for(const kind of [clock,dates]){
    id("evidence").append(id(kind));id(kind).append(node("summary"),id(kind+"Picker"),id(kind+"Status"),id(kind+"Detail"));
    id(kind+"Picker").append(id(kind+"Select"));
  }
  const data={snapshot_id:snap,
    evidence_cases:[{id:"qa-packet",title:prep,source_type:"synthetic_example",summary:"unrelated prepared case",reviewer_prompt:"prepared prompt",source_limit:"prepared caveat"}],
    tender_closing_clock_audit:{schema_version:1,status:"assessed",coverage:{source_rows:4,decoded_rows:4,legacy_rows:0,unusable_bid_rows:0,date_only_rows:0,unusable_clock_rows:0,explicit_clock_rows:4,ambiguous_digest_groups:0,comparable_tender_days:2},leads:timeCases},
    tender_closing_date_audit:{schema_version:1,status:"assessed",coverage:{comparable_tenders:2},leads:dateCases}};
  for(const k of ["tender","award","projects","model"])Object.defineProperty(data,k,{get(){assert.fail("model data read: "+k);}});
  const tabs=["evidence","tenders"].map((key,i)=>{const tab=node("button");tab.dataset.section=key;tab.setAttribute("aria-selected",String(!i));return tab;});
  const ctx={id,node,data,document,tabs,FICTIONAL_NOTICE:"Training sample",URL,
    drawEvidenceWorksheet(p){p.append(node("p","PRIVATE_DRAFT_SENTINEL"));},
    option(target,title,value){const n=node("option",title);n.value=value;target.append(n);},
    window:{scrollTo(){},addEventListener(k,fn){events.set(k,fn);},print(){printCalls.push(text(id("printDossier")));}}};
  for(const k of ["reviewLog","localStorage","sessionStorage"])Object.defineProperty(ctx,k,{get(){assert.fail("private state accessed: "+k);}});
  vm.runInNewContext(code+"\ninitializeEvidenceWorkspace();renderTenderClockAudit();renderTenderClosingDateAudit();initializeSourcePrintScope();",ctx);
  function choose(kind,value){const s=id(kind+"Select");s.value=value;s.focus();s.fire("change");}
  function open(kind,want=true){const p=id(kind);p.open=want;p.fire("toggle");}
  function auditButton(kind){const b=all(id(kind+"Detail")).find(x=>x.tag==="button"&&/print/i.test(text(x)));
    assert(b,"missing print action on chosen audit source: "+kind);return b;}
  function before(){events.get("beforeprint")();return text(id("printDossier"));}
  function after(){events.get("afterprint")();assert.equal(text(id("printDossier")),"","afterprint clears the brief");}
  const tab=i=>vm.runInNewContext("selectTab(tabs["+i+"])",ctx);
  return {id,choose,open,auditButton,before,after,printCalls,tab};
}
function key(kind,lead){return lead.case_id+(kind===clock?"|"+lead.closing_date:"");}
function neutral(f){const out=f.before();assert(out,"instructions required");assert.doesNotMatch(out,/PREPARED_PACKET_SENTINEL|PRIVATE_DRAFT_SENTINEL|philgeps:tender:|<source>|09:00:17|15:00:23|Logical CSV row/i);}
function exact(f,kind,lead,out){
  assert(out.includes(snap),"full snapshot ID");assert(out.includes(lead.case_id),"exact tender identifier");
  const obs=kind===clock?lead.observations:lead.dates.flatMap(d=>d.observations);
  for(const day of kind===clock?[lead.closing_date]:lead.dates.map(d=>d.normalized_value))assert(out.includes(day),day);
  const ls=all(f.id("printDossier")).filter(x=>x.tag==="li");
  assert.equal(ls.length,obs.length,"exactly the selected observations");
  for(const row of obs){
    const cite=ls.map(text).find(t=>t.includes(row.raw_value));assert(cite,row.raw_value);
    for(const part of [row.source_release,row.source_sha256,row.source_record_number])assert(cite.includes(part),part);
    if(row.observed_at)assert(cite.includes(row.observed_at));else assert.match(cite,/import time not recorded/i);
  }
  assert.match(out,/logical CSV rows.*after the header/i);assert.match(out,/not text line numbers/i);
  assert.match(out,/signed notice/i);assert.match(out,/bulletin/i);assert.match(out,/do(?:es)? not establish|do not prove/i);
  assert.doesNotMatch(out,/PREPARED_PACKET_SENTINEL|PRIVATE_DRAFT_SENTINEL|anomaly score\s*[:=]\s*\d|Isolation Forest/i);
}
"""

@unittest.skipUnless(NODE, "Node.js is required for the dashboard JavaScript regression")
class TenderAuditPrintTests(unittest.TestCase):
    def check(self, body):
        run = subprocess.run([NODE, "-e", FIXTURE + body, str(ROOT / "dashboard_template.html")],
                             text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(run.returncode, 0, run.stderr + run.stdout)

    def test_exact_source_briefs_use_both_citation_anchors_and_no_other_case(self):
        self.check(r"""
for(const [kind,leads] of [[clock,timeCases],[dates,dateCases]]){
  const f=world();f.open(kind);
  for(const i of [0,1,0]){
    const lead=leads[i];f.choose(kind,key(kind,lead));
    f.id(kind+"Detail").append("PRIVATE_DRAFT_SENTINEL");  // No cloning the live case DOM.
    const n=f.printCalls.length;f.auditButton(kind).fire("click");
    assert.equal(f.printCalls.length,n+1);exact(f,kind,lead,f.printCalls.at(-1));
    exact(f,kind,lead,f.before());f.after();
  }
}
""")

    def test_native_print_is_neutral_for_audits_even_with_a_preselected_packet(self):
        self.check(r"""
const f=world();neutral(f);f.after();
for(const [kind,leads] of [[clock,timeCases],[dates,dateCases]]){
  f.open(kind);f.choose(kind,key(kind,leads[0]));neutral(f);f.after();
}
f.choose(clock,"");neutral(f);f.after();
f.open(clock,false);neutral(f);f.after();
f.open(dates,false);neutral(f);f.after();
f.id("evidence").hidden=true;neutral(f);f.after();
""")

    def test_delayed_beforeprint_cannot_follow_another_row_or_use_stale_sources(self):
        self.check(r"""
for(const [kind,leads] of [[clock,timeCases],[dates,dateCases]]){
  for(const change of ["change","clear","close","leave","change-back","close-reopen","leave-return"]){
    const f=world();f.open(kind);f.choose(kind,key(kind,leads[0]));f.auditButton(kind).fire("click");
    if(change==="change")f.choose(kind,key(kind,leads[1]));
    if(change==="clear")f.choose(kind,"");
    if(change==="close")f.open(kind,false);
    if(change==="leave")f.tab(1);
    if(change==="change-back"){f.choose(kind,key(kind,leads[1]));f.choose(kind,key(kind,leads[0]));}
    if(change==="close-reopen"){f.open(kind,false);f.open(kind,true);}
    if(change==="leave-return"){f.tab(1);f.tab(0);}
    neutral(f);f.after();
  }
}
""")

    def test_deliberate_prepared_native_intent_is_not_retained_after_an_audit_visit(self):
        self.check(r"""
const f=world();f.id("evidenceQueue").children[0].fire("click");assert(f.before().includes(prep));f.after();
f.open(clock);f.choose(clock,key(clock,timeCases[0]));neutral(f);f.after();f.open(clock,false);neutral(f);f.after();
f.id("evidenceQueue").children[0].fire("click");assert(f.before().includes(prep));f.after();
f.tab(1);f.tab(0);neutral(f);f.after();
""")

    def test_explicit_prepared_case_button_still_prints_the_requested_packet(self):
        self.check(r"""
const f=world();f.open(clock);f.choose(clock,key(clock,timeCases[0]));
const prepared=f.id("evidenceQueue").children[0];prepared.fire("click");
const button=all(f.id("evidenceCase")).find(n=>n.tag==="button"&&text(n)==="Print brief");
assert(button);button.fire("click");assert(f.printCalls.at(-1).includes(prep));
const out=f.before();assert(out.includes(prep));assert.doesNotMatch(out,/<source>|09:00:17|15:00:23|PRIVATE_DRAFT_SENTINEL/);f.after();
""")

if __name__ == "__main__":
    unittest.main()
