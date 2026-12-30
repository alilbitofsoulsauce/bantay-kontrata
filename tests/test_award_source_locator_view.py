"""Check exact per-row local downloads against real synthetic staged Award conflicts."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest

import test_refresh_official as staging
from source_observations import sha256
from source_row_verifier import verify_source_row
from tools.audit_award_bid_references import report


ROOT = Path(__file__).resolve().parents[1]
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
SNAP = "0123456789abcdef" * 4
CASE = "philgeps:award:9"
OTHER = "philgeps:award:20"


# No installed DOM package, network, clipboard, or writeable browser storage is needed.
# Exercise the shipped render and event handlers with observed Blob, anchor and timer APIs.
HARNESS = r"""
const assert=require("node:assert/strict"), vm=require("node:vm");
const html=require("node:fs").readFileSync(process.argv[2],"utf8");
function section(a,b) {
  const start=html.indexOf(a), end=html.indexOf(b,start+a.length);
  assert(start>=0 && end>start,a); return html.slice(start,end);
}
const code=[
  section("function requestPrint(", "/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET"),
  section("function selectTab(", "tabs.forEach((tab, index)"),
  section("/* ---------- SOURCE-ONLY AWARD BID REFERENCE AUDIT","/* ---------- END SOURCE-ONLY AWARD BID REFERENCE AUDIT"),
].join("\n");
const each=e=>typeof e==="string"?[]:[e,...e.children.flatMap(each)];
const content=e=>typeof e==="string"?e:[e.textContent,...e.children.map(content)].join(" ");
const find=(e,css)=>each(e).find(n=>n.classes.has(css));
const saves=e=>each(e).filter(n=>n.classes.has("source-locator-save"));
const jsons=e=>each(e).filter(n=>n.classes.has("source-locator-json"));
const award="philgeps:award:9",other="philgeps:award:20",prefix="awardBidReferenceAudit";

