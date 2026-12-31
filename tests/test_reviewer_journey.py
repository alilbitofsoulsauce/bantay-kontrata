"""Focused regressions executing the reviewer journey code from the workbench."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "dashboard_template.html"
WORKFLOW = ROOT / "review_workflow.js"
NODE = shutil.which("node")

HARNESS = r"""
const assert = require("node:assert/strict");
let focusOptions, box = {top:200,bottom:248}, mobile = true, navBottom = 44;
const scroll = [], controls = new Map(), draws = [];
const tenderDraws = [];
let tenderFilterCalls = 0;
const document = {
  activeElement:null,
  querySelector:()=>({getBoundingClientRect:()=>({bottom:navBottom})}),
  createTextNode:text=>node("#text",text)
};
const window = {
  innerHeight:844, scrollY:750, matchMedia:()=>({matches:mobile}),
  scrollTo:args=>scroll.push(["absolute",args.top]),
  scrollBy:args=>scroll.push(["relative",args.top])
};
const scroller = {scrollTop:80};
class Element {
  constructor(tag, text="", styles="") {
    this.tag=tag; this.textContent=text; this.className=styles; this.children=[]; this.attrs={};
    this.dataset={}; this.value=""; this.checked=false; this.disabled=false;
    this.listeners=new Map();
  }
  get childElementCount(){return this.children.length}
  append(...els){this.children.push(...els)}
  replaceChildren(...els){
    if (document.activeElement!==this && this.contains(document.activeElement)) document.activeElement=null;
    this.children=els;
  }
  contains(el){return el!=null && (el===this || this.children.some(c=>c?.contains?.(el)))}
  setAttribute(k,v){this.attrs[k]=v}
  querySelector(q){
    if (q==="summary" || q==="form") return this.find(x=>x.tag===q);
    if (q==="button[aria-pressed=\"true\"]") return this.find(x=>x.tag==="button" && x.attrs["aria-pressed"]==="true");
    if (q.includes("status")) return this.find(x=>x.attrs.name==="status");
    return this.find(x=>x.className.split(" ").includes(q.slice(1)));
  }
  querySelectorAll(q){
    const matches=[];
    const visit=parent=>{for(const child of parent.children){
      if (!(child instanceof Element)) continue;
      if (q.startsWith(".") ? child.className.split(" ").includes(q.slice(1)) : child.tag===q) matches.push(child);
      visit(child);
    }};
    visit(this);return matches;
  }
  find(fn){
    for (const n of this.children){
      if (n instanceof Element && fn(n)) return n;
      const found=n?.find?.(fn);
      if (found) return found;
    }
    return null;
  }
  focus(opts){this.focused=true; document.activeElement=this;focusOptions=opts}
  addEventListener(type, callback){
    const handlers=this.listeners.get(type)||[];
    handlers.push(callback); this.listeners.set(type,handlers);
  }
  dispatchEvent(event){
    for (const handler of this.listeners.get(event.type)||[]) handler.call(this,event);
  }
  getBoundingClientRect(){return box}
  scrollIntoView(args){scroll.push(["into-view",args.block])}
  click(){this.onclick?.()}
}
const node=(tag,text="",styles="")=>new Element(tag,text,styles);
const id=name=>{
  if (!controls.has(name)){
    const el=node("div");
    el.parentElement={closest:()=>scroller};
    controls.set(name,el);
  }
  return controls.get(name);
};
const addCell=(row,text,styles)=>{const el=node("td",text,styles);row.append(el);return el};
const externalLink=(text,url)=>{const a=node("a",text);a.href=url;return a};
const awardState={month:"",page:0}, tenderState={lens:"mixed",selected:"123",page:0};
const mk=(ref, sol, queued, rank)=>({
  bid_reference:ref, solicitation_number:sol, notice_title:"Test "+ref, queued, rank,
  anomaly_score:.55, review:queued
});
const tenderRows=[
  mk("12954819","100-26-02-00307",true,1),
  mk("10000001","100-26-02-00307",false,2),
  mk("12891091","100-26-02-00307",false,3)
];
const reviewPageSize=2;
let awardRows=[], currentCase, printCalled=false, dpwhEnabled=true, publicReviewDemo=false;
const reviewViews = {
  award:{state:awardState,tabId:"awards-tab",key:"record_id",verb:"awards",inspector:"inspector",
    filter:()=>awardRows,title:d=>d.title,secondary:()=>"",compact:()=>"",
    draw:d=>draws.push(["award",d?.record_id])},
  tender:{state:tenderState,tabId:"tenders-tab",key:"bid_reference",verb:"tenders",inspector:"tenderInspector",
    filter:()=>tenderFilter(),title:d=>d.notice_title,secondary:()=>"",compact:()=>"",
    draw:d=>{
      currentCase=d?.bid_reference;
      draws.push(["tender",currentCase]);
      tenderDraws.push({row:d,lens:tenderState.lens});
      const el=id("tenderInspector");
      el.replaceChildren();
      if (d) el.append(node("h2",d.notice_title,"case-heading"));
    }}
};
const tenderFilter=()=>{
  tenderFilterCalls++;
  const query=id("tenderSearch").value.trim();
  const budget=tenderState.lens==="if" ? id("tenderFlagsOnly").checked : id("tenderBudgetOnly").checked;
  return tenderRows.filter(r=>(!budget||r.queued)&&(!query||[r.bid_reference,r.solicitation_number].some(v=>v.includes(query))));
};
let selectedTab, timelineRenders=0;
const selectTab=tab=>{selectedTab=tab};
const drawTimeline=()=>{timelineRenders++};
const modelForKind=()=>null, getRecordConsensus=()=>({top_feature:"test factor"});
const tenderLensRow=d=>({entry:{rank:d.rank,score:.45,queued:d.queued},detail:{}});
const tenderLensFactorName=()=>"test dimension", number={format:String};
const reviewKey=(kind,d)=>kind+":"+d[kind==="dpwh"?"dpwh_contract_id":reviewViews[kind].key];
const reviewRecords=new Map([["tender:12954819",{}],["dpwh:abc",{}]]);
const isDpwhReviewEnabled=()=>dpwhEnabled;
const paintQueueStatuses=()=>{}, requestPrint=callback=>callback();
"""


SAVED_NAVIGATION = r"""
const clean=value=>String(value??"").toLowerCase();
const matchesReviewStatus=()=>true, matchesXaiFocus=()=>true;
const data={award:{get records(){return awardRows;}},tender:{records:tenderRows}};
const [A,B,C]=tenderRows;
function publishOrder(rows,queued=[rows[0]]){
  const byRef=Object.fromEntries(rows.map((row,index)=>{
    const info={rank:index+1,score:.8-index*.1,queued:queued.includes(row),active:true};
    return [row.bid_reference,{mixed:info,timing:info}];
  }));
  data.tender_model_comparison={version:"tender-model-policy-v1",status:"ready",
    eligible_count:rows.length,capacity:queued.length,by_reference:byRef};
}
// Model the actual attached inspector and the specific review editor created
// for the typed row; a similarly named stale panel must not pass the guard.
function connectSavedChild(child,parent){
  child.parentElement=parent;
  Object.defineProperty(child,"isConnected",{configurable:true,
    get(){return parent.isConnected && parent.contains(child);}});
}
function attachReviewPanel(kind,d){
  const view=reviewViews[kind], host=id(view.inspector);
  const key=d?.[view.key];
  if(kind==="award") host.replaceChildren(node("h2","Title "+key,"case-heading"));
  if(!key) return;
  const panel=node("details","","review-entry"), summary=node("summary","Review "+key), form=node("form");
  panel.open=false;
  panel.dataset.case=key;
  panel.dataset.reviewCaseKey=reviewKey(kind,d);
  panel.reviewCaseRecord=d;panel.reviewCaseSummary=summary;panel.reviewCaseForm=form;
  panel.append(summary,form);connectSavedChild(summary,panel);connectSavedChild(form,panel);
  host.append(panel);connectSavedChild(panel,host);
  panel.closest=q=>q==="[hidden]" && id(kind+"s").hidden ? id(kind+"s") : null;
}
for(const kind of ["award","tender"]){
  const view=reviewViews[kind], initial=view.draw, section=id(kind+"s"), host=id(view.inspector);
  Object.defineProperties(section,{isConnected:{value:true},hidden:{get:()=>selectedTab!==id(view.tabId)}});
  section.append(host);connectSavedChild(host,section);
  view.draw=d=>{initial(d);attachReviewPanel(kind,d);};
}
function remember(kind,d){
  const key=kind+":"+d[reviewViews[kind].key];
  reviewRecords.set(key,{kind,d});
  return key;
}
function visibleTender(){return id("tenderTable").children.map(row=>row.dataset.reference).filter(Boolean);}
function assertReviewFocused(kind,expected){
  const panel=id(reviewViews[kind].inspector).querySelector(".review-entry");
  assert.equal(panel?.dataset.case,expected);
  assert.equal(panel?.open,true);
  assert.equal(document.activeElement,panel.querySelector("summary"));
  assert.equal(id(kind+"Layout").dataset.pane,"case");
}
"""


def between(text, start, end):
    point = text.index(start)
    return text[point:text.index(end, point)]


@unittest.skipUnless(NODE, "Node is required to run the dashboard JavaScript")
class ReviewJourneyTests(unittest.TestCase):
    def run_ui(self, assertions, *, real_saved=False):
        template = HTML.read_text(encoding="utf-8")
        workflow = WORKFLOW.read_text(encoding="utf-8")
        harness = HARNESS
        saved = []
        if real_saved:
            harness = harness.replace(between(harness, "const tenderFilter=()=>", "let selectedTab"), "")
            harness = harness.replace(between(harness, "const tenderLensRow=d=>", "const tenderLensFactorName"), "")
            saved = [
                between(template, "function tenderLensBundle(", "function updateTenderLensControls("),
                between(template, "function tenderFilter(", "function pageText("),
                between(workflow, "const recordsForReviewKind =", "const reviewRecords ="),
                between(workflow, "function openSavedReview(", "function sortedReviews("),
                SAVED_NAVIGATION,
            ]
        js = "\n".join([
            harness,
            between(template, "function pageText(", "const reviewViews ="),
            between(template, "function showReviewCase(", "function factBlock("),
            between(template, "function tenderSourceReference(", "function evidenceTime("),
            between(template, "function drawCaseActions(", "function drawTenderEvidence("),
            between(template, "function openRelatedTender(", "function drawRelatedNotices("),
            between(workflow, "function hasCaseReview(", "function drawCaseReview("),
            *saved,
            assertions,
        ])
        result = subprocess.run(
            [NODE], input=js, capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def run_native_tender_search(self, assertions):
        template = HTML.read_text(encoding="utf-8")
        lens = between(template, "function tenderCutoffTie(", "function tenderLensFactorName(")
        listeners = between(template, "for (const [kind, controls] of [", '["dpwhSearch", "dpwhBarangay"')
        intro = r"""
