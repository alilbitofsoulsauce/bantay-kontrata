"""Synthetic deduplication and freshness tests for actual Triage form submits."""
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
const end=source.indexOf("/* ---------- TAB 4:",start);
assert(start>=0 && end>start);
const init=source.slice(start,end);
const navStart=source.indexOf("function selectTab(");
const navEnd=source.indexOf("function drawTimeline(",navStart);
assert(navStart>=0 && navEnd>navStart);
const navigation=source.slice(navStart,navEnd);
const healthStart=source.indexOf('window.addEventListener("bantayhealth"');
const healthEnd=source.indexOf("initializeEvidenceWorkspace();",healthStart);
assert(healthStart>=0 && healthEnd>healthStart);
const healthListener=source.slice(healthStart,healthEnd);
const SNAPSHOT="a".repeat(64), OTHER="b".repeat(64);
const defaults={
  award:{
    triageAwardTitle:"Synthetic award draft",triageAwardVendor:"Synthetic Fixture Supplier",
    triageAwardCategory:"Synthetic",triageAwardAmount:"1200",triageAwardDate:"2026-02-06",
    triageAwardAbc:"1600",triageAwardMode:"Public Bidding",
  },
  tender:{
    triageTenderTitle:"Synthetic Tender draft",triageTenderClass:"Goods",triageTenderMode:"Public Bidding",
    triageTenderBudget:"1600",triageTenderPubDate:"2026-02-01",triageTenderCloseDate:"2026-02-06",
  },
};
const turn=()=>new Promise(resolve=>setImmediate(resolve));
function node(tag,textContent="",className=""){
  return {tag,id:tag,textContent,className,focus(){this.focused=true;},children:[],attrs:new Map(),events:new Map(),isConnected:true,hidden:false,
    value:"",get options(){return this.children;},
    append(...items){this.children.push(...items);},
    replaceChildren(...items){this.children=[...items];},
    setAttribute(name,value){this.attrs.set(name,String(value));},
    getAttribute(name){return this.attrs.get(name) ?? null;},
    hasAttribute(name){return this.attrs.has(name);},
    removeAttribute(name){this.attrs.delete(name);},
    addEventListener(name,cb){this.events.set(name,cb);},
    reportValidity:()=>true,
  };
}
async function setup({mode="local",serverReviewMode=true,serverHealth=null,openDraft=true,presets=[]}={}){
  const nodes=new Map(),requests=[],traffic=[],events=[],paints=[],windowEvents=new Map();
  const id=name=>nodes.get(name)??nodes.set(name,node(name)).get(name);
  const feedback=id("triageFeedback");
  const vendor=id("triageAwardVendor");
  vendor.setAttribute("list","triageVendorList");
  const suffix=kind=>kind[0].toUpperCase()+kind.slice(1);
  const form=kind=>id("triage"+suffix(kind)+"Form");
  for(const kind of ["award","tender"]){
    form(kind).reset=()=>{for(const name of Object.keys(defaults[kind]))id(name).value="";};
  }
  let view;
  const overview=id("overview-tab"), draft=id("draft-tab");
  overview.dataset={section:"overview"}; draft.dataset={section:"triage"};
  overview.setAttribute("aria-selected","true");
  id("triage").hidden=true;
  id("infrastructure").hidden=true;
  let dpwhRefreshes=0;
  const window={
    scrollTo(){},
    addEventListener(name,callback){windowEvents.set(name,callback);},
    dispatchEvent(event){windowEvents.get(event.type)?.(event);},
  };
  const scope={
    node,id,serverReviewMode,serverHealth,window,tabs:[overview,draft],
    renderProjects(){dpwhRefreshes++;},
    document:{documentElement:{dataset:{reviewMode:mode}}},
    data:{snapshot_id:SNAPSHOT,tender:{records:[{classification:"Goods",procurement_mode:"Public Bidding"}]}},
    categories:["Synthetic"],vendorDirectory:[],BUILTIN_TRIAGE_PRESETS:presets,
    option(target,value){const choice=node("option",value);choice.value=value;target.append(choice);},
    triageState:{kind:"tender",liveAvailable:false},clean:value=>String(value??"").toLowerCase(),
    number:Intl.NumberFormat("en-PH"),money:Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP"}),
    drawTriageUnavailable(title,reason){view={state:title,reason};events.push(view);},
    normalizeLiveScoreResponse(kind,raw,payload){
      return raw?.synthetic_readback ? {kind,value:raw.synthetic_readback,payload} : null;
    },
    renderTriageDiagnostic(kind,result){
      view={state:"displayed",kind,value:result.value};paints.push(view); events.push(view);
    },
    setTimeout(){throw new Error("Fixture submits only, no supplier searches");},
    clearTimeout(){},
    fetch(url,options){
      traffic.push(url);
      assert.match(url,/^\/api\/xai\/score-(award|tender)$/);
      assert.equal(options.method,"POST");
      let resolve,reject;
      const promise=new Promise((ok,bad)=>{resolve=ok;reject=bad;});
      requests.push({kind:url.split("-").at(-1),body:JSON.parse(options.body),resolve,reject});
      return promise;
    },
  };
  vm.runInNewContext(init+"\n"+navigation+"\n"+healthListener,scope);
  const open=()=>draft.events.get("click")();
  if(openDraft) {open(); await turn();}
  function fill(kind){for(const [name,value] of Object.entries(defaults[kind]))id(name).value=value;}
  function edit(kind,key,value,eventType="input"){
    const field=id(key);
    field.value=value;
    const f=form(kind);
    f.events.get(eventType)?.({type:eventType,target:field,currentTarget:f});
  }
  function submit(kind){
    let prevented=false;
    form(kind).onsubmit({preventDefault(){prevented=true;}});
    assert.equal(prevented,true);
  }
  async function reply(i,tag,code=200){
    const payload=code===200?{synthetic_readback:tag}:{error:tag};
    requests[i].resolve({ok:code===200,status:code,json:async()=>payload});
    await turn();
  }
  return {requests,traffic,paints,events,id,fill,edit,submit,reply,open,
    leave:()=>overview.events.get("click")(),
    health(payload){scope.serverHealth=payload;window.dispatchEvent({type:"bantayhealth",detail:payload});},
    badge:()=>id("triageModeBadge").textContent,dpwhRefreshes:()=>dpwhRefreshes,
    switchTo:kind=>id("triageSwitch"+suffix(kind)).onclick(),
    reset:kind=>id("triage"+suffix(kind)+"Reset").onclick(),
    showing:()=>view,feedback:()=>feedback.textContent};
}
"""


@unittest.skipUnless(NODE, "Node is required for coalesced Triage submit tests.")
class TriageSubmitLifecycleTests(unittest.TestCase):
    def invoke(self, assertions):
        program = FIXTURE + "(async()=>{\n" + assertions + "\n})().catch(error=>{console.error(error);process.exitCode=1});"
        result = subprocess.run(
            [NODE, "-e", program, str(HTML)],
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_identical_submit_coalesces_while_fetch_and_json_are_pending(self):
        self.invoke(r"""
