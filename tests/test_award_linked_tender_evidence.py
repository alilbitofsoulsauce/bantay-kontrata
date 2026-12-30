"""Synthetic projections of linked tender facts in the Award Inspector."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


HTML = Path(__file__).resolve().parents[1] / "dashboard_template.html"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
DOM = r"""
const assert = require("node:assert/strict");
const money = Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP",maximumFractionDigits:2});
const number = Intl.NumberFormat("en-PH");
const UNAVAILABLE = "Unavailable in this snapshot";
const identity = {
  contract_no:"SYNTH-CONTRACT-02", record_id:"SYNTH-ARCHIVE-02",
  official_award_reference:"99004601", bid_reference:"99008201",
};
const record = {
  ...identity, published_date:"2026-01-14", closing_date:"2026-01-19",
  procurement_mode:"Public Bidding", approved_budget_php:8500.5,
  notice_window_days:5, observed_official_award_total_php:4025.25,
};
function node(tag,textContent="",className=""){
  return {tag,textContent:String(textContent),className,children:[],
    append(...items){this.children.push(...items);}};
}
function walk(element){return [element,...element.children.flatMap(walk)];}
function draw(row){
  const container=node("div");
  drawTenderEvidence(container,row);
  assert.equal(container.children.length,1);
  assert.equal(container.children[0].className,"source-card");
  assert.equal(container.children[0].children[0].textContent,"Source records");
  return container;
}
function text(container){return walk(container).map(el=>el.textContent).join(" ");}
function facts(container){
  return Object.fromEntries(walk(container)
    .filter(e=>e.children[0]?.tag==="dt" && e.children[1]?.tag==="dd")
    .map(e=>[e.children[0].textContent,e.children[1].textContent]));
}
"""


@unittest.skipUnless(NODE, "Node is required for linked Award evidence tests.")
class AwardLinkedTenderEvidenceTests(unittest.TestCase):
    def invoke(self, assertions):
        source = HTML.read_text(encoding="utf-8")

        def snippet(start, end):
            begin = source.index(start)
            return source[begin:source.index(end, begin)]

        js = (
            DOM
            + snippet("function factBlock(", "function reviewBadge(")
            + snippet("function drawTenderEvidence(", "function openRelatedTender(")
            + assertions
        )
        result = subprocess.run([NODE], input=js, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_observed_values_use_exact_fields_including_explicit_zero(self):
        self.invoke(r"""
const card=draw(record);
assert.deepEqual(facts(card),{
  "Local contract number":identity.contract_no,
  "Archive record ID":identity.record_id,
  "Official award ID":identity.official_award_reference,
  "Official bid ID":identity.bid_reference,
  "Tender approved budget":money.format(record.approved_budget_php),
  "Portal interval":number.format(record.notice_window_days)+" days",
  "Published / portal close":record.published_date+" / "+record.closing_date,
  "Procurement mode":record.procurement_mode,
  "Observed award total for tender":money.format(record.observed_official_award_total_php),
});
assert.match(text(card),/approved budget applies to the full tender.*observed total covers awards present in the official extracts/);
const zero=facts(draw({...record,approved_budget_php:0,notice_window_days:0,observed_official_award_total_php:0}));
assert.equal(zero["Tender approved budget"],money.format(0));
assert.equal(zero["Portal interval"],number.format(0)+" days");
assert.equal(zero["Observed award total for tender"],money.format(0));
assert.equal(facts(draw({...record,notice_window_days:1}))["Portal interval"],number.format(1)+" day");
""")

    def test_missing_and_unusable_inputs_do_not_format_as_currency_or_days(self):
        self.invoke(r"""
