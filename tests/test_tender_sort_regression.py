"""Compare the real dashboard tender sort to its former comparator."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


TEMPLATE = Path(__file__).resolve().parents[1] / "dashboard_template.html"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
FIXTURE = r"""
const assert = require("node:assert/strict");
const tenderState = {lens:"if"};
const controls = new Map();
function id(name) {
  if (!controls.has(name)) controls.set(name, {value:"",checked:false});
  return controls.get(name);
}
const clean = value => String(value ?? "").toLowerCase();
const matchesReviewStatus = (_kind, row) => !row.skipReview;
const matchesXaiFocus = (_kind, row) => !row.skipFocus;
const row = (label, bid_reference, fields={}) => Object.freeze({
  label, bid_reference, notice_title:"Keep " + label, mode_group:"Goods", review:true, ...fields,
});
const entries = Object.freeze([
  row("tie-first","310"), row("absent","404"), row("inactive-ranked","111"),
  row("excluded-mode","321",{mode_group:"Works"}), row("tie-second","520"),
  row("rank-string","430"), row("duplicate-ref","310"), row("second-ranked","033"),
  row("bad-score","029"), row("rank-outside-bundle","099"), row("missing-lens","931"),
  row("excluded-review","910",{skipReview:true}), row("last-ranked","901"),
  row("excluded-query","913",{notice_title:"No match"}), row("excluded-focus","915",{skipFocus:true}),
]);
const valid = (rank, {score=.75,queued=false,active=true}={}) =>
  Object.freeze({rank,score,queued,active});
const policy = Object.freeze({
  "310":Object.freeze({mixed:valid(3,{queued:true}), timing:valid(7)}),
  "111":Object.freeze({mixed:valid(1,{score:0,active:false}),timing:valid(2)}),
  "321":Object.freeze({mixed:valid(4,{queued:true}),timing:valid(1)}),
  "520":Object.freeze({mixed:valid(3,{queued:true}),timing:valid(4)}),
  "430":Object.freeze({mixed:valid("1"),timing:valid(3)}),
  "033":Object.freeze({mixed:valid(2,{queued:true}),timing:valid(5)}),
  "029":Object.freeze({mixed:valid(1,{score:"0.8"}),timing:valid(7)}),
  "099":Object.freeze({mixed:valid(21),timing:valid(7)}),
  "931":Object.freeze({timing:valid(6)}),
  "910":Object.freeze({mixed:valid(5,{queued:true}),timing:valid(3)}),
  "901":Object.freeze({mixed:valid(8),timing:valid(8)}),
  "913":Object.freeze({mixed:valid(10),timing:valid(4)}),
  "915":Object.freeze({mixed:valid(1,{queued:true}),timing:valid(5)}),
});
const retainedReference = entries.filter(d => d.mode_group === "Goods" && !d.skipReview &&
  !d.skipFocus && d.notice_title.startsWith("Keep "));
const eligible = new Set(retainedReference.map(d=>d.bid_reference));
const accesses = {filter:[], sort:[]};
let filtered, beforeSort, filtering = false, recordsReads = 0;
const records = entries.slice();
Object.defineProperty(records,"filter",{value(predicate) {
  assert(!filtering, "Unexpected nested full-roster filter");
  filtering = true;
  try {
    filtered = Array.prototype.filter.call(this, predicate);
    beforeSort = filtered.slice();
    return filtered;
  } finally {
    filtering = false;
  }
}});
Object.freeze(records);
const roster = new Proxy(policy, {
  getOwnPropertyDescriptor(target, key) {
    if (!filtering) assert(eligible.has(key), "Sorting inspected a rejected record: " + key);
    accesses[filtering ? "filter" : "sort"].push(key);
    return Reflect.getOwnPropertyDescriptor(target,key);
  },
  get(target,key) {
    if (!filtering) assert(eligible.has(key), "Sorting read a rejected record: " + key);
    return Reflect.get(target,key);
  },
  ownKeys() { throw new Error("Sorting must not enumerate the bundle"); },
});
const data = {tender:{get records() { recordsReads++; return records; }},
  tender_model_comparison:{version:"tender-model-policy-v1",status:"ready",
    by_reference:roster,capacity:5,eligible_count:20}};
