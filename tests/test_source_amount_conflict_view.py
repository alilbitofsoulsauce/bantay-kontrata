"""Exact same-role source amount conflicts: actual emitter -> shipped reviewer panel."""
import json
import subprocess
import unittest

import test_refresh_official as staging
import test_source_audit_case_return as shared
from test_source_amount_conflict_audit import bundle
from source_amount_conflict_audit import audit_source_amount_conflicts
from tools.audit_source_amount_conflicts import report
from tools.audit_award_contract_periods import report as period_report


# Share the source-index tests' connected DOM, event bubbling and private-read traps.
# Render the new panel through its production initializer, not a copy of its logic.
COMMON = r"""
const panel="sourceAmountConflictAudit", feature="source_amount_conflict_audit";
if(!panels.includes(panel))panels.push(panel);
const a501="philgeps:award:501",t501="philgeps:tender:501";
const key=l=>l.case_id+"|"+l.field;
const opt=(w,k)=>w.id(k+"Select").children.filter(n=>n.value).map(n=>n.value);
function graph(reports){fixture=reports;return world();}
function moneyString(cents){
  const x=cents.padStart(3,"0");
  return x.slice(0,-2)+"."+x.slice(-2);
}
function exact(where,lead,other){
 const display=text(where);
 assert(display.includes(lead.case_id)&&!display.includes(other.case_id),"exact typed case");
 assert.match(display,lead.field==="contract_amount_php"?/award.{0,18}(?:contract|amount)|contract amount/i:/approved budget|notice.{0,18}ABC|tender.{0,14}ABC/i);
 const summary=all(where).find(e=>e.tag==="p"&&text(e).includes("Distinct values (not a revision timeline):"));
 assert(summary,"dedicated exact-value summary");
 for(const value of lead.values_centavos) assert(text(summary).replaceAll(",","").includes("₱"+moneyString(value)),value);
 assert(!all(where).some(e=>e.tag==="a"&&/^https?:/i.test(e.href||e.getAttribute("href")||"")),"no generated URLs");
 // Require row anchors alongside their own raw values, not two disconnected lists of metadata.
 for(const o of lead.observations){
   const group=all(where).find(n=>n.tag==="li"&&text(n).includes(o.source_sha256)&&
      text(n).includes(o.source_release)&&new RegExp("row[^0-9]{0,24}"+o.source_record_number+"\\b","i").test(text(n))&&
      [o.raw_value,JSON.stringify(o.raw_value)].some(raw=>all(n).some(el=>el.textContent.includes(raw)))&&
      [o.raw_reference,JSON.stringify(o.raw_reference)].some(raw=>all(n).some(el=>el.textContent.includes(raw))));
   assert(group,"same anchor, exact literal cells: "+JSON.stringify(o));assert(text(group).replaceAll(",","").includes("Exact amount: ₱"+moneyString(o.amount_centavos)),"exact normalized amount on its own anchor");
   if(o.observed_at)assert(text(group).includes(o.observed_at));
 }
 assert(!display.includes("SYNTHETIC_PRIVATE_TEXT"));
}
function clean(w){assert(!w.before().includes("philgeps:"),"ambient print must not substitute a case");w.after();}
"""


