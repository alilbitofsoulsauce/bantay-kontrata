"""Compare literal CSV cells, not decoded display strings, in award-status screen and print."""
import json
import subprocess
import unittest

import test_award_status_context as producer
import test_award_status_context_view as view


# Use the shipped node() and decodeText() with the test DOM. The older view
# harness accepts node labels verbatim, so it cannot detect an extra decode.
def literal_harness():
    old = '  function node(tag,txt="",css=""){'
    new = '''  document.createElement = tag => makeElement(tag);
  const node = new Function("document",section("const decodeText =","const addCell =")+"\\nreturn node;")(document);
  function makeElement(tag,txt="",css=""){'''
    assert view.HARNESS.count(old) == 1
    harness = view.HARNESS.replace(old, new)
    return harness.replace('      classList:{add(', '''      set className(s){this.classes=new Set(s.split(" "));},
      classList:{add(''')


@unittest.skipUnless(view.NODE, "Node.js is required to execute the shipped dashboard renderer")
class RecordedStatusLiteralCellsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = producer.staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        arows = [
            ("00501", "00901", "80,000.00", "Cancel"),
            ("501", "901", "10.00", "Posted"),
            ("501", "901", "10.00", "&#67;ancel"),
        ]
        brows = [
            ("00501", "00901", "12&amp;3", "&amp;#67;ancel"),
            ("501", "901", "12&3", "  Note &lt;pending&gt;\r\n  second line  "),
            ("501", "901", "", "A &amp; B"),
            ("501", "901", "", "A & B"),
            ("901", "501", "90", "Cancel"),
        ]
        a = fx.source("ordinary-a.csv", *(producer.record(*r) for r in arows))
        b = fx.source("ordinary-b.csv", *(producer.record(*r) for r in brows))
        base, _ = fx.stage(fx.fixture_base(), a, "first", "2026Q4")
        stage, _ = fx.stage(base, b, "second", "2027Q1")
        cls.report = producer.audit(*producer.inputs(stage))
        cls.expected = {str(award): [] for award in (501, 901)}
        for release, original, rows in (("2026Q4", a, arows), ("2027Q1", b, brows)):
            for row_number, row in enumerate(rows, 1):
                cls.expected[str(int(row[0]))].append([release, producer.sha256(original), str(row_number), list(row)])

    def check_view(self, checks):
        data = json.dumps([self.report, self.expected], ensure_ascii=True)
        proc = subprocess.run([view.NODE, "-", str(view.ROOT / "dashboard_template.html")],
                              input=literal_harness() + "\nconst [actual,expected]=" + data + ";\n" + checks,
                              encoding="utf-8", capture_output=True, cwd=view.ROOT, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_source_categories_are_exact_independently_of_literal_rendering(self):
        counts = self.report["coverage"]
        self.assertEqual((counts["eligible_cancel_rows"], counts["eligible_posted_rows"], counts["other_bound_rows"]),
                         (2, 1, 5))
        self.assertEqual(self.report["status"], "assessed")
        for c in self.report["contexts"]:
            rows = [[o["source_release"], o["source_sha256"], o["source_record_number"],
                     [o[k] for k in ("raw_award_reference", "raw_bid_reference", "raw_contract_amount",
                                      "raw_award_notice_status")]] for o in c["observations"]]
            self.assertCountEqual(rows, self.expected[c["award_reference"]])

    def assert_literal_cells(self, surface):
        self.check_view("const surface="+json.dumps(surface)+";\n" + r"""
const f=world(actual); f.open();
assert(!f.picker.hidden,text(f.status));
for(const v of ["501","901","501"]){
  const key="philgeps:award:"+v, c=actual.contexts.find(c=>c.case_id===key); assert(c);
  f.choose(key);
  {
    if(surface==="print") { f.click(); f.before(); }
    const box=surface==="screen"?f.detail:f.id("printDossier"), items=all(box).filter(x=>x.tag==="li");
    assert.equal(items.length,expected[v].length);
    assert(text(box).includes(key)); assert(!text(box).includes(priv)); assert(!text(box).includes(prep));
    for(const [release,sha,num,cells] of expected[v]){
      const matches=items.filter(li=>text(li).includes("Edition "+release+" · Logical CSV row "+num+" ") &&
                                     text(li).includes("Source SHA-256: "+sha));
      assert.equal(matches.length,1,"exact release/file/logical row");
      const shown=all(matches[0]).filter(x=>x.tag==="strong").map(x=>x.textContent);
      assert.deepEqual(shown,cells,surface+": "+release+" logical row "+num);
      assert(!all(matches[0]).some(x=>x.tag==="pending"),"source spelling never creates markup");
    }
    if(surface==="print") f.after();
  }
}
""")

    def test_each_status_context_source_cell_remains_literal_on_screen(self):
        self.assert_literal_cells("screen")

    def test_each_status_context_source_cell_remains_literal_in_print(self):
        self.assert_literal_cells("print")

    def test_literal_lookalike_without_trigger_cannot_supply_a_context(self):
        self.check_view(r"""
const r=JSON.parse(JSON.stringify(actual));
const c=r.contexts.find(c=>c.award_reference==="501");
for(const o of c.observations)if(o.raw_award_notice_status==="Cancel")o.raw_award_notice_status="&amp;#67;ancel";
invalid(r,"entity-like status is not a literal Cancel trigger");
const absent=world(); assert.match(text(absent.status),/not included/i);neutral(absent);
""")


if __name__ == "__main__":
    unittest.main()
