"""Test what comparator displays disclose without changing their selected records."""
from pathlib import Path
import shutil
import subprocess
import unittest


TEMPLATE = Path(__file__).resolve().parents[1] / "dashboard_template.html"
NODE = shutil.which("node")
DOM = r"""
const assert = require("node:assert/strict");
const data = {award:{records:[]}, tender:{records:[]}, projects:[]};
const recordMaps = {award:new Map(), tender:new Map(), dpwh:new Map()};
const node = (tag, text = "", cls = "") => ({
  tag, textContent:String(text), cls, children:[],
  append(...children) { this.children.push(...children); },
  setAttribute() {}
});
function addCell(row, text, cls="") {
  const out = node("td", text, cls);
  row.append(out);
  return out;
}
const money = {format: value => String(value)};
const signed = (value, digits) => value.toFixed(digits);
const awardTitle = value => value.award_title;
const featureVectorForRecord = (_kind, value) => value.vector;
const walk = root => [root, ...root.children.flatMap(walk)];
const text = root => walk(root).map(e => e.textContent).join(" ");
const peerRows = root => walk(root).find(e => e.tag === "tbody").children;
const names = root => peerRows(root).map(row => row.children[0].children[0].textContent);
function draw(kind, target, options) {
  const root = node("div");
  drawPeerComparators(root, kind, target, options);
  return root;
}
"""


