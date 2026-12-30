"""Synthetic private print handoff, never fetches reviews or opens document links."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


HTML = Path(__file__).resolve().parents[1] / "dashboard_template.html"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
DOM = r"""
const assert = require("node:assert/strict");
const data = {snapshot_id:"snapshot-1234567890-fixture"};
const MODEL_NOT_AVAILABLE = "Synthetic model not available";
const FICTIONAL_NOTICE = "Synthetic fictional fixture";
const GUARDRAIL_TEXT = "A score is not a finding.";
const number = Intl.NumberFormat("en-PH");
const money = Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP"});
const tenderState = {lens:"mixed"};
const fakeModel = {features:[],cutoffs:{"Isolation Forest":.51,"Extended Isolation Forest":.61}};
const getRecordConsensus = () => ({label:"fixture agreement",summary:"fixture summary"});
const computeWaterfallSteps = () => null;
const getXaiMethod = () => ({values:null});
const getStatutoryFlags = () => [];
const getCounterfactual = () => ({narrative:"No recomputation"});
const renderTable = () => {};
let serverReviewMode = true, publicReviewDemo = false;
let reviewConnection = "connected", reviewRevision = 5, reviewStore = null;
const reviewStatuses = new Map([["needs_documents","Needs documents"]]);
const reviewViews = {tender:{key:"bid_reference"},award:{key:"record_id"},dpwh:{key:"dpwh_contract_id"}};
const controls = new Map(), printEvents = new Map();
let explicitPrint = null, selectedEvidence = null, printInvocations = 0;
const window = {
  addEventListener(name,callback){printEvents.set(name,callback);},
  print(){printInvocations++;},
};
function node(tag, content="", cls="") {
  return {tag,textContent:String(content),className:cls,children:[],
    append(...items){this.children.push(...items);},
    replaceChildren(...items){this.children=[...items];},
    setAttribute() {},
  };
}
function id(name) {
  if (!controls.has(name)) controls.set(name,node("div"));
  return controls.get(name);
}
const externalLink = (label,href) => ({...node("a",label),href});
const walk = value => typeof value === "string" ? [] : [value,...value.children.flatMap(walk)];
const text = value => walk(value).map(e=>e.textContent).join(" ");
const anchors = value => walk(value).filter(e=>e.tag === "a");
const fields = value => new Map(walk(value).filter(e=>e.children[0]?.tag === "dt" && e.children[1]?.tag === "dd")
  .map(e=>[e.children[0].textContent, e.children[1].textContent]));

const REF = "99001001", KEY = "tender:" + REF;
const SOURCE = "https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=" + REF;
const card = Object.freeze({
  bid_reference:REF, notice_title:"Synthetic procurement", official_notice_link:SOURCE,
  anomaly_score:.65, extended_score:.62, review:true, extended_review:true,
});
const dpwh = Object.freeze({
  dpwh_contract_id:"SYNTH-001", anomaly_score:.65, extended_score:.62, review:true, extended_review:true,
});
const DPWH_KEY = "dpwh:" + dpwh.dpwh_contract_id;
const saved = Object.freeze({
  key:KEY, status:"needs_documents", reviewer:"Private reviewer marker 457",
  evidence_ref:"Private referee citation section 5",
  evidence_url:"https://example.invalid/local-reviewer-document",
  notes:"Private note only, inspect the afternoon stamp.",
  updated_at:"2025-11-17T08:30:00.000Z",
});
const reviewRecords = new Map([[KEY,{kind:"tender",d:card}], [DPWH_KEY,{kind:"dpwh",d:dpwh}]]);
const reviewKey = (kind,d) => kind + ":" + d[reviewViews[kind].key];
const hasCaseReview = (kind,d) => reviewRecords.has(reviewKey(kind,d));
let reviewLog = new Map([[KEY,saved], [DPWH_KEY,{...saved,key:DPWH_KEY}]]);
const expectedPrivate = [saved.reviewer,saved.evidence_ref,saved.evidence_url,saved.notes,saved.updated_at];

function render(record=card, kind="tender", source=kind === "tender") {
  populatePrintDossier(kind,record,fakeModel,"Synthetic local case","",[],[],source);
  return id("printDossier");
}
const dpwhModel = fakeModel, projectState = {};
let dpwhHasExplanation = true;
const dpwhScoreAvailable = d => Number.isFinite(d.anomaly_score) && Number.isFinite(d.extended_score);
const dpwhExplanationAvailable = () => dpwhHasExplanation;
const DPWH_SCORE_UNAVAILABLE = "Synthetic source-only record";
const pct = String, signed = String;
const drawCaseHeading = () => {}, drawDualForestCard = () => {}, drawVerificationAndStatutory = () => {};
const drawWaterfallSection = () => {}, drawFourModeAttribution = () => {}, drawRecourseAndWhatIf = () => {};
const drawPeerComparators = () => {}, drawCaseReview = () => {};

