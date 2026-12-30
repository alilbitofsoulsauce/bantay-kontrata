"""Fail closed on missing DPWH computations without discarding source facts."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

import pandas as pd

from xai_engine import _dpwh_recorded_cost_leads


ROOT = Path(__file__).resolve().parents[1]
NODE = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(process.argv[1], "utf8");
const extract = (from, to) => {
  const start = source.indexOf(from);
  const end = source.indexOf(to, start + from.length);
  assert(start >= 0 && end > start, from);
  return source.slice(start, end);
};
assert(!source.includes("function ensureDpwhModel"), "Never infer forests in the browser");
const orderOptions = source.match(/<select id="dpwhSort">([\s\S]*?)<\/select>/)?.[1];
assert.match(orderOptions || "", /<option value="cost">Largest contract cost \(approved budget if missing\)<\/option>/);
const parts = [
  extract("function exactDpwhProjectLink(", "function evidenceTime("),
  extract("let explicitPrint = null;", "function evidenceSource("),
  extract("function requestPrint(", "/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET"),
  extract("const DPWH_SCORE_UNAVAILABLE", "const recordMaps"),
  extract("function modelForKind", "function featureVectorForRecord"),
  extract("function projectFilter", "const CHOROPLETH_PALETTES"),
  extract("function renderValidation", "__REVIEW_WORKFLOW__"),
].join("\n");
const model = {
  features: ["Cost", "Budget", "Delay", "Duration", "Location"],
  cutoffs: {"Isolation Forest": 0.6, "Extended Isolation Forest": 0.61},
  tree_base: 9.25, path_c: 12,
  metrics: {maximum_shap_error: 1e-14, n_flags: 1, n_extended_flags: 1, n_both: 1}
};
const complete = {
  dpwh_contract_id: "ABC123", title: "Test observation", barangay: "Example",
  infra_year: 2024, start_date: "2024-01-01", target_end_date: "2024-03-01",
  actual_end_date: "2024-03-04", variance_days: 3,
  abc_php: 10000, contract_cost_php: 9980, cost_abc_ratio: 0.998,
  anomaly_score: 0.72, extended_score: 0.63, review: true, extended_review: true,
  tree_shap: [1,2,3,4,5], local_diffi: [1,2,3,4,5], exiffi: [1,2,3,4,5],
  feature_vector: [1,2,3,4,5], tree_path_length: 10
};
const freeze = obj => {
  Object.values(obj).forEach(v => { if (v && typeof v === "object") freeze(v); });
  return Object.freeze(obj);
};
const makeNode = (tag, label = "") => ({
  tag, textContent: label, children: [], hidden: false, dataset: {}, disabled: false,
  checked: false, value: tag === "dpwhSort" ? "xai" : tag === "dpwhChoropleth" ? "flags" : "",
  append(...items) { this.children.push(...items); },
  replaceChildren(...items) { this.textContent = ""; this.children = items; },
  setAttribute() {}, querySelector(){ return this.option || (this.option = makeNode("option")); }
});
const gather = node => [node.textContent, ...node.children.map(gather)].join(" ");
function run(meta, records) {
  const elements = new Map(), printListeners = new Map();
  let prints = 0;
  const id = key => elements.get(key) || (elements.set(key, makeNode(key)), elements.get(key));
  const node = (tag, label) => makeNode(tag, label);
  const addCell = (parent, label) => {
    const td = makeNode("td", label);
    parent.append(td);
    return td;
  };
  const data = freeze({dpwh: meta, projects: records, snapshot_id: "fixture"});
  const before = JSON.stringify(data);
  const dangerous = () => { throw new Error("Unexpected computed-XAI path"); };
  const scope = {
    id,node,addCell,data,projectState:{page:0},projectPageSize:10,polygons:[{name:"Example"}],
    signed: String, money:{format:String}, number:{format:String},
    pct: String, numOr:(v,d)=>v??d, clean:v=>String(v??"").toLowerCase(),
    matchesReviewStatus:()=>true, pageText:()=>"", paintQueueStatuses:()=>{}, drawMap:()=>{},
    reviewKey:(_k,d)=>d.dpwh_contract_id, drawCaseReview:()=>{},
    externalLink:(label,url)=>node("a",label+" "+url),
    drawCaseHeading:(p,_k,_d,title,_s,label)=>p.append(node("h2",title+" "+(label||""))),
    drawCaseActions:(p,_k,_d,onPrint)=>{ p.append(node("button","Print")); scope.print=onPrint; },
    factBlock:rows=>node("dl",rows.map(r=>r.slice(0,2).join(":")).join(" ")),
    drawDualForestCard:dangerous, drawVerificationAndStatutory:dangerous,
    drawWaterfallSection:dangerous, drawFourModeAttribution:dangerous, drawRecourseAndWhatIf:dangerous,
    drawPeerComparators:dangerous,
    print: null,
    window:{addEventListener:(event, callback)=>printListeners.set(event,callback), print:()=>{ prints++; }}
  };
  vm.createContext(scope);
  const result=vm.runInContext("'use strict';\n"+parts+`
    projectState.selected = data.projects[0].dpwh_contract_id;
    renderProjects();
    renderValidation("dpwh");
    ({scored:data.projects.map(dpwhScoreAvailable), explained:data.projects.map(dpwhExplanationAvailable),
      rollups:getBarangayRollups(), has:dpwhHasScores, all:dpwhAllScored});
  `,scope);
  assert.equal(JSON.stringify(data), before, "Snapshot data must not mutate");
  return {result,id,scope, printCalls:()=>prints, printEvent:event=>printListeners.get(event)()};
}
const orphan = run(undefined,[{...complete}]);
assert.equal(orphan.result.has,false);
assert.equal(orphan.result.rollups.get("Example").flagged_count,0);
assert.match(gather(orphan.id("dpwhTable")),/Not scored/);
assert.match(gather(orphan.id("dpwhInspector")),/2024-03-04/);
assert.equal(orphan.id("dpwhFlagCount").textContent,"Not scored");
assert.equal(orphan.id("dpwhSort").value,"recent");
assert(orphan.id("dpwhSort").option.disabled);
assert(orphan.id("dpwhFlagsOnly").disabled);
assert.equal(orphan.id("dpwhChoropleth").value,"count");
assert(orphan.id("dpwhChoropleth").option.disabled);
assert.match(orphan.id("splitNote").textContent,/No computed infrastructure score/);
assert.doesNotMatch(gather(orphan.id("dpwhTable")),/0\.7200/);
orphan.scope.print();
assert.match(gather(orphan.id("printDossier")),/2024-03-04/);
assert.match(gather(orphan.id("printDossier")),/No computed infrastructure score/);

const partial = run(model,[{...complete, anomaly_score: undefined},
  {...complete, dpwh_contract_id: "ABC124", tree_shap: undefined}]);
assert.deepEqual(Array.from(partial.result.scored),[false,true]);
assert.deepEqual(Array.from(partial.result.explained),[false,false]);
assert.equal(partial.result.rollups.get("Example").flagged_count,1);
assert.match(gather(partial.id("dpwhTable")),/0\.7200/);
assert.match(gather(partial.id("dpwhTable")),/Not scored/);
assert.match(gather(partial.id("dpwhScoreStatus")),/Some projects/);
assert.match(partial.id("splitNote").textContent,/incomplete/);
assert(!partial.id("dpwhFlagsOnly").disabled);

const scope = vm.createContext({data:freeze({dpwh:model,projects:[complete]}),window:{addEventListener(){}}});
const valid = vm.runInContext(parts + "\n[dpwhAllScored, dpwhExplanationAvailable(data.projects[0]), data.projects[0].anomaly_score]",scope);
assert.deepEqual(Array.from(valid),[true,true,0.72]);

const inputOrder = [
  {...complete, dpwh_contract_id:"SYNTH-UNKNOWN", contract_cost_php:null, abc_php:null},
  {...complete, dpwh_contract_id:"SYNTH-COST", contract_cost_php:90, abc_php:900},
  {...complete, dpwh_contract_id:"SYNTH-ZERO", contract_cost_php:0, abc_php:400},
  {...complete, dpwh_contract_id:"SYNTH-BUDGET", contract_cost_php:null, abc_php:250},
];
const costOrder = run(undefined,inputOrder);
costOrder.id("dpwhSort").value="cost";
const ids = vm.runInContext(
  "[projectFilter().map(d=>d.dpwh_contract_id), data.projects.map(d=>d.dpwh_contract_id)]", costOrder.scope
);
assert.deepEqual(Array.from(ids[0]),["SYNTH-BUDGET","SYNTH-COST","SYNTH-UNKNOWN","SYNTH-ZERO"]);
assert.deepEqual(Array.from(ids[1]),inputOrder.map(d=>d.dpwh_contract_id));
"""


