"""Private Award Item Budget source-only review UI: exact roles and safe print.

All staged extracts are synthetic and built through the actual source importer,
observation writer, strict report and publisher binding. The connected DOM
runs the shipped reader/renderer and source print lifecycle with native-style
direct text nodes. No model scoring, external access or review store.
"""
from hashlib import sha256 as hash_bytes
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import pandas as pd

import publish_dashboard as publisher
from release_bundle import json_bytes, model_inputs
from refresh_official import COLUMNS, HEADER_ALIASES, source_release, number_id, date_from_source
from source_observations import OBSERVATIONS_FILE, sha256, write_json, write_observations
import test_refresh_official as staging
from test_award_line_item_budget_audit import candidate, support, other_award, ABC, ITEM, AMOUNT
from test_award_repeated_fingerprint_audit import record, tender_only, CORE, REF, LINE
from test_award_repeated_fingerprint_view import ROOT, NODE
from test_award_repeated_fingerprint_locator import _locator_harness as _connected_source_harness

FEATURE="award_line_item_budget_audit"
BINDING="award_line_item_budget_binding"
PANEL="awardLineItemBudgetAudit"
STATUS="recorded_award_above_item_budget_within_notice_abc"
PRIVATE="PRIVATE_NON_SELECTED_SOURCE"


def _harness():
    # Reuse the native-like connected text/element DOM from the prior
    # source-only repetition panel, without its assertions or locator tests.
    # Merely viewing this panel must not use local Blob/download transport.
    h=_connected_source_harness().split("const groups=w=>",1)[0]
    def replace(a,b):
        nonlocal h
        assert h.count(a)==1,a
        h=h.replace(a,b)
    replace('const F="award_repeated_fingerprint_audit",B="award_repeated_fingerprint_binding",p="awardRepeatedFingerprintAudit"',
            'const F="award_line_item_budget_audit",B="award_line_item_budget_binding",p="awardLineItemBudgetAudit"')
    replace('const groupKey=l=>[l.source_sha256,l.bid_reference,l.line_item_number,l.members[0].award_reference].join("|");',
            'const groupKey=l=>l.case_id+"|"+l.source_sha256;')
    h=h.replace("renderAwardRepeatedFingerprintAudit()","renderAwardLineItemBudgetAudit()")
    replace('readAwardRepeatedFingerprint(packet.award_repeated_fingerprint_audit,packet.award_repeated_fingerprint_binding,packet.model_inputs)',
            'readAwardLineItemBudgetAudit(packet.award_line_item_budget_audit,packet.award_line_item_budget_binding,packet.model_inputs)')
    replace('byClass(root(),"repeated-award-page")','byClass(root(),"award-line-budget-page")')
    replace('byClass(results(),"repeated-award-group").find(x=>x.dataset.groupKey===key)',
            'byClass(results(),"award-line-budget-occurrence").find(x=>x.dataset.selectionKey===key)')
    # The new occurrence corresponds to one typed Award and one digest, not
    # the old repeated-reference group's sibling member selector.
    replace(' function member(caseId){const b=byClass(detail(),"repeated-award-member").find(x=>x.dataset.caseId===caseId);assert(b,"visible member "+caseId);b.click();return b;}','')
    replace('findGroup,selectGroup,member,printButton','findGroup,selectGroup,printButton')
    return h


