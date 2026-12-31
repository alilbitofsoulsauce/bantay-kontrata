"""Narrow source-only Award amount versus one recorded numbered Item Budget.

Fixtures use the real importer and observation archive writer, including one
full refresh snapshot. Expected coverage partitions, cents, narrow scope and
citations are hand-labelled from constructed source rows, not the classifier.
No source totals, awarded-quantity inference, live records or score fitting.
"""
from collections import Counter
import copy
import csv
import itertools
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

import award_line_item_budget_audit as engine
from award_notice_budget_audit import audit_award_notice_budget
from award_repeated_fingerprint_audit import audit_award_repeated_fingerprints
from tender_line_item_notice_budget_audit import audit_tender_line_item_notice_budgets
from refresh_official import COLUMNS, HEADER_ALIASES, source_release, number_id, date_from_source
from source_observations import OBSERVATIONS_FILE, sha256, write_json, write_observations
import test_refresh_official as staging
from test_award_repeated_fingerprint_audit import (
    REF, BID, LINE, STATUS, CORE, FINGERPRINT, MAPPED_TO_SOURCE,
    record, tender_only, archive,
)

AUDIT=engine.audit_award_line_item_budgets
ABC="Approved Budget of the Contract"
ITEM="Item Budget"
AMOUNT="Contract Amount"
UNUSABLE="unusable_award_rows"
UNATTESTED="header_unattested_award_rows"
NONPOSTED="nonposted_award_rows"
UNRESOLVED="unresolved_award_rows"
INCOMPLETE="incomplete_fingerprint_award_rows"
COMPLETE="complete_fingerprint_award_rows"
ROW_KEYS=(UNUSABLE,UNATTESTED,NONPOSTED,UNRESOLVED,INCOMPLETE,COMPLETE)
LEAD_STATUS="recorded_award_above_item_budget_within_notice_abc"
PRIVATE="PRIVATE_OTHER_LINE_SOURCE_NOT_SELECTED"


def candidate(bid,award,**overrides):
    p=record(bid,award,**{ITEM:"20,000.00",AMOUNT:"30,000.00",ABC:"100,000.00"})
    p.update(overrides)
    return p


def support(p,line="2",budget="70,000.00",**overrides):
    values={LINE:str(line),"Item Name":PRIVATE+"-"+str(line),"Quantity":"7","UOM":"piece",ITEM:budget}
    values.update(overrides)
    return tender_only(p,**values)


def other_award(p,award,line="2",budget="70,000.00",amount="10,000.00",**overrides):
    # Keep the notice context literal; only the independently recorded line
    # bundle and Award-specific context are changed.
    values={REF:str(award),LINE:str(line),ITEM:budget,AMOUNT:amount,
            "Item Name":PRIVATE+"-"+str(line),"Quantity":"7","UOM":"piece",
            "Award Title":PRIVATE+"-distinct-Award","Awardee Organization Name":"Separate synthetic supplier"}
    if str(line)==p[LINE]:
        for field in (LINE,ITEM,"Item Name","Quantity","UOM"):
            values[field]=p[field]
    values.update(overrides)
    return dict(p,**values)


def coverage(labels,*,awards,ambiguous,assessed,bound_digest,ambiguous_digest,
             assessed_digest,veto,insufficient,at_below,above,flagged_digest,
             flagged_awards,flagged_lines,flagged_tenders,legacy=0):
    counts=Counter(labels);decoded=sum(counts.values())
    return {
        "source_rows":decoded+legacy,"decoded_rows":decoded,"legacy_rows":legacy,
        **{k:counts[k] for k in ROW_KEYS},
        "bound_awards":awards,"ambiguous_awards":ambiguous,"assessed_awards":assessed,
        "unassessed_awards":awards-ambiguous-assessed,
        "bound_digest_awards":bound_digest,"ambiguous_digest_awards":ambiguous_digest,
        "unassessed_digest_awards":bound_digest-ambiguous_digest-assessed_digest,
        "assessed_digest_awards":assessed_digest,"scope_veto_digest_awards":veto,
        "insufficient_budgeted_lines_digest_awards":insufficient,
        "at_or_below_item_budget_digest_awards":at_below,"above_notice_abc_digest_awards":above,
        "flagged_digest_awards":flagged_digest,"flagged_awards":flagged_awards,
        "flagged_bid_line_pairs":flagged_lines,"flagged_tenders":flagged_tenders,
    }


class AwardLineItemBudgetAuditTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory(prefix="synthetic-award-item-budget-")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.serial=itertools.count()

    def source(self,rows,headings=None):
        path=self.root/("original-%03d.csv"%next(self.serial))
        headings=list(COLUMNS if headings is None else headings)
        reverse={alias:field for field,alias in HEADER_ALIASES.items()}
        with path.open("w",encoding="utf-8",newline="") as handle:
            writer=csv.writer(handle);writer.writerow(headings)
            for row in rows:writer.writerow([row.get(reverse.get(h,h),"") for h in headings])
        return path

    def stage(self,editions):
        path=self.root/("stage-%03d"%next(self.serial))
        official=path/"official";official.mkdir(parents=True)
        frames=[];files=[]
        for release,source in editions:
            frame,metadata=source_release(source,release,"https://synthetic.invalid/edition")
            frames.append(frame);files.append(metadata)
        files.sort(key=lambda e:(e["release"],e["source_sha256"]))
        write_observations(official/OBSERVATIONS_FILE,pd.concat(frames,ignore_index=True),
                           COLUMNS.values(),files,number_id,date_from_source)
        write_json(official/"provenance.json",{"evidence_schema_version":1,"files":files})
        return path

    def audit(self,stage,expected=None):
        events,editions=archive(stage);before=copy.deepcopy((events,editions))
        result=AUDIT(iter(events),iter(editions))
        self.assertEqual((events,editions),before)
        self.assertEqual(result,AUDIT(reversed(events),reversed(editions)))
        shuffled=events[:];random.Random(99).shuffle(shuffled)
        self.assertEqual(result,AUDIT(shuffled,editions[::-1]))
        self.assertEqual(set(result),{"schema_version","status","coverage","leads"})
        self.assertEqual(result["schema_version"],1)
        c=result["coverage"]
        self.assertTrue(all(type(v) is int and v>=0 for v in c.values()),c)
        self.assertEqual(c["source_rows"],c["decoded_rows"]+c["legacy_rows"])
        self.assertEqual(c["decoded_rows"],sum(c[k] for k in ROW_KEYS))
        self.assertEqual(c["bound_awards"],c["ambiguous_awards"]+c["assessed_awards"]+c["unassessed_awards"])
        self.assertEqual(c["bound_digest_awards"],c["ambiguous_digest_awards"]+c["assessed_digest_awards"]+c["unassessed_digest_awards"])
        self.assertLessEqual(c["scope_veto_digest_awards"]+c["insufficient_budgeted_lines_digest_awards"],c["unassessed_digest_awards"])
        self.assertEqual(c["assessed_digest_awards"],c["at_or_below_item_budget_digest_awards"]+
                         c["above_notice_abc_digest_awards"]+c["flagged_digest_awards"])
        self.assertEqual(c["flagged_digest_awards"],len(result["leads"]))
        self.assertEqual(c["flagged_awards"],len({x["award_reference"] for x in result["leads"]}))
        self.assertEqual(c["flagged_bid_line_pairs"],len({(x["bid_reference"],x["line_item_number"]) for x in result["leads"]}))
        self.assertEqual(c["flagged_tenders"],len({x["bid_reference"] for x in result["leads"]}))
        self.assertEqual(result["status"],"assessed" if c["assessed_digest_awards"] else "unavailable")
        if expected is not None:self.assertEqual(c,expected)
        return result,events,editions

    def lead(self,editions,source,raw,observations,*,award=None,bid=None,other_lines=1,
             item="2000000",amount="3000000",abc="10000000",difference="1000000",absent=()):
        award=raw[REF].strip().lstrip("0") if award is None else award
        bid=raw[BID].strip().lstrip("0") if bid is None else bid
        digest=sha256(source)
        citations=[]
        for release,n,row in observations:
            stamp,=[e["observed_at"] for e in editions if e["source_sha256"]==digest and e["release"]==release]
            citations.append({"source_release":release,"source_sha256":digest,"source_record_number":str(n),
                              "observed_at":stamp,"raw_award_reference":row[REF]})
        citations.sort(key=lambda x:(x["source_release"],x["source_sha256"],len(x["source_record_number"]),x["source_record_number"]))
        return {
            "case_id":"philgeps:award:"+award,"award_reference":award,
            "tender_case_id":"philgeps:tender:"+bid,"bid_reference":bid,
            "line_item_number":raw[LINE],"source_sha256":digest,"status":LEAD_STATUS,
            "fingerprint_fields":[k for k in FINGERPRINT if k not in absent],
            "other_recorded_budgeted_line_count":other_lines,
            "item_budget_centavos":item,"contract_amount_centavos":amount,
            "approved_budget_centavos":abc,"difference_centavos":difference,
            "raw_cells":{k:raw[MAPPED_TO_SOURCE[k]] for k in CORE},"observations":citations,
        }

    def test_real_full_refresh_narrow_gap_below_notice_abc_and_no_unselected_source_cells(self):
        fixture=staging.RefreshSnapshotTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        base=fixture.fixture_base()
        p=candidate("00088002"," 00088201 ",**{"Item Name":'Selected pump &amp; "quoted"', "Quantity":"100"})
        other=support(p)
        source=fixture.source("true-gap.csv",
            dict(p,**{"Procuring Entity (PE)":"OTHER BUYER","Notice Title":PRIVATE+"\r\nnonbuyer decoy"}),
            p,other)
        stage,_=fixture.stage(base,source,"new-gap","2026Q4")
        expected=coverage([COMPLETE,UNUSABLE],awards=1,ambiguous=0,assessed=1,
            bound_digest=1,ambiguous_digest=0,assessed_digest=1,veto=0,insufficient=0,
            at_below=0,above=0,flagged_digest=1,flagged_awards=1,flagged_lines=1,flagged_tenders=1,legacy=1)
        result,events,editions=self.audit(stage,expected)
        # Earlier distinct-role screens really miss this synthetic relation.
        for previous in (audit_award_notice_budget,audit_tender_line_item_notice_budgets,audit_award_repeated_fingerprints):
            self.assertEqual(previous(events,editions)["leads"],[])
        self.assertEqual(result["leads"],[self.lead(editions,source,p,[("2026Q4",2,p)])])
        g=result["leads"][0]
        self.assertEqual(list(g["raw_cells"]),list(CORE))
        self.assertEqual(g["raw_cells"]["quantity"],"100")
        self.assertEqual(g["raw_cells"]["item_budget_php"],"20,000.00")
        self.assertEqual(g["raw_cells"]["contract_amount_php"],"30,000.00")
        self.assertEqual(g["raw_cells"]["approved_budget_php"],"100,000.00")
        rendered=json.dumps(result,ensure_ascii=False)
        self.assertNotIn(PRIVATE,rendered)
        self.assertNotIn("70,000.00",rendered) # no sibling budget/amount or raw scope
        self.assertNotIn("PRIVATE_OPTIONAL_DELIVERY_SITE",rendered)
        self.assertNotIn(str(source),rendered)

    def test_exact_one_cent_equality_lower_above_abc_and_giant_integer_strings_not_sums(self):
        cases=[
            ("20.00","20.01","100","100","lead",("2000","2001","10000","1")),
            ("0.01","100","100","99","lead",("1","10000","10000","9999")),
            ("20","20","100","70","below",None),
            ("20","19.99","100","70","below",None),
            ("20","100.01","100","70","above",None),
            ("100.01","90","100","70","veto",None),
            ("100","100","100","100","below",None),
            ("001200.0"," ₱\t1,200.01 ","1,200.01","1.00","lead",("120000","120001","120001","1")),
            ("90071992547409.92","90071992547409.93","90071992547409.94","0.01","lead",
                ("9007199254740992","9007199254740993","9007199254740994","1")),
        ]
        n=4350
        huge_item="9"*n+".99";huge_amount="1"+"0"*n+".00"
        cases.append((huge_item,huge_amount,huge_amount,"0.01","lead",("9"*(n+2),"1"+"0"*(n+2),"1"+"0"*(n+2),"1")))
        rows=[];labels=[];expected=[]
        for i,(item,amount,abc,other,outcome,cents) in enumerate(cases):
            p=candidate(str(90000+i),str(91000+i),**{ITEM:item,AMOUNT:amount,ABC:abc,"Quantity":"1000"})
            ordinal=len(rows)+1;rows.extend((p,support(p,budget=other)))
            labels.extend((COMPLETE,UNUSABLE))
            if outcome=="lead":expected.append((p,ordinal,cents))
        source=self.source(rows);stage=self.stage([("2026Q4",source)])
        totals=Counter(e[4] for e in cases);count=len(cases)
        result,_,editions=self.audit(stage,coverage(labels,awards=count,ambiguous=0,assessed=count-totals["veto"],
            bound_digest=count,ambiguous_digest=0,assessed_digest=count-totals["veto"],
            veto=totals["veto"],insufficient=0,at_below=totals["below"],above=totals["above"],
            flagged_digest=totals["lead"],flagged_awards=totals["lead"],flagged_lines=totals["lead"],flagged_tenders=totals["lead"]))
        self.assertEqual(result["leads"],[self.lead(editions,source,p,[("2026Q4",n,p)],
                         item=c[0],amount=c[1],abc=c[2],difference=c[3]) for p,n,c in expected])
        # Two individually recorded budgets can sum above ABC and Quantity
        # may exceed 1. Neither arithmetic operation belongs to this audit.
        self.assertEqual(result["leads"][0]["difference_centavos"],"1")
        self.assertEqual(result["leads"][-1]["item_budget_centavos"],"9"*(4352))
        self.assertEqual(result["leads"][-1]["difference_centavos"],"1")

    def test_full_same_digest_bid_scope_separately_numbered_lines_and_tender_only_controls(self):
        scenarios=[
            ("single",lambda p:[],"insufficient",0),
            ("summary-only",lambda p:[tender_only(p,notice_only=True)],"insufficient",0),
            ("same-line-only",lambda p:[tender_only(p)],"insufficient",0),
            ("good-numbered",lambda p:[support(p)],"lead",1),
            ("same-line-duplicates",lambda p:[support(p),support(p)],"lead",1),
            ("three-valid-lines",lambda p:[support(p),support(p,line="3",budget="100,000.00")],"lead",2),
            ("valid-summary",lambda p:[support(p),tender_only(p,notice_only=True)],"lead",1),
            ("missing-other-budget",lambda p:[support(p,budget="")],"veto",0),
            ("zero-other-budget",lambda p:[support(p,budget="0")],"veto",0),
            ("malformed-other-budget",lambda p:[support(p,budget="7,0.00")],"veto",0),
            ("negative-other-budget",lambda p:[support(p,budget="-0.01")],"veto",0),
            ("fraction-other-budget",lambda p:[support(p,budget="1.001")],"veto",0),
            ("over-notice-other-budget",lambda p:[support(p,budget="100,000.01")],"veto",0),
            ("missing-item-name",lambda p:[support(p,**{"Item Name":""})],"veto",0),
            ("quantity-unknown",lambda p:[support(p,**{"Quantity":"0"})],"veto",0),
            ("quantity-alphabetic",lambda p:[support(p,**{"Quantity":"N/A"})],"veto",0),
            ("item-uom-missing",lambda p:[support(p,**{"UOM":""})],"veto",0),
            ("unsafe-item",lambda p:[support(p,**{"Item Name":"item\ufffd"})],"veto",0),
            ("malformed-ordinal",lambda p:[support(p,line="01")],"veto",0),
            ("missing-ordinal-item-bearing",lambda p:[support(p,line="")],"veto",0),
            ("contradictory-abc",lambda p:[support(p,**{ABC:"99,000.00"})],"veto",0),
            ("same-numeric-abc-different-literal",lambda p:[support(p,**{ABC:"100000.00"})],"veto",0),
            ("missing-abc-on-other-line",lambda p:[support(p,**{ABC:""})],"veto",0),
            ("notice-context-conflict",lambda p:[support(p,**{"Notice Title":"Different source notice"})],"veto",0),
            ("optional-notice-conflict",lambda p:[support(p,**{"Funding Instrument":"Different source instrument"})],"veto",0),
            ("duplicate-other-line-conflict",lambda p:[support(p),support(p,budget="70000.00")],"veto",0),
            ("duplicate-quantity-spelling",lambda p:[support(p),support(p,**{"Quantity":"7.0"})],"veto",0),
            ("other-line-orphan-award",lambda p:[support(p,**{REF:"malformed"})],"veto",0),
            ("unidentified-posted",lambda p:[support(p,**{REF:"",STATUS:"Posted"})],"veto",0),
            ("unresolved-no-line-award",lambda p:[support(p),tender_only(p,notice_only=True,**{STATUS:"Posted"})],"veto",0),
            ("third-line-malformed",lambda p:[support(p),support(p,line="3",budget="invalid")],"veto",0),
            ("unresolved-summary-item-cell",lambda p:[support(p),tender_only(p,notice_only=True,**{"Quantity":"1"})],"veto",0),
            ("true-placeholder-award-ref",lambda p:[support(p,**{REF:"0"})],"lead",1),
            ("explicit-opaque-zero-only-award-ref",lambda p:[support(p,**{REF:"000"})],"veto",0),
        ]
        rows=[];labels=[];leads=[]
        for i,(name,additional,outcome,nlines) in enumerate(scenarios):
            p=candidate(str(92000+i),str(93000+i));ordinal=len(rows)+1
            added=additional(p);rows.extend([p,*added])
            labels.extend([COMPLETE,*([UNUSABLE]*len(added))])
            if outcome=="lead":leads.append((p,ordinal,nlines))
        source=self.source(rows);stage=self.stage([("2026Q4",source)])
        outcomes=Counter(x[2] for x in scenarios);n=len(scenarios)
        result,_,editions=self.audit(stage,coverage(labels,awards=n,ambiguous=0,assessed=outcomes["lead"],
            bound_digest=n,ambiguous_digest=0,assessed_digest=outcomes["lead"],veto=outcomes["veto"],
            insufficient=outcomes["insufficient"],at_below=0,above=0,flagged_digest=len(leads),
            flagged_awards=len(leads),flagged_lines=len(leads),flagged_tenders=len(leads)))
        self.assertEqual(result["leads"],[self.lead(editions,source,p,[("2026Q4",n,p)],other_lines=count)
                                         for p,n,count in leads])
        self.assertNotIn(PRIVATE,json.dumps(result))

    def test_other_distinct_awards_do_not_sum_or_replace_scope_but_malformed_siblings_veto(self):
        # Other complete Award amounts may be larger or smaller. They are
        # each independent role comparisons, not an aggregate over the line.
        p=candidate("94001","94101")
        a=other_award(p,"94102",line="2",amount="10,000.00") # proper second line, below Item Budget
        b=other_award(p,"94103",line="1",amount="90,000.00") # same line, another narrow lead
        c=other_award(p,"94104",line="1",amount="100,000.01") # separate above-notice comparison
        rows=[p,a,b,c]
        labels=[COMPLETE]*4
        cases=[
            ("Cancel",{},True,NONPOSTED),
            ("Cancelled",{},True,NONPOSTED),
            ("In-Preparation",{},True,NONPOSTED),
            ("Posted",{"Award Title":""},False,INCOMPLETE),
            ("Posted",{AMOUNT:""},False,INCOMPLETE),
            ("Posted",{"Award Date":"31/02/2026"},False,INCOMPLETE),
            ("Posted",{"Awardee Organization Name":"N/A"},False,INCOMPLETE),
            ("posted",{},False,NONPOSTED),
            ("Unknown",{},False,NONPOSTED),
            ("",{},False,NONPOSTED),
        ]
        expected=[]
        for i,(status,change,ok,label) in enumerate(cases):
            q=candidate(str(94200+i),str(94400+2*i))
            sibling=other_award(q,str(94401+2*i),**{STATUS:status,**change})
            ordinal=len(rows)+1;rows.extend((q,sibling));labels.extend((COMPLETE,label))
            if ok:expected.append((q,ordinal))
        source=self.source(rows);stage=self.stage([("2026Q4",source)])
        n=len(cases);valid=sum(x[2] for x in cases);lead_count=2+valid
        result,_,editions=self.audit(stage,coverage(labels,awards=4+2*n,ambiguous=0,assessed=4+valid,
            bound_digest=4+2*n,ambiguous_digest=0,assessed_digest=4+valid,veto=n-valid,
            insufficient=0,at_below=1,above=1,flagged_digest=lead_count,flagged_awards=lead_count,
            flagged_lines=1+valid,flagged_tenders=1+valid))
        exact=[self.lead(editions,source,p,[("2026Q4",1,p)]),
               self.lead(editions,source,b,[("2026Q4",3,b)],amount="9000000",difference="7000000")]
        exact.extend(self.lead(editions,source,q,[("2026Q4",n,q)]) for q,n in expected)
        self.assertEqual(result["leads"],exact)
        self.assertEqual(result["leads"][0]["contract_amount_centavos"],"3000000")
        self.assertEqual(result["leads"][1]["contract_amount_centavos"],"9000000")

    def test_all_same_award_history_is_one_complete_literal_scope_without_cross_file_stitching(self):
        scenarios=[
            ("same-raw-award-spelling",{},COMPLETE,"assessed"),
            ("different-raw-contract-spelling",{AMOUNT:"30000.00"},COMPLETE,"ambiguous"),
            ("different-contract",{AMOUNT:"31,000.00"},COMPLETE,"ambiguous"),
            ("other-valid-bid",{BID:"999001"},COMPLETE,"ambiguous"),
            ("other-valid-line",{LINE:"3"},COMPLETE,"ambiguous"),
            ("missing-bid",{BID:""},UNRESOLVED,"unassessed"),
            ("malformed-bid",{BID:"not-a-reference"},UNRESOLVED,"unassessed"),
            ("malformed-line",{LINE:"01"},UNRESOLVED,"unassessed"),
            ("cancelled",{STATUS:"Cancel"},NONPOSTED,"unassessed"),
            ("not-literal-posted",{STATUS:"posted"},NONPOSTED,"unassessed"),
            ("missing-contract",{AMOUNT:""},INCOMPLETE,"unassessed"),
            ("missing-item",{ITEM:""},INCOMPLETE,"unassessed"),
            ("missing-abc",{ABC:""},INCOMPLETE,"unassessed"),
            ("missing-award-title",{"Award Title":"N/A"},INCOMPLETE,"unassessed"),
            ("invalid-award-date",{"Award Date":"31/02/2026"},INCOMPLETE,"unassessed"),
            ("unsafe-optional",{"Funding Instrument":"bad\ufffd"},INCOMPLETE,"unassessed"),
            ("raw-award-date-spelling",{"Award Date":"20/10/2026 08:30 AM"},COMPLETE,"ambiguous"),
            ("optional-value-conflict",{"Contract End Date":"22/11/2026"},COMPLETE,"ambiguous"),
            ("raw-name-normalization-only",{"Awardee Organization Name":"Cafe\u0301 Fictional Supplier"},COMPLETE,"ambiguous"),
            ("same-canonical-bid-other-spelling",None,COMPLETE,"ambiguous"),
        ]
        a=[];b=[];labels_a=[];labels_b=[]
        for i,(name,change,label,outcome) in enumerate(scenarios):
            p=candidate(str(95000+i),str(96000+i))
            if change is None:change={BID:"000"+p[BID]}
            q=dict(p,**{REF:" 000"+p[REF]+" ",**change})
            a.extend((p,support(p)))
            b.extend((q,support(q,line="2" if q[LINE]!="2" else "3")))
            labels_a.extend((COMPLETE,UNUSABLE));labels_b.extend((label,UNUSABLE))
        # Conflicting incomplete source observations cannot be stitched into
        # the selected roles. Neither contains a joint complete comparison.
        split=candidate("96991","96992")
        left=dict(split,**{AMOUNT:""});right=dict(split,**{ITEM:""})
        a.extend((left,support(left)));b.extend((right,support(right)))
        labels_a.extend((INCOMPLETE,UNUSABLE));labels_b.extend((INCOMPLETE,UNUSABLE))
        pa,pb=self.source(a),self.source(b)
        stage=self.stage([("2026Q4",pa),("2027Q1",pb)])
        n=len(scenarios)+1;amb=sum(x[3]=="ambiguous" for x in scenarios)
        result,_,editions=self.audit(stage,coverage(labels_a+labels_b,awards=n,ambiguous=amb,assessed=1,
            bound_digest=2*n,ambiguous_digest=2*amb,assessed_digest=2,veto=0,insufficient=0,
            at_below=0,above=0,flagged_digest=2,flagged_awards=1,flagged_lines=1,flagged_tenders=1))
        expected=[self.lead(editions,pa,a[0],[("2026Q4",1,a[0])]),
                  self.lead(editions,pb,b[0],[("2027Q1",1,b[0])])]
        self.assertEqual(result["leads"],sorted(expected,key=lambda x:x["source_sha256"]))

    def test_exact_aliases_distinct_digests_and_insufficient_or_veto_scope_are_not_other_awards(self):
        p=candidate("00097001"," 00097101 ")
        copy_raw=dict(p,**{REF:"97101"})
        nonbuyer=dict(p,**{"Procuring Entity (PE)":"OTHER BUYER","Notice Title":PRIVATE+"\r\nnonbuyer"})
        same_number=tender_only(record("97101","0"),notice_only=True)
        a=[nonbuyer,p,support(p),copy_raw,same_number]
        b=[p,support(p),copy_raw]
        good_a=self.source(a);good_b=self.source(b)
        no_other_line=self.source([p,copy_raw,tender_only(p,notice_only=True)])
        bad_scope=self.source([p,support(p,budget="100,000.01")])
        only_other_line=self.source([support(p)])
        editions=[("2026Q4",good_a),("2027Q1",good_a),("2027Q2",good_b),
                  ("2027Q3",no_other_line),("2027Q4",no_other_line),
                  ("2028Q1",bad_scope),("2028Q2",only_other_line)]
        stage=self.stage(editions)
        labels=[COMPLETE,UNUSABLE,COMPLETE,UNUSABLE]*2+[COMPLETE,UNUSABLE,COMPLETE]
        labels += [COMPLETE,COMPLETE,UNUSABLE]*2+[COMPLETE,UNUSABLE]+[UNUSABLE]
        result,rows,meta=self.audit(stage,coverage(labels,awards=1,ambiguous=0,assessed=1,
            bound_digest=4,ambiguous_digest=0,assessed_digest=2,veto=1,insufficient=1,
            at_below=0,above=0,flagged_digest=2,flagged_awards=1,flagged_lines=1,flagged_tenders=1))
        expected=[self.lead(meta,good_a,p,[(r,n,a[n-1]) for r in ("2026Q4","2027Q1") for n in (2,4)]),
                  self.lead(meta,good_b,p,[("2027Q2",1,p),("2027Q2",3,copy_raw)])]
        self.assertEqual(result["leads"],sorted(expected,key=lambda x:x["source_sha256"]))
        self.assertTrue(any(e["case_ids"]=={"tender":"philgeps:tender:97101"} for e in rows))
        self.assertNotIn(PRIVATE,json.dumps(result))
        # A separate source with only a second line cannot prove same-digest
        # scope, even if the identical Award's one-line source was aliased.
        isolated=self.stage([("2026Q4",no_other_line),("2027Q1",no_other_line),
                             ("2027Q2",only_other_line)])
        r,_,_=self.audit(isolated,coverage([COMPLETE,COMPLETE,UNUSABLE]*2+[UNUSABLE],
            awards=1,ambiguous=0,assessed=0,bound_digest=1,ambiguous_digest=0,assessed_digest=0,
            veto=0,insufficient=1,at_below=0,above=0,flagged_digest=0,flagged_awards=0,flagged_lines=0,flagged_tenders=0))
        self.assertEqual(r["leads"],[])

    def test_strict_joint_row_context_amount_and_status_precedence_never_create_positive_lead(self):
        scenarios=[
            ({STATUS:"posted"},NONPOSTED),({STATUS:"Posted "},NONPOSTED),({STATUS:"Cancel"},NONPOSTED),
            ({BID:""},UNRESOLVED),({BID:"bad"},UNRESOLVED),({LINE:"01"},UNRESOLVED),({LINE:"１"},UNRESOLVED),
            ({ITEM:""},INCOMPLETE),({ITEM:"0.00"},INCOMPLETE),({ITEM:"-1"},INCOMPLETE),
            ({AMOUNT:""},INCOMPLETE),({AMOUNT:"1,25.00"},INCOMPLETE),({AMOUNT:"12₱5.00"},INCOMPLETE),
            ({AMOUNT:"1e5"},INCOMPLETE),({AMOUNT:"20000.001"},INCOMPLETE),({AMOUNT:"0"},INCOMPLETE),
            ({ABC:""},INCOMPLETE),({ABC:"not available"},INCOMPLETE),({ABC:"100000.001"},INCOMPLETE),
            ({"Quantity":"0"},INCOMPLETE),({"Quantity":"1e2"},INCOMPLETE),({"UOM":"N/A"},INCOMPLETE),
            ({"Solicitation No.":""},INCOMPLETE),({"Notice Title":"-"},INCOMPLETE),
            ({"Item Name":"bad\ufffd"},INCOMPLETE),({"Award Title":"unknown"},INCOMPLETE),
            ({"Awardee Organization Name":"N/A"},INCOMPLETE),({"Procurement Mode":""},INCOMPLETE),
            ({"Published Date":"31/02/2026"},INCOMPLETE),({"Closing Date":"invalid"},INCOMPLETE),
            ({"Award Date":""},INCOMPLETE),({"Published Date(Award)":"31/02/2026"},INCOMPLETE),
            ({"Funding Instrument":"unsafe\u200b"},INCOMPLETE),
            # Row precedence is fixed: malformed date/amount never repairs
            # nonposted status or an unresolved canonical link.
            ({STATUS:"Cancel",AMOUNT:"bad",BID:"bad"},NONPOSTED),
            ({BID:"bad",AMOUNT:"bad"},UNRESOLVED),
        ]
        rows=[];labels=[]
        for i,(change,label) in enumerate(scenarios):
            p=candidate(str(98000+i),str(99000+i),**change)
            rows.extend((p,support(p)));labels.extend((label,UNUSABLE))
        source=self.source(rows);stage=self.stage([("2026Q4",source)])
        n=len(scenarios)
        result,_,_=self.audit(stage,coverage(labels,awards=n,ambiguous=0,assessed=0,
            bound_digest=n,ambiguous_digest=0,assessed_digest=0,veto=0,insufficient=0,
            at_below=0,above=0,flagged_digest=0,flagged_awards=0,flagged_lines=0,flagged_tenders=0))
        self.assertEqual(result["leads"],[])

    def test_attested_exact_headers_known_optional_aliases_and_missing_proofs(self):
        p=candidate("10001","11001");rows=[p,support(p)]
        known=[HEADER_ALIASES.get(h,h) for h in COLUMNS if h!="Calendar Type"]
        source=self.source(rows,known);stage=self.stage([("2026Q4",source),("2027Q1",source)])
        good=coverage([COMPLETE,UNUSABLE]*2,awards=1,ambiguous=0,assessed=1,bound_digest=1,
            ambiguous_digest=0,assessed_digest=1,veto=0,insufficient=0,at_below=0,above=0,
            flagged_digest=1,flagged_awards=1,flagged_lines=1,flagged_tenders=1)
        result,events,editions=self.audit(stage,good)
        self.assertEqual(result["leads"],[self.lead(editions,source,p,[("2026Q4",1,p),("2027Q1",1,p)],absent=("calendar_type",))])
        refused=coverage([UNATTESTED,UNUSABLE]*2,awards=1,ambiguous=0,assessed=0,
            bound_digest=1,ambiguous_digest=0,assessed_digest=0,veto=0,insufficient=0,at_below=0,
            above=0,flagged_digest=0,flagged_awards=0,flagged_lines=0,flagged_tenders=0)
        for remove in ("raw_field_count","unavailable_optional_fields","national_records"):
            with self.subTest(remove=remove):
                meta=copy.deepcopy(editions)
                if remove=="national_records":meta[1]["count"].pop(remove)
                else:meta[1].pop(remove)
                r=AUDIT(events,meta)
                self.assertEqual(r,{"schema_version":1,"status":"unavailable","coverage":refused,"leads":[]})
        for headers in ([*COLUMNS,"Unknown extra heading"],[*COLUMNS,HEADER_ALIASES["Funding Source"]],
                        [h for h in COLUMNS if h!="Solicitation No."]):
            intake=self.source(rows,headers);s=self.stage([("2026Q4",intake)])
            r,_,_=self.audit(s,coverage([UNATTESTED,UNUSABLE],awards=1,ambiguous=0,assessed=0,
                bound_digest=1,ambiguous_digest=0,assessed_digest=0,veto=0,insufficient=0,at_below=0,above=0,
                flagged_digest=0,flagged_awards=0,flagged_lines=0,flagged_tenders=0))
            self.assertEqual(r["leads"],[])


    def test_other_digest_unattested_or_different_present_fields_withholds_global_award(self):
        p=candidate("11101","11201");rows=[p,support(p)]
        a=self.source(rows)
        unattested=self.source(rows,[*COLUMNS,"Unknown extra heading"])
        stage=self.stage([("2026Q4",a),("2027Q1",unattested)])
        result,_,_=self.audit(stage,coverage([COMPLETE,UNUSABLE,UNATTESTED,UNUSABLE],
            awards=1,ambiguous=0,assessed=0,bound_digest=2,ambiguous_digest=0,assessed_digest=0,
            veto=0,insufficient=0,at_below=0,above=0,flagged_digest=0,flagged_awards=0,flagged_lines=0,flagged_tenders=0))
        self.assertEqual(result["leads"],[])
        known=self.source(rows,[h for h in COLUMNS if h!="Calendar Type"])
        stage=self.stage([("2026Q4",a),("2027Q1",known)])
        result,_,_=self.audit(stage,coverage([COMPLETE,UNUSABLE]*2,
            awards=1,ambiguous=1,assessed=0,bound_digest=2,ambiguous_digest=2,assessed_digest=0,
            veto=0,insufficient=0,at_below=0,above=0,flagged_digest=0,flagged_awards=0,flagged_lines=0,flagged_tenders=0))
        self.assertEqual(result["leads"],[])

    def test_full_envelope_typed_ids_alias_inventory_and_national_counts_fail_whole(self):
        p=candidate("12001","13001")
        source=self.source([p,support(p)])
        stage=self.stage([("2026Q4",source),("2027Q1",source)])
        base,events,meta=self.audit(stage)
        self.assertEqual(len(base["leads"]),1)
        # All mutations target real staged rows, including a line required for
        # the positive scope, and never a preferred selected-row projection.
        changes=[
            lambda x:x.update(source_release="2028Q1"),
            lambda x:x.update(source_record_number="0"),
            lambda x:x.update(source_record_number="01"),
            lambda x:x.update(source_record_number=1),
            lambda x:x.update(source_record_number="3"),
            lambda x:x.update(observed_at="2027-01-01T00:00:00Z"),
            lambda x:x.pop("case_ids"),
            lambda x:x.update(unknown_key="private"),
            lambda x:x["case_ids"].update(award="philgeps:award:999"),
            lambda x:x["case_ids"].update(tender="philgeps:award:12001"),
            lambda x:x["publication_dates"].update(published_date="2027-01-01"),
            lambda x:x["values"].pop("contract_end_date"),
            lambda x:x["values"].update(extra_field="private"),
            lambda x:x["values"].update(contract_amount_php=123),
            lambda x:x["values"].update(buyer="RIVAL BUYER"),
            lambda x:x["values"].update(area_of_delivery="Unshown raw disagreement"),
        ]
        for i,change in enumerate(changes):
            broken=copy.deepcopy(events);change(broken[0])
            with self.subTest(event=i),self.assertRaises(ValueError):AUDIT(broken,meta)
        for broken in (events[:-1],events+[events[0]],events[:1]+events[2:]):
            with self.assertRaises(ValueError):AUDIT(broken,meta)
        metadata_changes=[
            lambda x:x[0]["count"].update(tagum_line_item_rows=1),
            lambda x:x[0]["count"].update(tagum_line_item_rows=True),
            lambda x:x[0]["count"].update(national_records=0),
            lambda x:x[0]["count"].update(national_records=3),
            lambda x:x[0].update(raw_field_count=True),
            lambda x:x[0].update(unavailable_optional_fields=["calendar_type","calendar_type"]),
            lambda x:x.append(copy.deepcopy(x[0])),
        ]
        for i,change in enumerate(metadata_changes):
            broken=copy.deepcopy(meta);change(broken)
            with self.subTest(metadata=i),self.assertRaises(ValueError):AUDIT(events,broken)
        known=self.source([p,support(p)],[h for h in COLUMNS if h!="Calendar Type"])
        _,missing_rows,missing_meta=self.audit(self.stage([("2026Q4",known)]))
        missing_rows[0]["values"]["calendar_type"]="Invented absent field"
        with self.assertRaises(ValueError):AUDIT(missing_rows,missing_meta)

    def test_legacy_projection_cannot_count_as_second_numbered_line_or_award(self):
        fixture=staging.RefreshSnapshotTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        base=fixture.fixture_base()
        p=candidate("14001","15001")
        source=fixture.source("only-one-budget-line.csv",p)
        stage,_=fixture.stage(base,source,"single-line-history","2026Q4")
        result,events,meta=self.audit(stage,coverage([COMPLETE],awards=1,ambiguous=0,assessed=0,
            bound_digest=1,ambiguous_digest=0,assessed_digest=0,veto=0,insufficient=1,at_below=0,
            above=0,flagged_digest=0,flagged_awards=0,flagged_lines=0,flagged_tenders=0,legacy=1))
        legacy,=[e for e in events if e["value_origin"]=="legacy_csv_projection"]
        # The projected legacy row is not an original decoded line, even if
        # its cells look exactly like a coherent numbered support.
        legacy["values"]={v:support(p)[k] for k,v in COLUMNS.items()}
        legacy["case_ids"]={"tender":"philgeps:tender:14001"}
        self.assertEqual(AUDIT(events,meta),result)
        self.assertEqual(result["leads"],[])

    def test_bounded_output_guards_refuse_entire_comparison_not_partial_or_truncated(self):
        p=candidate("16001","17001");q=candidate("16002","17002")
        original=self.source([p,support(p),q,support(q)])
        stage=self.stage([("2026Q4",original),("2027Q1",original)])
        result,rows,editions=self.audit(stage)
        self.assertEqual(len(result["leads"]),2)
        total_citations=sum(len(lead["observations"]) for lead in result["leads"])
        chars=sum(len(json.dumps(lead,ensure_ascii=True,separators=(",",":"),allow_nan=False))
                  for lead in result["leads"])
        for key,bound in (("_MAX_LEADS",2),("_MAX_CITATIONS",total_citations),("_MAX_LEAD_CHARS",chars)):
            with self.subTest(key=key):
                with patch.object(engine,key,bound):
                    self.assertEqual(AUDIT(rows,editions),result)
                with patch.object(engine,key,bound-1),self.assertRaises(ValueError):
                    AUDIT(rows,editions)

    def test_guidance_distinguishes_recorded_roles_missing_scope_and_no_clearance(self):
        # Guard meaning without hard-wiring editorial punctuation.
        text=(engine.REVIEWER_CHECK+" "+engine.LIMITATIONS).casefold()
        for phrase in ("item budget","notice abc","contract amount","not clearance","payment"):
            self.assertIn(phrase,text)


if __name__=="__main__":
    unittest.main()