id("tenderMode").value = "Goods";
id("tenderSearch").value = "KEEP";
const labels = rows => rows.map(d=>d.label);
const sortedCounts = rows => rows.map(d=>d.bid_reference).sort();
function resetAccesses() { accesses.filter.length = accesses.sort.length = recordsReads = 0; }

// Former comparator, supplied with the reference rank validation outside the
// observed bundle. It intentionally does not depend on the candidate sorter.
function referenceRank(record, lens) {
  const entry = policy[record.bid_reference]?.[lens];
  return Number.isFinite(entry?.score) && Number.isInteger(entry.rank) && entry.rank > 0
    && entry.rank <= 20 && typeof entry.queued === "boolean" && typeof entry.active === "boolean"
    ? entry.rank : Infinity;
}
function previousOrder(rows, lens) {
  return rows.slice().sort((a,b) => {
    const ar = referenceRank(a,lens), br = referenceRank(b,lens);
    return ar === br ? 0 : (ar < br ? -1 : 1);
  });
}
"""


@unittest.skipUnless(NODE, "Node is required for the dashboard tender sorter.")
class TenderSortRegression(unittest.TestCase):
    def run_dashboard(self, assertions):
        source = TEMPLATE.read_text(encoding="utf-8")
        start = source.index("const tenderLensNames =")
        end = source.index("function pageText(", start)
        run = subprocess.run(
            [NODE], input=FIXTURE + source[start:end] + assertions,
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_alternate_preserves_reference_order_ties_missing_tail_and_duplicate_positions(self):
        self.run_dashboard(r"""
for (const lens of ["mixed","timing","mixed"]) {
  tenderState.lens = lens;
  resetAccesses();
  const actual = tenderFilter();
  assert.equal(actual, filtered, "Return the same private filtering array");
  assert.equal(recordsReads, 1, "Must not fetch the full roster again to sort");
  assert.deepEqual(beforeSort, retainedReference, "Filtering cannot change");
  assert.deepEqual(actual, previousOrder(retainedReference,lens));
  assert.deepEqual(accesses.filter, []);
  assert.deepEqual(accesses.sort.slice().sort(), sortedCounts(retainedReference),
    "Exactly one rank resolution for each retained position, including duplicate refs");
  assert.deepEqual(records, entries, "Do not reorder or mutate source records");
  if (lens === "mixed") assert.deepEqual(labels(actual), [
    "inactive-ranked","second-ranked","tie-first","tie-second","duplicate-ref","last-ranked",
    "absent","rank-string","bad-score","rank-outside-bundle","missing-lens",
  ]);
}
""")

    def test_incumbent_and_tiny_alternate_keep_array_identity_without_rank_calls(self):
        self.run_dashboard(r"""
resetAccesses();
const incumbent = tenderFilter();
assert.equal(incumbent,filtered);
assert.deepEqual(incumbent,retainedReference);
assert.deepEqual(accesses,{filter:[],sort:[]});
assert.equal(recordsReads,1);
tenderState.lens = "mixed";
for (const [query,expected] of [["inactive-ranked",["inactive-ranked"]],["nobody",[]]]) {
  id("tenderSearch").value = query;
  resetAccesses();
  const actual = tenderFilter();
  assert.equal(actual,filtered);
  assert.deepEqual(labels(actual),expected);
  assert.deepEqual(accesses,{filter:[],sort:[]});
  assert.equal(recordsReads,1);
}
assert.deepEqual(records,entries);
""")

    def test_budget_filter_work_is_unchanged_and_only_kept_rows_enter_sort(self):
        self.run_dashboard(r"""
tenderState.lens = "mixed";
id("tenderBudgetOnly").checked = true;
resetAccesses();
const expected = retainedReference.filter(d=>policy[d.bid_reference]?.mixed?.queued === true);
const actual = tenderFilter();
assert.equal(actual,filtered);
assert.deepEqual(actual,previousOrder(expected,"mixed"));
assert.deepEqual(accesses.filter,entries.map(d=>d.bid_reference),
  "The existing budget-only predicate still scans as before");
assert.deepEqual(accesses.sort.slice().sort(),sortedCounts(expected),
  "Only rows kept by the original filter have a sort lookup");
assert.equal(recordsReads,1);
assert.deepEqual(records,entries);
""")


if __name__ == "__main__":
    unittest.main()
