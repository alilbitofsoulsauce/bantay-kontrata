"""Private Tender same-row budget review: staged observations through the shipped JS."""
import json
import subprocess
import unittest

import test_refresh_official as staging
import test_source_audit_case_return as shared
from test_tender_line_item_notice_budget_audit import line
from tools.audit_award_ntp_chronology import report as award_report
from tools.audit_tender_line_item_budgets import report as budget_report
from tools.audit_tender_line_item_notice_budgets import report as notice_report
from tools.audit_tender_line_item_quantities import report as quantity_report


FEATURE = "tender_line_item_notice_budget_audit"
GIANT = "9" * 4351
BIG_LINE = "7" * 113

JS = r"""
const p="tenderLineItemNoticeBudgetAudit",b="tenderLineItemBudgetAudit",q="tenderLineItemQuantityAudit",
 n="awardNtpChronologyAudit",f="tender_line_item_notice_budget_audit",t="philgeps:tender:602",a="philgeps:award:602",
 budget="tender_line_item_budget_audit",quantity="tender_line_item_quantity_audit";
panels.push(p,b,q,n);
const graph=(d=initial)=>{fixture=structuredClone(d);return world();},
 opts=(w,k)=>w.id(k+"Select").children.filter(e=>e.value).map(e=>e.value),
 btn=e=>all(e).filter(v=>v.tag==="button"), key=l=>l.case_id+"|"+l.line_item_number,
 print=w=>btn(w.id(p+"Detail")).find(e=>/print/i.test(text(e))).click();
function route(w,l){
 w.pick(l.case_id);
 const match=btn(w.id(idx+"Detail")).filter(e=>/item budget above notice ABC/i.test(text(e))&&
   new RegExp("\\bline(?: item)?(?: no\\.?| number)?[\\s:#-]+"+l.line_item_number+"\\b","i").test(text(e)));
 assert.equal(match.length,1,"one matching same-row question for "+key(l));
 return w.route(text(match[0]),p,key(l));
}
function neutral(w){
 const s=w.before();assert.doesNotMatch(s,/philgeps:|Needle|Sleeve|PRIVATE_AWARD_MARKER|Giant/);w.after();
}
const labels={bid_reference:/bid reference/i,line_item_number:/line item (?:no|number)/i,
 notice_title:/notice title/i,classification:/classification/i,solicitation_number:/solicitation (?:no|number)/i,
 item_name:/item name/i,unit_of_measure:/unit of measure|uom/i,quantity:/quantity/i,
 item_budget_php:/item budget/i,approved_budget_php:/notice.{0,24}ABC|approved budget/i};
function verify(node,l,paper=false){
 const s=text(node);assert(s.includes(l.case_id)&&!s.includes(a)&&!s.includes("PRIVATE_AWARD_MARKER"));
 assert.match(s,/unit price|unit rate/i);assert.match(s,/amendment|addend|supplement/i);assert.match(s,/payment/i);
 assert(!all(node).some(e=>(paper&&(e.classList.contains("source-locator-save")||e.tag==="textarea"))||
  (e.tag==="a"&&(e.getAttribute("download")!=null||/^https?:/i.test(e.href||e.getAttribute("href")||"")))),
  "no invented document link or locator in print");
 assert.equal(all(node).filter(e=>e.classList.contains("source-locator-save")).length,
   paper?0:l.observations.length,"one locator per exact historical source row, none on print");
 if(paper)assert(!btn(node).length&&!/Back to source audit case/.test(s));
 const rows=all(node).filter(e=>e.tag==="li");assert.equal(rows.length,l.observations.length);
 for(const o of l.observations){
  const row=rows.find(e=>text(e).includes(o.source_release)&&text(e).includes(o.source_sha256)&&
   new RegExp("row[^0-9]{0,35}"+o.source_record_number+"\\b","i").test(text(e)));
  assert(row,"full digest, release and logical record for every observation");
  if(o.observed_at)assert(text(row).includes(o.observed_at));
  const cells=all(row).filter(e=>e.tag==="strong");
  assert.equal(cells.length,10,"only the ten original cells, separately labeled");
  const pesos=c=>{const s=c.padStart(3,"0");return s.slice(0,-2)+"."+s.slice(-2);};
  const normalized=all(row).filter(e=>e.tag==="p"&&!all(e).some(v=>v.tag==="strong"))
    .map(e=>text(e).replace(/,/g,"")).join(" ");
  assert(normalized.includes("Item Budget: PHP "+pesos(o.item_budget_centavos))&&
    normalized.includes("Notice ABC: PHP "+pesos(o.approved_budget_centavos)),"exact per-row monetary roles and cents");
  for(const [k,label] of Object.entries(labels)){
   assert(cells.some(v=>{const sib=v.parentElement.children,i=sib.indexOf(v);
    return i>0&&label.test(text(sib[i-1]))&&v.textContent===o["raw_"+k];}),"literal row/cell role "+k);
  }
 }
}
"""


