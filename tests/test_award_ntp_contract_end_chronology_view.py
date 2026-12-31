"""Private Award NTP/end chronology: exact typed source cases, coverage and safe print lifecycle."""
import copy
import hashlib
import itertools
import json
import subprocess
import unittest

import test_refresh_official as stage
import test_source_audit_case_return as shared
from award_ntp_contract_end_chronology_audit import audit_award_ntp_contract_end_chronology
from refresh_official import COLUMNS
from integration import BUYER
from tools.audit_award_ntp_contract_end_chronology import report
from tools.audit_award_ntp_chronology import report as prior_ntp_report
from tools.audit_tender_closing_clocks import report as clock_report

FEATURE = "award_ntp_contract_end_chronology_audit"
PRIOR = "award_ntp_chronology_audit"
CLOCK = "tender_closing_clock_audit"
PRIVATE = "PRIVATE_UNRELATED_SOURCE_TITLE"
PANEL = "awardNtpContractEndChronologyAudit"

# The shared connected DOM executes the actual renderer, source index, disclosure
# lifecycle and beforeprint. Expose the new pure reader for broad valid-engine
# coverage without rebuilding the complete DOM for every independent packet.
ANCHOR = "return {id,render,data,open,choose,pick,origin,backs,route,document,tab:"
assert shared.HARNESS.count(ANCHOR) == 1
HARNESS = shared.HARNESS.replace(
    ANCHOR,
    'return {read(r){ctx.oracleReport=r;return run("readAwardNtpContractEndChronology(oracleReport)");},'
    'id,render,data,open,choose,pick,origin,backs,route,document,tab:',
)

COMMON = r"""
const feature="award_ntp_contract_end_chronology_audit",p="awardNtpContractEndChronologyAudit",prior="awardNtpChronologyAudit",
 aw="philgeps:award:610",te="philgeps:tender:610",label="Recorded Notice to Proceed after Contract End Date";
panels.push(prior,p);
function graph(f){fixture=structuredClone(f);return world();}
const opt=(w,k)=>w.id(k+"Select").children.filter(x=>x.value).map(x=>x.value);
const printButton=w=>{const b=all(w.id(p+"Detail")).find(e=>e.id===p+"Print");assert(b,"selected print action");return b;};
const controls=n=>all(n).filter(e=>e.classList.contains("source-locator-save")||e.tag==="textarea"||
 (e.tag==="a"&&(/^https?:/i.test(e.href||e.getAttribute("href")||"")||e.getAttribute("download")!=null)));
function neutral(w){
 const s=w.before();assert(!s.includes("philgeps:")&&!s.includes("PRIVATE_UNRELATED"),s);
 assert(!controls(w.id("printDossier")).length);w.after();
}
function detail(w,l,printing=false){
 const n=w.id(printing?"printDossier":p+"Detail"),s=text(n);
 assert(s.includes(l.case_id)&&s.includes(l.tender_case_id)&&!s.includes("PRIVATE_UNRELATED"),s);
 assert(s.includes(l.notice_to_proceed_date)&&s.includes(l.contract_end_date));
 assert.match(s,/signed Notice to Proceed/i);assert.match(s,/approved contract/i);assert.match(s,/header excluded/i);
 assert.match(s,/full (?:same[- ]Award|Award) scope/i);assert.match(s,/issuance and receipt separately/i);
 const saveControls=all(n).filter(e=>e.classList.contains("source-locator-save"));
 assert.equal(saveControls.length,printing?0:l.observations.length,"one explicit Save per screen citation, none in print");
 assert(!all(n).some(e=>e.tag==="textarea"||
     (e.tag==="a"&&(/^https?:/i.test(e.href||e.getAttribute("href")||"")||e.getAttribute("download")!=null))),
     "no invented external source, download anchor or fallback before activation");
 if(printing)assert(!controls(n).length,"print never includes locator or worksheet controls");
 if(printing){assert(!s.includes("Back to source audit case"));assert(!all(n).some(e=>e.tag==="button"));}
 const rows=all(n).filter(e=>e.tag==="li");assert.equal(rows.length,l.observations.length);
 const keys=[
 ["Award Reference(?: No\\.)?","raw_award_reference"],
 ["Bid Reference(?: No\\.)?","raw_bid_reference"],
 ["Award Notice Status","raw_award_notice_status"],
 ["Notice to Proceed Date","raw_notice_to_proceed_date"],
 ["Contract End Date","raw_contract_end_date"]
 ];
 for(const [i,o] of l.observations.entries()){
  const li=rows[i],t=text(li);
  assert(t.includes(o.source_release)&&t.includes(o.source_sha256)&&
      new RegExp("row[^0-9]{0,45}"+o.source_record_number+"\\b","i").test(t),"exact source anchor and order");
  const cells=all(li).filter(e=>e.tag==="strong");assert.equal(cells.length,5);
  for(const [caption,k] of keys){
   assert(cells.some(v=>{const siblings=v.parentElement.children,pos=siblings.indexOf(v);
      return pos>0 && new RegExp("^"+caption+" \\(raw cell\\)$","i").test(text(siblings[pos-1])) &&
        v.textContent===o[k];}),"literal original cell and explicit role: "+k);
  }
  if(o.observed_at!==null){assert(t.includes(o.observed_at));assert.match(t,/import|observation/i);}
 }
 return s;
}
"""