const reviewStatuses = new Map();
const option = (el, label, value) => el.options.push({label,value});
const tenderLensNames = {if:"Isolation Forest (current)", mixed:"PeerTail", timing:"Interval only"};
const tenderLensBundle = () => ({capacity:2});
id("tenderLens").options = Object.keys(tenderLensNames).map(value=>({value}));
id("tenderXaiFilter").options = [{value:""},{value:"statutory"}];
const search = id("tenderSearch");
function input(query, extras={}) {
  search.value = query;
  search.dispatchEvent({type:"input",isTrusted:true,...extras});
}
const queueKeys = () => id("tenderTable").children
  .map(row => row.dataset.reference).filter(Boolean);
const inspector = id("tenderInspector");
"""
        self.run_ui(intro + lens + listeners + assertions)

    def test_native_tender_search_keeps_same_drawn_case_and_edits_while_queue_updates(self):
        self.run_native_tender_search(r"""
renderReview("tender","12954819");
search.focus();
const draft = node("textarea");
draft.value = "Unsent draft";
const expanded = node("details");
expanded.open = true;
inspector.append(draft,expanded);
const previous = tenderDraws.length;
for (const [query,expected,isComposing] of [
  ["12", ["12954819","12891091"], true],
  ["129", ["12954819"], true],
  ["12954819", ["12954819"], false],
]) {
  tenderState.page = 2;
  const checks = tenderFilterCalls, table = id("tenderTable").children;
  input(query,{isComposing});
  assert.equal(tenderFilterCalls,checks+1);
  assert.equal(tenderState.page,0);
  assert.notEqual(id("tenderTable").children,table);
  assert.deepEqual(queueKeys(),expected);
  assert.equal(tenderState.selected,"12954819");
  assert.equal(tenderDraws.length,previous);
  assert(inspector.contains(draft) && inspector.contains(expanded));
  assert.equal(draft.value,"Unsent draft");
  assert.equal(expanded.open,true);
  assert.equal(document.activeElement,search);
}
const checks = tenderFilterCalls;
search.dispatchEvent({type:"keydown",key:"Enter"});
assert.equal(tenderFilterCalls,checks,"Enter without input must not do a second refresh");
assert.equal(tenderDraws.length,previous);

