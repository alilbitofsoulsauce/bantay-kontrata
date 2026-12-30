"""Verify metadata-only downloads for the exact displayed, numbered budget comparison."""
import json
import subprocess
import unittest

import test_awardee_name_locator_view as connected
import test_refresh_official as staging
from source_observations import sha256
from source_row_verifier import verify_source_row
from test_tender_line_item_budget_audit import FIELDS, line
from test_tender_line_item_budget_locator_verifier import original_cells
from tools.audit_award_ntp_chronology import report as ntp_report
from tools.audit_tender_line_item_quantities import report as quantity_report
from tools.audit_tender_line_item_budgets import report

AUDIT = "tender_line_item_budget_audit"
CASE = "philgeps:tender:701"
SNAP = "f5" * 32
BIG_LINE, BIG_AMOUNT = "9"*173, "7"*4351
NODE, ROOT = connected.downloads.shared.index.NODE, connected.downloads.shared.index.ROOT
_BASE = 'const feature="awardee_name_conflict_audit",panel="awardeeNameConflictAudit";'
assert connected.HARNESS.count(_BASE) == 1
HARNESS = connected.HARNESS.replace(_BASE, '''
const feature="tender_line_item_budget_audit",panel="tenderLineItemBudgetAudit",ntp="awardNtpChronologyAudit";
const q="tenderLineItemQuantityAudit";
panels.push(ntp,q);
''').replace("fixture={snapshot_id:snap};", "fixture={snapshot_id:snap,...spec.siblings};") + r"""
const routeKey=l=>l.case_id+"|"+l.line_item_number;
function follow(w,l){
 w.pick(l.case_id);
 const label=all(w.id(idx+"Detail")).find(e=>e.tag==="button"&&/budget/i.test(text(e))&&
     new RegExp("\\bline\\s+"+l.line_item_number+"\\b","i").test(text(e)));
 assert(label,"indexed question for "+routeKey(l));return w.route(text(label),panel,routeKey(l));
}
function assertBody(body,loc){
 equalBody(body,loc);
 assert.equal(body,JSON.stringify(JSON.parse(body),null,2)+"\n","pretty printed JSON with final newline");
 assert.doesNotMatch(body,/PRIVATE_MARKER|Pump|&amp;|&lt;|Imported:|observed_at|raw_|https?:|\.csv/);
}
function fileName(l){return "bantay-tender-line-budget-"+l.source_release+"-"+l.source_sha256+
 (l.source_record_number.length<=32?"-row-"+l.source_record_number:"")+".json";}
function fieldSet(w){
 return all(w.id("evidence")).filter(e=>e.classList.contains("source-locator-json"));
}
"""