HARNESS=_harness()+r"""
const occurrences=w=>byClass(w.results(),"award-line-budget-occurrence");
const fields=e=>only(byClass(e,"award-line-budget-fields"),"one selected raw-cell list");
const citations=e=>only(byClass(e,"award-line-budget-citations"),"one selected anchor list");
const delta=e=>only(byClass(e,"award-line-budget-difference"),"exact derived comparison gap");
const forbiddenTransport=e=>all(e).some(x=>cls(x,"source-locator-json")||x.tag==="textarea"||
 (x.tag==="a"&&(/^https?:/i.test(x.href||x.getAttribute("href")||"")||x.download)));
const forbidden=e=>forbiddenTransport(e)||all(e).some(x=>cls(x,"source-locator-save")||
 cls(x,"source-locator-output")||cls(x,"award-line-budget-source-locator"));
function exactLocatorControls(e,enabled){
 const rows=citations(e).children;
 for(const c of ["award-line-budget-source-locator","source-locator-save","source-locator-output"])
  assert.equal(byClass(e,c).length,rows.length,"one registered control set per visible selected citation");
 for(const row of rows){
  const box=only(byClass(row,"award-line-budget-source-locator"),"one citation locator wrapper");
  assert.equal(row.children.length,6);assert.equal(row.children[5],box);
  const save=only(byClass(box,"source-locator-save"),"one explicit Save");
  const output=only(byClass(box,"source-locator-output"),"one output");
  assert.equal(save.type,"button");assert.equal(save.textContent,"Save source locator");
  if(enabled)assert(!save.disabled,"current eligible citation enabled");
  assert.equal(output.textContent,"");assert(!output.children.length,"no unsolicited fallback");
 }
 assert(!forbiddenTransport(e));
}
const noPrivateTransport=w=>{
 assert(!w.downloads.length&&!w.urls.size&&!w.attempts.length);
 // Before the explicit Save action no raw fallback, local download, notes
 // or external link may appear. Only registered citation controls can be
 // present; a stale DOM/owner can disable those controls.
 const e=w.root();
 if(byClass(e,"award-line-budget-source-locator").length)exactLocatorControls(e,false);
 else assert(!forbidden(e),"no locator, worksheet, notes or external link");
};
function select(w,l){
 w.search(l.case_id);const key=groupKey(l);
 while(!w.findGroup(key))w.page("occurrence","next");
 w.selectGroup(key);
}
function exactMoney(cents){
 const padded=cents.padStart(3,"0");
 const whole=padded.slice(0,-2).replace(/\B(?=(\d{3})+(?!\d))/g,",");
 return whole+"."+padded.slice(-2);
}
function exactCells(e,l,payload){
 const dl=fields(e);
 assert.equal(dl.children.length,40);
 assert(dl.children.every((n,i)=>n.tag===(i%2?"dd":"dt")));
 const got=dl.children.filter(x=>x.tag==="dd").map(x=>x.textContent);
 assert.deepEqual(got,expectedFields.map(k=>l.raw_cells[k]),"every decoded source literal; never normalised by display");
 const labels=dl.children.filter(x=>x.tag==="dt").map(x=>x.textContent);
 assert.match(labels[8],/approved budget.*(?:notice|ABC)/i);
 assert.match(labels[11],/quantity.*(?:notice|item).*requirement/i);
 assert.match(labels[13],/item budget/i);
 assert.match(labels[18],/contract amount/i);
 const amounts=only(byClass(e,"award-line-budget-amounts"),"separate exact recorded amount summary");
 assert.equal(amounts.children.length,6);
 assert(amounts.children.every((n,i)=>n.tag===(i%2?"dd":"dt")));
 const roleLabels=amounts.children.filter(x=>x.tag==="dt").map(x=>x.textContent);
 assert.deepEqual(roleLabels,["Item Budget (recorded line budget; not a verified governing allocation)",
   "Contract Amount (recorded Award amount; not a payment)","Approved Budget of the Contract (recorded notice ABC)"]);
 const exactThree=["item_budget_centavos","contract_amount_centavos","approved_budget_centavos"].map(k=>exactMoney(l[k]));
 const formattedThree=amounts.children.filter(x=>x.tag==="dd").map(x=>x.textContent);
 assert.deepEqual(formattedThree.map(s=>s.replace(/^PHP\s+/,"")),exactThree,"exact positive centavo roles, no rounding or quantity calculation");
 const gap=delta(e),formatted=exactMoney(l.difference_centavos);
 assert.equal(gap.textContent,"Recorded difference (Contract Amount minus Item Budget): PHP "+formatted);
 assert(!/NaN|Infinity|\be[+-]\d+/i.test(gap.textContent));
 const s=e.textContent;
 for(const v of [l.case_id,l.bid_reference,l.line_item_number,l.source_sha256,
                 payload[B].provenance_sha256,payload[B].observation_sha256])assert(s.includes(v));
 assert(s.includes(l.other_recorded_budgeted_line_count+" other recorded distinct numbered lines have coherent positive Item Budgets in this file/Bid context. This is a count only; their raw cells and anchors are not supplied by this report. It does not establish separate approved allocations, complete schedules or actual obligations."));
 assert(s.includes("not clearance")||/not cleared/i.test(s));
 assert(!s.includes("PRIVATE_OPTIONAL_DELIVERY_SITE"));
 assert(!s.includes("PRIVATE_NON_SELECTED_SOURCE"));
 for(const marker of ["PRIVATE_OTHER_LINE_SOURCE_NOT_SELECTED-1","PRIVATE_OTHER_LINE_SOURCE_NOT_SELECTED-2",
                       "PRIVATE_OTHER_LINE_SOURCE_NOT_SELECTED-3"])
   if(!Object.values(l.raw_cells).some(v=>v.includes(marker)))assert(!s.includes(marker),"no unselected line literal");
 if(!Object.values(l.raw_cells).some(v=>v.includes("PRIVATE_OTHER_LINE_SOURCE_NOT_SELECTED")))
   assert(!s.includes("PRIVATE_OTHER_LINE_SOURCE_NOT_SELECTED"));
 assert(!all(e).some(n=>n.tag==="img"||n.tag==="script"));
 if(e.id==="printDossier")assert(!forbidden(e),"print has no locator or fallback");
 else exactLocatorControls(e,true);
}
function exactAnchors(e,l,page){
 const list=citations(e),rows=list.children,expected=l.observations.slice(page*20,(page+1)*20);
 assert.equal(rows.length,expected.length);
 for(const [i,o] of expected.entries()){
  const row=rows[i];assert.equal(row.tag,"li");
  assert.equal(row.children.length,e.id==="printDossier"?5:6);
  const raw=row.children.slice(0,5);
  assert.deepEqual(raw.map(n=>n.tag),["strong","p","p","p","p"]);
  assert.deepEqual(raw.map(n=>n.textContent),[
   "Edition "+o.source_release+" · Logical CSV data row "+o.source_record_number+" (header excluded)",
   "Source SHA-256: "+o.source_sha256,"Raw Award Reference No.:",o.raw_award_reference,
   "Imported observation: "+(o.observed_at===null?"not recorded":o.observed_at)
  ],"all five original anchors; the raw Award reference is never canonicalized");
  if(e.id!=="printDossier")assert(cls(row.children[5],"award-line-budget-source-locator"));
  else assert(!forbidden(row));
 }
}
function neutral(w){
 const n=w.before();assert(!byClass(n,"award-line-budget-fields").length&&!byClass(n,"award-line-budget-difference").length);
 assert(!n.textContent.includes("philgeps:award:"));assert(!forbidden(n));w.after();
}
function printSelected(w,l,page){
 const n=w.prints();w.printButton().click();assert.equal(w.prints(),n+1);
 const paper=w.before();exactCells(paper,l,w.data);exactAnchors(paper,l,page);
 for(const r of w.data[F].leads){
  if(r.source_sha256!==l.source_sha256)assert(!paper.textContent.includes(r.source_sha256),"no other physical digest");
  if(r.case_id!==l.case_id)assert(!paper.textContent.includes(r.case_id),"no other typed Award");
 }
 const shown=Math.min(20,l.observations.length-page*20),omitted=l.observations.length-shown;
 assert(paper.textContent.includes("This print includes only the selected Award’s "+shown+" citations out of "+l.observations.length+" in this digest. "+
   omitted+" other citations for this occurrence are omitted; no other digest, Award or numbered line is included."));
 assert(!all(paper).some(x=>x.tag==="button")&&!forbidden(paper));w.after();return paper;
}
const main=fixtures.main;
const selected=main[F].leads.find(l=>l.source_sha256===largeDigest&&l.award_reference==="88201");
"""


