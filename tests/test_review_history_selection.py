"""Ordinary A/B edition selection with synthetic deferred fetches and local DOM doubles."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / "review_workflow.js"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
DOM = r"""
const assert = require("node:assert/strict");
const A = "a".repeat(64), B = "b".repeat(64), C = "c".repeat(64);
const KEY = "tender:99001001";
const data = {snapshot_id:A};
let serverReviewMode = true, publicReviewDemo = false;
let reviewAuthGeneration = 0, reviewAuthToken = "", reviewRevision = 1;
let reviewConnection = "connected", reviewLog = new Map();
const reviewDrafts = new Map(), reviewSaveMessages = new Map();
const warnAboutReviewDrafts = () => {};
const updateReviewViews = () => {};
const document = {querySelectorAll:()=>[]};
const window = {removeEventListener() {},sessionStorage:{removeItem(){},setItem(){}}};
const reviewTokenStorageKey = "synthetic-unused-memory-key";
const reviewHeaders = () => ({});
const reviewRecords = new Map([[KEY,{kind:"tender",d:{title:"Current fixture"}}]]);
const reviewViews = {tender:{title:d=>d.title}};
const reviewStatuses = new Map([["needs_documents","Needs documents"]]);
const openSavedReview = () => {};
const number = Intl.NumberFormat("en-PH");
const reviewDate = new Intl.DateTimeFormat("en-PH");
const evidenceLink = () => "";

function node(tag,textContent="",className="") {
  return {tag,textContent,className,id:"",open:false,hidden:false,value:"",children:[],events:new Map(),
    get options(){return this.children;},
    append(...nodes){this.children.push(...nodes);},
    prepend(...nodes){this.children.unshift(...nodes);},
    replaceChildren(...nodes){this.children=[...nodes];if(this.tag==="select")this.value="";},
    querySelector(){return null;},
    setAttribute(){},
    addEventListener(event, callback){this.events.set(event,callback);},
    event(event){return this.events.get(event)?.();},
  };
}
const panel=node("details"), status=node("p"), body=node("tbody"), refresh=node("button");
const walk=value=>[value,...value.children.flatMap(walk)];
const text=value=>walk(value).map(x=>x.textContent).join(" ");
const id = value => ({
  reviewHistoryPanel:panel,reviewHistoryBody:body,reviewHistoryStatus:status,reviewHistoryRefresh:refresh,
}[value] ?? walk(panel).find(x=>x.id===value) ?? null);
function addCell(row,value,cls=""){const cell=node("td",String(value),cls);row.append(cell);return cell;}
function option(select,title,value){
  const opt=node("option",title);opt.value=value;
  if (!select.children.length) select.value=value;
  select.append(opt);
}

