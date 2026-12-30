"""Source-only amount diagnostics: role binding, validation and the actual dashboard print lifecycle."""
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
const amount="sourceAmountSyntaxAudit";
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

const stamp="2026-05-06T10:00:00Z";
const counts={source_rows:3,decoded_rows:2,legacy_rows:1,ordinary_cells:2,ambiguous_punctuation_cells:2,
  unclassified_cells:0,unbound_cells:0,conflicting_case_fields:0,assessed_case_fields:2};
function raw(source,release,n,token,syntax,when) {
  return {source_sha256:source.repeat(64),source_release:release,source_record_number:n,raw_value:token,syntax,observed_at:when};
}
// Both fields actually can come from the same national CSV row. Never merge those cells by case number or row.
function report() { return {schema_version:1,status:"assessed",coverage:{...counts},leads:[
  {case_id:"philgeps:award:501",field:"contract_amount_php",status:"apparent_normalization_agreement",normalized_value:"1250.50",
   observations:[raw("a","2026Q1","17","₱ 1,250.5","ordinary",stamp),
                 raw("b","2026Q2","42"," 1,25,0.50 ","ambiguous_punctuation",null)]},
  {case_id:"philgeps:tender:501",field:"approved_budget_php",status:"apparent_normalization_agreement",normalized_value:"987.40",
   observations:[raw("a","2026Q1","17","98₱7.4","ambiguous_punctuation",stamp),
                 raw("b","2026Q2","42","₱ 987.4","ordinary",null)]},
]}; }
const key=lead=>lead.case_id+"|"+lead.field;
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
  for(const kind of [clock,dates,period,amount]){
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
  if(input!==undefined)data.source_amount_syntax_audit=input;
  // Neither the screen nor print may consult the scored Awards/Tender rows, saved notes, or browser storage.
  for(const k of ["award","tender","projects","model","saved_reviews","ranking","xai"])Object.defineProperty(data,k,{get(){assert.fail("read model data."+k);}});
  const tabs=["evidence","tenders"].map((k,i)=>{const t=node("button");t.dataset.section=k;t.setAttribute("aria-selected",!i);return t;});
  const ctx={id,node,data,tabs,document,URL,FICTIONAL_NOTICE:"Fictional",number:new Intl.NumberFormat("en-PH"),
    option(s,t,v){const o=node("option",t);o.value=v;s.append(o);},
    drawEvidenceWorksheet(e){e.append(node("p",priv));},
    window:{addEventListener(k,f){events[k]=f;},scrollTo(){},print(){prints.push(text(id("printDossier")));}}};
  for(const k of ["reviewLog","localStorage","sessionStorage","fetch"])Object.defineProperty(ctx,k,{get(){assert.fail("read private "+k);}});
  vm.runInNewContext(code+"\ninitializeEvidenceWorkspace();renderTenderClockAudit();renderTenderClosingDateAudit();renderAwardContractPeriodAudit();renderSourceAmountSyntaxAudit();initializeSourcePrintScope();",ctx);
  const select=id(amount+"Select"),detail=id(amount+"Detail"),picker=id(amount+"Picker"),status=id(amount+"Status");
  const choose=(v,kind=amount)=>{const s=id(kind+"Select");s.value=v;s.focus();s.fire("change");};
  const open=(kind=amount,want=true)=>{id(kind).open=want;id(kind).fire("toggle");};
  const before=()=>{events.beforeprint();return text(id("printDossier"));};
  const after=()=>{events.afterprint();assert.equal(text(id("printDossier")),"");};
  const tab=i=>vm.runInNewContext("selectTab(tabs["+i+"])",ctx);
  const click=(kind=amount)=>{const b=id(kind+"Detail").querySelector("button");assert(b,"exact selection can print");
    const n=prints.length;b.fire("click");assert.equal(prints.length,n+1);return prints.at(-1);};
  return {id,select,detail,picker,status,choose,open,before,after,tab,click};
}
function neutral(f){const txt=f.before();assert(txt);assert.doesNotMatch(txt,
  /philgeps:(?:award|tender):|1250\.50|987\.40|10:00:17|20\/12\/2026|PREPARED_CASE_SENTINEL|UNSAVED_PRIVATE_SENTINEL/);}
