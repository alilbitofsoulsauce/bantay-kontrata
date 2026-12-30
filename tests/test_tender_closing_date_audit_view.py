"""Exercise the dashboard's source-only date disagreement panel with synthetic reports."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


TEMPLATE = Path(__file__).resolve().parents[1] / "dashboard_template.html"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")

HARNESS = r"""
const assert = require("node:assert/strict"), vm = require("node:vm");
const html = require("node:fs").readFileSync(process.argv[1], "utf8");
const fn = "renderTenderClosingDateAudit";
const start = html.indexOf("function " + fn + "(");
const end = html.indexOf("/* ---------- END SOURCE-ONLY TENDER CLOSING-DATE AUDIT", start);
assert.ok(start >= 0 && end > start, "date audit renderer exists, separate from the clock renderer");
assert.ok(html.includes('id="tenderClosingDateAudit"'));
assert.ok(html.includes('for="tenderClosingDateAuditSelect"'), "native selector has a label");
const script = new vm.Script(html.slice(start, end) + "\n" + fn + "();");
function elem(tag, value = "", css = "") {
  return {tag, textContent:String(value), children:[], value:"", className:css, hidden:false,
    events:new Map(), attrs:new Map(),
    setAttribute(k,v){this.attrs.set(k,String(v));},
    append(...items){this.children.push(...items);},
    replaceChildren(...items){this.children=[]; this.textContent=""; this.append(...items);},
    addEventListener(k,v){this.events.set(k,v);},
    set innerHTML(v){assert.fail("source rows must be rendered as literal text");},
    insertAdjacentHTML(){assert.fail("source rows must be rendered as literal text");}};
}
const flatten = n => typeof n === "string" ? n : [n.textContent,...n.children.map(flatten)].join(" ");
const flat = n => flatten(n).replace(/\s+/g," ").trim();
function deepFreeze(o) {
  if (o && typeof o === "object" && !Object.isFrozen(o)) {
    Object.values(o).forEach(deepFreeze); Object.freeze(o);
  }
  return o;
}
function fixture(report) {
  const elements = new Map(), data = {};
  if (report !== undefined) data.tender_closing_date_audit = deepFreeze(report);
  for (const k of ["award","tender","projects","evidence_cases","tender_closing_clock_audit"]) {
    Object.defineProperty(data,k,{get(){assert.fail("date report must not read other case tables: "+k);}});
  }
  Object.freeze(data);
  const id = name => {
    if (!elements.has(name)) elements.set(name, elem(name === "tenderClosingDateAuditSelect" ? "select" : "div"));
    return elements.get(name);
  };
  script.runInNewContext({id, node:elem, data, number:new Intl.NumberFormat("en-PH"),
    option(select,label,value){const o=elem("option",label);o.value=value;select.append(o);}});
  const select=id("tenderClosingDateAuditSelect"), detail=id("tenderClosingDateAuditDetail");
  return {select,detail,status:id("tenderClosingDateAuditStatus"),picker:id("tenderClosingDateAuditPicker"),
    choose(index){
      const options=select.children.filter(o=>o.value);
      const item=options[index]; assert.ok(item, "selectable source-only bid");
      select.value=item.value;
      const cb=select.onchange || select.events.get("change");
      assert.equal(typeof cb,"function","native change is wired"); cb.call(select,{target:select});
    }};
}
function positive() {
  return {schema_version:1,status:"assessed",coverage:{comparable_tenders:3},
    leads:[{case_id:"philgeps:tender:101",bid_reference:"101",
      status:"unresolved_closing_date_difference",excluded_for_unresolved_closing_date:true,
      dates:[{normalized_value:"2026-10-19",observations:[
        {source_release:"2026Q3",source_sha256:"a".repeat(64),source_record_number:"17",
          raw_value:"19/10/2026 09:00 AM",observed_at:"2026-11-02T00:00:00Z"}]},
        {normalized_value:"2026-10-20",observations:[
        {source_release:"2026Q4",source_sha256:"b".repeat(64),source_record_number:"42",
          raw_value:"20/10/2026 03:00 PM",observed_at:"2026-11-04T00:00:00Z"}]}]}]};
}
"""


@unittest.skipUnless(NODE, "Node is required to execute the closing-date audit renderer.")
class ClosingDateAuditViewTests(unittest.TestCase):
    def check_js(self, assertions):
        result = subprocess.run([NODE, "-e", HARNESS + assertions, str(TEMPLATE)],
                                capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_unscored_bid_preserves_dates_citations_and_verified_reason_only(self):
        self.check_js(r"""
