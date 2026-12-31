"""Exercise release-bound DPWH chronology in the shipped private Infrastructure UI.

All reports are computed from disposable original CSV bytes and real synthetic
sealed editions. No real procurement data, browser network requests or user notes.
"""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from dpwh_release_chronology_fixture import AFTER, START, csv_bytes, project, seal, sha
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
FEATURE = "dpwh_release_completion_chronology_audit"

# Exercise the same pure validation, queue, inspector and print callbacks as
# the page. Only unrelated layout/map/model/transport services are replaced.
HARNESS = r"""
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
const html = fs.readFileSync(process.argv[2], "utf8");
const part = (from,to) => {
 const a=html.indexOf(from), b=html.indexOf(to,a+from.length);
 assert(a>=0 && b>a,from+" -> "+to);return html.slice(a,b);
};
const parts=[
 part("const DPWH_SCORE_UNAVAILABLE","const recordMaps"),
 part("let explicitPrint = null;","function evidenceSource("),
 part("function exactDpwhProjectLink(", "function evidenceTime("),
 part("function requestPrint(", "/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET"),
 part("function resetDpwhFilters(", "const CHOROPLETH_PALETTES"),
].join("\n");
const clone=structuredClone, F="dpwh_release_completion_chronology_audit", D="dpwhChronology";
const decode = s=>String(s).replaceAll("&lt;","<").replaceAll("&gt;",">").replaceAll("&amp;","&");
const all=e=>[e,...(e.children||[]).flatMap(all)];
const text=e=>[e.textContent,...(e.children||[]).map(text)].join(" ");
const card=e=>all(e).filter(n=>String(n.className).split(/\s+/).includes("dpwh-chronology-card"));
function world(input, demo=false){
 const data=clone(input), byId=new Map(), events=new Map();
 const document={activeElement:null,createElement:t=>make(t),getElementById:k=>id(k)};
 function make(tag, value="", cls=""){
  const e={tag,textContent:value,className:cls,children:[],dataset:{},attrs:{},hidden:false,disabled:false,checked:false,value:"",
   append(...items){for(const x of items){if(typeof x==="string"){this.children.push(make("#text",x));}else{x.parentElement=this;this.children.push(x);}}},
   appendChild(x){this.append(x);return x;},replaceChildren(...items){this.textContent="";this.children=[];this.append(...items);},
   setAttribute(k,v){this.attrs[k]=String(v);},getAttribute(k){return this.attrs[k]??null;},
   get classList(){return {contains:k=>this.className.split(/\s+/).includes(k),add:k=>{this.className+=" "+k;}};},
   querySelector(q){if(q.startsWith("option"))return this.option??=(make("option"));return all(this).find(x=>q[0]==="."?x.classList.contains(q.slice(1)):x.tag===q)||null;},
   focus(){document.activeElement=this;},addEventListener(k,cb){this["on"+k]=cb;},
   get isConnected(){return true;}
  }; return e;
 }
 const node=(tag,s="",cls="")=>make(tag,decode(s),cls);
 const id=k=>{if(!byId.has(k)){const e=make(k);e.value=k==="dpwhSort"?"recent":"";
  if(k==="evidence"||k===D+"Controls")e.hidden=true;byId.set(k,e);}return byId.get(k);};
 const addCell=(p,s,cls="")=>{const n=node("td",s,cls);p.append(n);return n;};
 const freezeJSON=JSON.stringify(data);
 let printer=null,prints=0;
 const scope={data,document,id,node,addCell,publicReviewDemo:demo,selectedEvidence:null,
  projectState:{page:0,selected:"007"},projectPageSize:10,polygons:[],URL,structuredClone,
  signed:String, money:{format:String},number:{format:String},pct:String,numOr:(v,b)=>v??b,
  clean:v=>String(v??"").toLowerCase(), matchesReviewStatus:()=>true,pageText:()=>"",
  paintQueueStatuses:()=>{},drawMap:()=>{},reviewKey:(_k,d)=>d.dpwh_contract_id,drawCaseReview:()=>{},
  externalLink:(s,u)=>{const a=node("a",s);a.href=u;return a;},factBlock:rows=>node("dl",rows.map(r=>r.slice(0,2).join(":")).join(" ")),
  drawCaseHeading:(p,k,d,title)=>p.append(node("h2",title)),
  drawCaseActions:(p,k,d,cb)=>{const b=node("button","Print");p.append(b);printer=cb;},
  window:{addEventListener:(k,v)=>events.set(k,v),print:()=>prints++}};
 vm.createContext(scope);vm.runInContext(parts,scope);const run=s=>vm.runInContext(s,scope);
 function render(){run("renderProjects()");}render();assert.equal(JSON.stringify(data),freezeJSON);
 return {data,scope,id,run,render,document,options:()=>Array.from(run("projectFilter()"),d=>d.dpwh_contract_id),
  choose(k){scope.projectState.selected=k;render();},only(b=true){id(D+"Only").checked=b;render();},
  print(){assert.equal(typeof printer,"function");scope.requestPrint(printer);assert(prints);},
  before(){events.get("beforeprint")();return id("printDossier");},after(){events.get("afterprint")();},
  inspector:()=>id("dpwhInspector")};
}
const valid=fixtures.leads, first=valid[F].leads.find(l=>l.dpwh_contract_id==="007");
const assertNoLeak=(surface,report)=>{let copy=text(surface);assert(!copy.includes(report.release.release_id));
 assert(!copy.includes(report.source.sha256));assert(!card(surface).length);
 assert.doesNotMatch(copy,/Recorded actual end precedes recorded start|Source evidence verified at private build|NATIONAL RAW ONLY/);};
function verifyCard(root,report,lead){
 const cards=card(root);assert.equal(cards.length,1);const el=cards[0], copy=text(el);
 for(const hex of Object.values(report.release))assert(copy.includes(hex),"full source-release digest "+hex);
 assert(copy.includes(report.source.sha256),"exact original container digest");
 const source=all(el).find(e=>String(e.className).split(/\s+/).includes("dpwh-chronology-source"));
 assert(source);const row=source.children.findIndex(n=>n.tag==="dt" && /(?:logical|original).*(?:row|record)/i.test(n.textContent));
 assert(row>=0);assert.equal(source.children[row+1]?.tag,"dd");
 assert.equal(source.children[row+1]?.textContent,String(lead.source_csv_row),"header-inclusive logical ordinal");
 for(const value of Object.values(lead.raw_cells))
  assert(all(el).some(e=>e.textContent===value),"separate original cell, literal not HTML decoded: "+JSON.stringify(value));
 assert.match(copy,/notice to proceed|start record/i);assert.match(copy,/acceptance|completion record/i);
 assert.doesNotMatch(copy,/(?:confirmed|established) (?:false completion|corruption|wrongdoing)/i);
 assert(!all(el).some(e=>e.tag==="a"||e.tag==="script"||e.tag==="img"),"no invented document link or raw HTML in private card");
}
"""