function exact(n,lead,other){
  const txt=text(n);
  for(const wanted of [lead.case_id,lead.normalized_value,snap])assert(txt.includes(wanted),wanted);
  for(const forbidden of [other.case_id,other.normalized_value,prep,priv,"10:00:17","20/12/2026"])assert(!txt.includes(forbidden),forbidden);
  assert.match(txt,lead.field==="contract_amount_php"?/award contract amount|contract amount/i:/tender (?:approved budget|abc)|approved budget/i);
  assert.match(txt,/parser/i);assert.match(txt,/not (?:a |the )?(?:confirmed|verified)|not confirm|not establish|not proof/i);
  assert(!all(n).some(el=>el.tag==="a"),"no invented source URL");
  assert.doesNotMatch(txt,/https?:\/\/|(?:score|ratio)\s*[:=]\s*[0-9]/i);
  for(const o of lead.observations){
    const cite=all(n).find(e=>e.tag==="li"&&all(e).some(t=>String(t.textContent).includes(o.raw_value)));
    assert(cite,"original literal cell, including padding: "+JSON.stringify(o.raw_value));
    const tag=text(cite);
    for(const wanted of [o.source_sha256,o.source_release])assert(tag.includes(wanted),wanted);
    assert.match(tag,new RegExp("row[^0-9]{0,20}"+o.source_record_number+"(?:[^0-9]|$)","i"));
    assert.match(tag,o.syntax==="ordinary"?/ordinary/i:/ambiguous punctuation/i);
    if(o.observed_at)assert(tag.includes(o.observed_at));else assert.match(tag,/import.*not recorded|not recorded.*import/i);
  }
}
"""

@unittest.skipUnless(NODE, "Node.js is required for the dashboard JS regression")
class SourceAmountSyntaxViewTests(unittest.TestCase):
    def check(self, checks):
        # Feed the source through stdin, not the Windows command line.
        proc = subprocess.run([NODE, "-", str(ROOT / "dashboard_template.html")],
                              input=HARNESS + checks, encoding="utf-8", capture_output=True,
                              cwd=ROOT, timeout=25)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_unscored_colliding_501s_keep_roles_cells_and_print_separate(self):
        self.check(r"""
assert(html.includes('for="sourceAmountSyntaxAuditSelect"'),"native picker has an explicit label");
const r=report(),f=world(r);f.open();assert.equal(f.picker.hidden,false);
assert.deepEqual(f.select.children.filter(n=>n.value).map(n=>n.value).sort(),r.leads.map(key).sort());
for(const index of [0,1,0]){
 const l=r.leads[index],other=r.leads[1-index];f.choose(key(l));exact(f.detail,l,other);
 f.detail.append(priv);const printed=f.click();assert.match(printed,/Source amount syntax audit: source comparison/i);
 assert(!printed.includes(priv));assert(f.before().includes(l.case_id));exact(f.id("printDossier"),l,other);
 assert.match(f.before(),/logical CSV rows.*after the header/i);f.after();
}
""")

    def test_coverage_absent_unavailable_and_assessed_without_a_lead_are_distinct(self):
        self.check(r"""
const empty=Object.fromEntries(Object.keys(counts).map(k=>[k,0]));
const base={schema_version:1,status:"unavailable",leads:[]};
const absent=world(),archive=world({...base,reason:"observation_archive_unavailable",coverage:null});
const unassessed=world({...base,coverage:{...empty,source_rows:2,legacy_rows:2}});
const zero=world({...base,status:"assessed",coverage:{...counts,ordinary_cells:4,ambiguous_punctuation_cells:0}});
assert.match(text(absent.status),/not included/i);assert.match(text(archive.status),/unavailable/i);
assert.match(text(unassessed.status),/unavailable|no .*assess/i);
assert.match(text(zero.status),/no |0 /i);assert.match(text(zero.status),/2/);
assert.equal(new Set([absent,archive,unassessed,zero].map(f=>text(f.status))).size,4);
for(const f of [absent,archive,unassessed,zero]){assert(f.picker.hidden);assert(!f.select.children.some(o=>o.value));assert(!text(f.detail));neutral(f);f.after();}
""")

    def test_invalid_role_pair_cell_binding_alias_and_coverage_fail_closed(self):
        self.check(r"""
