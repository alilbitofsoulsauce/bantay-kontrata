"""Check exact award notice status context, source card routing, and private print isolation."""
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
const amount="sourceAmountSyntaxAudit", notice="tenderNoticeOrderAudit", chrono="awardTenderChronologyAudit", budget="awardNoticeBudgetAudit", ref="awardBidReferenceAudit", order="awardStatusContext";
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


const stamp="2026-12-23T07:08:09.345Z", aID="9007199254740992", bID="9007199254740993";
function row(release,digest,n,award,bid,amount,status,ts=stamp){
 return {source_release:release,source_sha256:digest.repeat(64),source_record_number:n,observed_at:ts,
 raw_award_reference:award,raw_bid_reference:bid,raw_contract_amount:amount,raw_award_notice_status:status};
}
function context(award,bid,observations){return {case_id:"philgeps:award:"+award,award_reference:award,
  tender_case_id:"philgeps:tender:"+bid,bid_reference:bid,status:"recorded_cancel_label",observations};}
const counts={source_rows:10,decoded_rows:9,legacy_rows:1,unusable_award_rows:0,eligible_cancel_rows:4,
 eligible_posted_rows:3,other_bound_rows:2,bound_awards:5,ambiguous_awards:1,assessed_awards:3,unassessed_awards:1,context_awards:2};
