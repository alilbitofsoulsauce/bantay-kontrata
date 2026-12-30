"""Synthetic observed and model-only context in the shipped DPWH Inspector."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


HTML = Path(__file__).resolve().parents[1] / "dashboard_template.html"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
FIXTURE = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const source = fs.readFileSync(process.argv[1],"utf8");
const start=source.indexOf("function dpwhScheduleModelContexts(");
const finish=source.indexOf("function renderProjects(",start);
assert(start>=0 && finish>start);
const sourceStart=source.indexOf("function exactDpwhProjectLink(");
const sourceEnd=source.indexOf("function evidenceTime(",sourceStart);
assert(sourceStart>=0 && sourceEnd>sourceStart);
const projectSource=source.slice(sourceStart,sourceEnd)+source.slice(start,finish);
const number=Intl.NumberFormat("en-PH");
const money=Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP",maximumFractionDigits:2});
const pct=(value,digits)=>(value*100).toFixed(digits)+"%";
const signed=(value,digits)=>(value>0?"+":"")+Number(value||0).toFixed(digits);
const project=Object.freeze({
  dpwh_contract_id:"SYNTH2024",title:"Synthetic DPWH project",barangay:"Fixture Barangay",
  type_of_work:"Drainage",infra_year:2024,anomaly_score:.72,extended_score:.69,review:true,extended_review:true,rank:8,
});
function node(tag,textContent="",className=""){
  return {tag,textContent,className,children:[],
    append(...items){this.children.push(...items);},
    replaceChildren(...items){this.children=[...items];}};
}
function fixture(fields,{explain=true}={}){
  const inspector=node("div"), dossier=node("div"), capture={};
  const d=Object.freeze({...project,...fields});
  const scope={
    d,node,number,money,pct,signed,numOr:(value,fallback)=>Number.isFinite(value)?value:fallback,
    dpwhModel:Object.freeze({}),projectState:{},data:{snapshot_id:"synthetic-edition"},
    DPWH_SCORE_UNAVAILABLE:"No computed infrastructure score in this snapshot.",
    GUARDRAIL_TEXT:"No findings inferred",
    id:name=>({dpwhInspector:inspector,printDossier:dossier}[name] ?? null),
    dpwhScoreAvailable:()=>true,dpwhExplanationAvailable:()=>explain,
    factBlock:data=>{capture.facts=data;return node("dl");},
    externalLink:()=>node("a"),
    drawCaseHeading:()=>{}, drawCaseActions:(_host,kind,_row,print)=>{capture.kind=kind;capture.print=print;},
    drawDualForestCard:()=>{},
    drawVerificationAndStatutory:(_host,kind,row,_model,inputs)=>{capture.verify={kind,row,inputs};},
    drawWaterfallSection:(_host,row,_model,_state,contexts)=>{capture.waterfall={row,contexts};},
    drawFourModeAttribution:(_host,row,_model,_state,contexts)=>{capture.attribution={row,contexts};},
    drawRecourseAndWhatIf:(_host,kind,row)=>{capture.whatIf={kind,row};},
    drawPeerComparators:()=>{}, drawCaseReview:()=>{},
    populatePrintDossier:(kind,row,_model,_title,_subtitle,facts,contexts)=>{capture.dossier={kind,row,facts,contexts};},
  };
  vm.runInNewContext(projectSource+"\ndrawProjectInspector(d);",scope);
  capture.print();
  if(!explain) return capture;
  assert.equal(capture.verify.kind,"dpwh");
  assert.equal(capture.dossier.kind,"dpwh");
  for(const receiver of [capture.verify,capture.waterfall,capture.attribution,capture.dossier,capture.whatIf]){
    assert.equal(receiver.row,d);
    assert.equal(receiver.row.anomaly_score,.72);
    assert.equal(receiver.row.rank,8);
  }
  const hints=Array.from(capture.verify.inputs,([context])=>context);
  assert.equal(hints.length,5);
  for(const receiver of [capture.waterfall,capture.attribution,capture.dossier]){
    assert.deepEqual(Array.from(receiver.contexts),hints);
  }
  return {hints,capture};
}
"""


