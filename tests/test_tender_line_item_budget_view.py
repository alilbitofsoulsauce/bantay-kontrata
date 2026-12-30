"""Exercise private review of exact, staged Tender line budgets in the shipped JavaScript."""
import json
import subprocess
import unittest

import test_refresh_official as staging
import test_source_audit_case_return as shared
from test_tender_line_item_budget_audit import line
from tools.audit_award_ntp_chronology import report as award_report
from tools.audit_tender_line_item_budgets import report as budget_report
from tools.audit_tender_line_item_quantities import report as quantity_report


FEATURE = "tender_line_item_budget_audit"
BIG = "8" * 173
AMOUNT = "9" * 4351

JS = r"""
const p="tenderLineItemBudgetAudit",q="tenderLineItemQuantityAudit",ntp="awardNtpChronologyAudit",
 f="tender_line_item_budget_audit",quantity="tender_line_item_quantity_audit",
 t="philgeps:tender:602",a="philgeps:award:602";
panels.push(p,q,ntp);
const opts=(w,k)=>w.id(k+"Select").children.filter(e=>e.value).map(e=>e.value);
const buttons=n=>all(n).filter(e=>e.tag==="button"), key=l=>l.case_id+"|"+l.line_item_number;
function graph(obj=initial){fixture=structuredClone(obj);return world();}
function route(w,l,k=p){
 w.pick(l.case_id);
 const matches=buttons(w.id(idx+"Detail")).filter(n=>
   (k===p?/budget/i:/quantit/i).test(text(n))&&
   new RegExp("\\bline(?: item)?(?: no\\.?| number)?[\\s:#-]+"+l.line_item_number+"\\b","i").test(text(n)));
 assert.equal(matches.length,1,"exact indexed question for "+key(l));
 return w.route(text(matches[0]),k,key(l));
}
function neutral(w){
 const paper=w.before();assert(!/philgeps:|Gasket|Gauge|RESERVED_NOTE/.test(paper),"stale evidence printed");
 w.after();
}
const roles={bid_reference:/bid reference/i,line_item_number:/line item (?:number|no)/i,notice_title:/notice title/i,
 classification:/classification/i,solicitation_number:/solicitation (?:number|no)/i,item_name:/item name/i,
 unit_of_measure:/unit of measure|uom/i,quantity:/quantity/i,item_budget_php:/item budget/i};
function exact(n,l,printing=false){
 const s=text(n);assert(s.includes(l.case_id)&&!s.includes(a)&&!s.includes("RESERVED_NOTE"));
 assert.match(s,/schedule|specification/i);assert.match(s,/supplement|amendment/i);
 assert.match(s,/unit price|unit rate/i);assert.match(s,/payment/i);
 assert(!all(n).some(e=>(printing&&(e.tag==="textarea"||e.classList.contains("source-locator-save")))||
   (e.tag==="a"&&(e.getAttribute("download")!=null||/^https?:/i.test(e.href||e.getAttribute("href")||"")))),
   "no invented document link or locator in print");
 assert.equal(all(n).filter(e=>e.classList.contains("source-locator-save")).length,
   printing?0:l.observations.length,"one locator per exact physical source row, none on print");
 if(printing)assert(!buttons(n).length&&!/Back to source audit case/.test(s));
 const rows=all(n).filter(e=>e.tag==="li");assert.equal(rows.length,l.observations.length);
 for(const o of l.observations){
   const row=rows.find(e=>text(e).includes(o.source_release)&&text(e).includes(o.source_sha256)&&
     new RegExp("row[^0-9]{0,35}"+o.source_record_number+"\\b","i").test(text(e)));
   assert(row,"compare original edition and logical CSV row");
   const cells=all(row).filter(e=>e.tag==="strong");
   assert.equal(cells.length,9);
   for(const [k,re] of Object.entries(roles)){
     assert(cells.some(v=>{const sib=v.parentElement.children,i=sib.indexOf(v);
       return i>0&&re.test(text(sib[i-1]))&&v.textContent===o["raw_"+k];}),"literal field "+k);
   }
   assert.deepEqual(cells.map(v=>v.textContent).sort(),Object.keys(roles).map(k=>o["raw_"+k]).sort());
   if(o.observed_at)assert(text(row).includes(o.observed_at));
 }
}
"""


