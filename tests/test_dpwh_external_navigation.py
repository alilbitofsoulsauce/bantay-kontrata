"""Synthetic DPWH pagination and navigation checks through actual handlers."""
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
const html = fs.readFileSync(process.argv[1],"utf8");
function block(start,end,source=html){
  const from=source.indexOf(start), to=source.indexOf(end,from+start.length);
  assert(from>=0 && to>from,start);
  return source.slice(from,to);
}
const script=[
  block("function exactDpwhProjectLink(","function evidenceTime("),
  block("function jumpToRecord(","const COMPARATOR_GROUPS"),
  block("function selectTab(","function drawTimeline("),
  block("function refreshReviewStatusQueues(","let lastTenderInspectorDraw"),
  block("function drawCaseHeading(","function drawCaseActions("),
  block("function pageText(","const reviewViews ="),
  block('["dpwhSearch", "dpwhBarangay", "dpwhSort",','id("awardValidation").onclick'),
  block("function renderSurfacePointDetail(","function renderGlobalImportance("),
  block("function resetDpwhFilters(","const CHOROPLETH_PALETTES ="),
  block("function pointInRing(","new ResizeObserver("),
].join("\n");
const make=(id,cost)=>Object.freeze({
  dpwh_contract_id:id,title:"Project "+id,barangay:"Synthetic "+id,
  contract_cost_php:cost,abc_php:cost+20,variance_days:0,infra_year:2026,
  anomaly_score:.62,extended_score:.65,review:false,extended_review:false,
});
const target=make("SYNTH01",20), first=make("SYNTH02",90), second=make("SYNTH03",60);
const walk=value=>typeof value==="string"?[]:[value,...value.children.flatMap(walk)];
function arrange({hasScores=true,projects=[target,first,second],pageSize=2,withForms=false}={}){
  const controls=new Map(),focuses=[],scrolls=[],activity=[],queueRenders=[],filters=[],draws=[];
  const document={activeElement:null};
  function node(tag,textContent="",className=""){
    return {tag,textContent,className,children:[],attributes:{},dataset:{},events:new Map(),
      value:"",hidden:false,checked:false,disabled:false,
      append(...items){this.children.push(...items);},
      replaceChildren(...items){
        if(walk(this).slice(1).includes(document.activeElement)) document.activeElement=null;
        this.children=[...items];
      },
      setAttribute(name,value){this.attributes[name]=value;},
      getAttribute(name){return this.attributes[name] ?? null;},
      removeAttribute(name){delete this.attributes[name];},
      get elements(){
        const fields=walk(this).filter(el=>["textarea","input","select","button"].includes(el.tag));
        for(const field of fields) if(field.name) fields[field.name]=field;
        return fields;
      },
      addEventListener(name,callback){this.events.set(name,callback);},
      querySelector(selector){
        if(selector.startsWith(".")) return walk(this).slice(1).find(el=>el.className.split(" ").includes(selector.slice(1))) ?? null;
        if(selector.startsWith("option[")) return this.option ??= node("option");
        return null;
      },
      focus(options){
        if(this.disabled) return;
        document.activeElement=this; focuses.push({target:this,options});
        activity.push(["focus",this.className]);
      },
      scrollIntoView(options){
        scrolls.push({target:this,options});activity.push(["scroll",this.className]);
      },
      getBoundingClientRect(){return {left:0,top:0,width:440,height:230};},
    };
  }
  const id=name=>controls.get(name)??controls.set(name,node(name)).get(name);
  const tabs=[["xailab","xailab-tab"],["infrastructure","infrastructure-tab"],["awards","awards-tab"],["tenders","tenders-tab"]]
    .map(([section,key])=>{
      const tab=id(key); tab.dataset.section=section;
      tab.setAttribute("aria-selected",String(section==="xailab"));
      id(section).hidden=section!=="xailab";
      return tab;
    });
  const data={projects}, savedStatuses=new Map();
  const projectState={page:0,selected:first.dpwh_contract_id,projectPoints:[]};
  const recordMaps={dpwh:new Map(data.projects.map(d=>[d.dpwh_contract_id,d]))};
  const otherViews={
    award:{key:"record_id", rows:[{record_id:"OTHER-A1"},{record_id:"OTHER-A2"},{record_id:"OTHER-A3"}]},
    tender:{key:"bid_reference", rows:[{bid_reference:"99008101"},{bid_reference:"99008102"},{bid_reference:"99008103"}]},
  };
  const reviewViews={dpwh:{title:d=>d.title,secondary:d=>d.dpwh_contract_id,state:projectState,
    key:"dpwh_contract_id",filter:()=>api.projectFilter()}};
  for(const [kind,view] of Object.entries(otherViews)){
    recordMaps[kind]=new Map(view.rows.map(d=>[d[view.key],d]));
    reviewViews[kind]={filter:()=>view.rows,state:{page:0}};
  }
  const model={features:["Fixture X","Fixture Y"],
    cutoffs:{"Isolation Forest":.68,"Extended Isolation Forest":.67}};
  let substituteOnNextDraw=null;
  const scope={
    document,window:{scrollTo:({top})=>activity.push(["tab-scroll",top])},tabs,
    node,id,data,projectState,recordMaps,reviewViews,projectPageSize:pageSize,reviewPageSize:2,
    dpwhHasScores:hasScores,dpwhAllScored:hasScores,dpwhModel:model,dpwhScoreAvailable:()=>hasScores,
    dpwhExplanationAvailable:()=>false,DPWH_SCORE_UNAVAILABLE:"No synthetic score",
    number:Intl.NumberFormat("en-PH"),money:Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP"}),
    signed:(n,d)=>n.toFixed(d),pct:(n,d)=>(100*n).toFixed(d)+"%",numOr:(v,d)=>v??d,
    clean:value=>String(value??"").trim().toLowerCase(),
    serverReviewMode:true, reviewConnection:"connected", reviewRevision:1, reviewAuthGeneration:0,
    isDpwhReviewEnabled:()=>true,
    matchesReviewStatus:(kind,d)=>!id("dpwhReviewStatus").value || savedStatuses.get(d.dpwh_contract_id)===id("dpwhReviewStatus").value,
    reviewKey:(kind,d)=>kind+":"+d.dpwh_contract_id,
    pageText:(page,size,total)=>[page,size,total].join("/"),paintQueueStatuses(){},
    addCell(row,text){const cell=node("td",text);row.append(cell);return cell;},
    reviewBadge:()=>node("span","Fixture badge"),
    factBlock:()=>node("dl"),drawCaseActions(){},drawCaseReview(){},
    externalLink:(label,href)=>({...node("a",label),href}),
    labState:{fx:0,fy:1},getRecordConsensus:()=>({label:"Synthetic display"}),
    recordFilter(filtered){filters.push(filtered);return filtered;},
    drawMap(filtered){
      draws.push(filtered);
      projectState.projectPoints=filtered.map((d,i)=>({d,x:25+i*40,y:30}));
      if(substituteOnNextDraw){
        projectState.selected=substituteOnNextDraw.dpwh_contract_id;
        const heading=id("dpwhInspector").querySelector(".case-heading");
        if(heading) heading.textContent=substituteOnNextDraw.title;
        substituteOnNextDraw=null;
      }
    },
    resetReviewFilters:kind=>queueRenders.push(["reset",kind]),
    renderReview:(...args)=>queueRenders.push(["render",...args]),
  };
  id("dpwhSort").value="cost";
  let reviewScript="";
  if(withForms){
    const workflow=fs.readFileSync(require("node:path").join(require("node:path").dirname(process.argv[1]),"review_workflow.js"),"utf8");
    // In-memory local review mode: no server, persistence or print dialog.
    Object.assign(scope,{publicReviewDemo:false,serverReviewMode:false,reviewDrafts:new Map(),
      reviewRecords:new Map(projects.map(d=>["dpwh:"+d.dpwh_contract_id,d])),reviewLimits:{},
      reviewStatuses:new Map([["in_review","In review"]]),loadReviews:()=>new Map(),
      option(select,label,value){const opt=node("option",label);opt.value=value;select.append(opt);},
      requestPrint:render=>render()});
    Object.assign(scope.window,{addEventListener(){},removeEventListener(){}});
    reviewScript=[
      block("function drawCaseActions(","function drawTenderEvidence("),
      block("function reviewNeedsEvidence(","function openSavedReview(",workflow),
      workflow.split("\n").find(line=>line.startsWith("const sameReview =")),
    ].join("\n");
  }
  const api=vm.runInNewContext(script+"\n"+reviewScript+String.raw`
const originalProjectFilter=projectFilter;
projectFilter=(...args)=>recordFilter(originalProjectFilter(...args));
({jumpToRecord,selectTab,renderProjects,projectFilter,refreshReviewStatusQueues,renderSurfacePointDetail,pageText});
`,scope);
  function externalButton(row){
    api.renderSurfacePointDetail("dpwh",{id:row.dpwh_contract_id,d:row,vx:1,vy:2},model);
    const button=walk(id("surfacePointDetail")).find(el=>el.tag==="button");
    assert.equal(button.textContent,"Jump to case review");
    document.activeElement=button;
    return button;
  }
  function queue(){return id("dpwhTable").children.flatMap(row=>walk(row).filter(el=>el.tag==="button"));}
  return {id,node,api,scope,savedStatuses,recordMaps,reviewViews,projectState,document,focuses,scrolls,activity,queueRenders,filters,draws,
    externalButton,queue, substituteOnDraw:row=>{substituteOnNextDraw=row;}};
}
"""


@unittest.skipUnless(NODE, "Node is required for DPWH external jump focus tests.")
class DpwhExternalNavigationTests(unittest.TestCase):
    def invoke(self, assertions):
        result = subprocess.run(
            [NODE, "-e", FIXTURE + assertions, str(HTML)],
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_cost_lead_filter_uses_saved_checks_and_is_independent_of_if(self):
        self.invoke(r"""
