"""Exact repeated-Award source locator callbacks and original-file replay.

The actual shipped private panel and shared local Blob transport run in a
connected DOM with literal direct text nodes. All inputs and source containers
are synthetic, built by the real importer/observation writer and publisher
binding. No score fits, review store, network, live source or deployment.
"""
from hashlib import sha256 as hash_bytes
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import pandas as pd

import publish_dashboard as publisher
from award_repeated_fingerprint_source_verifier import verify_award_repeated_fingerprint_source_row
from release_bundle import json_bytes, model_inputs
from refresh_official import COLUMNS, HEADER_ALIASES, source_release, number_id, date_from_source
from source_observations import OBSERVATIONS_FILE, sha256, write_json, write_observations
from test_award_repeated_fingerprint_view import HARNESS as VIEW_HARNESS, ROOT, NODE
from test_award_repeated_fingerprint_audit import record, tender_only, line_two, CORE, REF
from test_award_repeated_fingerprint_source_verifier import raw_csv, cells

FEATURE="award_repeated_fingerprint_audit"
BINDING="award_repeated_fingerprint_binding"
SCHEMA="bantay-award-repeated-fingerprint-source-locator/v1"
FIELDS=["award_reference",*CORE]
LIMIT=16*1024


def _locator_harness():
    """Use the actual shipped handlers, with native-like text/element nodes.

    The preexisting view harness checks screen text and print independently;
    this extension adds actual callback transport and exact direct childNodes,
    including native-style Text versus Element identity and attachment.
    """
    harness=VIEW_HARNESS
    def replace(old,new):
        nonlocal harness
        assert harness.count(old)==1,old
        harness=harness.replace(old,new)
    replace("function world(input,{demo=false}={}){","function world(input,{demo=false,download='ok'}={}){")
    replace(" const data={evidence_cases:[],...clone(input)},ids=new Map(),events=new Map();",
            " const data={evidence_cases:[],...clone(input)},ids=new Map(),events=new Map(),urls=new Map(),downloads=[],attempts=[],revoked=[],timers=[];")
    start=harness.index(' function make(tag,s="",className=""){')
    end=harness.index(' body=make("body");',start)
    # A native element's text is made of direct child text nodes. Never
    # flatten a parent's literal prefix into a child or coalesce their order.
    make=r"""
 function textNode(s){
  let literal=String(s??"");return {tag:"#text",nodeType:3,nodeName:"#text",parentElement:null,children:[],
   get parentNode(){return this.parentElement;},
   get isConnected(){return Boolean(this.parentElement?.isConnected);},
   get data(){return literal;},set data(v){literal=String(v);},
   get nodeValue(){return literal;},set nodeValue(v){literal=String(v);},
   get textContent(){return literal;},set textContent(v){literal=String(v);},
   remove(){if(this.parentElement)this.parentElement._nodes.splice(this.parentElement._nodes.indexOf(this),1);this.parentElement=null;}
  };
 }
 function make(tag,s="",className=""){
  const handlers=new Map();
  const e={tag,tagName:tag.toUpperCase(),nodeType:1,nodeName:tag.toUpperCase(),id:"",className,_nodes:[],parentElement:null,
   dataset:{},attrs:{},style:{},hidden:false,open:false,disabled:false,value:"",tabIndex:0,
   get children(){return this._nodes.filter(n=>n.nodeType===1);},
   get options(){return this.children;},get childNodes(){return this._nodes;},
   get parentNode(){return this.parentElement;},get firstElementChild(){return this.children[0]||null;},
   get lastElementChild(){return this.children.at(-1)||null;},get firstChild(){return this._nodes[0]||null;},
   get lastChild(){return this._nodes.at(-1)||null;},get childElementCount(){return this.children.length;},
   get isConnected(){return body===this||Boolean(this.parentElement?.isConnected);},
   get textContent(){return this._nodes.map(x=>x.textContent).join("");},
   set textContent(s){for(const x of this._nodes)x.parentElement=null;this._nodes=[];if(String(s??""))this.append(textNode(s));},
   append(...items){for(let x of items){if(typeof x==="string")x=textNode(x);x.remove();x.parentElement=this;this._nodes.push(x);}},
   appendChild(x){this.append(x);return x;},
   after(x){if(!this.parentElement)return;x.remove();const parent=this.parentElement;parent._nodes.splice(parent._nodes.indexOf(this)+1,0,x);x.parentElement=parent;},
   remove(){if(this.parentElement)this.parentElement._nodes.splice(this.parentElement._nodes.indexOf(this),1);this.parentElement=null;},
   removeChild(x){assert.equal(x.parentElement,this);x.remove();return x;},
   replaceChildren(...items){this.textContent="";this.append(...items);},
   setAttribute(k,v){this.attrs[k]=String(v);if(k==="id")this.id=String(v);if(k==="class")this.className=String(v);if(k==="type")this.type=String(v);if(k==="hidden")this.hidden=true;},
   getAttribute(k){if(k==="class"&&this.className)return this.className;if(k==="id"&&this.id)return this.id;if(k==="type"&&this.type)return this.type;
     if(k==="hidden"&&this.hidden)return "";return this.attrs[k]??null;},
   removeAttribute(k){delete this.attrs[k];if(k==="hidden")this.hidden=false;if(k==="class")this.className="";},
   hasAttribute(k){return this.getAttribute(k)!==null;},
   getAttributeNames(){return [...new Set([...Object.keys(this.attrs),...(this.className?["class"]:[]),...(this.id?["id"]:[]),...(this.type?["type"]:[]),...(this.hidden?["hidden"]:[])])];},
   get attributes(){return this.getAttributeNames().map(name=>({name,value:this.getAttribute(name)}));},
   get classList(){return {contains:k=>cls(this,k),add:(...ks)=>this.className+=" "+ks.join(" "),remove:k=>this.className=this.className.split(/\s+/).filter(x=>x!==k).join(" ")};},
   contains(x){return x===this||this._nodes.some(n=>n===x||(n.nodeType===1&&n.contains(x)));},
   matches(q){return q==="*"||(q==="[hidden]"?this.hidden:q==="[aria-hidden='true']"||q==='[aria-hidden="true"]'?this.getAttribute("aria-hidden")==="true":
        q[0]==="."?cls(this,q.slice(1)):q[0]==="#"?this.id===q.slice(1):this.tag===q);},
   closest(q){for(let e=this;e;e=e.parentElement)if(q.split(",").some(s=>e.matches(s.trim())))return e;return null;},
   querySelector(q){return this.querySelectorAll(q)[0]||null;},
   querySelectorAll(q){return all(this).slice(1).filter(x=>x.matches(q));},
   getClientRects(){return this.isConnected&&!this.closest("[hidden]")&&this.style.display!=="none"&&this.style.visibility!=="hidden"&&
      this.getAttribute("style")!=="display:none"?[{width:20,height:20}]:[];},
   addEventListener(k,cb){if(!handlers.has(k))handlers.set(k,[]);handlers.get(k).push(cb);},
   removeEventListener(k,cb){handlers.set(k,(handlers.get(k)||[]).filter(f=>f!==cb));},
   _dispatch(event){event.currentTarget=this;this["on"+event.type]?.(event);for(const cb of [...handlers.get(event.type)||[]])cb(event);},
   fire(type,extra={}){const event={type,target:this,currentTarget:this,isTrusted:true,preventDefault(){},...extra};
      for(let at=this;at;at=type==="toggle"?null:at.parentElement)at._dispatch(event);},
   click(){if(tag==="a"){assert(urls.has(this.href),"local Blob transport only");attempts.push(this.href);
       if(download==="blocked")throw Error("download denied");downloads.push({name:this.download,...urls.get(this.href)});return;}
       this.fire("click");},
   focus(){if(this.isConnected){document.activeElement=this;this.fire("focusin");}},select(){this.focus();},scrollIntoView(){},
   set innerHTML(_){assert.fail("Source evidence may not use raw HTML");}
  };
  if(tag==="a")e.download="";
  e.textContent=s;
  return e;
 }
"""
    harness=harness[:start]+make+harness[end:]
    replace(' body=make("body");document.body=body;document.createElement=t=>make(t);',
            ' body=make("body");document.body=body;document.createElement=t=>make(t);document.createTextNode=textNode;')
    replace(' const ctx={data,document,id,node,tabs,URL,FICTIONAL_NOTICE:"Synthetic",publicReviewDemo:demo,',
            ' class MockBlob{constructor(parts,options){this.parts=parts;this.type=options.type;}}\n'
            ' const api=class LocalURL extends URL{static createObjectURL(blob){if(download==="unsupported")throw Error("unsupported");\n'
            '  const key="blob:test/"+(urls.size+1);urls.set(key,{body:blob.parts.join(""),type:blob.type});return key;}\n'
            '  static revokeObjectURL(key){assert(urls.has(key));revoked.push(key);}};\n'
            ' const setTimeout=fn=>{timers.push(fn);return timers.length;};\n'
            ' const styles=n=>({display:n.hidden?"none":(n.style.display||"block"),visibility:n.style.visibility||"visible"});\n'
            ' const ctx={data,document,id,node,tabs,URL:api,Blob:MockBlob,setTimeout,getComputedStyle:styles,FICTIONAL_NOTICE:"Synthetic",publicReviewDemo:demo,')
    replace('   window:{addEventListener(k,cb){events.set(k,cb);},print(){prints++;},scrollTo(){}}};',
            '   window:{addEventListener(k,cb){events.set(k,cb);},print(){prints++;},scrollTo(){},URL:api,Blob:MockBlob,getComputedStyle:styles}};')
    replace('["localStorage","sessionStorage","fetch","reviewLog","reviewDrafts","navigator","Blob"]',
            '["localStorage","sessionStorage","fetch","reviewLog","reviewDrafts","navigator"]')
    replace(' return {data,ctx,id,document,run,root,detail,results,open,search,page,findGroup,selectGroup,member,printButton,node,',
            ' return {data,ctx,id,document,run,root,detail,results,open,search,page,findGroup,selectGroup,member,printButton,node,textNode,\n'
            '   urls,downloads,attempts,revoked,flush(){while(timers.length)timers.shift()();},setDownload(v){download=v;},')
    return harness