function world({report=packet,demo=false,snapshot=snap,download="ok"}={}) {
  const ids=new Map(), events={}, urls=new Map(), downloads=[], revoked=[], timers=[];
  const document={}, data={snapshot_id:snapshot}; if(report!==null)data.award_bid_reference_audit=report;
  for(const k of ["model","xai","ranking","saved_reviews","award","tender","projects"])Object.defineProperty(data,k,{get(){assert.fail("unneeded data: "+k)}});
  function node(tag,txt="",css="") {
    const listeners=new Map(),attrs=new Map();
    const n={tag,tagName:tag.toUpperCase(),textContent:String(txt),children:[],parentElement:null,classes:new Set(css.split(" ")),dataset:{},
      id:"",value:"",hidden:false,disabled:false,open:false,
      get isConnected(){return n===document.body||!!n.parentElement?.isConnected;},
      setAttribute(k,v){attrs.set(k,String(v));if(k==="id")this.id=String(v);},
      getAttribute(k){return attrs.get(k)??null;},
      append(...xs){for(const x of xs){if(typeof x!=="string")x.parentElement=n;n.children.push(x);}},
      appendChild(x){n.append(x);return x;},replaceChildren(...xs){for(const x of n.children)if(typeof x!=="string")x.parentElement=null;n.children=[];n.textContent="";n.append(...xs);},
      remove(){if(n.parentElement)n.parentElement.children=n.parentElement.children.filter(x=>x!==n);n.parentElement=null;},
      contains(x){return each(n).includes(x);},
      querySelector(s){return each(n).slice(1).find(x=>s[0]==="#"?x.id===s.slice(1):s[0]==="."?x.classes.has(s.slice(1)):x.tag===s)||null;},
      addEventListener(k,f){if(!listeners.has(k))listeners.set(k,[]);listeners.get(k).push(f);},
      fire(k){const e={type:k,target:n,currentTarget:n,isTrusted:true,preventDefault(){}};n["on"+k]?.(e);for(const f of listeners.get(k)||[])f(e);},
      click(){if(tag!=="a"){n.fire("click");return;}if(download==="denied")throw Error("blocked local download");
        assert(urls.has(n.href),"only a local Blob URL may be downloaded");downloads.push({filename:n.download,body:urls.get(n.href),href:n.href});},
      focus(){document.activeElement=n;},select(){document.activeElement=n;},
      set innerHTML(_){assert.fail("source data must be plain text");},
    };if(tag==="a")n.download="";return n;
  }
  document.body=node("body");document.createElement=node;
  function id(key){if(!ids.has(key)){const n=node(key.endsWith("Select")?"select":"div");n.id=key;ids.set(key,n);}return ids.get(key);}
  document.body.append(id("evidence"),id("tenders"),id("printDossier"));
  const panel=id(prefix),picker=id(prefix+"Picker"),select=id(prefix+"Select"),detail=id(prefix+"Detail");
  id("evidence").append(panel);panel.append(node("summary"),id(prefix+"Status"),picker,detail);picker.append(select);
  const tabs=["evidence","tenders"].map((k,i)=>{const t=node("button");t.dataset.section=k;t.setAttribute("aria-selected",i===0);return t;});
  const api={createObjectURL(blob){if(download==="unsupported")throw Error("no local URLs");const href="blob:test/"+(urls.size+1);urls.set(href,blob.parts.join(""));return href;},
    revokeObjectURL(href){assert(urls.has(href));revoked.push(href);}};
  class MockBlob {constructor(parts){this.parts=parts;}}
  const schedule=(fn,ms)=>{timers.push(fn);return timers.length;};
  const window={URL:api,Blob:MockBlob,setTimeout:schedule,addEventListener(k,f){events[k]=f},scrollTo(){},print(){}};
  const ctx={id,node,document,tabs,data,window,URL:api,Blob:MockBlob,setTimeout:schedule,publicReviewDemo:demo,explicitPrint:null,selectedEvidence:null,
    option(s,t,v){const o=node("option",t);o.value=v;s.append(o);}};
  for(const obj of [ctx,window]) for(const k of ["fetch","navigator","localStorage","sessionStorage","reviewLog"])
    Object.defineProperty(obj,k,{get(){assert.fail("unexpected access: "+k);}});
  const run=s=>vm.runInNewContext(s,ctx);
  run(code+"\nrenderAwardBidReferenceAudit();initializeSourcePrintScope();");
  const open=(v=true)=>{panel.open=v;panel.fire("toggle");},choose=k=>{select.value=k;select.fire("change");};
  const tab=i=>run("selectTab(tabs["+i+"])"),flush=()=>{while(timers.length)timers.shift()();};
  function row(loc){const rows=each(detail).filter(x=>x.tag==="li"&&content(x).includes(loc.source_release)&&content(x).includes(loc.source_sha256)&&content(x).includes("Logical CSV row "+loc.source_record_number));
    assert.equal(rows.length,1,"exact edition, digest and logical row");return rows[0];}
  return {id,panel,picker,select,detail,open,choose,row,tab,run,data,ctx,downloads,revoked,urls,flush,
    before(){events.beforeprint();return content(id("printDossier"));},after(){events.afterprint();}};
}
function eqJSON(text,loc) {
  assert.equal(typeof text,"string");const parsed=JSON.parse(text);
  const exp={...loc};if(!Object.hasOwn(parsed,"dashboard_snapshot_id"))delete exp.dashboard_snapshot_id;
  assert.deepEqual(parsed,exp);return parsed;
}
"""


@unittest.skipUnless(NODE, "Node.js is required for dashboard JS regression")
class AwardSourceLocatorViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        stage = fx.fixture_base()
        def row(award, bid, **extra):
            return {**staging.award_fields(bid, award, "150"), **extra}
        a = fx.source("one.csv", row("9", "20", **{"Procuring Entity (PE)": "Different buyer",
                     "Notice Title": "Quoted\nmultiline"}), row("0009", "00020"), row("20", "09"))
        b = fx.source("two.csv", row("0009", "00020", **{"Notice Title": "Private fixture marker B"}),
                      row("020", "020"))
        c = fx.source("three.csv", row("9", "100"))
        for i, (f, release) in enumerate([(a,"2026Q4"), (b,"2026Q4"), (c,"2026Q4"), (a,"2027Q1")]):
            stage, _ = fx.stage(stage, f, "stage-"+str(i), release)
        cls.stage, cls.packet = stage, report(stage)
        cls.original = {sha256(f): f for f in (a,b,c)}
        cls.expected = []
        for f, rel, n, award, bid in [(a,"2026Q4","2","9","20"), (b,"2026Q4","1","9","20"),
                  (c,"2026Q4","1","9","100"), (a,"2027Q1","2","9","20"),
                  (a,"2026Q4","3","20","9"), (b,"2026Q4","2","20","20"), (a,"2027Q1","3","20","9")]:
            case = "philgeps:award:" + award
            cls.expected.append(dict(schema_version=1, source_system="philgeps_quarterly",
                audit="award_bid_reference_audit", case_id=case, selection_key=case,
                candidate_case_id="philgeps:tender:"+bid, source_release=rel,
                source_sha256=sha256(f), source_record_number=n,
                fields=["award_reference","bid_reference"], dashboard_snapshot_id=SNAP))

    def check(self, checks):
        setup = "const [packet,expected,snap]=" + json.dumps([self.packet,self.expected,SNAP]) + ";\n"
        result = subprocess.run([NODE,"-",str(ROOT/"dashboard_template.html")],
                                input=setup+HARNESS+checks, encoding="utf-8", capture_output=True,
                                cwd=ROOT, timeout=25)
        self.assertEqual(result.returncode, 0, result.stderr+result.stdout)
        return result.stdout

    def test_exact_downloads_round_trip_including_alias_and_same_raw_pair(self):
        out = self.check(r"""
