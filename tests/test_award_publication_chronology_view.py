"""Private Award publication chronology: source rows, scope, coverage and exact-case printing."""
import json
import subprocess
import unittest

import test_refresh_official as stage
import test_source_audit_case_return as shared
from refresh_official import COLUMNS
from tools.audit_award_publication_chronology import report
from tools.audit_award_ntp_chronology import report as ntp_report
from tools.audit_tender_closing_clocks import report as clock_report


COMMON = r"""
const feature="award_publication_chronology_audit",p="awardPublicationChronologyAudit",ntp="awardNtpChronologyAudit",
 aw="philgeps:award:610",te="philgeps:tender:610",label="Recorded Award publication before Award Date";
panels.push(ntp,p);
function graph(f){fixture=structuredClone(f);return world();}
const opt=(w,k)=>w.id(k+"Select").children.filter(x=>x.value).map(x=>x.value);
function neutral(w){const s=w.before();assert(!s.includes("philgeps:")&&!s.includes("PRIVATE_UNRELATED"),s);w.after();}
function validateDetail(n,l,printing=false){
 const s=text(n);
 assert(s.includes(l.case_id)&&!s.includes(te)&&!s.includes("PRIVATE_UNRELATED"),s);
 for(const day of [l.award_date,l.award_published_date])assert(s.includes(day),s);
 assert.match(s,/dated award decision/i);assert.match(s,/contemporaneous publication evidence/i);
 assert(!all(n).some(e=>e.tag==="textarea"||
     (e.tag==="a"&&(/^https?:/i.test(e.href||e.getAttribute("href")||"")||e.getAttribute("download")!=null))),
     "no external route, fallback before activation or private worksheet");
 const controls=all(n).filter(e=>e.classList.contains("source-locator-save"));
 assert.equal(controls.length,printing?0:l.observations.length,"one locator per screen citation, none in print");
 if(printing){assert(!s.includes("Back to source audit case"));assert(!all(n).some(e=>e.tag==="button"));}
 const rows=all(n).filter(e=>e.tag==="li");assert.equal(rows.length,l.observations.length);
 const fields=[["Award Reference","raw_award_reference"],["Award Date","raw_award_date"],
   ["Published Date(Award)","raw_award_published_date"]];
 for(const o of l.observations){
   const li=rows.find(e=>{const t=text(e);return t.includes(o.source_release)&&t.includes(o.source_sha256)&&
     new RegExp("row[^0-9]{0,35}"+o.source_record_number+"\\b","i").test(t);});
   assert(li,JSON.stringify(o));const values=all(li).filter(e=>e.tag==="strong");
   for(const [caption,k] of fields){
     assert(values.some(v=>{const sib=v.parentElement.children,i=sib.indexOf(v);
       return i>0&&text(sib[i-1])===caption+" (raw cell)"&&v.textContent===o[k];}),
       "exact literal "+k+" with its own raw-cell label and original row");
   }
   if(o.observed_at){assert(text(li).includes(o.observed_at));assert.match(text(li),/import/i);}
 }
}
"""


