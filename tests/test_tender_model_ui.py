"""Executable checks on the real Tender queue's model controls, list, case and print paths."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "dashboard_template.html"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = {}
        self.lenses = []
        self.in_lens = False

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if "id" in attr:
            self.ids[attr["id"]] = attr
        if tag == "select":
            self.in_lens = attr.get("id") == "tenderLens"
        if self.in_lens and tag == "option":
            self.lenses.append(attr.get("value"))

    def handle_endtag(self, tag):
        if tag == "select":
            self.in_lens = False


class TenderLensUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = TEMPLATE.read_text(encoding="utf-8")

    def test_keyboard_reachable_selector_and_independent_filters(self):
        doc = Controls()
        doc.feed(self.source)
        self.assertEqual(doc.lenses, ["if", "mixed", "timing"])
        self.assertEqual(doc.ids["tenderLens"]["aria-describedby"], "tenderLensNote")
        self.assertEqual(doc.ids["tenderLensNote"]["aria-live"], "polite")
        self.assertIn("checked", doc.ids["tenderFlagsOnly"])
        self.assertNotIn("checked", doc.ids["tenderBudgetOnly"])
        self.assertIn("hidden", doc.ids["tenderBudgetFilter"])
        self.assertIn('id("tenderLens").addEventListener("change", () => setTenderLens(id("tenderLens").value));', self.source)

    @unittest.skipUnless(NODE, "Node is required for dashboard behavior tests")
    def test_real_selector_filter_case_and_print(self):
        html = self.source
        def block(start, end):
            return html[html.index(start):html.index(end, html.index(start))]

        js = """
const assert = require("node:assert/strict");
const tenderState = {page:2,lens:"if"};
const controls = new Map();
function node(tag, label="", cls="") {
  return {tag, label, cls, children:[], dataset:{}, options:[], value:"",
    append(...children){ this.children.push(...children); },
    replaceChildren(...children){ this.children=children; }};
}
function id(key) { if (!controls.has(key)) controls.set(key,node("div")); return controls.get(key); }
const number = Intl.NumberFormat("en-PH"), money = Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP"});
const clean = v => String(v||"").toLowerCase();
const factBlock = x => node("dl",x.flat().join(" | "));
const evidenceSource = u => u;
const externalLink = (label,href) => ({...node("a",label),href});
const getStatutoryFlags = () => [], modelForKind = () => ({});
const matchesReviewStatus = () => true;
const matchesXaiFocus = () => true;
const renderReview = k => {assert.equal(k,"tender");};
const flat = n => [n.label,...n.children.map(flat)].join(" ");
let onPrint;
const drawCaseHeading = (container,kind,d,title,sub,badge) => container.append(node("h2",badge));
const drawCaseActions = (container,kind,d,cb) => { onPrint=cb; };
const drawCaseReview = () => {}, drawRelatedNotices = () => {};
id("tenderLens").options = ["if","mixed","timing"].map(value=>({value}));
id("tenderXaiFilter").options = ["","both_forests","statutory","feat:0"].map(value=>({value}));
id("tenderFlagsOnly").checked = true;
const make = (id,mode,flag=false) => ({bid_reference:id,mode_group:mode,notice_title:"Case "+id,review:flag,
  notice_window_days:3,window_peer_median_days:8,approved_budget_php:500,budget_peer_median_php:200,
  closing_date:"2025-02-04",published_date:"2025-02-01",
  official_notice_link:"https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid="+id});
const rows=[make("100","One",true),make("101","Two"),make("102","One"),make("103","One")];
const publicReviewDemo = false;
const data = {snapshot_id:"fixture-123", tender:{records:rows}};
const entry = (rank,score,queued) => ({rank,score,queued,active:score>0});
const w = (mix,tim,more={}) => ({mixed:mix,timing:tim,leading_channel:"budget",budget_percentile:93,
  timing_percentile:72,budget_contribution:.85,timing_contribution:.05,outside_training_support:false,...more});
const period = {count:3,start:"2025-01-01",end:"2025-02-01"};
const bundle = {version:"tender-model-policy-v1",status:"ready",capacity:1,eligible_count:3,
  periods:{training:period,calibration:period,evaluation:period}, by_reference:{
    100:w(entry(3,.4,false),entry(2,.5,false)),101:w(entry(1,.9,true),entry(3,0,false)),
    102:w(entry(2,.7,false),entry(1,.95,true),{outside_training_support:true})}};
""" + block("function tenderSourceReference(", "function evidenceTime(") + block(
    "const tenderLensNames =", "function pageText(") + block("function drawTender(d)", "/* ---------- TAB 3:") + """
