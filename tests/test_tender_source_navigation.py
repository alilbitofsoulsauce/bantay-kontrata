"""Exercise linked procurement sources and print without opening external URLs."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


HTML = Path(__file__).resolve().parents[1] / "dashboard_template.html"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
DOM = r"""
const assert = require("node:assert/strict");
const controls = new Map();
const data = {snapshot_id:"synthetic-source-12345"};
const tenderState = {lens:"mixed"};
const MODEL_NOT_AVAILABLE = "Model not available in synthetic fixture";
const FICTIONAL_NOTICE = "Fictional training record";
const number = Intl.NumberFormat("en-PH");
const money = Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP"});
const fakeModel = {cutoffs:{"Isolation Forest":.5,"Extended Isolation Forest":.5}};
data.tender = fakeModel;
data.award = fakeModel;
const awardState = {};
const awardTitle = row => row.award_title;
const GUARDRAIL_TEXT = "No claims about misconduct";
const drawCaseHeading = () => {};
const drawCaseReview = () => {}, drawRelatedNotices = () => {}, drawPeerComparators = () => {};
const drawTenderEvidence = () => {};
const drawDualForestCard = () => {}, drawVerificationAndStatutory = (pane,kind,row,model,inputs) => pane.append(node('p',inputs.map(pair=>pair[0]).join(' ')));
const drawWaterfallSection = () => {}, drawFourModeAttribution = () => {}, drawRecourseAndWhatIf = () => {};
const factBlock = items => node("dl",items.flat().join(" "));
const publicReviewDemo = true;
const hasCaseReview = () => false;
const requestPrint = cb => cb();
function node(tag, text="", className="") {
  return {tag,textContent:String(text),className,children:[],attrs:{},dataset:{},
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children=[...items]; },
    setAttribute(name,value) { this.attrs[name] = value; },
    get childElementCount() { return this.children.length; },
  };
}
function id(name) {
  if (!controls.has(name)) controls.set(name,node("div"));
  return controls.get(name);
}
const externalLink = (label,href) => ({...node("a",label),href});
const walk = value => typeof value === "string" ? [] : [value, ...value.children.flatMap(walk)];
const text = value => walk(value).map(e=>e.textContent).join(" ");
const anchors = value => walk(value).filter(e=>e.tag === "a");

const REF = "99001001";
const OTHER_REF = "99001002";
const LEGACY_PREFIX = "https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=";
const LEGACY = LEGACY_PREFIX + REF;
const MODERN_PREFIX = "https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/";
const MODERN = MODERN_PREFIX + REF;
const SOURCE_ROUTES_WITHOUT_EXACT_NOTICE = [
  undefined, "", "https://philgeps.gov.ph/Indexes/index",
  "https://philgeps.gov.ph/Indexes/getFormerOpportunities",
  "https://philgeps.gov.ph/Indexes/viewMoreFormerTenders",
  "https://philgeps.gov.ph/Indexes/tender_corr_details/" + REF,
  LEGACY_PREFIX + OTHER_REF, MODERN_PREFIX + OTHER_REF,
];
const fixture = (url, extra={}) => ({
  bid_reference:REF, solicitation_number:"Synthetic only", notice_title:"Synthetic tender record",
  official_notice_link:url, procurement_mode:"Public Bidding", classification:"Goods",
  budget_peer_group:"Same mode", window_peer_group:"Same mode", prior_mode_share:80,
  prior_class_share:70, ...extra,
});
function ifPrint(record, kind="tender", includeTenderSource=kind === "tender") {
  populatePrintDossier(kind,record,fakeModel,record.notice_title,"Local fixture",[],[],includeTenderSource);
  return id("printDossier");
}
function otherPrint(record, lens) {
  const host = node("div");
  tenderLensReport(host,record,lens,true);
  return host;
}
function openInspector(record, lens) {
  tenderState.lens = lens;
  drawTender(record);
  return id("tenderInspector");
}
"""


COHORT_FIXTURE = r"""
const modelForKind = () => fakeModel, triageState = {}, reviewBadge = () => node("span");
const numOr = (value, alt) => Number.isFinite(value) ? value : alt;
const clickPrint = pane => walk(pane).find(x=>x.tag==="button" && /^Print \/ Save/.test(x.textContent)).onclick();
const getRecordConsensus = () => ({label:"Synthetic",summary:"Synthetic"});
const computeWaterfallSteps = (_d,_m,contexts) => ({
  basePath:1,baseScore:.5,finalPath:2,finalScore:.6,
  steps:contexts.map((context,index)=>({feature:"F"+index,context,index,deltaPath:0,endPath:2,endScore:.6,deltaScore:0}))
});
const getXaiMethod = () => ({values:null}), signed = x => String(x);
const renderTable = (target,_headers,rows) => target.append(node("table",rows.flat().join(" ")));
const getStatutoryFlags = () => [], getCounterfactual = () => ({narrative:"Synthetic"});
"""


@unittest.skipUnless(NODE, "Node is required for the Tender source-link regressions.")
class TenderSourceNavigationTests(unittest.TestCase):
    def invoke(self, assertions):
        template = HTML.read_text(encoding="utf-8")
        def snippet(start, end):
            begin = template.index(start)
            return template[begin:template.index(end, begin)]
        js = DOM + (
            snippet("function evidenceSource(", "function evidenceTime(")
            + snippet("function populatePrintDossier(", "/* ---------- NAVIGATION & QUEUE LOGIC")
            + snippet("const tenderLensNames =", "function tenderFilter(")
            + snippet("function drawCaseActions(", "function drawTenderEvidence(")
            + snippet("function drawAward(d)", "/* ---------- TAB 3:")
            + snippet("function renderTriageDiagnostic(", "let triageInitialized =")
            + assertions
        )
        run = subprocess.run([NODE], input=js, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_source_card_distinguishes_identified_awards_and_withheld_totals(self):
        self.invoke(COHORT_FIXTURE + r"""