COST_CHECK = r"""
const stored = {
  code:"dpwh_recorded_cost_above_abc", status:"signal",
  detail:"Recorded contract cost PHP 12,000.00 and ABC PHP 10,000.00. Recorded difference PHP 2,000.00.",
  document_to_check:"Reconcile signed FY-SYN-7 budget and variation order VO-SYN-3 for this scope.",
};
const sourceLead = {
  dpwh_contract_id:"SYNTHCOST7",title:"Source-only cost review",infra_year:2026,
  contract_cost_php:12000,abc_php:10000,
  source_url:"https://transparency.dpwh.gov.ph/projects/SYNTHCOST7",
  statutory_flags:[stored],
};
const metadata={recorded_cost_check_available:true};
const modern=run(metadata,[sourceLead]);
assert.equal(modern.result.has,false);
assert.deepEqual(Array.from(modern.result.explained),[false]);
const checkCopy = value => {
  assert.equal(value.split(stored.detail).length-1,1);
  assert.equal(value.split(stored.document_to_check).length-1,1);
  assert.match(value,/Recorded cost check/);
  assert.match(value,/Document to inspect:/);
  assert.doesNotMatch(value,/Isolation Forest score|Extended Isolation Forest score|XAI explanations/);
};
checkCopy(gather(modern.id("dpwhInspector")));
modern.scope.requestPrint(modern.scope.print);
assert.equal(modern.printCalls(),1);
modern.id("printDossier").replaceChildren(makeNode("p","stale previous print"));
modern.printEvent("beforeprint");
const brief=gather(modern.id("printDossier"));
checkCopy(brief);
assert.match(brief,/DPWH source brief/);
assert.match(brief,/No computed infrastructure score/);
assert(brief.includes("Open recorded DPWH project SYNTHCOST7 "+sourceLead.source_url));
assert.doesNotMatch(brief,/stale previous print/);
modern.printEvent("afterprint");
assert.equal(gather(modern.id("printDossier")),"");

for(const [meta, flags] of [
  [undefined,[stored]],
  [{recorded_cost_check_available:false},[stored]],
  [metadata,undefined],
  [metadata,[{...stored,status:"not_assessable"}]],
  [metadata,[{...stored,code:"tight_abc_margin"}]],
]){
  const absent=run(meta,[{...sourceLead,statutory_flags:flags}]);
  assert.doesNotMatch(gather(absent.id("dpwhInspector")),/Recorded cost check|VO-SYN-3/);
  absent.scope.requestPrint(absent.scope.print);
  absent.printEvent("beforeprint");
  assert.doesNotMatch(gather(absent.id("printDossier")),/Recorded cost check|VO-SYN-3/);
}
"""