@unittest.skipUnless(NODE, "Node.js required for shipped dashboard JavaScript")
class ReleaseCompletionChronologyViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="synthetic-dpwh-release-view-")
        cls.addClassCleanup(temp.cleanup)
        cls.temp = Path(temp.name)
        cls.fixtures = {}

        def fixture(key, rows, projection):
            original = cls.temp / (key + ".csv")
            original.write_bytes(csv_bytes(rows))
            edition, release_id = seal(cls.temp, key, projection, sha(original.read_bytes()), input_rows=len(rows))
            report = audit_dpwh_release_completion_chronology(original, release_root=edition.parents[1],
                                                              release_id=release_id)
            cls.fixtures[key] = {
                "snapshot_id": "d" * 64, FEATURE: report, "projects": projection,
                "dpwh": {"records": []},
                "award": {"records": [{"record_id": "007", "title": "AWARD PRIVATE COLLISION"}]},
                "tender": {"records": [{"bid_reference": "007", "title": "TENDER PRIVATE COLLISION"}]},
            }
            return report

        a = project("007", title='Literal Tagum &amp; <img> "one",\r\nsecond line 🏗')
        b = project("7", title="Different Tagum number seven", start="2024-03-02", end=START)
        c = project("SAME-DAY", end=START)
        gap = project("INCOMPLETE-A", end="")
        outsider = project("OUT", title="NATIONAL RAW ONLY\r\nnot in the projection")
        r = fixture("leads", [outsider, a, c, gap, b], [c, gap, b, a])
        assert [(l["dpwh_contract_id"], l["source_csv_row"]) for l in r["leads"]] == [("007", 3), ("7", 6)]
        assert r["coverage"]["projection_rows"] == 4 and r["coverage"]["assessed_ids"] == 3
        mismatch = project("WRONG", title="original text")
        fixture("unbound", [mismatch], [dict(mismatch, title="different curated text")])
        fixture("zero", [project("OK", end=AFTER)], [project("OK", end=AFTER)])

    def js(self, assertions):
        program = "const fixtures=" + json.dumps(self.fixtures) + ";\n" + HARNESS + assertions
        result = subprocess.run([NODE, "-", str(ROOT / "dashboard_template.html")],
                                input=program, cwd=ROOT, encoding="utf-8", capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_source_only_queue_and_each_selected_record_show_exact_release_membership(self):
        self.js(r"""
const w=world(valid);assert.equal(w.id(D+"Controls").hidden,false);assert.equal(w.id(D+"Only").disabled,false);
w.only();assert.deepEqual(w.options().sort(),["007","7"]);assert.match(text(w.id("dpwhTable")),/Not scored/);
for(const l of valid[F].leads){
 w.choose(l.dpwh_contract_id);verifyCard(w.inspector(),valid[F],l);w.print();verifyCard(w.before(),valid[F],l);
 assert(!text(w.id("printDossier")).includes("PRIVATE COLLISION"));w.after();assert.equal(text(w.id("printDossier")),"");
}
w.only(false);for(const other of ["INCOMPLETE-A","SAME-DAY"]){
 w.choose(other);assertNoLeak(w.inspector(),valid[F]);w.print();assertNoLeak(w.before(),valid[F]);w.after();
}
assert(!text(w.id("dpwhTable")).includes("NATIONAL RAW ONLY"));
""")

    def test_absent_demo_unassessed_and_assessed_zero_are_not_interchangeable(self):
        self.js(r"""
const absent=clone(valid);delete absent[F];
for(const w of [world(absent), world(valid,true)]){
 assert(w.id(D+"Controls").hidden);assertNoLeak(w.inspector(),valid[F]);w.print();assertNoLeak(w.before(),valid[F]);w.after();
}
const notes=[];
for(const kind of ["unbound","zero"]){
 const w=world(fixtures[kind]);assert.equal(w.id(D+"Controls").hidden,false);
 assert(w.id(D+"Only").disabled);assertNoLeak(w.inspector(),fixtures[kind][F]);
 notes.push(text(w.id(D+"Status")));w.print();assertNoLeak(w.before(),fixtures[kind][F]);w.after();
}
assert.notEqual(notes[0],notes[1]);assert.match(notes[0],/unbound|not bound|none assessed|no .{0,30}assess|0 assessed/i);
assert.match(notes[1],/assess|compared/i);
""")

    def test_corrupt_report_cannot_supply_a_badge_or_displace_unaffected_queue(self):
        self.js(r"""
const mutations=[
 r=>r.schema="x",r=>r.scope="supplied_file",r=>r.release.release_id="a".repeat(63),
 r=>r.release.snapshot_id=null,r=>r.release.projection_sha256=r.release.projection_sha256.toUpperCase(),
 r=>r.release.provenance_sha256="bad",r=>r.source.format="zip",r=>r.source.sha256="abc",
 r=>r.projection_fields.reverse(),r=>r.leads[0].source_sha256="0".repeat(64),
 r=>r.leads[0].source_csv_row=1,r=>r.leads[0].source_csv_row=r.coverage.source_rows+2,
 r=>r.leads[0].source_csv_row=r.leads[1].source_csv_row,r=>r.leads[0].dpwh_contract_id="7",
 r=>r.leads[0].raw_cells.dpwh_contract_id="7",r=>r.leads[0].raw_cells.title+="x",
 r=>r.leads[0].raw_cells.status="Ongoing",r=>r.leads[0].raw_cells.actual_end_date=r.leads[0].raw_cells.start_date,
 r=>r.leads[0].raw_cells.start_date="2024-02-30",r=>delete r.leads[0].raw_cells.actual_end_date,
 r=>r.leads.push(clone(r.leads[0])),r=>r.coverage.projection_rows++,r=>r.coverage.source_rows++,
 r=>r.coverage.assessed_ids--,r=>r.coverage.lead_ids++,r=>r.coverage.bound_ids--,
 r=>r.coverage.ambiguous_ids=-1,r=>r.coverage.unassessed_ids=true,r=>r.coverage.unbound_projection_ids++,
 r=>r.coverage.no_reversal_ids=Number.MAX_SAFE_INTEGER+1,r=>r.leads.reverse(),
 // Balanced totals cannot silently reclassify a bound, completed reversal as a non-reversal.
 r=>{r.leads.pop();r.coverage.lead_ids--;r.coverage.no_reversal_ids++;},
 // Each ambiguous ID requires an additional source row, even when partition sums still match.
 r=>{r.coverage.unassessed_ids--;r.coverage.ambiguous_ids++;},
];
for(const [i,change] of mutations.entries()){
 const data=clone(valid);change(data[F]);const w=world(data);
 assert(w.id(D+"Only").disabled,"invalid report "+i);assert.match(text(w.id(D+"Status")),/unavailable|not verified|could not be verified/i,"invalid "+i);
 w.only();assert.equal(w.options().length,4,"a broken private report cannot suppress ordinary project review "+i);
 assertNoLeak(w.inspector(),valid[F]);w.print();assertNoLeak(w.before(),valid[F]);w.after();
}
""")

    def test_dpwh_binding_does_not_borrow_project_identity_from_other_records(self):
        self.js(r"""
for(const [reason,edit] of [
 ["numeric",ps=>{ps.at(-1).dpwh_contract_id=7;}],     // Different type, same digits
 ["duplicate",ps=>{ps.at(-1).dpwh_contract_id="7";}],   // Duplicate DPWH ID
 ["absent",ps=>{ps.at(-1).dpwh_contract_id="ABSENT";}],  // Award and Tender still have "007"
 ["literal",ps=>{ps.at(-1).title=ps.at(-1).title.replace("&amp;","&");}],  // different original cell
]){
 const data=clone(valid);edit(data.projects);
 assert.equal(data.award.records[0].record_id,"007");assert.equal(data.tender.records[0].bid_reference,"007");
 const w=world(data);assert(w.id(D+"Only").disabled);assert.match(text(w.id(D+"Status")),/unavailable/i);
 assertNoLeak(w.inspector(),valid[F]);
 if(reason==="duplicate"){
   // An invalid duplicate identity now withholds the ordinary DPWH queue as
   // well, so there is no selected-case printer. Ambient print stays neutral.
   assert.deepEqual(w.options(),[]);
   assert(!all(w.inspector()).some(e=>e.tag==="button"&&e.textContent==="Print"));
 }else{w.print();}
 assertNoLeak(w.before(),valid[F]);w.after();
}
const w=world(valid), zero=clone(fixtures.zero);
zero[F].coverage.duplicate_rows++;zero[F].coverage.source_rows++;
assert.equal(w.run("readDpwhChronology("+JSON.stringify(zero[F])+","+JSON.stringify(zero.projects)+")"),null);
""")

    def test_legacy_fallback_with_copied_modern_report_has_no_actionable_chronology_evidence(self):
        self.js(r"""
for(const explicitEmpty of [false,true]){
 const data=clone(valid),legacy=data.projects;
 data.dpwh={...data.dpwh,records:legacy};
 if(explicitEmpty)data.projects=[];else delete data.projects;
 const w=world(data);
 assert.equal(w.run("dpwhChronologyView()"),null,"present report is unavailable without its modern projection");
 assert(w.id(D+"Only").disabled);assert(!w.id(D+"Only").checked);
 assert.match(text(w.id(D+"Status")),/unavailable/i);
 assert.deepEqual(w.options().sort(),legacy.map(r=>r.dpwh_contract_id).sort());
 // A programmatic or stale checked value cannot turn the unavailable report
 // into an active queue filter. All ordinary legacy projects remain usable.
 w.only(true);assert(w.id(D+"Only").disabled);assert(!w.id(D+"Only").checked);
 assert.deepEqual(w.options().sort(),legacy.map(r=>r.dpwh_contract_id).sort());
 assert.doesNotMatch(text(w.id("dpwhTable")),/Recorded end before start/i);
 const noLocator=el=>assert(!all(el).some(n=>
    String(n.className||"").split(/\s+/).includes("source-locator-save")||
    /Save source locator/i.test(n.textContent||"")),"no private source locator");
 for(const row of legacy){
   w.choose(row.dpwh_contract_id);
   assertNoLeak(w.inspector(),valid[F]);noLocator(w.inspector());
   w.print();const printed=w.before();assertNoLeak(printed,valid[F]);noLocator(printed);w.after();
 }
}
""")

    def test_print_does_not_reuse_a_previous_or_hidden_case(self):
        self.js(r"""
for(const reason of ["case","tab","snapshot","report","cells"]){
 const w=world(valid);w.choose("007");w.print();verifyCard(w.before(),valid[F],first);
 if(reason==="case")w.choose("7"); if(reason==="tab")w.id("infrastructure").hidden=true;
 if(reason==="snapshot") w.data.snapshot_id="e".repeat(64);
 if(reason==="report")w.data[F]=clone(w.data[F]);
 if(reason==="cells")w.data[F].leads[0].raw_cells.title="changed in flight";
 assertNoLeak(w.before(),valid[F]);w.after();
}
const w=world(valid);assertNoLeak(w.before(),valid[F]);w.after();
""")

    def test_native_checkbox_label_and_readable_status_are_present(self):
        self.js(r"""
const inp=html.match(/<input\b[^>]*id="dpwhChronologyOnly"[^>]*>/i)?.[0]||"";
assert.match(inp,/type="checkbox"/i);
assert(/<label\b[^>]*for="dpwhChronologyOnly"/i.test(html)||/<label\b[^>]*>\s*<input\b[^>]*id="dpwhChronologyOnly"/i.test(html));
assert.match(html,/<[^>]+id="dpwhChronologyControls"[^>]*\bhidden\b|<[^>]+\bhidden\b[^>]*id="dpwhChronologyControls"/i);
const w=world(valid);w.only();
const buttons=all(w.id("dpwhTable")).filter(e=>e.tag==="button");assert.equal(buttons.length,2);
buttons[1].onclick();assert.equal(w.document.activeElement?.tag,"button");
const selected=w.scope.projectState.selected,lead=valid[F].leads.find(l=>l.dpwh_contract_id===selected);
verifyCard(w.inspector(),valid[F],lead);
""")


if __name__ == "__main__":
    unittest.main()