const base = {anomaly_score:.6, extended_score:.61, approved_budget_php:90000,
  budget_peer_median_php:1000, notice_window_days:3, window_peer_median_days:5,
  budget_peer_group:"Same mode", window_peer_group:"Same mode"};
const unavailable = "Unavailable in this snapshot", sentinel = 79531.12;
function render(status,count,total) {
  const record = Object.freeze(fixture(LEGACY, {...base, award_aggregate_status:status,
    observed_official_awards:count, observed_official_award_total_php:total}));
  const pane = openInspector(record,"if");
  const card = walk(pane).find(e=>e.className==="source-card"
    && e.children.some(c=>c.textContent==="Source record"));
  assert.ok(card,"render the selected tender's actual source card");
  const facts = card.children.find(e=>e.tag==="dl").textContent;
  return {facts, card:text(card), pane};
}
for (const n of [0,1,2]) for (const raw of [null,sentinel]) {
  const {facts, card, pane} = render("incomplete_due_to_unresolved_awards",n,raw);
  assert.ok(facts.includes("Identifiable linked award records "+n+" Linked award total in this extract "+unavailable));
  assert.match(card,/unresolved award information for this bid.*total is withheld/i);
  assert.ok(!card.includes(money.format(sentinel)));
  clickPrint(pane);
  assert.ok(!text(id("printDossier")).includes(money.format(sentinel)));
}
const none=render("not_observed_in_extract",0,null);
assert.ok(none.facts.includes("Identifiable linked award records 0 Linked award total in this extract "+unavailable));
assert.match(none.card,/No identifiable award record is linked.*does not mean no award was made/i);
for (const amount of [0,12345.67]) {
  const ok=render("observed_in_extract",1,amount);
  assert.ok(ok.facts.includes("Linked award total in this extract "+money.format(amount)));
  assert.match(ok.card,/only the identifiable award records linked to this bid/i);
}
for (const count of [undefined,null,"0",-1,1.5]) {
  const old=render(undefined,count,null);
  assert.ok(old.facts.includes("Identifiable linked award records "+unavailable+" Linked award total in this extract "+unavailable));
  assert.match(old.card,/does not establish coverage.*unavailable total is not zero/i);
}
const legacy=render(undefined,2,sentinel);
assert.ok(legacy.facts.includes("Identifiable linked award records 2 Linked award total in this extract "+unavailable));
assert.ok(!legacy.card.includes(money.format(sentinel)));
""")

    def test_classification_saturation_is_visible_in_the_saved_tender_and_print(self):
        self.invoke(COHORT_FIXTURE + r"""