const code="dpwh_recorded_cost_above_abc";
const saved=(status="signal")=>({code,status});
const rec=(key,cost,fields={})=>({...make(key,cost),...fields});
const rows=[
  rec("A-LEAD",900,{abc_php:800,statutory_flags:[saved()]}),
  rec("B-IF-ONLY",800,{abc_php:700,review:true,statutory_flags:[{code:"unrelated",status:"signal"}]}),
  rec("C-BOTH",700,{abc_php:500,review:true,statutory_flags:[saved()]}),
  rec("D-NO-CHECKS",600,{cost_abc_ratio:3,abc_php:200}),
  rec("E-UNCONFIRMED",500,{abc_php:200,statutory_flags:[saved("not_assessable")]}),
  rec("F-NO-STATUS",400,{abc_php:200,statutory_flags:[{code}]}),
  rec("G-NEAR",300,{abc_php:300,statutory_flags:[{code:"tight_abc_margin",status:"signal"}]}),
];
const f=arrange({projects:rows,pageSize:10});
f.scope.data.dpwh={recorded_cost_check_available:true};
const lead=f.id("dpwhCostAboveAbc"), ifOnly=f.id("dpwhFlagsOnly"), search=f.id("dpwhSearch");
const ids=()=>f.queue().map(el=>el.textContent.slice("Project ".length));
const toggle=(el,on)=>{el.checked=on;el.events.get("change")();};
f.api.selectTab(f.id("infrastructure-tab"));
assert.equal(lead.checked,false); assert.equal(ifOnly.checked,false);
assert.deepEqual(ids(), rows.map(d=>d.dpwh_contract_id));
toggle(lead,true);
assert.deepEqual(ids(),["A-LEAD","C-BOTH"]);
assert.equal(f.projectState.selected,"A-LEAD");
assert.equal(f.queue()[0].getAttribute("aria-pressed"),"true");
toggle(ifOnly,true); assert.deepEqual(ids(),["C-BOTH"]);
assert.equal(f.projectState.selected,"C-BOTH");
search.value="A-LEAD"; search.events.get("input")();
assert.deepEqual(ids(),[]); assert.equal(f.projectState.selected,null);
toggle(ifOnly,false); assert.deepEqual(ids(),["A-LEAD"]);
search.value=""; search.events.get("input")();
toggle(lead,false); toggle(ifOnly,true);
assert.deepEqual(ids(),["B-IF-ONLY","C-BOTH"]);
""")

    def test_cost_lead_filter_resets_without_redirecting_an_exact_jump(self):
        self.invoke(r"""