const f=await setup();
f.switchTo("award");
f.fill("award");
f.submit("award");
const waiting=f.showing();
assert.equal(waiting.state,"Scoring draft");
f.submit("award");
assert.equal(f.requests.length,1);
assert.equal(f.showing(),waiting,"A duplicate must not reset the current view/token");

let deliver;
const body=new Promise(resolve=>{deliver=resolve;});
let readBody=false;
f.requests[0].resolve({ok:true,status:200,json(){readBody=true;return body;}});
await turn();
assert.equal(readBody,true);
f.submit("award");
assert.equal(f.requests.length,1,"Decoding is part of the pending request");
deliver({synthetic_readback:"first exact draft"});
await turn();
assert.deepEqual(f.paints,[{state:"displayed",kind:"award",value:"first exact draft"}]);
assert.equal(f.feedback(),"Scoring complete for the submitted draft.");

f.submit("award");
assert.equal(f.requests.length,2,"Completed drafts may be explicitly rerun");
assert.deepEqual(f.requests[0].body,f.requests[1].body);
await f.reply(1,"second exact draft");
assert.equal(f.showing().value,"second exact draft");
""")

    def test_current_failure_does_not_block_identical_retry(self):
        self.invoke(r"""
for(const failure of ["transport","ordinary 503","JSON read"]){
  const f=await setup();
  f.switchTo("award");
  f.fill("award");
  f.submit("award");
  if(failure==="transport") f.requests[0].reject(new Error("Synthetic connection loss"));
  else if(failure==="ordinary 503") await f.reply(0,"Synthetic engine unavailable",503);
  else f.requests[0].resolve({ok:true,status:200,json:()=>Promise.reject(new Error("Synthetic JSON read failure"))});
  await turn();
  assert.equal(f.showing().state,"Scoring unavailable");
  assert.equal(f.paints.length,0);
  f.submit("award");
  f.submit("award");
  assert.equal(f.requests.length,2);
  assert.deepEqual(f.requests[0].body,f.requests[1].body);
  await f.reply(1,"fresh retry");
  assert.equal(f.showing().value,"fresh retry");
}
""")

    def test_identical_payload_after_edit_reset_or_mode_change_is_new(self):
        self.invoke(r"""
