"""Synthetic source-only dashboard regression: rows are tender-days, not case scores."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from tools.audit_tender_closing_clocks import report as clock_report


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "dashboard_template.html"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")


def staged_report(rows):
    """Use the real audit producer; the whole fixture has no scored tender table."""
    editions, events = [], []
    for index, (label, digest) in enumerate((("2026Q3", "a" * 64), ("2026Q4", "b" * 64))):
        stamp = "2026-11-01T00:00:00Z"
        editions.append({
            "release": label, "source_sha256": digest, "value_origin": "decoded_source_cells",
            "observed_at": stamp, "count": {"tagum_line_item_rows": len(rows), "national_records": 100},
        })
        for row_number, (bid, day, first, second) in enumerate(rows, 1):
            clock = (first, second)[index]
            events.append({
                "case_ids": {"tender": "philgeps:tender:" + bid},
                "values": {"bid_reference": bid, "closing_date": f"{day}/10/2026 {clock}".rstrip()},
                "source_release": label, "source_sha256": digest,
                "source_record_number": str(10 * row_number + index),
                "value_origin": "decoded_source_cells", "observed_at": stamp,
            })
    with TemporaryDirectory() as tmp:
        stage = Path(tmp)
        official = stage / "official"
        official.mkdir()
        (official / "provenance.json").write_text(json.dumps({
            "evidence_schema_version": 1, "files": editions,
        }), encoding="utf-8")
        (official / "source_observations.jsonl").write_text(
            "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
        return clock_report(stage)


def legacy_report():
    with TemporaryDirectory() as tmp:
        stage = Path(tmp)
        official = stage / "official"
        official.mkdir()
        (official / "provenance.json").write_text(json.dumps({"files": [{
            "release": "2026Q2", "source_sha256": "c" * 64, "count": {"tagum_line_item_rows": 1},
        }]}), encoding="utf-8")
        return clock_report(stage)


FIXTURE = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(process.argv[1], "utf8");
const packets = JSON.parse(fs.readFileSync(0, "utf8"));
const start = source.indexOf("function renderTenderClockAudit(");
const end = source.indexOf("/* ---------- END SOURCE-ONLY TENDER CLOSING-TIME AUDIT", start);
assert.ok(start >= 0 && end > start, "actual audit panel code exists");
const code = source.slice(start, end);

function element(tag, value = "", css = "") {
  const events = new Map();
  return {
    tag, textContent: String(value), className: css, children: [], hidden: false, value: "",
    attrs: new Map(), events, disabled: false,
    setAttribute(key, value) { this.attrs.set(key, String(value)); },
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = []; this.textContent = ""; this.append(...items); },
    addEventListener(key, callback) { events.set(key, callback); },
    set innerHTML(_) { assert.fail("raw source must be displayed as text, not interpreted as markup"); },
    insertAdjacentHTML() { assert.fail("source screen is text only"); },
  };
}
function freeze(obj) {
  if (obj && typeof obj === "object" && !Object.isFrozen(obj)) {
    for (const v of Object.values(obj)) freeze(v);
    Object.freeze(obj);
  }
  return obj;
}
const all = n => typeof n === "string" ? [] : [n, ...n.children.flatMap(all)];
const text = n => typeof n === "string" ? n : [n.textContent, ...n.children.map(text)].join(" ").trim();
const flat = n => text(n).replace(/\s+/g, " ");
function fixture(report) {
  const elements = new Map(), data = {};
  if (report !== undefined) data.tender_closing_clock_audit = freeze(report);
  for (const key of ["tender","award","dpwh","projects"])
    Object.defineProperty(data,key,{get(){assert.fail("source audit should not look up scored records");}});
  Object.freeze(data);
  const id = name => {
    if (!elements.has(name)) elements.set(name, element(name === "tenderClockAuditSelect" ? "select" : "div"));
    return elements.get(name);
  };
  vm.runInNewContext(code + "\nrenderTenderClockAudit();", {
    id, node: element, data,
    option(target, label, value) { const o=element("option",label); o.value=value; target.append(o); },
    number: new Intl.NumberFormat("en-PH"),
  });
  const select=id("tenderClockAuditSelect"), detail=id("tenderClockAuditDetail");
  return {select, detail, status:id("tenderClockAuditStatus"), picker:id("tenderClockAuditPicker"), id,
    choose(index) {
      const option=select.children.filter(o=>o.value)[index];
      assert.ok(option, "visible native option");
      select.value = option.value;
      select.selectedIndex = index;
      const handler = select.onchange || select.events.get("change");
      assert.equal(typeof handler, "function", "native change is connected");
      handler.call(select, {target:select});
    },
  };
}
"""


