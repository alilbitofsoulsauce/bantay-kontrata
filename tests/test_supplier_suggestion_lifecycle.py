"""Synthetic normal supplier lookups in the actual Triage form listeners."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


HTML = Path(__file__).resolve().parents[1] / "dashboard_template.html"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
FIXTURE = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const source = fs.readFileSync(process.argv[1],"utf8");
const start=source.indexOf("let triageInitialized =");
const finish=source.indexOf("/* ---------- TAB 4:",start);
assert(start>=0 && finish>start);
const triageSource=source.slice(start,finish);
const A="Synthetic Alpha", B="Synthetic Beta", C="Synthetic Gamma";
const FALLBACK=[A,"Synthetic Directory Reference"];
const PRESET="Fictional Training Supplier Test";

function node(tag,textContent="",className=""){
  return {tag,textContent,className,children:[],attrs:new Map(),events:new Map(),hidden:false,isConnected:true,
    value:"",selectionStart:0,selectionEnd:0,
    get options(){return this.children;},
    append(...entries){this.children.push(...entries);},
    replaceChildren(...entries){this.children=[...entries];},
    setAttribute(name,value){this.attrs.set(name,String(value));},
    getAttribute(name){return this.attrs.get(name) ?? null;},
    hasAttribute(name){return this.attrs.has(name);},
    removeAttribute(name){this.attrs.delete(name);},
    addEventListener(name,cb){this.events.set(name,cb);},
    reportValidity:()=>false, // Test suggestion handlers only; fixtures never submit a model request.
  };
}
function deferred(){
  let resolve,reject;
  const promise=new Promise((ok,bad)=>{resolve=ok;reject=bad;});
  return {resolve,reject,promise};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
async function setup({mode="local",serverReviewMode=true}={}){
  const controls=new Map(), timers=new Map(), calls=[];
  const id=name=>controls.get(name)??controls.set(name,node(name)).get(name);
  const input=id("triageAwardVendor"), list=id("triageVendorList"), hint=id("triageVendorHint");
  const document={documentElement:{dataset:{reviewMode:mode}},activeElement:input};
  const scope={
    node,id,document,serverReviewMode,serverHealth:null,
    data:{tender:{records:[]}},categories:["Synthetic"],
    vendorDirectory:FALLBACK.map((awardee_name,i)=>({
      awardee_name,total_awards:i+3,awards_2025:i+1,total_amount_php:300,
      share_pct:3,max_burst_30d:1,
    })),
    BUILTIN_TRIAGE_PRESETS:[{kind:"award",title:"Fictional fixture",note:"No live scoring",values:{
      award_title:"Synthetic exercise",awardee_name:PRESET,category:"Synthetic",
    }}],
    option(target,value){const choice=node("option",String(value));choice.value=String(value);target.append(choice);},
    triageState:{kind:"tender",liveAvailable:false},
    clean:value=>String(value??"").trim().toLowerCase(),
    number:Intl.NumberFormat("en-PH"),money:Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP"}),
    drawTriageUnavailable:()=>{},
    renderTriageDiagnostic:()=>{throw new Error("No scoring requested");},
    setTimeout(callback){const marker=++clock;timers.set(marker,callback);return marker;},
    clearTimeout(marker){timers.delete(marker);},
    AbortController,
    fetch(rawUrl){
      const url=new URL(rawUrl,"http://synthetic.invalid");
      assert.equal(url.origin,"http://synthetic.invalid");
      assert.equal(url.pathname,"/api/xai/vendors");
      const result=deferred();
      calls.push({query:url.searchParams.get("q"),...result});
      return result.promise;
    },
  };
  let clock=0;
  input.setAttribute("list","triageVendorList");
  const awardForm=id("triageAwardForm");
  awardForm.reset=()=>{input.value="";input.selectionStart=0;input.selectionEnd=0;};
  id("triageTenderForm").reset=()=>{};
  await vm.runInNewContext(triageSource+"\ninitLiveTriageIfNeeded();",scope);
  id("triageSwitchAward").onclick();
  function type(value,caret=value.length){
    input.value=value;
    input.selectionStart=input.selectionEnd=caret;
    input.events.get("input")({type:"input",target:input,currentTarget:input});
    awardForm.events.get("input")({type:"input",target:input,currentTarget:awardForm});
  }
  function dispatch(){
    assert.equal(timers.size,1);
    const [key,callback]=timers.entries().next().value;
    timers.delete(key);
    return callback();
  }
  const choices=()=>list.children.map(node=>node.value);
  const reply=(index,names)=>calls[index].resolve({
    ok:true,status:200,json:async()=>names.map(awardee_name=>({awardee_name})),
  });
  return {id,input,list,hint,document,timers,calls,type,dispatch,choices,reply,
    reset:()=>id("triageAwardReset").onclick(),
    fictional:()=>id("triagePresets").children[0].onclick()};
}
"""