@unittest.skipUnless(shared.index.NODE, "Node.js required for shipped dashboard JavaScript")
class TenderLineItemBudgetViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)
        base = f.fixture_base()
        def row(ref, n, amount, qty, name, **edits):
            return line(ref, amount, number=n, qty=qty, **{"Item Name": name, **edits})
        gauge = ' Gauge, "blue" &amp; nickel '
        first = f.source("first.csv",
            row(" 00602 ", "1", "  ₱ 1,000.0 ", " 010.000 ", gauge),
            row("602", "2", "9007199254740992.00", "5", "Gasket &lt;2&gt;"),
            row("602", "3", "120", "3", "Quantity sibling"),
            row("603", BIG, AMOUNT + ".01", "01", "Giant"),
            row("608", "1", "8", "1", "Formatting only"),
            staging.source_fields("990", **{"Award Reference No.": "602", "Award Date": "21/10/2026",
                "Notice to Proceed Date": "19/10/2026", "Award Title": "RESERVED_NOTE"}))
        second = f.source("second.csv",
            row("602", "1", "1000.01", "10", gauge),
            row("602", "2", "9007199254740992.01", "05.0", "Gasket &lt;2&gt;"),
            row("602", "3", "120.00", "4", "Quantity sibling"),
            row("603", BIG, AMOUNT + ".02", "1", "Giant"),
            row("608", "1", "0008.00", "01", "Formatting only"))
        one, _ = f.stage(base, first, "one", "2026Q4")
        two, _ = f.stage(one, second, "two", "2026Q4")
        three, _ = f.stage(two, first, "alias", "2027Q1")
        cls.reports = {FEATURE: budget_report(three), "tender_line_item_quantity_audit": quantity_report(three),
                       "award_ntp_chronology_audit": award_report(three)}
        cls.unavailable, cls.legacy = budget_report(one), budget_report(base)
        z1, _ = f.stage(base, f.source("z1.csv", row("620", "1", "1", "1", "Same")), "z1")
        z2, _ = f.stage(z1, f.source("z2.csv", row("620", "1", "1.00", "01", "Same")), "z2")
        cls.zero = budget_report(z2)
        bad = "Alternative lot code"
        cols = [*staging.COLUMNS, bad]
        sample = {**staging.source_fields("602"), bad: "7"}
        raw = staging.csv_file(f.root / "extra.csv", cols, [sample])
        layout, _ = f.stage(two, raw, "layout", "2027Q2")
        cls.layout = budget_report(layout)
        assert [(l["case_id"], l["line_item_number"]) for l in cls.reports[FEATURE]["leads"]] == [
            ("philgeps:tender:602", "1"), ("philgeps:tender:602", "2"), ("philgeps:tender:603", BIG)]
        assert cls.reports[FEATURE]["leads"][1]["values_centavos"] == ["900719925474099200", "900719925474099201"]
        assert cls.reports["tender_line_item_quantity_audit"]["leads"][0]["line_item_number"] == "3"
        assert cls.reports["award_ntp_chronology_audit"]["leads"][0]["case_id"] == "philgeps:award:602"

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

    def test_one_case_three_questions_exact_line_print_and_return(self):
        self.check(r"""
const w=graph(),ls=initial[f].leads,qs=initial[quantity].leads;
assert(html.includes('for="tenderLineItemBudgetAuditSelect"'));
assert.deepEqual(opts(w,p).sort(),ls.map(key).sort());
assert.deepEqual(opts(w,idx).sort(),[a,t,ls[2].case_id].sort());
w.pick(t);assert.equal(buttons(w.id(idx+"Detail")).length,3,"two budgets and one quantity in one Tender");
w.pick(a);assert.equal(buttons(w.id(idx+"Detail")).length,1);assert.doesNotMatch(text(w.id(idx+"Detail")),/line.item budget/i);
for(const l of ls){
 const [origin,back]=route(w,l),d=w.id(p+"Detail");exact(d,l);
 buttons(d).find(e=>/print/i.test(text(e))).click();w.before();const paper=w.id("printDossier");exact(paper,l,true);
 for(const other of ls.filter(z=>z!==l)){
   assert(!all(paper).some(e=>e.tag==="strong"&&e.textContent===other.observations[0].raw_item_name),"sibling cells not printed");
   if(other.case_id!==l.case_id)assert(!text(paper).includes(other.case_id));
 }
 back.click();assert.strictEqual(w.document.activeElement,origin);neutral(w);
}
route(w,qs[0],q);const qd=w.id(q+"Detail");
assert.equal(all(qd).filter(e=>e.classList.contains("source-locator-save")).length,qs[0].observations.length);
assert(!/item budget \(raw cell\)/i.test(text(qd)),"quantity evidence remains its own exact eight-field scope");
""")

    def test_exact_centavos_beyond_ieee_754_and_giant_original_values(self):
        self.check(r"""
const w=graph(),ls=initial[f].leads;
for(const l of ls){
 route(w,l);const d=w.id(p+"Detail");buttons(d).find(e=>/print/i.test(text(e))).click();w.before();
 for(const n of [d,w.id("printDossier")]){
   const summary=all(n).filter(e=>!all(e).some(x=>x.tag==="li")&&all(e).every(x=>x.tag!=="strong")).map(text).join(" ");
   const clean=summary.replace(/,/g,"");
   if(l.line_item_number==="1")assert(clean.includes("1000.00")&&clean.includes("1000.01"),"exact cents on ordinary line");
   if(l.line_item_number==="2")assert(clean.includes("9007199254740992.00")&&clean.includes("9007199254740992.01"),
      "large adjacent one-cent budgets remain distinct without floating point");
   if(l.line_item_number.length>100){
     const cells=all(n).filter(e=>e.tag==="strong").map(e=>e.textContent);
     assert(cells.includes("9".repeat(4351)+".01")&&cells.includes("9".repeat(4351)+".02"));
     assert(clean.includes("9".repeat(4351)+".01")&&clean.includes("9".repeat(4351)+".02"),"unrounded long peso summary");
     assert(!/Infinity|\bNaN\b/.test(text(n)));
   }
 }
 w.after();
}
""")

    def test_missing_unknown_layout_assessed_zero_and_public_demo(self):
        self.check(r"""
const seen=[];
for(const report of [undefined,initial.legacy,initial.one,initial.zero]){
 const w=graph(report?{[f]:report}:{});assert.deepEqual(opts(w,p),[]);assert.deepEqual(opts(w,idx),[]);
 assert(!text(w.id(p+"Detail")));neutral(w);seen.push(text(w.id(p+"Status")));
}
assert.match(seen[0],/not included/i);assert.match(seen[1],/unavailable/i);
assert.match(seen[2],/unavailable|no .{0,70}assess|not assess/i);
assert.match(seen[3],/assess/i);assert.notEqual(seen[2],seen[3],"unassessed is not assessed-zero");
const h=graph({[f]:initial.layout});assert(!opts(h,p).some(v=>v.startsWith(t+"|")));
assert.deepEqual(opts(h,p),initial.layout.leads.map(key));assert.match(text(h.id(p+"Status")),/head(?:er|ing)/i);
""", {"legacy": self.legacy, "one": self.unavailable, "zero": self.zero, "layout": self.layout})
        self.check(r"""
const w=graph();assert.deepEqual(opts(w,p),[]);assert.deepEqual(opts(w,idx),[]);
w.open(p,true);w.choose(p,t+"|1");assert(!text(w.id(p+"Detail")));neutral(w);
""", demo=True)

    def test_malformed_budget_report_withholds_only_budget_route(self):
        self.check(r"""
const first=r=>r.leads[0],obs=r=>first(r).observations;
const bad=[
 r=>first(r).field="approved_budget_php",r=>first(r).status="budget_transferred",r=>first(r).case_id=a,
 r=>first(r).line_item_number="01",r=>first(r).values_centavos.reverse(),r=>first(r).values_centavos[0]=100000,
 r=>first(r).values_centavos[0]="0100000",r=>first(r).values_centavos[1]=first(r).values_centavos[0],
 r=>obs(r)[0].raw_item_budget_php="12₱5.00",r=>obs(r)[0].raw_item_budget_php="1,00.00",
 r=>obs(r)[0].raw_item_budget_php="0.001",r=>obs(r)[0].raw_item_budget_php="0",
 r=>obs(r)[0].raw_item_budget_php="1e3",r=>obs(r)[0].raw_line_item_number="2",r=>obs(r)[0].raw_bid_reference="604",
 r=>obs(r)[0].raw_quantity="10.000000000000001",r=>obs(r)[0].raw_quantity="1e1",r=>obs(r)[0].raw_unit_of_measure="Piece",
 r=>obs(r).forEach(o=>o.raw_unit_of_measure="lot"),r=>obs(r).forEach(o=>o.raw_item_name="N/A"),
 r=>obs(r).forEach(o=>o.raw_solicitation_number=" "),r=>obs(r).forEach(o=>o.raw_item_name="bad\ufffd"),
 r=>delete obs(r)[0].raw_quantity,r=>obs(r)[0].source_record_number="02",r=>obs(r)[0].source_release="2026Q5",
 r=>obs(r)[0].source_sha256="0".repeat(63),r=>obs(r)[0].observed_at="2026-02-29T12:00:00Z",
 r=>obs(r).push(structuredClone(obs(r)[0])),r=>first(r).observations=obs(r).filter(o=>o.source_release!=="2027Q1"),
 r=>{const o=obs(r).find(o=>o.source_release==="2027Q1");o.raw_item_budget_php=o.raw_item_budget_php.trim();},
 r=>{const o=obs(r)[0],s=r.leads[1].observations.find(x=>x.source_sha256===o.source_sha256&&x.source_release===o.source_release);
      s.source_record_number=o.source_record_number;},
 r=>r.leads.push(structuredClone(first(r))),r=>r.coverage.decoded_rows--,r=>r.coverage.flagged_tenders--,
 r=>r.coverage.unassessed_line_item_pairs++,r=>r.coverage.source_rows=2**53,r=>r.schema_version=true,
 r=>r.status="unavailable",r=>r.reason="observation_archive_unavailable"
];
for(const [i,mutate] of bad.entries()){
 const doc=structuredClone(initial[f]);mutate(doc);const w=graph({...initial,[f]:doc});
 assert.deepEqual(opts(w,p),[],"invalid report "+i);assert.deepEqual(opts(w,idx).sort(),[t,a].sort());
 w.pick(t);assert.equal(buttons(w.id(idx+"Detail")).length,1);assert.match(text(w.id(idx+"Detail")),/quantit/i);
 assert(!text(w.id(p+"Detail")));neutral(w);
}
""")

    def test_print_neutral_after_line_tab_report_snapshot_return_or_clear(self):
        self.check(r"""
const [one,two]=initial[f].leads;
for(const why of ["clear","sibling","different-tender","collapse","return","tab","snapshot","report","centavos","raw","rerender"]){
 const w=graph(),[,back]=route(w,one),d=w.id(p+"Detail");
 buttons(d).find(e=>/print/i.test(text(e))).click();assert(w.before().includes(one.case_id),why);
 if(why==="clear")w.choose(p,"");if(why==="sibling")w.choose(p,key(two));
 if(why==="different-tender")w.choose(p,key(initial[f].leads[2]));if(why==="collapse")w.open(p,false);
 if(why==="return")back.click();if(why==="tab")w.tab(1);if(why==="snapshot")w.data.snapshot_id="2".repeat(64);
 if(why==="report")w.data[f]=structuredClone(w.data[f]);if(why==="centavos")w.data[f].leads[0].values_centavos.reverse();
 if(why==="raw")w.data[f].leads[0].observations[0].raw_item_budget_php="0";if(why==="rerender")w.render(p);
 neutral(w);
}
const w=graph();const [orig,stale]=route(w,one),[next,keep]=route(w,two);assert.notStrictEqual(orig,next);
const focus=w.document.activeElement;stale.click();assert.strictEqual(w.document.activeElement,focus);
assert.equal(w.id(p+"Select").value,key(two));keep.click();assert.strictEqual(w.document.activeElement,next);neutral(w);
""")


if __name__ == "__main__":
    unittest.main()