@unittest.skipUnless(NODE, "Node required for shipped source locator controls")
class TenderLineItemBudgetLocatorViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)
        # Same edition, Tender, line and logical row 2 in two *different*
        # originals; a later alias of the first adds a citation, not a third file.
        # A foreign multiline record precedes the selected logical rows. Line
        # three is a real quantity-only lead, not another budget comparison.
        def national():
            return line("701", "77", **{"Procuring Entity (PE)": "OTHER BUYER",
                                        "Notice Title": "outside\r\nbuyer"})

        def cable(raw):
            return line("701", raw, number="2", qty="4", **{"Item Name": 'Cable &amp; "alpha"'})

        def giant(raw):
            return line("701", raw, number=BIG_LINE, qty="0.01", **{"Item Name": "Long hose"})

        a = f.source("original-a.csv", national(), line(" 000701 ", " \t\u20b1 1,000.00 ", qty="01.50"),
                     cable("9007199254740992.00"), giant(BIG_AMOUNT+".01"),
                     line("701", "51.00", number="3", qty="7", **{"Item Name": "SIBLING_Q"}),
                     line("905", "1", **{"Award Reference No.": "701", "Award Date": "23/10/2026",
                        "Notice to Proceed Date": "20/10/2026", "Award Title": "PRIVATE_MARKER"}))
        b = f.source("original-b.csv", national(), line("701", "1000.01", qty="1.5000"),
                     cable("9007199254740992.01"), giant(BIG_AMOUNT+".02"),
                     line("701", "0051", number="3", qty="8", **{"Item Name": "SIBLING_Q"}))
        cls.stage = f.fixture_base()
        cls.expected, cls.originals = [], {sha256(a): a, sha256(b): b}
        for i, (original, release) in enumerate([(a, "2026Q4"), (b, "2026Q4"), (a, "2027Q1")]):
            cls.stage, _ = f.stage(cls.stage, original, "save-" + str(i), release)
            for ordinal, number in [(2, "1"), (3, "2"), (4, BIG_LINE)]:
                cls.expected.append(dict(schema_version=1, source_system="philgeps_quarterly",
                    audit=AUDIT, case_id=CASE, selection_key=CASE+"|"+number, line_item_number=number,
                    source_release=release, source_sha256=sha256(original), source_record_number=str(ordinal),
                    fields=list(FIELDS), dashboard_snapshot_id=SNAP))
        cls.packet, cls.ntp, cls.q = report(cls.stage), ntp_report(cls.stage), quantity_report(cls.stage)
        assert [(l["case_id"], l["line_item_number"]) for l in cls.q["leads"]] == [(CASE, "3")]
        assert [(l["case_id"], l["line_item_number"]) for l in cls.packet["leads"]] == [
            (CASE, "1"), (CASE, "2"), (CASE, BIG_LINE)]
        assert [l["case_id"] for l in cls.ntp["leads"]] == ["philgeps:award:701"]

    def check(self, script, template=None):
        data = json.dumps([self.packet, self.expected, self.ntp, self.q, SNAP])
        js = "const [packet,expected,award,qty,snap]=" + data + ";\n" + HARNESS + script
        p = subprocess.run([NODE, "-", str(template or ROOT / "dashboard_template.html")], input=js,
                           cwd=ROOT, encoding="utf8", capture_output=True, timeout=50)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def test_each_budget_download_returns_exact_nine_original_cells(self):
        got = json.loads(self.check(r"""
const w=view(),actual=[],names=new Set();
for(const l of packet.leads){
 follow(w,l);assert.equal(saves(w.detail).length,3);assert.equal(fields(w.detail).length,0);
 for(const loc of expected.filter(e=>e.selection_key===routeKey(l))){
  const item=row(w,loc),[button]=saves(item);
  assert.equal(w.downloads.length,actual.length,"opening a row must not export");
  assert(button&&button.tag==="button"&&button.type==="button");button.click();
  assert.equal(w.downloads.length,actual.length+1);const dl=w.downloads.at(-1),[f]=fields(item);
  assertBody(dl.body,loc);assert.equal(dl.name,fileName(loc));assert(dl.name.length<132);
  assert.equal(dl.type,"application/json");assert(f.readOnly&&f.tag==="textarea");assert.equal(f.value,dl.body);
  assert(!dl.body.includes("7".repeat(4351)),"raw budget must not be exported");
  for(const e of [f,button]){
   const label=e.getAttribute("aria-label");
   for(const term of ["Tender 701",loc.line_item_number,loc.source_release,loc.source_sha256,
                      "logical row "+loc.source_record_number])assert(label.toLowerCase().includes(term.toLowerCase()),label);
   assert(!names.has(label),"distinct accessible citation labels");names.add(label);
  }
  actual.push(JSON.parse(dl.body));
 }
}
assert.equal(new Set(w.downloads.map(x=>x.name)).size,9);w.flush();
assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());process.stdout.write(JSON.stringify(actual));
"""))
        self.assertCountEqual(got, self.expected)
        for loc in got:
            digest, n = loc["source_sha256"], int(loc["source_record_number"])
            original = self.originals[digest]
            cells = original_cells(original, n)
            self.assertEqual(list(cells), loc["fields"])
            self.assertEqual(verify_source_row(self.stage, original, loc),
                             dict(schema_version=1, status="matched", cells=cells))
            other = next(path for h, path in self.originals.items() if h != digest)
            self.assertEqual(verify_source_row(self.stage, other, loc), dict(schema_version=1, status="mismatch"))
            sibling = {**loc, "source_record_number": "3" if n == 2 else "2"}
            self.assertEqual(verify_source_row(self.stage, original, sibling), dict(schema_version=1, status="mismatch"))

    def test_denied_or_unsupported_download_does_not_survive_navigation(self):
        self.check(r"""
const base=expected[0];
for(const [mode,why] of [["blocked","sibling"],["unsupported","clear"],["blocked","collapse"],
  ["unsupported","tab"],["blocked","return"],["unsupported","away-back"],["blocked","render-back"]]){
 const loc={...base};delete loc.dashboard_snapshot_id;
 const w=view(packet,{download:mode,snapshot:"invalid"});const [,back]=follow(w,loc);
 const item=row(w,loc),[button]=saves(item);button.click();
 const [f]=fields(item);assert(f&&f.tag==="textarea"&&f.readOnly);assertBody(f.value,loc);
 f.focus();assert.strictEqual(w.document.activeElement,f);assert.match(text(item),/download unavailable/i);
 const n=w.attempts.length;
 if(why==="sibling")w.choose(panel,routeKey(expected[1]));
 if(why==="clear")w.choose(panel,"");
 if(why==="collapse"){w.open(panel,false);w.open(panel,true);}
 if(why==="tab"){w.tab(1);w.tab(0);}
 if(why==="return")back.click();
 if(why==="away-back"){w.choose(panel,routeKey(expected[1]));w.choose(panel,routeKey(base));}
 if(why==="render-back"){w.render(panel);w.show(routeKey(base));}
 assert(!f.isConnected,why);assert.equal(fieldSet(w).length,0,why);button.click();
 assert.equal(w.attempts.length,n,why);assert.equal(w.downloads.length,0,why);
 w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
}
""")

    def test_visible_row_route_and_physical_selection_must_remain_exact(self):
        self.check(r"""
const base=expected[0];
const tweaks=["caption","report","snapshot","snapshot-line","summary","qualifier","case","hidden",
 "disconnected","button-moved","row-order","edition-row","digest","import","observation-replaced","literal-changed"];
for(let i=0;i<9;i++)tweaks.push("value-"+i,"role-"+i);
for(const why of tweaks){
 const w=view();const [,back]=follow(w,base),item=row(w,base),[button]=saves(item);button.click();
 assert.equal(w.downloads.length,1,why);assert.equal(fields(item).length,1,why);
 const pick=w.id(panel+"Select"),route=pick.sourceIndexRoutes.find(r=>r.value===routeKey(base));
 const lead=w.data[feature].leads.find(l=>routeKey(l)===routeKey(base));
 const oi=lead.observations.findIndex(o=>o.source_release===base.source_release&&o.source_sha256===base.source_sha256);
 const para=back.parentElement,caption=all(para).find(e=>e.tag==="span"&&e.textContent.includes(base.case_id));
 assert(caption&&para.textContent.includes("Back to source audit case"));
 const findP=(n,re)=>all(n).find(e=>e.tag==="p"&&re.test(e.textContent));
 if(why==="caption")caption.textContent=caption.textContent.replace("Line 1","Line 2");
 if(why==="report")w.data[feature]=structuredClone(w.data[feature]);
 if(why==="snapshot")w.data.snapshot_id="0".repeat(64);
 if(why==="snapshot-line")findP(w.detail,/^Snapshot:/).textContent+="0";
 if(why==="summary")findP(w.detail,/^Recorded item budgets:/).textContent+="!";
 if(why==="qualifier")route.qualifier="2";
 if(why==="case")route.caseId="philgeps:award:701";
 if(why==="hidden")w.id("evidence").hidden=true;
 if(why==="disconnected")pick.remove();
 if(why==="button-moved")row(w,expected[3]).append(button);
 if(why==="row-order"){const list=item.parentElement;
   if(list.children.at(-1)===item)list.append(list.children[0]);else list.append(item);}
 if(why==="edition-row")findP(item,/Logical CSV row/).textContent+="9";
 if(why==="digest")findP(item,/Source SHA-256/).textContent+="0";
 if(why==="import")findP(item,/Imported:|Import time/).textContent+="1";
 if(why==="observation-replaced")lead.observations[oi]=structuredClone(lead.observations[oi]);
 if(why==="literal-changed")lead.observations[oi].raw_item_budget_php+=" ";
 if(why.startsWith("value-"))all(item).filter(e=>e.tag==="strong")[+why.at(-1)].textContent+="X";
 if(why.startsWith("role-"))all(item).filter(e=>e.tag==="p"&&/\(raw cell\)/.test(e.textContent))[+why.at(-1)].textContent+="!";
 button.click();assert.equal(w.downloads.length,1,why);assert.equal(fields(item).length,0,why);
 assert.equal(w.urls.size,1,why);
}
""")

    def test_print_demo_and_sibling_routes_never_export_budget_json(self):
        self.check(r"""
const base=expected[0];
for(const [r,spec] of [[null,{}],[packet,{demo:true}],[packet,{demo:undefined}]]){
 const w=view(r,spec);w.show(routeKey(base));assert(!saves(w.detail).length&&!fieldSet(w).length);
 assert.equal(w.urls.size,0);
}
const w=view(packet,{siblings:{award_ntp_chronology_audit:award,tender_line_item_quantity_audit:qty}});
const [,back]=follow(w,base),[button]=saves(row(w,base));button.click();
w.detail.querySelector("#"+panel+"Print").click();const body=w.before(),paper=w.id("printDossier");
assert(body.includes(base.source_sha256)&&body.includes(base.case_id));assert(!body.includes("Cable &amp;"));
assert(!saves(paper).length&&!fields(paper).length);assert.doesNotMatch(body,/source_system|selection_key|save source locator|PRIVATE_MARKER/i);
w.after();back.click();w.pick(base.case_id);
const sibling=all(w.id(idx+"Detail")).find(e=>e.tag==="button"&&/quantit/i.test(text(e)));
assert(sibling);const [,qback]=w.route(text(sibling),q,base.case_id+"|3");
const qd=w.id(q+"Detail");assert.equal(saves(qd).length,3);saves(qd)[0].click();
const qloc=JSON.parse(w.downloads.at(-1).body);
assert.equal(qloc.audit,"tender_line_item_quantity_audit");assert.equal(qloc.selection_key,base.case_id+"|3");
assert.deepEqual(qloc.fields,base.fields.slice(0,-1));button.click();assert.equal(w.downloads.length,2);
qback.click();w.pick("philgeps:award:701");const bs=all(w.id(idx+"Detail")).filter(e=>e.tag==="button");
assert.equal(bs.length,1);assert(!/budget|quantit/i.test(text(bs[0])));
w.route(text(bs[0]),ntp,"philgeps:award:701");button.click();assert.equal(w.downloads.length,2);
assert(!fieldSet(w).length);w.choose(panel,"philgeps:award:701|1");assert(!saves(w.detail).length);
assert(!w.before().includes(base.case_id));w.after();
""")

    def test_download_size_cap_and_long_logical_row_never_round_or_expand_filename(self):
        self.check(r"""
const base=expected[0],measure=view();measure.show(routeKey(base));saves(row(measure,base))[0].click();
const size=Buffer.byteLength(measure.downloads[0].body);
for(const target of [16383,16384,16385]){
 const loc={...base,source_record_number:base.source_record_number+"5".repeat(target-size)};
 const doc=structuredClone(packet);
 for(const l of doc.leads)for(const o of l.observations)
  if(o.source_sha256===base.source_sha256&&o.source_record_number===base.source_record_number)o.source_record_number=loc.source_record_number;
 const w=view(doc);w.show(routeKey(loc));const item=row(w,loc);
 if(target>16384){assert(!saves(item).length&&!fields(item).length);assert.match(text(item),/size limit/i);assert.equal(w.urls.size,0);}
 else{saves(item)[0].click();const dl=w.downloads[0];assert.equal(Buffer.byteLength(dl.body),target);assertBody(dl.body,loc);
   assert.equal(dl.name,fileName(loc));assert(dl.name.length<120);}
}
""")


if __name__ == "__main__":
    unittest.main()