const leadRow={...make("LEAD-1",90),abc_php:80,statutory_flags:[
  {code:"dpwh_recorded_cost_above_abc",status:"signal"}]};
const ordinary=make("ORDINARY-7",60);
const f=arrange({projects:[leadRow,ordinary],pageSize:1});
f.scope.data.dpwh={recorded_cost_check_available:true};
const lead=f.id("dpwhCostAboveAbc");
f.api.selectTab(f.id("infrastructure-tab"));
f.id("dpwhNext").onclick();
assert.equal(f.projectState.page,1);
lead.checked=true; lead.events.get("change")();
assert.equal(f.projectState.page,0);
assert.deepEqual(f.queue().map(el=>el.textContent),[leadRow.title]);
f.externalButton(ordinary).onclick();
assert.equal(lead.checked,false);
assert.equal(f.projectState.selected,ordinary.dpwh_contract_id);
assert.equal(f.projectState.page,1);
assert.equal(f.queue()[0].getAttribute("aria-pressed"),"true");
assert.equal(f.document.activeElement,f.id("dpwhInspector").querySelector(".case-heading"));
lead.checked=true; lead.events.get("change")();
f.id("dpwhReset").onclick();
assert.equal(lead.checked,false);
assert.equal(f.projectState.page,0);
assert.deepEqual(Array.from(f.api.projectFilter(),row=>row.dpwh_contract_id),
                 [leadRow.dpwh_contract_id,ordinary.dpwh_contract_id]);
