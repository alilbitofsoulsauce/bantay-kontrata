"""Keyboard return from an exact source audit route, using staged source reports."""
import json
import subprocess
import unittest

import test_source_audit_case_index as index


# This tiny connected DOM also exercises the real disclosure and tab events. The
# reports and the source route validators are shared with the existing index tests.
HARNESS = r"""
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
const html=fs.readFileSync(process.argv[2],"utf8");
function section(a,b){const i=html.indexOf(a),j=html.indexOf(b,i+a.length);assert(i>=0&&j>i,a);return html.slice(i,j);}
const source=section("/* ---------- SOURCE-ONLY TENDER CLOSING-TIME AUDIT","/* ---------- INITIALIZATION & EVENT WIRING");
const code=[section("const evidencePackets =","/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET"),
  section("const unverifiedEvidenceTitle =","/* ---------- PRINTABLE MODEL TRIAGE DOSSIER"),
  section("function selectTab(","tabs.forEach((tab, index)"),source].join("\n");
const idx="sourceAuditIndex",period="awardContractPeriodAudit",amount="sourceAmountSyntaxAudit",
  clock="tenderClockAudit",notice="tenderNoticeOrderAudit",A="philgeps:award:601",T="philgeps:tender:601";
const panels=[clock,"tenderClosingDateAudit",period,amount,notice,"awardTenderChronologyAudit",
  "awardNoticeBudgetAudit","awardBidReferenceAudit","awardStatusContext","sourceAmountConflictAudit"];
const text=n=>typeof n==="string"?n:[n.textContent,...n.children.map(text)].join(" ").replace(/\s+/g," ").trim();
const all=n=>typeof n==="string"?[]:[n,...n.children.flatMap(all)];
function world() {
  const ids=new Map(), events={}, document={activeElement:null}; let prints=0;
  function node(tag,txt="",css="") {
    const handlers=new Map(),attrs=new Map(),classes=new Set(css.split(" ").filter(Boolean));
    const e={tag,tagName:tag.toUpperCase(),children:[],parentElement:null,id:"",textContent:String(txt),
      hidden:false,open:false,disabled:false,value:"",dataset:{},tabIndex:0,
      classList:{add(...xs){xs.forEach(x=>classes.add(x));},contains(x){return classes.has(x);}},
      get isConnected(){return this===document.body||!!this.parentElement?.isConnected;},
      get options(){return this.children;},get parentNode(){return this.parentElement;},
      contains(x){return all(this).includes(x);},
      querySelector(q){return all(this).slice(1).find(x=>q.startsWith("#")?x.id===q.slice(1):q.startsWith(".")?x.classList.contains(q.slice(1)):x.tag===q)||null;},
      append(...xs){for(const x of xs){if(typeof x!=="string"){x.remove();x.parentElement=this;}this.children.push(x);}},
      appendChild(x){this.append(x);return x;},
      after(x){if(!this.parentElement)return;x.remove();const parent=this.parentElement;parent.children.splice(parent.children.indexOf(this)+1,0,x);x.parentElement=parent;},
      remove(){if(this.parentElement){const p=this.parentElement;p.children=p.children.filter(x=>x!==this);this.parentElement=null;}},
      replaceChildren(...xs){for(const x of this.children){if(typeof x!=="string")x.parentElement=null;}this.children=[];this.textContent="";this.append(...xs);},
      setAttribute(k,v){attrs.set(k,String(v));},getAttribute(k){return attrs.get(k)??null;},
      addEventListener(k,f){if(!handlers.has(k))handlers.set(k,[]);handlers.get(k).push(f);},
      removeEventListener(k,f){handlers.set(k,(handlers.get(k)||[]).filter(x=>x!==f));},
      _dispatch(event){event.currentTarget=this;this["on"+event.type]?.(event);for(const f of [...handlers.get(event.type)||[]])f(event);},
      fire(type){const event={type,target:this,currentTarget:this,isTrusted:true,preventDefault(){}};
        for(let at=this;at;at=(type==="toggle"?null:at.parentElement))at._dispatch(event);},
      click(){this.fire("click");},focus(){if(!this.isConnected)return;document.activeElement=this;this.fire("focusin");},
      set innerHTML(_){assert.fail("Source controls must be plain text");}
    };return e;
  }
  document.body=node("body");
  function id(v){if(!ids.has(v)){const e=node(v.endsWith("Select")?"select":"div");e.id=v;ids.set(v,e);}return ids.get(v);}
  const tabs=["evidence","tenders"].map((k,i)=>{const n=node("button");n.dataset.section=k;n.setAttribute("aria-selected",String(i===0));document.body.append(n,id(k));return n;});
  for(const name of [idx,...panels]){
    const panel=id(name),picker=id(name+"Picker"),sel=id(name+"Select");
    id("evidence").append(panel);panel.append(node("summary"),id(name+"Status"),picker,id(name+"Detail"));picker.append(sel);
  }
  id("evidence").append(id("evidenceQueue"),id("evidenceCase"));document.body.append(id("printDossier"));
  const data={snapshot_id:"1".repeat(64),evidence_cases:[],...fixture};
  for(const k of ["award","tender","dpwh","projects","ranking","xai","saved_reviews"])
    Object.defineProperty(data,k,{get(){assert.fail("Unexpected model data: "+k);}});
  const ctx={data,id,node,tabs,document,URL,FICTIONAL_NOTICE:"Synthetic",publicReviewDemo:false,
    number:new Intl.NumberFormat("en-PH"),option(e,txt,v){const o=node("option",txt);o.value=v;e.append(o);},
    drawEvidenceWorksheet(){assert.fail("Private worksheet read");},window:{addEventListener(k,f){events[k]=f;},print(){prints++;},scrollTo(){}}};
  for(const k of ["localStorage","sessionStorage","fetch","reviewLog"])
    Object.defineProperty(ctx,k,{get(){assert.fail("Unexpected private state: "+k);}});
  const run=s=>vm.runInNewContext(s,ctx), render=k=>run("render"+k[0].toUpperCase()+k.slice(1)+"()");
  run(code);for(const k of panels)render(k);render(idx);run("initializeSourcePrintScope()");
  function open(k,v){id(k).open=v;id(k).fire("toggle");}
  function choose(k,v){const sel=id(k+"Select");sel.value=v;sel.focus();sel.fire("change");}
  function pick(v){open(idx,true);choose(idx,v);}
  function origin(label){const btn=all(id(idx+"Detail")).find(n=>n.tag==="button"&&text(n).includes(label));assert(btn,label);return btn;}
  function backs(){return all(id("evidence")).filter(e=>(e.tag==="a"||e.tag==="button")&&e.classList.contains("source-audit-index-return")&&text(e)==="Back to source audit case"&&!e.hidden&&e.isConnected);}
  function route(label, dest, value) {
    const start=origin(label); start.focus();start.click();assert.strictEqual(document.activeElement,id(dest+"Select"));
    assert.equal(id(dest+"Select").value,value);assert.equal(backs().length,1,"one contextual return");return [start,backs()[0]];
  }
  return {id,render,data,open,choose,pick,origin,backs,route,document,tab:i=>run("selectTab(tabs["+i+"])"),
    prints:()=>prints,before(){events.beforeprint();return text(id("printDossier"));},after(){events.afterprint();}};
}
"""