@unittest.skipUnless(shared.index.NODE, "Node.js required for shipped dashboard JavaScript")
class TenderLineItemNoticeBudgetViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)
        base = f.fixture_base()

        def row(ref, number, item, abc, qty, name):
            return line(ref, item, abc, number, **{"Quantity": qty, "Item Name": name})

        needle = ' Needle, "red" &amp; blue '
        a = f.source("first.csv",
            {**row("602", "1", "999", "100", "1", "Foreign"), "Procuring Entity (PE)": "ANOTHER ENTITY",
             "Notice Title": "foreign\r\nmultiline"},
            row(" 000602 ", "1", " ₱ 1,000.01 ", "₱1,000.00", " 010.00 ", needle),
            row("602", "2", "1200.10", "1000.00", "3", "Sleeve"),
            row("603", BIG_LINE, "1" + "0" * 4351, GIANT + ".99", "1", "Giant"),
            staging.source_fields("990", **{"Award Reference No.": "602", "Award Date": "21/10/2026",
                "Notice to Proceed Date": "19/10/2026", "Award Title": "PRIVATE_AWARD_MARKER"}))
        two = f.source("second.csv",
            row("602", "1", "1000.02", "1000.00", "10", needle),
            row("602", "2", "1201.20", "1000.00", "4", "Sleeve"))
        later = f.source("below.csv", row("602", "1", "999", "1000", "10", needle))
        stage_a, _ = f.stage(base, a, "one", "2026Q4")
        stage_b, _ = f.stage(stage_a, two, "two", "2027Q1")
        stage_c, _ = f.stage(stage_b, later, "below", "2027Q2")
        stage_alias, _ = f.stage(stage_c, a, "alias", "2027Q3")
        cls.one, cls.before_alias = notice_report(stage_a), notice_report(stage_c)
        cls.reports = {FEATURE: notice_report(stage_alias), "tender_line_item_budget_audit": budget_report(stage_alias),
                       "tender_line_item_quantity_audit": quantity_report(stage_alias),
                       "award_ntp_chronology_audit": award_report(stage_alias)}
        cls.legacy = notice_report(base)
        empty, _ = f.stage(base, f.source("empty.csv", line("620", "10", "")), "empty")
        zero, _ = f.stage(base, f.source("equal.csv", line("621", "10.00", "10")), "zero")
        cls.unknown, cls.zero = notice_report(empty), notice_report(zero)
        cls.assert_staged_cases()

    @classmethod
    def assert_staged_cases(cls):
        doc = cls.reports[FEATURE]
        t = "philgeps:tender:602"
        assert [(l["case_id"], l["line_item_number"]) for l in doc["leads"]] == [
            (t, "1"), (t, "2"), ("philgeps:tender:603", BIG_LINE)]
        assert [l["line_item_number"] for l in cls.reports["tender_line_item_budget_audit"]["leads"]] == ["1"]
        assert [l["line_item_number"] for l in cls.reports["tender_line_item_quantity_audit"]["leads"]] == ["2"]
        assert cls.reports["award_ntp_chronology_audit"]["leads"][0]["case_id"] == "philgeps:award:602"
        assert [(o["source_release"], o["source_record_number"]) for o in doc["leads"][0]["observations"]] == [
            ("2026Q4", "2"), ("2027Q1", "1"), ("2027Q3", "2")]
        assert doc["coverage"]["flagged_line_item_files"] == cls.before_alias["coverage"]["flagged_line_item_files"] == 5
        assert cls.one["coverage"]["flagged_line_item_files"] == 3

    def check(self, script, data=None, *, demo=False):
        harness = shared.HARNESS.replace("textContent:String(txt)",
            'textContent:String(txt).replaceAll("&lt;","<").replaceAll("&gt;",">").replaceAll("&amp;","&")')
        if demo:
            harness = harness.replace("publicReviewDemo:false", "publicReviewDemo:true")
        program = "const initial=" + json.dumps(self.reports if data is None else data) + ";let fixture;\n"
        proc = subprocess.run([shared.index.NODE, "-", str(shared.index.ROOT / "dashboard_template.html")],
                              input=program + harness + JS + script, cwd=shared.index.ROOT,
                              encoding="utf8", capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_same_row_question_is_distinct_from_cross_edition_budget_quantity_and_award(self):
        self.check(r"""
const w=graph(),ls=initial[f].leads;
assert(html.includes('for="tenderLineItemNoticeBudgetAuditSelect"'));
assert.deepEqual(opts(w,p).sort(),ls.map(key).sort());
assert.deepEqual(opts(w,idx).sort(),[a,t,ls[2].case_id].sort());
w.pick(t);assert.equal(btn(w.id(idx+"Detail")).length,4,"two same-row lines, one budget-change and one quantity-change");
w.pick(a);assert.equal(btn(w.id(idx+"Detail")).length,1);assert.doesNotMatch(text(w.id(idx+"Detail")),/item budget above/i);
for(const l of ls){
 const [origin,back]=route(w,l);verify(w.id(p+"Detail"),l);
 print(w);w.before();const paper=w.id("printDossier");verify(paper,l,true);
 for(const other of ls.filter(o=>o!==l))assert(!all(paper).some(e=>e.tag==="strong"&&e.textContent===other.observations[0].raw_item_name));
 back.click();assert.strictEqual(w.document.activeElement,origin);neutral(w);
}
for(const [panel,keyName,label] of [[b,budget,/budget/i],[q,quantity,/quantit/i]]){
 const l=initial[keyName].leads[0];w.pick(t);
 const start=btn(w.id(idx+"Detail")).find(e=>label.test(text(e))&&!/above notice ABC/i.test(text(e)));
 assert(start);w.route(text(start),panel,key(l));
 assert(!all(w.id(panel+"Detail")).some(e=>e.tag==="strong"&&e.textContent==="₱1,000.00"),
  "ABC is not evidence on the cross-edition question");
}
""")

    def test_single_file_alias_historical_and_extreme_centavo_roles(self):
        self.check(r"""
for(const doc of [initial.one,initial.prior,initial.alias]){
 const w=graph({[f]:doc});
 assert.deepEqual(opts(w,p).sort(),doc.leads.map(key).sort());
 for(const l of doc.leads){
  route(w,l);verify(w.id(p+"Detail"),l);
  if(l.line_item_number==="1"){
   const d=text(w.id(p+"Detail"));assert(!d.includes("2027Q2"),"later below-ABC file is not a prior positive");
   const cells=all(w.id(p+"Detail")).filter(e=>e.tag==="strong");
   assert(!cells.some(e=>e.textContent==="999"));
  }
  if(l.line_item_number.length>100){
   print(w);w.before();
   for(const n of [w.id(p+"Detail"),w.id("printDossier")]){
    const str=text(n).replace(/,/g,"");assert(!/Infinity|\bNaN\b/.test(str));
    assert(str.includes("1"+"0".repeat(4351))&&str.includes("9".repeat(4351)+".99"),"giant adjacent cents preserved");
   }w.after();
  }
 }
}
""", {"one": self.one, "prior": self.before_alias, "alias": self.reports[FEATURE]})

    def test_unavailable_is_not_an_assessed_zero_and_public_demo_shows_no_private_rows(self):
        self.check(r"""
const notes=[];
for(const doc of [undefined,initial.legacy,initial.unknown,initial.zero]){
 const w=graph(doc?{[f]:doc}:{});
 assert.deepEqual(opts(w,p),[]);assert.deepEqual(opts(w,idx),[]);assert(!text(w.id(p+"Detail")));
 notes.push(text(w.id(p+"Status")));neutral(w);
}
assert.match(notes[0],/not included/i);assert.match(notes[1],/unavailable/i);
assert.match(notes[2],/no .{0,80}assess|not assess|unavailable/i);assert.match(notes[3],/assess/i);
assert.notEqual(notes[2],notes[3]);
""", {"legacy": self.legacy, "unknown": self.unknown, "zero": self.zero})
        self.check(r"""
const w=graph();assert.deepEqual(opts(w,p),[]);assert.deepEqual(opts(w,idx),[]);
w.open(p,true);w.choose(p,t+"|1");assert(!text(w.id(p+"Detail")));neutral(w);
""", demo=True)

    def test_invalid_reports_do_not_remove_independent_valid_review_questions(self):
        self.check(r"""
const lead=r=>r.leads[0],obs=r=>lead(r).observations,one=r=>obs(r)[0];
const bad=[
 r=>r.schema_version=true,r=>r.status="unavailable",r=>r.reason="observation_archive_unavailable",
 r=>lead(r).case_id=a,r=>lead(r).status="overspending",r=>lead(r).line_item_number="01",
 r=>r.leads.push(structuredClone(lead(r))),r=>lead(r).observations=[],r=>obs(r).push(structuredClone(one(r))),
 r=>one(r).source_record_number="02",r=>one(r).source_sha256="a".repeat(63),r=>one(r).source_release="2027Q0",
 r=>one(r).observed_at="2027-02-29T01:02:03Z",r=>one(r).raw_bid_reference="603",
 r=>one(r).raw_line_item_number="2",r=>one(r).raw_item_budget_php="1,00.01",
 r=>one(r).raw_approved_budget_php="1e3",r=>one(r).approved_budget_centavos=100000,
 r=>one(r).item_budget_centavos="0100001",r=>delete one(r).raw_approved_budget_php,
 r=>{for(const o of obs(r)){o.raw_item_budget_php=o.raw_approved_budget_php;o.item_budget_centavos=o.approved_budget_centavos;}},
 r=>{for(const o of obs(r)){o.raw_item_budget_php="0.01";o.item_budget_centavos="1";}},
 r=>{const o=obs(r).find(x=>x.source_release==="2027Q3");o.raw_bid_reference=o.raw_bid_reference.trim();},
 r=>{r.leads[1].observations.find(x=>x.source_release==="2027Q3").source_record_number="2";},
 r=>{for(const o of r.leads[1].observations.filter(x=>x.source_sha256===one(r).source_sha256)){
  o.raw_approved_budget_php="999";o.approved_budget_centavos="99900";}},
 r=>lead(r).observations=obs(r).filter(o=>o.source_release!=="2027Q3"),
 r=>r.coverage.flagged_line_item_files--,r=>r.coverage.flagged_tenders--,
 r=>r.coverage.flagged_line_item_pairs++,r=>r.coverage.ambiguous_line_item_files++,r=>r.coverage.decoded_rows--,
 r=>r.coverage.bound_line_item_files=Number.MAX_SAFE_INTEGER+1
];
for(const [i,mutate] of bad.entries()){
 const doc=structuredClone(initial[f]);mutate(doc);const w=graph({...initial,[f]:doc});
 assert.deepEqual(opts(w,p),[],"malformed same-row report "+i);assert.deepEqual(opts(w,idx).sort(),[t,a].sort());
 w.pick(t);assert.equal(btn(w.id(idx+"Detail")).length,2,"separate cross-edition questions "+i);
 assert(!text(w.id(p+"Detail")));neutral(w);
}
""")

    def test_line_return_print_cannot_reuse_changed_selection_snapshot_or_report(self):
        self.check(r"""
const [one,two,third]=initial[f].leads;
for(const why of ["line","tender","clear","collapse","tab","snapshot","replace","raw","cents","rerender","return"]){
 const w=graph(),[,back]=route(w,one);print(w);assert(w.before().includes(one.case_id),why);
 if(why==="line")w.choose(p,key(two));if(why==="tender")w.choose(p,key(third));if(why==="clear")w.choose(p,"");
 if(why==="collapse")w.open(p,false);if(why==="tab")w.tab(1);if(why==="snapshot")w.data.snapshot_id="2".repeat(64);
 if(why==="replace")w.data[f]=structuredClone(w.data[f]);if(why==="rerender")w.render(p);if(why==="return")back.click();
 if(why==="raw")w.data[f].leads[0].observations[0].raw_approved_budget_php="0";
 if(why==="cents")w.data[f].leads[0].observations[0].item_budget_centavos="0";
 neutral(w);
}
const w=graph(),[first,stale]=route(w,one),[another,back]=route(w,two);assert.notStrictEqual(first,another);
const focus=w.document.activeElement;stale.click();assert.strictEqual(focus,w.document.activeElement);
assert.equal(w.id(p+"Select").value,key(two));back.click();assert.strictEqual(w.document.activeElement,another);neutral(w);
""")


if __name__ == "__main__":
    unittest.main()