""")

    def test_legacy_snapshot_marks_cost_lead_check_unavailable_not_zero(self):
        self.invoke(r"""
for(const metadata of [undefined,{},{recorded_cost_check_available:false},
                       {recorded_cost_check_available:"true"}]){
  const f=arrange(), lead=f.id("dpwhCostAboveAbc");
  f.scope.data.dpwh=metadata;
  f.api.selectTab(f.id("infrastructure-tab"));
  assert.equal(lead.disabled,true);
  assert.equal(f.id("dpwhCostCheckUnavailable").hidden,false);
  lead.checked=true; // Browser-restored or scripted checkbox state isn't assessment coverage.
  assert.deepEqual(Array.from(f.api.projectFilter(),d=>d.dpwh_contract_id),
                   [first.dpwh_contract_id,second.dpwh_contract_id,target.dpwh_contract_id]);
}
""")

    def test_paging_keeps_dirty_off_page_case_and_print_until_new_row_is_selected(self):
        self.invoke(r"""
const projects=Array.from({length:11},(_,i)=>{
  const key="P"+String(i+1).padStart(2,"0");
  return {...make(key,100-i),source_url:"https://transparency.dpwh.gov.ph/projects/"+key};
});
const f=arrange({projects,pageSize:10,withForms:true}), range=f.id("dpwhRange");
const inspector=f.id("dpwhInspector");
const form=()=>walk(inspector).find(el=>el.tag==="form");
const pressPrint=key=>{
  walk(inspector).find(el=>el.tag==="button" && el.textContent==="Print / Save case brief").onclick();
  const brief=walk(f.id("printDossier"));
  assert.deepEqual(brief.filter(el=>el.textContent.startsWith("Contract ID: ")).map(el=>el.textContent),["Contract ID: "+key]);
  assert.deepEqual(brief.filter(el=>el.tag==="a").map(el=>el.href),["https://transparency.dpwh.gov.ph/projects/"+key]);
  assert(!brief.some(el=>el.textContent.includes("unsaved sentinel")));
};
f.projectState.selected="P01";
f.api.selectTab(f.id("infrastructure-tab"));
assert.equal(range.textContent,f.api.pageText(0,10,11,"projects"));
const note=form().elements.notes; note.value="unsaved sentinel for P01";
form().events.get("input")({target:note});
f.id("dpwhNext").onclick();
assert.equal(f.projectState.selected,"P01");
assert.deepEqual(f.queue().map(el=>[el.textContent,el.getAttribute("aria-pressed")]),[["Project P11","false"]]);
assert.equal(range.textContent,f.api.pageText(1,10,11,"projects")+". The open case is P01, on another page.");
assert.equal(inspector.querySelector(".case-heading").textContent,"Project P01");
assert.equal(form().elements.notes.value,"unsaved sentinel for P01");
pressPrint("P01");
f.id("dpwhPrev").onclick();
assert.equal(range.textContent,f.api.pageText(0,10,11,"projects"));
assert.equal(f.queue()[0].getAttribute("aria-pressed"),"true");
f.id("dpwhNext").onclick();
f.queue()[0].onclick();
assert.equal(range.textContent,f.api.pageText(1,10,11,"projects"));
assert.equal(f.projectState.selected,"P11");
assert.equal(f.queue()[0].getAttribute("aria-pressed"),"true");
assert.equal(form().elements.notes.value,"");
pressPrint("P11");
f.api.jumpToRecord("dpwh","P01");
assert.equal(range.textContent,f.api.pageText(0,10,11,"projects"));
assert.equal(form().elements.notes.value,"unsaved sentinel for P01");
assert.equal(f.document.activeElement,inspector.querySelector(".case-heading"));
""")

    def test_pager_boundary_moves_owned_focus_without_stealing_it(self):
        self.invoke(r"""
