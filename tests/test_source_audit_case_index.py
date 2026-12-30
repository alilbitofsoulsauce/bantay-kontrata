"""Source-only case index: exact typed groupings and handoff to validated review panels."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest

import test_publish_award_status_context as status
import test_refresh_official as staging
from tools.audit_source_amount_conflicts import report as conflict_report

ROOT = Path(__file__).resolve().parents[1]
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")

HARNESS = r"""

const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
const html=fs.readFileSync(process.argv[2],"utf8");
function section(a,b){const i=html.indexOf(a),j=html.indexOf(b,i+a.length);assert(i>=0&&j>i,a);return html.slice(i,j);}
const idx="sourceAuditIndex",p="awardContractPeriodAudit",m="sourceAmountSyntaxAudit",c="tenderClockAudit",d="tenderClosingDateAudit",
      n="tenderNoticeOrderAudit",h="awardTenderChronologyAudit",b="awardNoticeBudgetAudit",r="awardBidReferenceAudit",s="awardStatusContext",
      mc="sourceAmountConflictAudit";
const panels=[c,d,p,m,n,h,b,r,s,mc];
const keys=["tender_closing_clock_audit","tender_closing_date_audit","award_contract_period_audit","source_amount_syntax_audit",
 "tender_notice_order_audit","award_tender_chronology_audit","award_notice_budget_audit","award_bid_reference_audit","award_status_context","source_amount_conflict_audit"];
const A="philgeps:award:601",T="philgeps:tender:601";
const getText=e=>typeof e==="string"?e:[e.textContent,...e.children.map(getText)].join(" ").replace(/\s+/g," ").trim();
function world(reports,demo=false){
 const nodes=new Map(),events={},document={activeElement:null};
 function node(tag,txt="",css=""){
   const handlers={},attrs=new Map(),classes=new Set(css.split(" "));
   const e={tag,tagName:tag.toUpperCase(),textContent:String(txt),dataset:{},children:[],parentElement:null,
    hidden:false,open:false,disabled:false,value:"",id:"",get options(){return this.children;},
    get isConnected(){return this.id==="evidence"||!!this.parentElement?.isConnected;},
    classList:{add(...xs){xs.forEach(x=>classes.add(x));}},
    contains(x){return x===this||this.children.some(k=>typeof k==="object"&&k.contains(x));},
    querySelector(q){const a=this.children.filter(k=>typeof k==="object");return a.find(k=>k.tag===q||"#"+k.id===q)||a.map(k=>k.querySelector(q)).find(Boolean)||null;},
    append(...items){for(const x of items){if(typeof x==="object")x.parentElement=this;this.children.push(x);}},
    replaceChildren(...items){for(const x of this.children){if(typeof x==="object")x.parentElement=null;}this.children=[];this.textContent="";this.append(...items);},
    setAttribute(k,v){attrs.set(k,String(v));},getAttribute(k){return attrs.get(k)??null;},
    addEventListener(k,f){(handlers[k]??=[]).push(f);},
    fire(k){const ev={type:k,target:this};this["on"+k]?.(ev);for(const f of handlers[k]||[])f(ev);},
    focus(){document.activeElement=this;for(let at=this;at;at=at.parentElement)at.fire("focusin");},
    set innerHTML(_){assert.fail("Do not inject source HTML");}
   };return e;
 }
 function id(v){if(!nodes.has(v)){const e=node(v.endsWith("Select")?"select":"div");e.id=v;nodes.set(v,e);}return nodes.get(v);}
 for(const panel of [...panels,idx]){id("evidence").append(id(panel));id(panel).append(node("summary"),id(panel+"Status"),id(panel+"Picker"),id(panel+"Detail"));id(panel+"Picker").append(id(panel+"Select"));}
 id("evidence").append(id("evidenceQueue"),id("evidenceCase"));
 const data={snapshot_id:"1".repeat(64),...reports,evidence_cases:[{id:"prep",title:"PREPARED PRIVATE",source_type:"synthetic_example"}]};
 for(const k of ["award","tender","dpwh","projects","ranking","xai","saved_reviews"])Object.defineProperty(data,k,{get(){assert.fail("Model read "+k);}});
 const ctx={id,node,data,document,URL,publicReviewDemo:demo,FICTIONAL_NOTICE:"Synthetic",
  number:new Intl.NumberFormat("en-PH"),option(e,label,value){const o=node("option",label);o.value=value;e.append(o);},
  drawEvidenceWorksheet(){assert.fail("Index must not access reviewer worksheets");},
  window:{addEventListener(k,f){events[k]=f;},print(){},scrollTo(){}}};
 for(const k of ["reviewLog","localStorage","fetch","sessionStorage"])Object.defineProperty(ctx,k,{get(){assert.fail("Read private "+k);}});
 let source=section("/* ---------- SOURCE-ONLY TENDER CLOSING-TIME AUDIT","/* ---------- INITIALIZATION & EVENT WIRING");
 if(!source.includes("function renderSourceAuditIndex("))source+="\n"+section("/* ---------- SOURCE AUDIT CASE INDEX","/* ---------- END SOURCE AUDIT CASE INDEX");
 const code=section("const evidencePackets =","/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET")+"\n"+
    section("const unverifiedEvidenceTitle =","/* ---------- PRINTABLE MODEL TRIAGE DOSSIER")+"\n"+source;
 const run=cmd=>vm.runInNewContext(cmd,ctx);
 run(code);const render=panel=>run("render"+panel[0].toUpperCase()+panel.slice(1)+"()");
 for(const panel of panels)render(panel);
 render(idx);run("initializeSourcePrintScope()");
 function pick(v){id(idx).open=true;const sel=id(idx+"Select");sel.value=v;sel.focus();sel.fire("change");}
 function buttons(){const collect=e=>e.children.flatMap(k=>typeof k!=="object"?[]:k.tag==="button"?[k]:collect(k));return collect(id(idx+"Detail"));}
 const options=()=>id(idx+"Select").children.filter(o=>o.value).map(o=>o.value);
 const status=()=>getText(id(idx+"Status"));
 return {data,id,run,render,pick,buttons,options,status,document,events};
}
function selectReports(...which){return Object.fromEntries(which.map(panel=>{const key=keys[panels.indexOf(panel)];return [key,fixture[key]];}));}
function openRoutes(w,caseId){
 w.pick(caseId);const result=[];
 for(const btn of w.buttons()){
   assert.equal(btn.type,"button");
   btn.fire("click");const focused=w.document.activeElement;
   const panel=panels.find(t=>w.id(t+"Select")===focused);
   assert(panel,"Focus exact destination panel, not index or first record");
   assert(w.id(panel).open);assert(w.id(panel+"Detail").querySelector("button"),"Original print control available");
   result.push([panel,focused.value]);
 }return result;
}