input("10000001");
assert.deepEqual(queueKeys(),["10000001"]);
assert.equal(tenderDraws.length,previous+1);
assert.equal(tenderDraws.at(-1).row,tenderRows[1]);
assert(!inspector.contains(draft));

input("no-such-tender");
assert.deepEqual(queueKeys(),[]);
assert.equal(tenderDraws.length,previous+2);
assert.equal(tenderDraws.at(-1).row,undefined);
assert.equal(tenderState.selected,undefined);
assert.equal(id("tenderLayout").dataset.pane,"queue");
assert(id("tenderTable").find(n=>n.textContent==="No tenders match"));

input("",{inputType:"deleteContentBackward"});
assert.deepEqual(queueKeys(),["12954819","10000001"]);
assert.equal(tenderDraws.length,previous+3);
assert.equal(tenderDraws.at(-1).row,tenderRows[0]);
assert.equal(document.activeElement,search);
""")

    def test_tender_native_search_checks_drawn_record_and_lens_and_never_changes_explicit_paths(self):
        self.run_native_tender_search(r"""
renderReview("tender","12954819");
search.focus();
const original = tenderRows[0];
tenderRows[0] = {...original,notice_title:"New object, same bid ID"};
input("12954819");
assert.equal(tenderDraws.length,2);
assert.equal(tenderDraws.at(-1).row,tenderRows[0]);
assert.equal(tenderState.selected,original.bid_reference);

search.value = "10000001";
renderReview("tender",null,false,true);
assert.deepEqual(queueKeys(),["10000001"]);
assert.equal(tenderDraws.length,2);
assert.equal(currentCase,"12954819","Preserve-case refresh must not redraw or declare a new case drawn");
input("10000001");
assert.equal(tenderDraws.length,3);
assert.equal(tenderDraws.at(-1).row,tenderRows[1]);