for(const invalidate of [
  f=>{f.edit("award","triageAwardAmount","1201");f.edit("award","triageAwardAmount","1200");},
  f=>{f.reset("award");f.fill("award");},
  f=>{f.switchTo("tender");f.switchTo("award");},
]){
  const f=await setup();
  f.switchTo("award");
  f.fill("award");
  f.submit("award");
  invalidate(f);
  f.submit("award");
  assert.equal(f.requests.length,2,"An identical reentered body is a new form generation");
  assert.deepEqual(f.requests[0].body,f.requests[1].body);
  await f.reply(0,"obsolete draft");
  assert.equal(f.paints.length,0);
  assert.equal(f.showing().state,"Scoring draft");
  f.submit("award");
  assert.equal(f.requests.length,2,"Old request cleanup must not release the newer pending slot");
  await f.reply(1,"new generation");
  assert.equal(f.showing().value,"new generation");
}
""")

    def test_changed_draft_and_other_kind_allow_new_posts_without_stale_paint(self):
        self.invoke(r"""
const f=await setup();
f.switchTo("award");
f.fill("award");
f.submit("award");
f.edit("award","triageAwardAmount","1250");
f.submit("award");
assert.equal(f.requests[0].body.contract_amount,1200);
assert.equal(f.requests[1].body.contract_amount,1250);
f.switchTo("tender");
f.fill("tender");
f.submit("tender");
f.submit("tender");
assert.deepEqual(f.requests.map(r=>r.kind),["award","award","tender"]);
assert.equal(f.requests[2].body.notice_window_days,5);
await f.reply(2,"current tender draft");
const newest=f.showing();
await f.reply(1,"older changed award draft");
f.requests[0].reject(new Error("Synthetic stale loss"));
await turn();
assert.deepEqual(f.paints,[{state:"displayed",kind:"tender",value:"current tender draft"}]);
assert.equal(f.showing(),newest);
assert.equal(f.feedback(),"Scoring complete for the submitted draft.");
""")

    def test_portal_interval_is_derived_at_submit_and_never_posts_on_edit(self):
        self.invoke(r"""