"""


@unittest.skipUnless(NODE, "Node.js required for dashboard JavaScript regression")
class SourceAuditCaseIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        base = fx.fixture_base()
        # Two editions: Award 601 has a period reversal and an amount-spelling lead.
        # The tender numbered 601 has a different notice-order lead. No joined figure
        # or ID mentioned inside any of the three leads is another review case.
        for i in range(4):
            rows = [staging.source_fields("701", **{"Closing Date": (
                "19/10/2026 09:00", "19/10/2026 15:00",
                "20/10/2026 09:00", "20/10/2026 15:00")[i]})]
            if i < 2:
                rows.extend([
                    {**staging.award_fields("302", "00601", ("1,25.00", "125.00")[i]),
                     "Contract Effectivity Date": "20/10/2026", "Contract End Date": "19/10/2026"},
                    staging.source_fields("00601", **{"Published Date": "21/10/2026", "Closing Date": "20/10/2026",
                                                     "Approved Budget of the Contract": ("210.10", "200.10")[i]}),
                    # Same number is not the same case: these are two distinct monetary roles.
                    {**staging.award_fields("00965", "0965", ("19.01", "19.02")[i]),
                     "Approved Budget of the Contract": ("30.00", "31.00")[i]},
                    {**staging.award_fields("998", "700", "300"), "Award Date": "18/10/2026",
                     "Approved Budget of the Contract": "200"},
                    staging.award_fields(("990", "991")[i], "9007199254740993", "160"),
                    {**staging.award_fields("901", "9900", "2"), "Award Notice Status": "Cancel"},
                ])
            intake = fx.source("edition%d.csv" % i, *rows)
            base, _ = fx.stage(base, intake, "stage%d" % i)
            if not i:
                base, _ = fx.stage(base, intake, "alias", "2027Q1")
        cls.reports = {key: reader(base) for _, key, _, reader in status.OPTIONS}
        cls.reports["source_amount_conflict_audit"] = conflict_report(base)
        cls.assert_nonempty(cls.reports["source_amount_conflict_audit"]["leads"], "source_amount_conflict_audit")
        # Guard the fixture so a missing producer cannot silently lose coverage.
        for _, key, _, _ in status.OPTIONS:
            cls.assert_nonempty(cls.reports[key].get("contexts" if key == status.KEY else "leads"), key)

    @staticmethod
    def assert_nonempty(value, name):
        if not value:
            raise AssertionError("fixture needs at least one real lead/context: " + name)

    def check(self, assertions):
        source = "const fixture=" + json.dumps(self.reports, ensure_ascii=True) + ";\n" + HARNESS + assertions
        run = subprocess.run([NODE, "-", str(ROOT / "dashboard_template.html")], cwd=ROOT,
                             input=source, encoding="utf-8", capture_output=True, timeout=20)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_one_case_per_exact_typed_id_not_per_panel_or_anchor(self):
        self.check(r"""
