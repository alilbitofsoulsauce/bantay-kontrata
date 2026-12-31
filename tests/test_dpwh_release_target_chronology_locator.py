"""Target chronology locator downloads from the shipped private DPWH inspector.

Real original containers, verified source seals, target report, publisher
binding, exact model CSV inference and browser callback. Downloaded bytes go
to the actual local target verifier. No live data, network or review storage.
"""
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import pandas as pd

import dpwh_release_chronology_fixture as fx
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology
from dpwh_release_target_chronology_audit import audit_dpwh_release_target_chronology
import publish_dashboard as publisher
from release_bundle import json_bytes, model_inputs, verify_release
from test_dpwh_release_target_chronology_view import HARNESS as VIEW_HARNESS, NODE, ROOT

FEATURE = "dpwh_release_target_chronology_audit"
BINDING = "dpwh_release_target_chronology_binding"
ACTUAL = "dpwh_release_completion_chronology_audit"
FIELDS = ("dpwh_contract_id","title","status","start_date","target_end_date")
ACTUAL_FIELDS = FIELDS[:-1]+("actual_end_date",)
SCHEMA = "bantay-dpwh-target-chronology-source-locator/v1"
ACTUAL_SCHEMA = "bantay-dpwh-chronology-source-locator/v1"


def _locator_harness():
    """Extend the existing shipped target-view harness only for local Blob IO.

    The old target tests intentionally omit the shared download helper. Do
    not modify them or any production source for these transport simulations.
    """
    harness = VIEW_HARNESS.split("const primary=fixtures.primary",1)[0]

    def replace(old,new):
        nonlocal harness
        assert harness.count(old)==1, old
        harness=harness.replace(old,new)

    replace('part("function resetDpwhFilters(","const CHOROPLETH_PALETTES"),savedOpen',
            'part("function resetDpwhFilters(","const CHOROPLETH_PALETTES"),savedOpen,\n'
            ' part("function addLocalSourceLocatorControl(","function renderAwardBidReferenceAudit(")')
    replace("function world(input,demo=false){",
            'function world(input,{demo=false,download="ok"}={}){')
    replace(" const data=clone(input), map=new Map(),events=new Map();",
            ' const data=clone(input),map=new Map(),events=new Map(),urls=new Map(),downloads=[],attempts=[],revoked=[],timers=[],drafts=new Map();')
    replace('const e={tag,className,children:[],dataset:{},attrs:{},hidden:false,disabled:false,checked:false,value:"",parentElement:null,',
            'const e={tag,tagName:tag.toUpperCase(),className,children:[],dataset:{},attrs:{},style:{},hidden:false,disabled:false,checked:false,value:"",parentElement:null,\n'
            '   get parentNode(){return this.parentElement;},get childNodes(){return this.children;},\n'
            '   get firstElementChild(){return this.children[0]||null;},get lastElementChild(){return this.children.at(-1)||null;},')
    replace('append(...items){for(let x of items){if(typeof x==="string")x=make("#text",x);x.parentElement=this;this.children.push(x);}},',
            'append(...items){for(let x of items){if(typeof x==="string")x=make("#text",x);x.remove();x.parentElement=this;this.children.push(x);}},')
    replace('setAttribute(k,v){this.attrs[k]=String(v);},getAttribute(k){return this.attrs[k]??null;},',
            'setAttribute(k,v){this.attrs[k]=String(v);if(k==="id")this.id=String(v);},getAttribute(k){return this.attrs[k]??null;},\n'
            '   hasAttribute(k){return Object.hasOwn(this.attrs,k)||(k==="hidden"&&this.hidden);},')
    replace('closest(q){for(let e=this;e;e=e.parentElement){if(q==="[hidden]"&&e.hidden)return e;if(q[0]==="."&&cls(e,q.slice(1)))return e;}return null;},',
            'matches(q){return q==="*"||q==="[hidden]"&&this.hidden||q==="[aria-hidden=\\\'true\\\']"&&this.getAttribute("aria-hidden")==="true"|| (q[0]==="."?cls(this,q.slice(1)):q[0]==="#"?this.id===q.slice(1):this.tag===q);},\n'
            '   closest(q){for(let e=this;e;e=e.parentElement)if(q.split(",").some(s=>e.matches(s.trim())))return e;return null;},')
    replace('querySelectorAll(q){return all(this).slice(1).filter(x=>q==="*"|| (q[0]==="."?cls(x,q.slice(1)):x.tag===q));},',
            'querySelectorAll(q){return all(this).slice(1).filter(x=>x.matches(q));},')
    replace('focus(){document.activeElement=this;},scrollIntoView(){},addEventListener(k,cb){this["on"+k]=cb;},',
            'focus(){document.activeElement=this;},select(){document.activeElement=this;},scrollIntoView(){},addEventListener(k,cb){this["on"+k]=cb;},\n'
            '   click(){if(tag==="a"){assert(urls.has(this.href),"only local Blob URL may be activated");attempts.push(this.href);\n'
            '      if(download==="blocked")throw Error("downloads denied");downloads.push({name:this.download,...urls.get(this.href)});return;}\n'
            '     this.onclick?.({type:"click",target:this,currentTarget:this,isTrusted:true,preventDefault(){}});},\n'
            '   set innerHTML(_){assert.fail("source cells cannot use raw HTML");},')
    replace('  return e;\n }\n body=make("body");',
            '  if(tag==="a")e.download="";return e;\n }\n body=make("body");document.body=body;')
    replace(' const noop=()=>{};',
            ' const noop=()=>{};\n'
            ' const api=class LocalURL extends URL{static createObjectURL(blob){if(download==="unsupported")throw Error("unsupported");\n'
            '   const key="blob:test/"+(urls.size+1);urls.set(key,{body:blob.parts.join(""),type:blob.type});return key;}\n'
            '   static revokeObjectURL(key){assert(urls.has(key));revoked.push(key);}};\n'
            ' class MockBlob{constructor(parts,opts){this.parts=parts;this.type=opts.type;}}\n'
            ' const setTimeout=fn=>{timers.push(fn);return timers.length;};\n'
            ' const styles=n=>({display:n.hidden?"none":(n.style.display||"block"),visibility:n.style.visibility||"visible"});')
    replace('   panel.append(summary,form);p.append(panel);',
            '   const draft=node("textarea","","synthetic-dirty-note");draft.value=drafts.get(key)||"";\n'
            '   draft.oninput=()=>drafts.set(key,draft.value);form.append(draft);panel.open=drafts.has(key);\n'
            '   panel.append(summary,form);p.append(panel);')
    replace('projectState,projectPageSize:10,polygons:[],URL,structuredClone,',
            'projectState,projectPageSize:10,polygons:[],URL:api,Blob:MockBlob,setTimeout,getComputedStyle:styles,structuredClone,')
    replace('  window:{addEventListener:(k,v)=>events.set(k,v),print:()=>prints++,scrollTo:noop}};',
            '  window:{addEventListener:(k,v)=>events.set(k,v),print:()=>prints++,scrollTo:noop,URL:api,Blob:MockBlob,getComputedStyle:styles}};\n'
            ' for(const obj of [scope,scope.window])for(const k of ["fetch","navigator","localStorage","sessionStorage","reviewLog","reviewDrafts"])\n'
            '   Object.defineProperty(obj,k,{get(){assert.fail("unexpected "+k);}});')
    replace(' return {data,scope,id,run,render,document,tabs,other:()=>other,options:',
            ' return {data,scope,id,run,render,document,tabs,node,urls,downloads,attempts,revoked,drafts,\n'
            '  flush(){while(timers.length)timers.shift()();},replaceInspector(){const prev=id("dpwhInspector");prev.remove();map.delete("dpwhInspector");return id("dpwhInspector");},\n'
            '  other:()=>other,options:')
    return harness


