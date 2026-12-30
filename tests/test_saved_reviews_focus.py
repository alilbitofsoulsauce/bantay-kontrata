"""Synthetic focus regressions for the actual Saved Reviews repaint."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "review_workflow.js"
DASHBOARD = ROOT / "dashboard_template.html"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
FIXTURE = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const workflow = fs.readFileSync(process.argv[1],"utf8");
const dashboard = fs.readFileSync(process.argv[2],"utf8");
function section(start,end,fromSource=workflow){
  const from=fromSource.indexOf(start),to=fromSource.indexOf(end,from+start.length);
  assert(from>=0 && to>from,start);
  return fromSource.slice(from,to);
}
const source=[
  section("function sortedReviews(","function appendArchivedReview("),
  section("function updateReviewViews(","function refreshReviews("),
  section("function saveStoredReviewToken(","function isDpwhReviewEnabled("),
  section("function loadReviews(","function persistReviews("),
  section("function selectTab(","tabs.forEach((tab",dashboard),
  "const originalSort=sortedReviews, originalMetrics=renderSavedProgressMetrics, originalLoad=loadReviews;",
  "sortedReviews=(...args)=>{work.sorts++; return originalSort(...args);};",
  "renderSavedProgressMetrics=(...args)=>{work.metrics++; return originalMetrics(...args);};",
  "loadReviews=(...args)=>{work.loads++; return originalLoad(...args);};",
].join("\n");
const A="tender:99001201", B="award:synthetic-01";
const SAME_TITLE="Synthetic duplicated title";
const dates=["2026-07-01T00:00:00Z","2026-07-02T00:00:00Z","2026-07-03T00:00:00Z"];

function fixture({startHidden=false,browser=false}={}){
  const controls=new Map(),calls=[],opened=[],focusCalls=[],updates=[],replies=[],queueEntries=[];
  const work={loads:0,sorts:0,metrics:0,rows:0,replaces:0};
  const document={activeElement:null}, window={
    scrollY:720,
    scrollTo({top}){this.scrollY=top;},
    removeEventListener(){},
    sessionStorage:{setItem(){},removeItem(){}},
  };
  function node(tag,textContent="",className=""){
    const attributes=new Map();
    if(tag==="tr") work.rows++;
    return {
      tagName:tag.toUpperCase(),textContent,className,children:[],dataset:{},hidden:false,disabled:false,value:"",
      get firstChild(){return this.children[0] ?? null;},
      getAttribute:key=>attributes.get(key) ?? null,
      setAttribute:(key,value)=>attributes.set(key,value),
      append(...children){this.children.push(...children);},
      contains(other){return Boolean(other && (this===other || this.children.some(c=>c.contains(other))));},
      replaceChildren(...children){
        if(tag==="tbody") work.replaces++;
        if(this!==document.activeElement && this.contains(document.activeElement)) document.activeElement=document.body;
        this.children=[...children];
        this.afterReplace?.();
      },
      focus(options){
        focusCalls.push({target:this,options});
        document.activeElement=this;
        if(!options?.preventScroll) window.scrollY=0;
      },
    };
  }
  document.body=node("body");
  document.documentElement=node("html");
  document.activeElement=document.body;
  const id=name=>controls.get(name)??controls.set(name,node(
    name==="savedStatus"?"select":name==="tenderSearch"||name==="reviewTokenInput"?"input":name==="savedCases"?"tbody":"section"
  )).get(name);
  const reviewLog=new Map([
    [A,{key:A,status:"needs_documents",reviewer:"Synthetic A",updated_at:dates[1]}],
    [B,{key:B,status:"needs_documents",reviewer:"Synthetic B",updated_at:dates[0]}],
  ]);
  const tender={title:SAME_TITLE,review:true}, award={title:SAME_TITLE,review:true};
  const awardTab=node("button","Awards"), savedTab=node("button","Saved reviews");
  awardTab.dataset.section="award";
  savedTab.dataset.section="saved";
  awardTab.setAttribute("aria-selected",String(startHidden));
  savedTab.setAttribute("aria-selected",String(!startHidden));
  id("award").hidden=!startHidden;
  id("saved").hidden=startHidden;
  let stored=[...reviewLog.values()];
  const scope={
    node,id,document,window,work,reviewLog,serverHealth:null,reviewConnection:"connected",
    tabs:[awardTab,savedTab],reviewStore:browser ? {getItem:()=>JSON.stringify({entries:stored})} : null,
    publicReviewDemo:false,serverReviewMode:!browser,
    reviewStorageKey:"synthetic-storage",reviewTokenStorageKey:"synthetic-token-storage",
    reviewAuthToken:"synthetic-token",reviewAuthGeneration:0,reviewRevision:1,
    reviewDrafts:new Map(),reviewSaveMessages:new Map(),warnAboutReviewDrafts(){},
    invalidateReviewHistory:()=>updates.push("invalidate history"),
    invalidatePriorCaseHistories:()=>updates.push("invalidate case history"),
    reviewStatuses:new Map([["needs_documents","Needs documents"],["reviewed","Reviewed"]]),
    reviewViews:{tender:{title:d=>d.title},award:{title:d=>d.title}},
    reviewRecords:new Map([[A,{kind:"tender",d:tender}],[B,{kind:"award",d:award}]]),
    data:{snapshot_id:"synthetic",tender:{records:[tender]},award:{records:[award]}},
    number:Intl.NumberFormat("en-PH"),reviewDate:{format:d=>d.toISOString()},
    addCell(row,label){
      const cell=node("td",label);
      row.append(cell);
      return cell;
    },
    reviewKey:kind=>kind==="tender"?A:B,
    parseReviews:payload=>new Map(payload.entries.map(entry=>[entry.key,entry])),
    reviewHeaders:()=>({}),
    paintQueueStatuses(kind){
      updates.push("paint "+kind);
      queueEntries.push([kind,...scope.reviewLog.keys()]);
    },
    refreshReviewStatusQueues:()=>updates.push("refresh queues"),
    syncServerReviewForms:()=>updates.push("sync forms"),
    openSavedReview:key=>opened.push(key),
    async fetch(url){
      calls.push(url);
      assert(replies.length,"Unexpected review request");
      const [status,payload]=replies.shift();
      return {ok:status===200,status,json:async()=>payload};
    },
  };
  const api=vm.runInNewContext(source+
    "\n({renderSavedReviews,updateReviewViews,selectTab,showReviewDatabaseUnavailable,requestServerReviews,saveStoredReviewToken});",scope);
  const table=id("savedCases");
  const keyOf=row=>row.children[0]?.children[1]?.textContent;
  const button=key=>table.children.find(row=>keyOf(row)===key)?.children[0].children[0];
  const order=()=>table.children.map(keyOf).filter(Boolean);
  const repaint=()=>api.updateReviewViews();
  const change=(key,fields)=>scope.reviewLog.set(key,{...scope.reviewLog.get(key),...fields});
  const nativeFocus=control=>{document.activeElement=control;};
  const showSaved=(focus=false)=>api.selectTab(savedTab,focus);
  const showAward=()=>api.selectTab(awardTab,true);
  api.renderSavedReviews();
  return {
    id,table,document,window,button,order,repaint,change,nativeFocus,focusCalls,calls,opened,
    api,work,updates,replies,queueEntries,showSaved,showAward,savedTab,
    current:()=>[...scope.reviewLog.values()],
    store:entries=>{stored=entries;},
  };
}
"""