for (const confirmed of [true,false]) {
  const report=positive(), lead=report.leads[0];
  lead.excluded_for_unresolved_closing_date=confirmed;
  const f=fixture(report);
  assert.equal(f.picker.hidden,false);
  const rows=f.select.children.filter(o=>o.value);
  assert.deepEqual(rows.map(o=>o.value),["philgeps:tender:101"]);
  f.choose(0);
  const detail=flat(f.detail);
  assert.match(detail,/recorded closing dates differ/i);
  for(const group of lead.dates) {
    const heading=f.detail.children.findIndex(node=>node.tag==="h4" && flat(node).includes(group.normalized_value));
    assert.ok(heading>=0); const list=f.detail.children[heading+1];
    assert.equal(list.tag,"ol"); assert.equal(list.children.length,group.observations.length);
    for (const [index,row] of group.observations.entries()) {
      const citation=flat(list.children[index]);
      for(const key of ["raw_value","source_sha256","source_release","observed_at"])
        assert.ok(citation.includes(row[key]),key);
      assert.match(citation,new RegExp("row[^0-9]{0,20}"+row.source_record_number+"(?:[^0-9]|$)","i"));
    }
  }
  assert.equal(detail.includes("Staged scoring exclusion: not scored because the required closing date is unresolved."),confirmed);
  assert.match(detail,/signed (?:invitation|notice)/i); assert.match(detail,/bulletin/i);
  assert.doesNotMatch(detail,/no award|winning date|anomaly score\s*[:=]\s*\d|corruption detected/i);
}
""")

    def test_absent_unavailable_and_assessed_zero_never_clear_individual_tenders(self):
        self.check_js(r"""
const absent=fixture(undefined), unavailable=fixture({schema_version:1,status:"unavailable",
  coverage:null,reason:"observation_archive_unavailable",leads:[]});
const sameDay=fixture({schema_version:1,status:"assessed",coverage:{comparable_tenders:3},leads:[]});
const sparse=fixture({schema_version:1,status:"unavailable",coverage:{comparable_tenders:0},
  reason:"no_comparable_tenders",leads:[]});
const noSidecar=fixture({schema_version:1,status:"unavailable",coverage:null,
  reason:"disagreement_sidecar_unavailable",leads:[]});
const malformed=fixture({schema_version:1,status:"unavailable",coverage:{comparable_tenders:1},
  reason:"no_comparable_tenders",leads:[]});
const statuses=[absent,unavailable,sameDay,sparse,noSidecar,malformed].map(f=>flat(f.status));
assert.equal(new Set(statuses).size,6);
assert.match(statuses[0],/not included/i); assert.match(statuses[1],/archive was unavailable/i);
assert.match(statuses[2],/no different.date leads/i);
assert.match(statuses[3],/no tenders had comparable dates/i);
assert.match(statuses[4],/disagreement report was unavailable/i);
assert.match(statuses[5],/incomplete|unsupported|malformed/i);
for(const f of [absent,unavailable,sameDay,sparse,noSidecar,malformed]) {
  assert.equal(f.picker.hidden,true); assert.equal(f.select.children.filter(o=>o.value).length,0);
  assert.doesNotMatch(flat(f.status)+" "+flat(f.detail),/bid 101|passed|compliant/i);
}
""")

    def test_invalid_positive_report_is_not_displayed_as_a_valid_disagreement(self):
        self.check_js(r"""
for (const corrupt of [
    report=>{report.leads[0].dates[1].normalized_value="2026-10-19";},
    report=>{report.leads[0].dates[1].observations[0].source_sha256="a".repeat(64);},
    report=>{report.leads[0].case_id="philgeps:tender:102";},
    report=>{report.leads[0].dates[1].observations[0].source_record_number="";},
    report=>{report.coverage.comparable_tenders=0;},
    report=>{report.leads[0].dates.pop();},
    report=>{report.leads[0].excluded_for_unresolved_closing_date="true";},
]) {
  const report=positive(); corrupt(report);
  const f=fixture(report);
  assert.equal(f.picker.hidden,true); assert.equal(f.select.children.filter(o=>o.value).length,0);
  assert.match(flat(f.status),/incomplete|unsupported|malformed|invalid/i);
  assert.equal(flat(f.detail),"");
}
""")

    def test_raw_cells_are_text_not_elements(self):
        self.check_js(r"""
const report=positive();
const literal="19/10/2026 09:00 AM <source-label> &amp; original";
report.leads[0].dates[0].observations[0].raw_value=literal;
const f=fixture(report); f.choose(0); assert.ok(flatten(f.detail).includes(literal));
""")
