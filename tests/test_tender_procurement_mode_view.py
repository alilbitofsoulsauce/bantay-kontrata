"""Private procurement-mode evidence navigation and print on real staged comparisons."""
import json
import subprocess
import unittest

import test_refresh_official as stage
import test_source_audit_case_return as shared
from tender_procurement_mode_audit import audit_tender_procurement_modes as audit
from test_tender_procurement_mode_audit import DIRECT, PUBLIC, archive, notice
from tools.audit_award_ntp_chronology import report as ntp_report
from tools.audit_tender_procurement_modes import report


COMMON = r"""
const p="tenderProcurementModeAudit",feature="tender_procurement_mode_audit",
 ntp="awardNtpChronologyAudit",ntpKey="award_ntp_chronology_audit",
 t="philgeps:tender:610",a="philgeps:award:610";
panels.push(ntp,p);
const opts=(w,k)=>w.id(k+"Select").children.filter(e=>e.value).map(e=>e.value);
function graph(f){fixture=structuredClone(f);return world();}
function route(w,l){w.pick(l.case_id);const qs=all(w.id(idx+"Detail")).filter(e=>e.tag==="button");
 assert.equal(qs.length,1);assert.match(text(qs[0]),/mode/i);return w.route(text(qs[0]),p,l.case_id);}
function neutral(w){const s=w.before();assert(!s.includes("philgeps:")&&!s.includes("PRIVATE_SENTINEL"),s);w.after();}
function compare(n,l,printing=false){
 const s=text(n);assert(s.includes(l.case_id),s);assert(!s.includes(a)&&!s.includes("PRIVATE_SENTINEL"),s);
 assert(!all(n).some(e=>e.tag==="a"&&/^https?:/i.test(e.href||e.getAttribute("href")||"")),"no invented external route");
 assert(!all(n).some(e=>e.tag==="textarea"),"no fallback or worksheet before activation");
 const controls=all(n).filter(e=>e.classList.contains("source-locator-save"));
 assert.equal(controls.length,printing?0:l.observations.length,"one screen locator per citation, none in print");
 assert(!/(?:changed|switched) from (?:Public Bidding|Direct Contracting)|original mode:|revised mode:/i.test(s),s);
 assert.match(s,/dated/i);assert.match(s,/supplement|decision/i);
 const lis=all(n).filter(e=>e.tag==="li");assert.equal(lis.length,l.observations.length);
 for(const row of l.observations){
   const li=lis.find(e=>{const v=text(e);return v.includes(row.source_release)&&v.includes(row.source_sha256)&&
      new RegExp("row[^0-9]{0,35}"+row.source_record_number+"\\b","i").test(v);});
   assert(li,"Missing source citation: "+JSON.stringify(row));const raw=Object.entries(row).filter(([k])=>k.startsWith("raw_"));
   assert.equal(raw.length,10);assert.deepEqual(all(li).filter(e=>e.tag==="strong").map(e=>e.textContent).sort(),
      raw.map(([,v])=>v).sort(),"all ten original literal cells, including blanks, remain bound to one row");
   const values=all(li).filter(e=>e.tag==="strong");
   const pairs=[["Bid Reference","bid_reference"],["Procurement Mode","procurement_mode"],
     ["Applicable Procurement Rules","applicable_procurement_rules"],["Funding Source","funding_source"],
     ["Funding Instrument","funding_instrument"],["Notice Title","notice_title"],["Classification","classification"],
     ["Solicitation Number","solicitation_number"],["Business Category","business_category"],["Procurement Category","procurement_category"]];
   for(const [caption,k] of pairs){
      assert(values.some(e=>{const siblings=e.parentElement.children,i=siblings.indexOf(e);
        return i>0&&text(siblings[i-1])===caption+" (raw cell)"&&e.textContent===row["raw_"+k];}),
        "literal cell bound to correct role: "+k);
   }
   if(row.observed_at){assert(text(li).includes(row.observed_at));assert.match(text(li),/import/i);}
 }
}
"""