const target=fixture(LEGACY,{classification:"Civil Works",review:true,extended_review:true,
  anomaly_score:.6,extended_score:.61,approved_budget_php:200,budget_peer_median_php:100,
  notice_window_days:3,window_peer_median_days:5});
data.tender.records = [target,{...target,bid_reference:OTHER_REF},{...target,classification:"Goods",review:false}];
const pane=openInspector(target,"if");
clickPrint(pane);
for (const output of [text(pane),text(id("printDossier"))]) {
  assert.match(output,/2 of 2 Civil Works tenders/i);
  assert.match(output,/cannot distinguish/i);
}
data.tender.records[1].review=false;
openInspector(target,"if");
assert.match(text(pane),/1 of 2 Civil Works tenders/i);
assert.doesNotMatch(text(pane),/cannot distinguish/i);
data.tender.records[1].review=null;
openInspector(target,"if");
assert.doesNotMatch(text(pane),/of 2 Civil Works tenders/i);
""")

    def test_broad_budget_comparison_warns_only_for_lenses_using_budget(self):
        self.invoke(COHORT_FIXTURE + r"""
const entry = {rank:1,score:.7,queued:true,active:true};
data.tender_model_comparison = {status:"ready",version:"tender-model-policy-v1",
  eligible_count:1,capacity:1,by_reference:{[REF]:{mixed:entry,timing:entry}}};
for(const group of ["Same mode","All city tenders","Same mode and classification"]) {
  const r=fixture(LEGACY,{anomaly_score:.6,extended_score:.61,budget_peer_group:group,
    approved_budget_php:240,budget_peer_median_php:100,notice_window_days:3,window_peer_median_days:5});
  for(const lens of ["if","mixed","timing","draft"]) {
    if(lens==="draft")renderTriageDiagnostic("tender",r);
    const pane=lens==="draft"?id("triageResult"):openInspector(r,lens);
    clickPrint(pane);
    for(const output of [text(pane),text(id("printDossier"))]){
      assert.equal(/budget peers may include other classifications/i.test(output),
        lens!=="timing" && group!=="Same mode and classification",lens+" "+group);
    }
  }
}
""")

    def test_prior_extract_scope_in_snapshot_screen_and_print(self):
        self.invoke(COHORT_FIXTURE + r"""
const record = Object.freeze(fixture(LEGACY, {
  anomaly_score:.6, extended_score:.61, approved_budget_php:200, budget_peer_median_php:100,
  notice_window_days:3, window_peer_median_days:5, prior_mode_share:85, prior_class_share:75,
  budget_peer_group:"All city tenders", window_peer_group:"All city tenders",
}));
const old = JSON.stringify(record);
const inspector = openInspector(record, "if");
const check = output => {
  assert.doesNotMatch(output, /all city tenders/i);
  assert.match(output, /all eligible tenders in the prior 365-day extract/i);
  assert.match(output, /85\.00% of eligible tenders in the prior 365-day extract used this mode group/i);
  assert.match(output, /75\.00% of eligible tenders in the prior 365-day extract used this classification/i);
  assert.doesNotMatch(output, /(?:14|15|17|20) (?:records|tenders|peers)\b/i);
};
check(text(inspector)); clickPrint(inspector); check(text(id("printDossier")));
const entry = {rank:1,score:.7,queued:true,active:true};
data.tender_model_comparison = {status:"ready",version:"tender-model-policy-v1",
  eligible_count:1,capacity:1,by_reference:{[REF]:{mixed:entry,timing:entry}}};
for (const lens of ["timing","mixed"]) {
  const scope = record;
  const pane = openInspector(scope,lens);
  const verifyLens = s => {
    assert.match(s, /Timing peers All eligible tenders in the prior 365-day extract/i);
    if (lens === "mixed") assert.match(s, /Budget peers All eligible tenders in the prior 365-day extract/i);
    assert.doesNotMatch(s, /all city tenders/i);
  };
  verifyLens(text(pane)); clickPrint(pane); verifyLens(text(id("printDossier")));
}
assert.equal(JSON.stringify(record),old, "display mapping must not rewrite the stored record");
""")

    def test_live_supplier_history_uses_only_the_prior_extract_on_screen_and_in_print(self):
        self.invoke(COHORT_FIXTURE + r"""