HARNESS = _locator_harness() + r"""
const only=(xs,label)=>{assert.equal(xs.length,1,label);return xs[0];};
const byClass=(e,k)=>all(e).filter(x=>cls(x,k));
const card=(e,role="target")=>only(cards(e,role),"selected source comparison");
const saves=e=>byClass(e,"source-locator-save"),fallbacks=e=>byClass(e,"source-locator-json");
const group=e=>only(byClass(e,"dpwh-target-source-locator"),"one registered target locator group");
const controls=e=>only(byClass(e,"source-locator-output"),"one shared fallback container");
const bytes=loc=>JSON.stringify(loc,null,2)+"\n";
function expectedName(loc,role="target"){
 return "bantay-dpwh-"+(role==="target"?"target-":"")+"chronology-"+loc.source_release_id+"-"+loc.source_sha256+"-row-"+loc.source_csv_row+".json";
}
function exactFallback(root,loc){
 const field=only(fallbacks(root),"read-only local fallback");
 assert.equal(field.tag,"textarea");assert.equal(field.readOnly,true);assert.equal(field.spellcheck,false);
 assert.equal(field.value,bytes(loc));
 const label=field.getAttribute("aria-label");assert(label?.includes(loc.dpwh_contract_id)&&label.includes(loc.source_sha256));
 return field;
}
function guardBytes(body,loc){
 assert.equal(body,bytes(loc));
 assert.deepEqual(Object.keys(JSON.parse(body)),Object.keys(loc));
 assert(Buffer.byteLength(body,"utf8")<=16384);assert(/^[\x00-\x7f]*$/.test(body));
 assert.doesNotMatch(body,/PRIVATE_|https?:\/\/|raw_cells|dashboard_snapshot_id|source_url|province|notes|title":|actual_end_date/i);
}
function clickDownload(w,button,loc){
 const count=w.downloads.length;
 assert.equal(button.tag,"button");assert.equal(button.type,"button");assert.equal(button.textContent,"Save source locator");
 const help=group(card(w.inspector())).children[0];assert.match(help.textContent,/metadata-only/);assert.match(help.textContent,/not anonymous/);assert.match(help.textContent,/does not contain.*saved review notes/);
 const label=button.getAttribute("aria-label");
 assert(label?.includes("target chronology")&&label.includes(loc.dpwh_contract_id)&&label.includes(loc.source_sha256));
 assert.match(label,new RegExp("row\\s+"+loc.source_csv_row+"\\b","i"));
 button.click();assert.equal(w.downloads.length,count+1);
 const dl=w.downloads.at(-1);assert.equal(dl.type,"application/json");
 assert.equal(dl.name,expectedName(loc));assert(dl.name.length<255);assert(!/[\\/:*?"<>|]/.test(dl.name));
 guardBytes(dl.body,loc);exactFallback(group(card(w.inspector())),loc);return dl;
}
function purePrint(w,loc){
 w.print();const p=w.before(),c=card(p);
 assert(c.textContent.includes(loc.source_sha256)&&c.textContent.includes(loc.source_release_id));
 assert(c.textContent.includes(loc.source_snapshot_id)&&c.textContent.includes(w.data.snapshot_id));
 const cells=only(byClass(c,"dpwh-target-chronology-cells"));
 assert.deepEqual(cells.children.filter(x=>x.tag==="dd").map(x=>x.textContent),Object.values(w.data[F].leads.find(l=>l.dpwh_contract_id===loc.dpwh_contract_id).raw_cells));
 assert(!saves(p).length&&!fallbacks(p).length&&!byClass(p,"dpwh-target-source-locator").length);
 assert.doesNotMatch(p.textContent,/Save source locator|Locator JSON|bantay-dpwh-target-chronology-source-locator|Download requested|Download unavailable/i);
 w.after();
}
const noLocator=e=>{assert(!saves(e).length&&!fallbacks(e).length&&!byClass(e,"dpwh-target-source-locator").length);};
const plain=fixtures.plain, first=expected.plain[0];
"""


