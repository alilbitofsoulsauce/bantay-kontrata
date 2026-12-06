"""Fail closed on missing DPWH computations without discarding source facts."""
import shutil
import subprocess
import unittest
from pathlib import Path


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
const parts = [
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
  const elements = new Map();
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
    print: null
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
  return {result,id,scope};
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

const scope = vm.createContext({data:freeze({dpwh:model,projects:[complete]})});
const valid = vm.runInContext(parts + "\n[dpwhAllScored, dpwhExplanationAvailable(data.projects[0]), data.projects[0].anomaly_score]",scope);
assert.deepEqual(Array.from(valid),[true,true,0.72]);
"""


@unittest.skipUnless(shutil.which("node"), "Node is required for the browser logic regression")
class DpwhAvailabilityTests(unittest.TestCase):
    def test_model_and_source_only_paths_use_shipped_template(self):
        result = subprocess.run(
            ["node", "-e", NODE, str(ROOT / "dashboard_template.html")],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