const ids = () => tenderFilter().map(x=>x.bid_reference);
updateTenderLensControls();
assert.ok(id("tenderLens").options[1].disabled);
assert.match(id("tenderLensNote").textContent,/not computed/i);
setTenderLens("mixed"); assert.equal(tenderState.lens,"if"); assert.deepEqual(ids(),["100"]);
data.tender_model_comparison = bundle; updateTenderLensControls();
id("tenderXaiFilter").value = "both_forests";
setTenderLens("mixed"); assert.equal(tenderState.page,0);
assert.equal(id("tenderXaiFilter").value,"");
assert.equal(id("tenderFlagsOnly").checked,true); assert.ok(id("tenderForestFilter").hidden);
assert.deepEqual(ids(),["101","102","100","103"]);
assert.match(id("tenderLensNote").textContent,/up to 1 per lens/);
id("tenderSearch").value="100"; assert.deepEqual(ids(),["100"]); assert.equal(tenderLensRow(tenderFilter()[0]).entry.rank,3);
id("tenderSearch").value=""; id("tenderMode").value="One"; assert.deepEqual(ids(),["102","100","103"]);
id("tenderBudgetOnly").checked=true; assert.deepEqual(ids(),[]);
id("tenderMode").value=""; assert.deepEqual(ids(),["101"]);
drawTender(rows[1]); onPrint();
let printed=flat(id("printDossier"));
assert.match(printed,/Tender review brief · PeerTail: budget \\+ posting interval/);
assert.match(printed,/Contributions \\(budget \\+ timing\\)/);
assert.match(printed,/Snapshot fixture-123/); assert.match(printed,/Policy tender-model-policy-v1/);
assert.match(printed,/Frozen rank \\| 1 of 3/); assert.ok(printed.includes(rows[1].official_notice_link));
assert.doesNotMatch(printed,/TreeSHAP|Isolation Forest score/);
id("tenderXaiFilter").value="statutory"; setTenderLens("timing");
assert.equal(id("tenderXaiFilter").value,"statutory"); assert.deepEqual(ids(),["102"]);
drawTender(rows[2]); onPrint(); printed=flat(id("printDossier"));
assert.match(printed,/Observed portal interval only/); assert.match(printed,/training range/i);
assert.ok(printed.includes(rows[2].official_notice_link));
assert.doesNotMatch(printed,/Contributions \\(budget/);
drawTender(rows[3]); onPrint(); assert.match(flat(id("printDossier")),/Not computed for this tender/);
assert.equal(tenderLensRow(rows[3]),null);
id("tenderXaiFilter").value=""; setTenderLens("if");
assert.deepEqual(ids(),["100"]); assert.equal(id("tenderXaiFilter").value,"both_forests");
assert.equal(id("tenderForestFilter").hidden,false); assert.equal(id("tenderBudgetFilter").hidden,true);
assert.deepEqual(rows.map(r=>r.bid_reference),["100","101","102","103"]);
const classLabel = "Prior tenders in this classification";
data.tender.feature_keys = ["prior_class_share"];
data.tender.features = [classLabel];
rows.forEach((r,i)=> {r.rank = i+1; r.top_tree_shap = classLabel;});
updateTenderLensControls();
assert.match(id("tenderLensNote").textContent,/classification frequency.*1 of the first 1 /i);
rows[0].top_tree_shap=null;
updateTenderLensControls();
assert.doesNotMatch(id("tenderLensNote").textContent,/classification frequency/i);
// The selected and omitted members of the same cutoff tie need the same warning.
bundle.by_reference["100"].mixed = entry(3,.9,false);
bundle.by_reference["102"].mixed = entry(2,.9,false);
setTenderLens("mixed");
assert.match(id("tenderLensNote").textContent,/3 tenders tied.*1 place/i);
for(const row of [rows[0], rows[1]]) {
  drawTender(row); onPrint();
  for(const target of ["tenderInspector","printDossier"]){
    assert.match(flat(id(target)),/3 tenders tied.*1 place/i);
    assert.match(flat(id(target)),/tie-break/i);
  }
}
bundle.by_reference["100"].mixed = entry(3,.89999999,false);
drawTender(rows[0]); onPrint();
assert.doesNotMatch(flat(id("printDossier")),/tenders tied/i);
updateTenderLensControls();
assert.match(id("tenderLensNote").textContent,/2 tenders tied.*1 place/i);
bundle.by_reference["102"].mixed = entry(2,.89,false);
updateTenderLensControls();
assert.doesNotMatch(id("tenderLensNote").textContent,/tenders tied/i);
data.tender_model_comparison={...bundle,version:"future-schema"};
setTenderLens("timing"); assert.equal(tenderState.lens,"if"); assert.match(id("tenderLensNote").textContent,/not computed/i);
"""
        result = subprocess.run([NODE], input=js, encoding="utf-8", capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