const f=arrange({pageSize:1});
f.api.selectTab(f.id("infrastructure-tab"));
const prev=f.id("dpwhPrev"), next=f.id("dpwhNext"), search=f.id("dpwhSearch");
assert.equal(prev.disabled,true);
assert.equal(next.disabled,false);
next.focus();
let focusCount=f.focuses.length;
next.onclick();
assert.equal(f.projectState.page,1);
assert.equal(next.disabled,false);
assert.equal(f.document.activeElement,next);
assert.equal(f.focuses.length,focusCount,"An interior page does not move focus");
next.onclick();
assert.equal(f.projectState.page,2);
assert.equal(next.disabled,true);
assert.equal(prev.disabled,false);
assert.equal(f.document.activeElement,prev);
assert.equal(f.focuses.length,++focusCount);
assert.equal(f.focuses.at(-1).options.preventScroll,true);
prev.onclick();
assert.equal(f.projectState.page,1);
assert.equal(f.document.activeElement,prev);
assert.equal(f.focuses.length,focusCount);
prev.onclick();
assert.equal(f.projectState.page,0);
assert.equal(prev.disabled,true);
assert.equal(f.document.activeElement,next);
assert.equal(f.focuses.length,++focusCount);
assert.equal(f.focuses.at(-1).options.preventScroll,true);

search.focus();
focusCount=f.focuses.length;
next.onclick();
next.onclick();
assert.equal(f.projectState.page,2);
assert.equal(next.disabled,true);
assert.equal(f.document.activeElement,search);
assert.equal(f.focuses.length,focusCount,"An unfocused pager must not steal unrelated focus");
""")

    def test_off_page_notice_clears_when_filter_removes_the_open_case_or_every_row(self):
        self.invoke(r"""
const f=arrange(), search=f.id("dpwhSearch"), range=f.id("dpwhRange");
f.api.selectTab(f.id("infrastructure-tab"));
f.id("dpwhNext").onclick();
assert.equal(f.projectState.selected,first.dpwh_contract_id);
assert(range.textContent.includes(first.dpwh_contract_id));
search.value=target.dpwh_contract_id; search.events.get("input")();
assert.equal(range.textContent,f.api.pageText(0,2,1,"projects"));
assert.equal(f.projectState.page,0);
assert.equal(f.projectState.selected,target.dpwh_contract_id);
assert.equal(f.queue()[0].getAttribute("aria-pressed"),"true");
assert.equal(f.id("dpwhInspector").querySelector(".case-heading").textContent,target.title);
search.value="no such row"; search.events.get("input")();
assert.equal(range.textContent,"0 projects");
assert.equal(f.projectState.selected,null);
assert.equal(f.queue().length,0);
assert.equal(f.id("dpwhInspector").children[0].textContent,"No DPWH project selected");
""")

    def test_xai_jump_selects_actual_sorted_page_and_focuses_only_exact_heading(self):
        self.invoke(r"""