for(const [name,alter] of Object.entries({
 wrongRole:r=>r.leads[0].field="approved_budget_php",
 badID:r=>r.leads[0].case_id="philgeps:award:0501",
 unknownVerdict:r=>r.leads[0].status="verified_overpayment",
 wrongOutput:r=>r.leads[0].normalized_value="1250.51",
 wrongPrecision:r=>r.leads[0].normalized_value="1250.5",
 labelContradictsCell:r=>r.leads[0].observations[1].syntax="ordinary",
 unsupported:r=>r.leads[0].observations[1].raw_value="1.25050e3",
 unknownSyntax:r=>r.leads[1].observations[0].syntax="confirmed",
 badLocator:r=>r.leads[0].observations[0].source_record_number="01",
 badDigest:r=>r.leads[0].observations[0].source_sha256="A".repeat(64),
 duplicateCell:r=>r.leads[0].observations.push({...r.leads[0].observations[0]}),
 aliasOnly:r=>r.leads[0].observations[0].source_sha256=r.leads[0].observations[1].source_sha256,
 duplicateCase:r=>r.leads[1]=r.leads[0],
 missingOrdinary:r=>Object.assign(r.leads[0].observations[0],{raw_value:"125,0.50",syntax:"ambiguous_punctuation"}),
 invalidRows:r=>r.coverage.source_rows++,
 invalidCells:r=>r.coverage.unbound_cells++,
 overstatedLeads:r=>r.coverage.assessed_case_fields=1,
 negative:r=>r.coverage.conflicting_case_fields=-1,
 unsupportedSchema:r=>r.schema_version=2,
})){const r=report();alter(r);const f=world(r);assert(f.picker.hidden,name);assert(!f.select.children.some(n=>n.value),name);
 assert(!text(f.detail),name);assert.match(text(f.status),/invalid|incomplete|unsupported|malformed/i,name);neutral(f);}
""")

    def test_suppressed_leads_cannot_turn_impossible_coverage_into_assessed_zero(self):
        self.check(r"""
for(const keep of [0,1]) {
 // Any assessed group with at least one ambiguous spelling and two distinct eligible digests
 // has a cross-digest ordinary/ambiguous pair; otherwise it needs two ordinary cells.
 const r=report();r.leads.length=keep;const f=world(r);
 assert(f.picker.hidden);assert.match(text(f.status),/invalid|incomplete|unsupported|malformed/i);
 assert(!text(f.detail));neutral(f);
}
const ordinary=report();ordinary.leads=[];
ordinary.coverage.ordinary_cells=4;ordinary.coverage.ambiguous_punctuation_cells=0;
const ok=world(ordinary);assert.match(text(ok.status),/no apparent/i);
""")

    def test_exact_cents_above_number_precision(self):
        self.check(r"""
const r=report(),l=r.leads[0],bad=r.leads[1];
l.normalized_value="90071992547409911.27";l.observations[0].raw_value="90,071,992,547,409,911.27";
l.observations[1].raw_value="9007199254740,9911.27";
const f=world(r);f.open();f.choose(key(l));exact(f.detail,l,bad);
l.observations[1].raw_value="9007199254740,9911.26";const invalid=world(r);
assert(invalid.picker.hidden,"a one-cent difference is not agreement, including above IEEE-754 precision");neutral(invalid);
""")

    def test_pending_and_ambient_print_never_fall_back_to_another_case(self):
        self.check(r"""
const [a,b]=report().leads;
for(const change of ["switch","switch-back","clear","collapse","collapse-reopen","tab","tab-return"]){
 const f=world(report());f.open();f.choose(key(a));neutral(f);f.after();f.click();
 if(change.startsWith("switch"))f.choose(key(b));
 if(change==="switch-back")f.choose(key(a));
 if(change==="clear")f.choose("");
 if(change.startsWith("collapse"))f.open(amount,false);
 if(change==="collapse-reopen")f.open(amount,true);
 if(change.startsWith("tab"))f.tab(1);
 if(change==="tab-return")f.tab(0);
 neutral(f);f.after();
}
const f=world(report()),prepared=f.id("evidenceQueue").children[0];
prepared.fire("click");assert(f.before().includes(prep));f.after();
f.open();f.choose(key(a));neutral(f);f.after();f.open(amount,false);neutral(f);f.after();
prepared.fire("click");assert(f.before().includes(prep));f.after();
for(const [kind,selection,marker] of [[clock,"philgeps:tender:501|2026-11-10","10:00:17"],
 [dates,"philgeps:tender:501","10:00:17"],[period,"philgeps:award:501","20/12/2026"]]){
 f.open(kind);f.choose(selection,kind);neutral(f);f.after();f.click(kind);
 const output=f.before();assert(output.includes(marker));assert(!output.includes(a.normalized_value));assert(!output.includes(b.normalized_value));f.after();
 f.open(kind,false);f.open();f.choose(key(b));f.click();exact(f.id("printDossier"),b,a);f.after();f.open(amount,false);
}
""")


if __name__ == "__main__":
    unittest.main()
