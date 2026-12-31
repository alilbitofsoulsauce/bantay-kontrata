"""Private repeated-Award source review: exact search, bounded pages, safe print.

Raw fixtures use the actual importer and observation archive writer, strict
standalone CLI report and publisher binding. The connected DOM runs the
shipped source renderer and disclosure/tab/print lifecycle. No model queue,
review store, live procurement data or source download is accessed.
"""
import itertools
import json
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import unittest

import pandas as pd

import publish_dashboard as publisher
from release_bundle import json_bytes, model_inputs
from refresh_official import COLUMNS, HEADER_ALIASES, source_release, number_id, date_from_source
from source_observations import OBSERVATIONS_FILE, write_json, write_observations
import test_refresh_official as staging
from test_award_repeated_fingerprint_audit import record, tender_only, line_two, CORE, REF, BID, LINE
from integration import BUYER

ROOT=Path(__file__).resolve().parents[1]
NODE=shutil.which("node")
FEATURE="award_repeated_fingerprint_audit"
BINDING="award_repeated_fingerprint_binding"
PANEL="awardRepeatedFingerprintAudit"
PAGE=20

HARNESS=r"""
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
const html=fs.readFileSync(process.argv[2],"utf8");
function part(a,b){const i=html.indexOf(a),j=html.indexOf(b,i+a.length);assert(i>=0&&j>i,a+" -> "+b);return html.slice(i,j);}
const source=part("/* ---------- SOURCE-ONLY TENDER CLOSING-TIME AUDIT","/* ---------- INITIALIZATION & EVENT WIRING");
const code=[part("const evidencePackets =","/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET"),
 part("const unverifiedEvidenceTitle =","/* ---------- PRINTABLE MODEL TRIAGE DOSSIER"),
 part("function selectTab(","tabs.forEach((tab, index)"),source].join("\n");
const F="award_repeated_fingerprint_audit",B="award_repeated_fingerprint_binding",p="awardRepeatedFingerprintAudit",idx="sourceAuditIndex";
const clone=structuredClone, all=e=>[e,...(e.children||[]).flatMap(all)];
const cls=(e,k)=>String(e.className||"").split(/\s+/).includes(k);
const byClass=(e,k)=>all(e).filter(x=>cls(x,k));
const only=(xs,msg)=>{assert.equal(xs.length,1,msg);return xs[0];};
const decode=s=>String(s??"").replaceAll("&lt;","<").replaceAll("&gt;",">").replaceAll("&amp;","&");
const groupKey=l=>[l.source_sha256,l.bid_reference,l.line_item_number,l.members[0].award_reference].join("|");
const typed=id=>"philgeps:award:"+id;
function world(input,{demo=false}={}){
 const data={evidence_cases:[],...clone(input)},ids=new Map(),events=new Map();
 let prints=0,body;
 const document={activeElement:null};
 function make(tag,s="",className=""){
  let literal=String(s??"");const handlers=new Map();
  const e={tag,tagName:tag.toUpperCase(),id:"",className,children:[],parentElement:null,
   dataset:{},attrs:{},style:{},hidden:false,open:false,disabled:false,value:"",tabIndex:0,
   get options(){return this.children;},get childNodes(){return this.children;},
   get parentNode(){return this.parentElement;},get firstElementChild(){return this.children[0]||null;},
   get lastElementChild(){return this.children.at(-1)||null;},
   get isConnected(){return body===this||Boolean(this.parentElement?.isConnected);},
   get textContent(){return literal+this.children.map(x=>x.textContent).join("");},
   set textContent(s){literal=String(s??"");for(const x of this.children)x.parentElement=null;this.children=[];},
   append(...items){for(let x of items){if(typeof x==="string"){literal+=x;continue;}x.remove();x.parentElement=this;this.children.push(x);}},
   appendChild(x){this.append(x);return x;},
   after(x){if(!this.parentElement)return;x.remove();const parent=this.parentElement;parent.children.splice(parent.children.indexOf(this)+1,0,x);x.parentElement=parent;},
   remove(){if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(x=>x!==this);this.parentElement=null;},
   replaceChildren(...items){this.textContent="";this.append(...items);},
   setAttribute(k,v){this.attrs[k]=String(v);if(k==="id")this.id=String(v);},
   getAttribute(k){return this.attrs[k]??null;},removeAttribute(k){delete this.attrs[k];},
   hasAttribute(k){return Object.hasOwn(this.attrs,k)||(k==="hidden"&&this.hidden);},
   get classList(){return {contains:k=>cls(this,k),add:(...ks)=>this.className+=" "+ks.join(" "),remove:k=>this.className=this.className.split(/\s+/).filter(x=>x!==k).join(" ")};},
   contains(x){return all(this).includes(x);},
   matches(q){return q==="*"||(q==="[hidden]"?this.hidden:q[0]==="."?cls(this,q.slice(1)):q[0]==="#"?this.id===q.slice(1):this.tag===q);},
   closest(q){for(let e=this;e;e=e.parentElement)if(q.split(",").some(s=>e.matches(s.trim())))return e;return null;},
   querySelector(q){return this.querySelectorAll(q)[0]||null;},
   querySelectorAll(q){return all(this).slice(1).filter(x=>x.matches(q));},
   addEventListener(k,cb){if(!handlers.has(k))handlers.set(k,[]);handlers.get(k).push(cb);},
   removeEventListener(k,cb){handlers.set(k,(handlers.get(k)||[]).filter(f=>f!==cb));},
   _dispatch(event){event.currentTarget=this;this["on"+event.type]?.(event);for(const cb of [...handlers.get(event.type)||[]])cb(event);},
   fire(type,extra={}){const event={type,target:this,currentTarget:this,isTrusted:true,preventDefault(){},...extra};
      for(let at=this;at;at=type==="toggle"?null:at.parentElement)at._dispatch(event);},
   click(){this.fire("click");},focus(){if(this.isConnected){document.activeElement=this;this.fire("focusin");}},scrollIntoView(){},
   set innerHTML(_){assert.fail("Source evidence may not use raw HTML");}
  };return e;
 }
 body=make("body");document.body=body;document.createElement=t=>make(t);
 function id(k){if(!ids.has(k)){
   const tag=k===p?"details":k===p+"Search"?"input":k.endsWith("Select")?"select":"div";
   const e=make(tag);e.id=k;if(k===p+"Search")e.type="search";ids.set(k,e);
 }return ids.get(k);}
 document.getElementById=id;
 const node=(tag,s="",css="")=>make(tag,decode(s),css);
 const tabs=["evidence","tenders","awards"].map((section,i)=>{
   const t=node("button",section);t.dataset.section=section;t.setAttribute("aria-selected",String(i===0));
   id(section).hidden=i!==0;body.append(t,id(section));return t;
 });
 // The new independent bounded search panel has no global index select.
 id("evidence").append(id(p));id(p).append(make("summary"),id(p+"Status"),id(p+"Picker"));
 id(p+"Picker").append(id(p+"Search"),id(p+"Results"),id(p+"Detail"));id(p).hidden=true;
 const index=id(idx);id("evidence").append(index);index.append(make("summary"),id(idx+"Status"),id(idx+"Picker"),id(idx+"Detail"));
 id(idx+"Picker").append(id(idx+"Select"));
 id("evidence").append(id("evidenceQueue"),id("evidenceCase"));body.append(id("printDossier"));
 for(const k of ["award","tender","dpwh","projects","ranking","xai","saved_reviews"])
  Object.defineProperty(data,k,{get(){assert.fail("Unexpected model data "+k);}});
 const ctx={data,document,id,node,tabs,URL,FICTIONAL_NOTICE:"Synthetic",publicReviewDemo:demo,
   number:new Intl.NumberFormat("en-PH"),option(e,txt,value){const o=node("option",txt);o.value=value;e.append(o);},
   drawEvidenceWorksheet(){assert.fail("Private worksheet accessed");},
   window:{addEventListener(k,cb){events.set(k,cb);},print(){prints++;},scrollTo(){}}};
 for(const obj of [ctx,ctx.window])for(const k of ["localStorage","sessionStorage","fetch","reviewLog","reviewDrafts","navigator","Blob"])
  Object.defineProperty(obj,k,{get(){assert.fail("Unexpected private state "+k);}});
 vm.createContext(ctx);const run=s=>vm.runInContext(s,ctx);run(code);
 const frozen=JSON.stringify({report:data[F],binding:data[B],model:data.model_inputs});
 run("renderAwardRepeatedFingerprintAudit()");run("renderSourceAuditIndex()");run("initializeSourcePrintScope()");
 assert.equal(JSON.stringify({report:data[F],binding:data[B],model:data.model_inputs}),frozen,"reader/render leaves serialized payload unchanged");
 function open(v){id(p).open=v;id(p).fire("toggle");}
 const root=()=>id(p),detail=()=>id(p+"Detail"),results=()=>id(p+"Results");
 function search(value){const s=id(p+"Search");s.value=value;s.focus();s.fire("input");}
 function page(kind,direction){const re=new RegExp(direction+".*"+kind+"|"+kind+".*"+direction,"i");
  const b=only(byClass(root(),"repeated-award-page").filter(x=>re.test(x.getAttribute("aria-label")||"")&&!x.disabled),kind+" "+direction+" page");
  b.click();return b;}
 function findGroup(key){return byClass(results(),"repeated-award-group").find(x=>x.dataset.groupKey===key);}
 function selectGroup(key){const b=findGroup(key);assert(b,"visible group "+key);b.click();return b;}
 function member(caseId){const b=byClass(detail(),"repeated-award-member").find(x=>x.dataset.caseId===caseId);assert(b,"visible member "+caseId);b.click();return b;}
 function printButton(){const b=all(detail()).find(x=>x.id===p+"Print");assert(b,"explicit selected print");return b;}
 return {data,ctx,id,document,run,root,detail,results,open,search,page,findGroup,selectGroup,member,printButton,node,
   read(f){ctx.packet=f;return run("readAwardRepeatedFingerprint(packet.award_repeated_fingerprint_audit,packet.award_repeated_fingerprint_binding,packet.model_inputs)");},
   render(){run("renderAwardRepeatedFingerprintAudit()");},tab(i){run("selectTab(tabs["+i+"])");},
   prints:()=>prints,before(){events.get("beforeprint")();return id("printDossier");},after(){events.get("afterprint")();}};
}
const groups=w=>byClass(w.results(),"repeated-award-group");
const members=w=>byClass(w.detail(),"repeated-award-member");
const citations=e=>only(byClass(e,"repeated-award-citations"),"selected citation page");
const fields=e=>only(byClass(e,"repeated-award-fields"),"selected common source cells");
const forbidden=e=>all(e).some(x=>cls(x,"source-locator-save")||cls(x,"source-locator-output")||
 cls(x,"repeated-award-source-locator")||x.tag==="textarea"||
 (x.tag==="a"&&/^https?:/i.test(x.href||x.getAttribute("href")||"")));
const neutral=w=>{const n=w.before();assert(!n.textContent.includes("philgeps:award:")&&!byClass(n,"repeated-award-fields").length);assert(!forbidden(n));w.after();};
function verifyFields(e,lead){
 const f=fields(e);
 assert.equal(f.children.length,Object.keys(lead.raw_cells).length*2,"each raw role separately");
 const got=f.children.filter(x=>x.tag==="dd").map(x=>x.textContent);
 assert.deepEqual(got,Object.values(lead.raw_cells),"literal common source cells, no entity decoding");
 assert.match(f.children.filter(x=>x.tag==="dt").map(x=>x.textContent).join(" "),/quantity.*(?:notice|item).*requirement/i);
 assert(!f.textContent.includes("PRIVATE_OPTIONAL_DELIVERY_SITE"));
 if(!lead.raw_cells.awardee.includes("PRIVATE_OTHER_GROUP_SUPPLIER"))assert(!e.textContent.includes("PRIVATE_OTHER_GROUP_SUPPLIER"));
 assert(!all(e).some(x=>x.tag==="img"||x.tag==="script"||
   (x.tag==="a"&&/^https?:/i.test(x.href||x.getAttribute("href")||""))));
 if(e.id==="printDossier")assert(!forbidden(e),"print exposes no locator or fallback");
 else {
  const rows=citations(e).children;
  assert.equal(byClass(e,"source-locator-save").length,rows.length,"each eligible visible anchor has one explicit Save");
  for(const row of rows){
   const box=only(byClass(row,"repeated-award-source-locator"),"one registered locator");
   const save=only(byClass(box,"source-locator-save"),"one selected anchor Save");
   const output=only(byClass(box,"source-locator-output"),"one output per anchor");
   assert.equal(save.type,"button");assert.equal(save.textContent,"Save source locator");assert(!save.disabled);
   assert.equal(output.textContent,"");assert(!output.children.length);
  }
  assert(!all(e).some(x=>x.tag==="textarea"),"no fallback before explicit click");
 }
}
function verifyAnchors(e,member,page){
 const list=citations(e), expected=member.observations.slice(page*20,(page+1)*20);
 const rows=list.children;assert.equal(rows.length,expected.length,"bounded exact citation page");
 for(const [i,o] of expected.entries()){
  const row=rows[i],s=row.textContent;
  for(const x of [o.source_release,o.source_sha256,o.observed_at].filter(Boolean))assert(s.includes(x));
  assert.match(s,new RegExp("row[^0-9]{0,50}"+o.source_record_number+"\\b","i"));
  assert(all(row).some(x=>x.textContent===o.raw_award_reference),"literal raw Award reference, not a canonical replacement");
 }
}
function printSelected(w,lead,member,page){
 const count=w.prints();w.printButton().click();assert.equal(w.prints(),count+1);const n=w.before();
 verifyFields(n,lead);verifyAnchors(n,member,page);
 assert(n.textContent.includes(member.case_id));assert(n.textContent.includes("Group: Bid "+lead.bid_reference+" · Line "+lead.line_item_number));
 for(const other of lead.members.filter(m=>m!==member))assert(!n.textContent.includes(other.case_id),"print omits sibling identities and raw citations");
 const shown=Math.min(20,member.observations.length-page*20),omitted=member.observations.length-shown;
 assert(n.textContent.includes("This print includes only the selected Award’s "+shown+" citations out of "+member.observations.length));
 assert(n.textContent.includes(omitted+" other selected-Award citations and all anchors for the "+(lead.members.length-1)+" other Award members are omitted; no other group is included."));
 assert(!byClass(n,"repeated-award-member").length&&!all(n).some(x=>x.tag==="button"));
 assert(!forbidden(n));w.after();
}
"""