@unittest.skipUnless(NODE, "Node is required for DPWH narrative context tests.")
class DpwhModelContextTests(unittest.TestCase):
    def invoke(self, assertions):
        result = subprocess.run(
            [NODE, "-e", FIXTURE + assertions, str(HTML)],
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_case_and_print_disclose_which_projects_were_held_out(self):
        self.invoke(r"""
for (const [split,required] of [["Training",/fit the forest/i],["Calibration",/set the cutoff/i],
                                ["Evaluation",/held out/i],[null,/unavailable/i]]) {
  const {capture}=fixture({split});
  for(const facts of [capture.facts,capture.dossier.facts]) {
    assert.match(facts.find(pair=>pair[0]==="Model period")?.[1] || "",required);
  }
}
""")

    def test_finite_recorded_fields_show_exact_duration_and_real_zero(self):
        self.invoke(r"""
const out=fixture({
  cost_abc_ratio:0, cost_abc_ratio_feat:.84, abc_php:84_000,
  variance_days:0, variance_days_feat:37,
  start_date:"2024-02-28",target_end_date:"2024-03-01",planned_duration_days:2,
  barangay_project_density:0,
});
assert.match(out.hints[0],/0\.00%.*cost-to-ABC ratio/);
assert.doesNotMatch(out.hints[0],/84\.00%|model input/i);
assert(out.hints[1].includes(money.format(84000)));
assert.equal(out.hints[2],"0 days actual minus target");
assert.equal(out.hints[3],"2 calendar days from recorded start to target");
assert.equal(out.hints[4],"Model context: 0 earlier-year DPWH projects in Fixture Barangay (before 2024, in this snapshot)");
assert.match(out.capture.facts.find(([key])=>key==="Schedule variance")[1],/0 calendar days/);
""")

    def test_known_model_values_do_not_present_missing_source_as_observed(self):
        self.invoke(r"""
const out=fixture({
  cost_abc_ratio:null,cost_abc_ratio_feat:.84,abc_php:null,
  variance_days:null,variance_days_feat:13,start_date:null,target_end_date:"2024-03-01",
  planned_duration_days:113,barangay_project_density:0,barangay:"",infra_year:null,
});
assert.match(out.hints[0],/^Model input only: .*84\.00%/);
assert.match(out.hints[0],/recorded.*unavailable/i);
assert.equal(out.hints[1],"ABC unavailable");
assert.match(out.hints[2],/^Model input only: .*13 days of completion variance; recorded completion variance unavailable$/);
assert.equal(out.hints[3],"Model input only: 113 calendar days; usable recorded start-to-target interval unavailable");
assert.equal(out.hints[4],"Earlier-year project context unavailable");

const missing=fixture({
  cost_abc_ratio:NaN,cost_abc_ratio_feat:Infinity,abc_php:"1000",
  variance_days:NaN,variance_days_feat:null,planned_duration_days:undefined,
  barangay_project_density:undefined,
});
assert.equal(missing.hints[3],"Planned duration unavailable");
assert.equal(missing.hints[4],"Earlier-year project context unavailable");
for(const field of missing.hints){
  assert.match(field,/unavailable/i);
  assert.doesNotMatch(field,/\d|\bnull\b|\bundefined\b|\bNaN\b|\bInfinity\b/);
}
""")

    def test_duration_requires_exact_valid_positive_date_interval(self):
        self.invoke(r"""
for(const [start,end] of [
  ["2024-02-30","2024-03-04"],
  ["2023-02-29","2023-03-04"],
  ["2024-2-28","2024-03-01"],
  ["2024-03-01","2024-02-28"],
  ["2024-02-28","2024-02-28"],
  ["2024-02-28T00:00:00Z","2024-03-01"],
]){
  const m=fixture({start_date:start,target_end_date:end,planned_duration_days:113}).hints[3];
  assert.equal(m,"Model input only: 113 calendar days; usable recorded start-to-target interval unavailable");
  const absent=fixture({start_date:start,target_end_date:end}).hints[3];
  assert.equal(absent,"Planned duration unavailable");
}
assert.equal(fixture({start_date:"2024-02-28",target_end_date:"2024-03-01",planned_duration_days:113}).hints[3],
  "2 calendar days from recorded start to target; saved model input: 113 calendar days");
assert.equal(fixture({start_date:"2024-02-28",target_end_date:"2024-03-01"}).hints[3],
  "2 calendar days from recorded start to target");
""")

    def test_density_requires_mapped_scope_and_year_and_source_only_path_remains_separate(self):
        self.invoke(r"""
for(const missing of [{barangay:"  "},{infra_year:null},{infra_year:NaN}]){
  assert.equal(fixture({barangay_project_density:4,...missing}).hints[4],"Earlier-year project context unavailable");
}
assert.equal(fixture({barangay_project_density:4}).hints[4],
  "Model context: 4 earlier-year DPWH projects in Fixture Barangay (before 2024, in this snapshot)");
const rawOnly=fixture({variance_days:0,variance_days_feat:90},{explain:false});
assert.equal(rawOnly.verify,undefined);
assert.equal(rawOnly.dossier,undefined);
assert.equal(rawOnly.whatIf,undefined);
""")

    def test_print_labels_distinguish_saved_records_from_draft_inputs(self):
        self.invoke(r"""
const dossierStart=source.indexOf("function populatePrintDossier(");
const branchStart=source.indexOf("  if (wf) {",dossierStart);
const branchEnd=source.indexOf("  } else {",branchStart);
assert(dossierStart>=0 && branchStart>dossierStart && branchEnd>branchStart);
const branch=source.slice(branchStart,branchEnd)+"\n}";
for(const [kind,title,final,d={}] of [
  ["dpwh","Record / model context","Saved model output"],
  ["award","Observed Context","Observed record"],
  ["tender","Observed Context","Observed record"],
  ["award","Draft / model context","Draft model output",{fictional:true}],
  ["tender","Draft / model context","Draft model output",{score_mode:"Live draft"}],
]){
  let actual;
  vm.runInNewContext(branch,{
    kind, signed, wf:{basePath:10,baseScore:.3,finalPath:4,finalScore:.65,steps:[]},
    d,node,wfBox:node("div"),diffi:null,exiffi:null,wfTableWrap:{},
    renderTable:(_host,headers,rows)=>{actual=[headers[1],rows[rows.length-1][1]];},
  });
  assert.deepEqual(actual,[title,final]);
}
""")