@unittest.skipUnless(index.NODE, "Node.js required for dashboard JavaScript regression")
class SourceAuditCaseReturnTests(unittest.TestCase):
    assert_nonempty = staticmethod(index.SourceAuditCaseIndexTests.assert_nonempty)

    @classmethod
    def setUpClass(cls):
        # Reuse the real staged emitter rather than inventing per-panel JS routes.
        index.SourceAuditCaseIndexTests.setUpClass.__func__(cls)

    def check(self, assertions):
        program = "const fixture=" + json.dumps(self.reports) + ";\n" + HARNESS + assertions
        run = subprocess.run([index.NODE, "-", str(index.ROOT / "dashboard_template.html")], cwd=index.ROOT,
                             input=program, encoding="utf8", capture_output=True, timeout=25)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_returns_to_exact_question_without_changing_source_or_print(self):
        self.check(r"""
const w=world();w.pick(A);const selection=A+"|contract_amount_php";
const [a,back]=w.route("Amount spelling",amount,selection);
const periodOrigin=w.origin("Reversed contract period");
assert.notStrictEqual(a,periodOrigin);back.focus();back.click();
assert.strictEqual(w.document.activeElement,a);assert.equal(w.id(idx+"Select").value,A);
assert.equal(w.id(amount+"Select").value,selection);assert(w.id(amount).open&&w.id(idx).open);
assert(w.id(amount+"Detail").querySelector("button"),"Original source print still available");
assert.equal(w.backs().length,0);assert.equal(w.prints(),0);
const [s,b]=w.route("Reversed contract period",period,A);
assert.strictEqual(s,periodOrigin);b.click();assert.strictEqual(w.document.activeElement,s);
assert(!w.before().includes("philgeps:"));w.after();
w.pick(T);const [t,tb]=w.route("Closing before publication",notice,T);
tb.click();assert.strictEqual(w.document.activeElement,t);assert.notStrictEqual(t,a);
assert.equal(w.id(idx+"Select").value,T);assert.equal(w.id(notice+"Select").value,T);
""")

    def test_direct_and_stale_returns_never_move_focus_to_another_case(self):
        self.check(r"""
const direct=world();direct.open(amount,true);direct.choose(amount,A+"|contract_amount_php");
assert.equal(direct.backs().length,0,"direct comparison has no origin");
for(const why of ["index-other","index-clear","source-change-back","index-close-reopen",
    "source-close-reopen","tab-back","index-generation","source-generation","source-replaced"]){
  const w=world();w.pick(A);const [,old]=w.route("Amount spelling",amount,A+"|contract_amount_php");
  if(why==="index-other")w.pick(T);
  if(why==="index-clear")w.pick("");
  if(why==="source-change-back"){w.choose(amount,"");w.choose(amount,A+"|contract_amount_php");}
  if(why==="index-close-reopen"){w.open(idx,false);w.open(idx,true);}
  if(why==="source-close-reopen"){w.open(amount,false);w.open(amount,true);}
  if(why==="tab-back"){w.tab(1);w.tab(0);}
  if(why==="index-generation"){w.render(idx);w.pick(A);}
  if(why==="source-generation"){w.render(amount);w.choose(amount,A+"|contract_amount_php");}
  if(why==="source-replaced"){w.data.source_amount_syntax_audit=structuredClone(w.data.source_amount_syntax_audit);w.render(amount);}
  const focus=w.document.activeElement, selected=w.id(idx+"Select").value, before=w.id(amount+"Select").value;
  old.click();
  assert.strictEqual(w.document.activeElement,focus,why);
  assert.equal(w.id(idx+"Select").value,selected,why);assert.equal(w.id(amount+"Select").value,before,why);
  assert.equal(w.prints(),0,why);assert.equal(w.backs().length,0,why);
}
""")

    def test_two_distinct_calendar_day_routes_do_not_cross(self):
        self.check(r"""
const w=world();const c="philgeps:tender:701";w.pick(c);
const day1="2026-10-19",day2="2026-10-20", [first,stale]=w.route(day1,clock,c+"|"+day1);
const [second,back]=w.route(day2,clock,c+"|"+day2);assert.notStrictEqual(first,second);
const focused=w.document.activeElement;stale.click();assert.strictEqual(w.document.activeElement,focused);
assert.equal(w.id(clock+"Select").value,c+"|"+day2);back.click();
assert.strictEqual(w.document.activeElement,second);assert.equal(w.id(clock+"Select").value,c+"|"+day2);
assert.equal(w.prints(),0);assert.equal(w.backs().length,0);
""")

    def test_explicit_source_print_remains_exact_but_return_clears_pending_print(self):
        self.check(r"""
const w=world();w.pick(A);const [a,back]=w.route("Amount spelling",amount,A+"|contract_amount_php");
const print=w.id(amount+"Detail").querySelector("button");assert(print);print.click();assert.equal(w.prints(),1);
const exact=w.before();assert(exact.includes(A)&&exact.includes("1,25.00")&&!exact.includes(T));
assert(!exact.includes("Back to source audit case"));back.click();assert.strictEqual(w.document.activeElement,a);
const stale=w.before();assert(!stale.includes(A)&&!stale.includes("1,25.00"));assert.equal(w.prints(),1);w.after();
""")

    def test_different_amounts_return_to_exact_typed_source_question(self):
        self.check(r"""
const w=world(), panel="sourceAmountConflictAudit", kind="Different recorded amounts";
for(const [caseId,field] of [["philgeps:award:965","contract_amount_php"],
  ["philgeps:tender:965","approved_budget_php"],[T,"approved_budget_php"]]){
  w.pick(caseId);const [origin,back]=w.route(kind,panel,caseId+"|"+field);
  const button=w.id(panel+"Detail").querySelector("button");assert(button);button.click();
  const exact=w.before();assert(exact.includes(caseId));
  const other=caseId.replace(/:(award|tender):/, (_,role)=>role==="award"?":tender:":":award:");
  assert(!exact.includes(other));
  back.focus();back.click();assert.strictEqual(w.document.activeElement,origin);
  assert.equal(w.id(idx+"Select").value,caseId);assert(!w.before().includes("philgeps:"));w.after();
}
const [sibling,b]=w.route("Closing before publication",notice,T);b.click();
assert.strictEqual(w.document.activeElement,sibling);
""")

    def test_detached_origin_never_focuses_a_sibling_question(self):
        self.check(r"""
const w=world();w.pick(A);const [origin,back]=w.route("Amount spelling",amount,A+"|contract_amount_php");
origin.remove();
const old=w.document.activeElement;back.click();
assert([old,w.id(idx+"Select")].includes(w.document.activeElement),"Only exact-case picker fallback, or no movement");
assert.notStrictEqual(w.document.activeElement,w.origin("Reversed contract period"));
assert.equal(w.id(idx+"Select").value,A);assert.equal(w.id(amount+"Select").value,A+"|contract_amount_php");
assert.equal(w.prints(),0);
""")


if __name__ == "__main__":
    unittest.main()