HARNESS=_locator_harness()+r"""
const SCHEMA="bantay-award-repeated-fingerprint-source-locator/v1";
const saves=e=>byClass(e,"source-locator-save"),fallbacks=e=>byClass(e,"source-locator-json");
const wraps=e=>byClass(e,"repeated-award-source-locator"),outputs=e=>byClass(e,"source-locator-output");
const bytes=loc=>JSON.stringify(loc,null,2)+"\n";
function locator(f,g,m,o){return {
 schema:SCHEMA,case_id:m.case_id,bid_reference:g.bid_reference,line_item_number:g.line_item_number,
 group_first_award_reference:g.members[0].award_reference,source_release:o.source_release,
 source_sha256:o.source_sha256,source_record_number:o.source_record_number,
 stage_provenance_sha256:f[B].provenance_sha256,stage_observation_sha256:f[B].observation_sha256,
 fields:expectedFields.slice()
};}
function expectedName(loc){
 return "bantay-award-repeated-fingerprint-"+loc.source_release+"-"+loc.source_sha256+
    "-row-"+loc.source_record_number+"-stage-"+loc.stage_observation_sha256.slice(0,12)+".json";
}
function noControls(e){
 assert(!saves(e).length&&!fallbacks(e).length&&!outputs(e).length&&!wraps(e).length);
}
function select(w,g,m=g.members[0]){
 w.search(m.case_id);const key=groupKey(g);
 while(!w.findGroup(key))w.page("group","next");
 w.selectGroup(key);
}
function checkFallback(box,loc){
 const field=only(fallbacks(box),"one local read-only fallback");
 assert.equal(field.tag,"textarea");assert.equal(field.readOnly,true);assert.equal(field.spellcheck,false);assert.equal(field.rows,6);
 assert.equal(field.value,bytes(loc));assert.equal(field.textContent,"");
 const label=field.getAttribute("aria-label");assert(label.includes(loc.source_release)&&label.includes(loc.source_sha256));
 return field;
}
function checkBytes(dl,loc){
 assert.equal(dl.type,"application/json");assert.equal(dl.name,expectedName(loc));
 assert(dl.name.length<255&&!/[\\/:*?"<>|]/.test(dl.name));
 assert.equal(dl.body,bytes(loc));
 const parsed=JSON.parse(dl.body);assert.deepEqual(Object.keys(parsed),Object.keys(loc));assert.deepEqual(parsed,loc);
 assert(Buffer.byteLength(dl.body,"utf8")<=16384);
 assert(/^[\x00-\x7f]*$/.test(dl.body));
 assert.doesNotMatch(dl.body,/PRIVATE_|Café|COMMON_LITERAL|https?:\/\/|raw_cells|dashboard_snapshot_id|model_inputs|source_path|notes|observed_at|awardee":|contract_amount_php":/i);
}
function anchorRows(w,g,m,page){
 verifyAnchors(w.detail(),m,page);
 const rows=citations(w.detail()).children,expected=m.observations.slice(20*page,20*(page+1));
 assert.equal(rows.length,expected.length);assert(rows.every(x=>x.tag==="li"));
 assert.equal(saves(w.detail()).length,expected.filter(o=>Buffer.byteLength(bytes(locator(w.data,g,m,o)),"utf8")<=16384).length);
 return rows.map((row,i)=>{
  const loc=locator(w.data,g,m,expected[i]),size=Buffer.byteLength(bytes(loc),"utf8");
  if(size>16384){
   assert(!saves(row).length&&!fallbacks(row).length&&!outputs(row).length);
   const box=only(wraps(row),"static oversized locator message");
   assert(box.textContent&&box.children.length===1&&box.children[0].tag==="p");
   return {row,loc,box};
  }
  const box=only(wraps(row),"one locator wrapper"),save=only(saves(box)),output=only(outputs(box));
  assert.equal(save.tag,"button");assert.equal(save.type,"button");assert.equal(save.textContent,"Save source locator");assert(!save.disabled);
  const label=save.getAttribute("aria-label");
  assert(label.includes(loc.source_release)&&label.includes(loc.source_sha256)&&label.includes(loc.source_record_number));
  assert(label.includes("Award")&&label.includes("Bid")&&label.toLowerCase().includes("line"));
  assert(label.length<800,"bounded accessible action label");
  if(m.award_reference.length<100){assert(label.includes(m.award_reference)&&label.includes(g.bid_reference)&&label.includes(g.members[0].award_reference));}
  return {row,box,save,output,loc};
 });
}
function download(w,entry){
 const count=w.downloads.length;entry.save.click();
 assert.equal(w.downloads.length,count+1);
 const dl=w.downloads.at(-1);checkBytes(dl,entry.loc);checkFallback(entry.box,entry.loc);
 return dl;
}
function prime(w,g,m=g.members[0],page=0){
 select(w,g,m);for(let i=0;i<page;i++)w.page("citation","next");
 return anchorRows(w,g,m,page);
}
function held(button){
 assert.equal(typeof button.onclick,"function");
 const cb=button.onclick;return ()=>cb({type:"click",target:button,currentTarget:button,isTrusted:true,preventDefault(){}});
}
function retired(entry){assert(entry.save.disabled);assert.equal(entry.output.textContent,"");assert(!entry.output.children.length);assert(!fallbacks(entry.box).length);}
const big=f=>f[F].leads.find(g=>g.members.length===24);
"""