@unittest.skipUnless(NODE,"Node.js required for shipped private source-only dashboard")
class AwardLineItemBudgetViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp=tempfile.TemporaryDirectory(prefix="synthetic-award-item-budget-view-")
        cls.addClassCleanup(temp.cleanup)
        cls.root=Path(temp.name);cls.fixtures={};cls.stages={};serial=0

        def original(rows,headings=None):
            nonlocal serial
            serial+=1;path=cls.root/("original-%03d.csv"%serial)
            headings=list(COLUMNS if headings is None else headings)
            reverse={alias:field for field,alias in HEADER_ALIASES.items()}
            material=[{h:r.get(reverse.get(h,h),"") for h in headings} for r in rows]
            return staging.csv_file(path,headings,material)

        def stage(name,editions):
            path=cls.root/name;official=path/"official";official.mkdir(parents=True)
            frames=[];meta=[]
            for file,release in editions:
                frame,entry=source_release(file,release,"https://synthetic.invalid/source")
                frames.append(frame);meta.append(entry)
            meta.sort(key=lambda e:(e["release"],e["source_sha256"]))
            write_observations(official/OBSERVATIONS_FILE,pd.concat(frames,ignore_index=True),
                               COLUMNS.values(),meta,number_id,date_from_source)
            write_json(official/"provenance.json",{"evidence_schema_version":1,"files":meta})
            return path

        def payload(name,path):
            pins=publisher._award_line_item_budget_input_pins(path)
            report=publisher._award_line_item_budget_report(path)
            binding=publisher._award_line_item_budget_binding(path,report,pins)
            data={FEATURE:report,BINDING:binding,"model_inputs":model_inputs(path,ROOT)}
            data["snapshot_id"]=hash_bytes(json_bytes(data).rstrip(b"\n")).hexdigest()
            cls.fixtures[name]=data;cls.stages[name]=path
            return data

        # The synthetic narrow relation does NOT establish that the contract
        # covers only this row's numbered Item. Its recorded quantity is not
        # awarded quantity, and other line budgets are not summed.
        p=candidate("00088002"," 00088201 ",**{ITEM:"001200.0",AMOUNT:" ₱\t1,200.01 ",ABC:"1,200.01",
            "Quantity":"1000","Notice Title":'SELECTED_SOURCE Café &amp; <img> "quoted"',
            "Award Title":"Literal award &lt;cell&gt;"})
        q=other_award(p,"88202",line="1",amount=p[AMOUNT],**{
            "Award Title":"HYPOTHETICAL_WHOLE_LOT_CONTEXT_UNVERIFIED", "Awardee Organization Name":"Separate fictional supplier"})
        collision=candidate("88100","88002",**{"Notice Title":"SAME_NUMBER_OTHER_AWARD"})
        # 24 physical selected anchors repeated in two distinct aliases,
        # plus another independently recorded Award under the same line.
        rows=[dict(p,**{"Procuring Entity (PE)":"OTHER BUYER","Notice Title":PRIVATE+"\r\nnonbuyer multiline"})]
        rows.extend(dict(p,**{REF:" 00088201 " if i%2 else "88201"}) for i in range(24))
        rows.extend((q,support(p,budget=p[ABC]),tender_only(p,notice_only=True),collision,support(collision),
                     tender_only(record("88201","0",**{"Notice Title":"SAME_NUMBER_TENDER"}),notice_only=True)))
        a=original(rows);cls.large_digest=sha256(a)
        editions=[(a,"2026Q4"),(a,"2027Q1")]
        b=original([dict(p,**{REF:"00088201"}),support(p,budget=p[ABC]),support(p,line="3",budget="0.01")])
        editions.append((b,"2027Q2"));cls.other_digest=sha256(b)
        # Same exact typed Award and global stable raw fingerprint, many
        # physical containers; no cross-digest synthesis. A nonbuyer decoy
        # changes bytes only, without a new buyer occurrence.
        for i in range(20):
            file=original([dict(p,**{"Procuring Entity (PE)":"OTHER BUYER","Notice Title":PRIVATE+str(i)}),
                           dict(p,**{REF:"00088201"}),support(p,budget=p[ABC])])
            editions.append((file,"2026Q4"))
        insufficient=original([dict(p,**{REF:"88201"})])
        veto=original([p,support(p,budget="1,200.02")])
        editions.extend(((insufficient,"2028Q1"),(veto,"2028Q2")))
        lf=stage("normal-newlines",editions)
        crlf=Path(shutil.copytree(lf,cls.root/"raw-crlf"))
        for filename in ("provenance.json",OBSERVATIONS_FILE):
            path=crlf/"official"/filename;path.write_bytes(path.read_bytes().replace(b"\n",b"\r\n"))
        main=payload("main",crlf);normalized=payload("lf",lf)
        assert main[FEATURE]==normalized[FEATURE]
        for raw,model in (("provenance_sha256","model_provenance_text_sha256"),
                          ("observation_sha256","model_observation_text_sha256")):
            assert main[BINDING][raw]!=main[BINDING][model]
            assert main[BINDING][model]==normalized[BINDING][model]
        actual=main[FEATURE]
        selected=[l for l in actual["leads"] if l["award_reference"]=="88201"]
        assert len(selected)==22
        assert len(actual["leads"])==24
        large,=[l for l in selected if l["source_sha256"]==cls.large_digest]
        other,=[l for l in selected if l["source_sha256"]==cls.other_digest]
        assert len(large["observations"])==48 and large["other_recorded_budgeted_line_count"]==1
        assert other["other_recorded_budgeted_line_count"]==2
        c=actual["coverage"]
        # Hand-labelled actual fixture: 60 retained aliased rows + 3 second
        # physical rows + 40 other retained rows + 3 withheld-scope rows.
        # The same Award is assessed in a good digest yet withheld in 2.
        assert c=={"source_rows":106,"decoded_rows":106,"legacy_rows":0,"unusable_award_rows":31,
            "header_unattested_award_rows":0,"nonposted_award_rows":0,"unresolved_award_rows":0,
            "incomplete_fingerprint_award_rows":0,"complete_fingerprint_award_rows":75,
            "bound_awards":3,"ambiguous_awards":0,"assessed_awards":3,"unassessed_awards":0,
            "bound_digest_awards":26,"ambiguous_digest_awards":0,"unassessed_digest_awards":2,
            "assessed_digest_awards":24,"scope_veto_digest_awards":1,"insufficient_budgeted_lines_digest_awards":1,
            "at_or_below_item_budget_digest_awards":0,"above_notice_abc_digest_awards":0,
            "flagged_digest_awards":24,"flagged_awards":3,"flagged_bid_line_pairs":2,"flagged_tenders":2}
        assert [(o["source_release"],o["source_record_number"],o["raw_award_reference"])
                for o in large["observations"]]==[(release,str(n)," 00088201 " if (n-2)%2 else "88201")
                    for release in ("2026Q4","2027Q1") for n in range(2,26)]
        assert all(l["difference_centavos"]=="1" for l in selected)

        giant_n=4350
        huge_item="9"*giant_n+".99";huge_contract="1"+"0"*giant_n+".00"
        # Genuine importer-decoded giant literal monetary values and IDs,
        # not a UI-only mutated report or a float/Decimal approximation.
        giant=candidate("8"*66,"9"*65,**{LINE:"7"*80,ITEM:huge_item,AMOUNT:huge_contract,ABC:huge_contract,
            "Notice Title":"HUGE_EXACT_SOURCE","Solicitation No.":"HUGE-SYN"})
        giant_source=original([giant,support(giant,line="8",budget="0.01")])
        payload("huge",stage("huge",[(giant_source,"2026Q4")]))

        z=candidate("20001","20101",**{AMOUNT:"20,000.00"})
        zero=original([z,support(z)])
        z2=candidate("20002","20102",**{AMOUNT:"100,000.01"})
        above=original([z2,support(z2)])
        payload("zero",stage("zero",[(zero,"2026Q4"),(above,"2027Q1")]))
        u=candidate("20003","20103")
        unavailable=original([u])
        payload("unassessed",stage("unassessed",[(unavailable,"2026Q4")]))
        bad_scope=original([u,support(u,budget="")])
        payload("veto",stage("veto",[(bad_scope,"2026Q4")]))

        p2=candidate("21001","21101")
        alias_headings=[HEADER_ALIASES.get(h,h) for h in COLUMNS if h!="Calendar Type"]
        known=original([p2,support(p2)],alias_headings)
        payload("optional",stage("optional",[(known,"2027Q1"),(known,"2027Q2")]))

        # Valid disjoint Bid scope capacity minimum: each lead has one
        # separate recorded line; no phantom extra row can be borrowed.
        s1=candidate("22001","22101");s2=candidate("22002","22102")
        capacity=original([s1,support(s1),s2,support(s2)])
        payload("capacity",stage("capacity",[(capacity,"2026Q4")]))
        overlap=original([s1,other_award(s1,"22103")])
        payload("overlap",stage("overlap",[(overlap,"2026Q4")]))
        # The separately recorded support can itself be an assessed nonlead
        # Award. Necessary owner and line-support capacity minima overlap.
        oc=cls.fixtures["overlap"][FEATURE]["coverage"]
        assert oc["bound_awards"]==2 and oc["assessed_digest_awards"]==2 and oc["flagged_digest_awards"]==1
        # Both displayed lines may support each other's recorded budgeted
        # context. A distinct, complete Cancel-labelled row can support line
        # scope without itself being assessed or treated as a current award.
        multi=original([s1,other_award(s1,"22104",amount="80,000.00")])
        payload("multiline",stage("multiline",[(multi,"2026Q4")]))
        nonposted=original([s1,other_award(s1,"22103",**{"Award Notice Status":"Cancel"})])
        payload("nonposted",stage("nonposted",[(nonposted,"2026Q4")]))
        unknown=candidate("22301","22401")
        unknown_file=original([unknown,support(unknown)],[*COLUMNS,"Unmapped heading"])
        payload("partial_header",stage("partial-header",[(capacity,"2026Q4"),(unknown_file,"2027Q1")]))

        f=staging.RefreshSnapshotTests();f.setUp();cls.addClassCleanup(f.doCleanups)
        base=f.fixture_base()
        src=f.source("actual-full-refresh.csv",p2,support(p2))
        full,_=f.stage(base,src,"full-refresh","2026Q4")
        payload("legacy",full)

    def js(self,body):
        program=("const fixtures="+json.dumps(self.fixtures,ensure_ascii=True)+";\nconst largeDigest="+
                 json.dumps(self.large_digest)+";\nconst otherDigest="+json.dumps(self.other_digest)+
                 ";\nconst expectedFields="+json.dumps(list(CORE))+";\n"+HARNESS+body)
        proc=subprocess.run([NODE,"-",str(ROOT/"dashboard_template.html")],input=program,cwd=ROOT,
                            encoding="utf-8",capture_output=True,timeout=90)
        self.assertEqual(proc.returncode,0,proc.stderr)
        return proc.stdout

    def test_exact_typed_award_search_and_physical_occurrence_pages_not_model_or_global_index(self):
        self.js(r"""
const w=world(main);w.open(true);
assert.equal(w.root().hidden,false);assert(occurrences(w).length<=20);
assert(!w.id(idx+"Select").children.some(x=>x.value),"no eager source index or model-case borrowing");
const wanted=main[F].leads.filter(l=>l.case_id===typed("88201"));
assert.equal(wanted.length,22);
for(const token of ["88201"," 00088201 ","\u008500088201\u001f","philgeps:award:88201","philgeps:award:00088201"]){
 w.search(token);assert.equal(occurrences(w).length,20);
 assert(occurrences(w).every(b=>b.dataset.caseId===typed("88201")));
 const one=occurrences(w).map(x=>x.dataset.selectionKey);
 w.page("occurrence","next");assert.equal(occurrences(w).length,2);
 const allKeys=one.concat(occurrences(w).map(x=>x.dataset.selectionKey));
 assert.equal(new Set(allKeys).size,22);assert.deepEqual(allKeys.sort(),wanted.map(groupKey).sort());
 w.page("occurrence","previous");assert.equal(occurrences(w).length,20);
}
for(const invalid of ["philgeps:tender:88201","philgeps:tender:88002","tender:88201","8820",
                      "88201.0","+88201","0","８８２０１","random","philgeps:award:88201x"]){
 w.search(invalid);assert(!occurrences(w).length,invalid);assert(!w.detail().textContent);neutral(w);
}
w.search("88002");assert.equal(occurrences(w).length,1);
const collision=main[F].leads.find(l=>l.case_id===typed("88002"));
w.selectGroup(groupKey(collision));exactCells(w.detail(),collision,w.data);exactAnchors(w.detail(),collision,0);
assert(w.detail().textContent.includes("SAME_NUMBER_OTHER_AWARD"));
assert(!w.detail().textContent.includes("SELECTED_SOURCE"));
noPrivateTransport(w);
""")

    def test_selected_physical_digest_literal_money_roles_alias_anchors_and_print_pages(self):
        self.js(r"""
const w=world(main);w.open(true);select(w,selected);
assert(!occurrences(w).length);
assert.equal(delta(w.detail()).textContent.includes("0.01"),true);
assert.equal(selected.raw_cells.item_budget_php,"001200.0");
assert.equal(selected.raw_cells.contract_amount_php," ₱\t1,200.01 ");
assert.equal(selected.raw_cells.approved_budget_php,"1,200.01");
for(let page=0;page<3;page++){
 if(page)w.page("citation","next");
 exactCells(w.detail(),selected,w.data);exactAnchors(w.detail(),selected,page);
 const paper=printSelected(w,selected,page);
 assert(!paper.textContent.includes("HYPOTHETICAL_WHOLE_LOT_CONTEXT_UNVERIFIED"));
 assert(!paper.textContent.includes("SAME_NUMBER_TENDER"));
}
w.page("citation","previous");exactAnchors(w.detail(),selected,1);
const b=main[F].leads.find(l=>l.source_sha256===otherDigest&&l.case_id===selected.case_id);
assert.equal(b.other_recorded_budgeted_line_count,2);select(w,b);
exactCells(w.detail(),b,w.data);exactAnchors(w.detail(),b,0);printSelected(w,b,0);
assert(!w.detail().textContent.includes(largeDigest));
assert.notEqual(w.data[B].observation_sha256,w.data[B].model_observation_text_sha256);
assert.notEqual(w.data[B].provenance_sha256,w.data[B].model_provenance_text_sha256);
assert.notEqual(w.data.snapshot_id,w.data[B].observation_sha256);
const z=world(fixtures.lf);z.open(true);
select(z,fixtures.lf[F].leads.find(l=>groupKey(l)===groupKey(selected)));
assert(z.detail().textContent.includes(z.data[B].observation_sha256));
assert(!z.detail().textContent.includes(w.data[B].observation_sha256));
noPrivateTransport(w);noPrivateTransport(z);neutral(w);neutral(z);
""")

    def test_huge_source_amounts_and_ids_preserve_exact_cells_and_one_cent_difference(self):
        self.js(r"""
const f=fixtures.huge,w=world(f),l=f[F].leads[0];w.open(true);
assert.equal(l.award_reference.length,65);assert.equal(l.bid_reference.length,66);assert.equal(l.line_item_number.length,80);
assert.equal(l.item_budget_centavos,"9".repeat(4352));
assert.equal(l.contract_amount_centavos,"1"+"0".repeat(4352));
assert.equal(l.approved_budget_centavos,l.contract_amount_centavos);assert.equal(l.difference_centavos,"1");
select(w,l);exactCells(w.detail(),l,w.data);exactAnchors(w.detail(),l,0);
assert(w.detail().textContent.includes("HUGE_EXACT_SOURCE"));
assert(w.detail().textContent.includes(l.raw_cells.item_budget_php)&&w.detail().textContent.includes(l.raw_cells.contract_amount_php));
printSelected(w,l,0);noPrivateTransport(w);
""")

    def test_valid_stage_matrix_legacy_optional_and_overlapping_support_owner_capacity(self):
        self.js(r"""
const oracle=world(fixtures.zero);
for(const [kind,f] of Object.entries(fixtures)){
 const old=JSON.stringify(f),r=oracle.read(f);
 assert(r!==null,"genuine valid strict-stage report rejected: "+kind);
 assert.equal(JSON.stringify(f),old);
}
for(const kind of ["legacy","optional","capacity","overlap","multiline","nonposted","partial_header"]){
 const f=fixtures[kind],w=world(f);w.open(true);
 for(const l of f[F].leads){select(w,l);exactCells(w.detail(),l,w.data);exactAnchors(w.detail(),l,0);printSelected(w,l,0);}
 noPrivateTransport(w);
}
const witness=fixtures.overlap[F].coverage;
assert.equal(witness.flagged_digest_awards,1);assert.equal(witness.assessed_digest_awards,2);
// One required extra line may itself be a separately assessed Award.
// Reader must not sum these overlapping necessary support/owner minima.
assert.equal(fixtures.overlap[B].editions[0].retained_rows,2);
assert.equal(fixtures.multiline[F].leads.length,2);
assert(fixtures.multiline[F].leads.every(l=>l.other_recorded_budgeted_line_count===1));
assert.equal(fixtures.nonposted[F].coverage.nonposted_award_rows,1);
assert.equal(fixtures.partial_header[F].coverage.header_unattested_award_rows,1);
""")

    def test_default_demo_missing_nonlead_assessed_zero_and_unavailable_not_clearance(self):
        self.js(r"""
const bare=clone(main);delete bare[F];delete bare[B];
for(const [f,demo] of [[bare,false],[main,true]]){
 const w=world(f,{demo});assert(w.root().hidden);w.open(true);w.search("88201");
 assert(!occurrences(w).length&&!w.detail().textContent);noPrivateTransport(w);neutral(w);
}
const status=[];
for(const kind of ["zero","unassessed","veto"]){
 const w=world(fixtures[kind]);w.open(true);assert.equal(w.root().hidden,false);
 assert(!occurrences(w).length&&!w.detail().textContent);
 status.push(w.id(p+"Status").textContent);assert.match(status.at(-1),/not cleared|not clearance|no conclusion/i);
 noPrivateTransport(w);neutral(w);
}
assert.notEqual(status[0],status[1]);
assert.match(status[0],/0.*(?:lead|comparison)|no .*lead/i);
assert.match(status[1],/unavailable|unassessed|0 assessed|no comparable/i);
""")

    def test_hypothetical_whole_lot_and_unresolved_scope_remain_review_questions(self):
        self.js(r"""
const w=world(main);w.open(true);
const ordinary=selected,whole=main[F].leads.find(l=>l.source_sha256===largeDigest&&l.case_id===typed("88202"));
for(const l of [ordinary,whole]){
 assert.equal(l.status,"recorded_award_above_item_budget_within_notice_abc");
 assert.equal(l.item_budget_centavos,ordinary.item_budget_centavos);assert.equal(l.contract_amount_centavos,ordinary.contract_amount_centavos);
 assert.equal(l.difference_centavos,"1");
 select(w,l);exactCells(w.detail(),l,w.data);
 const paper=printSelected(w,l,0),s=(w.detail().textContent+" "+paper.textContent).toLowerCase();
 // The synthetic source cannot tell whether the signed contract covers
 // a whole lot or whether scope is still unresolved. Check the document
 // sequence, not an alleged legal rule or the amount alone.
 const issued=s.indexOf("issued"),bds=s.indexOf("bds"),bulletin=s.indexOf("bulletin"),
       signed=s.indexOf("signed"),price=s.indexOf("price schedule");
 assert(issued>=0&&bds>=issued&&bulletin>=issued&&signed>bulletin&&price>=signed,"inspect issued lot/BDS/bulletins before signed scope/Price Schedule");
 assert(s.includes("first check the issued invitation or notice, bid data sheet (bds) and applicable bulletins or amendments to establish the award basis and exact item or lot scope. then compare the signed contract or order and its price schedule on that same basis."));
 assert(s.includes("a recorded single line and a whole-lot award may be different scopes and cannot settle the applicable ceiling. do not divide by quantity or apply a tax adjustment."));
 assert.match(s,/not.*(?:actual allocation|operative budget|awarded lot|payment|corruption)/s);
 assert.doesNotMatch(s,/confirmed (?:overpayment|overpricing|corruption)|proven violation|legally noncompliant|budget breach proven/i);
}
noPrivateTransport(w);
""")

    def test_strict_entire_report_metadata_roles_amount_relation_and_balanced_capacity(self):
        self.js(r"""
const base=fixtures.capacity,oracle=world(fixtures.zero);
const mutations={
 schema:d=>d[F].schema_version=2,
 status:d=>d[F].status="unavailable",
 guidance:d=>d[F].reviewer_check="Proven overpayment",
 limits:d=>d[F].limitations="Cleared",
 reportExtra:d=>d[F].private="PRIVATE_NON_SELECTED_SOURCE",
 missingBinding:d=>delete d[B],
 badBindingSchema:d=>d[B].schema="wrong-schema",
 rawPin:d=>d[B].provenance_sha256="invalid",
 rawArchivePin:d=>d[B].observation_sha256="A".repeat(64),
 bindingExtra:d=>d[B].extra="PRIVATE_NON_SELECTED_SOURCE",
 modelSchema:d=>d.model_inputs.schema="wrong",
 modelExtra:d=>d.model_inputs.extra=true,
 modelCode:d=>d.model_inputs.scoring_code["screen.py"]="bad",
 modelPath:d=>d.model_inputs.data["../private.csv"]="a".repeat(64),
 modelPin:d=>d[B].model_observation_text_sha256="f".repeat(64),
 modelMissing:d=>delete d.model_inputs.data["official/provenance.json"],
 editionCount:d=>d[B].editions[0].retained_rows++,
 editionNational:d=>d[B].editions[0].national_records=null,
 editionWidth:d=>d[B].editions[0].raw_field_count=null,
 editionOptional:d=>d[B].editions[0].unavailable_optional_fields=["solicitation_number"],
 editionStamp:d=>d[B].editions[0].observed_at="invalid",
 editionDuplicate:d=>d[B].editions.push(clone(d[B].editions[0])),
 caseRole:d=>d[F].leads[0].case_id="philgeps:tender:"+d[F].leads[0].award_reference,
 rawAwardRole:d=>d[F].leads[0].observations[0].raw_award_reference="bad",
 rawAwardMoved:d=>d[F].leads[0].observations[0].raw_award_reference=d[F].leads[1].award_reference,
 tenderRole:d=>d[F].leads[0].tender_case_id="philgeps:award:"+d[F].leads[0].bid_reference,
 line:d=>d[F].leads[0].line_item_number="01",
 rawLine:d=>d[F].leads[0].raw_cells.line_item_number="2",
 rawBid:d=>d[F].leads[0].raw_cells.bid_reference="9",
 leadStatus:d=>d[F].leads[0].status="confirmed",
 wrongDigest:d=>d[F].leads[0].source_sha256="f".repeat(64),
 rawStatus:d=>d[F].leads[0].raw_cells.award_notice_status="posted",
 rawBuyer:d=>d[F].leads[0].raw_cells.buyer="different buyer",
 rawQty:d=>d[F].leads[0].raw_cells.quantity="0",
 rawTitle:d=>d[F].leads[0].raw_cells.notice_title="N/A",
 rawDate:d=>d[F].leads[0].raw_cells.award_date="31/02/2026",
 rawUnsafe:d=>d[F].leads[0].raw_cells.item_name="bad\ufffd",
 extraCells:d=>d[F].leads[0].raw_cells.contract_end_date="PRIVATE_NON_SELECTED_SOURCE",
 absentCell:d=>delete d[F].leads[0].raw_cells.item_budget_php,
 fingerprintOrder:d=>d[F].leads[0].fingerprint_fields.reverse(),
 fingerprintMissing:d=>d[F].leads[0].fingerprint_fields.pop(),
 centsNumber:d=>d[F].leads[0].item_budget_centavos=2000000,
 centsLeadingZero:d=>d[F].leads[0].contract_amount_centavos="03000000",
 centsRawMismatch:d=>d[F].leads[0].approved_budget_centavos="9999999",
 deltaNumber:d=>d[F].leads[0].difference_centavos=1000000,
 deltaWrong:d=>d[F].leads[0].difference_centavos="1000001",
 rawMalformedAmount:d=>d[F].leads[0].raw_cells.contract_amount_php="30,00.00",
 equalRole:d=>{const l=d[F].leads[0];l.raw_cells.contract_amount_php=l.raw_cells.item_budget_php;l.contract_amount_centavos=l.item_budget_centavos;l.difference_centavos="0";},
 aboveABC:d=>{const l=d[F].leads[0];l.raw_cells.contract_amount_php="100,000.01";l.contract_amount_centavos="10000001";l.difference_centavos="8000001";},
 zeroItem:d=>{const l=d[F].leads[0];l.raw_cells.item_budget_php="0.00";l.item_budget_centavos="0";l.difference_centavos=l.contract_amount_centavos;},
 lineCountZero:d=>d[F].leads[0].other_recorded_budgeted_line_count=0,
 lineCountType:d=>d[F].leads[0].other_recorded_budgeted_line_count="1",
 lineCountUnbound:d=>d[F].leads[0].other_recorded_budgeted_line_count=100,
 // Each fabricated lead's local lower bound is <= the 4 retained rows,
 // but two distinct Bids cannot borrow the same undisclosed support.
 lineCountBalancedImpossible:d=>d[F].leads.forEach(l=>l.other_recorded_budgeted_line_count=2),
 wrongOrdinal:d=>d[F].leads[0].observations[0].source_record_number="5",
 zeroOrdinal:d=>d[F].leads[0].observations[0].source_record_number="01",
 wrongEdition:d=>d[F].leads[0].observations[0].source_release="2027Q1",
 wrongAnchorDigest:d=>d[F].leads[0].observations[0].source_sha256="f".repeat(64),
 wrongStamp:d=>d[F].leads[0].observations[0].observed_at="2026-01-01T00:00:00Z",
 duplicateAnchor:d=>d[F].leads[1].observations[0].source_record_number=d[F].leads[0].observations[0].source_record_number,
 order:d=>d[F].leads.reverse(),
 duplicateLead:d=>d[F].leads[1]=clone(d[F].leads[0]),
 extraLead:d=>d[F].leads[0].private="PRIVATE_NON_SELECTED_SOURCE",
 rows:d=>d[F].coverage.complete_fingerprint_award_rows--,
 countPartition:d=>d[F].coverage.bound_digest_awards++,
 assessedPartition:d=>d[F].coverage.at_or_below_item_budget_digest_awards++,
 flaggedAwardCount:d=>d[F].coverage.flagged_awards--,
 lineCountSummary:d=>d[F].coverage.flagged_bid_line_pairs--,
 tenders:d=>d[F].coverage.flagged_tenders--,
 scopeVeto:d=>d[F].coverage.scope_veto_digest_awards++,
 insuff:d=>d[F].coverage.insufficient_budgeted_lines_digest_awards++,
 balancedImpossibleOwner:d=>{const c=d[F].coverage;c.bound_awards++;c.unassessed_awards++;c.bound_digest_awards++;c.unassessed_digest_awards++;},
 ambiguousMismatch:d=>{const c=d[F].coverage;c.bound_awards++;c.ambiguous_awards++;c.bound_digest_awards++;c.unassessed_digest_awards++;},
 extent:d=>d[F].leads[0].raw_cells.award_title="X".repeat(8388608)
};
for(const [why,mutate] of Object.entries(mutations)){
 const f=clone(base);mutate(f);
 assert.equal(oracle.read(f),null,why);
 const w=world(f);w.open(true);w.search("22101");assert(!occurrences(w).length&&!w.detail().textContent,why);noPrivateTransport(w);neutral(w);
}
// Alias and physical-digest constraints separately tested on a genuine
// multi-release same-Award stage; no invalid inference of unseen cells.
const extra={
 omitAlias:d=>{const l=d[F].leads.find(l=>groupKey(l)===groupKey(selected));l.observations=l.observations.filter(o=>o.source_release==="2026Q4");},
 aliasSpelling:d=>{const l=d[F].leads.find(l=>groupKey(l)===groupKey(selected));l.observations.find(o=>o.source_release==="2027Q1").raw_award_reference="00088201";},
 aliasNational:d=>{d[B].editions.find(e=>e.source_sha256===largeDigest&&e.release==="2027Q1").national_records++;},
 aliasMissingNational:d=>{d[B].editions.find(e=>e.source_sha256===largeDigest&&e.release==="2027Q1").national_records=null;},
 globalAwardContext:d=>{const l=d[F].leads.find(l=>l.source_sha256===otherDigest);l.raw_cells.award_title="Different literal Award title";},
 sameBidContext:d=>{const l=d[F].leads.find(l=>l.source_sha256===largeDigest&&l.award_reference==="88202");l.raw_cells.notice_title="Different notice";},
 sameLineContext:d=>{const l=d[F].leads.find(l=>l.source_sha256===largeDigest&&l.award_reference==="88202");l.raw_cells.quantity="1001";},
 sameBidOtherCount:d=>{const l=d[F].leads.find(l=>l.source_sha256===largeDigest&&l.award_reference==="88202");l.other_recorded_budgeted_line_count=2;},
};
for(const [why,mutate] of Object.entries(extra)){
 const f=clone(main);mutate(f);assert.equal(oracle.read(f),null,why);
 const w=world(f);w.open(true);w.search("88201");assert(!occurrences(w).length&&!w.detail().textContent,why);neutral(w);
}
""")

    def test_print_only_explicit_current_occurrence_page_and_stale_owner_dom_route_intents(self):
        self.js(r"""
const transitions=["citation-page","search","back","tab","disclosure","render","different-digest","different-award"];
for(const why of transitions){
 const w=world(main);w.open(true);select(w,selected);neutral(w);
 const old=w.printButton(),held=old.onclick;
 old.click();assert.equal(w.prints(),1);
 if(why==="citation-page")w.page("citation","next");
 if(why==="search"){w.search("88002");}
 if(why==="back")only(byClass(w.detail(),"award-line-budget-back")).click();
 if(why==="tab"){w.tab(1);w.tab(0);w.open(true);}
 if(why==="disclosure"){w.open(false);w.open(true);}
 if(why==="render"){w.render();w.open(true);}
 if(why==="different-digest")select(w,main[F].leads.find(l=>l.source_sha256===otherDigest&&l.award_reference==="88201"));
 if(why==="different-award")select(w,main[F].leads.find(l=>l.award_reference==="88002"));
 neutral(w);held();assert.equal(w.prints(),1,why+" held old print");
 select(w,selected);printSelected(w,selected,0);assert.equal(w.prints(),2);noPrivateTransport(w);
}
const tamper={
 snapshot:w=>w.data.snapshot_id="f".repeat(64),
 report:w=>w.data[F]=clone(w.data[F]),
 binding:w=>w.data[B]=clone(w.data[B]),
 model:w=>w.data.model_inputs=clone(w.data.model_inputs),
 modelMap:w=>w.data.model_inputs.data["official/source_observations.jsonl"]="f".repeat(64),
 codeMap:w=>w.data.model_inputs.scoring_code["xai_engine.py"]="f".repeat(64),
 demo:w=>w.ctx.publicReviewDemo=true,
 directText:w=>w.detail().append(w.textNode("PRIVATE_NON_SELECTED_SOURCE")),
 rawCell:w=>fields(w.detail()).children[1].textContent+=" changed",
 rawLabel:w=>fields(w.detail()).children[0].textContent+=" changed",
 amountDelta:w=>delta(w.detail()).textContent="PHP 0.02",
 sourceRow:w=>citations(w.detail()).children[0].children[0].textContent+=" changed",
 directAnchorText:w=>citations(w.detail()).children[0].append(w.textNode("injected text")),
 status:w=>w.id(p+"Status").textContent+=" changed",
 detached:w=>w.printButton().remove(),
 handler:w=>w.printButton().onclick=()=>{},
 buttonType:w=>w.printButton().type="submit",
 buttonStyle:w=>w.printButton().setAttribute("style","display:none"),
 buttonAria:w=>w.printButton().setAttribute("aria-hidden","true"),
 hidden:w=>w.root().hidden=true
};
for(const [why,mutate] of Object.entries(tamper)){
 const w=world(main);w.open(true);select(w,selected);
 const old=w.printButton(),held=old.onclick;old.click();assert.equal(w.prints(),1);
 mutate(w);neutral(w);held();assert.equal(w.prints(),1,why);
 noPrivateTransport(w);
}
""")

if __name__=="__main__":
    unittest.main()
