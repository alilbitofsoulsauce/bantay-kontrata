"""Exercise the actual what-if controls with synthetic ranges and deferred local replies."""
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
const begin=source.indexOf("function drawRecourseAndWhatIf(");
const end=source.indexOf("function drawScenario(",begin);
assert(begin>=0 && end>begin);
const scenario=source.slice(begin,end);
const model={cutoffs:{"Isolation Forest":.6,"Extended Isolation Forest":.65}};
const scores={anomaly_score:.72,extended_score:.69};
const dpwh={...scores,dpwh_contract_id:"SYNTH-PROJECT-01",cost_abc_ratio:.95,variance_days:null,variance_days_feat:13};
const tender={...scores,bid_reference:"99009101",approved_budget_php:12345.75,budget_peer_median_php:100000,notice_window_days:4};

function node(tag,initial="",className=""){
  let label=String(initial), rangeValue="";
  return {tag,className,children:[],attrs:{},events:new Map(),id:"",hidden:false,disabled:false,style:{},
    get textContent(){return label;},
    set textContent(value){label=String(value);this.children=[];},
    get value(){return rangeValue;},
    set value(value){
      if(this.type!=="range"){rangeValue=String(value);return;}
      const min=Number(this.min), max=Number(this.max), step=Number(this.step);
      const numeric=Number(value);
      let bounded=Math.min(max,Math.max(min,Number.isFinite(numeric)?numeric:(min+max)/2));
      if(this.step!=="any" && Number.isFinite(step) && step>0){
        bounded=min+Math.round((bounded-min)/step)*step;
        if(bounded>max) bounded-=step;
      }
      rangeValue=String(Number(bounded.toFixed(10)));
    },
    get valueAsNumber(){return Number(rangeValue);},
    append(...child){this.children.push(...child);},
    replaceChildren(...child){label="";this.children=[...child];},
    setAttribute(name,value){this.attrs[name]=String(value);},
    addEventListener(name,cb){this.events.set(name,cb);}};
}
const walk=e=>typeof e==="string"?[]:[e,...e.children.flatMap(walk)];
const text=e=>typeof e==="string"?e:[e.textContent,...e.children.map(text)].join(" ").trim();
const signed=(value,digits)=>value.toFixed(digits);
function arrange(kind,record){
  const host=node("section"), calls=[], timers=new Map();
  let timerId=0;
  const data=Object.freeze({...record});
  vm.runInNewContext(scenario+"\ndrawRecourseAndWhatIf(host,kind,data,model);",{
    node,host,kind,data,model,serverReviewMode:true,signed,
    number:Intl.NumberFormat("en-PH"), money:Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP"}),
    pct:(value,digits)=>(value*100).toFixed(digits)+"%",
    numOr:(value,fallback)=>Number.isFinite(value)?value:fallback,
    getCounterfactual:()=>({narrative:"Synthetic",changes:[],recourse_score:null}),
    document:{createTextNode:String},
    setTimeout(callback){const id=++timerId;timers.set(id,callback);return id;},
    clearTimeout(id){timers.delete(id);},
    fetch(url,options){
      assert.equal(url,"/api/xai/whatif");
      assert.equal(options.method,"POST");
      let resolve;
      const promise=new Promise(done=>{resolve=done;});
      calls.push({body:JSON.parse(options.body),resolve});
      return promise;
    },
  });
  const readout=walk(host).find(e=>e.className==="scenario-readout");
  const reset=walk(host).find(e=>e.tag==="button");
  assert(readout && reset);
  assert.equal(reset.textContent,"Reset changes");
  const input=key=>{
    const result=walk(host).find(e=>e.id===kind+"-whatif-"+key);
    assert(result,key);
    return result;
  };
  function change(key,value){
    const control=input(key);
    control.value=value;
    control.events.get("input")({type:"input",target:control,currentTarget:control});
  }
  function send(){
    assert.equal(timers.size,1);
    const [id,callback]=timers.entries().next().value;
    timers.delete(id);
    return callback();
  }
  function reply(index,ifScore=.45,eifScore=.55){
    calls[index].resolve({ok:true,status:200,json:async()=>({anomaly_score:ifScore,extended_score:eifScore})});
  }
  const fieldText=key=>text(walk(host).find(e=>e.children.includes(input(key))));
  return {host,calls,timers,input,fieldText,change,send,reply,reset:()=>reset.onclick(),read:()=>text(readout)};
}
"""


@unittest.skipUnless(NODE, "Node is required for live what-if control tests.")
class LiveWhatIfControlsTests(unittest.TestCase):
    def invoke(self, assertions):
        program = FIXTURE + "(async()=>{\n" + assertions + "\n})().catch(error=>{console.error(error);process.exitCode=1});"
        result = subprocess.run(
            [NODE, "-e", program, str(HTML)],
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_missing_dpwh_variance_is_not_posted_when_cost_ratio_changes(self):
        self.invoke(r"""