@unittest.skipUnless(NODE, "Node is required for the dashboard comparator regression.")
class ComparatorDisclosureTests(unittest.TestCase):
    def run_dashboard(self, checks):
        source = TEMPLATE.read_text(encoding="utf-8")
        def section(start, end):
            offset = source.index(start)
            return source[offset:source.index(end, offset)]
        javascript = (
            section("function getNearestPeers(", "/* ---------- WATERFALL")
            + section("function jumpToRecord(", "/* ---------- EVIDENCE WORKSPACE AND PRINT")
            + DOM + checks
        )
        run = subprocess.run([NODE], input=javascript, capture_output=True,
                             encoding="utf-8", timeout=20)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_static_later_and_cross_group_rows_keep_exported_order_and_explain_scope(self):
        self.run_dashboard(r"""
const target = {bid_reference:"1000", mode_group:"Small Value Procurement", published_date:"2026-05-02",
  title:"Target", peer_ids:["1001","1002","1003"]};
const later = {bid_reference:"1001", notice_title:"Later example", mode_group:"Public Bidding",
  procurement_mode:"Public Bidding", published_date:"2026-05-08", anomaly_score:.60, review:true};
const earlier = {bid_reference:"1002", notice_title:"Earlier example", mode_group:"Small Value Procurement",
  procurement_mode:"Small Value Procurement", published_date:"2026-04-05", anomaly_score:.55, review:false};
const unknown = {bid_reference:"1003", notice_title:"Same-day example", procurement_mode:"Small Value Procurement",
  published_date:"2026-05-02", anomaly_score:.58, review:false};
[unknown, earlier, later].forEach(x=>recordMaps.tender.set(x.bid_reference,x));
const before = JSON.stringify([target, later, earlier, unknown]);
assert.deepEqual(getNearestPeers("tender",target), {records:[later, earlier, unknown],source:"snapshot"});
const root = draw("tender",target);
assert.equal(walk(root).find(e=>e.tag === "h3").textContent, "Similar scored records");
assert.match(text(root), /not the scoring reference group or a compliance benchmark/i);
assert.match(text(root), /does not establish when the current source fields became available/i);
assert.doesNotMatch(text(root), /apples.to.apples|nearest historical/i);
assert.deepEqual(names(root), ["Later example","Earlier example","Same-day example"]);
const rows = peerRows(root).map(text);
assert.match(rows[0], /Different mode group.*broader selection/);
assert.match(rows[0], /2026-05-08/);
assert.match(rows[0], /Later recorded date/);
assert.match(rows[0], /0\.6000/);
assert.match(rows[1], /Same mode group/);
assert.match(rows[1], /Earlier recorded date/);
assert.match(rows[2], /Group comparison unavailable/);
assert.match(rows[2], /Same recorded date; order unknown/);
assert.equal(JSON.stringify([target, later, earlier, unknown]), before);
""")

    def test_browser_fallback_keeps_distance_order_and_shows_unknowns_instead_of_inferences(self):
        self.run_dashboard(r"""
const target = {record_id:"a", award_title:"Target", category:"Goods", award_date:"2026-05-01",
  vector:[0]};
const cross = {record_id:"b", award_title:"Cross-group", category:"Works", award_date:"2026-06-01",
  vector:[.1], review:false};
const same = {record_id:"c", award_title:"Same group", category:"Goods", award_date:"2026-04-01",
  vector:[.2], review:false};
const unknown = {record_id:"d", award_title:"Metadata missing", award_date:"2026-04",
  vector:[.3], review:false};
data.award.records.push(unknown, target, same, cross);
assert.deepEqual(getNearestPeers("award",target), {records:[cross, same, unknown],source:"browser"});
const root = draw("award",target);
assert.match(text(root), /Approximate examples selected by the browser from the loaded snapshot/);
assert.deepEqual(names(root), ["Cross-group","Same group","Metadata missing"]);
const rows = peerRows(root).map(text);
assert.match(rows[0], /Different category/);
assert.match(rows[0], /Later recorded date/);
assert.match(rows[1], /Same category/);
assert.match(rows[1], /Earlier recorded date/);
assert.match(rows[2], /Group comparison unavailable/);
assert.match(rows[2], /2026-04 \(month only\).*Order not assessed at this date precision/);
assert.doesNotMatch(rows[2], /Later recorded date|Earlier recorded date|2026-04-01/);
""")

    def test_infrastructure_source_year_is_not_an_event_timeline(self):
        self.run_dashboard(r"""
const first = {dpwh_contract_id:"101", title:"Different work", type_of_work:"Road",
  barangay:"Example", infra_year:2025, anomaly_score:.69, review:true};
const second = {dpwh_contract_id:"102", title:"Unknown work", barangay:"Example",
  infra_year:2024, anomaly_score:.63, review:false};
const target = {dpwh_contract_id:"100", type_of_work:"Drainage", barangay:"Example",
  infra_year:2024, peer_ids:["101","102"]};
[first,second].forEach(x=>recordMaps.dpwh.set(x.dpwh_contract_id,x));
const root = draw("dpwh",target);
assert.deepEqual(getNearestPeers("dpwh",target), {records:[first,second],source:"snapshot"});
assert.deepEqual(names(root), ["Different work","Unknown work"]);
const rows = peerRows(root).map(text);
assert.match(rows[0], /Different work type/);
assert.match(rows[0], /2025 \(year only\)/);
assert.match(rows[0], /Order not assessed from year alone/);
assert.doesNotMatch(rows[0], /Earlier recorded date|Later recorded date|Same recorded date/);
assert.match(rows[1], /Group comparison unavailable/);
""")


    def test_live_comparators_never_pad_from_snapshot_when_scoped_response_is_short_or_empty(self):
        self.run_dashboard(r"""
const first = {bid_reference:"2001", notice_title:"Live candidate", mode_group:"Public Bidding",
  procurement_mode:"Public Bidding", published_date:"2026-02-03", anomaly_score:.4, review:false};
const later = {bid_reference:"2002", notice_title:"Unsafe later snapshot example",
  mode_group:"Public Bidding", published_date:"2026-03-08", vector:[0]};
const target = {bid_reference:"2000", mode_group:"Public Bidding", published_date:"2026-03-02",
  peer_ids:["2002"], vector:[0]};
recordMaps.tender.set(later.bid_reference,later);
data.tender.records.push(later);
const scoped = {live:true};
const provided = {...target,nearest_peers:[first]};
assert.deepEqual(getNearestPeers("tender",provided,scoped), {records:[first],source:"live"});
assert.deepEqual(names(draw("tender",provided,scoped)), ["Live candidate"]);
const empty = {...target,nearest_peers:[],peers:[later]};
assert.deepEqual(getNearestPeers("tender",empty,scoped), {records:[],source:"live"});
const malformed = {...target,nearest_peers:{items:[later]}};
for (const fixture of [target, malformed]) {
  assert.deepEqual(getNearestPeers("tender",fixture,scoped), {records:[],source:"live_unavailable"});
}
for (const [fixture, message] of [
  [empty, /No scored examples were returned for the preceding 365-day window/],
  [target, /Live comparison examples are unavailable/],
  [malformed, /Live comparison examples are unavailable/]
]) {
  const root = draw("tender",fixture,scoped);
  assert.match(text(root), message);
  assert.match(text(root), /No saved snapshot examples were substituted/);
  assert.doesNotMatch(text(root), /Unsafe later snapshot example/);
  assert(!walk(root).some(e=>e.tag === "tbody" && e.children.length));
}
""")


if __name__ == "__main__":
    unittest.main()
