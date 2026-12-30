"""Agreement and attribution regressions using only synthetic explanation vectors."""
from pathlib import Path
import shutil
import subprocess
import unittest

from xai_engine import compute_xai_consensus


TEMPLATE = Path(__file__).resolve().parents[1] / "dashboard_template.html"
NODE = shutil.which("node")
FEATURES = ["Budget", "Interval", "Mode", "Classification", "Quarter"]
SHAP = [-0.8, -0.1, 0.2, 0.0, 0.1]
CLASSIC = [0.9, 0.1, 0.2, 0.0, 0.0]
EXIFFI = [0.7, 0.2, 0.1, 0.0, 0.0]
ZERO = [0.0] * len(FEATURES)


class AgreementBackendTests(unittest.TestCase):
    def consensus(self, shap=SHAP, classic=CLASSIC, exiffi=EXIFFI):
        return compute_xai_consensus(shap, classic, exiffi, FEATURES, True, True)

    def test_unanimous_majority_and_disagreement_are_distinct(self):
        unanimous = self.consensus()
        self.assertEqual(unanimous["agreement_status"], "unanimous")
        self.assertEqual(unanimous["agreement_count"], 3)
        self.assertEqual(unanimous["eligible_count"], 3)
        self.assertEqual(unanimous["top_feature"], "Budget")
        self.assertEqual(unanimous["method_tops"], dict.fromkeys(
            ("tree_shap", "local_diffi", "exiffi"), "Budget",
        ))
        self.assertEqual(set(unanimous["method_status"].values()), {"eligible"})

        focus_interval = [0.1, 0.9, 0.2, 0.0, 0.0]
        majority = self.consensus(classic=focus_interval)
        self.assertEqual(majority["agreement_status"], "majority")
        self.assertEqual(majority["agreement_count"], 2)
        self.assertEqual(majority["eligible_count"], 3)
        self.assertEqual(majority["top_feature"], "Budget")
        self.assertEqual(majority["method_tops"]["local_diffi"], "Interval")

        focus_mode = [0.1, 0.2, 0.9, 0.0, 0.0]
        divergent = self.consensus(classic=focus_interval, exiffi=focus_mode)
        self.assertEqual(divergent["agreement_status"], "disagreement")
        self.assertEqual(divergent["eligible_count"], 3)
        self.assertEqual(divergent["agreement_count"], 0)
        self.assertIsNone(divergent["top_feature"])
        self.assertIsNone(divergent["top_index"])
        self.assertEqual(divergent["tier"], "no_consensus")

    def test_unavailable_misaligned_malformed_and_nondirectional_methods_abstain(self):
        for vector, status in (
            (None, "missing"), ([], "missing"), ([0.9], "invalid"),
            ([[0.9, 0.1, 0.2, 0.0, 0.0]], "invalid"),
            ([0.9, 0.1, 0.2, 0.0, 0.0, 0.0], "invalid"),
            ([0.9, 0.1, float("nan"), 0.0, 0.0], "invalid"),
            ([0.9, 0.1, 0.2, float("inf"), 0.0], "invalid"),
            ([True, 0.1, 0.2, 0.0, 0.0], "invalid"),
            (["0.9", 0.1, 0.2, 0.0, 0.0], "invalid"),
            (ZERO, "non_directional"), ([-1.0] * len(FEATURES), "non_directional"),
            ([0.9, 0.9, 0.2, 0.0, 0.0], "tied"),
            ([0.9, 0.90000005, 0.2, 0.0, 0.0], "tied"),
        ):
            with self.subTest(vector=vector, status=status):
                result = self.consensus(classic=vector)
                self.assertEqual(result["method_status"]["local_diffi"], status)
                self.assertIsNone(result["method_tops"]["local_diffi"])
                self.assertEqual(result["eligible_count"], 2)
                self.assertEqual(result["agreement_count"], 2)
                self.assertEqual(result["agreement_status"], "majority")

    def test_all_zero_nonnegative_shap_and_ties_have_no_fabricated_driver(self):
        empty = self.consensus(ZERO, ZERO, ZERO)
        self.assertEqual(empty["agreement_status"], "no_evidence")
        self.assertEqual(empty["agreement_count"], 0)
        self.assertEqual(empty["eligible_count"], 0)
        self.assertIsNone(empty["top_index"])
        self.assertIsNone(empty["top_feature"])
        self.assertEqual(set(empty["method_tops"].values()), {None})

        result = self.consensus([0.1, 0.2, 0.3, 0.0, 0.1],
                                [0.9, 0.1, 0.2, 0.0, 0.0],
                                [0.7, 0.7, 0.2, 0.0, 0.0])
        self.assertEqual(result["agreement_status"], "single_method")
        self.assertEqual(result["eligible_count"], 1)
        self.assertEqual(result["method_status"], dict(
            tree_shap="non_directional", local_diffi="eligible", exiffi="tied",
        ))
        self.assertEqual(result["top_feature"], "Budget")

        shap_tie = self.consensus(shap=[-0.8, -0.8, 0.2, 0.0, 0.1])
        self.assertEqual(shap_tie["method_status"]["tree_shap"], "tied")
        self.assertIsNone(shap_tie["method_tops"]["tree_shap"])

    def test_live_precision_vote_uses_the_emitted_values_not_hidden_raw_scores(self):
        from xai_engine import xai_attribution_payload

        raw = [-0.9000004, -0.9, 0.0, 0.0, 0.0]
        self.assertEqual(self.consensus(shap=raw)["agreement_status"], "unanimous")
        emitted = xai_attribution_payload(raw, CLASSIC, EXIFFI, FEATURES, True, True, digits=6)
        self.assertEqual(emitted["tree_shap"][:2], [-0.9, -0.9])
        self.assertEqual(emitted["consensus"], self.consensus(
            emitted["tree_shap"], emitted["local_diffi"], emitted["exiffi"],
        ))
        self.assertEqual(emitted["consensus"]["method_status"]["tree_shap"], "tied")
        self.assertEqual(emitted["consensus"]["agreement_status"], "majority")