function projectHandoff(storedUrl, explained, overrides={}) {
  dpwhHasExplanation = explained;
  const record = Object.freeze({...dpwh, dpwh_contract_id:"SYNTH001", source_url:storedUrl,
    title:"Synthetic road", infra_year:2026, ...overrides});
  const key = reviewKey("dpwh",record);
  reviewRecords.set(key,{kind:"dpwh",d:record});
  reviewLog.set(key,{...saved,key});
  drawProjectDetail(record);
  drawProjectInspector(record);
  const inspector=id("dpwhInspector");
  const printAction=walk(inspector).find(e=>e.tag==="button" && e.textContent==="Print / Save case brief");
  assert(printAction);
  printAction.onclick();
  return {inspector, map:id("mapDetail"), report:id("printDossier"), record};
}

function assertOmitted(output) {
  for (const marker of expectedPrivate) assert(!text(output).includes(marker), "Stale private print data");
}
"""


@unittest.skipUnless(NODE, "Node is required for private evidence print tests.")
class PrivateReviewPrintTests(unittest.TestCase):
    def invoke(self, assertions):
        source = HTML.read_text(encoding="utf-8")

        def snippet(start, end):
            begin = source.index(start)
            return source[begin:source.index(end, begin)]

        js = (
            DOM
            + snippet("function evidenceSource(", "function evidenceTime(")
            + snippet("function requestPrint(", "/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET")
            + snippet("function populatePrintDossier(", "/* ---------- NAVIGATION & QUEUE LOGIC")
            + snippet("function drawCaseActions(", "function drawTenderEvidence(")
            + snippet("function drawTender(d)", "/* ---------- TAB 3:")
            + snippet("function drawProjectDetail(", "function renderProjects(")
            + snippet("function factBlock(", "function reviewBadge(")
            + snippet("const tenderLensNames =", "function tenderFilter(")
            + assertions
        )
        result = subprocess.run([NODE], input=js, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


    def test_dpwh_exact_project_citation_is_the_same_in_inspector_map_and_both_print_paths(self):
        self.invoke(r"""
const url="https://transparency.dpwh.gov.ph/projects/SYNTH001";
for(const explained of [true,false]){
  const {inspector,map,report,record}=projectHandoff(url,explained);
  for(const surface of [inspector,map,report]){
    assert.deepEqual(anchors(surface).map(a=>a.href),[url]);
    assert(anchors(surface)[0].textContent.includes(record.dpwh_contract_id));
  }
  assert(text(report).includes(url),"Printed URL must remain readable without clicking");
  assert(text(report).includes(data.snapshot_id),"Keep the complete edition identifier");
  assert(text(report).includes(record.dpwh_contract_id));
  if(explained){
    assert.equal(fields(report).get("Reviewer-entered evidence URL"),saved.evidence_url);
    assert(!anchors(report).some(a=>a.href===saved.evidence_url),"Private review text is not a snapshot source");
  } else {
    assertOmitted(report);
    assert.match(text(report),/source facts only/i);
  }
}
""")

    def test_dpwh_unbound_project_sources_keep_manual_lookup_separate_from_exact_evidence(self):
        self.invoke(r"""
const portal="https://transparency.dpwh.gov.ph/";
const exact=portal+"projects/SYNTH001";
for(const stored of [undefined,"",portal+"projects/SYNTH002",exact+"?edition=2",
                      exact+"#fragment",portal+"projects/synth001","https://example.invalid/projects/SYNTH001"]){
  for(const explained of [true,false]){
    const {inspector,map,report,record}=projectHandoff(stored,explained);
    for(const surface of [inspector,map,report]){
      assert.deepEqual(anchors(surface).map(a=>a.href),[portal]);
      assert.match(anchors(surface)[0].textContent,/look up|manual/i);
      assert.match(text(surface),/unavailable|not available/i);
      assert(!text(surface).includes(exact),"Never synthesize a project citation from just an ID");
      if(stored) assert(!text(surface).includes(stored),"Do not print a contradictory or unrecognized destination");
    }
    assert(text(report).includes(record.dpwh_contract_id));
    assert(text(report).includes(data.snapshot_id));
  }
}
""")

    def test_connected_member_print_keeps_user_entered_fields_separate_from_snapshot_source(self):
        self.invoke(r"""