const r = {
  award_title:"Draft example",awardee_name:"Sample",award_date:"2025-05-04",category:"Goods",
  contract_amount:450,peer_median_php:300,days_to_quarter_end:57,category_365d:52,
  vendor_share_pct:2.5,vendor_category_30d:3,anomaly_score:.6,extended_score:.61,
  vendor_profile:{is_known_vendor:true,as_of_date:"2025-05-04",prior_365d_share_pct:2.5,
    prior_30d_same_category_awards:3},
  history:{window_start:"2024-05-04",window_end_exclusive:"2025-05-04",peer_count:120,
    snapshot_latest_date:"2025-12-08"}
};
renderTriageDiagnostic("award", r);
const pane=id("triageResult");
clickPrint(pane);
for (const output of [text(pane),text(id("printDossier"))]) {
  assert.doesNotMatch(output,/Cumulative register spend|Register awards|Peak 30-day burst|city awards/i);
  assert.match(output,/2024-05-04.*2025-05-04.*120/);
  assert.match(output,/2\.50%/);
  assert.match(output,/3 same-category awards/);
  assert.match(output,/name match/i);
}
renderTriageDiagnostic("award", {...r,fictional:true,hypothetical_vendor_overrides:true});
clickPrint(pane);
for (const output of [text(pane),text(id("printDossier"))]) {
  assert.match(output,/simulated supplier history/i);
  assert.doesNotMatch(output,/name match/i);
}
""")

    def test_live_tender_uses_each_group_and_the_extract_denominator(self):
        self.invoke(COHORT_FIXTURE + r"""
const r = Object.freeze(fixture(null, {
  anomaly_score:.6,extended_score:.61,approved_budget_php:200,budget_peer_median_php:100,
  notice_window_days:3,window_peer_median_days:5,prior_mode_share:85,prior_class_share:75,
  budget_peer_group:"Same mode and classification",window_peer_group:"Same mode",
}));
renderTriageDiagnostic("tender",r);
const verify = output => {
  assert.match(output,/Budget comparison group Same mode and classification/i);
  assert.match(output,/Timing comparison group Same mode(?! and classification)/i);
  assert.match(output,/85\.00% of eligible tenders in the prior 365-day extract used this mode group/i);
  assert.match(output,/75\.00% of eligible tenders in the prior 365-day extract used this classification/i);
  assert.doesNotMatch(output,/all city tenders/i);
};
const pane = id("triageResult");
verify(text(pane)); clickPrint(pane); verify(text(id("printDossier")));
renderTriageDiagnostic("tender",{...r,budget_peer_group:"All city tenders",window_peer_group:"All city tenders",prior_mode_share:null});
assert.match(text(pane),/Budget comparison group All eligible tenders in the prior 365-day extract/i);
assert.match(text(pane),/Timing comparison group All eligible tenders in the prior 365-day extract/i);
assert.doesNotMatch(text(pane),/0\.00% of eligible tenders in the prior 365-day extract used this mode group/i);
const supplied = ["sent budget", "sent interval", "sent mode share", "sent class share", "sent quarter"];
renderTriageDiagnostic("tender",{...r,input_contexts:supplied});
clickPrint(pane);
for (const output of [text(pane),text(id("printDossier"))]) {
  for (const ctx of supplied) assert(output.includes(ctx));
  assert.match(output,/Mode and classification share denominator All eligible tenders in the prior 365-day extract, excluding the publication day/i);
}
assert.equal(r.window_peer_group,"Same mode");
""")

    def test_all_print_modes_keep_matching_bid_and_exact_full_url_when_scores_are_unavailable(self):
        self.invoke(r"""