@unittest.skipUnless(shared.index.NODE, "Node.js is required to run the shipped reviewer JavaScript")
class SourceAmountConflictViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)

        def row(award, bid, amount, abc):
            return {**staging.award_fields(bid, award, amount),
                    "Approved Budget of the Contract": abc,
                    "Contract Effectivity Date": "20/10/2026",
                    "Contract End Date": "19/10/2026",
                    "Award Title": "SYNTHETIC_PRIVATE_TEXT"}

        first = f.source("A.csv", staging.source_fields("7", **{
            "Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "quoted\nmultiline"}),
            row(" 00501 ", "501", " \u20b1 1,000.01 ", "1,900.10"))
        second = f.source("B.csv", row("501", " 00501 ", "1000.02", "1850.10"))
        a, _ = f.stage(f.fixture_base(), first, "stage-a")
        b, _ = f.stage(a, second, "stage-b", "2027Q1")
        both, _ = f.stage(b, first, "stage-alias", "2027Q2")
        cls.doc = report(both)
        cls.period = period_report(both)
        if len(cls.doc["leads"]) != 2 or not cls.period["leads"]:
            raise AssertionError("Expected two typed monetary leads and a sibling period route")

    def check(self, script, doc=None):
        payload = {"source_amount_conflict_audit": self.doc if doc is None else doc,
                   "award_contract_period_audit": self.period}
        js = "const initial=" + json.dumps(payload) + ";let fixture;\n" + shared.HARNESS + COMMON + script
        r = subprocess.run([shared.index.NODE, "-", str(shared.index.ROOT / "dashboard_template.html")],
                           input=js, encoding="utf8", capture_output=True, cwd=shared.index.ROOT, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_unscored_same_number_routes_exact_rows_and_print(self):
        self.check(r"""
assert(html.includes('for="sourceAmountConflictAuditSelect"'),"native label targets the new picker");
const w=graph(initial),doc=initial[feature];
assert.deepEqual(opt(w,panel).sort(),doc.leads.map(key).sort());
assert.deepEqual(opt(w,idx).sort(),[a501,t501].sort());
for(const l of doc.leads){
 w.pick(l.case_id);
 const [origin,back]=w.route("Different recorded amounts",panel,key(l));
 if(l.case_id===a501)assert.notStrictEqual(origin,w.origin("Reversed contract period"));
 const detail=w.id(panel+"Detail"),other=doc.leads.find(x=>x!==l);
 exact(detail,l,other);
 const btn=detail.querySelector("button");assert(btn);btn.click();
 assert(w.before().includes(l.case_id));exact(w.id("printDossier"),l,other);
 assert(!w.before().includes("Back to source audit case"));
 back.click();assert.strictEqual(w.document.activeElement,origin);clean(w);
}
""")

    def test_large_cent_strings_are_never_number_rounded(self):
        big = "9" * 4500
        # Both the ordinary JS-safe boundary and the unbounded producer representation.
        a = [("501", "90,071,992,547,409.92", "501", big + ".01")]
        b = [("501", "90071992547409.93", "501", big + ".02")]
        doc = audit_source_amount_conflicts(*bundle(("2026Q4", "a", a), ("2027Q1", "b", b)))
        self.check(r"""
const w=graph(initial), leads=initial[feature].leads;
assert.equal(opt(w,panel).length,2);
for(const lead of leads){
 w.open(panel,true);w.choose(panel,key(lead));
 const d=w.id(panel+"Detail"),other=leads.find(x=>x!==lead);exact(d,lead,other);
 d.querySelector("button").click();w.before();exact(w.id("printDossier"),lead,other);w.after();
}
""", doc)

    def test_coverage_and_unavailability_are_not_a_finding_or_clearance(self):
        self.check(r"""
const c=Object.fromEntries(Object.keys(initial[feature].coverage).map(k=>[k,0]));
const none={schema_version:1,status:"unavailable",coverage:{...c,source_rows:2,legacy_rows:2},leads:[]};
const equal={...none,status:"assessed",coverage:{...c,bound_case_fields:1,assessed_case_fields:1,decoded_rows:2,source_rows:2}};
const statuses=[];
for(const r of [undefined,{...none,coverage:null,reason:"observation_archive_unavailable"},none,equal]){
 const w=graph(r===undefined?{}:{[feature]:r});assert.equal(opt(w,panel).length,0);
 assert.equal(opt(w,idx).length,0);assert(!text(w.id(panel+"Detail")));
 statuses.push(text(w.id(panel+"Status")));clean(w);
}
assert.equal(new Set(statuses).size,4);assert.match(statuses[0],/not included/i);
assert.match(statuses[1],/unavailable/i);assert.match(statuses[3],/no |0 /i);
""")

    def test_incoherent_records_cannot_degrade_to_an_assessed_zero(self):
        self.check(r"""
const cases={
 role:r=>r.leads[0].field="approved_budget_php",
 reference:r=>r.leads[0].observations[0].raw_reference="0502",
 coerced:r=>r.leads[0].values_centavos[0]=Number(r.leads[0].values_centavos[0]),
 precision:r=>r.leads[0].observations[0].raw_value="1000.001",
 zero:r=>r.leads[0].observations[0].amount_centavos="0",
 grouping:r=>r.leads[0].observations[0].raw_value="1,0,00.01",
 strippedBom:r=>r.leads[0].observations[0].raw_reference="\uFEFF501",
 aliasSpelling:r=>r.leads[0].observations.find(o=>o.source_release==="2027Q2").raw_reference="501",
 aliasCoverage:r=>r.leads[0].observations.find(o=>o.source_release==="2027Q2").source_record_number="99",
 singleDigest:r=>{for(const o of r.leads[0].observations)o.source_sha256="a".repeat(64);},
 cents:r=>r.leads[0].observations[0].amount_centavos="100002",
 duplicateAnchor:r=>r.leads[0].observations.push({...r.leads[0].observations[0]}),
 reversed:r=>r.leads[0].values_centavos.reverse(),
 extra:r=>r.leads[0].values_centavos.push("9999999"),
 duplicateCase:r=>r.leads.push(structuredClone(r.leads[0])),
 wrongRows:r=>r.coverage.decoded_rows++,
 wrongGroups:r=>r.coverage.ambiguous_case_fields++,
 badSchema:r=>r.schema_version=true,
 status:r=>r.status="unavailable",
};
for(const [name,alter] of Object.entries(cases)){
 const r=structuredClone(initial[feature]);alter(r);
 const w=graph({[feature]:r}),status=text(w.id(panel+"Status"));
 assert.equal(opt(w,panel).length,0,name);assert.equal(opt(w,idx).length,0,name);
 assert.match(status,/invalid|malformed|inconsistent|withheld|unavailable|cannot|could not/i,name);
 assert(!text(w.id(panel+"Detail")),name);clean(w);
}
""")

    def test_hidden_coverage_requires_independent_physical_cell_capacity(self):
        first = [("501", "1.00", "", "")]
        alias = audit_source_amount_conflicts(*bundle(
            ("2026Q1", "a", first),
            ("2026Q2", "b", [("501", "1.01", "", "")]),
            ("2026Q3", "a", first)))
        # Three release rows, but only two physical rows. Both award cells
        # are used by the lead; the two remaining tender cells cannot bind
        # three distinct unassessed case-fields.
        one_digest_free = audit_source_amount_conflicts(*bundle(
            ("2026Q1", "a", [("551", "1", "551", "21"),
                            ("551", "1", "", ""), ("551", "1", "", "")]),
            ("2026Q2", "b", [("551", "2", "551", "22")])))
        # Two unused tender cells remain, but both belong to one digest.
        # They cannot support another independently assessed case-field.
        for doc, changed, count, rows in (
            (alias, {"bound_case_fields": 4, "unassessed_case_fields": 3}, 1, 3),
            (one_digest_free, {"bound_case_fields": 3, "assessed_case_fields": 3}, 2, 4),
        ):
            with self.subTest(changed=changed):
                self.assertEqual(doc["coverage"]["decoded_rows"], rows)
                self.assertEqual(doc["coverage"]["assessed_case_fields"], count)
                self.assertEqual(len(doc["leads"]), count)
                self.check("const changed=" + json.dumps(changed) + ";\n" + r"""
const original=graph({[feature]:initial[feature]});
assert.equal(opt(original,panel).length,initial[feature].leads.length);
const r=structuredClone(initial[feature]);Object.assign(r.coverage,changed);
const w=graph({[feature]:r});
assert.equal(opt(w,panel).length,0,"impossible physical cell capacity");
assert.equal(opt(w,idx).length,0);
assert.match(text(w.id(panel+"Status")),/invalid|malformed|inconsistent|withheld|unavailable|cannot|could not/i);
assert(!text(w.id(panel+"Detail")));clean(w);
""", doc)

    def test_no_stale_brief_after_selection_collapse_index_return_or_tab_change(self):
        self.check(r"""
const [one,two]=initial[feature].leads;
for(const why of ["clear","select","collapse","return","tab"]){
 const w=graph(initial);w.pick(one.case_id);
 const [,back]=w.route("Different recorded amounts",panel,key(one));
 const old=w.id(panel+"Detail").querySelector("button");old.click();
 assert(w.before().includes(one.case_id));
 if(why==="clear")w.choose(panel,"");
 if(why==="select")w.choose(panel,key(two));
 if(why==="collapse")w.open(panel,false);
 if(why==="return")back.click();
 if(why==="tab")w.tab(1);
 clean(w);
}
""")


if __name__ == "__main__":
    unittest.main()