function deferred(){
  let resolve,reject;
  const promise = new Promise((good,bad)=>{resolve=good;reject=bad;});
  return {promise,resolve,reject};
}
const calls=[];
function fetch(url){
  const target=new URL(url,"http://synthetic.invalid");
  assert.equal(target.origin,"http://synthetic.invalid");
  const completion=deferred();
  calls.push({path:target.pathname,edition:target.searchParams.get("snapshot_id"),completion,claimed:false});
  return completion.promise;
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function request(path,edition=null){
  const item=calls.find(x=>!x.claimed && x.path===path && x.edition===edition);
  assert(item,"Missing synthetic request for "+path+" "+edition);
  item.claimed=true;
  return item.completion;
}
const CATALOGUE="/api/reviews/editions", HISTORY="/api/reviews/history";
const respond = (request,payload,status=200) =>
  request.resolve({ok:status===200,status,json:()=>Promise.resolve(payload)});
function revision(edition,tag,rev){
  return {snapshot_id:edition,history:[{revision:rev,recorded_at:"2026-07-19T08:30:00.000Z",source:"edit",
    entries:[{key:KEY,status:"needs_documents",reviewer:"Synthetic " + tag,notes:"Synthetic note " + tag}]}]};
}
function mount(){
  panel.open=true;
  bindHistoryControls();
  const select=id("reviewHistoryEdition");
  assert(select);
  option(select,"Earlier edition B",B);
  return select;
}
function pick(select,edition){
  select.value=edition;
  return select.onchange();
}
async function finishCatalogue(editions=[B]){
  respond(request(CATALOGUE),{active:A,editions});
  await tick();
}
"""


@unittest.skipUnless(NODE, "Node is required for review-history selection tests.")
class ReviewHistorySelectionTests(unittest.TestCase):
    def invoke(self, assertions):
        source = WORKFLOW.read_text(encoding="utf-8")

        def snippet(start, end):
            begin = source.index(start)
            return source[begin:source.index(end, begin)]

        install = source.rindex('  const historyPanel = id("reviewHistoryPanel");')
        listeners = source[install:source.index("  renderSavedReviews();", install)]
        javascript = (
            DOM
            + snippet("let reviewHistoryLoading =", "const reviewDrafts =")
            + snippet("function saveStoredReviewToken(", "function isDpwhReviewEnabled(")
            + snippet("function showReviewDatabaseUnavailable(", "function refreshReviews(")
            + snippet("function appendArchivedReview(", "function invalidateReviewHistory(")
            + snippet("function invalidateReviewHistory(", "async function checkServerHealth(")
            + "function bindHistoryControls() {\n" + listeners + "\n}\n"
            + "(async()=>{\n" + assertions + "\n})().catch(error=>{console.error(error);process.exitCode=1});\n"
        )
        result = subprocess.run([NODE], input=javascript, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_a_to_b_ignores_delayed_a_json_and_automatically_loads_the_latest_edition(self):
        self.invoke(r"""
const select=mount();
pick(select,A);
await finishCatalogue();
const oldJson=deferred();
request(HISTORY,A).resolve({ok:true,status:200,json:()=>oldJson.promise});
await tick();
pick(select,B);
assert.equal(calls.length,2,"No second operation while A body is in flight");
assert.equal(body.children.length,0);
oldJson.resolve(revision(A,"old A",11));
await tick();
assert.equal(select.value,B);
assert.doesNotMatch(text(body),/old A/);
await finishCatalogue();
respond(request(HISTORY,B),revision(B,"latest B",21));
await tick();
assert.equal(select.value,B);
assert.match(text(body),/Synthetic note latest B/);
assert.doesNotMatch(text(body),/old A/);
assert.equal(walk(body).filter(n=>n.tag==="button").length,0,"An archive is not an editable current case");
assert.match(status.textContent,/Showing latest 1 database revisions/);
""")

    def test_a_to_b_to_a_suppresses_old_same_id_error_and_drops_intermediate_intent(self):
        self.invoke(r"""
const select=mount();
pick(select,A);
await finishCatalogue();
const oldest=request(HISTORY,A);
pick(select,B);
pick(select,A);
assert.equal(calls.length,2);
respond(oldest,{},404);
await tick();
assert.equal(select.value,A);
assert.doesNotMatch(status.textContent,/not enabled|Could not load/);
await finishCatalogue();
respond(request(HISTORY,A),revision(A,"fresh A",42));
await tick();
assert.deepEqual(calls.filter(c=>c.path===HISTORY).map(c=>c.edition),[A,A]);
assert.match(text(body),/#42/);
assert.doesNotMatch(text(body),/Synthetic note fresh A/,"Current row does not expand archive notes");
assert.equal(walk(body).filter(n=>n.tag==="button").length,1);
assert.match(status.textContent,/Showing latest 1 database revisions/);
""")

    def test_delayed_obsolete_catalogue_does_not_rebuild_selector_or_launch_old_history(self):
        self.invoke(r"""
const select=mount();
pick(select,A);
const outOfDate=deferred();
request(CATALOGUE).resolve({ok:true,status:200,json:()=>outOfDate.promise});
await tick();
pick(select,B);
outOfDate.resolve({active:A,editions:[C]});
await tick();
assert.equal(select.value,B);
assert.deepEqual(select.options.map(o=>o.value),[A,B]);
assert.equal(calls.filter(c=>c.path===HISTORY).length,0);
await finishCatalogue();
respond(request(HISTORY,B),revision(B,"catalogue B",23));
await tick();
assert.equal(select.value,B);
assert.match(text(body),/Synthetic note catalogue B/);
assert(!select.options.some(o=>o.value===C));
""")

    def test_reset_and_close_reopen_cannot_paint_old_history_or_leave_loading_stuck(self):
        self.invoke(r"""
const select=mount();
pick(select,A);
await finishCatalogue();
const first=request(HISTORY,A);
const oldGeneration=reviewAuthGeneration;
saveStoredReviewToken("");
assert.equal(reviewAuthGeneration,oldGeneration+1);
assert.equal(body.children.length,0);
pick(select,B);
respond(first,revision(A,"old generation",5));
await tick();
assert.doesNotMatch(text(body),/old generation|#5/);
await finishCatalogue();
const closing=request(HISTORY,B);
panel.open=false;
panel.event("toggle");
respond(closing,revision(B,"closed page",19));
await tick();
assert.doesNotMatch(text(body),/closed page|#19/);
assert.equal(select.value,B);
panel.open=true;
panel.event("toggle");
await finishCatalogue();
respond(request(HISTORY,B),revision(B,"reopened B",33));
await tick();
assert.match(text(body),/Synthetic note reopened B/);
assert.doesNotMatch(status.textContent,/Loading|Could not/);
""")

    def test_current_review_access_401_invalidates_older_inflight_history_without_a_token_change(self):
        self.invoke(r"""
const select=mount();
pick(select,A);
await finishCatalogue();
const beforeLock=request(HISTORY,A);
const generation=reviewAuthGeneration;
const result=requestServerReviews().catch(error=>error.status);
respond(request("/api/reviews",A),{error:"Synthetic local access locked"},401);
assert.equal(await result,401);
assert.equal(reviewAuthGeneration,generation);
assert.equal(reviewConnection,"locked");
assert.equal(reviewRevision,null);
assert.equal(body.children.length,0);
respond(beforeLock,revision(A,"must not refill after the lock",61));
await tick();
assert.doesNotMatch(text(body),/#61|must not refill/);
assert.equal(body.children.length,0);
assert.equal(calls.filter(c=>c.path===HISTORY).length,1);
""")

    def test_default_and_missing_selector_keep_current_edition_and_validate_returned_identity(self):
        self.invoke(r"""
const select=mount();
assert.equal(select.value,A);
pick(select,"");
await finishCatalogue();
respond(request(HISTORY,A),{snapshot_id:B,history:revision(B,"wrong edition",65).history});
await tick();
assert.doesNotMatch(text(body),/#65|wrong edition/);

option(select,"Former entry",C);
pick(select,C);
await finishCatalogue();
assert.equal(select.value,A);
respond(request(HISTORY,A),{snapshot_id:A,history:[]});
await tick();
assert.match(text(body),/No review revisions recorded yet for this snapshot/);
assert.equal(status.textContent,"0 recorded revisions");

panel.replaceChildren();
const prior=calls.length;
loadServerRevisionHistory();
respond(request(HISTORY,A),revision(A,"without selector",73));
await tick();
assert.equal(calls.length,prior+1);
assert.match(text(body),/#73/);
""")


if __name__ == "__main__":
    unittest.main()
