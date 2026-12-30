"""Synthetic viewport and case rows for the actual DPWH map renderer."""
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
function snippet(from,to){
  const start=source.indexOf(from),end=source.indexOf(to,start+from.length);
  assert(start>=0 && end>start,from);
  return source.slice(start,end);
}
const parts = [
  snippet("const DPWH_SCORE_UNAVAILABLE", "const recordMaps"),
  snippet("function projectFilter(", "function drawProjectDetail("),
  snippet("const CHOROPLETH_PALETTES =", "new ResizeObserver("),
].join("\n");
const names=["Zero","Unknown","Mixed","Empty"];
const lonLow=120,lonHigh=124,latLow=8,latHigh=10;
const polygons=names.map((name,i)=>{
  const x=lonLow+i;
  return {name,groups:[[[[x,8],[x+1,8],[x+1,10],[x,10],[x,8]]]]};
});
const size={width:420,height:240,left:31,top:43};
const row=(id,barangay,props={})=>Object.freeze({
  dpwh_contract_id:id,barangay,lon:lonLow+names.indexOf(barangay)+.16,lat:8.17,
  infra_year:2026,contract_cost_php:50,...props,
});
const model={features:["A","B","C","D","E"],
  cutoffs:{"Isolation Forest":.6,"Extended Isolation Forest":.61}};
const scores={anomaly_score:.74,extended_score:.68,review:true,extended_review:true};
function node(tag,textContent="",className=""){
  return {tag,textContent,className,children:[],style:{},events:new Map(),value:"",
    append(...child){this.children.push(...child);},
    replaceChildren(...child){this.children=[...child];},
    addEventListener(name,callback){this.events.set(name,callback);}};
}
function text(elem){return [elem.textContent,...elem.children.map(text)].join(" ").trim();}
function fixture(projects,dpwh=undefined,areas=polygons){
  const elements=new Map(), fills=[];
  const id=name=>elements.get(name) ?? elements.set(name,node(name)).get(name);
  const canvas=id("map"), state={page:2,projectPoints:[]};
  const ctx = {
    scale(){},beginPath(){},moveTo(){},lineTo(){},closePath(){},stroke(){},arc(){},
    fill(rule){fills.push({kind:rule||"point",style:this.fillStyle});},
  };
  canvas.getBoundingClientRect=()=>size;
  canvas.getContext=()=>ctx;
  const data=Object.freeze({projects:Object.freeze(projects),dpwh});
  let rerenders=0;
  const api=vm.runInNewContext(parts+"\n({drawMap,projectFilter,getBarangayRollups,dpwhHasScores,dpwhAllScored});",{
    node,id,data,polygons:areas,lonLow,lonHigh,latLow,latHigh,projectState:state,
    window:{devicePixelRatio:1},number:Intl.NumberFormat("en-PH"),
    numOr:(value,fallback)=>Number.isFinite(value)?value:fallback,
    clean:value=>String(value ?? "").toLowerCase(),
    matchesReviewStatus:()=>true,projectPageSize:2,
    renderProjects:()=>{rerenders++;},
  });
  function draw(mode,subset=projects){
    id("dpwhChoropleth").value=mode;
    fills.length=0;
    api.drawMap(subset);
    return {polygons:fills.filter(x=>x.kind==="evenodd").map(x=>x.style),
      points:fills.filter(x=>x.kind==="point").map(x=>x.style),
      legend:text(id("dpwhChoroplethLegend"))};
  }
  function click(lon,lat){
    const cosine=Math.cos((latHigh+latLow)*Math.PI/360);
    const width=(lonHigh-lonLow)*cosine, height=latHigh-latLow;
    const scale=Math.min((size.width-22)/width,(size.height-22)/height);
    const x=(size.width-width*scale)/2+(lon-lonLow)*cosine*scale;
    const y=(size.height-height*scale)/2+(latHigh-lat)*scale;
    canvas.events.get("click")({clientX:size.left+x,clientY:size.top+y});
    return text(id("mapDetail"));
  }
  const area=index=>click(lonLow+index+.5,(latLow+latHigh)/2);
  return {id,draw,area,click,state,api,rerenders:()=>rerenders};
}
function holedAreas(){
  const ring=(west,south,east,north)=>[[west,south],[east,south],[east,north],[west,north],[west,south]];
  return [
    {name:"Ring",groups:[
      [ring(120.15,8.15,121.75,9.85),ring(120.65,8.65,121.25,9.35)],
      [ring(122.20,8.20,123.15,9.25)],
    ]},
    {name:"Enclave",groups:[[ring(120.98,8.80,121.15,9.12)]]},
  ];
}
"""


@unittest.skipUnless(NODE, "Node is required for DPWH map coverage tests.")
class DpwhMapCoverageTests(unittest.TestCase):
    def invoke(self, assertion):
        result = subprocess.run(
            [NODE, "-e", FIXTURE + assertion, str(HTML)],
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_zero_and_mixed_observations_use_full_snapshot_not_filtered_pins(self):
        self.invoke(r"""