// The same row under a new lens is different inspector content, regardless
// of whether the pending old inspector and current state have the same ID.
tenderState.lens = "timing";
input("10000001");
assert.equal(tenderDraws.length,4);
assert.equal(tenderDraws.at(-1).lens,"timing");
id("tenderLens").value = "mixed";
id("tenderLens").dispatchEvent({type:"change"});
assert.equal(tenderDraws.length,5);
assert.equal(tenderDraws.at(-1).lens,"mixed");
assert.deepEqual(queueKeys(),["10000001"]);

id("tenderMode").dispatchEvent({type:"change"});
assert.equal(tenderDraws.length,6,"An ordinary filter change retains its normal draw");
id("tenderTable").querySelector('button[aria-pressed="true"]').click();
assert.equal(tenderDraws.length,7,"An explicit click retains its normal draw");
assert.equal(tenderDraws.at(-1).row,tenderRows[1]);
input("10000001",{isTrusted:false});
assert.equal(tenderDraws.length,8,"Injected input must not enter the native fast path");
""")

    def test_clearing_filters_preserves_search_and_selected_lens(self):
        self.run_ui(r"""
id("tenderSearch").value="13103239";
id("tenderBudgetOnly").checked=true;
id("tenderMode").value="Public Bidding";
tenderState.page=4;
tenderState.queueReturn={key:"123",top:550};
assert.equal(activeQueueFilters("tender"),true);
resetReviewFilters("tender",{keepSearch:true});
assert.equal(id("tenderSearch").value,"13103239");
assert.equal(activeQueueFilters("tender"),false);
assert.equal(tenderState.lens,"mixed");
assert.equal(tenderState.page,0);
assert.equal(tenderState.queueReturn,null);
id("flagsOnly").checked=true;
id("awardSearch").value="water";
awardState.month="2026-05";
resetReviewFilters("award");
assert.equal(id("awardSearch").value,"");
assert.equal(awardState.month,"");
assert.equal(timelineRenders,1);
assert.equal(activeQueueFilters("award"),false);
""")

    def test_mobile_back_restores_named_row_and_unobscures_by_sticky_navigation(self):
        self.run_ui(r"""
renderReview("tender","12954819");
const selected=id("tenderTable").querySelector('button[aria-pressed="true"]');
selected.click();
assert.equal(id("tenderLayout").dataset.pane,"case");
assert.equal(document.activeElement,id("tenderInspector").querySelector(".case-heading"));
const replacement=id("tenderTable").querySelector('button[aria-pressed="true"]');
box={top:39,bottom:78};
showReviewQueue("tender");
assert.equal(id("tenderLayout").dataset.pane,"queue");
assert.equal(document.activeElement,replacement);
assert.deepEqual(scroll,[["absolute",750],["relative",-11]]);
assert.deepEqual(focusOptions,{preventScroll:true});
assert.equal(tenderState.queueReturn,null);
box={top:817,bottom:868};
tenderState.queueReturn={key:"12954819",top:790};
showReviewQueue("tender");
assert.deepEqual(scroll.slice(-2),[["absolute",790],["relative",30]]);
mobile=false;
tenderState.queueReturn={key:"12954819",top:800};
showReviewQueue("tender");
assert.equal(scroll.length,4);
assert.equal(document.activeElement,replacement);
""")

    def test_shortcut_selects_destination_and_moves_focus_from_prior_case(self):
        self.run_ui(r"""
renderReview("tender","12954819");
id("tenderTable").querySelector('button[aria-pressed="true"]').click();
openReviewSearch("award");
assert.equal(selectedTab,id("awards-tab"));
assert.equal(id("awardLayout").dataset.pane,"queue");
assert.equal(document.activeElement,id("awardSearch"));
openReviewSearch("tender");
assert.equal(selectedTab,id("tenders-tab"));
assert.equal(id("tenderLayout").dataset.pane,"queue");
assert.equal(document.activeElement,id("tenderSearch"));
assert.equal(tenderState.queueReturn,null);
""")

    def test_status_refresh_reuses_one_filtered_ordered_list_and_restores_same_row_focus(self):
        self.run_ui(r"""
const serverReviewMode=true;
let reviewConnection="connected";
const renderProjects=()=>{throw new Error("Unrelated infrastructure redraw");};
let filteredRows = tenderRows.slice(), scans = 0, signatures = 0;
reviewViews.tender.filter = () => {
  scans++;
  const rows = filteredRows.slice();
  Object.defineProperty(rows,"map",{value(callback) {
    signatures++;
    return Array.prototype.map.call(this,callback);
  }});
  return rows;
};
const visible=()=>id("tenderTable").children.map(d=>d.dataset.reference).filter(Boolean);
id("tenderReviewStatus").value="needs_documents";
renderReview("tender","12954819");
const draft=node("textarea");
draft.value="Synthetic unsent draft";
id("tenderInspector").append(draft);
const originalRow=id("tenderTable").querySelector('button[aria-pressed="true"]');
originalRow.focus();
scroller.scrollTop=200;
const originalTable=id("tenderTable").children;
scans=signatures=0;
refreshReviewStatusQueues();
assert.equal(scans,1);
assert.equal(signatures,1);
assert.equal(id("tenderTable").children,originalTable,"Unchanged ordered keys should not render");
assert.equal(document.activeElement,originalRow);