const f=arrange();
assert.equal(Array.from(f.recordMaps.dpwh.keys())[0],target.dpwh_contract_id);
f.id("dpwhSearch").value="not this case";
f.id("dpwhBarangay").value="irrelevant area";
f.id("dpwhFlood").checked=f.id("dpwhFlagsOnly").checked=true;
f.id("dpwhReviewStatus").value="reviewed";
f.externalButton(target).onclick();
assert.equal(f.id("infrastructure").hidden,false);
assert.equal(f.id("xailab").hidden,true);
assert.equal(f.id("dpwhSort").value,"cost");
assert.equal(f.filters.length,1,"The external jump computes the filtered ordering only once");
assert.equal(f.draws.length,1,"The external jump draws the destination once");
assert.equal(f.draws[0],f.filters[0],"The exact filtered array supplies both pagination and rendering");
assert.deepEqual(Array.from(f.filters[0],row=>row.dpwh_contract_id),
                 [first.dpwh_contract_id,second.dpwh_contract_id,target.dpwh_contract_id]);
assert.equal(f.projectState.page,1);
assert.equal(f.projectState.selected,target.dpwh_contract_id);
assert.deepEqual(f.queue().map(button=>button.textContent),[target.title]);

const heading=f.id("dpwhInspector").querySelector(".case-heading");
assert.equal(heading.textContent,target.title);
assert.equal(heading.tabIndex,-1);
assert.equal(f.document.activeElement,heading);
assert.equal(f.focuses.length,1,"Do not transiently focus the queue row");
assert.equal(f.focuses[0].target,heading);
assert.equal(f.focuses[0].options.preventScroll,true);
assert.equal(f.scrolls.length,1);
assert.equal(f.scrolls[0].target,heading);
assert.equal(f.scrolls[0].options.behavior,"smooth");
assert.equal(f.scrolls[0].options.block,"start");
assert.deepEqual(f.activity.slice(-2),[["focus","case-heading"],["scroll","case-heading"]]);
""")

    def test_absent_target_or_post_render_mismatch_never_focuses_a_substitute(self):
        self.invoke(r"""
const f=arrange();
const absent=make("ABSENT01",12);
const trigger=f.externalButton(absent);
trigger.onclick();
assert.equal(f.id("infrastructure").hidden,true);
assert.equal(f.document.activeElement,trigger);
f.recordMaps.dpwh.set(absent.dpwh_contract_id,absent);
trigger.onclick();
assert.equal(f.id("infrastructure").hidden,true,"A stale mapped ID not in the queue should not switch tabs");
assert.equal(f.document.activeElement,trigger);
assert.deepEqual(f.focuses,[]);
assert.deepEqual(f.scrolls,[]);

assert.equal(f.filters.length,1,"Only the stale mapped ID required a lookup");
assert.equal(f.draws.length,0);

f.substituteOnDraw(second);
f.externalButton(target).onclick();
assert.equal(f.filters.length,2);
assert.equal(f.draws.length,1);
assert.notEqual(f.projectState.selected,target.dpwh_contract_id);
assert.notEqual(f.id("dpwhInspector").querySelector(".case-heading")?.textContent,target.title);
assert.deepEqual(f.focuses,[]);
assert.deepEqual(f.scrolls,[]);
""")

    def test_unchanged_status_refresh_preserves_queue_focus_and_inspector_draft(self):
        self.invoke(r"""