@unittest.skipUnless(NODE, "Node is required for the tender clock audit UI tests.")
class TenderClockAuditViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = [("101", 19, "09:00", "15:00"), ("101", 20, "09:00", "15:00"),
                ("102", 19, "09:00", "09:00:45"), ("103", 19, "09:00", "")]
        cls.positive = staged_report(rows)
        cls.zero = staged_report(rows[2:])
        cls.unavailable = staged_report(rows[3:])
        cls.legacy = legacy_report()

    def run_screen(self, js, *packets):
        run = subprocess.run([NODE, "-e", FIXTURE + js, str(TEMPLATE)],
                             input=json.dumps(packets), capture_output=True,
                             encoding="utf-8", timeout=20)
        self.assertEqual(run.returncode, 0, run.stderr + run.stdout)

    def test_multiple_dates_for_one_unscored_tender_keep_each_exact_citation(self):
        self.assertEqual(self.positive["coverage"]["comparable_tender_days"], 3)
        self.assertEqual([entry["bid_reference"] for entry in self.positive["leads"]], ["101", "101"])
        self.run_screen(r"""
const [report] = packets, f = fixture(report);
assert.equal(f.picker.hidden, false);
const options = f.select.children.filter(o => o.value);
assert.equal(options.length, 2);
assert.deepEqual(options.map(flat), ["Bid 101 · 2026-10-19", "Bid 101 · 2026-10-20"]);
assert.notEqual(options[0].value, options[1].value,
  "selecting two dates must not collapse to one tender case ID");
const status = flat(f.status);
assert.match(status, /2 closing-time leads/i);
assert.match(status, /1 (?:distinct |affected )*(?:bid|tender)/i);
assert.match(status, /3 comparable tender.days/i);
for (const index of [0,1,0]) {
  f.choose(index);
  const item = report.leads[index], rendered=flat(f.detail);
  const citations = all(f.detail).filter(n=>n.tag==="li");
  assert.equal(citations.length, item.observations.length);
  for (const [i,row] of item.observations.entries()) {
    const citation = flat(citations[i]);
    for (const v of [row.raw_value, row.source_release, row.source_sha256, row.observed_at]) {
      assert.ok(citation.includes(v), "source row lost or reassigned: "+v);
    }
    assert.match(citation, new RegExp("row[^0-9]{0,20}"+row.source_record_number+"(?:[^0-9]|$)", "i"));
  }
  assert.match(rendered, /signed notice/i);
  assert.match(rendered, /bulletins/i);
  assert.ok(!rendered.includes(report.leads[1-index].observations[0].raw_value), "no stale date");
  assert.doesNotMatch(rendered,/bid (102|103)|anomaly score\s*[:=]\s*\d/i);
  assert.equal(all(f.detail).filter(n=>n.tag==="a").length,0, "locators do not invent a URL");
}
""", self.positive)

    def test_absent_unavailable_and_comparable_zero_do_not_clear_any_tender(self):
        self.assertEqual(self.zero["coverage"]["comparable_tender_days"], 1)
        self.assertEqual(self.zero["leads"], [])
        self.assertEqual(self.unavailable["status"], "unavailable")
        self.assertEqual(self.unavailable["coverage"]["comparable_tender_days"], 0)
        self.assertIsNone(self.legacy["coverage"])
        self.assertEqual(self.legacy["reason"], "observation_archive_unavailable")
        self.run_screen(r"""
const [sparse, legacy, assessed] = packets;
const absent = fixture(undefined), unavailable = fixture(sparse);
const legacyUnavailable = fixture(legacy), zero = fixture(assessed);
const malformed = [
  {...sparse, coverage:{comparable_tender_days:"0"}},
  {...sparse, coverage:{comparable_tender_days:1}},
  {...sparse, coverage:{}},
  {...legacy, reason:"unknown"},
  {...legacy, reason:undefined},
].map(fixture);
for (const f of [absent,unavailable,legacyUnavailable,zero,...malformed]) {
  assert.equal(f.picker.hidden,true);
  assert.equal(f.select.children.length,0);
  assert.doesNotMatch(flat(f.status)+" "+flat(f.detail),/Bid (101|102|103)|passed|compliant/i);
}
const statuses = [absent,unavailable,legacyUnavailable,zero,malformed[0]].map(f=>flat(f.status));
assert.equal(new Set(statuses).size,5);
assert.match(statuses[0],/not included/i);
assert.match(statuses[1],/no tender.day had comparable closing clocks/i);
assert.match(statuses[2],/decoded source archive was unavailable/i);
assert.match(statuses[3],/no closing.time leads/i);
for (const f of malformed) assert.match(flat(f.status),/report format is incomplete or unsupported/i);
""", self.unavailable, self.legacy, self.zero)

    def test_valid_source_spelling_is_preserved_and_markup_is_never_rendered(self):
        self.run_screen(r"""
const [valid,bad] = packets;
const exact = "  19/10/2026 09:00  ";
valid.leads[0].observations[0].raw_value = exact;
const f=fixture(valid);
f.choose(0);
assert.ok(all(f.detail).some(n=>n.textContent===exact), "preserve original whitespace in the raw cell");
const literal = "19/10/2026 09:00 <recorded> & original";
bad.leads[0].observations[0].raw_value = literal;
const rejected=fixture(bad);
assert.equal(rejected.picker.hidden,true);
assert.equal(rejected.select.children.length,0);
assert.match(flat(rejected.status),/report format is incomplete or unsupported/i);
assert.ok(!text(rejected.detail).includes(literal), "invalid clock cells are not source evidence");
assert.equal(all(rejected.detail).filter(n=>n.tag==="recorded").length,0);
""", self.positive, self.positive)


if __name__ == "__main__":
    unittest.main()