const zero=row("ZERO","Zero",{variance_days:0});
const unknown=[
  row("NULL","Unknown",{variance_days:null,variance_days_feat:40}),
  row("ABSENT","Unknown",{variance_days_feat:12}),
  row("NAN","Unknown",{variance_days:NaN}),
  row("INFINITE","Unknown",{variance_days:Infinity}),
  row("STRING","Unknown",{variance_days:"9"}),
];
const mixed=[
  row("M0","Mixed",{variance_days:0}),
  row("M8","Mixed",{variance_days:8}),
  row("MNULL","Mixed",{variance_days:null,variance_days_feat:40}),
  row("MABSENT","Mixed"),
];
const f=fixture([zero,...unknown,...mixed]);
const view=f.draw("delay",[zero]);
assert.deepEqual(view.polygons,["#f6f4ef","#d9e0e8","#a84612","#d9e0e8"]);
assert.match(view.legend,/Schedule variance unavailable/);
assert.equal(view.points.length,1);
assert.deepEqual(Array.from(f.state.projectPoints,p=>p.d.dpwh_contract_id),["ZERO"]);
assert.match(f.area(0),/Mean observed completion variance 0\.0d \(1 of 1 projects with observed variance\)/);
assert.match(f.area(1),/Schedule variance unavailable \(0 of 5 projects with observed variance\)/);
assert.match(f.area(2),/Mean observed completion variance 4\.0d \(2 of 4 projects with observed variance\)/);
assert.match(f.area(3),/Schedule variance unavailable \(0 of 0 projects with observed variance\)/);
assert.match(f.area(1),/Not scored/);
assert.doesNotMatch(f.area(1),/Mean observed completion variance 0/);
const empty=f.draw("delay",[]);
assert.deepEqual(empty.polygons,view.polygons,"Queue filters narrow project pins, not the polygon denominator");
assert.equal(empty.points.length,0);
assert.match(f.area(2),/2 of 4 projects with observed variance/);
""")

    def test_cached_and_local_rollups_agree_on_signed_completion_variance(self):
        self.invoke(r"""
