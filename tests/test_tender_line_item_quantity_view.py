"""Review one exact Tender line at a time from genuine, synthetic staged comparisons."""
import json
import subprocess
import unittest

import test_refresh_official as stage
import test_source_audit_case_return as shared
from test_tender_line_item_quantity_audit import item
from tools.audit_award_ntp_chronology import report as ntp_report
from tools.audit_tender_line_item_quantities import report


COMMON = r"""
const p="tenderLineItemQuantityAudit",feature="tender_line_item_quantity_audit",
 ntp="awardNtpChronologyAudit",t="philgeps:tender:610",a="philgeps:award:610";
panels.push(ntp,p);
const opts=(w,k)=>w.id(k+"Select").children.filter(e=>e.value).map(e=>e.value);
const key=l=>l.case_id+"|"+l.line_item_number;
const buttons=n=>all(n).filter(e=>e.tag==="button");
function graph(f){fixture=structuredClone(f);return world();}
function question(w,l){
 w.pick(l.case_id);
 const matches=buttons(w.id(idx+"Detail")).filter(n=>/quantit/i.test(text(n))&&
   new RegExp("\\bline(?: item)?(?: no\\.?| number)?[\\s:#-]+"+l.line_item_number+"\\b","i").test(text(n)));
 assert.equal(matches.length,1,"visible question identifies exact line "+key(l));
 return w.route(text(matches[0]),p,key(l));
}
function neutral(w){
 const s=w.before();assert(!s.includes("philgeps:")&&!s.includes("PRIVATE_MARKER")&&!s.includes("Test pump"),"neutral PDF");
 w.after();
}
function exact(n,l,printing=false){
 const s=text(n);assert(s.includes(l.case_id));assert(!s.includes(a)&&!s.includes("PRIVATE_MARKER"));
 assert.match(s,/dated|original file/i);assert.match(s,/specification|schedule|supplement/i);
 assert.match(s,/not (?:a |an )?lot|not (?:identify|establish) (?:a |an )?lot/i);
 assert(!all(n).some(e=>(printing&&(e.tag==="textarea"||e.classList.contains("source-locator-save")))||
     (e.tag==="a"&&(e.getAttribute("download")!=null||/^https?:/i.test(e.href||e.getAttribute("href")||"")))),
     "no invented source download, worksheet, or official document link");
 assert.equal(all(n).filter(e=>e.classList.contains("source-locator-save")).length,
   printing?0:l.observations.length,"one locator control per physical source row, none on print");
 if(printing){assert(!buttons(n).length);assert(!/Back to source audit case/.test(s));}
 const rows=all(n).filter(e=>e.tag==="li");
 assert.equal(rows.length,l.observations.length,"repeat aliases retain their own physical-source citations");
 for(const o of l.observations){
   const row=rows.find(e=>{const v=text(e);return v.includes(o.source_release)&&v.includes(o.source_sha256)&&
     new RegExp("row[^0-9]{0,35}"+o.source_record_number+"\\b","i").test(v);});
   assert(row,"citation "+o.source_release+":"+o.source_record_number);
   const fields=Object.keys(o).filter(k=>k.startsWith("raw_"));
   assert.equal(fields.length,8);
   const vals=all(row).filter(e=>e.tag==="strong");
   assert.deepEqual(vals.map(e=>e.textContent).sort(),fields.map(k=>o[k]).sort(),
      "all eight literal cells from this release/digest/row, including spaces, entities and empty strings");
   const captions={raw_bid_reference:"Bid Reference",raw_line_item_number:"Line Item Number",raw_notice_title:"Notice Title",
     raw_classification:"Classification",raw_solicitation_number:"Solicitation Number",raw_item_name:"Item Name",
     raw_unit_of_measure:"Unit of Measure",raw_quantity:"Quantity"};
   for(const [field,caption] of Object.entries(captions)){
     assert(vals.some(v=>{const siblings=v.parentElement.children,i=siblings.indexOf(v);
       return i>0&&text(siblings[i-1])===caption+" (raw cell)"&&v.textContent===o[field];}),"exact role: "+field);
   }
   if(o.observed_at){assert(text(row).includes(o.observed_at));assert.match(text(row),/import/i);}
 }
 for(const q of l.quantities)assert(s.includes(q),"canonical magnitude shown without rounding");
}
"""