filteredRows=[tenderRows[2],tenderRows[0],tenderRows[1]];
scans=signatures=0;
refreshReviewStatusQueues();
assert.equal(scans,1,"Changed status result must use the list it just filtered");
assert.equal(signatures,1,"Pass the computed signature to the same-stack render");
assert.equal(tenderState.resultKeys,"12891091|12954819|10000001");
assert.deepEqual(visible(),["12891091","12954819"]);
const newRow=id("tenderTable").querySelector('button[aria-pressed="true"]');
assert.notEqual(newRow,originalRow);
assert.equal(document.activeElement,newRow);
assert.equal(tenderState.selected,"12954819");
assert.equal(currentCase,"12954819");
assert(id("tenderInspector").contains(draft));
assert.equal(draft.value,"Synthetic unsent draft");
assert.equal(scroller.scrollTop,200);
assert.deepEqual(draws,[["tender","12954819"]]);
""")

    def test_status_refresh_accepts_empty_list_clamps_page_and_never_reuses_it_across_calls(self):
        self.run_ui(r"""
const serverReviewMode=true, reviewConnection="connected";
let filteredRows=tenderRows.slice(), scans=0;
reviewViews.tender.filter=()=>{scans++;return filteredRows.slice();};
const visible=()=>id("tenderTable").children.map(d=>d.dataset.reference).filter(Boolean);
id("tenderReviewStatus").value="in_review";
tenderState.page=1;
renderReview("tender","12891091");
assert.deepEqual(visible(),["12891091"]);
id("tenderTable").querySelector('button[aria-pressed="true"]').focus();
const draft=node("textarea");
id("tenderInspector").append(draft);

filteredRows=[];
scans=0;
refreshReviewStatusQueues();
assert.equal(scans,1,"Empty is a prepared result, not a request to refilter");
assert.deepEqual(visible(),[]);
assert.equal(tenderState.resultKeys,"");
assert.equal(tenderState.page,0);
assert.equal(id("tenderRange").textContent,"0 tenders");
assert.equal(tenderState.selected,"12891091");
assert.equal(document.activeElement,id("tenderSearch"));
assert(id("tenderInspector").contains(draft));
assert.deepEqual(draws,[["tender","12891091"]]);
const empty=id("tenderTable").children;
scans=0;
refreshReviewStatusQueues();
assert.equal(scans,1);
assert.equal(id("tenderTable").children,empty);

filteredRows=[tenderRows[1]];
scans=0;
refreshReviewStatusQueues();
assert.equal(scans,1);
assert.deepEqual(visible(),["10000001"]);
assert.equal(tenderState.resultKeys,"10000001");
assert.equal(tenderState.selected,"12891091");
assert(id("tenderInspector").contains(draft));
filteredRows=[tenderRows[0]];
scans=0;
renderReview("tender");
assert.equal(scans,1);
assert.deepEqual(visible(),["12954819"],"Ordinary render must not inherit a previous prepared list");
assert.equal(tenderState.selected,"12954819");
assert(!id("tenderInspector").contains(draft));
""")

    def test_inactive_status_filters_do_not_scan_and_dpwh_keeps_its_own_visibility_branch(self):
        self.run_ui(r"""
const serverReviewMode=true;
let reviewConnection="unavailable", dpwhRenders=0;
const renderProjects=()=>{dpwhRenders++;};
reviewViews.dpwh = {state:{},filter:()=>{throw new Error("DPWH should use renderProjects directly");}};
for (const kind of ["award","tender"]) reviewViews[kind].filter=()=>{throw new Error("An inactive filter scanned " + kind);};
refreshReviewStatusQueues();
assert.equal(dpwhRenders,0);
for (const kind of ["award","tender","dpwh"]) assert.equal(id(kind+"ReviewStatus").disabled,true);

reviewConnection="connected";
id("dpwhReviewStatus").value="needs_documents";
id("infrastructure").hidden=true;
refreshReviewStatusQueues();
assert.equal(dpwhRenders,0);
for (const kind of ["award","tender","dpwh"]) assert.equal(id(kind+"ReviewStatus").disabled,false);
id("infrastructure").hidden=false;
refreshReviewStatusQueues();
assert.equal(dpwhRenders,1);
id("dpwhReviewStatus").value="";
refreshReviewStatusQueues();
assert.equal(dpwhRenders,1);