@unittest.skipUnless(NODE,"Node.js required for shipped dashboard JavaScript")
class AwardRepeatedFingerprintViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp=tempfile.TemporaryDirectory(prefix="synthetic-award-repeated-view-")
        cls.addClassCleanup(temp.cleanup)
        root=Path(temp.name)
        cls.fixtures={}
        serial=itertools.count()

        def original(rows, headings=None):
            path=root/("original-%03d.csv"%next(serial))
            headings=list(headings or COLUMNS)
            material=[{h:r.get(h,r.get(next((k for k,v in HEADER_ALIASES.items() if v==h),h),"")) for h in headings} for r in rows]
            return staging.csv_file(path,headings,material)

        def write_stage(name,editions):
            """Actual source parser and observation archive writer, no score fit."""
            stage=root/name
            official=stage/"official"
            official.mkdir(parents=True)
            frames=[];files=[]
            for path,release in editions:
                frame,metadata=source_release(path,release,"https://synthetic.invalid/official")
                frames.append(frame);files.append(metadata)
            files.sort(key=lambda e:(e["release"],e["source_sha256"]))
            write_observations(official/OBSERVATIONS_FILE,pd.concat(frames,ignore_index=True),
                               COLUMNS.values(),files,number_id,date_from_source)
            write_json(official/"provenance.json",{"evidence_schema_version":1,"files":files,
                                                  "same_quarter_edition_policy":"retain_all_no_inferred_supersession"})
            return stage

        def payload(name,stage):
            pins=publisher._award_repeated_fingerprint_input_pins(stage)
            report=publisher._award_repeated_fingerprint_report(stage)
            binding=publisher._award_repeated_fingerprint_binding(stage,report,pins)
            data={FEATURE:report,BINDING:binding,"model_inputs":model_inputs(stage,ROOT)}
            data["snapshot_id"]=sha_text(json_bytes(data).rstrip(b"\n"))
            cls.fixtures[name]=data
            return data

        def sha_text(b):
            import hashlib
            return hashlib.sha256(b).hexdigest()

        q=record("610"," 00610 ",**{"Notice Title":'COMMON_LITERAL &amp; <img> "source"',
            "Award Title":"COMMON_AWARD &lt;literal&gt;","Quantity":"00100.00",
            "Contract Amount":"₱20,000.00"})
        large=[dict(q,**{"Procuring Entity (PE)":"OTHER BUYER","Notice Title":"PRIVATE_NATIONAL_DECOY\r\nmultiline"})]
        # >20 siblings; selected member 610 has >40 citations after replay.
        large.extend(dict(q,**{REF:str(ref)}) for ref in range(611,634))
        large.extend(dict(q,**{REF:" 000610 " if i%2 else "00610"}) for i in range(24))
        large.append(tender_only(q))
        # A second exact fingerprint under same physical Bid/line, distinct
        # Award-specific cells and distinct canonical first member.
        other=dict(q,**{REF:"650","Awardee Organization Name":"PRIVATE_OTHER_GROUP_SUPPLIER"})
        large.extend((other,dict(other,**{REF:"651"})))
        large.extend((line_two(q,"660"),line_two(q,"661")))
        huge=record("8"*66,"9"*65,line="7"*80,**{"Notice Title":"HUGE_LITERAL_ID_GROUP"})
        large.extend((huge,dict(huge,**{REF:"1"+"0"*65})))
        large.append(record("98701","98711"))
        large.extend((record("98702","98712",**{"Award Notice Status":"Cancel"}),
                      record("98702","98713",**{"Award Notice Status":"Cancel"})))
        orig=original(large)
        editions=[(orig,"2026Q4"),(orig,"2027Q1")]
        for i in range(21):
            # Same raw Award/recorded Bid/line fingerprint in distinct
            # physical files; changing a nonbuyer row changes only digest.
            other_file=original([dict(q,**{"Procuring Entity (PE)":"OTHER BUYER",
                                           "Notice Title":"PRIVATE_OUTSIDE_"+str(i)}),
                                 dict(q,**{REF:"000610"}),dict(q,**{REF:str(700+i)})])
            editions.append((other_file,"2026Q4"))
        primary=payload("main",write_stage("main",editions))
        report=primary[FEATURE]
        assert tuple(report["coverage"][k] for k in ("source_rows","assessed_awards","assessed_digest_awards","lead_groups","flagged_digest_awards","flagged_awards")) == (156,52,73,25,72,51)
        assert len(report["leads"])==25,[(l["bid_reference"],l["line_item_number"],len(l["members"])) for l in report["leads"]]
        matches=[l for l in report["leads"] if any(m["award_reference"]=="610" for m in l["members"])]
        assert len(matches)==22
        large_group,=[l for l in matches if len(l["members"])==24]
        assert len(large_group["members"][0]["observations"])==48
        cls.large_digest=large_group["source_sha256"]

        zero=original([record("87501","87511")])
        payload("zero",write_stage("zero",[(zero,"2026Q4")]))
        unassessed=original([record("87501","87511",**{"Award Notice Status":"Cancel"}),
                            record("87501","87512",**{"Award Notice Status":"Cancel"})])
        payload("unassessed",write_stage("unassessed",[(unassessed,"2026Q4")]))
        a=record("87601","87611")
        alias_fields=[HEADER_ALIASES.get(h,h) for h in COLUMNS if h!="Calendar Type"]
        known=original([a,dict(a,**{REF:"87612"})],alias_fields)
        payload("optional",write_stage("optional",[(known,"2027Q1"),(known,"2027Q2")]))
        # Also a real full refresh snapshot with a legacy edition in its
        # binding. The dedicated read-only audit uses no merged score table.
        f=staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)
        base=f.fixture_base()
        orig=f.source("full-refresh.csv",a,dict(a,**{REF:"87612"}))
        stage,_=f.stage(base,orig,"full-refresh")
        payload("legacy",stage)

    def js(self,body):
        program=("const fixtures="+json.dumps(self.fixtures,ensure_ascii=True)+";\nconst largeDigest="+json.dumps(self.large_digest)+";\n"+
                 HARNESS+body)
        proc=subprocess.run([NODE,"-",str(ROOT/"dashboard_template.html")],input=program,cwd=ROOT,
                            encoding="utf-8",capture_output=True,timeout=90)
        self.assertEqual(proc.returncode,0,proc.stderr)

    def test_exact_award_search_pagination_physical_group_identity_and_no_global_model_index(self):
        self.js(r"""
const f=fixtures.main,w=world(f);w.open(true);
assert.equal(w.id(p).hidden,false);assert(groups(w).length<=20);
assert.deepEqual(w.id(idx+"Select").children.filter(x=>x.value).map(x=>x.value),[],"not an eager global source index");
const wanted=f[F].leads.filter(g=>g.members.some(m=>m.award_reference==="610"));
assert.equal(wanted.length,22);
for(const token of ["610"," 00610 ","\u008500610\u001f","philgeps:award:610","philgeps:award:000610"]){
 w.search(token);assert.equal(groups(w).length,20);
 assert(groups(w).every(b=>b.dataset.caseId===typed("610")));
 const firstPage=groups(w).map(b=>b.dataset.groupKey);
 w.page("group","next");assert.equal(groups(w).length,2);
 const keys=[...firstPage,...groups(w).map(b=>b.dataset.groupKey)];
 assert.equal(new Set(keys).size,22);
 assert.deepEqual(keys.sort(),wanted.map(groupKey).sort());
 w.page("group","previous");assert.equal(groups(w).length,20);
}
for(const invalid of ["philgeps:tender:610","tender:610","philgeps:award:610x","61","0","610.0","+610","６１０","anything"]){
 w.search(invalid);assert.equal(groups(w).length,0,invalid);assert(!w.detail().textContent,invalid);neutral(w);
}
w.search("650");assert.equal(groups(w).length,1);
const other=f[F].leads.find(g=>g.members[0].award_reference==="650");
w.selectGroup(groupKey(other));assert(!groups(w).length,"only selected group materialized");
verifyFields(w.detail(),other);
assert(w.detail().textContent.includes("PRIVATE_OTHER_GROUP_SUPPLIER"));
assert(!w.detail().textContent.includes("HUGE_LITERAL_ID_GROUP"));
w.search("610");assert(groups(w).every(b=>b.dataset.groupKey!==groupKey(other)));
""")

    def test_selected_member_anchor_pages_and_print_omission_are_bounded_and_exact(self):
        self.js(r"""
const w=world(fixtures.main);w.open(true);w.search("610");
const g=fixtures.main[F].leads.find(x=>x.source_sha256===largeDigest&&x.members.length===24);
if(!w.findGroup(groupKey(g)))w.page("group","next");
w.selectGroup(groupKey(g));
assert.equal(groups(w).length,0);assert.equal(members(w).length,20);
const first=g.members[0];assert.equal(first.award_reference,"610");
verifyFields(w.detail(),g);verifyAnchors(w.detail(),first,0);
printSelected(w,g,first,0);
w.page("citation","next");verifyAnchors(w.detail(),first,1);printSelected(w,g,first,1);
w.page("citation","next");verifyAnchors(w.detail(),first,2);printSelected(w,g,first,2);
w.page("citation","previous");verifyAnchors(w.detail(),first,1);
w.page("member","next");assert.equal(members(w).length,4);
const last=g.members.at(-1);w.member(last.case_id);verifyFields(w.detail(),g);verifyAnchors(w.detail(),last,0);
printSelected(w,g,last,0);
const printedBefore=w.prints();const back=only(byClass(w.detail(),"repeated-award-back"));back.click();
assert(groups(w).length<=20);assert.equal(w.prints(),printedBefore);neutral(w);
""")

    def test_huge_literal_ids_optional_layout_and_true_legacy_binding_valid(self):
        self.js(r"""
for(const kind of ["optional","legacy"]){
 const f=fixtures[kind],w=world(f);w.open(true);w.search("87611");
 const g=f[F].leads[0];assert.equal(groups(w).length,1);w.selectGroup(groupKey(g));
 verifyFields(w.detail(),g);verifyAnchors(w.detail(),g.members[0],0);
 printSelected(w,g,g.members[0],0);
}
const f=fixtures.main,w=world(f),id="9".repeat(65);w.open(true);w.search(id);
assert.equal(groups(w).length,1);
const g=f[F].leads.find(x=>x.members.some(m=>m.award_reference===id));
assert(g.bid_reference.length===66&&g.line_item_number.length===80);
w.selectGroup(groupKey(g));verifyFields(w.detail(),g);verifyAnchors(w.detail(),g.members[0],0);
printSelected(w,g,g.members[0],0);
assert(w.detail().textContent.includes(typed(id)));
""")

    def test_default_demo_without_comparison_and_assessed_zero_are_not_actionable(self):
        self.js(r"""
const a=clone(fixtures.main);delete a[F];delete a[B];const bare=world(a);
assert(bare.id(p).hidden);assert.equal(groups(bare).length,0);neutral(bare);
const demo=world(fixtures.main,{demo:true});assert(demo.id(p).hidden);demo.open(true);demo.search("610");assert.equal(groups(demo).length,0);neutral(demo);
const notes=[];
for(const kind of ["zero","unassessed"]){
 const w=world(fixtures[kind]);w.open(true);assert.equal(w.id(p).hidden,false);
 assert.equal(groups(w).length,0);assert(!w.detail().textContent);
 notes.push(w.id(p+"Status").textContent);neutral(w);
}
assert.notEqual(notes[0],notes[1]);assert.match(notes[0],/no recorded|no repeated|0.*(?:lead|group)|no .*repeat/i);
assert.match(notes[1],/unavailable|unassessed|0 assessed/i);
""")


    def test_reader_accepts_actual_bound_stage_reports_without_mutating_or_global_index(self):
        self.js(r"""
const w=world(fixtures.zero);
for(const [name,f] of Object.entries(fixtures)){
 const before=JSON.stringify(f),view=w.read(f);
 assert(view!==null,"actual publisher-bound report false rejected: "+name);
 assert.equal(JSON.stringify(f),before);
}
// Existing global case index must not receive every member of a large
// repeated-fingerprint group; exact Award search remains a local query.
const broad=world(fixtures.main);broad.open(true);broad.search("");
assert(groups(broad).length<=20);
assert(!broad.id(idx+"Select").children.some(x=>x.value));
assert(!byClass(broad.root(),"source-locator-save").length);
""")

    def test_malformed_report_binding_descriptor_and_alias_scope_withhold_entire_panel(self):
        self.js(r"""
const variants={
 schema:d=>d[F].schema_version=2,wrongStatus:d=>d[F].status="unavailable",extraReport:d=>d[F].private="PRIVATE_INJECTED",
 guidance:d=>d[F].reviewer_check="Confirmed payment",limits:d=>d[F].limitations="Nothing wrong",
 missingBinding:d=>delete d[B],missingModel:d=>delete d.model_inputs,
 bindingSchema:d=>d[B].schema="other",bindingExtra:d=>d[B].private="PRIVATE_INJECTED",
 provenanceShape:d=>d[B].provenance_sha256="invalid",archiveShape:d=>d[B].observation_sha256="invalid",
 modelProvenance:d=>d[B].model_provenance_text_sha256="0".repeat(64),modelArchive:d=>d[B].model_observation_text_sha256="0".repeat(64),
 modelSchema:d=>d.model_inputs.schema="wrong",modelExtra:d=>d.model_inputs.extra="PRIVATE_INJECTED",
 modelCodeMissing:d=>delete d.model_inputs.scoring_code,
 modelCodeKeyMissing:d=>delete d.model_inputs.scoring_code["xai_engine.py"],
 modelCodeExtra:d=>d.model_inputs.scoring_code["unexpected.py"]="a".repeat(64),
 modelCodeBadDigest:d=>d.model_inputs.scoring_code["xai_engine.py"]="F".repeat(64),
 modelDataExtra:d=>d.model_inputs.data["unexpected.csv"]="a".repeat(64),
 modelDataBadDigest:d=>d.model_inputs.data["tagum_awards.csv"]="bad",
 descriptorProvenance:d=>d.model_inputs.data["official/provenance.json"]="0".repeat(64),
 descriptorArchive:d=>d.model_inputs.data["official/source_observations.jsonl"]="0".repeat(64),
 editionDuplicate:d=>d[B].editions.push(clone(d[B].editions[0])),editionOrder:d=>d[B].editions.reverse(),
 count:d=>d[B].editions[0].retained_rows++,national:d=>d[B].editions[0].national_records=0,
 header:d=>d[B].editions[0].raw_field_count=999,editionExtra:d=>d[B].editions[0].secret="PRIVATE_INJECTED",
 badOptional:d=>d[B].editions[0].unavailable_optional_fields=["award_reference"],
 rawBuyer:d=>d[F].leads[0].raw_cells.buyer="OTHER BUYER",
 badBid:d=>d[F].leads[0].bid_reference="00610",badLine:d=>d[F].leads[0].line_item_number="01",
 badTenderType:d=>d[F].leads[0].tender_case_id=typed("610"),
 badDigest:d=>d[F].leads[0].source_sha256="0".repeat(64),
 badLeadStatus:d=>d[F].leads[0].status="confirmed_duplicate_payment",
 fieldsOrder:d=>d[F].leads[0].fingerprint_fields.reverse(),
 fieldsExtra:d=>d[F].leads[0].fingerprint_fields.push("award_reference"),
 wrongRole:d=>{const r=d[F].leads[0].raw_cells;r.awarded_quantity=r.quantity;delete r.quantity;},
 extraRaw:d=>d[F].leads[0].raw_cells.source_url="PRIVATE_INJECTED",
 badQuantity:d=>d[F].leads[0].raw_cells.quantity="1e2",
 badAmount:d=>d[F].leads[0].raw_cells.contract_amount_php="1,25.00",
 badDate:d=>d[F].leads[0].raw_cells.award_date="31/02/2026",
 badStatus:d=>d[F].leads[0].raw_cells.award_notice_status="Posted ",
 badName:d=>d[F].leads[0].raw_cells.awardee="N/A",
 missingRaw:d=>delete d[F].leads[0].raw_cells.item_budget_php,
 memberType:d=>d[F].leads[0].members[0].case_id="philgeps:tender:610",
 memberPadding:d=>d[F].leads[0].members[0].award_reference="00610",
 memberOrder:d=>d[F].leads[0].members.reverse(),
 duplicateMember:d=>d[F].leads[0].members.push(clone(d[F].leads[0].members[0])),
 noMembers:d=>d[F].leads[0].members=[],
 noObservation:d=>d[F].leads[0].members[0].observations=[],
 rawAwardWrong:d=>d[F].leads[0].members[0].observations[0].raw_award_reference="999999",
 rawAwardControl:d=>d[F].leads[0].members[0].observations[0].raw_award_reference="610\u200b",
 badOrdinal:d=>d[F].leads[0].members[0].observations[0].source_record_number="01",
 tooLargeOrdinal:d=>d[F].leads[0].members[0].observations[0].source_record_number="99999999999999999",
 stamp:d=>d[F].leads[0].members[0].observations[0].observed_at="2030-01-01T00:00:00Z",
 wrongEdition:d=>d[F].leads[0].members[0].observations[0].source_release="2099Q4",
 observationExtra:d=>d[F].leads[0].members[0].observations[0].private="PRIVATE_INJECTED",
 leadOrder:d=>d[F].leads.reverse(),duplicateGroup:d=>d[F].leads.push(clone(d[F].leads[0])),
 impossibleSource:d=>d[F].coverage.source_rows++,
 impossibleOwner:d=>d[F].coverage.bound_awards++,
 impossibleGroup:d=>d[F].coverage.assessed_fingerprint_groups++,
 balancedExtraAssessed:d=>{d[F].coverage.assessed_awards++;d[F].coverage.unassessed_awards--;},
 balancedExtraUnique:d=>{d[F].coverage.bound_awards++;d[F].coverage.unassessed_awards++;},
 balancedUnownedPhysical:d=>{const unique=new Map(d[B].editions.map(e=>[e.source_sha256,e.retained_rows]));d[F].coverage.bound_digest_awards=[...unique.values()].reduce((a,b)=>a+b,0);},
 impossibleFlag:d=>d[F].coverage.flagged_digest_awards++,
 tooBig:d=>d[F].coverage.source_rows=2**53,
 missingCount:d=>delete d[F].coverage.scope_veto_digest_awards,
 aliasOmit:d=>{const g=d[F].leads.find(x=>x.members.length===24);g.members[0].observations.pop();},
 aliasHeader:d=>{const g=d[F].leads.find(x=>x.members.length===24);d[B].editions.filter(e=>e.source_sha256===g.source_sha256).at(-1).raw_field_count++;},
 aliasNational:d=>{const g=d[F].leads.find(x=>x.members.length===24);d[B].editions.filter(e=>e.source_sha256===g.source_sha256).at(-1).national_records=null;},
 legacyEnvelope:d=>{d[F].status="unavailable";d[F].coverage=null;d[F].leads=[];d[F].reason="observation_archive_unavailable";},
 aliasMismatch:d=>{const g=d[F].leads.find(x=>x.members.length===24);g.members[0].observations[0].raw_award_reference="610";},
 duplicateAnchor:d=>{const g=d[F].leads.find(x=>x.members.length===24);g.members[0].observations.push(clone(g.members[0].observations[0]));},
};
for(const [why,change] of Object.entries(variants)){
 const d=clone(fixtures.main);change(d);const w=world(d);assert.equal(w.read(d),null,"reader "+why);w.open(true);w.search("610");
 assert.equal(groups(w).length,0,why);assert(!w.detail().textContent,why);
 assert.match(w.id(p+"Status").textContent,/unavailable|invalid|could not|incomplete|unsupported/i,why);
 assert(!w.root().textContent.includes("PRIVATE_INJECTED"),why);neutral(w);
}
const large=clone(fixtures.optional);large[F].leads[0].raw_cells.award_title="x".repeat(8*1024*1024+1);
const blocked=world(large);blocked.open(true);blocked.search("87611");assert(!groups(blocked).length&&!blocked.detail().textContent);
""")

    def test_stale_print_intent_on_payload_dom_search_member_or_disclosure_changes(self):
        self.js(r"""
const f=fixtures.main,g=f[F].leads.find(x=>x.source_sha256===largeDigest&&x.members.length===24);
function selected(){
 const w=world(f);w.open(true);w.search("610");if(!w.findGroup(groupKey(g)))w.page("group","next");
 w.selectGroup(groupKey(g));return w;
}
for(const why of ["snapshot","report","binding","model","model-data","model-code-ref","model-code-value","model-extra-after","model-data-extra","model-cycle","search","search-value-only","member","member-page","citation-page","tab","disclosure","back","rerender","detached","raw-cell","hidden-panel","button-type","button-style","button-aria-hidden","button-class"]){
 const w=selected(),button=w.printButton();button.click();assert.equal(w.prints(),1);
 if(why==="snapshot")w.data.snapshot_id="2".repeat(64);
 if(why==="report")w.data[F]=clone(w.data[F]);
 if(why==="binding")w.data[B]=clone(w.data[B]);
 if(why==="model")w.data.model_inputs=clone(w.data.model_inputs);
 if(why==="model-data")w.data.model_inputs.data=clone(w.data.model_inputs.data);
 if(why==="model-code-ref")w.data.model_inputs.scoring_code=clone(w.data.model_inputs.scoring_code);
 if(why==="model-code-value")w.data.model_inputs.scoring_code["xai_engine.py"]="0".repeat(64);
 if(why==="model-extra-after")w.data.model_inputs.extra="changed";
 if(why==="model-data-extra")w.data.model_inputs.data["tagum_awards.csv"]="a".repeat(64);
 if(why==="model-cycle")w.data.model_inputs.scoring_code["xai_engine.py"]=w.data.model_inputs;
 if(why==="search")w.search("650");
 if(why==="search-value-only")w.id(p+"Search").value="650";
 if(why==="member")w.member(g.members[1].case_id);
 if(why==="member-page")w.page("member","next");
 if(why==="citation-page")w.page("citation","next");
 if(why==="tab"){w.tab(1);w.tab(0);}
 if(why==="disclosure"){w.open(false);w.open(true);}
 if(why==="back")only(byClass(w.detail(),"repeated-award-back")).click();
 if(why==="rerender")w.render();
 if(why==="detached")button.remove();
 if(why==="raw-cell")fields(w.detail()).children[1].textContent+=" changed";
 if(why==="hidden-panel")w.root().hidden=true;
 if(why==="button-type")button.type="submit";
 if(why==="button-style")button.setAttribute("style","display:none");
 if(why==="button-aria-hidden")button.setAttribute("aria-hidden","true");
 if(why==="button-class")button.className+=" tampered";
 const before=w.before();assert(!byClass(before,"repeated-award-fields").length,why);
 assert(!before.textContent.includes(g.members[0].case_id),why);assert(!forbidden(before));w.after();
 button.click();assert.equal(w.prints(),1,why+" held stale callback");
}
const fresh=selected();neutral(fresh);printSelected(fresh,g,g.members[0],0);
""")


if __name__=="__main__":
    unittest.main()