@unittest.skipUnless(NODE, "Node is required for dashboard agreement tests.")
class AgreementDashboardTests(unittest.TestCase):
    def run_dashboard(self, harness):
        html = TEMPLATE.read_text(encoding="utf-8")
        def section(start, end):
            first = html.index(start)
            return html[first:html.index(end, first)]
        helper = "const XAI_METHOD_KEYS" if "const XAI_METHOD_KEYS" in html else "function getDiffiVector"
        javascript = (
            section("const xaiModes =", "const awardState =")
            + section(helper, "function getStatutoryFlags(")
            + section("function drawFourModeAttribution(", "function drawRecourseAndWhatIf(")
            + harness
        )
        output = subprocess.run(
            [NODE], input=javascript, capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(output.returncode, 0, output.stdout + output.stderr)

    def test_real_dashboard_does_not_recover_ineligible_tops_from_stale_consensus(self):
        self.run_dashboard(r"""
const assert = require("node:assert/strict");
const model = {features:["Budget","Interval","Mode","Classification","Quarter"]};
const stale = {
  review:true, extended_review:true, imbalance_diffi:[0.95,0.1,0,0,0],
  consensus:{top_index:0,top_feature:"Budget",agreement_count:3,label:"3/3 on an old edition",
    method_tops:{tree_shap:"Budget",local_diffi:"Budget",exiffi:"Budget"}}
};
let result = getRecordConsensus(stale, model);
assert.equal(result.agreement_status, "no_evidence");
assert.equal(result.agreement_count, 0);
assert.equal(result.eligible_count, 0);
assert.equal(result.top_feature, null);
assert.equal(result.top_index, null);
assert.doesNotMatch(result.label, /3\/3/);
for (const method of ["tree_shap","local_diffi","exiffi"]) assert.equal(result.method_tops[method], null);

const bad = [
  [null,"missing"], [[],"missing"], [[.9],"invalid"],
  [[.9,.1,NaN,0,0],"invalid"], [[.9,.1,.2,Infinity,0],"invalid"],
  [[true,.1,.2,0,0],"invalid"], [["0.9",.1,.2,0,0],"invalid"],
  [[0,0,0,0,0],"non_directional"], [[.9,.90000005,.2,0,0],"tied"]
];
for (const [classic,status] of bad) {
  const fixture = {...stale, tree_shap:[-.8,-.1,.2,0,.1], local_diffi:classic, exiffi:[.7,.2,.1,0,0]};
  const out = getRecordConsensus(fixture, model);
  assert.equal(out.method_status.local_diffi, status);
  assert.equal(out.method_tops.local_diffi, null);
  assert.equal(out.agreement_count, 2);
  assert.equal(out.agreement_status, "majority");
}
const noDirection = getRecordConsensus({
  ...stale, tree_shap:[.1,.2,.3,0,.1], local_diffi:[.9,.1,.2,0,0], exiffi:[.7,.7,.2,0,0]
},model);
assert.equal(noDirection.agreement_status, "single_method");
assert.equal(noDirection.method_status.tree_shap, "non_directional");
assert.equal(noDirection.method_status.exiffi, "tied");
const split = getRecordConsensus({
  ...stale, tree_shap:[-.8,-.1,.2,0,.1], local_diffi:[.1,.9,.2,0,0], exiffi:[.1,.2,.9,0,0]
}, model);
assert.equal(split.agreement_status, "disagreement");
assert.equal(split.top_feature, null);
assert.equal(split.top_index, null);
""")

    def test_chart_and_consensus_use_the_same_classic_diffi_vector(self):
        self.run_dashboard(r"""
const assert = require("node:assert/strict");
const model = {features:["Budget","Interval","Mode","Classification","Quarter"]};
const d = {review:true, extended_review:true, tree_shap:[-.8,-.1,.2,0,.1],
  local_diffi:[.9,.1,.2,0,0], imbalance_diffi:[.1,.95,.2,0,0], exiffi:[.7,.2,.1,0,0]};
const node = (tag, text = "", className = "") => ({
  tag, text:String(text), className, children:[], style:{},
  append(...parts) { this.children.push(...parts); },
  replaceChildren(...parts) { this.children = [...parts]; },
  setAttribute() {}
});
const signed = (x, digits) => x.toFixed(digits);
const clamp = (x, min, max) => Math.min(max, Math.max(min, x));
const walk = root => [root, ...root.children.flatMap(walk)];
const allText = root => walk(root).map(n=>n.text).join(" ");
const hasClass = (n, cls) => n.className.split(/\s+/).includes(cls);
function render(record, method) {
  const root = node("div");
  drawFourModeAttribution(root, record, model, {method}, []);
  return root;
}
const result = getRecordConsensus(d, model);
assert.equal(result.agreement_status, "unanimous");
assert.equal(result.top_feature, "Budget");
assert.equal(result.method_tops.local_diffi, "Budget");
const chart = render(d, 2);
const chartRows = walk(chart).filter(n=>hasClass(n,"bar-row"));
assert.match(allText(chartRows[0]), /Budget.*0\.9000/);
assert.doesNotMatch(allText(chart), /0\.9500/);
const matrix = render(d, 0);
const budget = walk(matrix).find(n=>hasClass(n,"xai-matrix-row") && allText(n).includes("Budget"));
assert.match(allText(budget), /0\.900/);
assert.doesNotMatch(allText(matrix), /0\.950/);

const noClassic = {...d, local_diffi:null};
const unavailable = render(noClassic, 2);
assert.match(allText(unavailable), /unavailable/i);
assert.doesNotMatch(allText(unavailable), /0\.9500|0\.9000|0\.0000/);
const noVotes = render({tree_shap:[0,0,0,0,0], imbalance_diffi:d.imbalance_diffi,
  exiffi:[.7,.7,.1,0,0]}, 0);
assert.match(allText(noVotes), /unavailable/i);
assert(!walk(noVotes).some(n=>n.text === "Lead" || n.text === "#1"), "No fabricated top badge.");
""")


if __name__ == "__main__":
    unittest.main()