@unittest.skipUnless(shared.index.NODE, "Node.js required for shipped dashboard JavaScript")
class AwardPublicationChronologyViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = stage.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        base = fx.fixture_base()
        cls.missing = report(base)

        def row(ref, day, publication, bid=None, **changes):
            return {**stage.award_fields(bid or ref, ref, "100"), "Award Date": day,
                    "Published Date(Award)": publication, "Award Title": "PRIVATE_UNRELATED",
                    "Notice to Proceed Date": "", **changes}

        a = fx.source("a.csv",
            row("905", "", "", **{"Procuring Entity (PE)": "OTHER BUYER", "Award Title": "national\r\nrow"}),
            row(" 00610 ", "\t21/10/2026 8:05 AM", " 20/10/2026 23:59:59 ", "610",
                **{"Closing Date": "19/10/2026 09:00", "Notice to Proceed Date": "17/10/2026"}),
            row("611", "1/3/2000", "29/2/2000 0:09:59"), row("612", "21/10/2026", ""),
            row("613", "21/10/2026", "20/10/2026"))
        b = fx.source("b.csv", row("612", "", "20/10/2026"),
                      stage.source_fields("610", **{"Closing Date": "19/10/2026 15:00"}))
        one, _ = fx.stage(base, a, "one", "2026Q4")
        two, _ = fx.stage(one, b, "two", "2027Q1")
        aliased, _ = fx.stage(two, a, "alias", "2027Q2")
        # A disjoint decoded-row class: these rows neither supply a pair nor count as
        # ordinary incomplete rows. For Award 613 their presence vetoes even its valid pair.
        unknown = "Publish Date(Award)"
        def extra(ref):
            return {**row(ref, "21/10/2026", "20/10/2026"), unknown: "24/10/2026"}
        alternate = stage.csv_file(fx.root / "extra.csv", [*COLUMNS, unknown], [extra("613"), extra("614")])
        mixed, _ = fx.stage(aliased, alternate, "mixed", "2027Q3")
        only_unknown, _ = fx.stage(base, alternate, "only-unknown")
        zero, _ = fx.stage(base, fx.source("zero.csv", row("620", "20/10/2026", "20/10/2026")), "zero")
        cls.unassessed, cls.zero = report(only_unknown), report(zero)
        cls.reports = {"award_publication_chronology_audit": report(mixed),
                       "award_ntp_chronology_audit": ntp_report(mixed),
                       "tender_closing_clock_audit": clock_report(mixed)}
        cls.doc = cls.reports["award_publication_chronology_audit"]
        assert [l["award_reference"] for l in cls.doc["leads"]] == ["610", "611"]
        assert [l["award_reference"] for l in cls.reports["award_ntp_chronology_audit"]["leads"]] == ["610"]
        assert [l["case_id"] for l in cls.reports["tender_closing_clock_audit"]["leads"]] == ["philgeps:tender:610"]
        c = cls.doc["coverage"]
        assert len(c) == 12
        assert (c["bound_awards"], c["assessed_awards"], c["unassessed_awards"],
                c["header_unattested_award_rows"], c["header_unattested_awards"]) == (5, 2, 3, 2, 2)
        assert len(cls.doc["leads"][0]["observations"]) == 2
        assert cls.unassessed["status"] == "unavailable" and cls.zero["status"] == "assessed"

    def check(self, script, records=None, demo=False):
        harness = shared.HARNESS
        if demo:
            harness = harness.replace("publicReviewDemo:false", "publicReviewDemo:true")
        program = "const initial=" + json.dumps(self.reports if records is None else records) + ";let fixture;\n" + harness + COMMON + script
        run = subprocess.run([shared.index.NODE, "-", str(shared.index.ROOT / "dashboard_template.html")],
                             cwd=shared.index.ROOT, input=program, encoding="utf8", capture_output=True, timeout=45)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_exact_source_screen_print_and_return_with_sibling_award_and_tender_questions(self):
        self.check(r"""
assert(html.includes('for="awardPublicationChronologyAuditSelect"'));
const w=graph(initial),leads=initial[feature].leads;
assert.deepEqual(opt(w,p),leads.map(l=>l.case_id));assert.deepEqual(opt(w,idx).sort(),[aw,"philgeps:award:611",te].sort());
for(const l of leads){
 w.pick(l.case_id);const [start,back]=w.route(label,p,l.case_id),detail=w.id(p+"Detail");validateDetail(detail,l);
 const btn=detail.querySelector("button");assert.match(text(btn),/print/i);btn.click();w.before();
 const printed=w.id("printDossier");validateDetail(printed,l,true);
 assert(!text(printed).includes(leads.find(q=>q!==l).case_id));assert(!text(printed).includes("17/10/2026"));
 back.click();assert.strictEqual(w.document.activeElement,start);assert.equal(w.id(idx+"Select").value,l.case_id);neutral(w);
}
w.pick(aw);assert.equal(all(w.id(idx+"Detail")).filter(e=>e.tag==="button").length,2);
const [n,ret]=w.route("Recorded Notice to Proceed",ntp,aw);ret.click();assert.strictEqual(w.document.activeElement,n);neutral(w);
w.pick(te);const q=all(w.id(idx+"Detail")).filter(e=>e.tag==="button");assert.equal(q.length,1);
assert(!text(q[0]).includes(label));const [t,back]=w.route(text(q[0]),clock,te+"|2026-10-19");
back.click();assert.strictEqual(w.document.activeElement,t);neutral(w);
""")

    def test_missing_unknown_assessed_zero_and_demo_do_not_imply_a_finding(self):
        self.check(r"""
const statuses=[];
for(const r of [undefined,initial.missing,initial.unavailable,initial.zero]){
 const w=graph(r?{[feature]:r}:{});assert.deepEqual(opt(w,p),[]);assert.deepEqual(opt(w,idx),[]);
 assert(!text(w.id(p+"Detail")));neutral(w);statuses.push(text(w.id(p+"Status")));
}
assert.equal(new Set(statuses).size,4,statuses);assert.match(statuses[0],/not included/i);assert.match(statuses[1],/unavailable/i);
assert.match(statuses[2],/2[^.]{0,80}(?:header|heading)|(?:header|heading)[^.]{0,80}2/i);
assert.match(statuses[3],/no recorded|0 (?:leads|awards)/i);
const mixed=text(graph({[feature]:initial.mixed}).id(p+"Status"));
assert.match(mixed,/assessed:?\s*2 of 5/i);assert.match(mixed,/unassessed awards:?\s*3/i);
assert.match(mixed,/2[^.]{0,60}(?:header|heading)[^.]{0,80}2 source rows/i);
""", {"missing": self.missing, "unavailable": self.unassessed, "zero": self.zero, "mixed": self.doc})
        self.check(r"""
const w=graph(initial);assert.deepEqual(opt(w,p),[]);assert.deepEqual(opt(w,idx),[]);
w.open(p,true);w.choose(p,aw);assert(!text(w.id(p+"Detail")));neutral(w);
""", demo=True)

    def test_bad_packet_withholds_all_its_awards_without_hiding_other_source_questions(self):
        self.check(r"""
const bad={
 schema:r=>r.schema_version=2, noncanon:r=>r.leads[0].award_reference="00610", wrongCase:r=>r.leads[0].case_id=te,
 falsePosting:r=>r.leads[0].status="posted_before_approval", equal:r=>r.leads[0].award_published_date=r.leads[0].award_date,
 end:r=>r.leads[0].award_date="2026-10-22", noAnchors:r=>r.leads[0].observations=[],
 missingPub:r=>delete r.leads[0].observations[0].raw_award_published_date,
 tenderSubstitution:r=>{for(const o of r.leads[0].observations){o.raw_published_date=o.raw_award_published_date;delete o.raw_award_published_date;}},
 ref:r=>r.leads[0].observations[0].raw_award_reference="00611", row:r=>r.leads[0].observations[0].source_record_number="02",
 digest:r=>r.leads[0].observations[0].source_sha256="z".repeat(64),release:r=>r.leads[0].observations[0].source_release="2026Q5",
 stamp:r=>r.leads[0].observations[0].observed_at="2026-02-29T09:00:00Z",
 sameEditionStamp:r=>r.leads[0].observations[0].observed_at="2035-03-02T10:00:00Z",
 dupLead:r=>r.leads.push(structuredClone(r.leads[0])),dupRow:r=>r.leads[0].observations.push(structuredClone(r.leads[0].observations[0])),
 sharedRow:r=>r.leads[1].observations.forEach(o=>o.source_record_number=r.leads[0].observations[0].source_record_number),
 aliasOmitted:r=>r.leads[0].observations.pop(),aliasChanged:r=>r.leads[0].observations[0].raw_award_published_date="20/10/2026",
 unsafe:r=>r.coverage.decoded_rows=2**53,missingCoverage:r=>delete r.coverage.header_unattested_award_rows,
 falseUnavailable:r=>r.status="unavailable", badReason:r=>r.reason="observation_archive_unavailable",
};
for(const d of ["31/02/2026","2026-10-20","20/10/0000","20/10/2026 00:25 PM","20/10/2026 12:09:60",
 "20/10/2026\n","20/10/2026\u00A0","２０/１０/２０２６"]){
 bad["raw "+JSON.stringify(d)]=r=>r.leads[0].observations.forEach(o=>o.raw_award_published_date=d);
}
for(const [name,mutate] of Object.entries(bad)){
 const r=structuredClone(initial[feature]);mutate(r);const w=graph({...initial,[feature]:r});
 assert.deepEqual(opt(w,p),[],name);assert.deepEqual(opt(w,idx).sort(),[aw,te].sort(),name);
 w.pick(aw);const q=all(w.id(idx+"Detail")).filter(n=>n.tag==="button");assert.equal(q.length,1,name);assert.match(text(q[0]),/proceed/i);
 assert(!text(w.id(p+"Detail")),name);assert.match(text(w.id(p+"Status")),/incomplete|unsupported|invalid|inconsistent/i,name);neutral(w);
}
""")

    def test_coverage_treats_header_rows_as_disjoint_and_awards_as_a_subset(self):
        self.check(r"""
function make(complete,incomplete,header,assessed,ambiguous,unassessed,hAwards){
 const size=complete+incomplete+header;
 return {schema_version:1,status:assessed?"assessed":"unavailable",leads:[],coverage:{
 source_rows:size+1,decoded_rows:size,legacy_rows:1,unusable_award_rows:0,
 complete_date_rows:complete,incomplete_date_rows:incomplete,header_unattested_award_rows:header,
 bound_awards:assessed+ambiguous+unassessed,assessed_awards:assessed,ambiguous_awards:ambiguous,
 unassessed_awards:unassessed,header_unattested_awards:hAwards}};
}
const stat=r=>text(graph({[feature]:r}).id(p+"Status"));
const invalid=stat({...make(0,0,0,0,0,0,0),schema_version:99});
for(const c of [[0,0,1,0,0,0,0],[0,0,0,0,0,1,1],[0,0,1,0,0,2,2],[1,0,1,1,0,0,1],
 [0,0,2,0,0,2,1],[0,1,1,0,1,1,0],[1,0,1,1,1,1,1],[1,0,2,0,1,1,1]]){
 assert.equal(stat(make(...c)),invalid,"impossible: "+c);
}
// The same header-vetoed Award can own any number of otherwise-complete rows.
// A trusted complete row must not force assessment if this Award also has an unattested row.
for(const c of [[0,0,0,0,0,0,0],[0,0,1,0,0,1,1],[5,0,1,0,0,1,1],[1,1,2,1,0,2,1],
 [2,0,2,0,1,1,1],[0,1,3,0,1,1,1],[0,0,2,0,0,2,2]]){
 assert.notEqual(stat(make(...c)),invalid,"feasible: "+c);
}
const r=make(1,0,2,1,0,1,1);r.coverage.incomplete_date_rows=2;
assert.equal(stat(r),invalid,"unattested source rows cannot also count as ordinary incomplete rows");
""")

    def test_stale_print_never_substitutes_a_different_case_or_tab(self):
        self.check(r"""
const [one,two]=initial[feature].leads;
for(const why of ["clear","other","collapse","return","tab","snapshot","report","raw","rerender"]){
 const w=graph(initial);w.pick(one.case_id);const [,back]=w.route(label,p,one.case_id);
 w.id(p+"Detail").querySelector("button").click();assert(w.before().includes(one.case_id));
 if(why==="clear")w.choose(p,"");
 if(why==="other")w.choose(p,two.case_id);
 if(why==="collapse")w.open(p,false);
 if(why==="return")back.click();
 if(why==="tab")w.tab(1);
 if(why==="snapshot")w.data.snapshot_id="2".repeat(64);
 if(why==="report")w.data[feature]=structuredClone(w.data[feature]);
 if(why==="raw")w.data[feature].leads[0].observations[0].raw_award_published_date="31/02/2026";
 if(why==="rerender")w.render(p);
 neutral(w);
}
""")


if __name__ == "__main__":
    unittest.main()
