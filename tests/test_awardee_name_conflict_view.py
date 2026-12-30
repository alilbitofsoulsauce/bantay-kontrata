"""Source-only awardee-name comparison: actual staged reports and shipped browser controls."""
import json
import subprocess
import unittest

import test_refresh_official as staging
import test_source_audit_case_return as shared
from awardee_name_conflict_audit import audit_awardee_name_conflicts as audit
from test_awardee_name_conflict_audit import bundle
from tools.audit_awardee_name_conflicts import report
from tools.audit_tender_closing_clocks import report as clock_report


COMMON = r"""
const panel="awardeeNameConflictAudit",feature="awardee_name_conflict_audit";
if(!panels.includes(panel))panels.push(panel);
const aw="philgeps:award:610",te="philgeps:tender:610";
const opt=(w,p)=>w.id(p+"Select").children.filter(x=>x.value).map(x=>x.value);
function graph(r){fixture=r;return world();}
function start(w,l){w.pick(l.case_id);
 const button=all(w.id(idx+"Detail")).find(n=>n.tag==="button"&&/awardee.{0,16}name/i.test(text(n)));
 assert(button,"Awardee-name question only for the exact award");return w.route(text(button),panel,l.case_id);}
function neutral(w){const printed=w.before();assert(!printed.includes("philgeps:"),printed);w.after();}
function exact(n,l){
 const t=text(n);
 assert(t.includes(l.case_id)&&!t.includes(te)&&!t.includes("PRIVATE_UNRELATED"));
 assert(!all(n).some(x=>x.tag==="a"&&/^https?:/i.test(x.href||x.getAttribute("href")||"")),"no inferred link");
 for(const o of l.observations){
   const row=all(n).find(x=>x.tag==="li"&&text(x).includes(o.source_release)&&
       text(x).includes(o.source_sha256)&&new RegExp("row[^0-9]{0,30}"+o.source_record_number+"\\b","i").test(text(x))&&
       [o.raw_awardee,JSON.stringify(o.raw_awardee)].some(v=>all(x).some(e=>e.textContent.includes(v)))&&
       [o.raw_award_reference,JSON.stringify(o.raw_award_reference)].some(v=>all(x).some(e=>e.textContent.includes(v))));
   assert(row,"raw cells and original locator travel together: "+JSON.stringify(o));
   if(o.observed_at)assert(text(row).includes(o.observed_at));
 }
}
"""


