"""Related notice labels and navigation over bounded, synthetic Tender rows."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest


HTML = Path(__file__).resolve().parents[1] / "dashboard_template.html"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
FIXTURE = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const source = fs.readFileSync(process.argv[1],"utf8");
function block(start,end){
  const begin=source.indexOf(start), stop=source.indexOf(end,begin+start.length);
  assert(begin>=0 && stop>begin,start);
  return source.slice(begin,stop);
}
const unavailable="Exact notice link unavailable in this snapshot.";
const legacy=id=>"https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid="+id;
const modern=id=>"https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/"+id;
const money=Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP",maximumFractionDigits:2});
const clicked=[];
const tendersBySolicitation=new Map();
const solicitationKey=d=>String(d.solicitation_number??"").trim().toLowerCase();
function node(tag,textContent="",className=""){
  return {tag,textContent,className,children:[],append(...items){this.children.push(...items);}};
}
const externalLink=(label,href)=>({...node("a",label),href});
const openRelatedTender=row=>clicked.push(row);
const walk=n=>[n,...n.children.flatMap(walk)];
const words=n=>walk(n).map(e=>e.textContent).join(" ");
const results=block("function tenderSourceReference(","function drawTenderSource(")
  + "\n" + block("function drawRelatedNotices(","function drawAward(");
function row(reference,overrides={}){
  return {
    bid_reference:reference,solicitation_number:"SYNTH-SOLICITATION",notice_title:"Synthetic bid "+reference,
    published_date:"2026-04-01",closing_date:"2026-04-05",approved_budget_php:1250,
    bid_notice_status:"Posted",...overrides,
  };
}
const current=row("99007300");
function draw(related){
  tendersBySolicitation.clear();
  tendersBySolicitation.set(solicitationKey(current),[...related,current]);
  tendersBySolicitation.set("another-solicitation",[row("99009999",{official_notice_link:legacy("99009999")})]);
  const output=node("div");
  drawRelatedNotices(output,current);
  return output;
}
const entries=host=>walk(host).filter(n=>n.tag==="li");
const portal=item=>walk(item).filter(n=>n.tag==="a");
function review(item){
  const controls=walk(item).filter(n=>n.tag==="button");
  assert.equal(controls.length,1,"A related row keeps the one exact internal review action");
  return controls[0];
}
"""


@unittest.skipUnless(NODE, "Node is required for related Tender notice tests.")
class RelatedTenderNoticeLinkTests(unittest.TestCase):
    def invoke(self, assertions):
        program = FIXTURE + "\n" + "eval(results + " + json.dumps("\n" + assertions) + ");\n"
        result = subprocess.run(
            [NODE, "-e", program, str(HTML)],
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_matching_legacy_and_modern_links_keep_exact_href_and_sort_order(self):
        self.invoke(r"""
const older=row("99007313",{published_date:"2026-03-18",closing_date:"2026-03-24",
  official_notice_link:modern("99007313")});
const sameDayHigh=row("99007312",{official_notice_link:modern("99007312"),bid_notice_status:""});
const sameDayLow=row("99007311",{official_notice_link:legacy("99007311")});
const container=draw([sameDayHigh,sameDayLow,older]);
assert.match(words(container),/Other notices with this solicitation/);
assert.doesNotMatch(words(container),/99007300|99009999/);
const expected=[older,sameDayLow,sameDayHigh];
const actual=entries(container);
assert.equal(actual.length,expected.length);
for (const [i,record] of expected.entries()){
  const item=actual[i];
  const url=portal(item);
  assert.equal(url.length,1);
  assert.equal(url[0].textContent,"PhilGEPS notice "+record.bid_reference);
  assert.equal(url[0].href,record.official_notice_link);
  assert(!words(item).includes(unavailable));
  assert(words(item).includes("Published "+record.published_date));
  assert(words(item).includes("Closing date "+record.closing_date));
  assert(words(item).includes(money.format(record.approved_budget_php)+" approved budget"));
  const control=review(item);
  assert.equal(control.textContent,"Review bid "+record.bid_reference);
  control.onclick();
  assert.equal(clicked.at(-1),record);
}
assert.equal(clicked.length,3);
assert.match(words(actual[2]),/Status unavailable in snapshot/);
""")

    def test_nonexact_missing_and_fictional_links_do_not_get_portal_ctas(self):
        self.invoke(r"""
const cases=[
  row("99007321",{official_notice_link:legacy("99007322")}),
  row("99007322",{official_notice_link:"https://philgeps.gov.ph/Indexes/getFormerOpportunities"}),
  row("99007323",{official_notice_link:"https://philgeps.gov.ph/Indexes/tender_corr_details/99007323"}),
  row("99007324",{official_notice_link:"https://example.invalid/Indexes/viewLiveTenderDetails/99007324"}),
  row("99007325"),
  row("99007326",{official_notice_link:modern("99007326"),fictional:true}),
];
const actual=entries(draw(cases));
assert.equal(actual.length,cases.length);
for (const [i,item] of actual.entries()){
  assert.deepEqual(portal(item),[],"Only an exact stored notice may have a portal anchor");
  assert.equal(walk(item).filter(n=>n.textContent===unavailable).length,1);
  assert.match(words(item),/Posted in snapshot/);
  const button=review(item);
  assert.equal(button.textContent,"Review bid "+cases[i].bid_reference);
  button.onclick();
  assert.equal(clicked.at(-1),cases[i]);
}
""")

    def test_no_related_rows_means_no_card_or_links(self):
        self.invoke(r"""
const output=draw([]);
assert.equal(output.children.length,0);
assert.deepEqual(clicked,[]);
""")
