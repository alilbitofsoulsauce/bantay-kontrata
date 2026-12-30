"""Exact private routing, coverage and calendar-day evidence for the source-only NTP audit."""
import copy
import json
import subprocess
import unittest

import test_refresh_official as stage
import test_source_audit_case_return as shared
from award_ntp_chronology_audit import audit_award_ntp_chronology as audit
from test_award_ntp_chronology_audit import archive, record
from tools.audit_award_ntp_chronology import report
from tools.audit_tender_closing_clocks import report as clock_report


COMMON = r"""
const feature="award_ntp_chronology_audit",p="awardNtpChronologyAudit",aw="philgeps:award:610",
      te="philgeps:tender:610",label="Recorded Notice to Proceed before Award Date";
if(!panels.includes(p))panels.push(p);
function graph(r){fixture=r;return world();}
const opt=(w,k)=>w.id(k+"Select").children.filter(x=>x.value).map(x=>x.value);
function neutral(w){const s=w.before();assert(!s.includes("philgeps:")&&!s.includes("PRIVATE_UNRELATED"),s);w.after();}
function validateDetail(n,l){
 const words=text(n);
 assert(words.includes(l.case_id)&&!words.includes(te)&&!words.includes("PRIVATE_UNRELATED"),words);
 assert(words.includes(l.award_date)&&words.includes(l.notice_to_proceed_date),words);
 assert(!all(n).some(e=>e.tag==="a"&&/^https?:/i.test(e.href||e.getAttribute("href")||"")),"no invented notice URL");
 const rows=all(n).filter(e=>e.tag==="li");
 for(const o of l.observations){
   const line=rows.find(e=>{const t=text(e);
     const raw=[o.raw_award_reference,o.raw_award_date,o.raw_notice_to_proceed_date];
     return t.includes(o.source_release)&&t.includes(o.source_sha256)&&
       new RegExp("row[^0-9]{0,35}"+o.source_record_number+"\\b","i").test(t)&&
       (!o.observed_at||t.includes(o.observed_at))&&raw.every(v=>all(e).some(x=>
           [v,JSON.stringify(v)].some(s=>x.textContent.includes(s))));
   });assert(line,"original cells, release, digest and logical row must travel together: "+JSON.stringify(o));
 }
}
"""