const pub="triageTenderPubDate", close="triageTenderCloseDate";
for(const [start,end,days] of [
  ["2026-02-01","2026-02-08",7], ["2026-02-28","2026-03-01",1],
  ["2025-03-01","2026-03-01",365], ["2026-02-01","2026-02-01",null],
  ["2026-02-02","2026-02-01",null], ["2025-03-01","2026-03-02",null],
  ["2026-02-01","",null],
]){
  const f=await setup();
  f.fill("tender");
  f.edit("tender",pub,start);
  f.edit("tender",close,end);
  assert.equal(f.requests.length,0);
  const preview=f.id("triageTenderInterval");
  if(days!==null) assert.equal(preview.textContent,days+" calendar day"+(days===1?"":"s"));
  // A display string, even if stale, is not a payload input.
  preview.textContent="99 calendar days";
  f.submit("tender");
  if(days===null){
    assert.equal(f.requests.length,0);
    assert.equal(f.showing().state,"Check your inputs");
    assert.ok(f.feedback().length>0);
    continue;
  }
  assert.deepEqual(f.requests.map(r=>r.body),[{
    notice_title:"Synthetic Tender draft", classification:"Goods", procurement_mode:"Public Bidding",
    approved_budget_php:1600, published_date:start, closing_date:end, notice_window_days:days, fictional:false,
  }]);
}
""")

    def test_interval_updates_do_not_revive_stale_scores_after_edit_or_reset(self):
        self.invoke(r"""
const f=await setup();
const close="triageTenderCloseDate", output=f.id("triageTenderInterval");
f.fill("tender");
f.edit("tender",close,"2026-02-08");
f.submit("tender");
f.edit("tender",close,"2026-02-08","change");  // Unchanged date on native commit.
f.submit("tender");
assert.equal(f.requests.length,1,"Unchanged blur must not release pending slot");
f.edit("tender",close,"2026-02-09","change");  // A genuinely changed committed date.
assert.equal(output.textContent,"8 calendar days");
assert.equal(f.requests.length,1);
await f.reply(0,"old dates");
assert.equal(f.paints.length,0);
f.submit("tender");
assert.equal(f.requests[1].body.notice_window_days,8);
f.reset("tender");
assert.equal(f.id(close).value,"");
assert.doesNotMatch(output.textContent,/8 calendar days/);
await f.reply(1,"before reset");
assert.equal(f.paints.length,0);
assert.equal(f.requests.length,2);
""")

    def test_fictional_preset_derives_interval_from_dates_not_a_cached_day_count(self):
        self.invoke(r"""
const preset={title:"Fictional interval",note:"Synthetic fixture only",kind:"tender",values:{
  notice_title:"Fictional interval",procurement_mode:"Public Bidding",classification:"Goods",approved_budget_php:1500,
  published_date:"2026-02-25",closing_date:"2026-03-04",notice_window_days:99,
}};
for(const mode of ["local","demo"]){
  const f=await setup({mode,presets:[preset]});
  f.id("triagePresets").children[0].onclick();
  assert.equal(f.id("triageTenderInterval").textContent,"7 calendar days");
  if(mode==="demo"){assert.equal(f.requests.length,0);continue;}
  assert.equal(f.requests.length,1);
  assert.equal(f.requests[0].body.notice_window_days,7);
  assert.equal(f.requests[0].body.fictional,true);
}
""")

    def test_demo_never_posts_either_valid_draft(self):
        self.invoke(r"""
const f=await setup({mode:"demo",serverReviewMode:true});
for(const kind of ["award","tender"]){
  f.switchTo(kind);
  f.fill(kind);
  f.submit(kind);
  f.submit(kind);
  assert.equal(f.requests.length,0);
  assert.equal(f.showing().state,"Scoring unavailable");
}
""")

    def test_draft_tab_open_stays_cold_and_uses_the_existing_health_event(self):
        self.invoke(r"""
const f=await setup({openDraft:false});
assert.equal(f.id("triage").hidden,true);
assert.deepEqual(f.traffic,[]);
f.open();
await turn();
assert.equal(f.id("triage").hidden,false);
assert.equal(f.badge(),"Live scoring status unknown");
assert.deepEqual(f.traffic,[]);

f.health({snapshot_id:SNAPSHOT,live_xai_available:true,live_xai_warmed:false});
assert.equal(f.badge(),"Live scoring available","An unloaded engine can be available without already being ready");
f.leave();
f.open();
await turn();
assert.equal(f.badge(),"Live scoring available");
assert.deepEqual(f.traffic,[],"Reopening Draft is not another availability request");