@unittest.skipUnless(NODE, "Node is required for supplier suggestion race tests.")
class SupplierSuggestionLifecycleTests(unittest.TestCase):
    def invoke(self, assertions):
        program = FIXTURE + "(async()=>{\n" + assertions + "\n})().catch(error=>{console.error(error);process.exitCode=1});"
        result = subprocess.run(
            [NODE, "-e", program, str(HTML)],
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_only_latest_query_paints_when_older_json_arrives_last(self):
        self.invoke(r"""
const f=await setup();
f.type(B);
f.dispatch();
const body=deferred();
let readingOld=false;
f.calls[0].resolve({ok:true,status:200,json(){readingOld=true;return body.promise;}});
await tick();
assert.equal(readingOld,true);

f.type(A,4);
const exactHint=f.hint.textContent;
assert.match(exactHint,/Register match \(verify identity\)/);
f.dispatch();
assert.deepEqual(f.calls.map(c=>c.query),[B,A]);
f.reply(1,["Synthetic New Alpha Result"]);
await tick();
assert.deepEqual(f.choices(),["Synthetic New Alpha Result"]);
body.resolve([{awardee_name:"Synthetic Obsolete Beta Result"}]);
await tick();
assert.deepEqual(f.choices(),["Synthetic New Alpha Result"]);
assert.equal(f.hint.textContent,exactHint);
assert.equal(f.hint.hidden,false);
assert.equal(f.input.value,A);
assert.equal(f.input.selectionStart,4);
assert.equal(f.input.selectionEnd,4);
assert.equal(f.document.activeElement,f.input);
""")

    def test_returning_to_same_query_does_not_revive_old_request(self):
        self.invoke(r"""
const f=await setup();
for (const query of [A,B,A]) {
  f.type(query);
  f.dispatch();
}
f.reply(2,["Synthetic Latest Alpha"]);
await tick();
assert.deepEqual(f.choices(),["Synthetic Latest Alpha"]);
f.reply(0,["Synthetic Old Alpha"]);
f.calls[1].reject(new Error("Synthetic ordinary lookup failure"));
await tick();
assert.deepEqual(f.choices(),["Synthetic Latest Alpha"]);
""")

    def test_short_and_cleared_input_cancel_pending_or_prevent_late_paint(self):
        self.invoke(r"""
const f=await setup();
f.type(A);
assert.equal(f.timers.size,1);
f.type("S");
assert.equal(f.timers.size,0);
assert.equal(f.calls.length,0);
assert.deepEqual(f.choices(),FALLBACK);
f.type(B);
f.dispatch();
f.type("");
assert.equal(f.timers.size,0);
assert.equal(f.hint.hidden,true);
f.reply(0,["Synthetic Cleared Input Late Result"]);
await tick();
assert.deepEqual(f.choices(),FALLBACK);
assert.equal(f.input.value,"");
""")

    def test_mode_fictional_preset_and_programmatic_reset_invalidate_requests(self):
        self.invoke(r"""
const f=await setup();
f.type(A); f.dispatch();
f.id("triageSwitchTender").onclick();
f.id("triageSwitchAward").onclick();
assert.equal(f.input.value,A,"Reopening Award retains the input");
f.reply(0,["Synthetic Previous Mode Result"]);
await tick();
assert.deepEqual(f.choices(),FALLBACK);

f.type(B); f.dispatch();
f.fictional();
assert.equal(f.input.value,PRESET);
assert.equal(f.input.hasAttribute("list"),false);
assert.equal(f.hint.hidden,true);
f.type(PRESET);
assert.equal(f.timers.size,0);
f.reply(1,["Synthetic Before Preset Result"]);
await tick();
assert.deepEqual(f.choices(),FALLBACK);
f.reset();
assert.equal(f.input.value,"");
assert.equal(f.input.getAttribute("list"),"triageVendorList");

f.type(B); f.dispatch();
f.reset();
assert.equal(f.input.value,"");
assert.equal(f.timers.size,0);
assert.equal(f.hint.hidden,true);
f.reply(2,["Synthetic Before Reset Result"]);
await tick();
assert.deepEqual(f.choices(),FALLBACK);
f.type(C); f.dispatch();
f.reply(3,["Synthetic Fresh After Reset Result"]);
await tick();
assert.deepEqual(f.choices(),["Synthetic Fresh After Reset Result"]);
""")

    def test_current_empty_or_failed_lookup_leaves_embedded_options_and_honest_hint(self):
        self.invoke(r"""
const f=await setup();
f.type(A); f.dispatch();
f.reply(0,["Synthetic Live-Only Result"]);
await tick();
assert.deepEqual(f.choices(),["Synthetic Live-Only Result"]);

f.type(B,2);
assert.deepEqual(f.choices(),FALLBACK,"Previous options must not be offered during the new query");
const honest=f.hint.textContent;
assert.match(honest,/No exact match in the embedded supplier register/);
assert.match(honest,/not proof of no supplier history/);
f.dispatch();
f.reply(1,[]);
await tick();
assert.deepEqual(f.choices(),FALLBACK);
assert.equal(f.hint.textContent,honest);
assert.equal(f.input.selectionStart,2);

f.type(C,3); f.dispatch();
f.calls[2].resolve({ok:false,status:503});
await tick();
assert.deepEqual(f.choices(),FALLBACK);
assert.equal(f.hint.textContent,honest);
assert.equal(f.input.value,C);
assert.equal(f.input.selectionStart,3);
""")

    def test_demo_and_browser_only_modes_keep_local_exact_hint_without_lookups(self):
        self.invoke(r"""
for(const options of [{mode:"demo",serverReviewMode:true},{serverReviewMode:false}]){
  const f=await setup(options);
  f.type(A);
  assert.equal(f.timers.size,0);
  assert.equal(f.calls.length,0);
  assert.deepEqual(f.choices(),FALLBACK);
  assert.match(f.hint.textContent,/Register match \(verify identity\)/);
}
""")