@unittest.skipUnless(shared.index.NODE, "Node.js required for the shipped dashboard JS")
class AwardNtpChronologyViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = stage.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        base = fx.fixture_base()
        cls.missing = report(base)
        a = fx.source("a.csv", record("905", "", "", **{"Procuring Entity (PE)": "OTHER BUYER",
                                                          "Award Title": "skipped\r\nmultiline"}),
                      record(" 00610 ", "\t21/10/2026 8:05 AM", " 20/10/2026 ", bid="610",
                             **{"Closing Date": "19/10/2026 09:00", "Award Title": "PRIVATE_UNRELATED"}),
                      record("611", "2/3/2024", "29/2/2024 0:09:59", bid="811"),
                      record("612", "21/10/2026", "", bid="812"))
        b = fx.source("b.csv", record("612", "", "20/10/2026", bid="812"),
                      stage.source_fields("610", **{"Closing Date": "19/10/2026 15:00"}))
        first, _ = fx.stage(base, a, "first")
        latest, _ = fx.stage(first, b, "second", "2027Q1")
        aliased, _ = fx.stage(latest, a, "alias", "2027Q2")
        cls.doc, cls.clock = report(aliased), clock_report(aliased)
        assert [x["award_reference"] for x in cls.doc["leads"]] == ["610", "611"]
        assert [x["case_id"] for x in cls.clock["leads"]] == ["philgeps:tender:610"]
        assert cls.doc["coverage"]["unassessed_awards"] == 1  # 612 has only split partials.
        cls.rows, cls.editions = archive(aliased)

    def check(self, script, reports=None, *, demo=False):
        if reports is None:
            reports = {"award_ntp_chronology_audit": self.doc, "tender_closing_clock_audit": self.clock}
        harness = shared.HARNESS.replace("publicReviewDemo:false", "publicReviewDemo:true") if demo else shared.HARNESS
        program = "const initial=" + json.dumps(reports) + ";let fixture;\n" + harness + COMMON + script
        run = subprocess.run([shared.index.NODE, "-", str(shared.index.ROOT / "dashboard_template.html")],
                             cwd=shared.index.ROOT, input=program, encoding="utf8", capture_output=True, timeout=45)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_exact_source_screen_print_and_keyboard_return_no_cross_type_or_split_pair(self):
        self.check(r"""
assert(html.includes('for="awardNtpChronologyAuditSelect"'),"picker has an explicit label");
const w=graph(initial),leads=initial[feature].leads;
assert.deepEqual(opt(w,p),leads.map(l=>l.case_id));
assert.deepEqual(opt(w,idx).sort(),[aw,"philgeps:award:611",te].sort());
for(const l of leads){
 w.pick(l.case_id);const [origin,back]=w.route(label,p,l.case_id);
 const detail=w.id(p+"Detail");validateDetail(detail,l);
 const b=detail.querySelector("button");assert.match(text(b),/print/i);b.click();w.before();
 const print=w.id("printDossier");validateDetail(print,l);
 assert(!text(print).includes(leads.find(q=>q!==l).case_id));assert(!text(print).includes("Back to source audit case"));
 back.click();assert.strictEqual(w.document.activeElement,origin);neutral(w);
}
w.pick(te);const questions=all(w.id(idx+"Detail")).filter(n=>n.tag==="button");
assert.equal(questions.length,1);assert(!/proceed/i.test(text(questions[0])));
const [,ret]=w.route(text(questions[0]),clock,te+"|2026-10-19");ret.click();neutral(w);
""")

    def test_calendar_parser_accepts_actual_producer_full_year_range_leap_days_and_clocks(self):
        # Pass through the actual source parser; don't fabricate the expected ISO date in JavaScript.
        cases = [("2/1/0001", "\t1/1/0001 12:00 am\t"), ("1/3/0004", "29/2/0004 9:09 pm"),
                 ("1/1/0100 0:00", "31/12/0099"), ("1/3/1900", "28/2/1900 23:59:59"),
                 ("29/2/2000 12:00:00 PM", "28/2/2000"), ("31/12/9999", "30/12/9999 00:00")]
        reports = []
        for award_day, ntp_day in cases:
            rows = copy.deepcopy(self.rows)
            for row in rows:
                if row["case_ids"].get("award") == "philgeps:award:610":
                    row["values"].update(award_date=award_day, notice_to_proceed_date=ntp_day)
            doc = audit(rows, self.editions)
            self.assertEqual(doc["leads"][0]["case_id"], "philgeps:award:610")
            reports.append(doc)
        self.check(r"""
for(const r of initial){const w=graph({[feature]:r}),l=r.leads[0];
 assert(opt(w,p).includes(aw),JSON.stringify(l));w.open(p,true);w.choose(p,aw);validateDetail(w.id(p+"Detail"),l);}
""", reports)

    def test_absent_missing_legacy_zero_and_demo_are_not_invalid_or_fabricated_findings(self):
        self.check(r"""
const c=Object.fromEntries(Object.keys(initial.valid.coverage).map(k=>[k,0]));
const legacy={schema_version:1,status:"unavailable",coverage:{...c,source_rows:1,legacy_rows:1},leads:[]};
const zero={schema_version:1,status:"assessed",coverage:{...c,source_rows:1,decoded_rows:1,bound_awards:1,
            assessed_awards:1,complete_date_rows:1},leads:[]};
const statuses=[];
for(const r of [undefined,initial.missing,legacy,zero]){
 const w=graph(r===undefined?{}:{[feature]:r});assert.equal(opt(w,p).length,0);
 assert.equal(opt(w,idx).length,0);assert(!text(w.id(p+"Detail")));neutral(w);
 statuses.push(text(w.id(p+"Status")));
}
assert.equal(new Set(statuses).size,4,statuses.join("; "));assert.match(statuses[0],/not included/i);
assert.match(statuses[1],/unavailable/i);assert.match(statuses[3],/no |0 /i);
""", {"valid": self.doc, "missing": self.missing})
        self.check(r"""
const w=graph(initial);assert.equal(opt(w,p).length,0);assert.equal(opt(w,idx).length,0);
w.open(p,true);w.choose(p,aw);assert(!text(w.id(p+"Detail")));neutral(w);
""", demo=True)

    def test_malformed_and_incoherent_packets_do_not_hide_valid_tender(self):
        self.check(r"""
const bad={
 caseType:r=>r.leads[0].case_id=te, leadingID:r=>r.leads[0].award_reference="0610",
 verdict:r=>r.leads[0].status="proven", falseDate:r=>r.leads[0].award_date="2026-10-22",
 equalDays:r=>r.leads[0].notice_to_proceed_date=r.leads[0].award_date,
 duplicateLead:r=>r.leads.push(structuredClone(r.leads[0])), noAnchor:r=>r.leads[0].observations=[],
 ref:r=>r.leads[0].observations[0].raw_award_reference="0611",
 bom:r=>r.leads[0].observations[0].raw_award_reference="\uFEFF610",
 invalidDigest:r=>r.leads[0].observations[0].source_sha256="z".repeat(64),
 invalidRow:r=>r.leads[0].observations[0].source_record_number="02",
 invalidTimestamp:r=>r.leads[0].observations[0].observed_at="1900-02-29T10:00:00Z",
 editionStamp:r=>r.leads[0].observations[0].observed_at="2026-12-01T10:00:00Z",
 duplicateRow:r=>r.leads[0].observations.push({...r.leads[0].observations[0]}),
 sharedPhysicalRow:r=>r.leads[1].observations.forEach(o=>o.source_record_number=r.leads[0].observations[0].source_record_number),
 aliasMissing:r=>r.leads[0].observations.pop(),
 aliasDisagreement:r=>r.leads[0].observations[0].raw_award_date="21/10/2026 08:05 AM",
 badPartition:r=>r.coverage.unassessed_awards++, unsafe:r=>r.coverage.source_rows=2**53,
 noCompleteCapacity:r=>{r.coverage.complete_date_rows--;r.coverage.incomplete_date_rows++;},
 hiddenAssessed:r=>{r.coverage.assessed_awards++;r.coverage.bound_awards++;},
 uncitedComplete:r=>{r.coverage.complete_date_rows++;r.coverage.decoded_rows++;r.coverage.source_rows++;},
 falseUnavailable:r=>r.status="unavailable", archiveReasonWithAssessedCoverage:r=>r.reason="observation_archive_unavailable",
};
for(const s of ["2026-10-21","21/10/0000","31/02/2026","29/02/1900","21/10/2026 24:00","21/10/2026 00:01 AM",
 "21/10/2026 1:03:60","21/10/2026 1:3","21/10/2026\n","21/10/2026\u00A0","２１/１０/２０２６"]){
 bad["raw date "+JSON.stringify(s)]=r=>{for(const o of r.leads[0].observations)o.raw_award_date=s;};
}
for(const [name,change] of Object.entries(bad)){
 const r=structuredClone(initial[feature]);change(r);const w=graph({...initial,[feature]:r});
 assert.equal(opt(w,p).length,0,name);assert.deepEqual(opt(w,idx),[te],name);
 assert(!text(w.id(p+"Detail")),name);assert.match(text(w.id(p+"Status")),/invalid|withheld|unavailable|inconsistent|malformed|could not|cannot/i,name);
 neutral(w);
}
""")

    def test_suppressed_leads_do_not_hide_impossible_coverage(self):
        self.check(r"""
const src=initial[feature], keys=Object.keys(src.coverage);
function make(complete,incomplete,assessed,ambiguous,unassessed){
 const c=Object.fromEntries(keys.map(k=>[k,0]));
 Object.assign(c,{source_rows:complete+incomplete,decoded_rows:complete+incomplete,complete_date_rows:complete,
   incomplete_date_rows:incomplete,bound_awards:assessed+ambiguous+unassessed,ambiguous_awards:ambiguous,
   assessed_awards:assessed,unassessed_awards:unassessed});
 return {schema_version:1,status:assessed?"assessed":"unavailable",coverage:c,leads:[]};
}
// Ambiguity needs either a malformed/contradictory partial row or two different complete
// rows; an unassessed award needs at least one incomplete one. Nothing here is a lead.
const rejected=text(graph({[feature]:{...make(0,0,0,0,0),schema_version:-1}}).id(p+"Status"));
for(const c of [[1,0,0,1,0],[2,0,1,1,0],[2,1,1,1,1],[2,0,1,0,1],[0,0,0,0,1],[1,1,0,0,1],[0,1,0,0,0]]){
 const w=graph({[feature]:make(...c)});assert.equal(text(w.id(p+"Status")),rejected,c.join(","));
}
for(const c of [[2,0,0,1,0],[1,1,1,1,0],[0,1,0,0,1],[2,1,1,0,1],[0,0,0,0,0]]){
 const w=graph({[feature]:make(...c)});assert.notEqual(text(w.id(p+"Status")),rejected,c.join(","));
}
""")

    def test_stale_print_never_substitutes_a_different_case_or_tab(self):
        self.check(r"""
const [one,two]=initial[feature].leads;
for(const why of ["clear","other","collapse","return","tab","snapshot","report","rerender"]){
 const w=graph(initial);w.pick(one.case_id);const [,back]=w.route(label,p,one.case_id);
 w.id(p+"Detail").querySelector("button").click();assert(w.before().includes(one.case_id));
 if(why==="clear")w.choose(p,"");
 if(why==="other")w.choose(p,two.case_id);
 if(why==="collapse")w.open(p,false);
 if(why==="return")back.click();
 if(why==="tab")w.tab(1);
 if(why==="snapshot")w.data.snapshot_id="2".repeat(64);
 if(why==="report")w.data[feature]=structuredClone(w.data[feature]);
 if(why==="rerender")w.render(p);
 neutral(w);
}
""")


if __name__ == "__main__":
    unittest.main()