for (const url of [LEGACY, MODERN]) {
  const record = fixture(url);
  const ifDoc = ifPrint(record);
  const ifOutput = text(ifDoc);
  assert.deepEqual(anchors(ifDoc).map(a=>a.href),[url]);
  assert.equal(anchors(ifDoc)[0].textContent,"Open PhilGEPS bid notice " + REF);
  assert(ifOutput.includes("Bid reference: " + REF), "Print the ref separately from URL");
  assert(ifOutput.includes(url), "The entire stored URL must be copyable in print");
  assert.match(ifOutput,/Model not available/);
  assert(ifOutput.indexOf(url) < ifOutput.indexOf(MODEL_NOT_AVAILABLE));
  for (const lens of ["mixed","timing"]) {
    const report = otherPrint(record,lens);
    const output = text(report);
    assert.deepEqual(anchors(report).map(a=>a.href),[url]);
    assert.equal(anchors(report)[0].textContent,"Open PhilGEPS bid notice " + REF);
    assert(output.includes("Bid reference: " + REF));
    assert(output.includes(url));
    assert.match(output,/Not computed for this tender/);
    assert(output.indexOf(url) < output.indexOf("Not computed for this tender"));
  }
}
""")

    def test_non_exact_and_missing_urls_are_not_substituted_in_any_print_mode(self):
        self.invoke(r"""
for (const url of SOURCE_ROUTES_WITHOUT_EXACT_NOTICE) {
  for (const output of [ifPrint(fixture(url)), otherPrint(fixture(url),"mixed"),
    otherPrint(fixture(url),"timing")]) {
    assert.match(text(output), /exact.*(?:unavailable|not available)/i);
    assert(!text(output).includes(LEGACY) && !text(output).includes(MODERN),
      "Do not manufacture a detail URL from a reference");
    if (url) assert(!text(output).includes(url));
    assert.equal(anchors(output).length,0);
  }
}
const noBid = ifPrint(fixture(LEGACY,{bid_reference:undefined}));
assert.match(text(noBid), /exact.*(?:unavailable|not available)/i);
assert(!text(noBid).includes(LEGACY));
const wrongField = ifPrint(fixture(undefined,{source_url:LEGACY,solicitation_number:REF}));
assert.match(text(wrongField), /Exact notice link unavailable in this snapshot/);
assert.equal(anchors(wrongField).length,0);
assert(!text(wrongField).includes(LEGACY));
""")

    def test_fictional_and_nonhistorical_prints_do_not_gain_an_exact_link(self):
        self.invoke(r"""
for (const url of [LEGACY,MODERN]) {
  const mock = fixture(url,{fictional:true});
  for (const report of [ifPrint(mock),otherPrint(mock,"mixed"),otherPrint(mock,"timing")]) {
    assert(!text(report).includes(url));
    assert.equal(anchors(report).length,0);
  }
  const liveDraft = ifPrint(fixture(url),"tender",false);
  assert(!text(liveDraft).includes(url));
  assert.equal(anchors(liveDraft).length,0);
  const award = ifPrint(fixture(url),"award");
  assert(!text(award).includes(url));
  assert.doesNotMatch(text(award),/exact.*(?:unavailable|not available)/i);
  assert.match(text(award),/Model not available/);
}
""")


    def test_tender_inspector_and_its_print_button_route_only_the_explicit_exact_record(self):
        self.invoke(r"""
for (const lens of ["if","mixed","timing"]) {
  for (const url of [LEGACY,MODERN]) {
    const inspector = openInspector(fixture(url),lens);
    assert.deepEqual(anchors(inspector).map(a=>a.href),[url]);
    assert.equal(anchors(inspector)[0].textContent,"Open PhilGEPS bid notice " + REF);
    const print = walk(inspector).find(e=>e.tag === "button" && e.textContent === "Print / Save case brief");
    print.onclick();
    const report = id("printDossier");
    assert.deepEqual(anchors(report).map(a=>a.href),[url]);
    assert(text(report).includes(url));
    assert(text(report).includes("Bid reference: " + REF));
  }
  for (const url of SOURCE_ROUTES_WITHOUT_EXACT_NOTICE) {
    const inspector = openInspector(fixture(url),lens);
    assert.equal(anchors(inspector).length,0);
    assert.match(text(inspector),/Exact notice link unavailable in this snapshot/);
  }
  assert.equal(anchors(openInspector(fixture(LEGACY,{fictional:true}),lens)).length,0);
}
""")


    def test_award_action_links_only_its_distinct_linked_tender_and_says_what_it_is_not(self):
        self.invoke(r"""
