"""Private DPWH source-locator download regressions using genuine sealed synthetic editions.

The real shipped validator, Infrastructure selection and print functions, and
shared local Blob fallback are run in Node. Only unrelated page services are
stubbed. Download bytes are then passed to the actual stand-alone DPWH verifier.
"""
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from dpwh_release_chronology_fixture import AFTER, START, csv_bytes, project, seal, sha
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology
import test_dpwh_release_completion_chronology_view as chronology

ROOT, NODE, FEATURE = chronology.ROOT, chronology.NODE, chronology.FEATURE
FIELDS = ("dpwh_contract_id", "title", "status", "start_date", "actual_end_date")
SCHEMA = "bantay-dpwh-chronology-source-locator/v1"

HARNESS = r"""
const assert=require("node:assert/strict"), fs=require("node:fs"), vm=require("node:vm");
const html=fs.readFileSync(process.argv[2],"utf8");
const part=(a,b)=>{const i=html.indexOf(a),j=html.indexOf(b,i+a.length);assert(i>=0&&j>i,a);return html.slice(i,j);};
const code=[
 part("const DPWH_SCORE_UNAVAILABLE","const recordMaps"),
 part("let explicitPrint = null;","function evidenceSource("),
 part("function exactDpwhProjectLink(","function evidenceTime("),
 part("function requestPrint(","/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET"),
 part("function selectTab(","tabs.forEach((tab, index)"),
 part("function resetDpwhFilters(","const CHOROPLETH_PALETTES"),
 part("function addLocalSourceLocatorControl(","function renderAwardBidReferenceAudit(")
].join("\n");
const F="dpwh_release_completion_chronology_audit", D="dpwhChronology", clone=structuredClone;
const all=e=>[e,...e.children.flatMap(all)], byClass=(e,k)=>all(e).filter(n=>n.classList.contains(k));
const saves=e=>byClass(e,"source-locator-save"), fields=e=>byClass(e,"source-locator-json");
const only=(xs,label)=>{assert.equal(xs.length,1,label);return xs[0];};
const card=e=>only(byClass(e,"dpwh-chronology-card"),"selected private DPWH card");
const decode=s=>String(s).replaceAll("&lt;","<").replaceAll("&gt;",">").replaceAll("&amp;","&");
function world(input=fixtures.plain,{demo=false,download="ok"}={}){
 const data=clone(input), byId=new Map(), events=new Map(), urls=new Map(), downloads=[], revoked=[],timers=[],attempts=[];
 const document={activeElement:null};
 function make(tag,s="",cls=""){
  const listeners=new Map();
  const n={tag,tagName:tag.toUpperCase(),id:"",_ownText:String(s),children:[],parentElement:null,className:cls,dataset:{},attrs:{},style:{},
   hidden:false,disabled:false,checked:false,value:"",open:false,
   get textContent(){return this._ownText+this.children.map(x=>x.textContent).join("");},
   set textContent(v){for(const x of this.children)x.parentElement=null;this.children=[];this._ownText=String(v);},
   append(...xs){for(let x of xs){if(typeof x==="string")x=make("#text",x);x.remove();x.parentElement=this;this.children.push(x);}},
   appendChild(x){this.append(x);return x;},
   replaceChildren(...xs){this.textContent="";this.append(...xs);},
   remove(){if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(x=>x!==this);this.parentElement=null;},
   contains(x){return all(this).includes(x);},
   get isConnected(){return this===document.body||!!this.parentElement?.isConnected;},
   get parentNode(){return this.parentElement;},get childNodes(){return this.children;},
   get firstElementChild(){return this.children[0]||null;},get lastElementChild(){return this.children.at(-1)||null;},
   setAttribute(k,v){this.attrs[k]=String(v);if(k==="id")this.id=String(v);},
   getAttribute(k){return this.attrs[k]??null;},
   hasAttribute(k){return Object.hasOwn(this.attrs,k)||(k==="hidden"&&this.hidden);},
   get classList(){return {contains:k=>this.className.split(/\s+/).includes(k),add:k=>this.className+=" "+k};},
   matches(q){return q[0]==="."?this.classList.contains(q.slice(1)):q[0]==="#"?this.id===q.slice(1):
      q==="[hidden]"?this.hidden:q==="[aria-hidden='true']"?this.getAttribute("aria-hidden")==="true":this.tag===q;},
   closest(q){for(let x=this;x;x=x.parentElement)if(q.split(",").some(s=>x.matches(s.trim())))return x;return null;},
   querySelector(q){if(q.startsWith("option"))return this.option??=make("option");return this.querySelectorAll(q)[0]||null;},
   querySelectorAll(q){return all(this).slice(1).filter(x=>x.matches(q));},
   addEventListener(k,cb){if(!listeners.has(k))listeners.set(k,[]);listeners.get(k).push(cb);},
   fire(k){const e={type:k,target:this,currentTarget:this,isTrusted:true,preventDefault(){}};this["on"+k]?.(e);for(const fn of listeners.get(k)||[])fn(e);},
   click(){if(tag==="a"){assert(urls.has(this.href),"local Blob URL only");attempts.push(this.href);
      if(download==="blocked")throw Error("downloads denied");
      downloads.push({name:this.download,...urls.get(this.href)});return;}this.fire("click");},
   focus(){document.activeElement=this;},select(){document.activeElement=this;},
   set innerHTML(_){assert.fail("source cells must not use raw HTML");}
  };
  if(tag==="a")n.download="";
  return n;
 }
 const node=(tag,s="",cls="")=>make(tag,decode(s),cls);
 document.body=make("body");document.createElement=make;
 const id=k=>{if(!byId.has(k)){
   const e=make("div");e.id=k;e.value=k==="dpwhSort"?"recent":"";
   if(["evidence","awards","tenders",D+"Controls"].includes(k))e.hidden=true;
   byId.set(k,e);
   if(k.startsWith("dpwh"))id("infrastructure").append(e);else document.body.append(e);
  }return byId.get(k);};
 document.getElementById=id;
 const tabs=["infrastructure","awards","tenders","evidence"].map((k,i)=>{id(k);const t=node("button",k);t.dataset.section=k;t.setAttribute("aria-selected",String(i===0));return t;});
 const addCell=(p,s,cls="")=>{const n=node("td",s,cls);p.append(n);return n;};
 const api=class LocalURL extends URL {
  static createObjectURL(blob){if(download==="unsupported")throw Error("unsupported");const key="blob:test/"+(urls.size+1);urls.set(key,{body:blob.parts.join(""),type:blob.type});return key;}
  static revokeObjectURL(key){assert(urls.has(key));revoked.push(key);}
 };
 class MockBlob{constructor(parts,opts){this.parts=parts;this.type=opts.type;}}
 const setTimeout=fn=>{timers.push(fn);return timers.length;};
 let printer=null,prints=0;
 const scope={data,document,id,node,tabs,addCell,publicReviewDemo:demo,selectedEvidence:null,
  projectState:{page:0,selected:"007"},projectPageSize:10,polygons:[],URL:api,Blob:MockBlob,setTimeout,structuredClone,
  signed:String,money:{format:String},number:{format:String},pct:String,numOr:(v,b)=>v??b,
  clean:v=>String(v??"").toLowerCase(),matchesReviewStatus:()=>true,pageText:()=>"",
  paintQueueStatuses:()=>{},drawMap:()=>{},reviewKey:(_k,d)=>d.dpwh_contract_id,drawCaseReview:()=>{},
  externalLink:(s,u)=>{const a=node("a",s);a.href=u;return a;},factBlock:rows=>node("dl",rows.map(r=>r.slice(0,2).join(":")).join(" ")),
  drawCaseHeading:(p,k,d,title)=>p.append(node("h2",title)),
  drawCaseActions:(p,k,d,cb)=>{const b=node("button","Print");p.append(b);printer=cb;},
  window:{addEventListener:(k,v)=>events.set(k,v),print:()=>prints++,scrollTo(){},URL:api,Blob:MockBlob,
    getComputedStyle:n=>({display:n.hidden?"none":(n.style.display||"block"),visibility:n.style.visibility||"visible"})}};
 scope.getComputedStyle=scope.window.getComputedStyle;
 for(const obj of [scope,scope.window])for(const k of ["fetch","navigator","localStorage","sessionStorage","reviewLog"])Object.defineProperty(obj,k,{get(){assert.fail("unexpected "+k);}});
 vm.createContext(scope);vm.runInContext(code,scope);const run=s=>vm.runInContext(s,scope);
 const render=()=>run("renderProjects()");
 render();assert.equal(JSON.stringify(data),JSON.stringify(input),"no dataset mutations while rendering");
 return {data,scope,id,run,node,document,render,downloads,urls,revoked,attempts,
  inspector:()=>id("dpwhInspector"),
  choose(k){scope.projectState.selected=k;render();},
  tab(k,skip=false){run("selectTab(tabs.find(t=>t.dataset.section==="+JSON.stringify(k)+"),false,{skipInfrastructureRender:"+skip+"})");},
  replaceInspector(){const old=id("dpwhInspector");old.remove();byId.delete("dpwhInspector");return id("dpwhInspector");},
  print(){assert.equal(typeof printer,"function");scope.requestPrint(printer);assert(prints);},
  before(){events.get("beforeprint")();return id("printDossier");},after(){events.get("afterprint")();},
  flush(){while(timers.length)timers.shift()();}
 };
}
function expectedBody(e){return JSON.stringify(e,null,2)+"\n";}
function verifyDownload(w,button,loc){
 assert.equal(button.tag,"button");assert.equal(button.type,"button");
 assert.match(button.getAttribute("aria-label"),/DPWH/i);
 const label=button.getAttribute("aria-label");
 assert(label.includes(loc.dpwh_contract_id));assert(label.includes(loc.source_sha256));
 assert.match(label,new RegExp("row\\s+"+loc.source_csv_row+"\\b","i"));
 const old=w.downloads.length;button.click();assert.equal(w.downloads.length,old+1);
 const dl=w.downloads.at(-1),field=only(fields(card(w.inspector())),"exact fallback");
 assert.equal(dl.body,expectedBody(loc));assert.equal(dl.type,"application/json");
 assert.equal(dl.name,"bantay-dpwh-chronology-"+loc.source_release_id+"-"+loc.source_sha256+"-row-"+loc.source_csv_row+".json");
 assert(field.tag==="textarea"&&field.readOnly);assert.equal(field.value,dl.body);
 assert.doesNotMatch(dl.body,/PRIVATE_|https?:\/\/|raw_cells|dashboard_snapshot_id|source_url|province|duration|amount|title":/i);
 return dl;
}
"""