f.id("infrastructure").hidden=false;
f.health({snapshot_id:SNAPSHOT,live_xai_available:true,live_xai_warmed:true});
assert.equal(f.badge(),"Local scoring engine ready");
assert.equal(f.dpwhRefreshes(),1,"Existing DPWH health refresh remains connected");
assert.deepEqual(f.traffic,[]);
""")

    def test_initial_badge_uses_cached_health_only_for_compatible_local_snapshot(self):
        self.invoke(r"""
const ready={snapshot_id:SNAPSHOT,live_xai_available:true,live_xai_warmed:true};
const cases=[
  [{serverHealth:ready},"Local scoring engine ready"],
  [{serverHealth:{...ready,live_xai_warmed:false}},"Live scoring available"],
  [{serverHealth:{...ready,live_xai_available:false,release:{verification:"mismatch"}}},"Live scoring unavailable"],
  [{serverHealth:{...ready,snapshot_id:OTHER}},"Live scoring status unknown"],
  [{serverHealth:{...ready,live_xai_available:"true"}},"Live scoring status unknown"],
  [{mode:"demo",serverHealth:ready},"Live scoring unavailable"],
  [{serverReviewMode:false,serverHealth:ready},"Live scoring unavailable"],
];
for(const [options,label] of cases){
  const f=await setup(options);
  assert.equal(f.badge(),label);
  assert.deepEqual(f.traffic,[]);
}
const deferredOpen=await setup({openDraft:false});
deferredOpen.health({...ready,live_xai_warmed:false});
deferredOpen.open();
await turn();
assert.equal(deferredOpen.badge(),"Live scoring available");
assert.deepEqual(deferredOpen.traffic,[]);
""")

    def test_successful_explicit_score_is_not_replaced_by_delayed_cold_health(self):
        self.invoke(r"""
const f=await setup();
assert.equal(f.badge(),"Live scoring status unknown");
f.switchTo("tender");
f.fill("tender");
f.submit("tender");
assert.deepEqual(f.traffic,["/api/xai/score-tender"]);
assert.equal(f.showing().state,"Scoring draft");
await f.reply(0,"explicit fixture score");
assert.equal(f.showing().value,"explicit fixture score");
assert.equal(f.badge(),"Local scoring engine ready");

const cold={snapshot_id:SNAPSHOT,live_xai_available:true,live_xai_warmed:false};
f.health(cold);
assert.equal(f.badge(),"Local scoring engine ready");
f.health({...cold,snapshot_id:OTHER,live_xai_warmed:true});
assert.equal(f.badge(),"Live scoring status unknown","A foreign snapshot cannot claim readiness for this Draft");
f.health({...cold,snapshot_id:OTHER,live_xai_available:false});
assert.equal(f.badge(),"Live scoring status unknown","Repeated foreign metadata cannot revive old readiness");
assert.equal(f.showing().value,"explicit fixture score","Badge updates do not change an earlier result");
assert.deepEqual(f.traffic,["/api/xai/score-tender"]);

f.submit("tender");
await f.reply(1,"fixture score while health metadata is foreign");
assert.equal(f.showing().value,"fixture score while health metadata is foreign","Metadata does not gate scoring acceptance");
assert.equal(f.badge(),"Live scoring status unknown");
f.health(cold);
assert.equal(f.badge(),"Live scoring available","Matching cold health must not resurrect the old score latch");

f.submit("tender");
await f.reply(2,"fresh exact fixture score");
assert.equal(f.badge(),"Local scoring engine ready");
f.health({...cold,live_xai_available:false});
assert.equal(f.badge(),"Live scoring unavailable","A compatible explicit unavailable report resets readiness");
f.health(cold);
assert.equal(f.badge(),"Live scoring available");
assert.equal(f.showing().value,"fresh exact fixture score");
assert.deepEqual(f.traffic,Array(3).fill("/api/xai/score-tender"));
""")