FLOOD_LINK_COPY = r"""
for(const missing of [{}, {flood_map_project_id:null}, {flood_map_project_id:""}]){
  const f=run(undefined,[{...complete,...missing}]);
  const output=gather(f.id("dpwhInspector"));
  assert.doesNotMatch(output,/Standard DPWH/i,
    "An absent flood-map join does not classify the project");
  assert.match(output,/flood-map link unavailable in this snapshot/i);
  f.scope.print();
  assert.match(gather(f.id("printDossier")),/flood-map link unavailable in this snapshot/i);
}
for(const [component, expected] of [
  [{}, /component unavailable in this snapshot/i],
  [{flood_map_component_id:null}, /component unavailable in this snapshot/i],
  [{flood_map_component_id:""}, /component unavailable in this snapshot/i],
  [{flood_map_component_id:"   "}, /component unavailable in this snapshot/i],
  [{flood_map_component_id:"CMP-SYNTH"}, /Component CMP-SYNTH/],
  [{flood_map_component_id:0}, /Component 0\b/],
]){
  const f=run(undefined,[{...complete,flood_map_project_id:"FLOOD-SYNTH",...component}]);
  f.scope.print();
  for(const surface of ["mapDetail","dpwhInspector","printDossier"]){
    const output=gather(f.id(surface));
    assert.match(output,/FLOOD-SYNTH/);
    assert.doesNotMatch(output,/\b(?:null|undefined|Standard DPWH)\b/i);
  }
  assert.match(gather(f.id("mapDetail")),expected);
}
"""

