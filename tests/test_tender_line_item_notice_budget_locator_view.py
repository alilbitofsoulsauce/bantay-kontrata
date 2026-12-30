"""Save exact original-row locators for a historical item budget above the notice ABC."""
import json
import subprocess
import unittest

import test_awardee_name_locator_view as connected
import test_refresh_official as staging
from source_observations import sha256
from source_row_verifier import verify_source_row
from test_tender_line_item_notice_budget_audit import FIELDS, line
from test_tender_line_item_notice_budget_locator_verifier import literal_cells
from tools.audit_award_ntp_chronology import report as ntp_report
from tools.audit_tender_line_item_budgets import report as cross_budget_report
from tools.audit_tender_line_item_notice_budgets import report


AUDIT = "tender_line_item_notice_budget_audit"
CASE = "philgeps:tender:761"
BIG_LINE = "9" * 177
SNAP = "6b" * 32
ROOT, NODE = connected.downloads.shared.index.ROOT, connected.downloads.shared.index.NODE
MARK = 'const feature="awardee_name_conflict_audit",panel="awardeeNameConflictAudit";'
assert connected.HARNESS.count(MARK) == 1
HARNESS = connected.HARNESS.replace(MARK, '''
const feature="tender_line_item_notice_budget_audit", panel="tenderLineItemNoticeBudgetAudit";
const cross="tenderLineItemBudgetAudit", ntp="awardNtpChronologyAudit";
panels.push(cross,ntp);
''').replace("fixture={snapshot_id:snap};", "fixture={snapshot_id:snap,...spec.siblings};") + r"""
const key=l=>l.case_id+"|"+l.line_item_number;
function follow(w,l){
 w.pick(l.case_id);
 const b=all(w.id(idx+"Detail")).filter(e=>e.tag==="button"&&/item budget above notice ABC/i.test(text(e))&&
   new RegExp("\\bline(?: item)?(?: no\\.?| number)?[\\s:#-]+"+l.line_item_number+"\\b","i").test(text(e)));
 assert.equal(b.length,1,"one question for precisely this tender, line and budget role");return w.route(text(b[0]),panel,key(l));
}
function bodyIs(body,loc){
 equalBody(body,loc);assert.equal(body,JSON.stringify(JSON.parse(body),null,2)+"\n");
 assert.doesNotMatch(body,/Gauge|TMP-01|PRIVATE_MARKER|raw_|Imported:|observed_at|https?:|\.csv/i);
}
function neutral(w){const s=w.before();assert.doesNotMatch(s,/philgeps:|PRIVATE_MARKER|Gauge|source_system|selection_key/);w.after();}
"""


