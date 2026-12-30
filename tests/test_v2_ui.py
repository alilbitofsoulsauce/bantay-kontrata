"""Focused tests for the evidence-first dashboard JavaScript.

Run with Python's standard library; Node runs the actual JS functions with a
minimal DOM double (no browser installation or server database required).
"""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "dashboard_template.html"
NODE = shutil.which("node")


class EvidenceTemplateTests(unittest.TestCase):
    def test_evidence_is_default_but_analyst_tools_remain_available(self):
        html = TEMPLATE.read_text(encoding="utf-8")
        self.assertIn('id="evidence-tab" aria-controls="evidence" aria-selected="true"', html)
        self.assertIn('id="evidence" role="tabpanel" aria-labelledby="evidence-tab">', html)
        self.assertIn('id="awards" role="tabpanel" aria-labelledby="awards-tab" hidden', html)
        self.assertIn('id="xailab-tab"', html)
        self.assertIn('id="surfaceRecordChoice"', html)

    def test_templates_never_use_the_old_silent_scoring_fallbacks(self):
        html = TEMPLATE.read_text(encoding="utf-8")
        for removed in ("offlineScreenTender", "offlineScreenAward",
                        "estimateClientWhatIfScore", "buildEmpiricalSurface",
                        "cutoff * 0.96", "const activePresets = serverPresets"):
            self.assertNotIn(removed, html)