@unittest.skipUnless(NODE, "Node.js required for shipped dashboard JavaScript")
class DPWHTargetChronologyLocatorViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp=tempfile.TemporaryDirectory(prefix="synthetic-target-locator-view-")
        cls.addClassCleanup(temp.cleanup)
        cls.root=Path(temp.name)
        cls.fixtures,cls.expected,cls.raw,cls.originals={},{},{},{}
        def p(key, *, target=fx.BEFORE, end=fx.AFTER, **kw):
            return fx.project(key,target=target,end=end,**kw)
        first=p("007",title='PRIVATE_TITLE &amp; <img> "quoted",\r\nsecond line 🏗',status="")
        second=p("7",title="PRIVATE_SEVEN",status="NA",end="")
        upper=p("A-1",title="PRIVATE_UPPER",status="Ongoing",end="invalid actual")
        lower=p("a-1",title="PRIVATE_LOWER",end="2024-02-28")
        long=p("K"*235,title="界"*4096,status="🏗"*256)
        equal=p("SAME-DAY",target=fx.START,end=fx.BEFORE)
        gap=p("INCOMPLETE",target="",end="")
        outside=p("OUT",title="PRIVATE_NATIONAL\r\nnot selected")
        national=[outside,first,equal,gap,second,upper,lower,long]
        projected=[gap,equal,long,second,lower,upper,first]
        for row in national:row["source_url"]="https://synthetic.invalid/PRIVATE_OTHER_SCOPE_FIELD"
        ordinals={"007":3,"7":6,"A-1":7,"a-1":8,"K"*235:9}
        source=fx.csv_bytes(national)
        for name,container,fmt in (("plain",source,"csv"),("gzip",gzip.compress(source,mtime=14),"gzip"),
                                   ("resealed",source,"csv")):
            rows=[dict(r) for r in projected]
            if name=="resealed":
                rows.reverse()
                rows[0]["abc_php"]=1732  # same selected literal fields, separate source seal
            original=cls.root/(name+".payload")
            original.write_bytes(container)
            edition,rid=fx.seal(cls.root,name,rows,fx.sha(container),input_rows=len(national))
            manifest=verify_release(edition,rid)
            args=dict(release_root=edition.parents[1],release_id=rid)
            report=audit_dpwh_release_target_chronology(original,**args)
            assert [(l["dpwh_contract_id"],l["source_csv_row"]) for l in report["leads"]]==list(ordinals.items())
            inputs=edition/"data"
            binding,ids=publisher._target_scoring_binding(inputs,report)
            assert ids=={r["dpwh_contract_id"] for r in rows}
            projects=publisher.records(pd.read_csv(inputs/"tagum_dpwh.csv",dtype={"dpwh_contract_id":str}))
            # Both scored and source-only inspector/print branches.
            d=next(r for r in projects if r["dpwh_contract_id"]=="007")
            d.update(anomaly_score=.8,extended_score=.7,review=True,extended_review=True,
                     feature_vector=[.1]*5,tree_path_length=1.1,tree_shap=[-.1]*5,local_diffi=[.2]*5,exiffi=[.2]*5)
            meta={"records":[],"features":["f"+str(i) for i in range(5)],
                  "cutoffs":{"Isolation Forest":.5,"Extended Isolation Forest":.5},"tree_base":1.5,"path_c":1.1}
            payload={FEATURE:report,BINDING:binding,"model_inputs":model_inputs(inputs,ROOT),
                     "projects":projects,"dpwh":meta,
                     "award":{"records":[{"record_id":"007","title":"PRIVATE_AWARD_COLLISION"}]},
                     "tender":{"records":[{"bid_reference":"007","title":"PRIVATE_TENDER_COLLISION"}]}}
            payload["snapshot_id"]=fx.sha(json_bytes(payload).rstrip(b"\n"))
            assert payload["snapshot_id"]!=manifest["snapshot_id"]
            cls.fixtures[name]=payload
            cls.originals[name]=original
            cls.expected[name]=[]
            for key,ordinal in ordinals.items():
                loc={"schema":SCHEMA,"dpwh_contract_id":key,"source_csv_row":ordinal,
                     "source_sha256":fx.sha(container),"source_release_id":rid,
                     "source_snapshot_id":manifest["snapshot_id"],
                     "source_provenance_sha256":fx.sha((inputs/"provenance.json").read_bytes()),
                     "source_projection_sha256":fx.sha((inputs/"tagum_dpwh.csv").read_bytes()),
                     "source_format":fmt,"fields":list(FIELDS)}
                cls.expected[name].append(loc)
                cls.raw[name,key]={f:national[ordinal-2][f] for f in FIELDS}
            if name=="plain":
                actual=audit_dpwh_release_completion_chronology(original,**args)
                old={k:v for k,v in payload.items() if k not in (FEATURE,BINDING,"snapshot_id")}
                old[ACTUAL]=actual
                old["snapshot_id"]=fx.sha(json_bytes(old).rstrip(b"\n"))
                cls.fixtures["actual"]=old
                cls.expected["actual"]={**next(l for l in cls.expected[name] if l["dpwh_contract_id"]=="a-1"),
                                        "schema":ACTUAL_SCHEMA,"fields":list(ACTUAL_FIELDS)}

    def js(self,body):
        program="const [fixtures,expected]="+json.dumps([self.fixtures,self.expected])+";\n"+HARNESS+body
        proc=subprocess.run([NODE,"-",str(ROOT/"dashboard_template.html")],input=program,cwd=ROOT,
                            encoding="utf-8",capture_output=True,timeout=60)
        self.assertEqual(proc.returncode,0,proc.stderr)
        return proc.stdout

    def test_exact_metadata_download_bytes_replay_five_target_cells_through_actual_cli(self):
        items=json.loads(self.js(r"""
const items=[];
for(const name of ["plain","gzip","resealed"]){
 const w=world(fixtures[name]);
 for(const loc of expected[name]){
  const n=w.downloads.length;w.choose(loc.dpwh_contract_id);
  const c=card(w.inspector()),g=group(c),button=only(saves(g),"one selected download");
  assert.equal(saves(w.inspector()).length,1);assert.equal(fallbacks(w.inspector()).length,0);
  assert.equal(w.downloads.length,n,"no unsolicited downloads");
  assert.notEqual(w.data.snapshot_id,loc.source_snapshot_id);
  const dl=clickDownload(w,button,loc);items.push({name,dl});
  purePrint(w,loc);
 }
 w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
}
assert.equal(expected.plain[0].source_sha256,expected.resealed[0].source_sha256);
assert.notEqual(expected.plain[0].source_release_id,expected.resealed[0].source_release_id);
assert.equal(new Set(items.map(x=>x.dl.name)).size,items.length);
process.stdout.write(JSON.stringify(items));
"""))
        self.assertEqual(len(items),15)
        for i,item in enumerate(items):
            name,download=item["name"],item["dl"]
            raw=download["body"].encode("utf-8")
            loc=json.loads(raw)
            self.assertEqual(list(loc),list(self.expected[name][0]))
            self.assertIn(loc,self.expected[name])
            self.assertLessEqual(len(raw),16*1024)
            path=self.root/("download-%02d.json"%i)
            path.write_bytes(raw)
            command=[sys.executable,"-B",str(ROOT/"tools"/"verify_dpwh_target_chronology_source_row.py"),
                     "--locator",str(path),"--release-root",str(self.root/"sealed"),"--original"]
            result=subprocess.run(command+[str(self.originals[name])],capture_output=True,encoding="utf-8",cwd=ROOT,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout),{"schema_version":1,"status":"matched","locator":loc,
                "cells":self.raw[name,loc["dpwh_contract_id"]]})
            self.assertEqual(result.stderr,"")
            wrong="plain" if name=="gzip" else "gzip"
            refusal=subprocess.run(command+[str(self.originals[wrong])],capture_output=True,encoding="utf-8",cwd=ROOT,timeout=30)
            self.assertEqual(refusal.returncode,1,refusal.stderr)
            self.assertEqual(json.loads(refusal.stdout),{"schema_version":1,"status":"unavailable"})

    def test_denied_or_unsupported_fallback_keeps_print_and_exact_retry(self):
        self.js(r"""
for(const mode of ["ok","blocked","unsupported"]){
 const w=world(plain,{download:mode}),c=card(w.inspector()),g=group(c),b=only(saves(g));
 for(let i=0;i<2;i++){
  b.click();const f=exactFallback(g,first);guardBytes(f.value,first);
  assert.match(controls(g).textContent,mode==="ok"?/Download requested/i:/Download unavailable/i);
  // Downloading or showing fallback is not an explicit print intent.
  const ambient=w.before();noLocator(ambient);assert.equal(cards(ambient).length,0);w.after();
  purePrint(w,first);
 }
 assert.equal(w.downloads.length,mode==="ok"?2:0);
 assert.equal(w.attempts.length,mode==="unsupported"?0:2);
 const old=exactFallback(g,first);w.choose("7");assert(!old.isConnected&&!fallbacks(w.inspector()).length);
 b.click();assert.equal(w.downloads.length,mode==="ok"?2:0);assert(!fallbacks(c).length);
 w.choose("007");const fresh=only(saves(w.inspector()));fresh.click();b.click();
 exactFallback(group(card(w.inspector())),first);assert.equal(w.downloads.length,mode==="ok"?3:0);
 w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
}
""")

    def test_default_demo_nonlead_binding_and_role_families(self):
        self.js(r"""
const absent=clone(plain);delete absent[F];delete absent[B];
const invalid=clone(plain);invalid[B].model_projection_text_sha256="0".repeat(64);
const badReport=clone(plain);badReport[F].leads[0].raw_cells.target_end_date="2024-02-30";
const wrongSnap=clone(plain);wrongSnap.snapshot_id="invalid";
const missingBinding=clone(plain);delete missingBinding[B];
const copiedBinding=clone(plain);copiedBinding[B]=clone(fixtures.resealed[B]);
for(const [data,options] of [[absent,{}],[invalid,{}],[badReport,{}],[wrongSnap,{}],[missingBinding,{}],
                            [copiedBinding,{}],[plain,{demo:true}]]){
 const w=world(data,options);noLocator(w.inspector());assert.equal(w.urls.size,0);noLocator(w.before());w.after();
}
const w=world(plain);
for(const key of ["SAME-DAY","INCOMPLETE"]){w.choose(key);noLocator(w.inspector());w.print();noLocator(w.before());w.after();}
const actual=world(fixtures.actual);actual.choose("a-1");
const old=only(saves(actual.inspector())),loc=expected.actual;old.click();
assert.equal(actual.downloads.length,1);assert.equal(actual.downloads[0].body,bytes(loc));
assert.equal(actual.downloads[0].name,expectedName(loc,"actual"));
assert(!byClass(actual.inspector(),"dpwh-target-source-locator").length);
const both=clone(plain);both[A]=clone(fixtures.actual[A]);const mixed=world(both);
mixed.choose("a-1");assert(!byClass(mixed.inspector(),"dpwh-target-source-locator").length);
const oldMixed=only(saves(mixed.inspector()));oldMixed.click();
assert.equal(mixed.downloads[0].body,bytes(loc),"old actual literal locator is unchanged");
""")

    def test_stale_selection_report_binding_projection_and_dom_controls_fail_closed(self):
        self.js(r"""
const reasons=["selection","epoch","snapshot","report","report-nested","report-content","binding","binding-content","model","model-data","projects","selected-row","sibling-row","route-id",
 "card-hidden","inspector-hidden","hidden-ancestor","detached-card","detached-group","group-hidden","group-help","moved-button","replaced-inspector","demo","control-hidden","control-disabled","control-label","control-type","control-text","source-order",
 "fallback-value","fallback-readonly","fallback-label","fallback-hidden","fallback-moved","output-replaced","output-hidden","output-status","output-extra",
 ...Array.from({length:10},(_,i)=>"cells-"+i),...Array.from({length:16},(_,i)=>"source-"+i)];
for(const why of reasons){
 const w=world(plain),c=card(w.inspector()),g=group(c),b=only(saves(g));clickDownload(w,b,first);
 const previous=exactFallback(g,first),output=controls(g);
 if(why==="selection")w.choose("7");
 if(why==="epoch")w.render();
 if(why==="snapshot")w.data.snapshot_id="f".repeat(64);
 if(why==="report")w.data[F]=clone(w.data[F]);
 if(why==="report-nested")w.data[F].release=clone(w.data[F].release);
 if(why==="report-content")w.data[F].leads[0].raw_cells.title+=" changed";
 if(why==="binding")w.data[B]=clone(w.data[B]);
 if(why==="binding-content")w.data[B].source_release_id="0".repeat(64);
 if(why==="model")w.data.model_inputs=clone(w.data.model_inputs);
 if(why==="model-data")w.data.model_inputs.data=clone(w.data.model_inputs.data);
 if(why==="projects")w.data.projects=w.data.projects.slice();
 if(why==="selected-row")w.data.projects[w.data.projects.findIndex(x=>x.dpwh_contract_id==="007")]=clone(w.data.projects.find(x=>x.dpwh_contract_id==="007"));
 if(why==="sibling-row")w.data.projects[w.data.projects.findIndex(x=>x.dpwh_contract_id==="7")]=clone(w.data.projects.find(x=>x.dpwh_contract_id==="7"));
 if(why==="route-id")w.scope.projectState.selected="7";
 if(why==="card-hidden")c.hidden=true;
 if(why==="inspector-hidden")w.inspector().hidden=true;
 if(why==="hidden-ancestor"){const wrapper=w.node("div");wrapper.hidden=true;w.id("infrastructure").append(wrapper);wrapper.append(w.inspector());}
 if(why==="detached-card")c.remove();
 if(why==="detached-group")g.remove();
 if(why==="group-hidden")g.hidden=true;
 if(why==="group-help")g.children[0].textContent+=" changed";
 if(why==="moved-button")w.inspector().append(b);
 if(why==="replaced-inspector")w.replaceInspector();
 if(why==="demo")w.scope.publicReviewDemo=true;
 if(why==="control-hidden")b.hidden=true;
 if(why==="control-disabled")b.disabled=true;
 if(why==="control-label")b.setAttribute("aria-label","Wrong locator");
 if(why==="control-type")b.type="submit";
 if(why==="control-text")b.textContent="Wrong action";
 if(why==="source-order"){const dl=only(byClass(c,"dpwh-target-chronology-source"));dl.append(dl.children[0]);}
 if(why==="fallback-value")previous.value="tampered";
 if(why==="fallback-readonly")previous.readOnly=false;
 if(why==="fallback-label")previous.setAttribute("aria-label","wrong");
 if(why==="fallback-hidden")previous.hidden=true;
 if(why==="fallback-moved")c.append(previous);
 if(why==="output-replaced"){const substitute=w.node("div","","source-locator-output");output.remove();g.append(substitute);}
 if(why==="output-hidden")output.hidden=true;
 if(why==="output-status")output.children[0].textContent="different message";
 if(why==="output-extra")output.append(w.node("p","fabricated"));
 if(why.startsWith("cells-"))only(byClass(c,"dpwh-target-chronology-cells")).children[+why.split("-")[1]].textContent+=" changed";
 if(why.startsWith("source-")&&why!=="source-order")only(byClass(c,"dpwh-target-chronology-source")).children[+why.split("-")[1]].textContent+=" changed";
 b.click();assert.equal(w.downloads.length,1,why);assert.equal(w.urls.size,1,why);
 assert(!fallbacks(g).length,why+" stale local fallback cleared");
}
""")

    def test_tab_filter_reset_saved_exact_case_and_dirty_note_remain_isolated(self):
        self.js(r"""
const w=world(plain),b=only(saves(w.inspector()));w.only();const current=only(saves(w.inspector()));assert.notEqual(b,current);
const note=only(byClass(w.inspector(),"synthetic-dirty-note"));note.value="PRIVATE_DRAFT_007";note.oninput();
clickDownload(w,current,first);assert.equal(w.drafts.get("dpwh:007"),"PRIVATE_DRAFT_007");
for(const tab of ["saved","awards","tenders","evidence"]){
 w.tab(tab);assert(!fallbacks(w.inspector()).length);current.click();assert.equal(w.downloads.length,1);
 w.tab("infrastructure",true);current.click();assert.equal(w.downloads.length,1);
}
w.tab("infrastructure");const newButton=only(saves(w.inspector()));clickDownload(w,newButton,first);
w.run("resetDpwhFilters()");assert(!fallbacks(w.inspector()).length);newButton.click();assert.equal(w.downloads.length,2);
w.render();w.only();w.choose("007");const savedButton=only(saves(w.inspector()));clickDownload(w,savedButton,first);
w.tab("saved");w.openSaved("dpwh:SAME-DAY");assert.equal(w.scope.projectState.selected,"SAME-DAY");assert(!w.id(D+"Only").checked);
noLocator(w.inspector());savedButton.click();assert.equal(w.downloads.length,3);
w.tab("saved");w.openSaved("dpwh:007");assert.equal(w.scope.projectState.selected,"007");
assert.equal(only(byClass(w.inspector(),"synthetic-dirty-note")).value,"PRIVATE_DRAFT_007");
const revived=only(saves(w.inspector()));clickDownload(w,revived,first);
for(const kind of ["award","tender"]){
 w.tab("saved");w.openSaved(kind+":007");assert.equal(w.other().kind,kind);assert(w.id("infrastructure").hidden);
 revived.click();assert.equal(w.downloads.length,4);assert(!fallbacks(w.inspector()).length);
}
assert.equal(w.drafts.get("dpwh:007"),"PRIVATE_DRAFT_007");
w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
""")

    def test_selected_print_never_includes_locator_fallback_or_stale_source_card(self):
        self.js(r"""
for(const mode of ["ok","blocked","unsupported"]){
 const w=world(plain,{download:mode}),b=only(saves(w.inspector()));
 b.click();purePrint(w,first);w.print();
 w.choose("7");const stale=w.before();assert.equal(cards(stale).length,0);noLocator(stale);w.after();
}
const w=world(plain,{download:"blocked"}),c=card(w.inspector()),b=only(saves(c));
b.click();w.print();exactFallback(group(c),first);
only(byClass(c,"dpwh-target-chronology-cells")).children[3].textContent+=" tampered";
const stale=w.before();assert.equal(cards(stale).length,0);noLocator(stale);w.after();
const bad=world(plain,{download:"blocked"}),button=only(saves(bad.inspector()));button.click();bad.print();
only(fallbacks(bad.inspector())).value="changed";
const detached=bad.before();assert.equal(cards(detached).length,0);noLocator(detached);bad.after();
""")

    def test_shared_legacy_byte_contract_and_exact_16_kib_bound(self):
        self.js(r"""
const w=world(plain),item=w.node("div");w.document.body.append(item);w.scope.item=item;
w.scope.loc={schema_version:1,source_system:"philgeps_quarterly",audit:"award_ntp_contract_end_chronology_audit",
 selection_key:"philgeps:award:7",case_id:"philgeps:award:7",source_release:"2026Q4",source_sha256:"a".repeat(64),
 source_record_number:"2",fields:["award_reference","bid_reference","award_notice_status","notice_to_proceed_date","contract_end_date"],dashboard_snapshot_id:"d".repeat(64)};
w.run('addLocalSourceLocatorControl(item,loc,"Award 7 source","legacy.json",()=>true,"Award 7 JSON",true)');
only(saves(item)).click();assert.deepEqual(w.downloads[0],{name:"legacy.json",body:bytes(w.scope.loc),type:"application/json"});
for(const size of [16384,16385]){
 item.replaceChildren();w.scope.loc={pad:""};w.scope.loc.pad="x".repeat(size-bytes(w.scope.loc).length);
 w.run('addLocalSourceLocatorControl(item,loc,"synthetic","size.json",()=>true)');
 if(size===16384){only(saves(item)).click();assert.equal(Buffer.byteLength(w.downloads.at(-1).body,"utf8"),size);}
 else{assert(!saves(item).length);assert.match(item.textContent,/size limit/i);}
}
assert.equal(w.downloads.length,2);w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
""")


if __name__=="__main__":
    unittest.main()
