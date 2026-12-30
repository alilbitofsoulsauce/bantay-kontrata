"""Synthetic submit tests for the actual interactive review form and save boundary."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / "review_workflow.js"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")
FIXTURE = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const workflow = fs.readFileSync(process.argv[1],"utf8");
function block(start,end){
  const a=workflow.indexOf(start),b=workflow.indexOf(end,a+start.length);
  assert(a>=0 && b>a,start);
  return workflow.slice(a,b);
}
const production=block("const reviewStatuses =","function loadStoredReviewToken(")
  + "\n" + block("function evidenceLink(","function openSavedReview(");
const SNAPSHOT="a".repeat(64), KEY="tender:99008701";
const SCHEMA="bantay-kontrata-tagum-reviews-v1";
const OLD_TIME="2026-07-01T00:00:00.000Z", NEW_TIME="2026-07-02T00:00:00.000Z";
const saved={key:KEY,status:"reviewed",reviewer:"SF",evidence_url:"https://example.invalid/notice",
  evidence_ref:"Fixture reference",notes:"Synthetic saved note",updated_at:OLD_TIME};
const envelope=(revision,entries)=>({schema:SCHEMA,snapshot_id:SNAPSHOT,revision,entries});

const walk=n=>typeof n==="string"?[]:[n,...n.children.flatMap(walk)];
function arrange({server=true,original=saved,revision=original?7:0,
  connection="connected",confirmedRevision=revision}={}){
  const calls=[],responses=[],storageWrites=[],listeners=new Map();
  let freshTimestamps=0;
  class ClockDate extends Date {
    constructor(...args){
      super(...(args.length?args:[NEW_TIME]));
      if(!args.length) freshTimestamps++;
    }
  }
  const document={documentElement:{dataset:{reviewStore:server?"server":"local",reviewMode:"local"}},activeElement:null};
  const window={addEventListener(name,fn){listeners.set(name,fn);},removeEventListener(name){listeners.delete(name);}};
  function node(tag,textContent="",className=""){
    return {
      tag,textContent,className,children:[],dataset:{},attrs:{},listeners:new Map(),name:"",value:"",
      hidden:false,disabled:false,isConnected:true,
      get elements(){
        const all=walk(this).filter(el=>el!==this && ["input","textarea","select","button"].includes(el.tag));
        for(const item of all)if(item.name) all[item.name]=item;
        return all;
      },
      append(...children){this.children.push(...children);},
      setAttribute(name,value){this.attrs[name]=value;},
      removeAttribute(name){delete this.attrs[name];},
      addEventListener(name,fn){this.listeners.set(name,fn);},
      dispatchEvent(e){return this.listeners.get(e.type)?.(e);},
      querySelector(q){
        if(q===".review-entry form"){
          const panel=walk(this).find(n=>n.className==="review-entry");
          return panel?walk(panel).find(n=>n.tag==="form"):null;
        }
        return null;
      },
      querySelectorAll(){return [];},
      focus(){document.activeElement=this;},
    };
  }
  const container=node("div"), id=name=>name==="tenderInspector"?container:null;
  const record={bid_reference:"99008701"};
  const initial=envelope(revision,original?[original]:[]);
  let browserValue=JSON.stringify(initial);
  const store={
    getItem(){return browserValue;},
    setItem(key,value){storageWrites.push({key,value});browserValue=value;},
  };
  const fixture={
    node,id,window,document,Date:ClockDate,URL,Event,
    data:{snapshot_id:SNAPSHOT,tender:{records:[record]}},
    reviewViews:{tender:{key:"bid_reference",inspector:"tenderInspector"}},
    container,record,initial,store,connection,confirmedRevision,
    option(el,label,value){const choice=node("option",label);choice.value=value;el.append(choice);},
    addPriorCaseHistory(){},invalidatePriorCaseHistories(){},invalidateReviewHistory(){},
    renderSavedReviews(){},loadServerRevisionHistory(){throw new Error("No history drawer was opened");},
    fetch(url,options){
      assert.equal(new URL(url,"http://synthetic.invalid").pathname,"/api/reviews");
      const event={method:options.method||"GET",body:options.body?JSON.parse(options.body):null};
      calls.push(event);
      assert(responses.length,"Unexpected synthetic request "+event.method);
      const step=responses.shift();
      assert.equal(event.method,step.method);
      const payload=typeof step.payload==="function"?step.payload(event.body):step.payload;
      return Promise.resolve({ok:step.status===200,status:step.status,json:async()=>payload});
    },
  };
  const api=vm.runInNewContext(production+String.raw`
reviewRevision=confirmedRevision;
reviewLog=parseReviews(initial);
reviewConnection=connection;
if(!serverReviewMode) reviewStore=store;
drawCaseReview(container,"tender",record);
({refresh:()=>requestServerReviews(),record:()=>reviewLog.get(reviewKey("tender",record)),
  revision:()=>reviewRevision,
  connection:()=>reviewConnection,
  dirty:()=>reviewDrafts.has(reviewKey("tender",record)),
  draft:()=>reviewDrafts.get(reviewKey("tender",record)),
  replacementDraft:notes=>{const key=reviewKey("tender",record), original=reviewLog.get(key);
    setReviewDraft(key,{original,fields:{...reviewFields(original),notes}});
  }});
`,fixture);
  const form=walk(container).find(el=>el.tag==="form");
  const feedback=walk(form).find(el=>el.className.includes("review-feedback"));
  const panel=walk(container).find(el=>el.className==="review-entry");
  function edit(name,value){
    const field=form.elements[name];
    field.value=value;
    form.dispatchEvent({type:"input",target:field});
  }
  async function submit(){
    let prevented=false;
    await form.dispatchEvent({type:"submit",preventDefault(){prevented=true;}});
    assert.equal(prevented,true);
    assert.deepEqual(responses,[],"Every planned request must be consumed");
  }
  const badge=walk(panel).find(el=>el.className==="review-entry-state");
  return {calls,storageWrites,api,panel,feedback,edit,submit,form,badge,document,
    timestampReads:()=>freshTimestamps,listeners,
    detach(){form.isConnected=false;container.children=[];},
    plan:(method,payload,status=200)=>responses.push({method,payload,status})};
}
"""