const f=arrange(), status=f.id("dpwhReviewStatus");
status.value="reviewed";
for(const d of [first,second]) f.savedStatuses.set(d.dpwh_contract_id,status.value);
f.api.selectTab(f.id("infrastructure-tab"));
const table=f.id("dpwhTable"), inspector=f.id("dpwhInspector");
const row=table.children[0], button=f.queue()[0], heading=inspector.querySelector(".case-heading");
const note=f.node("textarea"); note.value="unsaved synthetic note"; inspector.append(note);
note.focus(); note.selectionStart=2; note.selectionEnd=7;
const scans=f.filters.length, maps=f.draws.length;
f.api.refreshReviewStatusQueues();
assert.equal(table.children[0],row,"unchanged membership must not rebuild the queue");
assert.equal(inspector.querySelector(".case-heading"),heading);
assert(walk(inspector).includes(note),"draft input must not be detached");
assert.equal(f.document.activeElement,note);
assert.deepEqual([note.value,note.selectionStart,note.selectionEnd],["unsaved synthetic note",2,7]);
button.focus(); f.api.refreshReviewStatusQueues();
assert.equal(f.document.activeElement,button);
assert.equal(f.queue()[0],button);
assert.equal(f.filters.length,scans+2,"filter exactly once per active refresh");
assert.equal(f.draws.length,maps,"unchanged results must not redraw the map");
""")

    def test_status_membership_change_refreshes_current_queue_and_inactive_views_skip(self):
        self.invoke(r"""
const f=arrange(), status=f.id("dpwhReviewStatus");
for(const d of [target,first,second]) f.savedStatuses.set(d.dpwh_contract_id,"reviewed");
f.api.selectTab(f.id("infrastructure-tab"));
let scans=f.filters.length, maps=f.draws.length;
f.api.refreshReviewStatusQueues();
assert.equal(f.filters.length,scans,"inactive review filter must not scan");
status.value="reviewed"; f.id("infrastructure").hidden=true;
f.api.refreshReviewStatusQueues();
assert.equal(f.filters.length,scans,"hidden tab must not scan");
assert.equal(f.draws.length,maps);
f.id("infrastructure").hidden=false;
f.projectState.page=1; f.projectState.selected=target.dpwh_contract_id;
f.api.renderProjects();
assert.equal(f.queue()[0].textContent,target.title);
scans=f.filters.length; maps=f.draws.length;
f.savedStatuses.delete(target.dpwh_contract_id);
f.api.refreshReviewStatusQueues();
assert.deepEqual(f.queue().map(el=>el.textContent),[first.title,second.title]);
assert.equal(f.projectState.page,0);
assert.equal(f.projectState.selected,first.dpwh_contract_id);
assert.equal(f.filters.length,scans+1,"membership change consumes its one computed result");
assert.equal(f.draws.length,maps+1);
f.savedStatuses.clear();
f.api.refreshReviewStatusQueues();
assert.equal(f.queue().length,0);
assert.equal(f.projectState.selected,null);
maps=f.draws.length;
f.api.refreshReviewStatusQueues();
assert.equal(f.draws.length,maps,"empty to empty is also a no-op");
""")

    def test_status_refresh_does_not_reuse_rows_across_identity_or_authority_changes(self):
        self.invoke(r"""
const f=arrange(); f.id("dpwhReviewStatus").value="reviewed";
f.savedStatuses.set(first.dpwh_contract_id,"reviewed");
f.api.selectTab(f.id("infrastructure-tab"));
let maps=f.draws.length;
f.scope.data.projects=f.scope.data.projects.map(d=>d===first ? {...d,title:"Updated same-ID record"} : d);
f.api.refreshReviewStatusQueues();
assert.equal(f.queue()[0].textContent,"Updated same-ID record");
assert.equal(f.draws.length,++maps);
f.scope.reviewConnection="unavailable";
f.api.refreshReviewStatusQueues();
assert.equal(f.draws.length,++maps,"disconnection must use ordinary refresh");
f.scope.reviewConnection="connected";
f.api.refreshReviewStatusQueues();
assert.equal(f.draws.length,++maps,"reconnection re-establishes trusted render context");
f.scope.reviewRevision++;
f.api.refreshReviewStatusQueues();
assert.equal(f.draws.length,maps,"revision alone does not change the rendered queue");
f.scope.reviewAuthGeneration++;
f.api.refreshReviewStatusQueues();
assert.equal(f.draws.length,++maps,"an identical queue in a new auth generation must render");
f.scope.isDpwhReviewEnabled=()=>false;
f.api.refreshReviewStatusQueues();
assert.equal(f.draws.length,++maps,"review actions must reflect a changed capability");
""")

    def test_ordinary_project_queue_and_map_keep_their_existing_focus_behavior(self):
        self.invoke(r"""
