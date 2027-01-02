"""Source-first scored casefile flow: actual renderers, synthetic client state.

No model fitting, external navigation, network or reviewer database. The heavy
technical widgets are instrumented only for call order/arguments; native browser
coverage exercises the actual widgets separately.
"""
import os
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "dashboard_template.html"
WORKFLOW = ROOT / "review_workflow.js"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")

# The actual heading, action bar, source cards, verification and dual-model
# summary, review editor, alternate ranking report and print lifecycle execute.
# The remaining costly chart builders and history loader have explicit fixture
# boundaries; this test checks which selected row and controls reach them.
HARNESS = r"""
const assert=require("node:assert/strict");
const controls=new Map(), printEvents=new Map(), builds=[], statusLinks=[], scrolls=[];
const document={activeElement:null,createTextNode:txt=>String(txt)};
let explicitPrint=null, selectedEvidence=null, printInvocations=0;
const window={
  addEventListener(name,callback){printEvents.set(name,callback);},
  print(){printInvocations++;}
};
const walk=n=>typeof n==="string"?[]:[n,...n.children.flatMap(walk)];
const text=n=>typeof n==="string"?n:[n.textContent,...n.children.map(text)].join(" ").replace(/\s+/g," ").trim();
const anchors=n=>walk(n).filter(e=>e.tag==="a");
const displayFields=n=>new Map(walk(n).filter(e=>e.children[0]?.tag==="dt" && e.children[1]?.tag==="dd")
  .map(e=>[e.children[0].textContent,e.children[1].textContent]));
const hasClass=(e,c)=>e.className.split(" ").includes(c);
function node(tag,value="",className=""){
  return {
    tag,textContent:String(value),className,children:[],style:{},dataset:{},attrs:{},listeners:new Map(),
    name:"",value:"",hidden:false,open:false,disabled:false,parentElement:null,
    get isConnected(){return this.parentElement ? this.parentElement.isConnected : controlsHas(this);},
    get childElementCount(){return this.children.filter(c=>typeof c!=="string").length;},
    get elements(){
      const all=walk(this).filter(e=>e!==this && ["input","textarea","select","button"].includes(e.tag));
      for(const el of all)if(el.name)all[el.name]=el;
      return all;
    },
    append(...items){for(const n of items)if(typeof n!=="string")n.parentElement=this;this.children.push(...items);},
    replaceChildren(...items){for(const n of this.children)if(typeof n!=="string")n.parentElement=null;this.children=[];this.textContent="";this.append(...items);},
    setAttribute(name,value){this.attrs[name]=String(value);},
    getAttribute(name){return this.attrs[name]??null;},
    removeAttribute(name){delete this.attrs[name];},
    addEventListener(name,callback){this.listeners.set(name,callback);},
    dispatchEvent(event){return this.listeners.get(event.type)?.(event);},
    querySelector(q){
      return walk(this).slice(1).find(e=>q.startsWith(".")?hasClass(e,q.slice(1)):
        q.startsWith("[name=")?e.name===q.slice(7,-2):e.tag===q)??null;
    },
    scrollIntoView(options){scrolls.push([this,options]);},
    focus(options){document.activeElement=this;this.focusOptions=options;},
  };
}
function controlsHas(n){return [...controls.values()].includes(n);}
function id(key){if(!controls.has(key))controls.set(key,node("div"));return controls.get(key);}
const option=(el,label,value)=>{const o=node("option",label);o.value=value;el.append(o);};
const externalLink=(label,href)=>({...node("a",label),href});
const number=Intl.NumberFormat("en-PH"), money=Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP"});
const signed=(x,places)=>x.toFixed(places);
const clamp=(x,min,max)=>Math.min(max,Math.max(min,x)), pct=String;
const numOr=(x,alt)=>Number.isFinite(x)?x:alt;
const awardTitle=d=>d.award_title;
const GUARDRAIL_TEXT="Fixture guard: a score is not a finding.";
const MODEL_NOT_AVAILABLE="Model unavailable in fixture";
const FICTIONAL_NOTICE="Fictional training record";
const XAI_METHOD_KEYS=["tree_shap","local_diffi","exiffi"];
const XAI_METHOD_LABELS={tree_shap:"TreeSHAP",local_diffi:"Local-DIFFI",exiffi:"ExIFFI"};
const xaiMethodNote=()=> "Synthetic attribution abstention";
function getRecordConsensus(d,m){
  return {label:"Fixture method evidence",summary:"Fixture score explanation",
    agreement_status:"single_method",both_forests_flag:d.review&&d.extended_review,
    oblique_only:!d.review&&d.extended_review,method_tops:{tree_shap:m.features[m.lead]},
    method_status:{tree_shap:"eligible",local_diffi:"unavailable",exiffi:"unavailable"}};
}
function getXaiMethod(d,m,key){
  return key==="tree_shap"&&!d.fixtureAbstain ?
    {index:m.lead,values:m.features.map((_,n)=>n===m.lead?-.4:0),status:"eligible"} :
    {index:null,values:null,status:"unavailable"};
}
const getStatutoryFlags=()=>[];
const computeWaterfallSteps=()=>null;
const getCounterfactual=()=>({narrative:"Fixture model sensitivity"});
const renderTable=(target,_headers,rows)=>target.append(node("table",rows.flat().join(" ")));

const REF="99001001", OTHER="99001002", AWARD="99002001";
const LEGACY="https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid="+REF;
const MODERN="https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/"+REF;
const UNAVAILABLE="Unavailable in this snapshot";
const SYNTHETIC_STALE_AMOUNT=79531.12;
const awardModel={features:["Award amount","Vendor share","Vendor frequency","Quarter end","Category frequency"],
  lead:0,cutoffs:{"Isolation Forest":.51,"Extended Isolation Forest":.61}};
const tenderModel={features:["Approved budget","Portal interval","Mode share","Classification share","Quarter end"],
  lead:1,cutoffs:{"Isolation Forest":.51,"Extended Isolation Forest":.61}};
const awardState={method:1,wfMode:"depth"}, tenderState={lens:"if",method:2,wfMode:"score"};
const scored={anomaly_score:.65,extended_score:.62,review:true,extended_review:true,days_to_quarter_end:42};
const award=Object.freeze({...scored,record_id:REF,contract_no:"SYNTH-CONTRACT-02",
  award_title:"Synthetic Award case",awardee_name:"Synthetic supplier",category:"Goods",award_date:"2026-01-19",
  contract_amount:37000.25,peer_median_php:14000,peer_scope:"Category",vendor_category_30d:2,
  vendor_share_pct:14.25,category_365d:50,official_award_reference:AWARD,
  bid_reference:REF,official_notice_link:LEGACY,approved_budget_php:95000.5,notice_window_days:5,
  published_date:"2026-01-14",closing_date:"2026-01-19",procurement_mode:"Public Bidding",
  award_aggregate_status:"observed_in_extract",observed_official_award_total_php:44444.25});
const tender=Object.freeze({...scored,bid_reference:REF,official_notice_link:MODERN,
  notice_title:"Synthetic Tender case",procurement_mode:"Public Bidding",classification:"Goods",
  solicitation_number:"SYNTH-SOL-01",bid_notice_status:"Posted",approved_budget_php:95000.5,
  notice_window_days:5,published_date:"2026-01-14",closing_date:"2026-01-19",budget_peer_median_php:20000,
  window_peer_median_days:8,budget_peer_group:"Same mode and classification",window_peer_group:"Same mode",
  prior_mode_share:80,prior_class_share:70,observed_official_awards:1,
  award_aggregate_status:"observed_in_extract",observed_official_award_total_php:44444.25});
const aMissing=Object.freeze({...award,record_id:OTHER,award_title:"Unlinked synthetic Award",
  official_award_reference:null,bid_reference:null,official_notice_link:null,fixtureAbstain:true,
  review:false,extended_review:false,anomaly_score:.4,extended_score:.41});
const tMissing=Object.freeze({...tender,bid_reference:OTHER,notice_title:"Unbound synthetic Tender",
  official_notice_link:MODERN,award_aggregate_status:"incomplete_due_to_unresolved_awards",
  observed_official_award_total_php:SYNTHETIC_STALE_AMOUNT,fixtureAbstain:true});
const data={snapshot_id:"a".repeat(64),award:{...awardModel,records:[award,aMissing]},
  tender:{...tenderModel,records:[tender,tMissing]},tender_model_comparison:{
    version:"tender-model-policy-v1",status:"ready",eligible_count:8,capacity:2,
    by_reference:{[REF]:{mixed:{rank:2,score:.75,queued:true,active:true},
      timing:{rank:4,score:.48,queued:false,active:true},leading_channel:"budget"}}}};
const reviewViews={award:{key:"record_id",inspector:"inspector"},tender:{key:"bid_reference",inspector:"tenderInspector"}};
const reviewKey=(kind,d)=>kind+":"+d[reviewViews[kind].key];
const reviewRecords=new Map(), reviewDrafts=new Map(), reviewSaves=new Set(), reviewSaveMessages=new Map();
const reviewStatuses=new Map([["in_review","In review"],["needs_documents","Needs documents"],["reviewed","Reviewed"],["follow_up","Follow up"]]);
const reviewLimits={reviewer:50,evidence_url:2048,evidence_ref:500,notes:4000};
const reviewNeedsEvidence=status=>status==="reviewed"||status==="follow_up";
const reviewFields=s=>({status:s?.status??"in_review",reviewer:s?.reviewer??"",evidence_url:s?.evidence_url??"",
  evidence_ref:s?.evidence_ref??"",notes:s?.notes??""});
let reviewLog=new Map(), serverReviewMode=true, publicReviewDemo=false, reviewConnection="connected", reviewRevision=7, reviewStore=null;
function register(kind,d,marker){
  const key=reviewKey(kind,d);
  reviewRecords.set(key,{kind,d});
  reviewLog.set(key,{key,status:"needs_documents",reviewer:"Fixture reviewer "+marker,
    evidence_ref:"Recorded reference "+marker,evidence_url:"https://example.invalid/"+encodeURIComponent(marker),
    notes:"Saved note "+marker,updated_at:"2026-01-01T00:00:00.000Z"});
}
register("award",award,"AWARD ONLY");register("tender",tender,"TENDER ONLY");
register("award",aMissing,"UNLINKED AWARD");register("tender",tMissing,"UNBOUND TENDER");
const sameReview=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const loadReviews=()=>reviewLog;
function setReviewDraft(key,draft){if(draft)reviewDrafts.set(key,draft);else reviewDrafts.delete(key);}
const addPriorCaseHistory=()=>{}, showReviewQueue=()=>assert.fail("Unexpected queue navigation");
const fetch=()=>assert.fail("Unexpected request");
Object.defineProperty(globalThis,"localStorage",{get:()=>assert.fail("No browser storage")});
Object.defineProperty(globalThis,"sessionStorage",{get:()=>assert.fail("No browser storage")});

function widget(container,name,row,model,state,contexts,config,kind){
  const panel=node("div","","synthetic-technical");
  panel.widget=name;panel.hidden=false;
  builds.push({name,row,model,state,contexts,config,kind,panel,owner:container});
  container.append(panel);
}
function drawWaterfallSection(c,d,m,s,contexts){widget(c,"waterfall",d,m,s,contexts);}
function drawFourModeAttribution(c,d,m,s,contexts){widget(c,"attribution",d,m,s,contexts);}
function drawRecourseAndWhatIf(c,k,d,m,config){widget(c,"sensitivity",d,m,null,null,config,k);}
function drawPeerComparators(c,k,d){widget(c,"peers",d,null,null,null,null,k);}
function drawRelatedNotices(c,d){widget(c,"related",d);}
function drawAwardStatusContextLinks(c,k,d){statusLinks.push({owner:c,kind:k,row:d});}

function draw(kind,row,lens="if"){
  builds.length=0;statusLinks.length=0;
  tenderState.lens=lens;
  if(kind==="award")drawAward(row);else drawTender(row);
  return id(reviewViews[kind].inspector);
}
function caseParts(pane,kind){
  const head=pane.children.find(e=>hasClass(e,"case-heading"));
  const actions=pane.children.find(e=>hasClass(e,"case-actions"));
  const facts=pane.children.find(e=>hasClass(e,"case-facts"));
  const guard=pane.children.find(e=>hasClass(e,"xai-guardrail"));
  const guide=pane.children.find(e=>hasClass(e,"verification-guide"));
  const source=pane.children.find(e=>e.children[0]?.textContent===(kind==="award"?"Source records":"Source record"));
  const review=pane.children.find(e=>hasClass(e,"review-entry"));
  const dual=pane.children.find(e=>walk(e).some(n=>hasClass(n,"dual-gauges")));
  assert(head&&actions&&facts&&guard&&guide&&source&&review&&dual,"all actual casefile sections exist");
  const indices=[head,actions,facts,guard,guide,source,review,dual].map(e=>pane.children.indexOf(e));
  for(const e of [head,actions,facts,guard,guide,source,review,dual])assert(!e.hidden);
  return {head,actions,facts,guard,guide,source,review,dual,indices};
}
function checkOrder(pane,kind,row){
  const p=caseParts(pane,kind);
  assert.deepEqual(p.indices,[...p.indices].sort((a,b)=>a-b),
    kind+" evidence-first hierarchy: heading, actions, facts, guard, verification, source, direct review, visible dual score");
  const sequence=kind==="award"?["waterfall","attribution","sensitivity","peers"]:
    ["related","waterfall","attribution","sensitivity","peers"];
  assert.deepEqual(builds.map(b=>b.name),sequence,"eager exact builder sequence");
  assert(builds.every(b=>b.row===row&&b.owner===pane&&b.panel.parentElement===pane&&!b.panel.hidden));
  assert(builds.every(b=>pane.children.indexOf(b.panel)>pane.children.indexOf(p.dual)),
    "secondary widgets follow source, review and score summary");
  return p;
}
function verifyEager(kind,row,pane){
  const state=kind==="award"?awardState:tenderState, model=data[kind];
  const byName=new Map(builds.map(b=>[b.name,b]));
  for(const n of ["waterfall","attribution","sensitivity","peers"]){
    const hits=builds.filter(b=>b.name===n);assert.equal(hits.length,1,n);
    assert.equal(hits[0].owner,pane);assert.equal(hits[0].row,row);
  }
  for(const n of ["waterfall","attribution"]){
    assert.equal(byName.get(n).model,model);
    assert.equal(byName.get(n).state,state);
    assert.equal(byName.get(n).contexts.length,5);
  }
  assert.equal(byName.get("waterfall").contexts,byName.get("attribution").contexts);
  const whatIf=byName.get("sensitivity");
  assert.equal(whatIf.model,model);assert.equal(whatIf.kind,kind);
  assert.equal(whatIf.config.inputId,kind==="award"?"scenarioSlider":"tenderScenarioSlider");
  assert.equal(whatIf.config.field,kind==="award"?"amount":"days");
  assert.equal(whatIf.config.format(23),kind==="award"?money.format(23):"23 days");
  assert.equal(byName.get("peers").kind,kind);
  assert.deepEqual(state,kind==="award"?{method:1,wfMode:"depth"}:{lens:"if",method:2,wfMode:"score"});
}
function action(pane,label){
  const matches=walk(pane).filter(e=>e.tag==="button"&&e.textContent===label);
  assert.equal(matches.length,1,label);
  return matches[0];
}
function printCase(pane,label="Print / Save case brief"){
  const before=printInvocations;
  action(pane,label).onclick();
  assert.equal(printInvocations,before+1);
  id("printDossier").replaceChildren(node("p","STALE PRIVATE PRINT"));
  printEvents.get("beforeprint")();
  const report=id("printDossier");
  assert.doesNotMatch(text(report),/STALE PRIVATE PRINT/);
  return report;
}
function finishPrint(){
  printEvents.get("afterprint")();
  assert.equal(id("printDossier").children.length,0);
  id("evidence").hidden=true;printEvents.get("beforeprint")();
  assert.match(text(id("printDossier")),/To export a specific result/);
  assert.deepEqual(anchors(id("printDossier")),[]);
  printEvents.get("afterprint")();
}
"""