SCHEDULE_COPY = r"""
const f=run(undefined,[{...complete}]);
f.scope.print();
for(const surface of ["dpwhInspector","printDossier"]){
  const output=gather(f.id(surface));
  assert.match(output,/Recorded schedule dates:.*2024-03-01.*2024-03-04/);
  assert.match(output,/Schedule variance:3 calendar days .*recorded actual minus recorded target/i);
  assert.match(output,/check the latest approved completion date/i);
  assert.doesNotMatch(output,/contractually late|breach/i);
  assert.match(output,/Recorded contract cost & ratio:9980/);
}
const missing=run(undefined,[{...complete,variance_days:null,actual_end_date:null}]);
assert.match(gather(missing.id("dpwhInspector")),/Schedule variance:Unavailable/);
"""

COST_THRESHOLD_COPY = r"""
const toggle = source.match(/<label[^>]*><input\b[^>]*id="dpwhCostAboveAbc"[^>]*>([\s\S]*?)<\/label>/)?.[1];
assert.match(toggle || "",/100\.05%/);
assert.match(toggle || "",/over|above|exceeds|more than|&gt;|>/i,"The screening threshold is strict");
assert.match(source,/Screening cutoff, not a legal limit/i);
const fixture=JSON.parse(process.argv[2]);
const f=run({recorded_cost_check_available:true},fixture);
assert.equal(f.id("dpwhCostAboveAbc").disabled,false);
f.id("dpwhCostAboveAbc").checked=true;
assert.deepEqual(Array.from(vm.runInContext("projectFilter()",f.scope),d=>d.dpwh_contract_id),["SYNTHABOVE"]);
vm.runInContext("renderProjects()",f.scope);
let output=gather(f.id("dpwhTable"));
assert.match(output,/SYNTHABOVE/);
assert.doesNotMatch(output,/SYNTHEQUAL|SYNTHBELOW|SYNTHMISSING/);
f.id("dpwhSearch").value="SYNTHMISSING";
vm.runInContext("renderProjects()",f.scope);
output=gather(f.id("dpwhTable"));
assert.match(output,/more than 100\.05% of recorded ABC/i);
assert.match(output,/missing amounts are not assessed/i);
assert.doesNotMatch(output,/no over-budget|compliant/i);
"""


@unittest.skipUnless(shutil.which("node"), "Node is required for the browser logic regression")
class DpwhAvailabilityTests(unittest.TestCase):
    def test_model_and_source_only_paths_use_shipped_template(self):
        result = subprocess.run(
            ["node", "-e", NODE, str(ROOT / "dashboard_template.html")],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_persisted_cost_lead_survives_source_only_inspector_and_beforeprint(self):
        result = subprocess.run(
            ["node", "-e", NODE + COST_CHECK, str(ROOT / "dashboard_template.html")],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_flood_link_copy_does_not_classify_missing_matches_or_print_empty_components(self):
        result = subprocess.run(
            ["node", "-e", NODE + FLOOD_LINK_COPY, str(ROOT / "dashboard_template.html")],
            capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_schedule_copy_distinguishes_recorded_target_from_contractual_lateness(self):
        result = subprocess.run(
            ["node", "-e", NODE + SCHEDULE_COPY, str(ROOT / "dashboard_template.html")],
            capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_cost_filter_matches_strict_source_threshold_on_both_sides_and_at_equality(self):
        rows = [
            {"dpwh_contract_id": key, "title": key, "infra_year": 2026,
             "contract_cost_php": cost, "abc_php": 10_000}
            for key, cost in [
                ("SYNTHBELOW", 10_004.99), ("SYNTHEQUAL", 10_005.00),
                ("SYNTHABOVE", 10_005.01), ("SYNTHMISSING", None),
            ]
        ]
        leads = _dpwh_recorded_cost_leads(pd.DataFrame(rows))
        self.assertEqual(set(leads), {"SYNTHABOVE"})
        for row in rows:
            lead = leads.get(row["dpwh_contract_id"])
            row["statutory_flags"] = [lead] if lead else []
        result = subprocess.run(
            ["node", "-e", NODE + COST_THRESHOLD_COPY,
             str(ROOT / "dashboard_template.html"), json.dumps(rows)],
            capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