// The same prepared path must apply to Award, independently of Tender.
const first={record_id:"synthetic-a",title:"Award A",rank:1,anomaly_score:.6,review:true};
const second={record_id:"synthetic-b",title:"Award B",rank:2,anomaly_score:.5,review:false};
let awardScans=0;
awardRows=[first,second];
reviewViews.award.filter=()=>{awardScans++; return awardRows.slice();};
id("awardReviewStatus").value="in_review";
renderReview("award","synthetic-a");
const inspectorDraws=draws.length;
awardRows=[second,first];
awardScans=0;
refreshReviewStatusQueues();
assert.equal(awardScans,1);
assert.equal(awardState.resultKeys,"synthetic-b|synthetic-a");
assert.equal(awardState.selected,"synthetic-a");
assert.equal(draws.length,inspectorDraws);
""")

    def test_background_queue_refresh_restores_focus_or_falls_back_to_search(self):
        self.run_ui(r"""
renderReview("tender","12954819");
const focused=id("tenderTable").querySelector('button[aria-pressed="true"]');
focused.focus();
renderReview("tender",null,false,true);
const regenerated=id("tenderTable").querySelector('button[aria-pressed="true"]');
assert.notEqual(focused,regenerated);
assert.equal(document.activeElement,regenerated);
assert.deepEqual(draws,[["tender","12954819"]]);
tenderRows.shift();
renderReview("tender",null,false,true);
assert.equal(document.activeElement,id("tenderSearch"));
assert.equal(tenderState.selected,"12954819");
assert.deepEqual(draws,[["tender","12954819"]]);
""")

    def test_empty_recovery_preserves_search_and_focus_then_shows_official_source_on_no_match(self):
        self.run_ui(r"""
tenderState.lens="timing";
id("tenderSearch").value="12891091";
id("tenderBudgetOnly").checked=true;
renderReview("tender");
const clear=id("tenderTable").querySelector(".queue-recovery");
assert.equal(clear.textContent,"Clear filters, keep search");
clear.focus();
renderReview("tender",null,false,true);
assert.equal(document.activeElement,id("tenderTable").querySelector(".queue-recovery"));
document.activeElement.click();
assert.equal(id("tenderSearch").value,"12891091");
assert.equal(tenderState.selected,"12891091");
assert.equal(document.activeElement,id("tenderSearch"));
id("tenderSearch").value="no-match";
renderReview("tender");
const official=id("tenderTable").find(x=>x.tag==="a");
assert.equal(official.href,"https://philgeps.gov.ph/Indexes/index");
official.focus();
renderReview("tender",null,false,true);
assert.equal(document.activeElement.href,official.href);
""")

    def test_related_tender_outside_timing_budget_opens_exact_target(self):
        self.run_ui(r"""
tenderState.lens="timing";
id("tenderBudgetOnly").checked=true;
id("tenderSearch").value="12954819";
renderReview("tender","12954819");
assert.equal(currentCase,"12954819");
openRelatedTender({...tenderRows[2]});
assert.equal(selectedTab,id("tenders-tab"));
assert.equal(id("tenderLayout").dataset.pane,"case");
assert.equal(tenderState.selected,"12891091");
assert.equal(currentCase,"12891091");
assert.equal(tenderState.page,1);
assert.equal(id("tenderBudgetOnly").checked,false);
assert.equal(tenderState.lens,"timing");
assert.equal(document.activeElement.textContent,"Test 12891091");
showReviewQueue("tender");
assert.equal(currentCase,"12954819");
assert.equal(id("tenderSearch").value,"12954819");
assert.equal(id("tenderBudgetOnly").checked,true);
assert.equal(document.activeElement.dataset.queueFocus,"record:12954819");
""")



    def test_related_return_restores_exact_late_origin_and_scroll(self):
        self.run_ui(r"""
const early=["12971001","12971002"].map(ref=>mk(ref,"100-26-02-00307",true,1));
tenderRows.unshift(...early);
const original=tenderRows[2], related=tenderRows[4];
tenderState.lens="timing"; tenderState.previousForestFocus="feat:1";
id("tenderReviewStatus").value="needs_documents"; id("tenderMode").value="Competitive Bidding";
id("tenderBudgetOnly").checked=id("tenderFlagsOnly").checked=true;
id("tenderSearch").value="129"; tenderState.page=1;
renderReview("tender",original.bid_reference);
scroller.scrollTop=43; scroller.scrollLeft=7;
id("tenderTable").querySelector('button[aria-pressed="true"]').click();
openRelatedTender(related);
assert.equal(currentCase,related.bid_reference);
assert.equal(id("tenderMode").value,"");
showReviewQueue("tender");
assert.equal(currentCase,original.bid_reference);
assert.equal(tenderState.page,1);
assert.equal(id("tenderSearch").value,"129");
assert.equal(id("tenderMode").value,"Competitive Bidding");
assert.equal(id("tenderReviewStatus").value,"needs_documents");
assert.equal(tenderState.previousForestFocus,"feat:1");
assert.equal(id("tenderBudgetOnly").checked,true);
assert.equal(id("tenderFlagsOnly").checked,true);
assert.equal(scroller.scrollTop,43); assert.equal(scroller.scrollLeft,7);
assert.equal(document.activeElement.dataset.queueFocus,"record:"+original.bid_reference);
""")

    def test_related_return_missing_origin_does_not_select_lookalike(self):
        self.run_ui(r"""