@unittest.skipUnless(NODE, "Node required for the shipped locator controls")
class TenderLineItemNoticeBudgetLocatorViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)
        a = f.source("first.csv",
            line("761", **{"Procuring Entity (PE)": "OTHER BUYER", "Notice Title": 'Two\r\nphysical lines'}),
            line(" 000761 ", " \t₱ 1,000.01 ", " ₱1,000.00 ", **{"Quantity": "010.0"}),
            line("761", "01000.01", "1000.0"),
            line("761", "1200.02", "1000", BIG_LINE, **{"Item Name": "Giant gauge"}),
            line("992", "0", "20", **{"Award Reference No.": "761", "Award Date": "22/10/2026",
                "Notice to Proceed Date": "20/10/2026", "Award Title": "PRIVATE_MARKER"}))
        b = f.source("second.csv", line("761", "1100.99", "1000"))
        later = f.source("below.csv", line("761", "950", "1000"))
        cls.files = {sha256(path): path for path in [a, b, later]}
        cls.stage = f.fixture_base()
        cls.expected = []
        for release, src, choices in [
            ("2026Q4", a, [(2, "1"), (3, "1"), (4, BIG_LINE)]),
            ("2027Q1", b, [(1, "1")]), ("2027Q2", later, []),
            ("2027Q3", a, [(2, "1"), (3, "1"), (4, BIG_LINE)]),
        ]:
            cls.stage, _ = f.stage(cls.stage, src, release, release)
            if release == "2026Q4":
                cls.first_stage, cls.one = cls.stage, report(cls.stage)
            for n, number in choices:
                cls.expected.append(dict(schema_version=1, source_system="philgeps_quarterly", audit=AUDIT,
                    case_id=CASE, selection_key=CASE+"|"+number, line_item_number=number, source_release=release,
                    source_sha256=sha256(src), source_record_number=str(n), fields=list(FIELDS), dashboard_snapshot_id=SNAP))
        cls.packet = report(cls.stage)
        cls.siblings = {"tender_line_item_budget_audit": cross_budget_report(cls.stage),
                        "award_ntp_chronology_audit": ntp_report(cls.stage)}
        assert [l["line_item_number"] for l in cls.packet["leads"]] == ["1", BIG_LINE]
        assert cls.packet["coverage"]["flagged_line_item_files"] == 3
        assert [l["line_item_number"] for l in cls.siblings["tender_line_item_budget_audit"]["leads"]] == ["1"]
        assert [l["case_id"] for l in cls.siblings["award_ntp_chronology_audit"]["leads"]] == ["philgeps:award:761"]

    def check(self, script, template=None):
        data = json.dumps([self.packet, self.one, self.expected, self.siblings, SNAP])
        program = "const [packet,first,expected,siblings,snap]=" + data + ";\n" + HARNESS + script
        proc = subprocess.run([NODE, "-", str(template or ROOT / "dashboard_template.html")], input=program,
                              cwd=ROOT, encoding="utf8", capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_download_each_original_and_replay_exact_literal_cells(self):
        actual = json.loads(self.check(r"""
const batches=[];
for(const [doc,locs] of [[first,expected.filter(l=>l.source_release==="2026Q4")],[packet,expected]]){
 const w=view(doc), actual=[], names=new Set(), labels=new Set();
 for(const lead of doc.leads){
  follow(w,lead);
  const locators=locs.filter(l=>l.selection_key===key(lead));assert.equal(saves(w.detail).length,locators.length);
  assert.equal(fields(w.detail).length,0);assert.equal(w.downloads.length,actual.length,"no implicit download");
  for(const loc of locators){
   const item=row(w,loc),[btn]=saves(item);assert.equal(btn.tag,"button");assert.equal(btn.type,"button");
   btn.click();assert.equal(w.downloads.length,actual.length+1);
   const dl=w.downloads.at(-1),[f]=fields(item);assert.equal(dl.type,"application/json");bodyIs(dl.body,loc);
   assert.equal(f.tag,"textarea");assert(f.readOnly);assert.equal(f.value,dl.body);
   assert(dl.name.includes(loc.source_release)&&dl.name.includes(loc.source_sha256)&&dl.name.endsWith(".json"));
   assert.match(dl.name,/^[A-Za-z0-9.-]+$/);assert(dl.name.length<140);assert(!names.has(dl.name));names.add(dl.name);
   for(const el of [btn,f]){
    const name=el.getAttribute("aria-label");for(const term of ["Tender 761",loc.line_item_number,loc.source_release,
      loc.source_sha256,"logical row "+loc.source_record_number])assert(name?.toLowerCase().includes(term.toLowerCase()),term);
    assert(!labels.has(name));labels.add(name);
   }
   actual.push(JSON.parse(dl.body));
  }
 }
 w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());batches.push(actual);
}
process.stdout.write(JSON.stringify(batches));
"""))
        for stage, actual_locs, expected in (
            (self.first_stage, actual[0], self.expected[:3]), (self.stage, actual[1], self.expected)
        ):
            self.assertCountEqual(actual_locs, expected)
            for loc in actual_locs:
                original = self.files[loc["source_sha256"]]
                cells = literal_cells(original, int(loc["source_record_number"]))
                self.assertEqual(list(cells), loc["fields"])
                self.assertEqual(verify_source_row(stage, original, loc),
                                 {"schema_version": 1, "status": "matched", "cells": cells})
                for bad in (p for p in self.files.values() if p != original):
                    self.assertEqual(verify_source_row(stage, bad, loc), {"schema_version": 1, "status": "mismatch"})
                wrong_row = "4" if loc["line_item_number"] == "1" else "2"
                self.assertEqual(verify_source_row(stage, original, {**loc, "source_record_number": wrong_row}),
                                 {"schema_version": 1, "status": "mismatch"})

    def test_mutated_context_and_row_cannot_reuse_locator(self):
        self.check(r"""
const base=expected[0];
const cases=["caption","report","snapshot","snapshot-text","select","qualifier","case","hide","move-button",
 "row-order","edition","digest","import","observation","raw","item-summary","abc-summary","swap-summaries"];
for(let i=0;i<10;i++)cases.push("label-"+i,"value-"+i);
for(const why of cases){
 const w=view();const [,back]=follow(w,base),item=row(w,base),[btn]=saves(item);btn.click();
 assert.equal(w.downloads.length,1);assert.equal(fields(item).length,1);
 const lead=w.data[feature].leads[0], oi=lead.observations.findIndex(o=>o.source_sha256===base.source_sha256&&
  o.source_record_number===base.source_record_number&&o.source_release===base.source_release);
 const sel=w.id(panel+"Select"), r=sel.sourceIndexRoutes.find(r=>r.value===base.selection_key);
 const p=(el,re)=>all(el).find(e=>e.tag==="p"&&re.test(e.textContent));
 if(why==="caption")all(back.parentElement).find(e=>e.tag==="span").textContent+="!";
 if(why==="report")w.data[feature]=structuredClone(w.data[feature]);
 if(why==="snapshot")w.data.snapshot_id="ab".repeat(32);
 if(why==="snapshot-text")p(w.detail,/^Snapshot:/).textContent+="x";
 if(why==="select")sel.value=expected[2].selection_key;
 if(why==="qualifier")r.qualifier="8";
 if(why==="case")r.caseId="philgeps:award:761";
 if(why==="hide")w.id("evidence").hidden=true;
 if(why==="move-button")row(w,expected[1]).append(btn);
 if(why==="row-order")item.parentElement.append(item);
 if(why==="edition")p(item,/Logical CSV row/).textContent+="9";
 if(why==="digest")p(item,/Source SHA-256/).textContent+="f";
 if(why==="import")p(item,/Imported:|Import time/).textContent+="!";
 if(why==="observation")lead.observations[oi]=structuredClone(lead.observations[oi]);
 if(why==="raw")lead.observations[oi].raw_approved_budget_php+=" ";
 if(why.endsWith("summary")||why==="swap-summaries"){
  const el=p(item,/^Item Budget:/), old=el.textContent;
  const [itemSummary,abcSummary]=old.split(" | ");assert(abcSummary.startsWith("Notice ABC:"));
  if(why==="item-summary")el.textContent=itemSummary+"0 | "+abcSummary;
  if(why==="abc-summary")el.textContent=itemSummary+" | "+abcSummary+"0";
  if(why==="swap-summaries")el.textContent=abcSummary+" | "+itemSummary;
  assert.notEqual(el.textContent,old);
 }
 if(why.startsWith("label-"))all(item).filter(e=>e.tag==="p"&&/\(raw cell\)/.test(e.textContent))[+why.at(-1)].textContent+="!";
 if(why.startsWith("value-"))all(item).filter(e=>e.tag==="strong")[+why.at(-1)].textContent+=" ";
 btn.click();assert.equal(w.downloads.length,1,why);assert.equal(w.urls.size,1,why);assert.equal(fields(item).length,0,why);
}
""")

    def test_fallback_is_exact_and_clears_across_review_navigation(self):
        self.check(r"""
const base=expected[0],loc={...base};delete loc.dashboard_snapshot_id;
for(const [why,download] of [["sibling","blocked"],["clear","unsupported"],["back","blocked"],
 ["collapse","unsupported"],["tab","blocked"],["roundtrip","unsupported"],["rerender","blocked"]]){
 const w=view(packet,{download,snapshot:"not a digest"});const [,back]=follow(w,base);
 const item=row(w,base),[btn]=saves(item);btn.click();assert.equal(w.downloads.length,0);
 const [f]=fields(item);assert(f.readOnly&&f.tag==="textarea");bodyIs(f.value,loc);
 f.focus();assert.strictEqual(w.document.activeElement,f);assert.match(text(item),/download unavailable/i);
 const attempts=w.attempts.length;
 if(why==="sibling"||why==="roundtrip")w.choose(panel,expected[2].selection_key);
 if(why==="roundtrip")w.choose(panel,base.selection_key);
 if(why==="clear")w.choose(panel,"");if(why==="back")back.click();
 if(why==="collapse"){w.open(panel,false);w.open(panel,true);}if(why==="tab"){w.tab(1);w.tab(0);}
 if(why==="rerender"){w.render(panel);w.show(base.selection_key);}
 assert(!f.isConnected,why);btn.click();assert.equal(fields(w.id("evidence")).length,0,why);
 assert.equal(w.attempts.length,attempts,why);assert.equal(w.downloads.length,0,why);
 w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
}
""")

    def test_sibling_budget_and_award_routes_print_and_demo_remain_distinct(self):
        self.check(r"""
const base=expected[0];
for(const [doc,settings] of [[null,{}],[packet,{demo:true}],[packet,{demo:undefined}]]){
 const w=view(doc,settings);w.show(base.selection_key);assert(!saves(w.detail).length&&!fields(w.detail).length);neutral(w);
}
const w=view(packet,{siblings});const [,back]=follow(w,base);const [button]=saves(row(w,base));button.click();
w.detail.querySelector("#"+panel+"Print").click();const s=w.before(),paper=w.id("printDossier");
assert(s.includes(base.case_id)&&s.includes(base.source_sha256)&&s.includes("Notice ABC:"));
assert(!saves(paper).length&&!fields(paper).length);assert.doesNotMatch(s,/source_system|selection_key|save source locator|PRIVATE_MARKER/i);
w.after();back.click();neutral(w);w.pick(base.case_id);
const other=all(w.id(idx+"Detail")).find(e=>e.tag==="button"&&/budget/i.test(text(e))&&!/above notice ABC/i.test(text(e)));
assert(other);const [,crossBack]=w.route(text(other),cross,base.selection_key);saves(w.id(cross+"Detail"))[0].click();
const crossLoc=JSON.parse(w.downloads.at(-1).body);assert.equal(crossLoc.audit,"tender_line_item_budget_audit");
assert.deepEqual(crossLoc.fields,base.fields.slice(0,-1));assert.equal(crossLoc.selection_key,base.selection_key);
crossBack.click();w.pick("philgeps:award:761");const origins=all(w.id(idx+"Detail")).filter(e=>e.tag==="button");
assert.equal(origins.length,1);w.route(text(origins[0]),ntp,"philgeps:award:761");
saves(w.id(ntp+"Detail"))[0].click();const award=JSON.parse(w.downloads.at(-1).body);
assert.equal(award.audit,"award_ntp_chronology_audit");assert.equal(award.case_id,"philgeps:award:761");
button.click();assert.equal(w.downloads.length,3);neutral(w);
""")

    def test_payload_byte_limit_preserves_long_decimal_ids_without_long_filenames(self):
        self.check(r"""
const base=expected[0],w0=view();w0.show(base.selection_key);saves(row(w0,base))[0].click();
const baselineBytes=Buffer.byteLength(w0.downloads[0].body);
for(const target of [16383,16384,16385]){
 const loc={...base,source_record_number:base.source_record_number+"7".repeat(target-baselineBytes)};
 const copy=structuredClone(packet);
 for(const l of copy.leads)for(const o of l.observations)
  if(o.source_sha256===base.source_sha256&&o.source_record_number===base.source_record_number)o.source_record_number=loc.source_record_number;
 const w=view(copy);w.show(loc.selection_key);const item=row(w,loc);
 if(target===16385){
  assert(!saves(item).length&&!fields(item).length);assert.match(text(item),/size limit/i);assert.equal(w.urls.size,0);
 }else{
  saves(item)[0].click();const dl=w.downloads[0];bodyIs(dl.body,loc);assert.equal(Buffer.byteLength(dl.body),target);
  assert(dl.name.length<140&&dl.name.includes(loc.source_sha256)&&!dl.name.includes(loc.source_record_number));
 }
}
""")


if __name__ == "__main__":
    unittest.main()