@unittest.skipUnless(shared.index.NODE, "Node.js is required for the shipped reviewer JavaScript")
class AwardeeNameConflictViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)
        def row(ref, name, hour):
            return {**staging.award_fields("610", ref, "500"),
                    "Awardee Organization Name": name, "Closing Date": "19/10/2026 " + hour,
                    "Award Title": "PRIVATE_UNRELATED", "Notice Title": "PRIVATE_UNRELATED"}
        a = f.source("edition-a.csv", staging.source_fields("7", **{
            "Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "quoted\nmultiline"}),
            row(" 00610 ", "  North Mill Trading. ", "09:00"),
            row("611", "  N.A. <Example> Supply", "09:00"))
        b = f.source("edition-b.csv", row("610", "South Reed Works", "15:00"),
                     row("611", "N A", "15:00"))
        stage, _ = f.stage(f.fixture_base(), a, "first")
        stage, _ = f.stage(stage, b, "second", "2027Q1")
        stage, _ = f.stage(stage, a, "alias", "2027Q2")
        cls.doc, cls.clock = report(stage), clock_report(stage)
        if ([l["case_id"] for l in cls.doc["leads"]] != ["philgeps:award:610", "philgeps:award:611"]
                or len(cls.clock["leads"]) != 1 or cls.clock["leads"][0]["case_id"] != "philgeps:tender:610"):
            raise AssertionError("Fixture needs two exact awards and a same-number tender clock control")

    def check(self, js, doc=None, demo=False, decode=False):
        reports = {"awardee_name_conflict_audit": self.doc if doc is None else doc,
                   "tender_closing_clock_audit": self.clock}
        harness = shared.HARNESS.replace("publicReviewDemo:false", "publicReviewDemo:true") if demo else shared.HARNESS
        if decode:
            # Use the shipped node(label) decoder in the connected DOM stub. A
            # direct assignment to textContent must remain literal.
            start = 'const html=fs.readFileSync(process.argv[2],"utf8");'
            self.assertIn(start, harness)
            self.assertIn("textContent:String(txt)", harness)
            harness = harness.replace(start, start + "\n" +
                                      'const productionDecodeText=vm.runInNewContext(section("const decodeText =",'
                                      '"const node =")+";decodeText");').replace(
                                          "textContent:String(txt)", "textContent:productionDecodeText(txt)")
        program = "const initial=" + json.dumps(reports) + ";let fixture;\n" + harness + COMMON + js
        done = subprocess.run([shared.index.NODE, "-", str(shared.index.ROOT / "dashboard_template.html")],
                              input=program, encoding="utf8", capture_output=True, cwd=shared.index.ROOT, timeout=40)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_typed_routes_raw_citations_focus_and_source_only_print(self):
        self.check(r"""
assert(html.includes('for="awardeeNameConflictAuditSelect"'),"explicit label for keyboard picker");
const w=graph(initial),leads=initial[feature].leads;
assert.deepEqual(opt(w,panel),leads.map(l=>l.case_id));
assert.deepEqual(opt(w,idx).sort(),[aw,"philgeps:award:611",te].sort());
for(const l of leads){
 const [origin,back]=start(w,l),n=w.id(panel+"Detail");exact(n,l);
 const btn=n.querySelector("button");assert(btn);assert.match(text(btn),/print/i);
 btn.click();w.before();exact(w.id("printDossier"),l);
 const other=leads.find(q=>q!==l);
 assert(!text(w.id("printDossier")).includes(other.case_id)&&!text(w.id("printDossier")).includes("Back to source audit case"));
 back.click();assert.strictEqual(w.document.activeElement,origin);neutral(w);
}
w.pick(te);const questions=all(w.id(idx+"Detail")).filter(n=>n.tag==="button");
assert.equal(questions.length,1);assert(!/awardee/i.test(text(questions[0])));
const [,ret]=w.route(text(questions[0]),clock,te+"|2026-10-19");ret.click();neutral(w);
""")

    def test_unicode_keys_follow_producer_not_javascript_lowercase_or_utf16_sort(self):
        # Preserve both aliases' raw spellings, not just the compared casefolded keys.
        a = [("1", " STRA\u1e9eE,\u001cCo. ", "8"), ("1", "Straße CO", "8"),
             ("2", "\uff21x", "8"), ("3", "A\u0897\u0323 Trading", "8"),
             ("4", "Cafe\u0301 Σς", "8"), ("5", "İ.,X", "8")]
        b = [("1", "Strase Co", "8"), ("2", "\U00010400x", "8"), ("3", "A\u0323\u0897 Trading", "8"),
             ("4", "Cafe σ", "8"), ("5", "I X", "8")]
        doc = audit(*bundle(("2026Q4", "a", a), ("2027Q1", "b", b), ("2027Q2", "a", a)))
        self.check(r"""
const w=graph({[feature]:initial[feature]});
assert.deepEqual(opt(w,panel),initial[feature].leads.map(l=>l.case_id));
assert(opt(w,panel).length>=4,"fixture exercises substantive Unicode differences");
for(const l of initial[feature].leads){
 w.open(panel,true);w.choose(panel,l.case_id);exact(w.id(panel+"Detail"),l);
}
""", doc)

    def test_decoded_csv_names_keep_literal_entities_in_screen_and_print(self):
        # Distinct original text, deliberately identical after one extra
        # HTML-entity decode. A re-decode conceals the actual discrepancy.
        entities = 'A &amp; B &lt;img&gt; &quot;X&quot; &apos;Y&#39;&#x27;'
        literal = 'A & B <img> "X" \'Y\'\''
        doc = audit(*bundle(("2026Q4", "a", [(" 00610 ", entities, "610")]),
                            ("2027Q1", "b", [("610", literal, "610")])))
        self.assertEqual(len(doc["leads"]), 1)
        self.check(r"""
const w=graph({[feature]:initial[feature]}),l=initial[feature].leads[0];
assert.equal(productionDecodeText(l.observations[0].raw_awardee),l.observations[1].raw_awardee,
 "the real generic node(label) decoder would conceal the difference");
w.open(panel,true);w.choose(panel,l.case_id);
function literalRows(target){
 const rows=all(target).filter(n=>n.tag==="li");
 assert.equal(rows.length,l.observations.length);
 for(const o of l.observations){
   const row=rows.find(n=>text(n).includes(o.source_sha256));assert(row);
   const raw=all(row).filter(n=>n.tag==="strong").map(n=>n.textContent);
   assert.deepEqual(raw,[o.raw_award_reference,o.raw_awardee],"exact textContent, no second decode");
   assert(!all(row).some(n=>n.tag==="img"),"source text is not interpreted as markup");
 }
}
const detail=w.id(panel+"Detail");literalRows(detail);
detail.querySelector("button").click();w.before();literalRows(w.id("printDossier"));w.after();
""", doc, decode=True)

    def test_public_demo_never_offers_a_private_awardee_name_comparison(self):
        self.check(r"""
const w=graph(initial);assert.equal(opt(w,panel).length,0);assert.equal(opt(w,idx).length,0);
w.open(panel,true);w.choose(panel,aw);
assert(!text(w.id(panel+"Detail")));assert(!text(w.id(panel+"Status")).includes("North Mill"));
neutral(w);
""", demo=True)

    def test_not_included_legacy_unavailable_and_assessed_zero(self):
        self.check(r"""
const c=Object.fromEntries(Object.keys(initial[feature].coverage).map(k=>[k,0]));
const legacy={schema_version:1,status:"unavailable",coverage:{...c,source_rows:1,legacy_rows:1},leads:[]};
const zero={schema_version:1,status:"assessed",coverage:{...c,source_rows:2,decoded_rows:2,bound_awards:1,assessed_awards:1},leads:[]};
const states=[];
for(const r of [undefined,{...legacy,coverage:null,reason:"observation_archive_unavailable"},legacy,zero]){
 const w=graph(r===undefined?{}:{[feature]:r});
 assert.equal(opt(w,panel).length,0);assert.equal(opt(w,idx).length,0);assert(!text(w.id(panel+"Detail")));neutral(w);
 states.push(text(w.id(panel+"Status")));
}
assert.equal(new Set(states).size,4);assert.match(states[0],/not included/i);assert.match(states[1],/unavailable/i);
assert.match(states[3],/no |0 /i);
""")

    def test_incoherent_report_withheld_without_suppressing_valid_tender_route(self):
        self.check(r"""
const alter={
 wrongType:r=>r.leads[0].case_id=te, invalidId:r=>r.leads[0].case_id="philgeps:award:0610",
 wrongRole:r=>r.leads[0].field="supplier", wrongStatus:r=>r.leads[0].status="verified",
 duplicateCase:r=>r.leads.push(structuredClone(r.leads[0])),
 duplicateKey:r=>r.leads[0].comparison_keys.push(r.leads[0].comparison_keys[0]),
 unsorted:r=>r.leads[0].comparison_keys.reverse(),
 wrongDeclared:r=>r.leads[0].observations[0].comparison_key="unrelated",
 wrongName:r=>r.leads[0].observations[0].raw_awardee="Closed River",
 wrongRef:r=>r.leads[0].observations[0].raw_award_reference="00611",
 coercedRef:r=>r.leads[0].observations[0].raw_award_reference=610,
 bomRef:r=>r.leads[0].observations[0].raw_award_reference="\ufeff610",
 dottedMissing:r=>r.leads[0].observations[0].raw_awardee=" n . a . ",
 control:r=>r.leads[0].observations[0].raw_awardee="North Mill\u200b Trading",
 fakeKey:r=>{for(const o of r.leads[0].observations)if(o.comparison_key===r.leads[0].comparison_keys[0])
      o.comparison_key="a plausible invention";r.leads[0].comparison_keys[0]="a plausible invention";},
 duplicateAnchor:r=>r.leads[0].observations.push({...r.leads[0].observations[0]}),
 sharedPhysicalRow:r=>{const a=r.leads[0].observations,b=r.leads[1].observations;
     for(const o of b)o.source_record_number=a.find(s=>s.source_release===o.source_release).source_record_number;},
 aliasRaw:r=>r.leads[0].observations.find(o=>o.source_release==="2027Q2").raw_awardee="North Mill Trading",
 aliasMissing:r=>r.leads[0].observations=r.leads[0].observations.filter(o=>o.source_release!=="2027Q2"),
 stamp:r=>r.leads[0].observations[0].observed_at="2026-99-99",
 impossibleDay:r=>r.leads[0].observations[0].observed_at="2026-02-29T10:00:00Z",
 editionStamp:r=>r.leads[0].observations[0].observed_at="2026-10-02T05:12:03Z",
 badDigest:r=>r.leads[0].observations[0].source_sha256="x".repeat(64),
 badRow:r=>r.leads[0].observations[0].source_record_number=2,
 partition:r=>r.coverage.unassessed_awards++, badCount:r=>r.coverage.decoded_rows++,
 badSafe:r=>r.coverage.source_rows=Number.MAX_SAFE_INTEGER+1,
 falseZero:r=>{r.status="unavailable";r.coverage.assessed_awards=0;},
 // All six bound release rows (four unique physical awardee cells) already have citations.
 hiddenAssessed:r=>{r.coverage.assessed_awards++;r.coverage.bound_awards++;},
 hiddenUnassessed:r=>{r.coverage.unassessed_awards++;r.coverage.bound_awards++;},
 citedAsUnusable:r=>r.coverage.unusable_award_rows++,
};
for(const [name,fn] of Object.entries(alter)){
 const d=structuredClone(initial[feature]);fn(d);const w=graph({...initial,[feature]:d});
 assert.equal(opt(w,panel).length,0,name);
 assert.deepEqual(opt(w,idx),[te],name);assert(!text(w.id(panel+"Detail")),name);
 assert.match(text(w.id(panel+"Status")),/invalid|malformed|inconsistent|withheld|unavailable|cannot|could not/i,name);
 neutral(w);
}
""")

    def test_explicit_source_print_never_reuses_a_stale_case_or_another_tab(self):
        self.check(r"""
const [one,two]=initial[feature].leads;
for(const why of ["clear","other","collapse","return","tab","snapshot","report","rerender"]){
 const w=graph(initial),[,back]=start(w,one);
 w.id(panel+"Detail").querySelector("button").click();assert(w.before().includes(one.case_id));
 if(why==="clear")w.choose(panel,"");
 if(why==="other")w.choose(panel,two.case_id);
 if(why==="collapse")w.open(panel,false);
 if(why==="return")back.click();
 if(why==="tab")w.tab(1);
 if(why==="snapshot")w.data.snapshot_id="2".repeat(64);
 if(why==="report")w.data[feature]=structuredClone(w.data[feature]);
 if(why==="rerender")w.render(panel);
 neutral(w);
}
""")


if __name__ == "__main__":
    unittest.main()