const [origin,lookalike,related]=tenderRows;
lookalike.queued=true; lookalike.notice_title=origin.notice_title;
id("tenderBudgetOnly").checked=true;
renderReview("tender",origin.bid_reference);
openRelatedTender(related);
origin.queued=false;
showReviewQueue("tender");
assert.deepEqual(tenderFilter(),[lookalike]);
assert.equal(id("tenderTable").querySelector('button[aria-pressed="true"]'),null);
assert.equal(currentCase,undefined);
assert.equal(document.activeElement,id("tenderSearch"));
""")

    def test_related_return_yields_to_manual_search_and_shortcut(self):
        self.run_native_tender_search(r"""
const [origin,,related]=tenderRows;
for(const action of ["edit","shortcut"]){
  id("tenderBudgetOnly").checked=true; search.value=origin.bid_reference;
  renderReview("tender",origin.bid_reference); openRelatedTender(related);
  if(action==="edit") input(related.bid_reference); else openReviewSearch("tender");
  showReviewQueue("tender");
  assert.equal(search.value,action==="edit"?related.bid_reference:related.solicitation_number);
  assert.equal(id("tenderBudgetOnly").checked,false);
}
""")


    def test_related_return_cannot_reactivate_unavailable_saved_status(self):
        self.run_ui(r"""
const [origin,,related]=tenderRows;
id("tenderReviewStatus").value="needs_documents";
id("tenderBudgetOnly").checked=true;
renderReview("tender",origin.bid_reference);
openRelatedTender(related);
const status=id("tenderReviewStatus");
status.disabled=true;
assert.equal(status.value,"");
showReviewQueue("tender");
assert.equal(status.disabled,true);
assert.equal(status.value,"");
assert.equal(document.activeElement,id("tenderSearch"));
assert.notEqual(currentCase,origin.bid_reference);
""")

    def test_in_queue_related_bid_keeps_ordinary_back_behavior(self):
        self.run_ui(r"""
const [origin,,related]=tenderRows;
id("tenderSearch").value=origin.solicitation_number;
renderReview("tender",origin.bid_reference);
openRelatedTender(related); showReviewQueue("tender");
assert.equal(currentCase,related.bid_reference);
assert.equal(id("tenderSearch").value,origin.solicitation_number);
assert.equal(document.activeElement.dataset.queueFocus,"record:"+related.bid_reference);
""")

    def test_saved_tender_uses_actual_alternate_rank_instead_of_raw_array_page(self):
        self.run_ui(r"""
tenderState.lens="mixed";
tenderState.page=1;
publishOrder([C,A,B]);
assert.equal(data.tender.records.indexOf(C),2);
assert.equal(tenderLensRow(C).entry.rank,1);
id("tenderSearch").value=A.bid_reference;
id("tenderMode").value="Unrelated mode";
id("tenderXaiFilter").value="statutory";
id("tenderReviewStatus").value="needs_documents";
id("tenderFlagsOnly").checked=true;
openSavedReview(remember("tender",C));
assert.equal(selectedTab,id("tenders-tab"));
assert.equal(tenderState.lens,"mixed");
assert.equal(tenderState.page,0);
assert.equal(tenderState.selected,C.bid_reference);
assert.equal(currentCase,C.bid_reference);
assert.deepEqual(visibleTender(),[C.bid_reference,A.bid_reference]);
assert.equal(id("tenderTable").querySelector('button[aria-pressed="true"]').dataset.queueFocus,"record:"+C.bid_reference);
assertReviewFocused("tender",C.bid_reference);
for(const control of ["tenderSearch","tenderMode","tenderXaiFilter","tenderReviewStatus"]){
  assert.equal(id(control).value,"");
}
assert.equal(id("tenderFlagsOnly").checked,false);
showReviewQueue("tender");
assert.equal(document.activeElement.dataset.queueFocus,"record:"+C.bid_reference);
""", real_saved=True)

    def test_saved_tender_clears_alternate_budget_only_to_show_exact_off_budget_case(self):
        self.run_ui(r"""
tenderState.lens="timing";
publishOrder([B,A,C]);
id("tenderBudgetOnly").checked=true;
assert.deepEqual(tenderFilter().map(row=>row.bid_reference),[B.bid_reference]);
openSavedReview(remember("tender",C));
assert.equal(tenderState.lens,"timing");
assert.equal(id("tenderBudgetOnly").checked,false);
assert.equal(tenderState.page,1);
assert.deepEqual(visibleTender(),[C.bid_reference]);
assert.equal(tenderState.selected,C.bid_reference);
assertReviewFocused("tender",C.bid_reference);
""", real_saved=True)

    def test_missing_saved_tender_or_unrendered_target_does_not_open_another_review(self):
        self.run_ui(r"""
