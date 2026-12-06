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
    if (q==="button[aria-pressed=\"true\"]") return this.find(x=>x.tag==="button" && x.attrs["aria-pressed"]==="true");
    if (q.includes("status")) return this.find(x=>x.attrs.name==="status");
    return this.find(x=>x.className.split(" ").includes(q.slice(1)));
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
      const el=id("tenderInspector");
      el.replaceChildren();
      if (d) el.append(node("h2",d.notice_title,"case-heading"));
    }}
};
const tenderFilter=()=>{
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
const reviewKey=(kind,d)=>kind+":"+(d.bid_reference ?? d.dpwh_contract_id);
const reviewRecords=new Map([["tender:12954819",{}],["dpwh:abc",{}]]);
const isDpwhReviewEnabled=()=>dpwhEnabled;
const paintQueueStatuses=()=>{}, requestPrint=callback=>callback();
"""


def between(text, start, end):
    point = text.index(start)
    return text[point:text.index(end, point)]


@unittest.skipUnless(NODE, "Node is required to run the dashboard JavaScript")
class ReviewJourneyTests(unittest.TestCase):
    def run_ui(self, assertions):
        template = HTML.read_text(encoding="utf-8")
        workflow = WORKFLOW.read_text(encoding="utf-8")
        js = "\n".join([
            HARNESS,
            between(template, "function pageText(", "const reviewViews ="),
            between(template, "function showReviewCase(", "function factBlock("),
            between(template, "function drawCaseActions(", "function drawTenderEvidence("),
            between(template, "function openRelatedTender(", "function drawRelatedNotices("),
            between(workflow, "function hasCaseReview(", "function drawCaseReview("),
            assertions,
        ])
        result = subprocess.run(
            [NODE], input=js, capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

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
assert.equal(document.activeElement.dataset.queueFocus,"record:12891091");
""")

    def test_demo_never_offers_an_inert_review_action_but_keeps_sources_and_print(self):
        self.run_ui(r"""
const tender={bid_reference:"12954819",official_notice_link:"https://notices.philgeps.gov.ph/example"};
const host=node("section");
const labels=()=>host.children[0].children.map(x=>x.textContent);
publicReviewDemo=true;
drawCaseActions(host,"tender",tender,()=>{printCalled=true});
assert.deepEqual(labels(),["Open PhilGEPS notice","Print / Save case brief"]);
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