const emptyCounts=()=>Object.fromEntries(Object.keys(counts).map(k=>[k,0]));
function report(){
 const a=row("2026Q1","1","117"," 00"+aID+" "," 00"+bID+"\t","₱80,000.00","Cancel");
 return {schema_version:1,status:"assessed",coverage:{...counts},contexts:[
 context(aID,bID,[a,{...a,source_release:"2026Q2",observed_at:null},
 row("2026Q3","2","42",aID,bID,"81000","Posted"),
 row("2026Q4","3","9",aID,"","","<literal &amp; competing>")]),
 context(bID,bID,[row("2026Q3","4","1",bID,bID,"0.00","Cancel",null)])]};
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
  for(const kind of [clock,dates,period,amount,notice,chrono,budget,ref,order]){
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
  if(input!==undefined)data.award_status_context=input;
  // Neither the screen nor print may consult the scored Awards/Tender rows, saved notes, or browser storage.
  for(const k of ["award","tender","projects","model","saved_reviews","ranking","xai"])Object.defineProperty(data,k,{get(){assert.fail("read model data."+k);}});
  const tabs=["evidence","tenders"].map((k,i)=>{const t=node("button");t.id=k+"-tab";nodes.set(t.id,t);t.dataset.section=k;t.setAttribute("aria-selected",!i);return t;});
  const ctx={id,node,data,tabs,document,URL,FICTIONAL_NOTICE:"Fictional",number:new Intl.NumberFormat("en-PH"),
    option(s,t,v){const o=node("option",t);o.value=v;s.append(o);},
    drawEvidenceWorksheet(e){e.append(node("p",priv));},
    window:{addEventListener(k,f){events[k]=f;},scrollTo(){},print(){prints.push(text(id("printDossier")));}}};
  for(const k of ["reviewLog","localStorage","sessionStorage","fetch"])Object.defineProperty(ctx,k,{get(){assert.fail("read private "+k);}});
  vm.runInNewContext(code+"\ninitializeEvidenceWorkspace();renderTenderClockAudit();renderTenderClosingDateAudit();renderAwardContractPeriodAudit();renderSourceAmountSyntaxAudit();renderTenderNoticeOrderAudit();renderAwardTenderChronologyAudit();renderAwardNoticeBudgetAudit();renderAwardBidReferenceAudit();renderAwardStatusContext();initializeSourcePrintScope();",ctx);
  const select=id(order+"Select"),detail=id(order+"Detail"),picker=id(order+"Picker"),status=id(order+"Status");
  const choose=(v,kind=order)=>{const s=id(kind+"Select");s.value=v;s.focus();s.fire("change");};
  const open=(kind=order,want=true)=>{id(kind).open=want;id(kind).fire("toggle");};
  const before=()=>{events.beforeprint();return text(id("printDossier"));};
  const after=()=>{events.afterprint();assert.equal(text(id("printDossier")),"");};
  const tab=i=>vm.runInNewContext("selectTab(tabs["+i+"])",ctx);
  const click=(kind=order)=>{const b=id(kind+"Detail").querySelector("button");assert(b,"exact selection can print");
    const n=prints.length;b.fire("click");assert.equal(prints.length,n+1);return prints.at(-1);};
  return {ctx,node,id,select,detail,picker,status,choose,open,before,after,tab,click};
}

const malformed=/incomplete|unsupported|malformed|invalid/i;
function neutral(f){
 const out=f.before();assert(out);
 assert.doesNotMatch(out,/philgeps:(?:award|tender):|10:00:17|PREPARED_CASE_SENTINEL|UNSAVED_PRIVATE_SENTINEL/);
}
function invalid(r,why){
 const f=world(r);assert(f.picker.hidden,why);assert(!f.select.children.some(o=>o.value),why);
 assert.match(text(f.status),malformed,why);assert(!text(f.detail),why);neutral(f);
}
function exact(n,c){
 const out=text(n);assert(out.includes(c.case_id));assert(out.includes(c.tender_case_id));assert(out.includes(snap));
 assert(!out.includes("philgeps:award:"+(c.award_reference===aID?bID:aID)));assert(!out.includes(priv));
 assert(!out.includes(prep));assert(!out.includes("10:00:17"));assert(!all(n).some(e=>e.tag==="a"));
 for(const o of c.observations){
  const li=all(n).find(e=>e.tag==="li" && text(e).includes(o.source_release) && text(e).includes(o.source_sha256)
   && new RegExp("row[^0-9]{0,20}"+o.source_record_number+"(?:[^0-9]|$)","i").test(text(e)));
  assert(li,"exact release/digest/logical row");if(o.observed_at)assert(text(li).includes(o.observed_at));
  for(const k of ["raw_award_reference","raw_bid_reference","raw_contract_amount","raw_award_notice_status"])
    assert(all(li).some(e=>e.tag==="strong" && e.textContent===o[k]),k+" must preserve literal cell "+o[k]);
 }
 assert.match(out,/Award Notice Status/i);assert.match(out,/Contract Amount/i);
}
"""
@unittest.skipUnless(NODE, "Node.js is required for dashboard JS regression")
class AwardStatusContextViewTests(unittest.TestCase):
    def check(self, checks):
        proc = subprocess.run([NODE, "-", str(ROOT / "dashboard_template.html")],
                              input=HARNESS + checks, encoding="utf-8", capture_output=True,
                              cwd=ROOT, timeout=25)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_source_only_exact_citations_include_competing_partial_and_alias_rows(self):
        self.check(r"""
assert(html.includes('for="awardStatusContextSelect"'));
const r=report(),f=world(r);f.open();assert(!f.picker.hidden,text(f.status));
assert.deepEqual(f.select.children.filter(o=>o.value).map(o=>o.value).sort(),r.contexts.map(c=>c.case_id).sort());
for(const c of [r.contexts[0],r.contexts[1],r.contexts[0]]){
 f.choose(c.case_id);exact(f.detail,c);
 f.detail.append(priv);f.click();exact(f.id("printDossier"),c);f.after();
}
""")

    def test_absence_legacy_unavailable_ambiguous_and_assessed_zero_not_clearance(self):
        self.check(r"""
const base={schema_version:1,status:"unavailable",contexts:[]};
const none=world(),legacy=world({...base,coverage:null,reason:"observation_archive_unavailable"});
const unknown=world({...base,coverage:{...emptyCounts(),source_rows:1,decoded_rows:1,other_bound_rows:1,
 bound_awards:1,unassessed_awards:1}});
const ambiguous=world({...base,coverage:{...emptyCounts(),source_rows:2,decoded_rows:2,
 eligible_cancel_rows:1,eligible_posted_rows:1,bound_awards:1,ambiguous_awards:1}});
const zero=world({...base,status:"assessed",coverage:{...emptyCounts(),source_rows:1,decoded_rows:1,
 eligible_posted_rows:1,bound_awards:1,assessed_awards:1}});
assert.match(text(none.status),/not included/i);assert.match(text(legacy.status),/unavailable/i);
assert.match(text(unknown.status),/no .*assess|not assess|unavailable/i);
assert.match(text(ambiguous.status),/ambiguous/i);assert.match(text(zero.status),/no .*context|no .*Cancel|0 .*context/i);
assert.notEqual(text(unknown.status),text(zero.status));assert.notEqual(text(unknown.status),text(legacy.status));
for(const f of [none,legacy,unknown,ambiguous,zero]){
 assert(f.picker.hidden);assert(!f.select.children.some(o=>o.value));assert(!text(f.detail));neutral(f);
}
""")

    def test_roles_joint_literal_trigger_and_non_placeholder_bid_veto(self):
        self.check(r"""
for(const [why,mutate] of Object.entries({
 duplicate:r=>r.contexts.push(r.contexts[0]),noRows:r=>r.contexts[1].observations=[],
 swapped:r=>r.contexts[1].case_id="philgeps:tender:"+bID,wrongTender:r=>r.contexts[0].tender_case_id="philgeps:tender:"+aID,
 wrongType:r=>r.contexts[1].bid_reference=Number(bID),wrongRawAward:r=>r.contexts[1].observations[0].raw_award_reference=aID,
 wrongStatus:r=>r.contexts[0].status="verified_cancellation",missingAmount:r=>delete r.contexts[0].observations[2].raw_contract_amount,
 rivalBid:r=>r.contexts[0].observations[3].raw_bid_reference=aID,invalidBid:r=>r.contexts[0].observations[3].raw_bid_reference="ABC",
 padded:r=>r.contexts[1].observations[0].raw_award_notice_status=" Cancel ",synonym:r=>r.contexts[1].observations[0].raw_award_notice_status="Cancelled",
 badAmount:r=>r.contexts[1].observations[0].raw_contract_amount="1,25.00",split:r=>{const x=r.contexts[1].observations[0];r.contexts[1].observations.push({...x,source_record_number:"2",raw_award_notice_status:""});x.raw_contract_amount="";},
 noBid:r=>r.contexts[1].observations[0].raw_bid_reference="",unicode:r=>r.contexts[0].observations[3].raw_bid_reference="１２",
})){const r=report();mutate(r);invalid(r,why);}
""")

    def test_malformed_coverage_source_anchors_and_aliases_fail_closed(self):
        self.check(r"""
for(const [why,mutate] of Object.entries({
 impossibleSingleCancelAmbiguity:r=>{r.contexts=[];r.coverage={...emptyCounts(),source_rows:2,decoded_rows:2,bound_awards:2,assessed_awards:1,ambiguous_awards:1,eligible_cancel_rows:1,eligible_posted_rows:1};},
 wrongVersion:r=>r.schema_version=2,unknownCount:r=>r.coverage.other_bound_rows=null,wrongPartition:r=>r.coverage.legacy_rows++,
 badBound:r=>r.coverage.unassessed_awards++,badRows:r=>r.coverage.eligible_posted_rows++,
 wrongList:r=>r.coverage.context_awards--,noCancelCapacity:r=>{r.coverage.other_bound_rows+=3;r.coverage.eligible_cancel_rows-=3;},
 noNoncontextPosted:r=>{r.coverage.other_bound_rows+=3;r.coverage.eligible_posted_rows=0;},unsafe:r=>r.coverage.source_rows=2**53,
 invalidStamp:r=>r.contexts[0].observations[2].observed_at="2026-02-30T00:00:00Z",
 missingStamp:r=>delete r.contexts[0].observations[2].observed_at,invalidLogical:r=>r.contexts[0].observations[2].source_record_number="03",
 badRelease:r=>r.contexts[0].observations[2].source_release="2026Q9",badDigest:r=>r.contexts[0].observations[2].source_sha256="Z".repeat(64),
 dupAnchor:r=>r.contexts[0].observations.push(r.contexts[0].observations[2]),
 aliasAmount:r=>r.contexts[0].observations[1].raw_contract_amount="80000.00",aliasStatus:r=>r.contexts[0].observations[1].raw_award_notice_status="Posted",
})){const r=report();mutate(r);invalid(r,why);}
""")

    def test_only_explicit_current_selection_prints_even_after_clear_tab_and_role_collision(self):
        self.check(r"""
const [a,b]=report().contexts;
for(const change of ["switch","switch-back","clear","collapse","reopen","tab","tab-return"]){
 const f=world(report());f.open();f.choose(a.case_id);neutral(f);f.after();f.click();
 if(change.startsWith("switch"))f.choose(b.case_id);if(change==="switch-back")f.choose(a.case_id);
 if(change==="clear")f.choose("");if(change==="collapse"||change==="reopen")f.open(order,false);
 if(change==="reopen")f.open();if(change.startsWith("tab"))f.tab(1);if(change==="tab-return")f.tab(0);neutral(f);f.after();
}
const f=world(report());f.open();f.choose(a.case_id);f.click();f.open(order,false);
f.open(clock);f.choose("philgeps:tender:501|2026-11-10",clock);neutral(f);f.after();f.click(clock);
const out=f.before();assert(out.includes("10:00:17"));assert(!out.includes(a.case_id));f.after();
""")

    def test_source_card_buttons_route_typed_records_without_substituting_an_award(self):
        self.check(r"""
const f=world(report()), [a,b]=report().contexts;
function links(kind,d){const box=f.node("div");f.id("evidence").append(box);f.ctx.box=box;f.ctx.kind=kind;f.ctx.d=d;
 vm.runInNewContext("drawAwardStatusContextLinks(box,kind,d)",f.ctx);
 return all(box).filter(e=>e.tag==="button");
}
assert.equal(links("award",{official_award_reference:aID,bid_reference:aID}).length,0,"wrong tender");
assert.equal(links("award",{bid_reference:bID}).length,0,"no award identity");
assert.equal(links("tender",{bid_reference:aID}).length,0,"award number alone");
assert.equal(links("tender",{bid_reference:bID,fictional:true}).length,0);
const own=links("award",{official_award_reference:aID,bid_reference:bID});
assert.equal(own.length,1);assert(text(own[0]).includes(aID));
const candidates=links("tender",{bid_reference:bID});
assert.equal(candidates.length,2,"one exact destination per associated award, never auto-pick one");
for(const c of [b,a,b]){
 const button=candidates.find(e=>text(e).includes(c.award_reference));assert(button);
 button.fire("click");assert.equal(f.select.value,c.case_id);exact(f.detail,c);neutral(f);f.after();
}
const stale=candidates[0];stale.remove();f.choose("");stale.fire("click");assert.equal(f.select.value,"");
f.ctx.publicReviewDemo=true;assert.equal(links("tender",{bid_reference:bID}).length,0);
vm.runInNewContext("renderAwardStatusContext()",f.ctx);assert(f.picker.hidden);neutral(f);
""")

if __name__ == "__main__":
    unittest.main()