const projects=[
  row("ZERO","Zero",{...scores,rank:1,variance_days:0}),
  row("U0","Unknown",{...scores,review:false,variance_days:null,variance_days_feat:19,flood_map_project_id:"F1"}),
  row("U1","Unknown",{...scores,review:false,variance_days_feat:19}),
  row("EARLY","Mixed",{...scores,variance_days:-8,flood_map_project_id:"F2"}),
  row("LATE","Mixed",{...scores,review:false,variance_days:4,flood_map_project_id:"F3"}),
  row("INCOMPLETE","Mixed",{...scores,review:false,variance_days:null}),
];
const summary=Object.freeze([
  Object.freeze({barangay:"Zero",project_count:1,flagged_count:1,flood_linked_count:0,mean_variance_days:0}),
  Object.freeze({barangay:"Unknown",project_count:2,flagged_count:0,flood_linked_count:1,mean_variance_days:0}),
  Object.freeze({barangay:"Mixed",project_count:3,flagged_count:1,flood_linked_count:2,mean_variance_days:-2}),
]);
let fullCoveragePasses=0;
const counted=new Proxy([...projects],{get(target,key,receiver){
  if(key===Symbol.iterator) fullCoveragePasses++;
  return Reflect.get(target,key,receiver);
}});
const cached=fixture(counted,Object.freeze({...model,barangay_summary:summary}));
assert.equal(fullCoveragePasses,1,"Coverage is derived from the complete snapshot once");
assert.equal(cached.api.dpwhAllScored,true);
const delay=cached.draw("delay",[]);
assert.deepEqual(delay.polygons,["#f6f4ef","#d9e0e8","#f6f4ef","#d9e0e8"]);
assert.match(cached.area(0),/Mean observed completion variance 0\.0d \(1 of 1 projects with observed variance\)/);
assert.match(cached.area(1),/Schedule variance unavailable \(0 of 2 projects with observed variance\)/);
assert.match(cached.area(2),/Mean observed completion variance -2\.0d \(2 of 3 projects with observed variance\)/);
assert.match(cached.area(2),/3 DPWH projects.*1 XAI flags.*2 flood-linked/);

const legacy=fixture([...projects]);
const fallback=legacy.draw("delay",[]);
assert.equal(legacy.api.dpwhHasScores,false);
assert.deepEqual(fallback,delay,"Same signed source rows must produce the same delay palette and legend");
assert.match(legacy.area(0),/Mean observed completion variance 0\.0d \(1 of 1 projects with observed variance\)/);
assert.match(legacy.area(1),/Schedule variance unavailable \(0 of 2 projects with observed variance\)/);
assert.match(legacy.area(2),/Mean observed completion variance -2\.0d \(2 of 3 projects with observed variance\)/);

for(const [mode,expected] of [
  ["count",["#8fc8ba","#469c8b","#0f685d","#eef5f3"]],
  ["flags",["#a84612","#f6f4ef","#a84612","#f6f4ef"]],
  ["flood",["#eef5f3","#8fc8ba","#0f685d","#eef5f3"]],
]){
  const existing=cached.draw(mode,[]);
  assert.deepEqual(existing.polygons,expected);
  assert.doesNotMatch(existing.legend,/Schedule variance unavailable/);
}
assert.equal(fullCoveragePasses,1,"Scored redraws and area clicks reuse coverage");
assert.equal(projects[0].rank,1);
assert.equal(projects[0].anomaly_score,.74);
assert.equal(projects[0].extended_score,.68);

const positive=[
  row("PLUS-EARLY","Mixed",{...scores,variance_days:-4}),
  row("PLUS-LATE","Mixed",{...scores,variance_days:10}),
];
const posSummary=Object.freeze([Object.freeze({...summary[2],project_count:2,mean_variance_days:3})]);
const posCached=fixture([...positive],Object.freeze({...model,barangay_summary:posSummary}));
const posLocal=fixture([...positive]);
const posView=posCached.draw("delay",[]);
assert.deepEqual(posView,posLocal.draw("delay",[]));
assert.equal(posView.polygons[2],"#a84612");
for(const render of [posCached,posLocal]){
  assert.match(render.area(2),/Mean observed completion variance 3\.0d \(2 of 2 projects with observed variance\)/);
}
""")

    def test_delay_legend_has_only_available_scale_or_unavailable_swatch_at_extremes(self):
        self.invoke(r"""
const f=fixture(names.map((name,i)=>row("R"+i,name,{variance_days:i})));
const view=f.draw("delay",[]);
assert.doesNotMatch(view.legend,/Schedule variance unavailable/);
assert.equal(view.polygons[0],"#f6f4ef");
assert.equal(view.polygons[3],"#a84612");
assert.match(f.area(0),/Mean observed completion variance 0\.0d \(1 of 1 projects with observed variance\)/);