const f=arrange("dpwh",dpwh);
assert.match(f.read(),/Saved IF: 0\.7200/);
assert.equal(f.calls.length,0);
assert.equal(f.timers.size,0);
const variance=f.input("variance_days");
assert.equal(variance.hidden,true);
assert.equal(variance.disabled,true);
assert.equal(variance.events.has("input"),false);
assert.match(f.fieldText("variance_days"),/Unavailable in this snapshot/);
assert.doesNotMatch(f.fieldText("variance_days"),/13 days|0 days/);
f.change("cost_abc_ratio",.954);
const request=f.send();
assert.deepEqual(f.calls[0].body,{
  kind:"dpwh",record_id:dpwh.dpwh_contract_id,overrides:{cost_abc_ratio:.954}
});
f.reply(0);
await request;
assert.match(f.read(),/Simulated IF: 0\.4500/);
assert.doesNotMatch(f.read(),/Saved IF:/);
""")

    def test_normalized_tender_thumb_is_omitted_until_edited_and_removed_on_return(self):
        self.invoke(r"""
const f=arrange("tender",tender);
const abc=f.input("approved_budget_php");
assert.equal(abc.value,"15000");
assert.notEqual(Number(abc.value),tender.approved_budget_php);
const publishedBudget=Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP"}).format(tender.approved_budget_php);
assert(f.fieldText("approved_budget_php").includes(publishedBudget),"Untouched control displays the exact recorded amount");
assert.match(f.fieldText("notice_window_days"),/Hypothetical portal interval \(calendar days\)/);
assert.match(text(f.host),/Unchanged inputs stay at the model’s baseline/);
f.change("notice_window_days",5);
let request=f.send();
assert.deepEqual(f.calls[0].body,{
  kind:"tender",record_id:tender.bid_reference,overrides:{notice_window_days:5}
});
f.reply(0);
await request;

f.change("approved_budget_php",25000);
request=f.send();
assert.deepEqual(f.calls[1].body.overrides,{approved_budget_php:25000,notice_window_days:5});
f.reply(1);
await request;

f.change("approved_budget_php",15000);
request=f.send();
assert.deepEqual(f.calls[2].body.overrides,{notice_window_days:5});
assert(f.fieldText("approved_budget_php").includes(publishedBudget));
f.reply(2);
await request;

f.change("notice_window_days",6);
assert.equal(f.timers.size,1);
f.change("notice_window_days",4);
assert.equal(f.timers.size,0,"Returning every thumb to its starting position cancels queued work");
assert.equal(f.calls.length,3);
assert.match(f.read(),/Saved IF: 0\.7200/);
""")

    def test_genuine_zero_is_a_valid_override_and_a_genuine_observed_baseline(self):
        self.invoke(r"""
const f=arrange("dpwh",{...dpwh,cost_abc_ratio:null,variance_days:5});
f.change("variance_days",0);
const request=f.send();
assert.deepEqual(f.calls[0].body.overrides,{variance_days:0});
f.reply(0);
await request;

const observedZero=arrange("dpwh",{...dpwh,variance_days:0});
assert.equal(observedZero.input("variance_days").hidden,false);
assert.equal(observedZero.input("variance_days").disabled,false);
assert.match(observedZero.fieldText("variance_days"),/0 days/);
observedZero.change("variance_days",1);
assert.equal(observedZero.timers.size,1);
observedZero.change("variance_days",0);
assert.equal(observedZero.timers.size,0);
assert.equal(observedZero.calls.length,0);
assert.match(observedZero.read(),/Saved IF: 0\.7200/);
""")

    def test_rapid_edits_and_reset_discard_stale_replies_without_extra_requests(self):
        self.invoke(r"""
const f=arrange("tender",tender);
f.change("notice_window_days",5);
const older=f.send();
f.change("notice_window_days",6);
const latest=f.send();
assert.deepEqual(f.calls.map(x=>x.body.overrides),[{notice_window_days:5},{notice_window_days:6}]);
f.reply(1,.41,.51);
await latest;
assert.match(f.read(),/Simulated IF: 0\.4100/);
f.reply(0,.83,.88);
await older;
assert.match(f.read(),/Simulated IF: 0\.4100/);

f.change("notice_window_days",7);
const beforeReset=f.send();
f.reset();
assert.equal(f.input("approved_budget_php").value,"15000");
assert.equal(f.input("notice_window_days").value,"4");
assert.match(f.read(),/Saved IF: 0\.7200/);
f.calls[2].resolve({ok:false,status:503});
await beforeReset;
assert.match(f.read(),/Saved IF: 0\.7200/);
assert.equal(f.calls.length,3);

f.change("notice_window_days",8);
assert.equal(f.timers.size,1);
f.reset();
assert.equal(f.timers.size,0);
assert.equal(f.calls.length,3);
assert.match(f.read(),/Saved IF: 0\.7200/);
""")
