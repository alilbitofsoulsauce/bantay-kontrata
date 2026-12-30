"""Exercise source-only award-to-tender conflict review and exact print scope using the deployed dashboard JavaScript."""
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
const amount="sourceAmountSyntaxAudit", notice="tenderNoticeOrderAudit", chrono="awardTenderChronologyAudit", budget="awardNoticeBudgetAudit", order="awardBidReferenceAudit";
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
function group(bid,rows){return {bid_reference:bid,tender_case_id:"philgeps:tender:"+bid,observations:rows};}
function row(rel,hex,n,award,bid,ts=stamp){return {source_release:rel,source_sha256:hex.repeat(64),
  source_record_number:n,observed_at:ts,raw_award_reference:award,raw_bid_reference:bid};}
function lead(award,receipt,groups){return {case_id:"philgeps:award:"+award,award_reference:award,
  status:"conflicting_recorded_bid_references",withholding_receipt:receipt,candidates:groups};}
const counts={source_rows:18,decoded_rows:17,legacy_rows:1,unusable_award_rows:1,missing_bid_rows:2,invalid_bid_rows:2,
  usable_link_rows:12,bound_awards:6,invalid_bid_awards:1,within_digest_conflict_awards:1,ambiguous_awards:1,
  assessed_awards:3,unassessed_awards:2};