@unittest.skipUnless(NODE, "Node is required for Saved Reviews focus regressions.")
class SavedReviewsFocusTests(unittest.TestCase):
    def invoke(self, assertions):
        result = subprocess.run(
            [NODE, "-e", FIXTURE + assertions, str(WORKFLOW), str(DASHBOARD)],
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_reordered_rows_restore_the_exact_case_not_its_position_or_title(self):
        self.invoke(r"""
const f=fixture();
assert.deepEqual(f.order(),[A,B]);
const original=f.button(A);
assert.equal(original.textContent,f.button(B).textContent);
f.nativeFocus(original);
f.change(B,{updated_at:dates[2]});
f.repaint();
assert.deepEqual(f.order(),[B,A]);
const replacement=f.button(A);
assert.notEqual(replacement,original);
assert.equal(f.document.activeElement,replacement);
assert.equal(f.focusCalls.length,1);
assert.equal(f.focusCalls[0].target,replacement);
assert.equal(f.focusCalls[0].options.preventScroll,true);
assert.equal(f.window.scrollY,720);
assert.deepEqual(f.calls,[]);
assert.deepEqual(f.opened,[]);
""")

    def test_focused_case_that_leaves_the_filter_falls_back_to_status_without_scrolling(self):
        self.invoke(r"""
const f=fixture();
const filter=f.id("savedStatus");
filter.value="needs_documents";
f.repaint();
f.nativeFocus(f.button(A));
f.change(A,{status:"reviewed"});
f.repaint();
assert.deepEqual(f.order(),[B]);
assert.equal(f.button(A),undefined);
assert.equal(f.document.activeElement,filter);
assert.equal(f.focusCalls.length,1);
assert.equal(f.focusCalls[0].options.preventScroll,true);
assert.equal(f.window.scrollY,720);
assert.equal(f.id("savedCount").textContent,"1 of 2 saved reviews");
assert.deepEqual(f.calls,[]);
assert.deepEqual(f.opened,[]);
""")

    def test_outside_inputs_and_hidden_saved_tab_are_never_refocused(self):
        self.invoke(r"""
const f=fixture();
for (const name of ["tenderSearch","reviewTokenInput","savedStatus"]){
  const field=f.id(name);
  f.nativeFocus(field);
  f.repaint();
  assert.equal(f.document.activeElement,field);
}
f.nativeFocus(f.button(A));
f.id("saved").hidden=true;
f.repaint();
assert.equal(f.document.activeElement,f.document.body);
assert.deepEqual(f.focusCalls,[]);
assert.equal(f.window.scrollY,720);
assert.deepEqual(f.calls,[]);
assert.deepEqual(f.opened,[]);
""")

    def test_a_native_focus_change_during_rebuild_is_not_stolen_by_status_fallback(self):
        self.invoke(r"""
const f=fixture();
const field=f.id("reviewTokenInput");
f.id("savedStatus").value="needs_documents";
f.nativeFocus(f.button(A));
f.table.afterReplace=()=>f.nativeFocus(field);
f.change(A,{status:"reviewed"});
f.repaint();
assert.deepEqual(f.order(),[B]);
assert.equal(f.document.activeElement,field);
assert.deepEqual(f.focusCalls,[]);
assert.equal(f.window.scrollY,720);
assert.deepEqual(f.calls,[]);
assert.deepEqual(f.opened,[]);
""")

    def test_hidden_refresh_only_clears_previous_rows_once_then_router_opens_latest_order(self):
        self.invoke(r"""
const f=fixture();
assert.deepEqual(f.order(),[A,B]);
f.showAward();
const prior={...f.work};
f.change(B,{updated_at:dates[2],reviewer:"Synthetic newest B"});
f.repaint();
assert.deepEqual(f.order(),[]);
assert.deepEqual(f.work,{...prior,loads:prior.loads+1,replaces:prior.replaces+1});
f.repaint();
assert.deepEqual(f.work,{...prior,loads:prior.loads+2,replaces:prior.replaces+1});
const refresh=["paint award","paint tender","paint dpwh","refresh queues","sync forms"];
assert.deepEqual(f.updates,[...refresh,...refresh]);
assert.equal(f.id("appConnection").dataset.state,"ready");
assert.match(f.id("reviewStorage").textContent,/app database/);
assert.equal(f.id("reviewBackup").disabled,false);
assert.deepEqual(f.calls,[]);

f.showSaved(true);
assert.equal(f.id("saved").hidden,false);
assert.deepEqual(f.order(),[B,A]);
assert.equal(f.table.children[0].children[2].textContent,"Synthetic newest B");
assert.equal(f.work.sorts,prior.sorts+1);
assert.equal(f.work.metrics,prior.metrics+1);
assert.equal(f.document.activeElement,f.savedTab);
f.button(A).onclick();
assert.deepEqual(f.opened,[A]);
assert.deepEqual(f.calls,[]);
""")

    def test_hidden_browser_update_keeps_fresh_loaded_entries_and_status_controls_without_rows(self):
        self.invoke(r"""
const f=fixture({startHidden:true,browser:true});
assert.deepEqual(f.work,{loads:1,sorts:0,metrics:0,rows:0,replaces:0});
assert.equal(f.id("appConnection").dataset.state,"browser");
assert.equal(f.id("reviewCsv").disabled,false);
const currentB=f.current().find(entry=>entry.key===B);
f.store([{...currentB,updated_at:dates[2],reviewer:"Synthetic other window"}]);
f.repaint();
assert.deepEqual(f.current().map(entry=>entry.key),[B]);
assert.deepEqual(f.work,{loads:2,sorts:0,metrics:0,rows:0,replaces:0});
assert.deepEqual(f.updates,["paint award","paint tender","paint dpwh","refresh queues"]);
assert.deepEqual(f.queueEntries,[["award",B],["tender",B],["dpwh",B]],"Queues receive the freshly loaded browser log");
assert.deepEqual(f.calls,[]);
f.showSaved(true);
assert.deepEqual(f.order(),[B]);
assert.equal(f.table.children[0].children[2].textContent,"Synthetic other window");
assert.equal(f.id("savedCount").textContent,"1 of 1 saved reviews");
assert.equal(f.document.activeElement,f.savedTab);
""")

    def test_hidden_review_lock_and_credential_change_remove_private_rows_and_scalar_counts(self):
        self.invoke(r"""
(async()=>{
  const f=fixture();
  const scalars=["savedCount","savedAwardProgress","savedAwardProgressSub","savedTenderProgress",
    "savedTenderProgressSub","savedFollowUpCount","savedTotalCount"];
  for(const name of scalars) assert.notEqual(f.id(name).textContent,"",name+" was rendered");
  const b=f.current().find(entry=>entry.key===B);
  f.showAward();
  const prior={...f.work};
  f.replies.push([401,{error:"Synthetic access locked"}]);
  await assert.rejects(f.api.requestServerReviews(),/Synthetic access locked/);
  assert.equal(f.id("appConnection").dataset.state,"locked");
  assert.match(f.id("reviewStorage").textContent,/Team reviews are private/);
  assert.deepEqual(f.current(),[]);
  assert.deepEqual(f.order(),[]);
  for(const name of scalars) assert.equal(f.id(name).textContent,"",name+" private state cleared");
  assert.equal(f.id("reviewCsv").disabled,true);
  assert.equal(f.id("reviewBackup").disabled,true);
  assert.deepEqual(f.work,{...prior,loads:prior.loads+1,replaces:prior.replaces+1});

  f.replies.push([200,{revision:2,entries:[{...b,reviewer:"Synthetic new credential entry"}]}]);
  await f.api.requestServerReviews();
  assert.equal(f.id("appConnection").dataset.state,"ready");
  assert.deepEqual(f.work,{...prior,loads:prior.loads+2,replaces:prior.replaces+1});
  assert.deepEqual(f.order(),[]);
  f.showSaved();
  assert.deepEqual(f.order(),[B]);
  assert.equal(f.table.children[0].children[2].textContent,"Synthetic new credential entry");
  f.showAward();
  const afterReopen={...f.work};
  f.api.saveStoredReviewToken("synthetic-replacement-token");
  assert.equal(f.id("appConnection").dataset.state,"connecting");
  for(const name of scalars) assert.equal(f.id(name).textContent,"",name+" cleared on token change");
  assert.deepEqual(f.current(),[]);
  assert.deepEqual(f.order(),[]);
  assert.deepEqual(f.work,{...afterReopen,loads:afterReopen.loads+1,replaces:afterReopen.replaces+1});
  assert.deepEqual(f.calls,["/api/reviews?snapshot_id=synthetic","/api/reviews?snapshot_id=synthetic"]);
  assert.deepEqual(f.opened,[]);
})().catch(error=>{console.error(error);process.exitCode=1;});
""")

    def test_hidden_storage_unavailability_still_updates_global_status_and_preserves_cached_log(self):
        self.invoke(r"""
const f=fixture();
f.showAward();
const prior={...f.work};
f.api.showReviewDatabaseUnavailable();
assert.equal(f.id("appConnection").dataset.state,"unavailable");
assert.match(f.id("reviewStorage").textContent,/unavailable.*Previously loaded reviews may be out of date/);
assert.deepEqual(f.current().map(entry=>entry.key),[A,B]);
assert.deepEqual(f.order(),[]);
assert.deepEqual(f.work,{...prior,loads:prior.loads+1,replaces:prior.replaces+1});
assert.deepEqual(f.updates,["invalidate case history","paint award","paint tender","paint dpwh","refresh queues","sync forms"]);
assert.deepEqual(f.calls,[]);
""")