const f=arrange();
f.api.selectTab(f.id("infrastructure-tab"));
assert.equal(f.filters.length,1,"Ordinary tab entry still filters and renders");
assert.equal(f.draws.length,1);
const row=f.queue().find(button=>button.textContent===second.title);
assert(row);
row.onclick();
assert.equal(f.projectState.selected,second.dpwh_contract_id);
assert.equal(f.document.activeElement.textContent,second.title);
assert.equal(f.document.activeElement.className,"case-button");
assert.equal(f.focuses.length,1);
assert.equal(f.focuses[0].options.preventScroll,true);
assert.deepEqual(f.scrolls,[]);
assert.equal(f.filters.length,2);
assert.equal(f.draws.length,2);

const pin=f.projectState.projectPoints.find(point=>point.d===target);
assert(pin);
const map=f.id("map");
f.document.activeElement=map;
map.events.get("click")({clientX:pin.x,clientY:pin.y});
assert.equal(f.projectState.selected,target.dpwh_contract_id);
assert.equal(f.projectState.page,1);
assert.equal(f.id("dpwhInspector").querySelector(".case-heading").textContent,target.title);
assert.equal(f.document.activeElement,map);
assert.equal(f.focuses.length,1);
assert.deepEqual(f.scrolls,[]);
assert.equal(f.draws.length,3);
""")

    def test_unscored_xai_sort_falls_back_to_recent_before_drawing_the_exact_page(self):
        self.invoke(r"""
const f=arrange({hasScores:false});
f.id("dpwhSort").value="xai";
f.id("dpwhChoropleth").value="flags";
f.api.jumpToRecord("dpwh",second.dpwh_contract_id);
assert.equal(f.id("dpwhSort").value,"recent");
assert.equal(f.id("dpwhChoropleth").value,"count");
assert.equal(f.filters.length,1);
assert.equal(f.draws.length,1);
assert.equal(f.draws[0],f.filters[0]);
assert.deepEqual(Array.from(f.filters[0],d=>d.dpwh_contract_id),
                 [target.dpwh_contract_id,first.dpwh_contract_id,second.dpwh_contract_id]);
assert.equal(f.projectState.page,1);
assert.equal(f.projectState.selected,second.dpwh_contract_id);
assert.deepEqual(f.queue().map(button=>button.textContent),[second.title]);
assert.equal(f.document.activeElement,f.id("dpwhInspector").querySelector(".case-heading"));

f.id("dpwhSearch").value=first.dpwh_contract_id;
f.api.renderProjects();
assert.equal(f.filters.length,2,"An ordinary renderer prepares fresh filtered rows");
assert.equal(f.draws.length,2);
assert.notEqual(f.draws[1],f.draws[0]);
assert.deepEqual(Array.from(f.draws[1],d=>d.dpwh_contract_id),[first.dpwh_contract_id]);
assert.equal(f.projectState.page,0);
assert.equal(f.projectState.selected,first.dpwh_contract_id);
assert.equal(f.focuses.length,1,"Only the explicit jump focused a heading");
""")

    def test_award_and_tender_generic_jumps_keep_their_existing_render_arguments(self):
        self.invoke(r"""
for(const [kind,key,tab] of [
  ["award","OTHER-A3","awards-tab"],
  ["tender","99008103","tenders-tab"],
]){
  const f=arrange();
  f.api.jumpToRecord(kind,key);
  assert.equal(f.id(tab).getAttribute("aria-selected"),"true");
  assert.equal(f.reviewViews[kind].state.page,1);
  assert.deepEqual(f.queueRenders,[["reset",kind],["render",kind,key,true]]);
  assert.deepEqual(f.focuses,[]);
  assert.deepEqual(f.scrolls,[]);
}
""")