const output = render();
const panel = walk(output).find(e=>e.children.some(h=>h.tag==="h3" && h.textContent==="4. Saved review & sign-off"));
assert(panel);
assert.match(text(panel),/Private, reviewer-entered information as last loaded\./);
assert.match(text(panel),/This brief does not independently verify it/);
assert.match(text(panel),/Check before sharing/);
const values = fields(panel);
assert.equal(values.get("Saved review status"),"Needs documents");
assert.equal(values.get("Recorded reviewer"),saved.reviewer);
assert.equal(values.get("Reviewer-entered document reference"),saved.evidence_ref);
assert.equal(values.get("Reviewer-entered evidence URL"),saved.evidence_url);
assert.equal(values.get("Review entry updated (UTC)"),saved.updated_at);
assert.equal(values.get("Reviewer notes"),saved.notes);
assert.equal(anchors(panel).length,0,"Reviewer citation remains plain text, not the snapshot source");
assert.deepEqual(anchors(output).map(link=>link.href),[SOURCE]);
const snapshotSection = walk(output).find(e=>e.tag==="section" && e.children[0]?.textContent==="PhilGEPS source");
assert(snapshotSection);
assertOmitted(snapshotSection);
const generated = walk(output).find(e=>e.textContent.startsWith("Generated (PHT): "));
assert(generated);
assert(!generated.textContent.includes(saved.updated_at));
assert.match(text(panel),/Prepared \/ Screened By/);
""")

    def test_unconfirmed_server_omits_stale_map_but_only_a_confirmed_state_can_say_no_loaded_review(self):
        self.invoke(r"""
for (const [state,revision] of [
  ["locked",5], ["connecting",5], ["unavailable",5],
  ["connected",null], ["connected",-1], ["connected",1.2],
]) {
  reviewConnection=state; reviewRevision=revision;
  const output=render();
  assertOmitted(output);
  assert.match(text(output), /server review state was not confirmed/);
  assert.match(text(output), /A review may still exist/);
  assert.doesNotMatch(text(output), /No saved review is loaded/);
  assert.deepEqual(anchors(output).map(link=>link.href),[SOURCE]);
}
reviewConnection="connected"; reviewRevision=5; reviewLog=new Map();
const loaded=render();
assertOmitted(loaded);
assert.match(text(loaded),/No saved review is loaded for this case/);
assert.doesNotMatch(text(loaded),/server review state was not confirmed/);
""")

    def test_drafts_fictional_and_demo_do_not_include_private_data_but_historical_dpwh_does(self):
        self.invoke(r"""
const futureDraft = {...card};
const out = render(futureDraft,"tender",false);
assertOmitted(out);
assert.match(text(out),/Saved review details are not included for this brief/);
assert.equal(anchors(out).length,0);

const fake = {...card,fictional:true};
reviewRecords.set(KEY,{kind:"tender",d:fake});
const fictionalOutput = render(fake);
assertOmitted(fictionalOutput);
assert.match(text(fictionalOutput),/Saved review details are not included for this brief/);
assert.equal(anchors(fictionalOutput).length,0);
reviewRecords.set(KEY,{kind:"tender",d:card});

publicReviewDemo=true;
const demo=render();
assertOmitted(demo);
assert.match(text(demo),/Saved review details are not included for this brief/);
assert.doesNotMatch(text(demo),/No saved review is loaded/);
assert.deepEqual(anchors(demo).map(link=>link.href),[SOURCE]);
publicReviewDemo=false;

const infrastructure=render(dpwh,"dpwh",false);
assert.equal(fields(infrastructure).get("Reviewer notes"),saved.notes);
assert.equal(anchors(infrastructure).length,0);
""")

    def test_local_session_last_loaded_and_alternate_print_have_independent_scope(self):
        self.invoke(r"""