def pretty(loc):
    return json.dumps(loc,ensure_ascii=True,indent=2)+"\n"


@unittest.skipUnless(NODE,"Node.js required for actual shipped dashboard callbacks")
class AwardRepeatedFingerprintLocatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp=tempfile.TemporaryDirectory(prefix="synthetic-repeated-award-locator-")
        cls.addClassCleanup(temp.cleanup)
        cls.root=Path(temp.name)
        cls.fixtures={}
        cls.stages={}
        cls.originals={}
        serial=0

        def original(rows,**kwargs):
            nonlocal serial
            serial+=1
            path=cls.root/("original-%03d.payload"%serial)
            path.write_bytes(raw_csv(rows,**kwargs))
            cls.originals[sha256(path)]=(path,rows)
            return path

        def stage(name,editions):
            path=cls.root/name
            official=path/"official"
            official.mkdir(parents=True)
            frames=[];files=[]
            for file,release in editions:
                frame,metadata=source_release(file,release,"https://synthetic.invalid/source")
                frames.append(frame);files.append(metadata)
            files.sort(key=lambda e:(e["release"],e["source_sha256"]))
            write_observations(official/OBSERVATIONS_FILE,pd.concat(frames,ignore_index=True),
                               COLUMNS.values(),files,number_id,date_from_source)
            write_json(official/"provenance.json",{"evidence_schema_version":1,"files":files})
            return path

        def payload(name,path):
            pins=publisher._award_repeated_fingerprint_input_pins(path)
            report=publisher._award_repeated_fingerprint_report(path)
            binding=publisher._award_repeated_fingerprint_binding(path,report,pins)
            data={FEATURE:report,BINDING:binding,"model_inputs":model_inputs(path,ROOT)}
            data["snapshot_id"]=hash_bytes(json_bytes(data).rstrip(b"\n")).hexdigest()
            cls.fixtures[name]=data
            cls.stages[name]=path
            return data

        q=record("610"," 00610 ",**{"Notice Title":'COMMON_LITERAL Café &amp; <img> "source"',
            "Award Title":"COMMON_AWARD &lt;literal&gt;","Quantity":"00100.00"})
        large=[dict(q,**{"Procuring Entity (PE)":"OTHER BUYER","Notice Title":"PRIVATE_NATIONAL_DECOY\r\nmultiline"})]
        large.extend(dict(q,**{REF:str(ref)}) for ref in range(611,634))
        large.extend(dict(q,**{REF:" 000610 " if i%2 else "00610"}) for i in range(24))
        large.append(tender_only(q))
        other=dict(q,**{REF:"650","Awardee Organization Name":"PRIVATE_OTHER_GROUP_SUPPLIER"})
        large.extend((other,dict(other,**{REF:"651"})))
        large.extend((line_two(q,"660"),line_two(q,"661")))
        large.append(tender_only(record("660","0",**{"Notice Title":"PRIVATE_SAME_NUMBER_TENDER"})))
        orig=original(large,bom=True,cp1252_rows=(3,25,41))
        cls.large_digest=sha256(orig)
        editions=[(orig,"2026Q4"),(orig,"2027Q1")]
        for i in range(21):
            other_file=original([dict(q,**{"Procuring Entity (PE)":"OTHER BUYER",
                                  "Notice Title":"PRIVATE_OUTSIDE_"+str(i)}),
                                  dict(q,**{REF:"000610"}),dict(q,**{REF:str(700+i)})])
            editions.append((other_file,"2026Q4"))
        lf=stage("lf",editions)
        crlf=Path(shutil.copytree(lf,cls.root/"crlf"))
        for file in ("provenance.json",OBSERVATIONS_FILE):
            p=crlf/"official"/file
            p.write_bytes(p.read_bytes().replace(b"\n",b"\r\n"))
        main=payload("main",crlf)
        other_stage=payload("lf",lf)
        assert main[FEATURE]==other_stage[FEATURE]
        assert main[BINDING]["provenance_sha256"]!=main[BINDING]["model_provenance_text_sha256"]
        assert main[BINDING]["observation_sha256"]!=main[BINDING]["model_observation_text_sha256"]
        assert main[BINDING]["model_provenance_text_sha256"]==other_stage[BINDING]["model_provenance_text_sha256"]
        assert main[BINDING]["model_observation_text_sha256"]==other_stage[BINDING]["model_observation_text_sha256"]
        matches=[g for g in main[FEATURE]["leads"] if any(m["award_reference"]=="610" for m in g["members"])]
        assert len(matches)==22 and len(main[FEATURE]["leads"])==24
        group,=[g for g in matches if len(g["members"])==24]
        assert len(group["members"][0]["observations"])==48
        a=record("87601","00087611",**{"Award Title":"Literal Café &amp; value"})
        fields=[HEADER_ALIASES.get(h,h) for h in COLUMNS if h!="Calendar Type"]
        known=original([a,dict(a,**{REF:"87612"})],headings=fields,delimiter="\t",bom=True,cp1252_rows=(2,))
        payload("optional",stage("optional",[(known,"2027Q1"),(known,"2027Q2")]))
        zero=original([record("87501","87511")])
        payload("zero",stage("zero",[(zero,"2026Q4")]))
        unassessed=original([record("87501","87511",**{"Award Notice Status":"Cancel"}),
                            record("87501","87512",**{"Award Notice Status":"Cancel"})])
        payload("unassessed",stage("unassessed",[(unassessed,"2026Q4")]))

        # True giant literal source IDs, not synthetic UI report tampering.
        # Choose two different positive canonical Award references such that
        # one exact ASCII pretty JSON locator is 16 KiB, the other one byte
        # too large, with the same digest/Bid/line and first group member.
        def size(bid,line,first,selected):
            loc={"schema":SCHEMA,"case_id":"philgeps:award:"+selected,"bid_reference":bid,
                 "line_item_number":line,"group_first_award_reference":first,"source_release":"2026Q4",
                 "source_sha256":"a"*64,"source_record_number":"1",
                 "stage_provenance_sha256":"b"*64,"stage_observation_sha256":"c"*64,"fields":FIELDS}
            return len(pretty(loc).encode("utf-8"))
        bid="8"*3800;line="7"*3800
        extra=LIMIT-size(bid,line,"9","9")
        if extra%2:line+="7";extra-=1
        first="9"*(1+extra//2)
        second="1"+"0"*len(first)
        assert max(map(len,(bid,line,first,second)))<4300
        assert size(bid,line,first,first)==LIMIT and size(bid,line,first,second)==LIMIT+1
        a=record(bid,first,line,**{"Notice Title":"Huge literal ID context","Solicitation No.":"HUGE-SYN"})
        huge=original([a,dict(a,**{REF:second})])
        data=payload("huge",stage("huge",[(huge,"2026Q4")]))
        assert [m["award_reference"] for m in data[FEATURE]["leads"][0]["members"]]==[first,second]

    def js(self,body):
        program=("const fixtures="+json.dumps(self.fixtures,ensure_ascii=True)+";\nconst expectedFields="+
                 json.dumps(FIELDS)+";\n"+HARNESS+body)
        proc=subprocess.run([NODE,"-",str(ROOT/"dashboard_template.html")],input=program,cwd=ROOT,
                            encoding="utf-8",capture_output=True,timeout=90)
        self.assertEqual(proc.returncode,0,proc.stderr)
        return proc.stdout

    def test_every_visible_citation_download_exact_metadata_replays_original_21_cells(self):
        downloads=json.loads(self.js(r"""
const items=[];
function collect(name,g,m,page,w,cliIndexes=[]){
 const entries=anchorRows(w,g,m,page);
 for(const [i,entry] of entries.entries()){
  assert(entry.save,"all ordinary visible citations are downloadable");
  const dl=download(w,entry);items.push({name,dl,cli:cliIndexes.includes(i)});
 }
}
const f=fixtures.main,w=world(f);w.open(true);
const g=big(f);const m=g.members[0];select(w,g,m);
assert.equal(saves(w.detail()).length,20);
for(let page=0;page<3;page++){
 if(page)w.page("citation","next");
 collect("main",g,m,page,w,[0]);printSelected(w,g,m,page);
}
// Exercise all 23 additional canonical group members, including the
// second member page. Every real visible alias anchor is replayed.
for(const [i,member] of g.members.slice(1).entries()){
 if(i===19)w.page("member","next");
 w.member(member.case_id);collect("main",g,member,0,w,i===22?[1]:[]);
}
for(const group of f[F].leads.filter(x=>x!==g)){
 for(const [i,member] of group.members.entries()){
  select(w,group,member);collect("main",group,member,0,w,
    i===0&&items.filter(x=>x.cli).length<7?[0]:[]);
 }
}
w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
assert.equal(new Set(items.map(x=>x.dl.name)).size,items.length);
// Same original digest, edition, row and visible values, different exact
// supplied stage byte archives; locator and filename must distinguish.
for(const name of ["lf","optional"]){
 const x=fixtures[name],z=world(x);z.open(true);
 const group=name==="lf"?big(x):x[F].leads[0], member=group.members[0];
 select(z,group,member);
 const entry=anchorRows(z,group,member,0)[0];
 items.push({name,dl:download(z,entry),cli:true});printSelected(z,group,member,0);
}
const selectedMain=items[0],selectedLF=items.find(i=>i.name==="lf");
const mainLoc=JSON.parse(selectedMain.dl.body),lfLoc=JSON.parse(selectedLF.dl.body);
for(const key of ["case_id","source_release","source_record_number","source_sha256"])assert.equal(mainLoc[key],lfLoc[key]);
assert.notEqual(mainLoc.stage_provenance_sha256,lfLoc.stage_provenance_sha256);
assert.notEqual(mainLoc.stage_observation_sha256,lfLoc.stage_observation_sha256);
assert.notEqual(selectedMain.dl.name,selectedLF.dl.name);
assert.notEqual(mainLoc.stage_observation_sha256,f[B].model_observation_text_sha256);
assert.notEqual(mainLoc.stage_provenance_sha256,f[B].model_provenance_text_sha256);
process.stdout.write(JSON.stringify(items));
"""))
        n_expected=sum(len(m["observations"]) for g in self.fixtures["main"][FEATURE]["leads"] for m in g["members"])
        self.assertEqual(len(downloads),n_expected+2)
        checked_cli=0
        for i,item in enumerate(downloads):
            name=item["name"];dl=item["dl"];loc=json.loads(dl["body"])
            self.assertEqual(list(loc),["schema","case_id","bid_reference","line_item_number",
                "group_first_award_reference","source_release","source_sha256","source_record_number",
                "stage_provenance_sha256","stage_observation_sha256","fields"])
            self.assertEqual(loc["fields"],FIELDS)
            original,raw=self.originals[loc["source_sha256"]]
            expected={"schema_version":1,"status":"matched","cells":cells(raw[int(loc["source_record_number"])-1])}
            request=self.root/("download-%03d.json"%i)
            request.write_bytes(dl["body"].encode("utf-8"))
            result=verify_award_repeated_fingerprint_source_row(self.stages[name],original,request)
            self.assertEqual(result,expected)
            self.assertEqual(list(result["cells"]),FIELDS)
            if item["cli"]:
                checked_cli+=1
                command=[sys.executable,"-B",str(ROOT/"tools"/"verify_award_repeated_fingerprint_source_row.py"),
                         "--stage-dir",str(self.stages[name]),"--source-file",str(original),"--locator-file",str(request)]
                proc=subprocess.run(command,cwd=ROOT,capture_output=True,encoding="utf-8",timeout=60)
                self.assertEqual(proc.returncode,0,proc.stderr)
                self.assertEqual(proc.stderr,"")
                self.assertEqual(json.loads(proc.stdout),expected)
        self.assertGreaterEqual(checked_cli,8)
        # Wrong normalized pin, another physical digest and wrong raw stage
        # cannot substitute for the exact downloaded original.
        first=json.loads(downloads[0]["dl"]["body"]);req=self.root/"wrong.json"
        original,_=self.originals[first["source_sha256"]]
        for loc,stage,wrong_source in (
            ({**first,"stage_observation_sha256":self.fixtures["main"][BINDING]["model_observation_text_sha256"]},self.stages["main"],original),
            (first,self.stages["lf"],original),
            (first,self.stages["main"],next(path for digest,(path,_) in self.originals.items() if digest!=first["source_sha256"])),
        ):
            req.write_text(pretty(loc),encoding="utf-8")
            self.assertEqual(verify_award_repeated_fingerprint_source_row(stage,wrong_source,req),
                             {"schema_version":1,"status":"mismatch"})
        req.write_bytes(downloads[0]["dl"]["body"].encode("utf-8"))
        proc=subprocess.run([sys.executable,"-B",str(ROOT/"tools"/"verify_award_repeated_fingerprint_source_row.py"),
              "--stage-dir",str(self.stages["lf"]),"--source-file",str(original),"--locator-file",str(req)],
              cwd=ROOT,capture_output=True,encoding="utf-8",timeout=60)
        self.assertEqual(proc.returncode,1,proc.stderr)
        self.assertEqual(proc.stderr,"");self.assertEqual(json.loads(proc.stdout),{"schema_version":1,"status":"mismatch"})

    def test_exact_16kib_and_one_byte_over_never_truncates_role_or_print(self):
        dl=json.loads(self.js(r"""
const f=fixtures.huge,w=world(f);w.open(true);
const g=f[F].leads[0],first=g.members[0],second=g.members[1];
const a=prime(w,g,first)[0];assert.equal(Buffer.byteLength(bytes(a.loc),"utf8"),16384);
assert(a.save);const dl=download(w,a);assert.equal(Buffer.byteLength(dl.body,"utf8"),16384);
printSelected(w,g,first,0);
w.member(second.case_id);
const b=anchorRows(w,g,second,0)[0];assert.equal(Buffer.byteLength(bytes(b.loc),"utf8"),16385);
assert(!b.save&&!saves(b.row).length&&!fallbacks(b.row).length&&!outputs(b.row).length);
assert.equal(w.downloads.length,1);
assert(w.detail().textContent.includes(second.case_id));printSelected(w,g,second,0);
process.stdout.write(JSON.stringify(dl));
"""))
        raw=dl["body"].encode("utf-8")
        self.assertEqual(len(raw),LIMIT)
        request=self.root/"boundary.json";request.write_bytes(raw)
        loc=json.loads(raw);original,rows=self.originals[loc["source_sha256"]]
        command=[sys.executable,"-B",str(ROOT/"tools"/"verify_award_repeated_fingerprint_source_row.py"),
                 "--stage-dir",str(self.stages["huge"]),"--source-file",str(original),"--locator-file",str(request)]
        proc=subprocess.run(command,cwd=ROOT,capture_output=True,encoding="utf-8",timeout=60)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertEqual(json.loads(proc.stdout),{"schema_version":1,"status":"matched","cells":cells(rows[0])})

    def test_denied_or_successful_download_read_only_fallback_does_not_poison_print(self):
        self.js(r"""
for(const mode of ["ok","blocked","unsupported"]){
 const w=world(fixtures.main,{download:mode});w.open(true);
 const g=big(w.data),m=g.members[0],entries=prime(w,g,m);
 printSelected(w,g,m,0);assert(!fallbacks(w.detail()).length);
 for(const entry of entries.slice(0,3)){
  const before=w.downloads.length,attempts=w.attempts.length;
  entry.save.click();assert.equal(w.downloads.length,before+(mode==="ok"?1:0));
  assert.equal(w.attempts.length,attempts+(mode==="unsupported"?0:1));
  checkFallback(entry.box,entry.loc);
  if(mode==="ok")checkBytes(w.downloads.at(-1),entry.loc);
  printSelected(w,g,m,0);
 }
 // Explicit repeated click still uses the current page's exact metadata,
 // not a stored user draft or a previous sibling/alias.
 const first=entries[0];w.setDownload("ok");download(w,first);download(w,first);printSelected(w,g,m,0);
 neutral(w);w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
}
""")

    def test_retired_page_callbacks_clear_disable_only_their_own_old_outputs(self):
        self.js(r"""
const transitions=["member","member-page","citation-page","search","back","tab","disclosure","render"];
for(const why of transitions){
 const w=world(fixtures.main,{download:"blocked"});w.open(true);
 const g=big(w.data),m=g.members[0],old=prime(w,g,m)[0];
 old.save.click();checkFallback(old.box,old.loc);const clickOld=held(old.save);
 let selected=m,page=0;
 if(why==="member"){selected=g.members[1];w.member(selected.case_id);}
 if(why==="member-page")w.page("member","next");
 if(why==="citation-page"){page=1;w.page("citation","next");}
 if(why==="search"){w.search(m.case_id);select(w,g,m);}
 if(why==="back"){only(byClass(w.detail(),"repeated-award-back")).click();select(w,g,m);}
 if(why==="tab"){w.tab(1);w.tab(0);w.open(true);select(w,g,m);}
 if(why==="disclosure"){w.open(false);w.open(true);select(w,g,m);}
 if(why==="render"){w.render();w.open(true);select(w,g,m);}
 retired(old);
 const fresh=anchorRows(w,g,selected,page)[0];assert.notEqual(fresh.save,old.save);
 w.setDownload("ok");download(w,fresh);const before=w.downloads.length,tries=w.attempts.length;
 const textarea=checkFallback(fresh.box,fresh.loc);
 clickOld();assert.equal(w.downloads.length,before,why);assert.equal(w.attempts.length,tries,why);
 retired(old);assert.equal(checkFallback(fresh.box,fresh.loc),textarea);assert(!fresh.save.disabled);
 printSelected(w,g,selected,page);
}
""")

    def test_stale_static_dom_and_owner_mutations_fail_closed_even_with_valid_fallback(self):
        self.js(r"""
const variants={
 snapshot:w=>w.data.snapshot_id="f".repeat(64),
 report:w=>w.data[F]=clone(w.data[F]),
 binding:w=>w.data[B]=clone(w.data[B]),
 model:w=>w.data.model_inputs=clone(w.data.model_inputs),
 modelPins:w=>w.data.model_inputs.data["official/source_observations.jsonl"]="f".repeat(64),
 modelCode:w=>w.data.model_inputs.scoring_code["integration.py"]="f".repeat(64),
 rawCell:w=>fields(w.detail()).children[1].textContent+=" changed",
 rawLabel:w=>fields(w.detail()).children[0].textContent+=" changed",
 detached:(w,e)=>e.save.remove(),
 replaced:(w,e)=>{e.save.remove();e.box.append(w.node("button","Save source locator","source-locator-save"));},
 moved:(w,e)=>{e.row.append(e.save);},
 buttonType:(w,e)=>e.save.type="submit",
 buttonText:(w,e)=>e.save.textContent="different",
 buttonAria:(w,e)=>e.save.setAttribute("aria-label","different"),
 buttonHandler:(w,e)=>e.save.onclick=()=>{},
 hidden:(w,e)=>e.row.hidden=true,
 hiddenPanel:w=>w.root().hidden=true,
 hiddenAria:(w,e)=>e.box.setAttribute("aria-hidden","true"),
 style:(w,e)=>e.save.setAttribute("style","display:none"),
 directAnchorText:(w,e)=>e.row.append(w.textNode("unregistered direct source text")),
 directGroupText:(w,e)=>e.box.append(w.textNode("unregistered direct control text")),
 extraElement:(w,e)=>e.box.append(w.node("p","unregistered")),
 sourceCell:(w,e)=>{const t=all(e.row).find(n=>n.tag==="p"&&n.textContent==="Source SHA-256: "+e.loc.source_sha256);assert(t);t.textContent="Source SHA-256: "+"0".repeat(64);},
 help:w=>{const h=all(w.detail()).find(n=>n.tag==="p"&&n.textContent.startsWith("Save the metadata-only locator"));assert(h);h.textContent+=" tampered";},
 outputExtra:(w,e)=>e.output.append(w.node("p","injected extra output")),
 outputText:(w,e)=>e.output.append(w.textNode("injected direct output text")),
 fallbackValue:(w,e)=>checkFallback(e.box,e.loc).value+="x",
 fallbackReadonly:(w,e)=>checkFallback(e.box,e.loc).readOnly=false,
 fallbackRows:(w,e)=>checkFallback(e.box,e.loc).rows=7,
 fallbackSpell:(w,e)=>checkFallback(e.box,e.loc).spellcheck=true,
 fallbackAria:(w,e)=>checkFallback(e.box,e.loc).setAttribute("aria-label","changed"),
 fallbackText:(w,e)=>checkFallback(e.box,e.loc).append(w.textNode("injected textarea content")),
 fallbackIdentity:(w,e)=>{const old=checkFallback(e.box,e.loc),label=old.parentElement,copy=w.node("textarea","","source-locator-json");
   copy.value=old.value;copy.readOnly=old.readOnly;copy.rows=old.rows;copy.spellcheck=old.spellcheck;copy.setAttribute("aria-label",old.getAttribute("aria-label"));old.remove();label.append(copy);}
};
for(const [why,tamper] of Object.entries(variants)){
 const w=world(fixtures.main,{download:"blocked"});w.open(true);
 const g=big(w.data),m=g.members[0],old=prime(w,g,m)[0];
 old.save.click();checkFallback(old.box,old.loc);const clickOld=held(old.save);
 w.printButton().click();assert.equal(w.prints(),1);
 tamper(w,old);
 const n=w.before();assert(!byClass(n,"repeated-award-fields").length,why);noControls(n);w.after();
 const tries=w.attempts.length,dl=w.downloads.length;w.setDownload("ok");clickOld();
 assert.equal(w.downloads.length,dl,why);assert.equal(w.attempts.length,tries,why);
 retired(old);assert.equal(w.prints(),1);
}
""")

    def test_default_demo_missing_malformed_or_nonlead_has_no_new_controls(self):
        self.js(r"""
const f=fixtures.main;
const bare=clone(f);delete bare[F];delete bare[B];
const bad=clone(f);bad[B].provenance_sha256="invalid";
const mismatched=clone(f);mismatched[B].model_observation_text_sha256="f".repeat(64);
const orphan=clone(f);delete orphan[B];
for(const [payload,demo] of [[bare,false],[f,true],[bad,false],[mismatched,false],[orphan,false],
                            [fixtures.zero,false],[fixtures.unassessed,false]]){
 const w=world(payload,{demo});w.open(true);w.search("610");
 noControls(w.root());assert(!groups(w).length);assert(!w.downloads.length&&!w.attempts.length);neutral(w);
}
const w=world(f);w.open(true);assert(groups(w).length);noControls(w.root());
for(const token of ["philgeps:tender:610","660000","philgeps:award:61","0","invalid"]){
 w.search(token);noControls(w.root());assert(!groups(w).length);neutral(w);
}
""")


if __name__=="__main__":
    unittest.main()