@unittest.skipUnless(NODE, "Node is required for dashboard behavior tests.")
class EvidenceJavascriptTests(unittest.TestCase):
    def read(self):
        return TEMPLATE.read_text(encoding="utf-8")

    def run_js(self, harness):
        result = subprocess.run(
            [NODE], input=harness, capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_only_computed_counterfactuals_can_be_marked_valid(self):
        html = self.read()
        begin = html.index("function getCounterfactual(")
        end = html.index("function getNearestPeers(", begin)
        self.run_js(html[begin:end] + """
const assert = require("node:assert/strict");
const model = {cutoffs: {"Isolation Forest": .6}};
for (const record of [{review:true}, {extended_review:true}]) {
  const out = getCounterfactual("dpwh", record, model);
  assert.equal(out.valid, false);
  assert.equal(out.recourse_score, null);
}
assert.equal(getCounterfactual("award", {review:true, sensitivity:{
  valid:true, recourse_score:.66, changes:[{feature:"Budget"}]
}}, model).valid, false);
assert.equal(getCounterfactual("award", {review:true, sensitivity:{
  valid:true, recourse_score:.55, changes:[{feature:"Budget"}]
}}, model).valid, true);
assert.equal(getCounterfactual("award", {review:false, extended_review:true, sensitivity:{
  valid:true, recourse_score:.55, changes:[]
}}, model).alreadyInlier, true);
""")

    def test_waterfall_requires_a_real_baseline_and_reconciled_output(self):
        html = self.read()
        start = html.index("function computeWaterfallSteps(")
        end = html.index("function drawDualForestCard(", start)
        self.run_js(html[start:end] + """
const assert = require("node:assert/strict");
const DEFAULT_PATH_C = 10, numOr = (v,d) => Number.isFinite(v) ? v : d;
const clamp = (v,lo,hi) => Math.min(Math.max(lo,v),hi);
const getXaiMethod = d => ({values:d.tree_shap});
const model = {tree_base:11, path_c:10, features:["Budget","Mode"], cutoffs:{"Isolation Forest":.6}};
const row = {tree_shap:[-2,1],tree_path_length:10,anomaly_score:.5};
const wf = computeWaterfallSteps(row,model,[]);
assert.equal(wf.finalScore,.5);
assert.equal(wf.steps.at(-1).endScore,.5);
for (const overrides of [{tree_base:null},{path_c:0},{path_c:undefined}]) {
  assert.equal(computeWaterfallSteps(row,{...model,...overrides},[]),null);
}
for (const overrides of [{tree_path_length:12},{anomaly_score:.9},{anomaly_score:null}]) {
  assert.equal(computeWaterfallSteps({...row,...overrides},model,[]),null);
}
""")

    def test_surface_flags_follow_the_selected_forest(self):
        html = self.read()
        start = html.index("  plottedSurfacePoints = rows.map(")
        end = html.index("  choice.replaceChildren(", start)
        self.run_js("""
const assert = require("node:assert/strict");
const rows = [{review:false,extended_review:true},{review:true,extended_review:false}];
const kind="award", keyField="record_id", fx=0, fy=1;
const featureVectorForRecord=()=>[1,2], toCanvasX=v=>v, toCanvasY=v=>v;
let plottedSurfacePoints;
for (const [view,expected] of [["if",[false,true]],["eif",[true,false]],["diff",[true,true]]]) {
  const labState={view};
""" + html[start:end] + """
  assert.deepEqual(plottedSurfacePoints.map(p=>p.flagged),expected);
}
""")

    def test_reviewer_dispositions_are_browser_only_and_validated(self):
        html = self.read()
        start = html.index("const evidenceDispositions =")
        end = html.index("const worksheetMode =", start)
        self.run_js(html[start:end] + """
const assert = require("node:assert/strict");
const refs = worksheetReferences({
  timeline:[{label:"Invitation deadline"}], lot_budgets:[{label:"Lot one"}]
});
const caseKey = worksheetKey("edition-one", "tagum-11424537");
const nextKey = worksheetKey("edition-two", "tagum-11424537");
assert.notEqual(caseKey, nextKey);
assert.equal(worksheetKey("", "tagum-11424537"), null);
const explained = {disposition:"explained", question:"  Verified the invitation.  ", selected:["event:0","event:0","unknown"]};
assert.equal(normalizeEvidenceDecision(explained, []), null);
assert.equal(normalizeEvidenceDecision({...explained, question:"  "}, refs), null);
const verified = normalizeEvidenceDecision(explained, refs);
assert.deepEqual(verified, {disposition:"explained", question:"Verified the invitation.", selected:["event:0"]});
const pending = normalizeEvidenceDecision({disposition:"needs_documents",question:"Need the bulletin",selected:[]}, []);
assert.equal(pending.disposition, "needs_documents");

const data = new Map();
const storage = {
  getItem(key) { return data.get(key) ?? null; },
  setItem(key, value) { data.set(key, value); },
  removeItem(key) { data.delete(key); }
};
const first = buildEvidenceWorksheetStore(true, () => storage);
assert.equal(first.save(caseKey, verified), "browser");
const afterReload = buildEvidenceWorksheetStore(true, () => storage);
assert.deepEqual(afterReload.read(caseKey, refs), {decision:verified, mode:"browser"});
assert.equal(afterReload.read(nextKey, refs).decision, null);
assert.equal(afterReload.clear(caseKey), "browser");
assert.equal(first.read(caseKey, refs).decision, null);

let attempted = false;
const demo = buildEvidenceWorksheetStore(false, () => { attempted = true; return storage; });
assert.equal(demo.save(caseKey, pending), "tab");
assert.deepEqual(demo.read(caseKey, refs), {decision:pending, mode:"tab"});
assert.equal(buildEvidenceWorksheetStore(false, () => storage).read(caseKey, refs).decision, null);
assert.equal(demo.clear(caseKey), "tab");
assert.equal(demo.read(caseKey, refs).decision, null);
assert.equal(attempted, false);

const blocked = buildEvidenceWorksheetStore(true, () => { throw new Error("blocked"); });
assert.equal(blocked.save(caseKey, pending), "tab");
assert.deepEqual(blocked.read(caseKey, refs), {decision:pending, mode:"tab"});
const quota = buildEvidenceWorksheetStore(true, () => ({...storage,
  setItem() { throw new Error("quota"); }, removeItem() { throw new Error("blocked"); }
}));
assert.equal(quota.save(caseKey, verified), "tab");
assert.deepEqual(quota.read(caseKey, refs), {decision:verified, mode:"tab"});
assert.equal(quota.clear(caseKey), "not_removed");
assert.equal(quota.read(caseKey, refs).decision, null);
""")

    def test_unconfirmed_clear_hides_only_the_worksheet_and_can_be_retried(self):
        html = self.read()
        start = html.index("const evidenceDispositions =")
        end = html.index("const worksheetMode =", start)
        self.run_js(html[start:end] + """
const assert = require("node:assert/strict");
const key = worksheetKey("edition-1", "packet-a");
const siblings = [worksheetKey("edition-2", "packet-a"), worksheetKey("edition-1", "packet-b")];
const note = {disposition:"needs_documents", question:"Synthetic note", selected:[]};
for (const failure of ["getter-throws", "getter-null", "remove-throws"]) {
  let fault = null;
  const data = new Map(), removals = [];
  const storage = {
    getItem: k => data.get(k) ?? null,
    setItem: (k, v) => data.set(k, v),
    removeItem(k) {
      removals.push(k);
      if (fault === "remove-throws") throw Error("synthetic denial");
      data.delete(k);
    }
  };
  const fresh = () => buildEvidenceWorksheetStore(true, () => {
    if (fault === "getter-throws") throw Error("synthetic denial");
    return fault === "getter-null" ? null : storage;
  });
  const store = fresh();
  for (const k of [key, ...siblings]) assert.equal(store.save(k, note), "browser");
  fault = failure;
  assert.equal(store.clear(key), "not_removed", failure);
  assert.deepEqual(store.read(key, []), {decision:null, mode:"not_removed"});
  fault = null;
  // Regaining access is not permission to silently delete a persisted copy.
  assert.deepEqual(store.read(key, []), {decision:null, mode:"not_removed"});
  assert.deepEqual(fresh().read(key, []), {decision:note, mode:"browser"});
  assert.deepEqual(removals, failure === "remove-throws" ? [key] : []);
  assert.equal(store.clear(key), "browser");
  assert.deepEqual(store.read(key, []), {decision:null, mode:"browser"});
  assert.deepEqual(fresh().read(key, []), {decision:null, mode:"browser"});
  for (const sibling of siblings) assert.deepEqual(fresh().read(sibling, []), {decision:note, mode:"browser"});
  assert.deepEqual(removals, failure === "remove-throws" ? [key, key] : [key]);
}
""")

    def test_demo_file_and_unbound_worksheets_do_not_consult_browser_storage(self):
        html = self.read()
        start = html.index("const evidenceDispositions =")
        end = html.index("function drawEvidenceWorksheet(", start)
        self.run_js("""
const assert = require("node:assert/strict");
function fixture(mode, protocol) {
  let reads = 0;
  const document = {documentElement:{dataset:{reviewMode:mode}}};
  const window = {location:{protocol}, get localStorage() {
    reads++; throw Error("unexpected storage lookup");
  }};
""" + html[start:end] + """
  return {worksheetStore, fallbackWorksheetStore, reads: () => reads};
}
const note = {disposition:"needs_documents", question:"Synthetic note", selected:[]};
for (const [mode, protocol, name] of [
  ["demo", "https:", "worksheetStore"], ["local", "file:", "worksheetStore"],
  ["local", "https:", "fallbackWorksheetStore"]
]) {
  const context = fixture(mode, protocol), store = context[name];
  assert.equal(store.save("tab:packet", note), "tab");
  assert.equal(store.clear("tab:packet"), "tab");
  assert.deepEqual(store.read("tab:packet", []), {decision:null, mode:"tab"});
  assert.equal(context.reads(), 0);
}
""")

    def test_live_triage_rejects_missing_scores_and_handles_offline_and_422(self):
        html = self.read()
        normalizer = html[html.index("const FICTIONAL_NOTICE ="):html.index("function renderTriageDiagnostic(")]
        submit = html[html.index("  async function submitTriage("):html.index("  function failValidation(")]
        triage = html.index("async function initLiveTriageIfNeeded(")
        badge_painter = html[html.index("function paintTriageAvailability("):triage]
        state_start = html.index("  let requestId =", triage)
        request_state = html[state_start:html.index("  const burstInput =", state_start)]
        self.run_js(normalizer + badge_painter + request_state + submit + """
const assert = require("node:assert/strict");
let calls = 0, rendered = 0, messages = [];
let serverReviewMode = false, serverHealth = null;
const feedback = {}, badge = {}, triageState = {}, data = {snapshot_id:"synthetic"};
const id = name => name === "triageModeBadge" ? badge : null;
const document = {documentElement:{dataset:{reviewMode:"local"}}};
drawTriageUnavailable = (...args) => messages.push(args);
const renderTriageDiagnostic = () => { rendered++; };
const payload = {published_date:"2026-02-10", approved_budget_php: 900, fictional:true};
const saved = JSON.stringify(payload);
const ready = {
  scoring_status:"scored", anomaly_score:.55, extended_score:.57, cutoff:.61, extended_cutoff:.63,
  tree_base:5, tree_path_length:4, tree_shap:[0,0,0,0,0], local_diffi:[0,0,0,0,0], exiffi:[0,0,0,0,0]
};
assert.equal(normalizeLiveScoreResponse("tender", {...ready, anomaly_score:null}, payload), null);
assert.equal(normalizeLiveScoreResponse("tender", {...ready, scoring_status:"insufficient_history"}, payload), null);
assert.equal(normalizeLiveScoreResponse("tender", ready, payload).fictional, true);
async function verify() {
  global.fetch = async () => { calls++; throw new Error("not online"); };
  await submitTriage("tender", payload);
  assert.equal(calls, 0);
  assert.equal(rendered, 0);
  assert.deepEqual(messages.at(-1), ["Scoring unavailable","Open a local workbench with scoring enabled.",true]);
  serverReviewMode = true;
  global.fetch = async (_url, req) => {
    assert.equal(req.body, saved);
    assert.equal(req.headers["X-Bantay-Snapshot"], data.snapshot_id);
    return {ok:false, status:422, json:async()=>({error:"Bad window"})};
  };
  await submitTriage("tender", payload);
  assert.deepEqual(messages.at(-1), ["Check your inputs","Bad window",true]);
  assert.equal(feedback.textContent, "Bad window");
  assert.equal(rendered, 0);
  global.fetch = async () => ({ok:false, status:409, json:async()=>({error:"Snapshot mismatch"})});
  await submitTriage("tender", payload);
  assert.match(feedback.textContent,/reopen|reload/i);
  assert.equal(rendered, 0);
  global.fetch = async () => { throw new Error("connection refused"); };
  await submitTriage("tender", payload);
  assert.equal(messages.at(-1)[0], "Scoring unavailable");
  assert.equal(rendered, 0);
  global.fetch = async () => ({ok:true, json:async()=>({scoring_status:"insufficient_history", reason:"Insufficient peers"})});
  await submitTriage("tender", payload);
  assert.deepEqual(messages.at(-1), ["Not assessable","Insufficient peers",true]);
  assert.equal(rendered, 0);
  global.fetch = async () => ({ok:true, json:async()=>ready});
  await submitTriage("tender", payload);
  assert.equal(rendered, 1);
  assert.equal(JSON.stringify(payload), saved);
}
verify().catch(error => { console.error(error); process.exitCode = 1; });
""")

    def test_fictional_presets_use_no_registry_names(self):
        html = self.read()
        start = html.index("const BUILTIN_TRIAGE_PRESETS")
        end = html.index("function buildClientVendorDirectory", start)
        self.run_js("""
const assert = require("node:assert/strict");
const data = {award:{records:[{record_id:"a", awardee_name:"REAL REGISTRY VENDOR", review:true, category:"Category"}]}};
""" + html[start:end] + """
const names = BUILTIN_TRIAGE_PRESETS.filter(p => p.kind === "award").map(p => p.values.awardee_name);
assert.equal(new Set(names).size, names.length);
assert.equal(names.length, 2);
assert.ok(names.every(n => n.startsWith("Fictional Training Supplier ") && n !== data.award.records[0].awardee_name));
""")

    def test_printed_evidence_preserves_deadline_roles_and_abstains(self):
        html = self.read()
        start = html.index("function evidenceSource(")
        end = html.index("function initializeEvidenceWorkspace(", start)
        packets = json.loads((ROOT / "data" / "official" / "evidence_cases.json").read_text(encoding="utf-8"))
        source = """
const assert = require("node:assert/strict");
const FICTIONAL_NOTICE = "FICTIONAL TRAINING SCENARIO";
const data = {snapshot_id:"abcdef123456"};
const money = Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP"});
const window = {addEventListener:()=>{},location:{protocol:"file:"}};
const document = {documentElement:{dataset:{}}};
function node(type, label="") {
  return {type,label,children:[], append(...children){this.children.push(...children);},
    replaceChildren(...children){this.children=children;}};
}
function externalLink(label, url) { const link = node("a", label); link.href = url; return link; }
function flatten(value) {
  return typeof value === "string" ? value : [value.label, ...value.children.map(flatten)].join(" ");
}
"""
        self.run_js(source + html[start:end] + "\nconst fixtures = " + json.dumps(packets) + ";\n" + """
const report = node("div");
const packets = Array.isArray(fixtures) ? fixtures : fixtures.cases;
const real = packets.find(x => x.id === "tagum-11424537");
const fake = packets.find(x => x.source_type === "synthetic_example");
drawEvidenceReport(report, real, true);
const full = flatten(report);
assert.match(full, /Scoring mode: evidence only. No model score was computed/i);
assert.ok(real.timeline.length >= 3);
assert.equal(real.lot_budgets.length, 2);
for (const e of [...real.timeline, ...real.lot_budgets]) assert.ok(full.includes(e.label));
assert.ok(full.includes(real.source_url));
assert.ok(!full.includes("Isolation Forest score"));
assert.ok(!full.includes("My review disposition"));
drawEvidenceReport(report, fake, true);
const abstention = flatten(report);
assert.match(abstention, /FICTIONAL TRAINING SCENARIO/);
assert.match(abstention, /Unresolved/);
assert.match(abstention, /No model score was computed/);
assert.equal(evidenceSource("javascript:alert(1)"), null);
""")


if __name__ == "__main__":
    unittest.main()