const candidates=[undefined,null,NaN,Infinity,-Infinity,"","0","unknown",false];
for(const value of candidates){
  const card=draw({...record,approved_budget_php:value,notice_window_days:value,observed_official_award_total_php:value});
  const values=facts(card);
  assert.equal(values["Tender approved budget"],UNAVAILABLE);
  assert.equal(values["Portal interval"],UNAVAILABLE);
  assert.equal(values["Observed award total for tender"],UNAVAILABLE);
  assert.doesNotMatch(text(card),/NaN|undefined|null|Infinity|∞|₱|[\d]+ days?/);
}
const missing=draw(identity);
for (const label of ["Tender approved budget","Portal interval","Observed award total for tender","Procurement mode"]){
  assert.equal(facts(missing)[label],UNAVAILABLE);
}
""")

    def test_partial_dates_keep_the_available_date_in_its_own_position(self):
        self.invoke(r"""
const scenarios=[
  [{published_date:null},UNAVAILABLE+" / "+record.closing_date],
  [{closing_date:undefined},record.published_date+" / "+UNAVAILABLE],
  [{published_date:"",closing_date:"   "},UNAVAILABLE+" / "+UNAVAILABLE],
  [{published_date:NaN,closing_date:false},UNAVAILABLE+" / "+UNAVAILABLE],
];
for(const [changes,expected] of scenarios){
  const values=facts(draw({...record,...changes}));
  assert.equal(values["Published / portal close"],expected);
  assert.equal(values["Procurement mode"],record.procurement_mode);
}
for(const missing of ["   ",null,false]){
  assert.equal(facts(draw({...record,procurement_mode:missing}))["Procurement mode"],UNAVAILABLE);
}
""")

    def test_explicit_incompleteness_withholds_stale_subtotal_without_erasing_the_budget(self):
        self.invoke(r"""
for (const status of ["incomplete_due_to_unresolved_awards","not_observed_in_extract"]) {
  for (const stale of [null,0,79531.12]) {
    const card=draw({...record,award_aggregate_status:status,observed_official_award_total_php:stale});
    assert.equal(facts(card)["Tender approved budget"],money.format(record.approved_budget_php));
    assert.equal(facts(card)["Observed award total for tender"],UNAVAILABLE);
    if (status==="incomplete_due_to_unresolved_awards") assert.match(text(card),/unresolved award information.*total is withheld/i);
  }
}
for (const status of [undefined,null,"legacy-unknown"]) {
  const card=draw({...record,award_aggregate_status:status});
  assert.equal(facts(card)["Observed award total for tender"],money.format(record.observed_official_award_total_php));
  assert.match(text(card),/snapshot does not state whether the linked award information is complete/i);
}
""")

    def test_award_total_coverage_cannot_be_inferred_from_budget_or_rank(self):
        self.invoke(r"""
for(const modelFields of [{},{rank:1,anomaly_score:.96,extended_score:.92,review:true}]){
  const card=draw({...record,...modelFields,observed_official_award_total_php:null});
  const values=facts(card);
  assert.equal(values["Tender approved budget"],money.format(record.approved_budget_php));
  assert.equal(values["Observed award total for tender"],UNAVAILABLE);
  assert.match(text(card),/An unavailable total does not mean there were no awards\./);
  const onlyTotal=facts(draw({...record,...modelFields,approved_budget_php:null}));
  assert.equal(onlyTotal["Tender approved budget"],UNAVAILABLE);
  assert.equal(onlyTotal["Observed award total for tender"],money.format(record.observed_official_award_total_php));
}
""")

    def test_unlinked_branches_preserve_local_and_partial_award_references(self):
        self.invoke(r"""
const local=draw({...record,official_award_reference:null});
assert.deepEqual(facts(local),{
  "Local contract number":identity.contract_no, "Archive record ID":identity.record_id,
});
assert.match(text(local),/No official award match in these releases/);
const awardOnly=draw({...record,bid_reference:"",official_procurement_mode:"Shopping"});
assert.deepEqual(facts(awardOnly),facts(local));
assert.match(text(awardOnly),/Award ID 99004601.*Tender ID unavailable/);
assert.match(text(awardOnly),/Shopping/);
assert.doesNotMatch(text(awardOnly),/Tender approved budget|Observed award total for tender/);
""")