tenderState.lens="mixed";
publishOrder([C,A,B]);
renderReview("tender",A.bid_reference);
const trigger=node("button","Synthetic saved row");
trigger.focus();
selectedTab=id("saved-tab");
const drawCount=tenderDraws.length;
const oldPanel=id("tenderInspector").querySelector(".review-entry");
openSavedReview("tender:99009999");
openSavedReview(remember("tender",{bid_reference:"99009998"}));
assert.equal(selectedTab,id("saved-tab"));
assert.equal(document.activeElement,trigger);
assert.equal(tenderDraws.length,drawCount);
assert.equal(oldPanel.open,false);

const normalFilter=reviewViews.tender.filter;
let calls=0;
reviewViews.tender.filter=()=>{
  const rows=normalFilter();
  return ++calls===1 ? rows : rows.filter(row=>row!==C);
};
// Selection and rendering now use one exact prepared queue instead of
// re-filtering into a different record. The second-pass trap cannot redirect.
openSavedReview(remember("tender",C));
assert.equal(calls,1);
assert.equal(selectedTab,id("tenders-tab"));
assert.equal(tenderState.selected,C.bid_reference);
assertReviewFocused("tender",C.bid_reference);

// Keep the older no-wrong-review safety assertion when the renderer actually
// fails to attach the requested editor, even if the selected key looks right.
reviewViews.tender.filter=normalFilter;
renderReview("tender",A.bid_reference);
showReviewQueue("tender",{focusSearch:true});
const other=id("tenderInspector").querySelector(".review-entry");
assert(other && other.dataset.case===A.bid_reference && !other.open);
const normalDraw=reviewViews.tender.draw;
reviewViews.tender.draw=d=>{if(d!==C)normalDraw(d);};
selectedTab=id("saved-tab");trigger.focus();
openSavedReview(remember("tender",C));
assert.equal(selectedTab,id("tenders-tab"));
assert.equal(tenderState.selected,C.bid_reference);
assert.equal(id("tenderLayout").dataset.pane,"queue");
assert.equal(document.activeElement,trigger);
assert.equal(id("tenderInspector").querySelector(".review-entry"),other);
assert.equal(other.open,false);

// If the renderer also reports a different selected key, retain the earlier
// safe queue/Search recovery; never reveal the surviving sibling note.
reviewViews.tender.draw=d=>{if(d===C)tenderState.selected=A.bid_reference;else normalDraw(d);};
selectedTab=id("saved-tab");trigger.focus();
openSavedReview(remember("tender",C));
assert.equal(selectedTab,id("tenders-tab"));
assert.notEqual(tenderState.selected,C.bid_reference);
assert.equal(id("tenderLayout").dataset.pane,"queue");
assert.equal(document.activeElement,id("tenderSearch"));
assert.equal(id("tenderInspector").querySelector(".review-entry"),other);
assert.equal(other.open,false);
""", real_saved=True)

    def test_saved_award_preserves_exact_ordinary_page_and_focus(self):
        self.run_ui(r"""
awardRows=[1,2,3].map(n=>({record_id:"synthetic-award-"+n,title:"Award "+n,rank:n,anomaly_score:.55}));
const selected=awardRows[2];
awardState.month="2026-02";
id("awardSearch").value="ignored search";
id("awardCategory").value="ignored category";
id("flagsOnly").checked=id("awardLinked").checked=true;
openSavedReview(remember("award",selected));
assert.equal(selectedTab,id("awards-tab"));
assert.equal(awardState.page,1);
assert.equal(awardState.selected,selected.record_id);
assert.equal(awardState.month,"");
assert.equal(id("flagsOnly").checked,false);
assert.equal(id("awardLinked").checked,false);
assert.equal(id("awardSearch").value,"");
assert.equal(timelineRenders,1);
assertReviewFocused("award",selected.record_id);
""", real_saved=True)

    def test_demo_never_offers_an_inert_review_action_but_keeps_sources_and_print(self):
        self.run_ui(r"""
const tender={bid_reference:"12954819",
  official_notice_link:"https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=12954819"};
const host=node("section");
const labels=()=>host.children[0].children.map(x=>x.textContent);
publicReviewDemo=true;
drawCaseActions(host,"tender",tender,()=>{printCalled=true});
assert.deepEqual(labels(),["Open PhilGEPS bid notice 12954819","Print / Save case brief"]);
host.children[0].children[1].click();
assert.equal(printCalled,true);
publicReviewDemo=false;
host.replaceChildren();
drawCaseActions(host,"tender",tender,()=>{});
assert.ok(labels().includes("Open review form"));
const panel=node("details","","review-entry"), status=node("select");
status.setAttribute("name","status"); panel.append(status); host.append(panel);
host.children[0].children.find(x=>x.textContent==="Open review form").click();
assert.equal(panel.open,true);
assert.equal(document.activeElement,status);
host.replaceChildren();
dpwhEnabled=false;
drawCaseActions(host,"dpwh",{dpwh_contract_id:"abc"},()=>{});
assert.ok(!labels().includes("Open review form"));
""")