const absent=fixture(names.map((name,i)=>row("U"+i,name,{variance_days:null,variance_days_feat:15})));
const unknown=absent.draw("delay",[]);
assert.deepEqual(unknown.polygons,names.map(()=>"#d9e0e8"));
assert.equal(unknown.legend,"Schedule variance unavailable","A wholly unobserved map has no numeric gradient");
assert.match(absent.area(0),/0 of 1 projects with observed variance/);
""")

    def test_keyboard_summary_matches_polygon_evidence_after_queue_filters_hide_all_pins(self):
        self.invoke(r"""
const rows=[
  row("Z","Zero",{...scores,variance_days:0}),
  row("U","Unknown",{...scores,review:false,variance_days:null,variance_days_feat:12}),
  row("M1","Mixed",{...scores,variance_days:-8,flood_map_project_id:"F1"}),
  row("M2","Mixed",{...scores,review:false,variance_days:4}),
  row("M3","Mixed",{...scores,review:false,variance_days:null}),
];
const summary=[
  {barangay:"Zero",project_count:1,flagged_count:1,mean_variance_days:0,flood_linked_count:0},
  {barangay:"Unknown",project_count:1,flagged_count:0,mean_variance_days:0,flood_linked_count:0},
  {barangay:"Mixed",project_count:3,flagged_count:1,mean_variance_days:-2,flood_linked_count:1},
];
for (const meta of [undefined,{...model,barangay_summary:summary}]) {
  const f=fixture(rows,meta);
  const disclosure=f.id("dpwhBarangaySummaries"), area=f.id("dpwhSummaryArea");
  // Real projectFilter plus drawMap: do not change the source project array.
  f.id("dpwhSearch").value="no-such-record";
  const visible=f.api.projectFilter();
  assert.equal(visible.length,0);
  assert.equal(f.draw("delay",visible).points.length,0);
  f.state.selected="KEEP";
  disclosure.open=true;
  disclosure.events.get("toggle")({target:disclosure,currentTarget:disclosure});
  const options=area.children.filter(child=>child.tag==="option").map(opt=>opt.value);
  for(const name of names) assert.equal(options.filter(value=>value===name).length,1);
  function choose(name){
    area.value=name;
    area.events.get("change")({target:area,currentTarget:area});
    return text(f.id("dpwhSummaryDetail"));
  }
  function compare(index, expected, count){
    const result=choose(names[index]);
    f.area(index);
    const pointer=text(f.id("mapDetail").children[1]);
    assert.ok(result.includes(pointer),names[index]+": "+result+" != "+pointer);
    assert.match(result,expected);
    assert.ok(result.includes(count),result);
    return result;
  }
  compare(0,/Mean observed completion variance 0\.0d/,"1 of 1 projects with observed variance");
  assert.doesNotMatch(compare(1,/Schedule variance unavailable/,"0 of 1 projects with observed variance"),/variance 0\.0d/);
  const mixed=compare(2,/Mean observed completion variance -2\.0d/,"2 of 3 projects with observed variance");
  assert.match(mixed,/3 DPWH projects/); assert.match(mixed,/1 flood-linked/);
  assert.match(mixed,meta?/1 XAI flags/:/Not scored/);
  disclosure.open=false; disclosure.events.get("toggle")();
  disclosure.open=true; disclosure.events.get("toggle")();
  assert.equal(area.value,"Mixed","Reopening does not reset the selected barangay");
  assert.deepEqual(area.children.filter(c=>c.tag==="option").map(c=>c.value),options);
  compare(3,/Schedule variance unavailable/,"0 of 0 projects with observed variance");
  assert.equal(f.id("dpwhBarangay").value,"");
  assert.equal(f.id("dpwhSearch").value,"no-such-record");
  assert.equal(f.state.selected,"KEEP"); assert.equal(f.state.page,2);
  assert.equal(f.rerenders(),0);
}
""")

    def test_native_summary_handles_snapshot_without_boundaries(self):
        self.invoke(r"""