const AWARD_REF = "77550123";
const choose = (href, changes={}) => ({
  ...fixture(href), official_award_reference:AWARD_REF, award_reference:AWARD_REF, ...changes
});
const drawAwardActions = record => {
  const host = node("div");
  drawCaseActions(host,"award",record,()=>{});
  return host;
};
for (const href of [LEGACY,MODERN]) {
  const awarded = drawAwardActions(choose(href));
  assert.deepEqual(anchors(awarded).map(a=>a.href),[href]);
  assert.equal(anchors(awarded)[0].textContent,"Open linked PhilGEPS tender notice " + REF);
  assert.match(text(awarded),/tender notice.*not.*award notice.*signed contract/i);
  assert(!anchors(awarded)[0].textContent.includes(AWARD_REF));
}
for (const href of [...SOURCE_ROUTES_WITHOUT_EXACT_NOTICE, LEGACY_PREFIX + AWARD_REF, MODERN_PREFIX + AWARD_REF]) {
  const awarded = drawAwardActions(choose(href));
  assert.equal(anchors(awarded).length,0,"Never synthesize or substitute an award-reference URL");
  assert(!text(awarded).includes(LEGACY) && !text(awarded).includes(MODERN));
}
assert.equal(anchors(drawAwardActions(choose(LEGACY,{fictional:true}))).length,0);
const noBid = drawAwardActions(choose(LEGACY,{bid_reference:undefined,source_url:LEGACY}));
assert.equal(anchors(noBid).length,0);
assert(!text(noBid).includes(LEGACY));

const dpwh = node("div");
drawCaseActions(dpwh,"dpwh",{dpwh_contract_id:"SYNTH001"},()=>{});
assert.equal(anchors(dpwh).length,1);
assert.match(anchors(dpwh)[0].textContent,/look up|manual/i);
assert.equal(anchors(dpwh)[0].href,"https://transparency.dpwh.gov.ph/");
assert.doesNotMatch(text(dpwh),/Linked tender notice/);
""")

    def test_award_historical_print_button_keeps_the_existing_link_before_missing_scores(self):
        self.invoke(r"""
const AWARD_REF = "77550123";
const choose = (href, changes={}) => ({
  ...fixture(href), official_award_reference:AWARD_REF, award_reference:AWARD_REF,
  record_id:"synthetic-award-1", award_title:"Synthetic award",
  peer_scope:"Same category", vendor_share_pct:8, ...changes,
});
function awardPrint(record) {
  drawAward(record);
  const inspector=id("inspector");
  const btn=walk(inspector).find(e=>e.tag === "button" && e.textContent === "Print / Save case brief");
  btn.onclick();
  return id("printDossier");
}
for (const url of [LEGACY,MODERN]) {
  const report = awardPrint(choose(url));
  assert.deepEqual(anchors(report).map(a=>a.href),[url]);
  assert.equal(anchors(report)[0].textContent,"Open linked PhilGEPS tender notice " + REF);
  assert(text(report).includes(url),"Print the exact stored URL as copyable text");
  assert(text(report).includes("Linked tender bid reference: " + REF));
  assert(text(report).includes("Recorded award reference: " + AWARD_REF));
  assert.match(text(report),/tender notice.*not.*award notice.*signed contract/i);
  assert.match(text(report),/Model not available/);
  assert(text(report).indexOf(url) < text(report).indexOf(MODEL_NOT_AVAILABLE));
}
for (const href of [undefined,LEGACY_PREFIX+AWARD_REF,MODERN_PREFIX+AWARD_REF]) {
  const report = awardPrint(choose(href));
  assert.equal(anchors(report).length,0);
  assert.match(text(report),/Exact linked tender notice.*unavailable/i);
  if (href) assert(!text(report).includes(href));
}
assert.equal(anchors(awardPrint(choose(LEGACY,{fictional:true}))).length,0);
""")


if __name__ == "__main__":
    unittest.main()