def snippet(source, start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin + len(start))]


@unittest.skipUnless(NODE, "Node is needed for scored casefile integration tests")
class ScoredCasefileSourceFirstTests(unittest.TestCase):
    def invoke(self, checks):
        html = TEMPLATE.read_text(encoding="utf-8")
        workflow = WORKFLOW.read_text(encoding="utf-8")
        program = HARNESS + "\n".join((
            snippet(html, "function evidenceSource(", "function evidenceTime("),
            snippet(html, "function requestPrint(", "/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET"),
            snippet(html, "function populatePrintDossier(", "/* ---------- NAVIGATION & QUEUE LOGIC"),
            snippet(html, "const tenderLensNames =", "function tenderFilter("),
            snippet(html, "function factBlock(", "function openRelatedTender("),
            snippet(html, "function drawDualForestCard(", "function drawWaterfallSection("),
            snippet(html, "function drawAward(d)", "/* ---------- TAB 3:"),
            snippet(workflow, "function hasCaseReview(", "function openSavedReview("),
        )) + checks
        result = subprocess.run([NODE], input=program, capture_output=True, encoding="utf-8", timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_award_source_and_direct_review_precede_eager_technical_widgets(self):
        self.invoke(r"""
const pane=draw("award",award);
const p=checkOrder(pane,"award",award);
verifyEager("award",award,pane);
assert.match(text(p.guide),/Award amount shortened the modeled path/);
assert.match(text(p.guide),/Check the signed award or contract/);
assert.ok(text(p.dual).includes("0.6500 / 0.5100 cutoff"));
assert.equal(p.review.parentElement,pane);
assert.equal(p.review.reviewCaseRecord,award);
assert.equal(p.review.dataset.reviewCaseKey,"award:"+REF);
""")

    def test_if_tender_source_and_direct_review_precede_eager_technical_widgets(self):
        self.invoke(r"""
const pane=draw("tender",tender);
const p=checkOrder(pane,"tender",tender);
verifyEager("tender",tender,pane);
assert.match(text(p.guide),/Portal interval shortened the modeled path/);
assert.match(text(p.guide),/notice and bulletins/);
assert.ok(text(p.dual).includes("0.6200 / 0.6100 cutoff"));
assert.equal(p.review.parentElement,pane);
assert.equal(p.review.reviewCaseRecord,tender);
assert.equal(p.review.dataset.reviewCaseKey,"tender:"+REF);
""")

    def test_source_roles_exact_links_unavailable_and_selected_print_stay_distinct(self):
        self.invoke(r"""
let pane=draw("award",award), p=caseParts(pane,"award"), facts=displayFields(p.source);
assert.equal(facts.get("Archive record ID"),REF);
assert.equal(facts.get("Official award ID"),AWARD);
assert.equal(facts.get("Official bid ID"),REF);
assert.equal(facts.get("Tender approved budget"),money.format(award.approved_budget_php));
assert.equal(facts.get("Observed award total for tender"),money.format(award.observed_official_award_total_php));
assert.equal(displayFields(p.facts).get("Award amount"),money.format(award.contract_amount));
assert.deepEqual(anchors(p.actions).map(a=>a.href),[LEGACY]);
assert.ok(text(p.actions).includes(AWARD_LINKED_TENDER_NOTE));
assert.equal(statusLinks.length,1);assert.equal(statusLinks[0].row,award);
let report=printCase(pane);
assert.deepEqual(anchors(report).map(a=>a.href),[LEGACY]);
assert.match(text(report),/Screen: AWARD/);
assert.match(text(report),/Synthetic Award case/);
assert.equal(displayFields(report).get("Reviewer notes"),"Saved note AWARD ONLY");
assert.doesNotMatch(text(report),/Saved note TENDER ONLY/);
assert.match(text(report),/a score is not a finding/);
finishPrint();

pane=draw("tender",tender); p=caseParts(pane,"tender"); facts=displayFields(p.source);
assert.equal(facts.get("Official bid ID"),REF);
assert.equal(facts.get("Identifiable linked award records"),"1");
assert.equal(facts.get("Linked award total in this extract"),money.format(tender.observed_official_award_total_php));
assert.equal(displayFields(p.facts).get("Approved budget (ABC)"),money.format(tender.approved_budget_php));
assert.deepEqual(anchors(p.actions).map(a=>a.href),[MODERN]);
assert.equal(statusLinks.length,1);assert.equal(statusLinks[0].row,tender);
report=printCase(pane);
assert.deepEqual(anchors(report).map(a=>a.href),[MODERN]);
assert.match(text(report),/Screen: TENDER/);
assert.equal(displayFields(report).get("Reviewer notes"),"Saved note TENDER ONLY");
assert.doesNotMatch(text(report),/Saved note AWARD ONLY/);
finishPrint();

pane=draw("award",aMissing);p=caseParts(pane,"award");
assert.equal(displayFields(p.source).get("Archive record ID"),OTHER);
assert.match(text(p.source),/No official award match in these releases/);
assert.match(text(p.guide),/No sole check is implied/);
assert.match(text(pane),/Below review cutoff/);
assert.deepEqual(anchors(p.actions),[]);
report=printCase(pane);
assert.deepEqual(anchors(report),[]);
assert.equal(displayFields(report).get("Reviewer notes"),"Saved note UNLINKED AWARD");
finishPrint();

pane=draw("tender",tMissing);p=caseParts(pane,"tender");
assert.match(text(p.actions),/Exact notice link unavailable in this snapshot/);
assert.deepEqual(anchors(p.actions),[]);
assert.equal(displayFields(p.source).get("Official bid ID"),OTHER);
assert.equal(displayFields(p.source).get("Linked award total in this extract"),UNAVAILABLE);
assert.match(text(p.source),/total is withheld/i);
assert.ok(!text(p.source).includes(money.format(SYNTHETIC_STALE_AMOUNT)));
report=printCase(pane);
assert.deepEqual(anchors(report),[]);
assert.ok(!text(report).includes(money.format(SYNTHETIC_STALE_AMOUNT)));
assert.equal(displayFields(report).get("Reviewer notes"),"Saved note UNBOUND TENDER");
finishPrint();
""")

    def test_real_review_actions_focus_own_direct_form_and_keep_draft_separate_from_saved_print(self):
        self.invoke(r"""
let oldPanel=null;
for(const [kind,row,marker] of [["award",award,"AWARD ONLY"],["tender",tender,"TENDER ONLY"]]){
  let pane=draw(kind,row), p=caseParts(pane,kind), panel=p.review;
  assert.equal(panel.open,false);
  assert.equal(panel.reviewCaseRecord,row);
  assert.equal(panel.dataset.reviewCaseKey,kind+":"+REF);
  const form=panel.reviewCaseForm;
  assert.equal(form.elements.notes.value,"Saved note "+marker);
  action(pane,"Open review form").onclick();
  assert(panel.open);
  assert.equal(document.activeElement,form.elements.status);
  assert.equal(document.activeElement.focusOptions.preventScroll,true);
  assert.equal(scrolls.at(-1)[0],panel);
  assert.equal(scrolls.at(-1)[1].block,"start");
  if(oldPanel)assert.notEqual(panel,oldPanel);
  const key=kind+":"+REF;
  form.elements.notes.value="UNSAVED DRAFT "+marker;
  form.dispatchEvent({type:"input",target:form.elements.notes});
  assert.equal(panel.dataset.reviewState,"draft");
  assert.equal(reviewDrafts.get(key).fields.notes,"UNSAVED DRAFT "+marker);
  assert.equal(reviewLog.get(key).notes,"Saved note "+marker);
  pane=draw(kind,row);p=caseParts(pane,kind);panel=p.review;
  assert(panel.open);assert.equal(panel.reviewCaseForm.elements.notes.value,"UNSAVED DRAFT "+marker);
  assert.equal(panel.reviewCaseRecord,row);
  assert.equal(panel.parentElement,pane);
  const report=printCase(pane);
  assert.equal(displayFields(report).get("Reviewer notes"),"Saved note "+marker);
  assert.doesNotMatch(text(report),/UNSAVED DRAFT/);
  finishPrint();
  oldPanel=panel;
}
assert.equal(reviewDrafts.size,2,"distinct same-number typed drafts remain independent");
assert.equal(reviewDrafts.get("award:"+REF).fields.notes,"UNSAVED DRAFT AWARD ONLY");
assert.equal(reviewDrafts.get("tender:"+REF).fields.notes,"UNSAVED DRAFT TENDER ONLY");
""")

    def test_alternate_tender_lenses_retain_ranking_report_and_no_private_print_or_forest_widgets(self):
        self.invoke(r"""
for(const lens of ["mixed","timing"]){
  const pane=draw("tender",tender,lens), savedLog=reviewLog;
  assert.deepEqual(builds.map(b=>b.name),["related"]);
  assert.ok(text(pane).includes(tenderLensNames[lens]));
  assert(!pane.children.some(e=>hasClass(e,"verification-guide")));
  assert(!walk(pane).some(e=>hasClass(e,"dual-gauges")));
  const panel=pane.children.find(e=>hasClass(e,"review-entry"));
  assert(panel&&panel.parentElement===pane&&panel.reviewCaseRecord===tender);
  assert.equal(panel.dataset.reviewCaseKey,"tender:"+REF);
  action(pane,"Open review form").onclick();
  assert.equal(document.activeElement,panel.reviewCaseForm.elements.status);
  reviewLog={get(){assert.fail("Ranking print must not consult saved notes");}};
  const report=printCase(pane,"Print / Save ranking brief");
  assert.deepEqual(anchors(report).map(a=>a.href),[MODERN]);
  assert.equal(displayFields(report).get("Frozen rank"),lens==="mixed"?"2 of 8":"4 of 8");
  assert.match(text(report),/Saved review details are not included in this ranking brief/);
  assert.doesNotMatch(text(report),/Saved note|Fixture reviewer|Recorded reference|TreeSHAP Path-to-Score Waterfall/);
  finishPrint();reviewLog=savedLog;
}
""")

if __name__ == "__main__":
    unittest.main()