def synthetic_event_report(groups, *, replay=False, start=700, raw_prefix=" 00"):
    """Emits a small actual engine report; no UI assumptions define the coverage."""
    files = {}
    for i, rows in enumerate(groups, start):
        for file, status, bid, start, end in rows:
            values = dict.fromkeys(COLUMNS.values(), "")
            values.update(buyer=BUYER, award_reference=raw_prefix + str(i) + " ",
                          bid_reference=bid, award_notice_status=status,
                          notice_to_proceed_date=start, contract_end_date=end,
                          award_title=PRIVATE)
            ids = {"award":"philgeps:award:"+str(i)}
            stripped=bid.strip().lstrip("0")
            if stripped and stripped.isascii() and stripped.isdecimal():
                ids["tender"]="philgeps:tender:"+stripped
            files.setdefault(file,[]).append((values,ids))
    events, editions = [], []
    for name, records in files.items():
        digest=hashlib.sha256(("synthetic-ui-ntp-end/"+name).encode()).hexdigest()
        for release in ("2026Q4","2027Q1") if replay and name=="known-a" else ("2026Q4",):
            stamp="2026-11-01T00:00:00Z" if release=="2026Q4" else "2027-01-01T00:00:00Z"
            entry={"release":release,"source_sha256":digest,"observed_at":stamp,
                   "value_origin":"decoded_source_cells","count":{"tagum_line_item_rows":len(records)},
                   "raw_field_count":len(COLUMNS)+(name=="unknown"),"unavailable_optional_fields":[]}
            editions.append(entry)
            for i,(values,ids) in enumerate(records,1):
                events.append({"source_release":release,"source_sha256":digest,"source_record_number":str(i),
                               "observed_at":stamp,"value_origin":"decoded_source_cells","values":values,
                               "case_ids":ids,"publication_dates":{"published_date":None,"award_published_date":None}})
    return audit_award_ntp_contract_end_chronology(events,editions)