@unittest.skipUnless(NODE, "Node is required for synthetic review-save form tests.")
class ReviewNoOpSaveTests(unittest.TestCase):
    def invoke(self, assertions):
        program = FIXTURE + "(async()=>{\n" + assertions + "\n})().catch(error=>{console.error(error);process.exitCode=1});"
        result = subprocess.run(
            [NODE, "-e", program, str(WORKFLOW)],
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_confirmed_empty_is_distinct_from_initial_loading_lock_and_outage(self):
        self.invoke(r"""
const f=arrange({original:null,connection:"connecting",confirmedRevision:null});
const badge=(state,text)=>{
  assert.equal(f.panel.dataset.reviewState,state);
  assert.equal(f.badge.dataset.state,state);
  assert.equal(f.badge.textContent,text);
};
badge("checking","Checking saved review…");
let release;
const held=new Promise(resolve=>{release=resolve;});
f.plan("GET",held);
const initial=f.api.refresh();
badge("checking","Checking saved review…");
release(envelope(0,[]));
await initial;
badge("not-started","Not started");
f.plan("GET",{},503);
await assert.rejects(f.api.refresh());
badge("unavailable","Saved review unavailable");
f.plan("GET",{},401);
await assert.rejects(f.api.refresh());
badge("locked","Reviews locked");
f.plan("GET",envelope(0,[]));
await f.api.refresh();
badge("not-started","Not started");
assert.deepEqual(f.calls.map(c=>c.method),Array(4).fill("GET"));
assert.deepEqual(f.storageWrites,[]);
const unconfirmed=arrange({original:null,connection:"connected",confirmedRevision:null});
assert.equal(unconfirmed.badge.dataset.state,"checking");
const local=arrange({original:null,server:false,confirmedRevision:null});
assert.equal(local.badge.textContent,"Not started");
""")

    def test_saved_row_repaints_on_outage_and_recovery_without_a_field_reset(self):
        self.invoke(r"""
const f=arrange();
const notes=f.form.elements.notes;
notes.focus();
const focused=()=>assert.equal(f.document.activeElement,notes);
assert.equal(f.badge.textContent,"Saved · Reviewed");
f.plan("GET",{},503);
await assert.rejects(f.api.refresh());
assert.equal(f.badge.textContent,"Last loaded · Reviewed");
assert.equal(f.badge.dataset.state,"last-loaded");
assert.equal(notes.value,saved.notes);
focused();
f.plan("GET",envelope(7,[saved]));
await f.api.refresh();
assert.equal(f.badge.textContent,"Saved · Reviewed");
assert.equal(f.badge.dataset.state,"saved");
focused();
f.plan("GET",{},401);
await assert.rejects(f.api.refresh());
assert.equal(f.badge.textContent,"Reviews locked");
assert.equal(notes.value,"");
assert.equal(f.api.record(),undefined);
focused();
assert.deepEqual(f.calls.map(c=>c.method),["GET","GET","GET"]);
""")

    def test_unsaved_draft_keeps_its_badge_fields_and_focus_across_outage_and_lock(self):
        self.invoke(r"""
const f=arrange({original:null});
f.edit("notes","Synthetic unsaved draft");
const notes=f.form.elements.notes;
notes.focus();
const check=()=>{
  assert.equal(f.badge.textContent,"Unsaved draft");
  assert.equal(f.badge.dataset.state,"draft");
  assert.equal(f.api.dirty(),true);
  assert.equal(notes.value,"Synthetic unsaved draft");
  assert.equal(f.document.activeElement,notes);
};
for(const status of [503,401]){
  f.plan("GET",{},status);
  await assert.rejects(f.api.refresh());
  check();
}
f.plan("GET",envelope(0,[]));
await f.api.refresh();
check();
assert.deepEqual(f.calls.map(c=>c.method),["GET","GET","GET"]);
assert.deepEqual(f.storageWrites,[]);
""")

    def test_existing_normalized_fields_are_read_once_and_not_written_or_restamped(self):
        self.invoke(r"""
const f=arrange();
f.edit("reviewer","  SF  ");
f.edit("evidence_url","  https://example.invalid/notice ");
f.edit("evidence_ref"," Fixture reference ");
f.edit("notes","  Synthetic saved note  ");
assert.equal(f.api.dirty(),true);
f.plan("GET",envelope(7,[saved]));
await f.submit();
assert.deepEqual(f.calls.map(x=>x.method),["GET"]);
assert.equal(f.timestampReads(),0);
assert.equal(f.api.revision(),7);
assert.equal(f.api.record().updated_at,OLD_TIME);
assert.equal(f.feedback.textContent,"No changes to save.");
assert.equal(f.feedback.dataset.state,"notice");
assert.equal(f.api.dirty(),false);
assert.equal(f.form.elements.notes.value,saved.notes);
assert.equal(f.panel.dataset.reviewState,"saved");
assert.deepEqual(f.storageWrites,[]);
""")

    def test_new_default_review_and_real_change_each_write_once(self):
        self.invoke(r"""
for (const first of [true,false]){
  const f=arrange(first?{original:null}:{});
  const rev=first?0:7;
  if(!first) f.edit("evidence_ref"," New synthetic document ID ");
  f.plan("GET",envelope(rev,first?[]:[saved]));
  f.plan("PUT",body=>{
    assert.equal(body.revision,rev);
    assert.equal(body.source,"edit");
    assert.equal(body.snapshot_id,SNAPSHOT);
    assert.equal(body.entries.length,1);
    const wrote=body.entries[0];
    assert.equal(wrote.key,KEY);
    assert.equal(wrote.status,first?"in_review":saved.status);
    assert.equal(wrote.evidence_ref,first?"":"New synthetic document ID");
    assert.equal(wrote.updated_at,NEW_TIME);
    return envelope(rev+1,[wrote]);
  });
  await f.submit();
  assert.deepEqual(f.calls.map(x=>x.method),["GET","PUT"]);
  assert.equal(f.timestampReads(),1);
  assert.equal(f.api.revision(),rev+1);
  assert.equal(f.feedback.textContent,"Review saved in the app database.");
}
""")

    def test_same_fields_with_newer_saved_timestamp_takes_stale_conflict_branch_first(self):
        self.invoke(r"""
const f=arrange();
f.plan("GET",envelope(8,[{...saved,updated_at:NEW_TIME}]));
await f.submit();
assert.deepEqual(f.calls.map(x=>x.method),["GET"]);
assert.equal(f.timestampReads(),0);
assert.equal(f.api.revision(),8);
assert.equal(f.api.record().updated_at,NEW_TIME);
assert.equal(f.feedback.textContent,"The saved review changed. The latest version is shown here.");
assert.notEqual(f.feedback.textContent,"No changes to save.");
""")

    def test_offline_existing_row_is_not_mistaken_for_no_change(self):
        self.invoke(r"""
const f=arrange();
f.plan("GET",{error:"Synthetic store unavailable."},503);
await f.submit();
assert.deepEqual(f.calls.map(x=>x.method),["GET"]);
assert.equal(f.timestampReads(),0);
assert.equal(f.api.connection(),"unavailable");
assert.equal(f.feedback.textContent,"Review could not be saved. Synthetic store unavailable.");
assert.equal(f.api.record().updated_at,OLD_TIME);
""")

    def test_discarded_lower_refresh_cannot_make_cached_same_fields_a_successful_no_op(self):
        self.invoke(r"""
const f=arrange();
f.plan("GET",envelope(6,[saved]));
f.plan("PUT",body=>{
  assert.equal(body.revision,7,"Do not regress the client's existing CAS revision");
  return {error:"Synthetic revision mismatch."};
},409);
f.plan("GET",envelope(6,[saved]));
await f.submit();
assert.deepEqual(f.calls.map(x=>x.method),["GET","PUT","GET"]);
assert.equal(f.api.revision(),7);
assert.equal(f.api.record().updated_at,OLD_TIME);
assert.equal(f.feedback.textContent,"Review could not be saved. Synthetic revision mismatch.");
""")

    def test_409_conflict_preserves_a_real_draft_and_existing_feedback(self):
        self.invoke(r"""
const f=arrange();
f.edit("notes","Synthetic unsent draft");
f.plan("GET",envelope(7,[saved]));
f.plan("PUT",{error:"Synthetic conflict."},409);
f.plan("GET",envelope(8,[{...saved,notes:"Synthetic different saved note",updated_at:NEW_TIME}]));
await f.submit();
assert.deepEqual(f.calls.map(x=>x.method),["GET","PUT","GET"]);
assert.equal(f.feedback.dataset.state,"error");
assert.match(f.feedback.textContent,/saved review changed.*Copy any draft text/);
assert.equal(f.form.elements.notes.value,"Synthetic unsent draft");
assert.equal(f.api.dirty(),true);
assert.equal(f.api.record().notes,"Synthetic different saved note");
""")

    def test_detached_no_op_does_not_clear_a_replacement_draft(self):
        self.invoke(r"""
const f=arrange();
let finishRefresh;
const held=new Promise(resolve=>{finishRefresh=resolve;});
f.plan("GET",held);
const pending=f.submit();
assert.equal(f.calls.length,1);
f.detach();
f.api.replacementDraft("Synthetic draft on replacement inspector");
finishRefresh(envelope(7,[saved]));
await pending;
assert.deepEqual(f.calls.map(x=>x.method),["GET"]);
assert.equal(f.timestampReads(),0);
assert.equal(f.api.draft().fields.notes,"Synthetic draft on replacement inspector");
assert.equal(f.listeners.has("beforeunload"),true);
""")

    def test_browser_storage_no_op_works_without_server_confirmation(self):
        self.invoke(r"""
const f=arrange({server:false});
f.edit("reviewer"," SF ");
await f.submit();
assert.deepEqual(f.calls,[]);
assert.deepEqual(f.storageWrites,[]);
assert.equal(f.timestampReads(),0);
assert.equal(f.api.record().updated_at,OLD_TIME);
assert.equal(f.feedback.textContent,"No changes to save.");
assert.equal(f.api.dirty(),false);
""")

    def test_browser_backup_padding_that_changes_on_save_is_a_real_edit(self):
        self.invoke(r"""
const f=arrange({server:false,original:{...saved,reviewer:" SF "}});
await f.submit();
assert.deepEqual(f.calls,[]);
assert.equal(f.storageWrites.length,1);
assert.equal(f.timestampReads(),1);
assert.equal(f.api.record().reviewer,"SF");
assert.equal(f.api.record().updated_at,NEW_TIME);
assert.equal(f.feedback.textContent,"Review saved in this browser.");
""")