const emptyCounts=()=>Object.fromEntries(Object.keys(counts).map(k=>[k,0]));
function report(){
  const anchor=row("2026Q1","1","17"," 00"+aID+" ", " 0501\t");
  return {schema_version:1,status:"assessed",coverage:{...counts},leads:[
    lead(aID,"matched",[group("501",[anchor,{...anchor,source_release:"2026Q2",observed_at:null}]),
      group(aID,[row("2026Q2","2","41","0"+aID,"00"+aID,null)]),
      group(bID,[row("2026Q3","3","973","0"+aID,"00"+bID)])]),
    lead(bID,"not_verified",[group("501",[row("2026Q4","4","27","000"+bID,"00501")]),
      group("509",[row("2026Q4","5","31","00"+bID," 0509 ",null)])])]};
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
  for(const kind of [clock,dates,period,amount,notice,chrono,budget,order]){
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
  data.award_notice_budget_audit={schema_version:1,status:"assessed",coverage:{source_rows:1,decoded_rows:1,legacy_rows:0,
    unusable_award_rows:0,unlinked_rows:0,incomplete_rows:0,comparable_rows:1,bound_awards:1,ambiguous_awards:0,
    assessed_awards:1,unassessed_awards:0},leads:[{case_id:"philgeps:award:501",award_reference:"501",
      tender_case_id:"philgeps:tender:509",bid_reference:"509",status:"recorded_award_above_notice_budget",
      contract_amount_centavos:"119925",approved_budget_centavos:"101000",difference_centavos:"18925",
      observations:[{source_release:"2026Q2",source_sha256:"b".repeat(64),source_record_number:"901",observed_at:null,
        raw_award_reference:"501",raw_bid_reference:"509",raw_contract_amount:"1,199.25",raw_approved_budget:"1,010.00"}]}]};
  if(input!==undefined)data.award_bid_reference_audit=input;
  // Neither the screen nor print may consult the scored Awards/Tender rows, saved notes, or browser storage.
  for(const k of ["award","tender","projects","model","saved_reviews","ranking","xai"])Object.defineProperty(data,k,{get(){assert.fail("read model data."+k);}});
  const tabs=["evidence","tenders"].map((k,i)=>{const t=node("button");t.dataset.section=k;t.setAttribute("aria-selected",!i);return t;});
  const ctx={id,node,data,tabs,document,URL,FICTIONAL_NOTICE:"Fictional",number:new Intl.NumberFormat("en-PH"),
    option(s,t,v){const o=node("option",t);o.value=v;s.append(o);},
    drawEvidenceWorksheet(e){e.append(node("p",priv));},
    window:{addEventListener(k,f){events[k]=f;},scrollTo(){},print(){prints.push(text(id("printDossier")));}}};
  for(const k of ["reviewLog","localStorage","sessionStorage","fetch"])Object.defineProperty(ctx,k,{get(){assert.fail("read private "+k);}});
  vm.runInNewContext(code+"\ninitializeEvidenceWorkspace();renderTenderClockAudit();renderTenderClosingDateAudit();renderAwardContractPeriodAudit();renderSourceAmountSyntaxAudit();renderTenderNoticeOrderAudit();renderAwardTenderChronologyAudit();renderAwardNoticeBudgetAudit();renderAwardBidReferenceAudit();initializeSourcePrintScope();",ctx);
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
const rowOf=(r,i,j,k=0)=>r.leads[i].candidates[j].observations[k];
function neutral(f){
 const out=f.before();assert(out);
 assert.doesNotMatch(out,/philgeps:(?:award|tender):|10:00:17|03\/04\/2026|1,199\.25|PREPARED_CASE_SENTINEL|UNSAVED_PRIVATE_SENTINEL/);
}
const malformed=/incomplete|unsupported|malformed|invalid/i;
function invalid(r,why){
 const f=world(r);assert(f.picker.hidden,why);assert(!f.select.children.some(o=>o.value),why);
 assert.match(text(f.status),malformed,why);assert(!text(f.detail),why);neutral(f);
}
function exact(n,l,other){
 const out=text(n);assert(out.includes(l.case_id));assert(!out.includes(other.case_id));
 for(const mark of [prep,priv,"10:00:17","03/04/2026","1,199.25"])assert(!out.includes(mark));
 assert(!all(n).some(e=>e.tag==="a"),"no invented award, notice or amendment link");
 assert(out.includes(snap),"full snapshot ID");
 assert.match(out,/Award Reference No\. \(raw cell\)/i);assert.match(out,/Bid Reference No\. \(raw cell\)/i);
 assert.match(out,/candidate/i);
 assert.doesNotMatch(out,/\b(?:authenticated|verified) (?:tender|link|notice)|\b(?:no|not) (?:link )?withheld\b/i);
 if(l.withholding_receipt==="matched"){
   assert.match(out,/matching staged withholding receipt/i);assert.doesNotMatch(out,/staged withholding receipt not verified/i);
 }else{
   assert.match(out,/staged withholding receipt not verified/i);assert.doesNotMatch(out,/matching staged withholding receipt/i);
 }
 for(const c of l.candidates){
   assert(out.includes(c.tender_case_id),c.tender_case_id);
   for(const o of c.observations){
     const li=all(n).find(e=>e.tag==="li" && text(e).includes(o.source_release) && text(e).includes(o.source_sha256)
        && new RegExp("row[^0-9]{0,20}"+o.source_record_number+"(?:[^0-9]|$)","i").test(text(e)));
     assert(li,"exact logical row with edition and complete digest");
     for(const raw of [o.raw_award_reference,o.raw_bid_reference])assert(all(li).some(e=>e.textContent===raw),"literal "+raw);
     if(o.observed_at)assert(text(li).includes(o.observed_at));else assert.match(text(li),/not recorded|unavailable|not available/i);
   }
 }
}
"""
@unittest.skipUnless(NODE, "Node.js is required for dashboard JS regression")
class AwardBidReferenceViewTests(unittest.TestCase):
    def check(self, checks):
        proc = subprocess.run([NODE, "-", str(ROOT / "dashboard_template.html")],
                              input=HARNESS + checks, encoding="utf-8", capture_output=True,
                              cwd=ROOT, timeout=25)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_source_only_selection_preserves_each_group_lexical_id_and_receipt(self):
        self.check(r"""
assert(html.includes('for="awardBidReferenceAuditSelect"'),"native select requires its label");
const r=report(),f=world(r);f.open();assert(!f.picker.hidden);
assert.deepEqual(f.select.children.filter(o=>o.value).map(o=>o.value).sort(),r.leads.map(l=>l.case_id).sort());
for(const i of [0,1,0]){
 const l=r.leads[i],other=r.leads[1-i];f.choose(l.case_id);exact(f.detail,l,other);
 f.detail.append(priv);const out=f.click();assert.match(out,/source comparison/i);
 assert(!out.includes(priv));assert(f.before().includes(l.case_id));exact(f.id("printDossier"),l,other);f.after();
}
""")

    def test_absence_legacy_unavailable_no_coverage_assessed_zero_and_invalid(self):
        self.check(r"""
const base={schema_version:1,status:"unavailable",leads:[]};
const none=world(),legacy=world({...base,coverage:null,reason:"observation_archive_unavailable"});
const unknown=world({...base,coverage:{...emptyCounts(),source_rows:1,decoded_rows:1,usable_link_rows:1,
  bound_awards:1,unassessed_awards:1}});
const zero=world({...base,status:"assessed",coverage:{...emptyCounts(),source_rows:2,decoded_rows:2,
  usable_link_rows:2,bound_awards:1,assessed_awards:1}});
const bad=world({...base,status:"assessed",coverage:emptyCounts()});
assert.match(text(none.status),/not included/i);assert.match(text(legacy.status),/unavailable/i);
assert.match(text(unknown.status),/no .*assess|not assess|unavailable/i);assert.match(text(zero.status),/no conflicting recorded bid references/i);
assert.match(text(bad.status),malformed);
const states=[none,legacy,unknown,zero,bad];assert.equal(new Set(states.map(f=>text(f.status))).size,5);
for(const f of states){assert(f.picker.hidden);assert(!f.select.children.some(o=>o.value));assert(!text(f.detail));neutral(f);}
""")

    def test_exact_role_bindings_receipt_vocabulary_two_or_more_genuinely_different_candidates(self):
        self.check(r"""
for(const [why,mutate] of Object.entries({
 noCandidate:r=>r.leads[0].candidates=[],single:r=>r.leads[0].candidates.splice(1),dup:r=>r.leads[0].candidates.push(r.leads[0].candidates[0]),
 noAnchors:r=>r.leads[1].candidates[1].observations=[],swapped:r=>r.leads[0].case_id="philgeps:tender:"+aID,
 swappedBid:r=>r.leads[0].candidates[0].tender_case_id="philgeps:award:501",wrongRef:r=>r.leads[0].award_reference=bID,
 wrongCandidate:r=>r.leads[0].candidates[1].bid_reference=bID,numberRef:r=>r.leads[0].award_reference=Number(aID),
 notCanonical:r=>r.leads[0].candidates[0].bid_reference="0501",duplicateAward:r=>r.leads.push(r.leads[0]),
 wrongRawAward:r=>rowOf(r,0,2).raw_award_reference=bID,wrongRawBid:r=>rowOf(r,0,2).raw_bid_reference=aID,
 numericRaw:r=>rowOf(r,1,1).raw_bid_reference=509,unicodeDigits:r=>rowOf(r,1,0).raw_bid_reference="５０１",
 dirtyCell:r=>rowOf(r,1,0).raw_bid_reference="501.0",receipt:r=>r.leads[0].withholding_receipt="confirmed",
 missingReceipt:r=>delete r.leads[1].withholding_receipt,wrongStatus:r=>r.leads[0].status="verified_tender_reference",
 unknownVersion:r=>r.schema_version=2,
 // Distinct releases and row numbers of the same source file are not independent candidates.
 withinDigest:r=>{const p=rowOf(r,1,0),q=rowOf(r,1,1);Object.assign(q,{source_sha256:p.source_sha256,source_release:"2025Q1"});},
 aliasOnly:r=>{const l=r.leads[0];l.candidates=[l.candidates[0]];},
})){const r=report();mutate(r);invalid(r,why);}
""")

    def test_corrupt_anchors_alias_replays_and_import_times_fail_closed(self):
        self.check(r"""
for(const [why,mutate] of Object.entries({
 duplicateAnchor:r=>r.leads[0].candidates[2].observations.push({...rowOf(r,0,2)}),
 aliasRawBid:r=>rowOf(r,0,0,1).raw_bid_reference="00501",aliasRawAward:r=>rowOf(r,0,0,1).raw_award_reference=aID,
 sharedRow:r=>{const p=rowOf(r,0,2);Object.assign(rowOf(r,1,0),{source_release:p.source_release,source_sha256:p.source_sha256,source_record_number:p.source_record_number});},
 malformedTime:r=>rowOf(r,1,1).observed_at="2026-02-30T00:00:00Z",missingTime:r=>delete rowOf(r,1,1).observed_at,
 wrongRelease:r=>rowOf(r,1,1).source_release="2026Q0",badDigest:r=>rowOf(r,1,1).source_sha256="g".repeat(64),
 zeroRow:r=>rowOf(r,1,1).source_record_number="0",paddedRow:r=>rowOf(r,1,1).source_record_number="01",
})){const r=report();mutate(r);invalid(r,why);}
// A single file can contain rows for two genuinely different awards, even when they share a bid.
// If a digest is aliased across releases, visible rows must cover both aliases consistently.
const r=report(),q=rowOf(r,1,0);Object.assign(q,{source_release:"2026Q1",source_sha256:"1".repeat(64),observed_at:stamp});
r.leads[1].candidates[0].observations.push({...q,source_release:"2026Q2",observed_at:null});
const f=world(r);assert(!f.picker.hidden);f.open();f.choose(r.leads[1].case_id);exact(f.detail,r.leads[1],r.leads[0]);
q.observed_at=null;invalid(r,"one edition cannot carry two different importer timestamps");q.observed_at=stamp;
r.leads[1].candidates[0].observations.pop();invalid(r,"one release omits a row of its identical file");
""")

    def test_row_and_unique_award_denominators_and_overlapping_ambiguity_reasons(self):
        self.check(r"""
// One ambiguous award has both a malformed reference AND multiple bids within one digest.
// Adding those subcounts is not a count of distinct ambiguous awards.
assert(!world(report()).picker.hidden);
for(const [why,mutate] of Object.entries({
 total:c=>c.source_rows++, decoded:c=>c.missing_bid_rows++, bound:c=>c.unassessed_awards++,
 impossibleUnion:c=>{c.ambiguous_awards=3;c.bound_awards+=2;},
 exceedsUnion:c=>c.invalid_bid_awards=2,
 unsafe:c=>c.assessed_awards=Number.MAX_SAFE_INTEGER+1, string:c=>c.invalid_bid_awards="1",
 notEnoughInvalidRows:c=>{c.invalid_bid_rows=0;c.usable_link_rows+=2;},
 notEnoughRowsForAwards:c=>{c.bound_awards+=30;c.unassessed_awards+=30;},
 citationCapacity:c=>{Object.assign(c,emptyCounts(),{source_rows:4,decoded_rows:4,usable_link_rows:4,assessed_awards:2,bound_awards:2});},
})){const r=report();mutate(r.coverage);invalid(r,why);}
""")

    def test_only_current_explicit_selection_can_print_even_among_colliding_audit_siblings(self):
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
 [period,"philgeps:award:501","20/12/2026"],[notice,"philgeps:tender:501","07/02/2026"],[chrono,"philgeps:award:501","03/04/2026"],
 [budget,"philgeps:award:501","1,199.25"]]){
 f.open(kind);f.choose(selection,kind);neutral(f);f.after();f.click(kind);assert(f.before().includes(mark));
 assert(!f.before().includes(a.case_id));assert(!f.before().includes(b.case_id));f.after();
 f.open(kind,false);f.open();f.choose(b.case_id);f.click();exact(f.id("printDossier"),b,a);f.after();f.open(order,false);
}
""")


if __name__ == "__main__":
    unittest.main()