const f=fixture([],undefined,[]);
const disclosure=f.id("dpwhBarangaySummaries");
disclosure.open=true;
disclosure.events.get("toggle")({target:disclosure,currentTarget:disclosure});
assert.equal(f.id("dpwhSummaryArea").disabled,true);
assert.equal(f.id("dpwhSummaryArea").children.length,0);
assert.match(text(f.id("dpwhSummaryDetail")),/no barangay boundaries/i);
assert.doesNotMatch(text(f.id("dpwhSummaryDetail")),/0 DPWH projects|0\.0d/);
assert.equal(f.rerenders(),0);
""")

    def test_canvas_polygon_hit_excludes_hole_but_includes_shell_island_and_enclave(self):
        self.invoke(r"""
const f=fixture([],undefined,holedAreas());
f.draw("count");
f.state.selected="ORIGINAL-CASE";
assert.match(f.click(120.34,9.10),/^Barangay Ring\b/);
const mapDetail=f.id("mapDetail"), original=mapDetail.children;
assert.equal(original[2].textContent,"Filter to Ring");

for(const [lon,lat] of [[120.76,9.02],[121.93,9.00],[123.65,9.50]]){
  f.click(lon,lat);
  assert.strictEqual(mapDetail.children,original,"A hole, inter-part gap, or off-feature click leaves detail unchanged");
}
assert.match(f.click(122.65,8.75),/^Barangay Ring\b/,"A disconnected part is clickable");
assert.notStrictEqual(mapDetail.children,original);

assert.match(f.click(121.06,8.92),/^Barangay Enclave\b/,"The enclosing shell cannot steal an enclave's click");
assert.equal(f.state.selected,"ORIGINAL-CASE");
assert.equal(f.state.page,2);
assert.equal(f.rerenders(),0);
assert.equal(f.id("dpwhBarangay").value,"");

const filter=mapDetail.children[2];
assert.equal(filter.textContent,"Filter to Enclave");
filter.onclick();
assert.equal(f.id("dpwhBarangay").value,"Enclave");
assert.equal(f.state.page,0);
assert.equal(f.rerenders(),1);
f.click(121.06,8.92);
assert.equal(mapDetail.children[2].textContent,"Show all barangays");
mapDetail.children[2].onclick();
assert.equal(f.id("dpwhBarangay").value,"");
assert.equal(f.rerenders(),2);
""")

    def test_drawn_project_pin_keeps_priority_in_the_shell_and_inside_the_hole(self):
        self.invoke(r"""
const shell=row("C-SHELL","Ring",{lon:120.34,lat:9.10});
const hole=row("D-HOLE","Ring",{lon:120.76,lat:9.02});
const projects=[hole,row("B",null),shell,row("A",null)];
const f=fixture(projects,undefined,holedAreas());
assert.equal(f.draw("count").points.length,2);
assert.match(f.click(120.34,8.45),/^Barangay Ring\b/);

f.click(shell.lon,shell.lat);
assert.equal(f.state.selected,"C-SHELL","A pin over a filled shell wins over the barangay click");
assert.equal(f.state.page,1,"Pin selection uses the actual ordered queue index");
assert.equal(f.rerenders(),1);
f.click(hole.lon,hole.lat);
assert.equal(f.state.selected,"D-HOLE","A drawn pin remains selectable even within an unfilled hole");
assert.equal(f.state.page,1);
assert.equal(f.rerenders(),2);

assert.equal(f.draw("count",[shell]).points.length,1);
const before=f.id("mapDetail").children;
f.click(hole.lon,hole.lat);
assert.strictEqual(f.id("mapDetail").children,before,"Without a drawn pin, this hole click is a no-op");
assert.equal(f.state.selected,"D-HOLE");
assert.equal(f.rerenders(),2);
""")