@unittest.skipUnless(shared.index.NODE,"Node.js required for shipped dashboard JavaScript")
class AwardNtpContractEndChronologyViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx=stage.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        base=fx.fixture_base()
        cls.missing=report(base)
        a,b,c="20/10/2026","21/10/2026","22/10/2026"

        def row(ref,ntp=b,end=a,bid="900",status="Posted",**extra):
            return {**stage.award_fields(bid,ref,"100"),"Award Date":a,
                    "Award Notice Status":status,"Notice to Proceed Date":ntp,"Contract End Date":end,
                    "Award Title":PRIVATE,"Contract Effectivity Date":a,
                    "Closing Date":"19/10/2026 09:00",**extra}

        first=fx.source("source-a.csv",
            row("900",**{"Procuring Entity (PE)":"OTHER BUYER","Award Title":"national\r\nmultiline"}),
            row(" 00610 ","\t21/10/2026 8:05 AM"," 20/10/2026 23:59:59 "," 00610 ",**{"Award Date":c}),
            row("610",b,a,"610",**{"Award Date":c}),
            row("611","1/3/2000 00:09","29/2/2000 23:59","611",**{"Award Date":"28/2/2000"}),
            row("612",b,""),                         # split in second file
            row("613"),                              # extra unknown header row vetoes
            row("614"),                              # competing status label in B
            row("615"),                              # unsupported explicit end in B
            row("616"),                              # missing bid on partial B allowed
            row("617","21/10/2026 23:59","21/10/2026 00:01"),
            row("618",status=""),
            row("broken",b,a,"610"))
        second=fx.source("source-b.csv",
            row("610",b,a,"00610",**{"Award Date":c,"Closing Date":"19/10/2026 15:00"}),
            row("612","",a),row("614","","",status="Cancel"),row("615","","31/02/2026"),
            row("616",b,"","0"),
            stage.source_fields("610",**{"Closing Date":"19/10/2026 15:00"}))
        s1,_=fx.stage(base,first,"first","2026Q4")
        s2,_=fx.stage(s1,second,"second","2027Q1")
        s3,_=fx.stage(s2,first,"alias","2027Q2")
        extra="Contract End Date (Alternate)"
        unknown=stage.csv_file(fx.root/"extra.csv",[*COLUMNS,extra],
                              [{**row(ref),extra:c} for ref in ("613","619")])
        mixed,_=fx.stage(s3,unknown,"unknown-headers","2027Q3")
        unassessed,_=fx.stage(base,unknown,"unassessed-only")
        zero,_=fx.stage(base,fx.source("equal-only.csv",row("620",a,a)),"equal-only")
        cls.unassessed,cls.zero=report(unassessed),report(zero)
        cls.doc=report(mixed)
        cls.reports={FEATURE:cls.doc,PRIOR:prior_ntp_report(mixed),CLOCK:clock_report(mixed)}
        assert [lead["award_reference"] for lead in cls.doc["leads"]]==["610","611","616"]
        assert len(cls.doc["leads"][0]["observations"])==5
        assert [lead["award_reference"] for lead in cls.reports[PRIOR]["leads"]]==["610"]
        assert [lead["case_id"] for lead in cls.reports[CLOCK]["leads"]]==["philgeps:tender:610"]
        cov=cls.doc["coverage"]
        assert (cov["bound_awards"],cov["assessed_awards"],cov["ambiguous_awards"],cov["unassessed_awards"])==(10,4,2,4)
        assert cov["header_unattested_awards"]==2 and cov["nonposted_awards"]==2
        assert cls.unassessed["status"]=="unavailable" and cls.zero["status"]=="assessed"

    def check(self,script,fixtures=None,*,demo=False):
        harness=HARNESS.replace("publicReviewDemo:false","publicReviewDemo:true") if demo else HARNESS
        js="const initial="+json.dumps(self.reports if fixtures is None else fixtures)+";let fixture;\n"+harness+COMMON+script
        proc=subprocess.run([shared.index.NODE,"-",str(shared.index.ROOT/"dashboard_template.html")],
                            input=js,cwd=shared.index.ROOT,encoding="utf8",capture_output=True,timeout=60)
        self.assertEqual(proc.returncode,0,proc.stderr)

    def test_selected_unscored_award_source_cells_and_print_separate_same_number_tender_route(self):
        self.check(r"""
assert(html.includes('for="awardNtpContractEndChronologyAuditSelect"'));
const w=graph(initial),leads=initial[feature].leads;
assert.deepEqual(opt(w,p),leads.map(l=>l.case_id));
assert.deepEqual(opt(w,idx).sort(),[aw,"philgeps:award:611","philgeps:award:616",te].sort());
for(const l of leads){
 w.pick(l.case_id);const [origin,back]=w.route(label,p,l.case_id);
 const copy=detail(w,l);for(const other of leads.filter(x=>x!==l))assert(!copy.includes(other.case_id));
 printButton(w).click();w.before();const printed=detail(w,l,true);
 for(const other of leads.filter(x=>x!==l))assert(!printed.includes(other.case_id));
 back.click();assert.strictEqual(w.document.activeElement,origin);assert.equal(w.id(idx+"Select").value,l.case_id);
 neutral(w);
}
w.pick(aw);assert.equal(all(w.id(idx+"Detail")).filter(e=>e.tag==="button").length,2);
const [priorButton,priorBack]=w.route("Recorded Notice to Proceed before Award Date",prior,aw);priorBack.click();
assert.strictEqual(w.document.activeElement,priorButton);neutral(w);
w.pick(te);const qs=all(w.id(idx+"Detail")).filter(e=>e.tag==="button");assert.equal(qs.length,1);
assert(!text(qs[0]).includes(label));const [t,back]=w.route(text(qs[0]),clock,te+"|2026-10-19");
back.click();assert.strictEqual(w.document.activeElement,t);neutral(w);
""")

    def test_absent_demo_archive_unavailable_and_assessed_zero_are_not_actionable(self):
        self.check(r"""
const states=[];
for(const [kind,r] of [["absent",undefined],["legacy",initial.legacy],["unassessed",initial.unassessed],["zero",initial.zero]]){
 const w=graph(r?{[feature]:r}:{});assert.deepEqual(opt(w,p),[]);assert.deepEqual(opt(w,idx),[]);
 assert(!text(w.id(p+"Detail")));assert(!w.id(p+"Detail").querySelector("button"));neutral(w);
 states.push(text(w.id(p+"Status")));
 assert.equal(w.id(p).hidden,kind==="absent");
}
assert.notEqual(states[1],states[3]);assert.notEqual(states[2],states[3]);
assert.match(states[1],/archive|unavailable/i);assert.match(states[2],/unavailable|unassessed|0 assessed/i);
assert.match(states[3],/no recorded|0 (?:leads|awards)|no .*after/i);
""",{"legacy":self.missing,"unassessed":self.unassessed,"zero":self.zero})
        self.check(r"""
const w=graph(initial);assert(w.id(p).hidden);assert.deepEqual(opt(w,p),[]);assert.deepEqual(opt(w,idx),[]);
w.open(p,true);w.choose(p,aw);assert(!text(w.id(p+"Detail")));neutral(w);
""",demo=True)

    def test_malformed_reports_withhold_new_routes_but_keep_valid_older_questions(self):
        self.check(r"""
const bad={
 schema:r=>r.schema_version=2,wrongStatus:r=>r.status="unavailable",
 otherReason:r=>r.reason="observation_archive_unavailable",
 extraReport:r=>r.secret="PRIVATE_UNRELATED",badLimits:r=>r.limitations="Confirmed breach",
 badCheck:r=>r.reviewer_check="Choose a prevailing date",
 leadingAward:r=>r.leads[0].award_reference="00610",wrongAwardType:r=>r.leads[0].case_id=te,
 mismatchedAward:r=>r.leads[0].case_id="philgeps:award:999",
 leadingBid:r=>r.leads[0].bid_reference="00610",wrongBidType:r=>r.leads[0].tender_case_id=aw,
 mismatchedBid:r=>r.leads[0].tender_case_id="philgeps:tender:999",
 wrongLeadStatus:r=>r.leads[0].status="confirmed_late_start",
 equal:r=>r.leads[0].notice_to_proceed_date=r.leads[0].contract_end_date,
 reverse:r=>r.leads[0].notice_to_proceed_date="2026-10-01",
 noObservations:r=>r.leads[0].observations=[],
 rawAward:r=>r.leads[0].observations[0].raw_award_reference="00611",
 rawTender:r=>r.leads[0].observations[0].raw_bid_reference="00611",
 badLiteralStatus:r=>r.leads[0].observations[0].raw_award_notice_status="Posted ",
 wrongStatusRole:r=>{const o=r.leads[0].observations[0];o.raw_bid_notice_status="Posted";delete o.raw_award_notice_status;},
 missingNtp:r=>delete r.leads[0].observations[0].raw_notice_to_proceed_date,
 endRole:r=>{const o=r.leads[0].observations[0];o.raw_contract_effectivity_date=o.raw_contract_end_date;delete o.raw_contract_end_date;},
 rawDayMismatch:r=>r.leads[0].observations[0].raw_contract_end_date="19/10/2026",
 nullOrdinal:r=>r.leads[0].observations[0].source_record_number=null,
 leadingOrdinal:r=>r.leads[0].observations[0].source_record_number="02",
 wrongDigest:r=>r.leads[0].observations[0].source_sha256="Z".repeat(64),
 wrongRelease:r=>r.leads[0].observations[0].source_release="2026Q5",
 badStamp:r=>r.leads[0].observations[0].observed_at="2026-02-29T12:00:00Z",
 editionStamp:r=>r.leads[0].observations[0].observed_at="2030-02-20T00:00:00Z",
 extraObservation:r=>r.leads[0].observations[0].private_title="PRIVATE_UNRELATED",
 repeatedLead:r=>r.leads.push(structuredClone(r.leads[0])),
 repeatedAnchor:r=>r.leads[0].observations.push(structuredClone(r.leads[0].observations[0])),
 aliasOmit:r=>r.leads[0].observations.pop(),
 aliasChanged:r=>r.leads[0].observations[0].raw_notice_to_proceed_date="21/10/2026 8:01 AM",
 crossAwardAnchor:r=>{const a=r.leads[0].observations[0];r.leads[1].observations[0].source_record_number=a.source_record_number;},
 impossibleCount:r=>r.coverage.source_rows++,
 unsafeCount:r=>r.coverage.complete_date_rows=2**53,
 absentCount:r=>delete r.coverage.nonposted_award_rows,
 lowercaseNull:r=>r.coverage.nonposted_awards=null,
};
for(const raw of ["31/02/2026","2026-10-20","20/10/0000","20/10/2026 00:25 PM","20/10/2026 12:09:60",
 "20/10/2026\n","20/10/2026\u00A0","２０/１０/２０２６"]){
 bad["invalid date "+JSON.stringify(raw)]=r=>r.leads[0].observations.forEach(o=>o.raw_contract_end_date=raw);
}
for(const [name,mutate] of Object.entries(bad)){
 const r=structuredClone(initial[feature]);mutate(r);const w=graph({...initial,[feature]:r});
 assert.equal(w.read(r),null,name);assert.deepEqual(opt(w,p),[],name);
 assert.deepEqual(opt(w,idx).sort(),[aw,te].sort(),name);
 w.pick(aw);const qs=all(w.id(idx+"Detail")).filter(e=>e.tag==="button");
 assert.equal(qs.length,1,name);assert.match(text(qs[0]),/proceed/i,name);
 assert(!text(w.id(p+"Detail")),name);assert.match(text(w.id(p+"Status")),/unavailable|incomplete|unsupported|invalid/i,name);neutral(w);
}
""")

    def test_balanced_but_impossible_coverage_and_owner_allocations_withheld(self):
        self.check(r"""
const w=graph(initial);
function make({h=0,n=0,j=0,i=0,c=0,b=0,a=0,amb=0,u=0,ha=0,na=0,leads=[]}){
 const d=h+n+j+i+c;
 return {schema_version:1,status:a?"assessed":"unavailable",leads,coverage:{
 source_rows:d,decoded_rows:d,legacy_rows:0,unusable_award_rows:0,
 header_unattested_award_rows:h,nonposted_award_rows:n,unlinked_award_rows:j,incomplete_date_rows:i,
 complete_date_rows:c,bound_awards:b,assessed_awards:a,ambiguous_awards:amb,unassessed_awards:u,
 header_unattested_awards:ha,nonposted_awards:na}};
}
for(const [name,params] of [
 ["more owners than rows",{i:1,c:1,b:3,a:1,amb:1,u:1}],
 ["unowned header rows",{h:1,c:1,b:2,a:1,u:1,ha:0}],
 ["headers exceed unassessed",{h:2,c:1,b:2,a:1,u:1,ha:2}],
 ["headers exceed header rows",{h:1,i:1,b:2,u:2,ha:2}],
 ["nonposted total without rows",{i:1,b:1,u:1,na:1}],
 ["nonposted rows without owners",{n:1,b:1,u:1,na:0}],
 ["nonposted owners cannot be assessed",{n:2,c:2,b:2,a:2,na:2}],
 ["nonposted owners exceed rows",{n:1,h:1,b:2,u:2,ha:1,na:2}],
 ["unlisted assessed without complete",{i:2,c:1,b:2,a:2}],
 ["nonheader unassessed lack suspect",{c:2,b:2,a:1,u:1}],
 ["reserved suspect cannot explain ambiguous",{c:2,i:1,b:3,a:1,amb:1,u:1}]
]){
 const r=make(params);assert.equal(w.read(r),null,name);
}
const l=structuredClone(initial[feature].leads[1]);
// More complete source rows than visible citations with all assessed Awards
// already represented by leads and no other owner class is impossible.
const anchors=l.observations.length;
assert.equal(w.read(make({c:anchors+1,b:1,a:1,leads:[l]})),null,"unowned complete row");
assert.equal(w.read(make({c:anchors,b:2,a:1,u:1,leads:[l]})),null,"citations consume distinct owners");
""")

    def test_reader_accepts_broad_real_engine_results_including_overlap_and_aliases(self):
        # This is a cross-language acceptance test over genuine engine reports,
        # not a second JavaScript implementation of the coverage rules.
        lo,hi="20/10/2026","21/10/2026"
        r=("known-a","Posted","000901",hi,lo)
        p=("known-a","Posted","901",hi,"")
        patterns=[
          [r], [p], [("known-b","Posted","901",lo,lo)],
          [("known-a","Posted","",hi,lo)],
          [("known-b","Posted","bad",hi,lo)],
          [("known-a","Cancel","901",hi,lo)],
          [("known-b","", "901",hi,"")],
          [("unknown","Posted","901",hi,lo)],
          [r,("known-b","Posted","0",hi,"")],
          [r,("known-b","Posted","901","","31/02/2026")],
          [r,("known-b","Posted","901",lo,lo)],
          [r,("known-b","Cancel","901",hi,lo)],
          [r,("known-b","", "901","","")],
          [r,("unknown","Posted","901",lo,hi)],
          [("unknown","Posted","901",lo,hi),("known-b","Cancel","901",hi,lo)],
          [r,r,("known-b","Posted","901",hi,lo)],
          [p,("known-b","Posted","901","",lo)],
          [r,("known-b","Posted","902",hi,lo)],
        ]
        generated=[synthetic_event_report([a,b],replay=bool(n%2))
                   for n,(a,b) in enumerate(itertools.product(patterns,repeat=2))]
        # Also exercise full CLI report and exact legacy-unavailable envelope.
        fixtures={"reports":generated+[self.doc,self.missing,self.unassessed,self.zero]}
        self.check(r"""
const w=graph({});
for(const [idx,r] of initial.reports.entries()){
 const before=JSON.stringify(r),view=w.read(r);
 assert(view!==null,"real engine report rejected "+idx+" "+JSON.stringify(r.coverage));
 assert.deepEqual(Array.from(view.byCase.keys()),r.leads.map(l=>l.case_id),"valid typed Award routes "+idx);
 assert.equal(JSON.stringify(r),before,"reader never mutates embedded report");
}
""",fixtures)

    def test_canonical_ids_beyond_javascript_numeric_precision_and_python_whitespace_stay_literal(self):
        award="9"*65
        bid="8"*66
        r=synthetic_event_report([[("known-a","Posted","\u008500"+bid+"\u001f",
                                    "21/10/2026","20/10/2026")]],
                                 replay=True,start=int(award),raw_prefix="\u008500")
        self.assertEqual(r["leads"][0]["award_reference"],award)
        self.assertEqual(r["leads"][0]["bid_reference"],bid)
        self.check(r"""
const r=initial[feature],l=r.leads[0],w=graph(initial);
assert.deepEqual(opt(w,p),[l.case_id]);assert.deepEqual(opt(w,idx),[l.case_id]);
w.pick(l.case_id);w.route(label,p,l.case_id);detail(w,l);
printButton(w).click();w.before();detail(w,l,true);w.after();
assert(l.award_reference.length===65 && l.bid_reference.length===66,"IDs never pass through Number");
""",{FEATURE:r})

    def test_stale_case_index_routes_never_open_copied_or_changed_report(self):
        self.check(r"""
for(const why of ["snapshot","report-copy","raw-change","route-change"]){
 const w=graph(initial);w.pick(aw);const stale=w.origin(label);
 if(why==="snapshot")w.data.snapshot_id="2".repeat(64);
 if(why==="report-copy")w.data[feature]=structuredClone(w.data[feature]);
 if(why==="raw-change")w.data[feature].leads[0].observations[0].raw_contract_end_date="19/10/2026";
 if(why==="route-change")w.id(p+"Select").sourceIndexRoutes[0].qualifier="different";
 stale.click();
 assert.equal(w.id(p+"Select").value,"",why);assert(!text(w.id(p+"Detail")),why);
 assert.equal(w.backs().length,0,why);assert.equal(w.prints(),0,why);neutral(w);
 w.render(idx);w.pick(aw);
 const valid=all(w.id(idx+"Detail")).filter(e=>e.tag==="button");
 assert.equal(valid.length,1,why);assert.match(text(valid[0]),/before Award Date/i,why);
 w.pick(te);const other=all(w.id(idx+"Detail")).filter(e=>e.tag==="button");assert.equal(other.length,1,why);
 const [,back]=w.route(text(other[0]),clock,te+"|2026-10-19");back.click();neutral(w);
}
""")

    def test_stale_print_and_disconnected_control_cannot_substitute_other_award_or_tender(self):
        self.check(r"""
const [one,two]=initial[feature].leads;
for(const why of ["clear","other","collapse","return","tab","snapshot","report","raw","rerender","visibleCell","visibleLabel","hidden","detached","printName"]){
 const w=graph(initial);w.pick(one.case_id);const [,back]=w.route(label,p,one.case_id);
 const print=printButton(w);print.click();assert(w.before().includes(one.case_id));
 if(why==="clear")w.choose(p,"");
 if(why==="other")w.choose(p,two.case_id);
 if(why==="collapse")w.open(p,false);
 if(why==="return")back.click();
 if(why==="tab")w.tab(1);
 if(why==="snapshot")w.data.snapshot_id="2".repeat(64);
 if(why==="report")w.data[feature]=structuredClone(w.data[feature]);
 if(why==="raw")w.data[feature].leads[0].observations[0].raw_contract_end_date="19/10/2026";
 if(why==="rerender")w.render(p);
 if(why==="visibleCell")all(w.id(p+"Detail")).find(e=>e.tag==="strong").textContent+=" altered";
 if(why==="visibleLabel"){const x=all(w.id(p+"Detail")).find(e=>e.tag==="strong"),i=x.parentElement.children.indexOf(x);x.parentElement.children[i-1].textContent+=" altered";}
 if(why==="hidden")w.id(p).hidden=true;
 if(why==="detached")print.remove();
 if(why==="printName")print.textContent="Another case";
 neutral(w);
}
const w=graph(initial);w.open(p,true);w.choose(p,one.case_id);const stale=printButton(w),
 oldCount=w.prints();w.choose(p,two.case_id);stale.click();
 assert.equal(w.prints(),oldCount,"detached print button must not initiate a different case brief");neutral(w);
""")


if __name__=="__main__":
    unittest.main()
