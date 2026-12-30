"""Synthetic case-history drawer lifecycle using the shipped browser functions."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / "review_workflow.js"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
DOM = r"""
const assert = require("node:assert/strict");
const SNAPSHOT = "a".repeat(64), OLDER = "b".repeat(64);
const KEY = "tender:99002001", OTHER = "tender:99002002";
const data = {snapshot_id: SNAPSHOT};
let reviewAuthGeneration = 0, reviewAuthToken = "", reviewRevision = 3;
let reviewConnection = "connected", reviewLog = new Map();
const serverReviewMode = true, publicReviewDemo = false;
const reviewDrafts = new Map(), reviewSaveMessages = new Map();
const reviewStatuses = new Map([["needs_documents","Needs documents"]]);
const warnAboutReviewDrafts = () => {};
const updateReviewViews = () => {};
const invalidateReviewHistory = () => {};
const id = () => null;
const parseReviews = (payload) => {
  assert.deepEqual(payload.entries, []);
  return new Map();
};
const evidenceLink = () => "";
const reviewHeaders = () => ({});
const window = {removeEventListener() {},sessionStorage:{removeItem(){},setItem(){}}};
const reviewTokenStorageKey = "synthetic-memory-key";

function node(tag,textContent="",className="") {
  return {
    tag,textContent,className,open:false,hidden:false,children:[],events:new Map(),parentNode:null,
    get parentElement(){return this.parentNode;},
    get isConnected(){return this === root || Boolean(this.parentNode?.isConnected);},
    get dataset(){return this._dataset ??= {};},
    setAttribute(name,value){this[name]=value;},
    removeAttribute(name){delete this[name];},
    append(...nodes){
      for(const item of nodes){
        if(typeof item === "object") item.parentNode=this;
        this.children.push(item);
      }
    },
    replaceChildren(...nodes){
      for(const item of this.children) if(typeof item === "object") item.parentNode=null;
      this.children=[];
      this.append(...nodes);
    },
    contains(other){return this === other || this.querySelectorAll("*").includes(other);},
    matches(selector){
      if(selector.startsWith(".")) return this.className.split(" ").includes(selector.slice(1));
      if(selector.includes(".")){const [name,cls]=selector.split(".");return this.tag===name && this.matches("."+cls);}
      return selector==="*" || this.tag===selector;
    },
    querySelectorAll(selector){
      return this.children.filter(x=>typeof x==="object")
        .flatMap(x=>[...(x.matches(selector)?[x]:[]), ...x.querySelectorAll(selector)]);
    },
    querySelector(selector){return this.querySelectorAll(selector)[0] ?? null;},
    closest(selector){return this.matches(selector) ? this : this.parentNode?.closest(selector) ?? null;},
    addEventListener(event,callback){const list=this.events.get(event) ?? [];list.push(callback);this.events.set(event,list);},
    dispatchEvent(event){
      for(const callback of this.events.get(event.type) ?? []) callback(event);
      return true;
    },
    toggle(open){this.open=open;this.dispatchEvent(new Event("toggle"));},
  };
}
const root=node("main");
const document={querySelectorAll:selector=>root.querySelectorAll(selector),body:root};
const text=value=>typeof value==="string"?value:[value.textContent,...value.children.map(text)].join(" ");
function mount(key=KEY){
  const panel=node("details","","review-entry");
  panel.open=true;
  root.append(panel);
  addPriorCaseHistory(panel,key);
  const archive=panel.querySelector("details");
  const detail=archive?.querySelector(".prior-case-history");
  assert(archive && detail);
  return {panel,archive,detail};
}
function deferred(){
  let resolve,reject;
  const promise=new Promise((good,bad)=>{resolve=good;reject=bad;});
  return {promise,resolve,reject};
}
const calls=[];
function fetch(url){
  const u=new URL(url,"http://synthetic.invalid");
  assert.equal(u.origin,"http://synthetic.invalid");
  const done=deferred();
  calls.push({path:u.pathname,key:u.searchParams.get("case_key"),snapshot:u.searchParams.get("snapshot_id"),done,claimed:false});
  return done.promise;
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const CASE="/api/reviews/case-history", CORE="/api/reviews";
function next(path=CASE,key=KEY){
  const actual=calls.find(x=>!x.claimed && x.path===path && x.key===key);
  assert(actual,"Missing isolated "+path+" request for "+key);
  actual.claimed=true;
  return actual.done;
}
function respond(done,payload,status=200){
  done.resolve({ok:status===200,status,json:()=>Promise.resolve(payload)});
}
function beginBody(done){
  const body=deferred();
  let read=false;
  done.resolve({ok:true,status:200,json(){read=true;return body.promise;}});
  return {body,isRead:()=>read};
}
function earlier(marker,key=KEY){
  return {case_key:key,edition_history:[{snapshot_id:OLDER,comparison:"needs_re_review",
    entry:{key,status:"needs_documents",reviewer:"Synthetic initials",evidence_ref:"Synthetic reference",notes:marker}}]};
}
async function core(status){
  const pending=requestServerReviews();
  assert.equal(calls[calls.length-1]?.snapshot,SNAPSHOT);
  respond(next(CORE,null),status===200?{revision:4,entries:[]}:{error:"Synthetic storage response"},status);
  if(status===200) await pending;
  else await assert.rejects(pending,{status});
}
"""


@unittest.skipUnless(NODE, "Node is required for prior-case history lifecycle tests.")
class PriorCaseHistoryLifecycleTests(unittest.TestCase):
    def invoke(self, assertions):
        source = WORKFLOW.read_text(encoding="utf-8")

        def snippet(start, end):
            begin = source.index(start)
            return source[begin:source.index(end, begin)]

        javascript = (
            DOM
            + snippet("function saveStoredReviewToken(", "function isDpwhReviewEnabled(")
            + snippet("function showReviewDatabaseUnavailable(", "function refreshReviews(")
            + snippet("function appendArchivedReview(", "function invalidateReviewHistory(")
            + "(async()=>{\n" + assertions + "\n})().catch(error=>{console.error(error);process.exitCode=1});\n"
        )
        result = subprocess.run([NODE], input=javascript, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_reopen_runs_only_latest_and_ignores_the_preclose_body(self):
        self.invoke(r"""
const {archive,detail}=mount();
archive.toggle(true);
const held=beginBody(next());
await tick();
assert(held.isRead());
archive.toggle(false);
archive.toggle(true);
archive.toggle(false);
archive.toggle(true);
assert.equal(calls.length,1,"One fetch/body per drawer may run at a time");
held.body.resolve(earlier("OBSOLETE-CLOSED-FIXTURE"));
await tick();
assert.doesNotMatch(text(detail),/OBSOLETE-CLOSED-FIXTURE/);
respond(next(),earlier("LATEST-REOPEN-FIXTURE"));
await tick();
assert.match(text(detail),/LATEST-REOPEN-FIXTURE/);
assert.equal(calls.length,2,"Only latest reopen drains");
archive.toggle(false);
assert.doesNotMatch(text(detail),/LATEST-REOPEN-FIXTURE/);
""")

    def test_parent_collapse_closes_archive_without_refetching_on_outer_reopen(self):
        self.invoke(r"""
const {panel,archive,detail}=mount();
archive.toggle(true);
const held=next();
panel.toggle(false);
assert.equal(archive.open,false);
panel.toggle(true);
assert.equal(calls.length,1,"Outer reopen is not an archive request");
respond(held,null,503);
await tick();
assert.doesNotMatch(text(detail),/unavailable|Checking/);
assert.equal(calls.length,1);
archive.toggle(true);
respond(next(),{case_key:KEY,edition_history:[]});
await tick();
assert.match(text(detail),/No earlier review for this exact ID/);
""")

    def test_storage_outage_clears_loaded_notes_and_revokes_held_body_across_reconnect(self):
        self.invoke(r"""
const loaded=mount(KEY), waiting=mount(OTHER);
loaded.archive.toggle(true);
respond(next(),earlier("PREVIOUSLY-LOADED-FIXTURE"));
await tick();
assert.match(text(loaded.detail),/PREVIOUSLY-LOADED-FIXTURE/);
waiting.archive.toggle(true);
const held=beginBody(next(CASE,OTHER));
await tick();
assert(held.isRead());
await core(503);
assert.equal(reviewConnection,"unavailable");
assert.doesNotMatch(text(loaded.detail),/PREVIOUSLY-LOADED-FIXTURE/);
await core(200);
assert.equal(reviewConnection,"connected");
held.body.resolve(earlier("LATE-ACROSS-OUTAGE-FIXTURE",OTHER));
await tick();
assert.doesNotMatch(text(waiting.detail),/LATE-ACROSS-OUTAGE-FIXTURE/);
assert.equal(calls.filter(c=>c.path===CASE).length,2,"Recovery must not silently reload archived notes");
waiting.archive.toggle(false);
waiting.archive.toggle(true);
respond(next(CASE,OTHER),earlier("MANUAL-RECOVERY-FIXTURE",OTHER));
await tick();
assert.match(text(waiting.detail),/MANUAL-RECOVERY-FIXTURE/);
""")

    def test_token_reset_and_core_401_invalidate_separate_inflight_requests(self):
        self.invoke(r"""
const {archive,detail}=mount();
archive.toggle(true);
const old=beginBody(next());
await tick();
assert(old.isRead());
saveStoredReviewToken("");
assert.equal(reviewAuthGeneration,1);
await core(200);
old.body.resolve(earlier("OLD-ACCESS-FIXTURE"));
await tick();
assert.doesNotMatch(text(detail),/OLD-ACCESS-FIXTURE/);
archive.toggle(false);
archive.toggle(true);
const held=beginBody(next());
await tick();
assert(held.isRead());
await core(401);
assert.equal(reviewAuthGeneration,1,"Existing core 401 does not change the token generation");
assert.equal(reviewConnection,"locked");
await core(200);
held.body.resolve(earlier("LATE-SAME-GENERATION-FIXTURE"));
await tick();
assert.doesNotMatch(text(detail),/LATE-SAME-GENERATION-FIXTURE/);
archive.toggle(false);
archive.toggle(true);
respond(next(),earlier("FRESH-ACCESS-FIXTURE"));
await tick();
assert.match(text(detail),/FRESH-ACCESS-FIXTURE/);
""")

    def test_record_replacement_and_wrong_echo_cannot_paint_another_drawer(self):
        self.invoke(r"""
const old=mount(KEY);
old.archive.toggle(true);
const held=beginBody(next());
await tick();
assert(held.isRead());
root.replaceChildren();
assert.equal(old.panel.isConnected,false);
const current=mount(OTHER);
current.archive.toggle(true);
respond(next(CASE,OTHER),earlier("OTHER-CASE-REPLY-FIXTURE",KEY));
await tick();
assert.doesNotMatch(text(current.detail),/OTHER-CASE-REPLY-FIXTURE|No earlier review/);
held.body.resolve(earlier("DETACHED-DRAWER-FIXTURE"));
await tick();
assert.doesNotMatch(text(old.detail),/DETACHED-DRAWER-FIXTURE/);
assert.doesNotMatch(text(current.detail),/DETACHED-DRAWER-FIXTURE/);
current.archive.toggle(false);
current.archive.toggle(true);
respond(next(CASE,OTHER),earlier("EXACT-CASE-REPLY-FIXTURE",OTHER));
await tick();
assert.match(text(current.detail),/EXACT-CASE-REPLY-FIXTURE/);
""")