@unittest.skipUnless(shared.index.NODE, "Node.js required for shipped dashboard JavaScript")
class TenderProcurementModeViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = stage.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        base = fx.fixture_base()
        cls.missing = report(base)

        def row(ref, label, **overrides):
            return notice(ref, label, **{"Notice Title": "  Pumps &amp; valves &lt;lot&gt;  ",
                          "Business Category": "Goods &amp;#67; parts", **overrides})

        # Same quarter, two genuinely different byte streams. A qualified bid is
        # absent from the ranked queue, but a different Award can have the same number.
        f1 = fx.source("file-a.csv", row("610", DIRECT, **{
            "Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "national\r\nmultiline"}),
            row(" 00610 ", PUBLIC), row("610", PUBLIC), row("611", "Small Value Procurement"),
            row("612", PUBLIC), row("902", PUBLIC, **{"Award Reference No.": "610",
                "Award Date": "21/10/2026", "Notice to Proceed Date": "20/10/2026",
                "Award Title": "PRIVATE_SENTINEL", "Awardee Organization Name": "PRIVATE_SENTINEL"}))
        f2 = fx.source("file-b.csv", row("610", DIRECT),
            row("611", "Negotiated Procurement - Small Value Procurement"), row("612", DIRECT))
        s1, _ = fx.stage(base, f1, "one")
        s2, _ = fx.stage(s1, f2, "two")
        aliased, _ = fx.stage(s2, f1, "alias", "2027Q1")
        cls.unavailable = report(s1)
        cls.reports = {"tender_procurement_mode_audit": report(aliased),
                       "award_ntp_chronology_audit": ntp_report(aliased)}
        cls.doc = cls.reports["tender_procurement_mode_audit"]
        assert [l["case_id"] for l in cls.doc["leads"]] == ["philgeps:tender:610", "philgeps:tender:612"]
        assert [l["case_id"] for l in cls.reports["award_ntp_chronology_audit"]["leads"]] == ["philgeps:award:610"]
        rows, eds = archive(aliased)
        # Hold the row identities and literal cells fixed, reverse the import
        # stamps relative to deterministic presentation order, then regenerate
        # with the real producer instead of deriving a chronology in the UI.
        order = list(dict.fromkeys((o["source_release"], o["source_sha256"])
                     for o in cls.doc["leads"][0]["observations"]))
        times = {key: f"2028-01-0{len(order)-i}T09:00:00Z" for i, key in enumerate(order)}
        for e in eds:
            key = (e["release"], e["source_sha256"])
            if key in times:
                e["observed_at"] = times[key]
        for e in rows:
            key = (e["source_release"], e["source_sha256"])
            if key in times:
                e["observed_at"] = times[key]
        cls.reversed_times = audit(rows, eds)
        for e in rows:
            if e["case_ids"].get("tender") in ("philgeps:tender:610", "philgeps:tender:612"):
                e["values"]["procurement_mode"] = PUBLIC
        cls.zero = audit(rows, eds)
        assert cls.zero["status"] == "assessed" and not cls.zero["leads"]

    def check(self, script, f=None, demo=False):
        # Emulate the generic node constructor's entity decoding. Literal source
        # cells must be assigned as textContent; treating one as UI copy is a bug.
        harness = shared.HARNESS.replace("textContent:String(txt)",
            'textContent:String(txt).replaceAll("&lt;","<").replaceAll("&gt;",">").replaceAll("&amp;","&")')
        if demo:
            harness = harness.replace("publicReviewDemo:false", "publicReviewDemo:true")
        program = "const initial=" + json.dumps(self.reports if f is None else f) + ";let fixture;\n" + harness + COMMON + script
        run = subprocess.run([shared.index.NODE, "-", str(shared.index.ROOT / "dashboard_template.html")],
                             cwd=shared.index.ROOT, input=program, encoding="utf8", capture_output=True, timeout=40)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_exact_typed_navigation_screen_and_print_retain_all_literal_source_cells(self):
        self.check(r"""
assert(html.includes('for="tenderProcurementModeAuditSelect"'));
const w=graph(initial),leads=initial[feature].leads;assert.deepEqual(opts(w,p),leads.map(l=>l.case_id));
assert.deepEqual(opts(w,idx).sort(),[a,t,"philgeps:tender:612"].sort());
for(const l of leads){
 const [start,back]=route(w,l),detail=w.id(p+"Detail");compare(detail,l);
 const btn=detail.querySelector("button");assert.match(text(btn),/print/i);btn.click();w.before();
 const print=w.id("printDossier");compare(print,l,true);assert(!text(print).includes("Back to source audit case"));
 assert(!text(print).includes(leads.find(q=>q!==l).case_id));
 back.click();assert.strictEqual(w.document.activeElement,start);neutral(w);
}
w.pick(a);const question=all(w.id(idx+"Detail")).find(e=>e.tag==="button");
assert.match(text(question),/proceed/i);const [,back]=w.route(text(question),ntp,a);
assert(!text(w.id(ntp+"Detail")).includes(t));back.click();neutral(w);
""")

    def test_import_order_is_not_an_order_of_procurement_events(self):
        self.check(r"""
const [old,changed]=initial;const orig=old.leads[0],l=changed.leads[0];
const noStamp=o=>{const {observed_at,...rest}=o;return rest;};
assert.deepEqual(l.observations.map(noStamp),orig.observations.map(noStamp));
const stamps=l.observations.map(o=>o.observed_at);assert.deepEqual([...stamps].sort().reverse(),stamps);
const w=graph({[feature]:changed});route(w,l);compare(w.id(p+"Detail"),l);
w.id(p+"Detail").querySelector("button").click();w.before();compare(w.id("printDossier"),l,true);
""", [self.doc, self.reversed_times])

    def test_unknown_omitted_assessed_zero_and_demo_are_not_findings(self):
        self.check(r"""
const statuses=[];
for(const doc of [null,initial.missing,initial.unavailable,initial.zero]){
 const w=graph(doc?{[feature]:doc}:{});assert.deepEqual(opts(w,p),[]);assert.deepEqual(opts(w,idx),[]);
 assert(!text(w.id(p+"Detail")));neutral(w);statuses.push(text(w.id(p+"Status")));
}
assert.equal(new Set(statuses).size,4,statuses);assert.match(statuses[0],/not included/i);
assert.match(statuses[1],/unavailable/i);assert.match(statuses[3],/no |0 /i);
""", {"missing": self.missing, "unavailable": self.unavailable, "zero": self.zero})
        self.check('const w=graph(initial);assert.deepEqual(opts(w,p),[]);assert.deepEqual(opts(w,idx),[]);neutral(w);',
                   demo=True)

    def test_invalid_leads_or_coverage_withhold_whole_packet_not_sibling_award(self):
        self.check(r"""
const bad={
 wrongRole:r=>r.leads[0].case_id=a,
 noncanon:r=>r.leads[0].case_id="philgeps:tender:0610",
 wrongField:r=>r.leads[0].field="method", verdict:r=>r.leads[0].status="changed",
 wrongLabel:r=>r.leads[0].labels[0]="Negotiated Procurement",
 duplicates:r=>r.leads.push(structuredClone(r.leads[0])),
 suppliedEmpty:r=>r.leads[0].observations=[],
 unknownScope:r=>r.leads[0].observations.forEach(o=>o.raw_notice_title="N/A"),
 corruptScope:r=>r.leads[0].observations.forEach(o=>o.raw_notice_title="Pumps\u0002"),
 lossy:r=>r.leads[0].observations.forEach(o=>o.raw_business_category="Parts\ufffd"),
 otherScope:r=>r.leads[0].observations[0].raw_notice_title+=" phase 2",
 absentRules:r=>r.leads[0].observations.forEach(o=>o.raw_applicable_procurement_rules=""),
 otherInstrument:r=>r.leads[0].observations.forEach(o=>o.raw_funding_instrument+=" "),
 missingCell:r=>delete r.leads[0].observations[0].raw_solicitation_number,
 sameNumberAward:r=>r.leads[0].observations[0].raw_bid_reference="000612",
 unsupportedMode:r=>r.leads[0].observations[0].raw_procurement_mode="Small Value Procurement",
 onlyOneLabel:r=>r.leads[0].observations.forEach(o=>o.raw_procurement_mode="Public Bidding"),
 digest:r=>r.leads[0].observations[0].source_sha256="X".repeat(64),
 row:r=>r.leads[0].observations[0].source_record_number="01",
 dupRow:r=>r.leads[0].observations.push(structuredClone(r.leads[0].observations[0])),
 aliasRaw:r=>r.leads[0].observations.find(o=>o.source_release==="2027Q1").raw_bid_reference="00000610",
 missingAlias:r=>r.leads[0].observations.splice(r.leads[0].observations.findIndex(o=>o.source_release==="2027Q1"),1),
 fileConflict:r=>r.leads[0].observations.filter(o=>o.source_record_number==="2").forEach(o=>o.raw_procurement_mode="Direct Contracting"),
 onlyAlias:r=>r.leads[0].observations=r.leads[0].observations.filter(o=>o.raw_procurement_mode==="Public Bidding"),
 badStamp:r=>r.leads[0].observations[0].observed_at="2025-02-29T00:00:00Z",
 sharedPhysicalRow:r=>{const x=r.leads[0].observations[0];for(const o of r.leads[1].observations)
     if(o.source_sha256===x.source_sha256)o.source_record_number=x.source_record_number;},
 unsafe:r=>r.coverage.decoded_rows=2**53,
 partition:r=>r.coverage.unassessed_tenders++,
 impossibleDecoded:r=>{r.coverage.decoded_rows=1;r.coverage.source_rows=1+r.coverage.legacy_rows;},
 falseUnavailable:r=>r.status="unavailable", bogusReason:r=>r.reason="observation_archive_unavailable",
};
for(const [name,fn] of Object.entries(bad)){
 const f=structuredClone(initial);fn(f[feature]);const w=graph(f);assert.deepEqual(opts(w,p),[],name);
 assert.deepEqual(opts(w,idx),[a],name);assert(!text(w.id(p+"Detail")),name);neutral(w);
}
""")

    def test_coverage_must_account_for_every_bound_tender_without_hidden_leads(self):
        self.check(r"""
const c=(boundRows,assessed,ambiguous,unassessed)=>({
 schema_version:1,status:assessed?"assessed":"unavailable",leads:[],coverage:{
 source_rows:boundRows+2,decoded_rows:boundRows+1,legacy_rows:1,unusable_tender_rows:1,
 bound_tenders:assessed+ambiguous+unassessed,assessed_tenders:assessed,ambiguous_tenders:ambiguous,
 unassessed_tenders:unassessed}});
const status=r=>text(graph({[feature]:r}).id(p+"Status"));
const invalid=status({...c(0,0,0,0),schema_version:2});
for(const counts of [[1,1,0,0],[1,0,1,0],[1,0,0,2],[3,1,1,0],[1,0,0,0]]){
 assert.equal(status(c(...counts)),invalid,counts.join(","));
}
for(const counts of [[0,0,0,0],[2,1,0,0],[2,0,1,0],[1,0,0,1],[5,1,1,1],[3,1,0,0]]){
 assert.notEqual(status(c(...counts)),invalid,counts.join(","));
}
""")

    def test_stale_selection_and_ambient_print_do_not_substitute_a_case(self):
        self.check(r"""
const [l,other]=initial[feature].leads;
for(const why of ["clear","another","collapse","return","tab","snapshot","report","render","raw"]){
 const w=graph(initial),[,back]=route(w,l);const btn=w.id(p+"Detail").querySelector("button");
 btn.click();assert(w.before().includes(t));
 if(why==="clear")w.choose(p,"");if(why==="another")w.choose(p,other.case_id);
 if(why==="collapse")w.open(p,false);if(why==="return")back.click();if(why==="tab")w.tab(1);
 if(why==="snapshot")w.data.snapshot_id="3".repeat(64);
 if(why==="report")w.data[feature]=structuredClone(w.data[feature]);if(why==="render")w.render(p);
 if(why==="raw")w.data[feature].leads[0].observations[0].raw_notice_title="mutated";
 neutral(w);
}
""")


if __name__ == "__main__":
    unittest.main()