@unittest.skipUnless(shared.index.NODE, "Node.js required for shipped dashboard JavaScript")
class TenderLineItemQuantityViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = stage.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        base = fx.fixture_base()
        cls.missing = report(base)

        def row(ref, line, qty, name, **kw):
            return item(ref, line, qty, **{"Notice Title": "  Supplies &amp; valves  ", "Item Name": name, **kw})

        pump, wire, other = ' Test pump &amp; "alpha" ', "Cable &lt;blue&gt;", "Other Tender spool"
        first = fx.source("first.csv",
            row("610", "1", "777", "foreign", **{"Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "national\r\nrow"}),
            row(" 00610 ", "1", " \t0012.5000 ", pump), row("610", "2", "9007199254740992", wire),
            row("611", "7", "9"*4350, other), row("615", "1", "1.0", "stable"),
            stage.source_fields("981", **{"Award Reference No.": "610", "Award Date": "22/10/2026",
                "Notice to Proceed Date": "19/10/2026", "Award Title": "PRIVATE_MARKER"}))
        second = fx.source("second.csv", row("610", "1", "2", pump), row("610", "2", "9007199254740993", wire),
                           row("611", "7", "1"+"0"*4350, other), row("615", "1", "001", "stable"))
        one, _ = fx.stage(base, first, "one", "2026Q4")
        two, _ = fx.stage(one, second, "two", "2026Q4")
        aliases, _ = fx.stage(two, first, "alias", "2027Q1")
        # A known absent solicitation heading on an additional numbered row
        # vetoes that pair, not the two independently comparable sibling lines.
        fields = [h for h in stage.COLUMNS if h != "Solicitation No."]
        extra = row("610", "3", "1", "third")
        del extra["Solicitation No."]
        partial = stage.csv_file(fx.root / "no-sol.csv", fields, [extra])
        mixed, _ = fx.stage(aliases, partial, "mixed", "2027Q2")
        unknown = "Other printed line number"
        alternate = stage.csv_file(fx.root / "unknown.csv", [*stage.COLUMNS, unknown],
                                   [{**stage.source_fields("620"), unknown: "4"}])
        bad_header, _ = fx.stage(base, alternate, "bad-header")
        z1, _ = fx.stage(base, fx.source("za.csv", row("620", "1", "3", "stable")), "za")
        z2, _ = fx.stage(z1, fx.source("zb.csv", row("620", "1", "03.000", "stable")), "zb")
        cls.unavailable, cls.zero, cls.header = report(one), report(z2), report(bad_header)
        cls.reports = {"tender_line_item_quantity_audit": report(mixed), "award_ntp_chronology_audit": ntp_report(mixed)}
        cls.doc = cls.reports["tender_line_item_quantity_audit"]
        c = cls.doc["coverage"]
        assert (c["flagged_line_item_pairs"], c["flagged_tenders"], c["assessed_line_item_pairs"],
                c["header_unattested_tenders"]) == (3, 2, 4, 1)
        assert [(l["case_id"], l["line_item_number"]) for l in cls.doc["leads"]] == [
            ("philgeps:tender:610", "1"), ("philgeps:tender:610", "2"), ("philgeps:tender:611", "7")]
        assert cls.doc["leads"][0]["quantities"] == ["2", "12.5"]
        assert cls.reports["award_ntp_chronology_audit"]["leads"][0]["case_id"] == "philgeps:award:610"
        assert cls.header["coverage"]["header_unattested_rows"] == cls.header["coverage"]["empty_line_rows"] == 1
        assert cls.zero["status"] == "assessed" and not cls.zero["leads"]
        # Real coverage where only one unflagged Tender owns each one-row
        # line. One of these rows has a known missing solicitation heading.
        owner1, _ = fx.stage(base, fx.source("owner-a.csv", row("610", "1", "2", pump),
                            row("622", "1", "3", "single")), "owner-a")
        owner2, _ = fx.stage(owner1, fx.source("owner-b.csv", row("610", "1", "12.5", pump)), "owner-b")
        missing_owner = row("621", "1", "4", "single")
        del missing_owner["Solicitation No."]
        owner3, _ = fx.stage(owner2, stage.csv_file(fx.root / "owner-c.csv", fields, [missing_owner]), "owner-c")
        cls.owner_coverage = report(owner3)
        # Another feasible layout: both unresolved rows share their sole
        # header-unattested Tender, and a third Tender has two numbered rows
        # for one unassessed pair. These three owners have disjoint rows.
        unresolved = [row("621", n, "4", "unbound") for n in ("01", "02")]
        for u in unresolved:
            del u["Solicitation No."]
        u1, _ = fx.stage(base, fx.source("unbound-a.csv", row("610", "1", "2", pump),
                         row("622", "1", "3", "single", UOM="lot"),
                         row("622", "1", "3", "single", UOM="lot")), "unbound-a")
        u2, _ = fx.stage(u1, fx.source("unbound-b.csv", row("610", "1", "12.5", pump)), "unbound-b")
        # Unsupported units on 622 leave it unassessed and fully header-attested.
        u3, _ = fx.stage(u2, stage.csv_file(fx.root / "unbound-c.csv", fields, unresolved), "unbound-c")
        cls.unresolved_coverage = report(u3)

    def check(self, script, data=None, *, demo=False):
        # Normal display strings undergo entity expansion in the stock helper.
        # Raw source cells must bypass it to preserve the original spelling.
        harness = shared.HARNESS.replace("textContent:String(txt)",
            'textContent:String(txt).replaceAll("&lt;","<").replaceAll("&gt;",">").replaceAll("&amp;","&")')
        if demo:
            harness = harness.replace("publicReviewDemo:false", "publicReviewDemo:true")
        program = "const initial=" + json.dumps(self.reports if data is None else data) + ";let fixture;\n"
        proc = subprocess.run([shared.index.NODE, "-", str(shared.index.ROOT / "dashboard_template.html")],
                              input=program + harness + COMMON + script, cwd=shared.index.ROOT,
                              encoding="utf-8", capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_typed_index_two_questions_one_tender_exact_raw_rows_and_print(self):
        self.check(r"""
assert(html.includes('for="tenderLineItemQuantityAuditSelect"'));
const w=graph(initial),ls=initial[feature].leads;
assert.deepEqual(opts(w,p).sort(),ls.map(key).sort());assert.deepEqual(opts(w,idx).sort(),[a,t,ls[2].case_id].sort());
w.pick(t);assert.equal(buttons(w.id(idx+"Detail")).length,2,"one Tender, two separate line questions");
w.pick(a);assert.equal(buttons(w.id(idx+"Detail")).length,1);assert(!/line.item quantit/i.test(text(w.id(idx+"Detail"))));
for(const l of ls){
 const [source,back]=question(w,l),d=w.id(p+"Detail");exact(d,l);
 const print=buttons(d).find(e=>/print/i.test(text(e)));assert(print);print.click();w.before();
 const paper=w.id("printDossier");exact(paper,l,true);
 for(const other of ls.filter(z=>z!==l)){
   assert(!all(paper).some(e=>e.tag==="strong"&&e.textContent===other.observations[0].raw_item_name),"no sibling row");
   if(other.case_id!==l.case_id)assert(!text(paper).includes(other.case_id));
 }
 back.click();assert.strictEqual(w.document.activeElement,source);assert.equal(w.id(idx+"Select").value,l.case_id);neutral(w);
}
""")

    def test_giant_quantities_and_adjacent_beyond_safe_integer_remain_distinct(self):
        self.check(r"""
const w=graph(initial),ls=initial[feature].leads;
for(const [i,left,right] of [[1,"9007199254740992","9007199254740993"],[2,"9".repeat(4350),"1"+"0".repeat(4350)]]){
 const l=ls[i];assert.deepEqual(l.quantities,[left,right]);question(w,l);
 const d=w.id(p+"Detail");buttons(d).find(e=>/print/i.test(text(e))).click();w.before();
 for(const n of [d,w.id("printDossier")]){
   const raw=all(n).filter(e=>e.tag==="strong").map(e=>e.textContent);
   assert(raw.includes(left)&&raw.includes(right),"both unrounded complete magnitudes");
   assert(!text(n).includes("Infinity"));
 }
 w.after();
}
""")

    def test_withheld_unassessed_genuine_zero_and_public_view(self):
        self.check(r"""
const statuses=[];
for(const r of [undefined,initial.missing,initial.single,initial.header,initial.zero]){
 const w=graph(r?{[feature]:r}:{});assert.deepEqual(opts(w,p),[]);assert.deepEqual(opts(w,idx),[]);
 assert(!text(w.id(p+"Detail")));statuses.push(text(w.id(p+"Status")));neutral(w);
}
assert.match(statuses[0],/not included/i);assert.match(statuses[1],/unavailable/i);
assert.match(statuses[2],/unavailable|no .{0,60}assessed|not assess/i);
assert.match(statuses[3],/head(?:er|ing)/i);assert.notEqual(statuses[3],statuses[4]);
assert.match(statuses[4],/no differing requested quantities/i);assert.match(statuses[4],/assessed: 1 of 1/i);
""", {"missing": self.missing, "single": self.unavailable, "header": self.header, "zero": self.zero})
        self.check(r"""
const w=graph(initial);assert.deepEqual(opts(w,p),[]);assert.deepEqual(opts(w,idx),[]);
w.open(p,true);w.choose(p,t+"|1");assert(!text(w.id(p+"Detail")));neutral(w);
""", demo=True)

    def test_inconsistent_coverage_and_citations_withhold_report_not_neighboring_award(self):
        self.check(r"""
const ls=r=>r.leads[0],obs=r=>ls(r).observations;
const alias=r=>obs(r).find(o=>o.source_release==="2027Q1");
const bad={
 badTitle:r=>obs(r).forEach(o=>o.raw_notice_title="N/A"),nonScalar:r=>obs(r).forEach(o=>o.raw_item_name="Pump\ufffd"),
 noBlankInference:r=>obs(r).forEach(o=>o.raw_solicitation_number=" "),
 sameEditionTwoTimes:r=>obs(r)[0].observed_at="2026-12-01T00:00:00Z",
 withinFileConflict:r=>{const z=structuredClone(obs(r).find(o=>o.source_sha256!==alias(r).source_sha256));
   z.source_record_number="678";z.raw_quantity=z.raw_quantity.trim()==="2"?"12.5":"2";obs(r).push(z);
   r.coverage.decoded_rows++;r.coverage.source_rows++;},
 insufficientRows:r=>{r.coverage.decoded_rows=3;r.coverage.source_rows=3+r.coverage.legacy_rows;},
 schema:r=>r.schema_version=2,wrongCase:r=>ls(r).case_id=a,line:r=>ls(r).line_item_number="01",
 status:r=>ls(r).status="scheduled_quantity_changed",field:r=>ls(r).field="awarded_quantity",
 numericQuantity:r=>ls(r).quantities[0]=2,canon:r=>ls(r).quantities[0]="02",order:r=>ls(r).quantities.reverse(),
 nonDifference:r=>ls(r).quantities.pop(),falseValue:r=>ls(r).quantities[0]="1",missingRaw:r=>delete obs(r)[0].raw_solicitation_number,
 bid:r=>obs(r)[0].raw_bid_reference="611",wrongLine:r=>obs(r)[0].raw_line_item_number="2",
 row:r=>obs(r)[0].source_record_number="01",release:r=>obs(r)[0].source_release="2026Q5",
 digest:r=>obs(r)[0].source_sha256="z".repeat(64),stamp:r=>obs(r)[0].observed_at="2026-02-29T11:05:00Z",
 aliasRaw:r=>alias(r).raw_quantity=alias(r).raw_quantity.trim(),aliasOmitted:r=>ls(r).observations=obs(r).filter(o=>o!==alias(r)),
 conflictingItem:r=>obs(r)[0].raw_item_name+=" X",caseOnlyUnit:r=>obs(r)[0].raw_unit_of_measure="Piece",
 unsupported:r=>obs(r).forEach(o=>o.raw_unit_of_measure="lot"),noDigestContrast:r=>ls(r).observations=obs(r).filter(o=>o.source_sha256===alias(r).source_sha256),
 dupLead:r=>r.leads.push(structuredClone(ls(r))),dupAnchor:r=>obs(r).push(structuredClone(obs(r)[0])),
 crossLineAnchor:r=>{const z=obs(r)[0],sib=r.leads[1].observations.find(o=>o.source_sha256===z.source_sha256&&o.source_release===z.source_release);sib.source_record_number=z.source_record_number;},
 partition:r=>r.coverage.bound_line_item_pairs++,wrongCount:r=>r.coverage.flagged_line_item_pairs=2,
 wrongTenders:r=>r.coverage.flagged_tenders=3,headerRows:r=>r.coverage.header_unattested_rows=0,
 missingCount:r=>delete r.coverage.empty_line_rows,unsafe:r=>r.coverage.source_rows=2**53,
 falseUnavailable:r=>r.status="unavailable",falseReason:r=>r.reason="observation_archive_unavailable",
};
for(const raw of ["0","1e1","-2","2.","+02","2,0","２","\u00a02"]){
 bad["spelling "+raw]=r=>obs(r).forEach(o=>o.raw_quantity=raw);
}
for(const [name,mutate] of Object.entries(bad)){
 const r=structuredClone(initial[feature]);mutate(r);
 const w=graph({...initial,[feature]:r});assert.deepEqual(opts(w,p),[],name);
 assert.deepEqual(opts(w,idx),[a],name);assert(!text(w.id(p+"Detail")),name);
 assert.match(text(w.id(p+"Status")),/incomplete|inconsistent|unsupported|invalid/i,name);neutral(w);
}
""")

    def test_header_unattested_rows_must_fit_the_exact_number_of_possible_owners(self):
        self.check(r"""
for(const [r,count,rows,unresolved,pairs] of [
 [initial.owner,1,4,0,3],[initial.unresolved,2,6,2,2]]){
 const c=r.coverage;
 assert.equal(r.status,"assessed");assert.equal(c.decoded_rows,rows);assert.equal(c.bound_tenders,3);
 assert.equal(c.header_unattested_rows,count);assert.equal(c.header_unattested_tenders,1);
 assert.equal(c.unresolved_line_rows,unresolved);assert.equal(c.unresolved_tenders,unresolved?1:0);
 assert.equal(c.empty_line_rows,0);assert.equal(c.bound_line_item_pairs,pairs);
 assert.equal(c.assessed_line_item_pairs,1);assert.equal(c.unassessed_line_item_pairs,pairs-1);
 assert.equal(c.flagged_line_item_pairs,1);assert.equal(c.flagged_tenders,1);
 const valid=graph({[feature]:r});
 assert.deepEqual(opts(valid,p),[t+"|1"]);assert.deepEqual(opts(valid,idx),[t]);
 question(valid,r.leads[0]);exact(valid.id(p+"Detail"),r.leads[0]);
 const forged=structuredClone(r);
 // An extra header row would require attributing rows of another
 // Tender to the one owner; both otherwise plausible totals must fail.
 forged.coverage.header_unattested_rows++;
 assert(forged.coverage.header_unattested_rows<=rows-2);
 const withheld=graph({[feature]:forged});
 assert.deepEqual(opts(withheld,p),[]);assert.deepEqual(opts(withheld,idx),[]);
 assert.match(text(withheld.id(p+"Status")),/incomplete|inconsistent|unsupported|invalid/i);
 neutral(withheld);
}
""", {"owner": self.owner_coverage, "unresolved": self.unresolved_coverage})

    def test_armed_print_is_neutral_after_line_change_away_return_and_stale_state(self):
        self.check(r"""
const [one,two]=initial[feature].leads;
for(const why of ["clear","sibling","other-tender","collapse","return","tab","snapshot","report","raw","rerender"]){
 const w=graph(initial);const [,back]=question(w,one),d=w.id(p+"Detail");buttons(d).find(e=>/print/i.test(text(e))).click();
 assert(w.before().includes(one.case_id),why);
 if(why==="clear")w.choose(p,"");
 if(why==="sibling")w.choose(p,key(two));
 if(why==="other-tender")w.choose(p,key(initial[feature].leads[2]));
 if(why==="collapse")w.open(p,false);
 if(why==="return")back.click();
 if(why==="tab")w.tab(1);
 if(why==="snapshot")w.data.snapshot_id="2".repeat(64);
 if(why==="report")w.data[feature]=structuredClone(w.data[feature]);
 if(why==="raw")w.data[feature].leads[0].observations[0].raw_quantity="0";
 if(why==="rerender")w.render(p);
 neutral(w);
}
const w=graph(initial);const [o1,old]=question(w,one),[o2,back]=question(w,two);
assert.notStrictEqual(o1,o2);const focused=w.document.activeElement;old.click();assert.strictEqual(w.document.activeElement,focused);
assert.equal(w.id(p+"Select").value,key(two));back.click();assert.strictEqual(w.document.activeElement,o2);neutral(w);
""")


if __name__ == "__main__":
    unittest.main()