@unittest.skipUnless(NODE, "Node.js required for shipped dashboard JavaScript")
class DpwhChronologySourceLocatorViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(prefix="synthetic-dpwh-locator-view-")
        cls.addClassCleanup(temporary.cleanup)
        cls.tmp = Path(temporary.name)
        cls.fixtures, cls.expected, cls.raw, cls.originals = {}, {}, {}, {}
        p = project("007", title='PRIVATE_TITLE &amp; <img> "quoted",\r\nsecond line \U0001f3d7')
        q = project("7", title="PRIVATE_SEVEN", start="2024-03-02", end=START)
        r = project("A-1", title="PRIVATE_UPPER")
        s = project("a-1", title="PRIVATE_LOWER")
        t = project("K" * 235, title="PRIVATE_LONG_ID")
        c = project("SAME-DAY", end=START)
        gap = project("INCOMPLETE-A", end="")
        outside = project("OUT", title="PRIVATE_NATIONAL\r\nnot projected")
        projected, national = [gap, c, t, q, s, r, p], [outside, p, c, gap, q, r, s, t]
        rows = {"007":3, "7":6, "A-1":7, "a-1":8, "K"*235:9}
        for obj in national:
            obj["source_url"] = "https://synthetic.invalid/PRIVATE_OTHER_SOURCE_FIELD"
        source = csv_bytes(national)
        for key, container, fmt in (("plain",source,"csv"),("gzip",gzip.compress(source,mtime=1),"gzip"),
                                    ("resealed",source,"csv")):
            projection=[dict(obj) for obj in projected]
            if key=="resealed":
                projection[0]["abc_php"]=1234  # Same literal source rows, different sealed inputs.
            original = cls.tmp / (key+".payload")
            original.write_bytes(container)
            edition, rid = seal(cls.tmp, key, projection, sha(container), input_rows=len(national))
            manifest = json.loads((edition/"manifest.json").read_text("utf8"))
            report = audit_dpwh_release_completion_chronology(original, release_root=edition.parents[1],release_id=rid)
            assert [(lead["dpwh_contract_id"],lead["source_csv_row"]) for lead in report["leads"]] == list(rows.items())
            cls.originals[key] = original
            cls.fixtures[key] = {
                "snapshot_id": "d" * 64, FEATURE: report, "projects": projection, "dpwh": {"records":[]},
                "award": {"records":[{"record_id":"007","title":"PRIVATE_AWARD_COLLISION"}]},
                "tender":{"records":[{"bid_reference":"007","title":"PRIVATE_TENDER_COLLISION"}]},
            }
            expected=[]
            for case, ordinal in rows.items():
                expected.append(dict(schema=SCHEMA,dpwh_contract_id=case,source_csv_row=ordinal,
                    source_sha256=sha(container),source_release_id=rid,source_snapshot_id=manifest["snapshot_id"],
                    source_provenance_sha256=sha((edition/"data"/"provenance.json").read_bytes()),
                    source_projection_sha256=sha((edition/"data"/"tagum_dpwh.csv").read_bytes()),
                    source_format=fmt,fields=list(FIELDS)))
                cls.raw[key,case]={f:national[ordinal-2][f] for f in FIELDS}
            cls.expected[key]=expected

    def js(self, assertions):
        program = "const [fixtures,expected]="+json.dumps([self.fixtures,self.expected])+";\n"+HARNESS+assertions
        proc = subprocess.run([NODE,"-",str(ROOT/"dashboard_template.html")],input=program,
                              cwd=ROOT,encoding="utf8",capture_output=True,timeout=60)
        self.assertEqual(proc.returncode,0,proc.stderr)
        return proc.stdout

    def test_downloaded_bytes_replay_only_five_literal_cells_in_actual_cli(self):
        payloads=json.loads(self.js(r"""
const out=[];
for(const kind of ["plain","gzip","resealed"]){
 const w=world(fixtures[kind]);let labels=new Set();
 for(const loc of expected[kind]){
  w.choose(loc.dpwh_contract_id);const c=card(w.inspector()),button=only(saves(c),"one row-specific control");
  assert.equal(saves(w.inspector()).length,1);assert.equal(fields(w.inspector()).length,0);
  assert.equal(w.downloads.length,out.filter(x=>x.kind===kind).length,"selection must not trigger download");
  assert.notEqual(w.data.snapshot_id,loc.source_snapshot_id);
  const dl=verifyDownload(w,button,loc);assert(!labels.has(button.getAttribute("aria-label")));labels.add(button.getAttribute("aria-label"));
  const fallback=only(fields(c)), label=fallback.getAttribute("aria-label");assert(label&&label.includes(loc.dpwh_contract_id)&&label.includes(loc.source_sha256));
  out.push({kind,dl});
 }
 w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
 assert.equal(new Set(w.downloads.map(x=>x.name)).size,w.downloads.length);
}
assert.equal(expected.plain[0].source_sha256,expected.resealed[0].source_sha256);
assert.notEqual(expected.plain[0].source_release_id,expected.resealed[0].source_release_id);
assert.equal(new Set(out.map(x=>x.dl.name)).size,out.length,"distinct release and original row names");
process.stdout.write(JSON.stringify(out));
"""))
        self.assertEqual(len(payloads),15)
        for i,item in enumerate(payloads):
            kind,dl=item["kind"],item["dl"]
            loc=json.loads(dl["body"])
            self.assertEqual(list(loc),list(self.expected[kind][0]))
            self.assertIn(loc,self.expected[kind])
            file=self.tmp/("actual-download-%02d.json"%i)
            file.write_bytes(dl["body"].encode("utf8"))
            cmd=[sys.executable,"-B",str(ROOT/"tools"/"verify_dpwh_chronology_source_row.py"),
                 "--locator",str(file),"--release-root",str(self.tmp/"sealed"),"--original"]
            result=subprocess.run(cmd+[str(self.originals[kind])],capture_output=True,encoding="utf8",cwd=ROOT,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout),dict(schema_version=1,status="matched",locator=loc,
                             cells=self.raw[kind,loc["dpwh_contract_id"]]))
            self.assertEqual(result.stderr,"")
            wrong="plain" if kind=="gzip" else "gzip"
            result=subprocess.run(cmd+[str(self.originals[wrong])],capture_output=True,encoding="utf8",cwd=ROOT,timeout=30)
            self.assertEqual(result.returncode,1,result.stderr)
            self.assertEqual(json.loads(result.stdout),dict(schema_version=1,status="unavailable"))

    def test_different_modes_and_absent_invalid_or_nonlead_have_no_download(self):
        self.js(r"""
const absent=clone(fixtures.plain);delete absent[F];
const invalid=clone(fixtures.plain);invalid[F].leads[0].raw_cells.title+=" tampered";
const wrongSnap=clone(fixtures.plain);wrongSnap.snapshot_id="unavailable";
for(const [d,opts] of [[absent,{}],[invalid,{}],[fixtures.plain,{demo:true}],[wrongSnap,{}]]){
 const w=world(d,opts);assert(!saves(w.inspector()).length&&!fields(w.inspector()).length);assert.equal(w.urls.size,0);
}
const w=world();for(const k of ["SAME-DAY","INCOMPLETE-A"]){w.choose(k);assert(!saves(w.inspector()).length);}
w.choose("007");const old=only(saves(w.inspector()));verifyDownload(w,old,expected.plain[0]);const n=w.downloads.length;
for(const k of ["awards","tenders","evidence"]){
 w.tab(k);old.click();assert.equal(w.downloads.length,n);assert(!fields(w.inspector()).length);
 w.tab("infrastructure",true);old.click();assert.equal(w.downloads.length,n);assert(!fields(w.inspector()).length);
}
w.tab("infrastructure");const current=only(saves(w.inspector()));assert.notEqual(current,old);verifyDownload(w,current,expected.plain[0]);
""")

    def test_denied_download_fallback_and_repeated_explicit_clicks_keep_exact_bytes(self):
        self.js(r"""
for(const download of ["blocked","unsupported","ok"]){
 const w=world(fixtures.gzip,{download}),loc=expected.gzip[0],b=only(saves(w.inspector()));
 for(let i=0;i<2;i++){b.click();assert.equal(only(fields(w.inspector())).value,expectedBody(loc));}
 assert.equal(w.downloads.length,download==="ok"?2:0);
 assert.match(only(byClass(w.inspector(),"source-locator-output")).textContent,
              download==="ok"?/Download requested/i:/Download unavailable/i);
 const f=only(fields(w.inspector()));w.choose("7");assert(!f.isConnected&&!fields(w.inspector()).length);
 b.click();assert.equal(w.downloads.length,download==="ok"?2:0);
 w.choose("007");b.click();assert(!fields(w.inspector()).length);
 w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
}
""")

    def test_stale_controls_fail_closed_and_clear_manual_fallback(self):
        self.js(r"""
for(const why of ["selection","epoch","snapshot","report","report-content","projects","project","card-hidden","inspector-hidden","hidden-ancestor","detached-card",
                  "moved-button","replaced-inspector","demo","control-hidden","label","source-order",
                  ...Array.from({length:10},(_,i)=>"cells-"+i),...Array.from({length:14},(_,i)=>"source-"+i)]){
 const w=world(),c=card(w.inspector()),b=only(saves(c)),loc=expected.plain[0];
 verifyDownload(w,b,loc);assert.equal(w.urls.size,1);
 if(why==="selection")w.choose("7");
 if(why==="epoch")w.render();
 if(why==="snapshot")w.data.snapshot_id="f".repeat(64);
 if(why==="report")w.data[F]=clone(w.data[F]);
 if(why==="report-content")w.data[F].leads[0].raw_cells.title+=" copied";
 if(why==="projects")w.data.projects=w.data.projects.slice();
 if(why==="project")w.data.projects[w.data.projects.findIndex(x=>x.dpwh_contract_id==="007")]=clone(w.data.projects.find(x=>x.dpwh_contract_id==="007"));
 if(why==="card-hidden")c.hidden=true;
 if(why==="inspector-hidden")w.inspector().hidden=true;
 if(why==="hidden-ancestor"){const wrapper=w.node("div");wrapper.hidden=true;w.id("infrastructure").append(wrapper);wrapper.append(w.inspector());}
 if(why==="detached-card")c.remove();
 if(why==="moved-button")w.inspector().append(b);
 if(why==="replaced-inspector")w.replaceInspector();
 if(why==="demo")w.scope.publicReviewDemo=true;
 if(why==="control-hidden")b.hidden=true;
 if(why==="label")b.setAttribute("aria-label","DPWH row 77");
 if(why==="source-order"){const dl=only(byClass(c,"dpwh-chronology-source"));dl.append(dl.children[0]);}
 if(why.startsWith("cells-"))only(byClass(c,"dpwh-chronology-cells")).children[+why.split("-")[1]].textContent+=" altered";
 if(why.startsWith("source-")&&why!=="source-order")only(byClass(c,"dpwh-chronology-source")).children[+why.split("-")[1]].textContent+=" altered";
 b.click();assert.equal(w.downloads.length,1,why);assert.equal(w.urls.size,1,why);assert(!fields(c).length,why);
}
""")

    def test_selected_print_brief_keeps_source_evidence_but_never_locator_controls(self):
        self.js(r"""
const w=world(),b=only(saves(w.inspector())),loc=expected.plain[0];
verifyDownload(w,b,loc);assert(!saves(w.before()).length&&!fields(w.before()).length);
w.after();w.print();const d=w.before();assert(card(d).textContent.includes(loc.source_sha256));
assert(!saves(d).length&&!fields(d).length);assert.doesNotMatch(d.textContent,/Locator JSON|Save source locator|bantay-dpwh-chronology-source-locator/);
w.after();w.tab("tenders");assert(!saves(w.before()).length&&!fields(w.before()).length);assert(!w.before().textContent.includes(loc.source_sha256));
w.after();assert.equal(w.downloads.length,1);
""")

    def test_shared_legacy_download_contract_and_16_kib_byte_limit(self):
        self.js(r"""
const w=world(),item=w.node("div");w.document.body.append(item);
w.scope.item=item;w.scope.loc={schema_version:1,source_system:"philgeps_quarterly",audit:"award_publication_chronology_audit",
 selection_key:"philgeps:award:7",case_id:"philgeps:award:7",source_release:"2026Q4",source_sha256:"a".repeat(64),
 source_record_number:"2",fields:["award_reference","award_date","award_published_date"],dashboard_snapshot_id:"d".repeat(64)};
w.run('addLocalSourceLocatorControl(item,loc,"Award 7 source","legacy.json",()=>true,"Award 7 JSON",true)');
only(saves(item)).click();assert.deepEqual(w.downloads[0],{name:"legacy.json",body:expectedBody(w.scope.loc),type:"application/json"});
for(const target of [16384,16385]){
 item.replaceChildren();w.scope.loc={pad:""};w.scope.loc.pad="x".repeat(target-expectedBody(w.scope.loc).length);
 w.run('addLocalSourceLocatorControl(item,loc,"synthetic","limit.json",()=>true)');
 if(target===16384){only(saves(item)).click();assert.equal(w.downloads.at(-1).body.length,target);}
 else {assert(!saves(item).length);assert.match(item.textContent,/size limit/i);}
}
assert.equal(w.downloads.length,2);w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
""")

if __name__=="__main__":
    unittest.main()