const w=world(selectReports(p,m,n,s));
assert.equal(w.options().length,2,w.status());
assert.deepEqual(new Set(w.options()),new Set([A,T]));
w.pick(A);assert.equal(w.buttons().length,2);
w.pick(T);assert.equal(w.buttons().length,1);
assert.equal(w.options().includes("philgeps:award:9900"),false,"context is not a lead");
assert.equal(w.options().includes("philgeps:tender:302"),false,"linked bid is not a lead");
assert.match(w.status(),/2/);assert.match(w.status(),/3/);
assert(html.includes('for="sourceAuditIndexSelect"'));
""")

    def test_precise_day_field_and_each_panel_use_existing_selection(self):
        self.check(r"""
const w=world(fixture), want=new Map();
for(let i=0;i<panels.length;i++){
 const panel=panels[i];if(panel===s)continue; // Status context is not a lead-producing panel.
 for(const lead of fixture[keys[i]].leads){
   const key=lead.case_id+(panel===c?"|"+lead.closing_date:(panel===m||panel===mc)?"|"+lead.field:"");
   if(!want.has(lead.case_id))want.set(lead.case_id,[]);
   want.get(lead.case_id).push([panel,key]);
 }
}
assert.deepEqual(new Set(w.options()),new Set(want.keys()));
assert(!w.options().includes("philgeps:tender:990")&&!w.options().includes("philgeps:tender:991"));
for(const [caseId,routes] of want)assert.deepEqual(openRoutes(w,caseId).sort(),routes.sort(),caseId);
assert.equal(want.get("philgeps:tender:701").filter(e=>e[0]===c).length,2);
for(const [kind,role] of [["award","contract_amount_php"],["tender","approved_budget_php"]]){
 const typed="philgeps:"+kind+":965";
 assert.deepEqual(want.get(typed).filter(e=>e[0]===mc),[[mc,typed+"|"+role]]);
}
w.pick("");assert.equal(w.buttons().length,0);w.pick("philgeps:award:000601");assert.equal(w.buttons().length,0);
""")

    def test_no_inference_from_absent_unavailable_malformed_or_status_context(self):
        self.check(r"""
const empty=world({}),context=world(selectReports(s));
assert.equal(empty.options().length,0);assert.equal(context.options().length,0);
const un=world({tender_closing_clock_audit:{schema_version:1,status:"unavailable",reason:"observation_archive_unavailable",coverage:null,leads:[]}});
const zero=world({tender_closing_clock_audit:{schema_version:1,status:"assessed",coverage:{source_rows:2,decoded_rows:2,legacy_rows:0,unusable_bid_rows:0,date_only_rows:0,unusable_clock_rows:0,explicit_clock_rows:2,ambiguous_digest_groups:0,comparable_tender_days:1},leads:[]}});
assert.equal(un.options().length,0);assert.equal(zero.options().length,0);
assert.notEqual(un.status(),zero.status(),"unavailable is not assessed zero");
const bad=selectReports(p,m,n);bad.award_contract_period_audit=structuredClone(bad.award_contract_period_audit);
bad.award_contract_period_audit.leads[0].case_id=T;
const w=world(bad);assert.deepEqual(openRoutes(w,A),[[m,A+"|contract_amount_php"]]);
assert.equal(openRoutes(w,T).length,1);assert.notEqual(w.status(),world(selectReports(m,n)).status(),"withheld sibling disclosed");
const demo=world(fixture,true);assert.equal(demo.options().length,0);
""")

    def test_no_count_ranking_or_dependence_on_panel_option_order(self):
        self.check(r"""
const only=world(selectReports(p,m,n,r)),different=world(selectReports(m,n,r));
assert.deepEqual(only.options(),different.options(),"removing a lead must not reorder cases");
const reversed=structuredClone(fixture);for(const v of Object.values(reversed))if(v.leads)v.leads.reverse();
assert.deepEqual(world(fixture).options(),world(reversed).options());
const w=world(selectReports(c,m,p));w.pick(A);const btn=w.buttons()[0];
w.pick("philgeps:tender:701");const old=w.document.activeElement;btn.fire("click");
assert.strictEqual(w.document.activeElement,old,"detached choice must not route");
""")

    def test_selection_keeps_ambient_print_neutral_and_uses_destination_print(self):
        self.check(r"""
const w=world(selectReports(p,m,n));
w.pick(A);w.events.beforeprint();const neutral=getText(w.id("printDossier"));
assert(!neutral.includes("philgeps:")&&!neutral.includes("PREPARED PRIVATE"));
w.events.afterprint();
for(const route of w.buttons()){
 route.fire("click");const original=w.document.activeElement.id.replace(/Select$/,"");
 const print=w.id(original+"Detail").querySelector("button");assert(print);print.fire("click");
 w.events.beforeprint();const out=getText(w.id("printDossier"));
 assert(out.includes(A)&&!out.includes(T));assert(out.includes(original===m?"1,25.00":"20/10/2026"));
 w.events.afterprint();assert.equal(getText(w.id("printDossier")),"");
}
""")

if __name__ == "__main__":
    unittest.main()