serverReviewMode=false;
reviewConnection="unavailable"; reviewRevision=null;
for (const store of [null,{}]) {
  reviewStore=store;
  const local=render();
  assert.match(text(local),/Private, reviewer-entered information as last loaded/);
  assert.doesNotMatch(text(local),/server review state was not confirmed/);
  assert.equal(fields(local).get("Reviewer-entered document reference"),saved.evidence_ref);
}
for (const lens of ["mixed","timing"]) {
  const out=node("div");
  tenderLensReport(out,card,lens,true);
  assertOmitted(out);
  assert.doesNotMatch(text(out),/Saved review & sign-off|server review state was not confirmed/);
  assert.deepEqual(anchors(out).map(link=>link.href),[SOURCE]);
}
reviewLog=new Map();
const localEmpty=render();
assert.match(text(localEmpty),/No saved review is loaded for this case/);
assertOmitted(localEmpty);
""")

    def test_tender_button_and_beforeprint_keep_ranking_briefs_independent_of_private_reviews(self):
        self.invoke(r"""
const drawRelatedNotices = () => {};
data.tender = fakeModel;
const candidates = {
  version:"tender-model-policy-v1", status:"ready", eligible_count:8, capacity:2,
  by_reference:{[REF]:{mixed:{rank:2,score:.75,queued:true,active:true},
    timing:{rank:4,score:.48,queued:false,active:true},leading_channel:"budget"}}
};
const omission = "Saved review details are not included in this ranking brief.";
const brief = id("printDossier");
function open(lens, expectedLabel) {
  tenderState.lens=lens;
  drawTender(card);
  const inspector=id("tenderInspector");
  assert(!text(inspector).includes(omission), "Print-only explanation escaped onto the case page");
  const buttons=walk(inspector).filter(e=>e.tag==="button" && /^Print \/ Save/.test(e.textContent));
  assert.equal(buttons.length,1);
  assert.equal(buttons[0].textContent,expectedLabel);
  const count=printInvocations;
  buttons[0].onclick();
  assert.equal(printInvocations,count+1);
}
function verifyBoth(check) {
  check();
  brief.replaceChildren(node("p","stale print output"));
  printEvents.get("beforeprint")();
  assert(!text(brief).includes("stale print output"));
  check();
  printEvents.get("afterprint")();
  assert.equal(brief.children.length,0);
}
function source() {
  assert.deepEqual(anchors(brief).map(a=>a.href),[SOURCE]);
  assert(text(brief).includes("Bid reference: "+REF));
}
open("if","Print / Save case brief");
verifyBoth(()=>{source(); assert.equal(fields(brief).get("Reviewer notes"),saved.notes);});
const original=reviewLog;
const forbidden={get(){throw Error("A ranking brief must not consult a saved review");}};
for (const ranked of [true,false]) {
  data.tender_model_comparison=ranked ? candidates : {...candidates,by_reference:{}};
  for (const lens of ["timing","mixed"]) {
    let first=null;
    for (const [state,log] of [["connected",original],["connected",new Map()],["locked",original]]) {
      reviewConnection=state;
      reviewLog=log;
      open(lens,"Print / Save ranking brief");
      reviewLog=forbidden;
      verifyBoth(()=>{
        source(); assertOmitted(brief);
        const output=text(brief);
        assert(output.includes(omission));
        assert(output.includes(tenderLensNames[lens]));
        assert.doesNotMatch(output,/No saved review|review may still exist|not confirmed|sign-off/i);
        if (ranked) assert.equal(fields(brief).get("Frozen rank"),lens==="timing" ? "4 of 8" : "2 of 8");
        else { assert.match(output,/Not computed for this tender/); assert(!fields(brief).has("Frozen rank")); }
        if (first===null) first=output;
        else assert.equal(output,first,"Must not reveal whether a review exists");
      });
    }
  }
}
reviewLog=original; reviewConnection="locked";
open("if","Print / Save case brief");
verifyBoth(()=>{source(); assertOmitted(brief); assert.match(text(brief),/review state was not confirmed/);});
reviewConnection="connected"; publicReviewDemo=true;
for (const lens of ["if","mixed","timing"]) {
  open(lens,"Print / Save case brief");
  verifyBoth(()=>{source(); assertOmitted(brief); assert(!text(brief).includes(omission));});
}
""")

    def test_beforeprint_rechecks_current_review_state_instead_of_keeping_an_old_private_render(self):
        self.invoke(r"""
requestPrint(()=>render());
assert.equal(printInvocations,1);
assert.equal(fields(id("printDossier")).get("Reviewer notes"),saved.notes);
reviewConnection="unavailable";
printEvents.get("beforeprint")();
assertOmitted(id("printDossier"));
assert.match(text(id("printDossier")),/server review state was not confirmed/);
assert.deepEqual(anchors(id("printDossier")).map(link=>link.href),[SOURCE]);
printEvents.get("afterprint")();
assert.equal(id("printDossier").children.length,0);
""")


if __name__ == "__main__":
    unittest.main()