const f=world(),actual=[];f.open();assert.equal(f.downloads.length,0);
for(const caseId of [award,other]){
  f.choose(caseId);const cases=expected.filter(x=>x.case_id===caseId);
  assert.equal(saves(f.detail).length,cases.length);
  const initial=f.downloads.length;assert.equal(jsons(f.detail).length,0,"no JSON before explicit action");
  for(const [i,loc] of cases.entries()){
    const item=f.row(loc),b=find(item,"source-locator-save");
    assert.equal(b.tag,"button");assert.match(content(b),/save source locator/i);b.click();
    assert.equal(f.downloads.length,initial+i+1);const dl=f.downloads.at(-1);
    assert.match(dl.filename,/^[a-z0-9._-]+\.json$/i);const field=find(item,"source-locator-json");
    assert(field&&field.tag==="textarea"&&(field.readOnly||field.getAttribute("readonly")!==null));
    assert.equal(field.value,dl.body,"same selectable text and local download");actual.push(eqJSON(dl.body,loc));
  }
}
f.flush();assert.deepEqual([...f.revoked].sort(),f.downloads.map(d=>d.href).sort());
process.stdout.write(JSON.stringify(actual));
""")
        locators = json.loads(out)
        results = []
        for loc in locators:
            ver = verify_source_row(self.stage, self.original[loc["source_sha256"]], loc)
            self.assertEqual(ver["status"], "matched")
            results.append(ver["cells"])
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0], {"award_reference":"0009", "bid_reference":"00020"})
        self.assertNotEqual(locators[0]["source_sha256"], locators[1]["source_sha256"])
        self.assertNotEqual(locators[0]["source_record_number"], locators[1]["source_record_number"])

    def test_default_demo_invalid_and_unselected_never_offer_download(self):
        self.check(r"""
const broken=JSON.parse(JSON.stringify(packet));
broken.leads[0].candidates[0].observations[0].raw_bid_reference="unbound";
for(const spec of [{report:null},{demo:true},{report:broken}]){
  const f=world(spec);f.open();f.choose(award);
  assert.equal(saves(f.detail).length,0);assert.equal(jsons(f.detail).length,0);assert.equal(f.urls.size,0);
}
const f=world();f.open();for(const key of ["","philgeps:tender:9","philgeps:award:09"]){
  f.choose(key);assert.equal(saves(f.detail).length,0);assert.equal(f.downloads.length,0);
}
""")

    def test_stale_control_cannot_download_or_populate_fallback(self):
        self.check(r"""
for(const why of ["clear","switch","switch-back","rerender","collapse","collapse-reopen","tab","tab-return","report-removed"]){
  const f=world();f.open();f.choose(award);const b=saves(f.detail)[0];assert(b);
  if(why==="clear")f.choose("");if(why.startsWith("switch"))f.choose(other);if(why==="switch-back")f.choose(award);
  if(why==="rerender"){f.run("renderAwardBidReferenceAudit()");f.choose(award);}
  if(why.startsWith("collapse"))f.open(false);if(why==="collapse-reopen")f.open(true);
  if(why.startsWith("tab"))f.tab(1);if(why==="tab-return")f.tab(0);
  if(why==="report-removed"){delete f.data.award_bid_reference_audit;f.run("renderAwardBidReferenceAudit()");}
  b.click();assert.equal(f.urls.size,0,why);assert.equal(jsons(f.detail).length,0,why);
}
""")

    def test_local_fallback_when_download_unavailable_or_rejected(self):
        self.check(r"""
for(const failure of ["unsupported","denied"]){
  const f=world({download:failure,snapshot:"not a dashboard digest"});f.open();f.choose(award);
  const loc={...expected[0]};delete loc.dashboard_snapshot_id;const item=f.row(loc);
  assert.equal(jsons(f.detail).length,0);find(item,"source-locator-save").click();assert.equal(f.downloads.length,0);
  const fallback=find(item,"source-locator-json");assert(fallback);assert.deepEqual(JSON.parse(fallback.value),loc);
  f.flush();assert.equal(f.revoked.length,f.urls.size,"release any object URL created before rejection");
}
""")

    def test_explicit_print_contains_sources_not_locator_controls_or_json(self):
        self.check(r"""
const f=world();f.open();f.choose(award);const item=f.row(expected[0]);find(item,"source-locator-save").click();
assert(find(item,"source-locator-json"));const btn=each(f.detail).find(x=>x.id===prefix+"Print");assert(btn);
btn.click();const printed=f.before(),dossier=f.id("printDossier");
assert(printed.includes(award)&&printed.includes(expected[0].source_sha256));assert(!printed.includes(other));
assert.equal(saves(dossier).length,0);assert.equal(jsons(dossier).length,0);
assert.doesNotMatch(printed,/Save source locator|source_system|candidate_case_id|source-locator-json/i);
f.after();f.choose("");const neutral=f.before();assert(!neutral.includes(award)&&!neutral.includes(expected[0].source_sha256));
assert.equal(f.downloads.length,1,"printing never downloads another file");
""")


if __name__ == "__main__":
    unittest.main()
