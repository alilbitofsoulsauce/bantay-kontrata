"""Strict repeated Award-reference fingerprint screening on synthetic staged extracts.

Actual refresh importer + decoded observation archive, never a merged price
total or a source authentication. Every expected group/partition is labelled
from constructed literal rows rather than the production classifier.
"""
from collections import Counter
import copy
import csv
import itertools
import json
import random
import unittest
from unittest.mock import patch

import test_refresh_official as staging
import award_repeated_fingerprint_audit as engine
from integration import BUYER
from refresh_official import COLUMNS, HEADER_ALIASES, LINE_FILE
from source_observations import OBSERVATIONS_FILE, sha256

AUDIT = engine.audit_award_repeated_fingerprints
REF, BID, LINE = "Award Reference No.", "Bid Reference No.", "Line Item No"
STATUS = "Award Notice Status"
UNUSABLE = "unusable_award_rows"
UNATTESTED = "header_unattested_award_rows"
NONPOSTED = "nonposted_award_rows"
UNRESOLVED = "unresolved_award_rows"
INCOMPLETE = "incomplete_fingerprint_award_rows"
COMPLETE = "complete_fingerprint_award_rows"
ROW_KEYS = (UNUSABLE,UNATTESTED,NONPOSTED,UNRESOLVED,INCOMPLETE,COMPLETE)
AWARD_FIELDS = tuple(COLUMNS)[tuple(COLUMNS).index(REF):]
CORE = (
    "buyer","bid_reference","solicitation_number","notice_title","classification",
    "procurement_mode","published_date","closing_date","approved_budget_php",
    "line_item_number","item_name","quantity","unit_of_measure","item_budget_php",
    "award_title","awardee","award_date","award_published_date","contract_amount_php",
    "award_notice_status",
)
SOURCE_TO_MAPPED = dict(COLUMNS)
MAPPED_TO_SOURCE = {v:k for k,v in COLUMNS.items()}
FINGERPRINT = tuple(v for v in COLUMNS.values() if v!="award_reference")


def record(bid,award,line="1",**overrides):
    # Populate all 37 mapped fields, including source context that is not
    # displayed in the compact lead. All data is fictional.
    row = {
        "Procuring Entity (PE)":BUYER,"Region":"SYN-XI","Province":"Synthetic province",
        "City/Municipality":"Synthetic city","Bid Reference No.":str(bid),
        "Solicitation No.":"SYN-SOL-"+str(bid),"Notice Title":"Synthetic pump notice "+str(bid),
        "Classification":"Goods","Procurement Mode":"Public Bidding","Business Category":"Synthetic equipment",
        "Procurement Category":"Synthetic procurement","Funding Source":"Synthetic fund",
        "Funding Instrument":"Synthetic instrument","Applicable Procurement Rules":"Synthetic rules",
        "Approved Budget of the Contract":"100,000.00","Published Date":"01/10/2026",
        "Closing Date":"19/10/2026","Area of Delivery":"PRIVATE_OPTIONAL_DELIVERY_SITE,\r\nsecond segment",
        "Contract Duration":"30","Delivery Period":"15","Calendar Type":"Calendar days",
        "Line Item No":str(line),"Item Name":'Pump &amp; valve, "quoted" second segment',
        "Quantity":"100","UOM":"piece","Item Budget":"60,000.00","Bid Notice Status":"Awarded",
        "Award Reference No.":str(award),"Award Title":"Synthetic Award title",
        "Published Date(Award)":"22/10/2026","Award Date":"20/10/2026",
        "Contract Amount":"20,000.00","Award Notice Status":"Posted",
        "Notice to Proceed Date":"23/10/2026","Contract Effectivity Date":"23/10/2026",
        "Contract End Date":"21/11/2026","Awardee Organization Name":"Café Fictional Supplier",
    }
    assert set(row)==set(COLUMNS)
    row.update(overrides)
    return row


def tender_only(row, *, notice_only=False, **overrides):
    supplied=dict(row)
    supplied.update({f:"" for f in AWARD_FIELDS})
    if notice_only:
        supplied.update({f:"" for f in ("Line Item No","Item Name","Quantity","UOM","Item Budget")})
    supplied.update(overrides)
    return supplied


def line_two(row,award):
    return dict(row,**{REF:str(award),LINE:"2","Item Name":"Separate numbered item",
                       "Quantity":"4","Item Budget":"30,000.00"})


def archive(stage):
    office=stage/"official"
    return ([json.loads(line) for line in (office/OBSERVATIONS_FILE).read_text(encoding="utf-8").splitlines()],
            staging.json_file(office/"provenance.json")["files"])


def coverage(labels, *, awards, ambiguous, assessed, bound_digest, assessed_digest,
             veto, groups, leads, flagged_digest, flagged_awards, bid_lines, tenders, legacy=1):
    c=Counter(labels)
    decoded=sum(c.values())
    return {
        "source_rows":decoded+legacy,"decoded_rows":decoded,"legacy_rows":legacy,
        **{key:c[key] for key in ROW_KEYS},
        "bound_awards":awards,"ambiguous_awards":ambiguous,"assessed_awards":assessed,
        "unassessed_awards":awards-ambiguous-assessed,"bound_digest_awards":bound_digest,
        "assessed_digest_awards":assessed_digest,"scope_veto_digest_awards":veto,
        "assessed_fingerprint_groups":groups,"lead_groups":leads,"flagged_digest_awards":flagged_digest,
        "flagged_awards":flagged_awards,"flagged_bid_line_pairs":bid_lines,"flagged_tenders":tenders,
    }


class AwardRepeatedFingerprintAuditTests(unittest.TestCase):
    def setUp(self):
        self.f=staging.RefreshSnapshotTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.base=self.f.fixture_base()
        self.serial=itertools.count()
        # Preserve the fixture\'s actual reconciled archive/legacy anchor;
        # changing it would make staging fail before the audit can run.

    def stage(self,rows,*,base=None,quarter="2026Q4",headings=None):
        i=next(self.serial)
        if headings is None:
            original=self.f.source(f"source-{i}.csv",*rows)
        else:
            # Explicit known header alias/absence or unknown additional field.
            fields=list(headings)
            values=[{h:row.get(h,row.get(next((k for k,v in HEADER_ALIASES.items() if v==h),h),""))
                       for h in fields} for row in rows]
            original=staging.csv_file(self.f.root/f"source-{i}.csv",fields,values)
        result,_=self.f.stage(self.base if base is None else base,original,f"staged-{i}",quarter)
        return original,result

    def audit(self,stage,expected=None):
        rows,editions=archive(stage)
        before=copy.deepcopy((rows,editions))
        result=AUDIT(iter(rows),iter(editions))
        self.assertEqual((rows,editions),before)
        self.assertEqual(result,AUDIT(reversed(rows),editions[::-1]))
        self.assertEqual(set(result),{"schema_version","status","coverage","leads"})
        self.assertEqual(result["schema_version"],1)
        self.assertIn("not clearance",engine.LIMITATIONS)
        self.assertIn("not a quantity awarded",engine.LIMITATIONS)
        self.assertIn("not verification of supplier identity",engine.LIMITATIONS)
        self.assertIn("not summed",engine.LIMITATIONS)
        self.assertIn("per-item Contract Numbers",engine.REVIEWER_CHECK)
        c=result["coverage"]
        self.assertTrue(all(type(v) is int and v>=0 for v in c.values()),c)
        self.assertEqual(c["source_rows"],c["decoded_rows"]+c["legacy_rows"])
        self.assertEqual(c["decoded_rows"],sum(c[k] for k in ROW_KEYS))
        self.assertEqual(c["bound_awards"],c["assessed_awards"]+c["ambiguous_awards"]+c["unassessed_awards"])
        self.assertLessEqual(c["assessed_digest_awards"]+c["scope_veto_digest_awards"],c["bound_digest_awards"])
        self.assertLessEqual(c["flagged_digest_awards"],c["assessed_digest_awards"])
        self.assertLessEqual(c["flagged_awards"],c["assessed_awards"])
        self.assertLessEqual(c["lead_groups"],c["assessed_fingerprint_groups"])
        self.assertEqual(c["lead_groups"],len(result["leads"]))
        self.assertEqual(result["status"],"assessed" if c["assessed_digest_awards"] else "unavailable")
        if expected is not None:self.assertEqual(c,expected)
        return result,rows,editions

    def citation(self,editions,original,release,n,raw):
        digest=sha256(original)
        stamp,=[e["observed_at"] for e in editions if e["release"]==release and e["source_sha256"]==digest]
        return {"source_release":release,"source_sha256":digest,"source_record_number":str(n),
                "observed_at":stamp,"raw_award_reference":raw[REF]}

    def expected_lead(self,editions,original,raw,member_rows,*,absent=()):
        # The 20 disclosed common raw fields are intentionally not all 36
        # compared fields. Preserve the original lexical values verbatim.
        bid=str(int(raw[BID]))
        members=[]
        for ref,observations in sorted(member_rows.items(),key=lambda x:(len(x[0]),x[0])):
            citations=[self.citation(editions,original,release,ordinal,row)
                       for release,ordinal,row in observations]
            citations.sort(key=lambda x:(x["source_release"],x["source_sha256"],
                                          len(x["source_record_number"]),x["source_record_number"]))
            members.append({"case_id":"philgeps:award:"+ref,"award_reference":ref,"observations":citations})
        return {"tender_case_id":"philgeps:tender:"+bid,"bid_reference":bid,"line_item_number":raw[LINE],
                "source_sha256":sha256(original),"status":"distinct_posted_award_references_repeat_recorded_fields",
                "fingerprint_fields":[f for f in FINGERPRINT if f not in absent],
                "raw_cells":{f:raw[MAPPED_TO_SOURCE[f]] for f in CORE},"members":members}

    def test_real_import_3_members_distinct_digest_aliases_and_singletons(self):
        p=record("88001","88101")
        other=record("88101","0",**{"Notice Title":"PRIVATE_SAME_NUMBER_TENDER"})
        lone=record("88006","88106")
        cross=record("88007","88107")
        a=[
            dict(p,**{"Procuring Entity (PE)":"OTHER BUYER","Award Title":"PRIVATE_NONBUYER\r\nmultiline"}), # 1
            p,dict(p,**{REF:"88102"}),dict(p,**{REF:"88103"}),dict(p,**{REF:" 00088101 "}), # 2-5
            tender_only(p),line_two(p,"88104"),dict(p,**{REF:"88105","Awardee Organization Name":"PRIVATE_UNRELATED_SUPPLIER"}),
            tender_only(other,notice_only=True),lone,dict(lone),cross,tender_only(p,notice_only=True),
        ]
        b=[
            dict(p,**{"Procuring Entity (PE)":"OTHER BUYER","Award Title":"PRIVATE_DIFFERENT_ORIGINAL"}),
            dict(p,**{REF:"88102"}),dict(p,**{REF:"00088101"}),tender_only(p),
            dict(cross,**{REF:"88108"}),lone,
        ]
        pa,s1=self.stage(a)
        pb,s2=self.stage(b,base=s1,quarter="2027Q1")
        original_report,_,editions=self.audit(s2,coverage([COMPLETE]*13+[UNUSABLE]*4,
            awards=8,ambiguous=0,assessed=8,bound_digest=11,assessed_digest=11,
            veto=0,groups=8,leads=2,flagged_digest=5,flagged_awards=3,bid_lines=1,tenders=1))
        # Same source bytes under another release alias: preserve the exact
        # edition-specific row/stamp citations, not another physical group.
        alias,_=self.f.stage(s2,pa,"alias-source","2027Q2")
        result,rows,meta=self.audit(alias,coverage([COMPLETE]*22+[UNUSABLE]*7,
            awards=8,ambiguous=0,assessed=8,bound_digest=11,assessed_digest=11,
            veto=0,groups=8,leads=2,flagged_digest=5,flagged_awards=3,bid_lines=1,tenders=1))
        member_a={key:[(release,n,a[n-1]) for release in ("2026Q4","2027Q2") for n in ns]
                  for key,ns in {"88101":[2,5],"88102":[3],"88103":[4]}.items()}
        member_b={"88101":[("2027Q1",3,b[2])],"88102":[("2027Q1",2,b[1])]}
        expected=[self.expected_lead(meta,pa,p,member_a),self.expected_lead(meta,pb,p,member_b)]
        self.assertEqual(sorted(result["leads"],key=lambda l:l["source_sha256"]),
                         sorted(expected,key=lambda l:l["source_sha256"]))
        for group in result["leads"]:
            self.assertEqual(list(group["raw_cells"]),list(CORE))
            self.assertEqual(group["raw_cells"]["contract_amount_php"],"20,000.00")
            self.assertEqual(group["raw_cells"]["approved_budget_php"],"100,000.00")
            self.assertEqual(group["raw_cells"]["item_budget_php"],"60,000.00")
            self.assertEqual(group["raw_cells"]["quantity"],"100")
            self.assertNotIn("award_reference",group["raw_cells"])
        text=json.dumps(result)
        for secret in ("PRIVATE_NONBUYER","PRIVATE_SAME_NUMBER_TENDER","PRIVATE_DIFFERENT_ORIGINAL","PRIVATE_OPTIONAL_DELIVERY_SITE",
                       "PRIVATE_UNRELATED_SUPPLIER"):
            self.assertNotIn(secret,text)
        observed_members={m["award_reference"] for lead in result["leads"] for m in lead["members"]}
        self.assertTrue(observed_members.isdisjoint({"88999","88104","88105","88106","88107","88108"}))
        self.assertTrue(any(x["case_ids"]=={"tender":"philgeps:tender:88101"} for x in rows))
        # A legacy projection can look exactly like another canonical member,
        # but its origin is not decoded evidence. Change only a disposable
        # in-memory copy, never the staged archive/legacy reconciliation.
        ghost=copy.deepcopy(rows)
        legacy,=[e for e in ghost if e["value_origin"]=="legacy_csv_projection"]
        legacy["values"]={v:record("88001","88999")[k] for k,v in COLUMNS.items()}
        legacy["case_ids"]={"award":"philgeps:award:88999","tender":"philgeps:tender:88001"}
        self.assertEqual(AUDIT(ghost,meta),result)
        self.assertNotEqual(sha256(pa),sha256(pb))
        self.assertEqual([len(x["members"]) for x in sorted(original_report["leads"],key=lambda l:l["source_sha256"])],
                         [len(x["members"]) for x in sorted(result["leads"],key=lambda l:l["source_sha256"])])
        shuffled=list(rows);random.Random(8).shuffle(shuffled)
        self.assertEqual(result,AUDIT(shuffled,meta))

    def test_all_same_award_history_must_be_one_complete_literal_fingerprint(self):
        # Later partial rows or status changes can't be joined as evidence;
        # independent source observations don't let us choose a preferred row.
        variants=[
            ("same-id-spelling",{},COMPLETE,"keep"),
            ("other-award-title",{"Award Title":"Different valid Award title"},COMPLETE,"ambiguous"),
            ("other-awardee",{"Awardee Organization Name":"CAFÉ Fictional Supplier"},COMPLETE,"ambiguous"),
            ("other-bid",{BID:"999991"},COMPLETE,"ambiguous"),
            ("other-line",{LINE:"2"},COMPLETE,"ambiguous"),
            ("raw-bid-spelling",{BID:"00091005"},COMPLETE,"ambiguous"),
            ("cancel",{STATUS:"Cancel"},NONPOSTED,"unassessed"),
            ("unknown-status",{STATUS:""},NONPOSTED,"unassessed"),
            ("missing-link",{BID:""},UNRESOLVED,"unassessed"),
            ("malformed-line",{LINE:"01"},UNRESOLVED,"unassessed"),
            ("missing-payee",{"Awardee Organization Name":""},INCOMPLETE,"unassessed"),
            ("missing-solicitation",{"Solicitation No.":""},INCOMPLETE,"unassessed"),
            ("malformed-award-day",{"Award Date":"31/02/2026"},INCOMPLETE,"unassessed"),
            ("partial-competing-bid",{BID:"999992","Awardee Organization Name":""},INCOMPLETE,"ambiguous"),
        ]
        a,b=[],[]
        for i,(name,change,label,outcome) in enumerate(variants):
            first=record(91000+i,92000+2*i)
            second=dict(first,**{REF:str(92001+2*i)})
            a.extend((first,second));b.append(dict(first,**{REF:" 000"+first[REF],**change}))
        pa,s1=self.stage(a);_,s2=self.stage(b,base=s1,quarter="2027Q1")
        n=len(variants);amb=sum(x[3]=="ambiguous" for x in variants)
        result,_,meta=self.audit(s2,coverage([COMPLETE]*(2*n)+[x[2] for x in variants],
            awards=2*n,ambiguous=amb,assessed=n+1,bound_digest=3*n,assessed_digest=n+2,
            veto=0,groups=n+1,leads=1,flagged_digest=2,flagged_awards=2,bid_lines=1,tenders=1))
        expected=self.expected_lead(meta,pa,a[0],
            {a[0][REF]:[("2026Q4",1,a[0])],a[1][REF]:[("2026Q4",2,a[1])]})
        self.assertEqual(result["leads"],[expected])

    def test_same_digest_notice_and_numbered_line_scope_veto_not_whole_other_line(self):
        scenarios=[
            ("exact-line-tender",lambda p:tender_only(p),UNUSABLE,{1,2}),
            ("exact-notice-only",lambda p:tender_only(p,notice_only=True),UNUSABLE,{1,2}),
            ("competing-notice",lambda p:tender_only(p,**{"Notice Title":"Conflicting notice"}),UNUSABLE,set()),
            ("competing-line",lambda p:tender_only(p,**{"Quantity":"101"}),UNUSABLE,{2}),
            ("invalid-award-bearing",lambda p:dict(p,**{REF:"broken"}),UNUSABLE,{2}),
            ("unidentified-posted",lambda p:tender_only(p,**{STATUS:"Posted"}),UNUSABLE,{2}),
            ("placeholder-ref",lambda p:tender_only(p,**{REF:"0"}),UNUSABLE,{1,2}),
            ("explicit-zero-award-amount",lambda p:tender_only(p,**{"Contract Amount":"0"}),UNUSABLE,{2}),
            ("unresolved-tender-item",lambda p:tender_only(p,**{LINE:"01"}),UNUSABLE,set()),
            ("unresolved-unidentified-award",lambda p:tender_only(p,notice_only=True,**{REF:"bad",STATUS:"Posted"}),UNUSABLE,set()),
            ("rival-raw-bid",lambda p:tender_only(p,**{BID:"000"+p[BID]}),UNUSABLE,set()),
            ("other-cancelled-award",lambda p:dict(p,**{REF:"99771",STATUS:"Cancel"}),NONPOSTED,{1,2}),
            ("unresolved-canonical-award",lambda p:dict(p,**{REF:"99772",LINE:"01"}),UNRESOLVED,set()),
        ]
        rows=[];expected_rows={};surviving_lines=0;surviving_tenders=0
        for i,(name,competitor,label,surviving) in enumerate(scenarios):
            bid=str(93000+i);a=record(bid,str(94000+4*i))
            block=[a,dict(a,**{REF:str(94001+4*i)}),line_two(a,str(94002+4*i)),line_two(a,str(94003+4*i)),competitor(a)]
            start=len(rows)+1
            rows.extend(block)
            for line in surviving:
                j=(line-1)*2
                expected_rows[(bid,str(line))]=(block[j],{block[k][REF]:[("2026Q4",start+k,block[k])] for k in (j,j+1)})
            surviving_lines+=len(surviving);surviving_tenders+=bool(surviving)
        source,stage=self.stage(rows)
        n=len(scenarios);assessed=surviving_lines*2
        result,_,meta=self.audit(stage,coverage([COMPLETE]*(4*n)+[x[2] for x in scenarios],
            awards=4*n+2,ambiguous=0,assessed=assessed,bound_digest=4*n+2,assessed_digest=assessed,
            veto=4*n-assessed,groups=surviving_lines,leads=surviving_lines,flagged_digest=assessed,
            flagged_awards=assessed,bid_lines=surviving_lines,tenders=surviving_tenders))
        expected={key:self.expected_lead(meta,source,raw,members) for key,(raw,members) in expected_rows.items()}
        actual={(g["bid_reference"],g["line_item_number"]):g for g in result["leads"]}
        self.assertEqual(len(actual),len(result["leads"]))
        self.assertEqual(actual,expected)

    def test_scope_veto_is_per_physical_digest_not_global_same_award_history(self):
        p=record("95001","95101")
        q=dict(p,**{REF:"95102"})
        a,stage=self.stage([p,q,tender_only(p,**{"Item Budget":"61,000.00"})])
        b,stage=self.stage([q,p],base=stage,quarter="2027Q1")
        result,_,meta=self.audit(stage,coverage([COMPLETE]*4+[UNUSABLE],
            awards=2,ambiguous=0,assessed=2,bound_digest=4,assessed_digest=2,
            veto=2,groups=1,leads=1,flagged_digest=2,flagged_awards=2,bid_lines=1,tenders=1))
        self.assertEqual(result["leads"],[self.expected_lead(meta,b,p,
                         {p[REF]:[("2027Q1",2,p)],q[REF]:[("2027Q1",1,q)]})])
        self.assertNotEqual(sha256(a),sha256(b))

    def test_no_fuzzy_match_raw_amount_date_text_units_or_optional_cells(self):
        # Distinct valid Award-specific fingerprints are separate singletons.
        # Differing notice or line context vetoes the affected digest scope:
        # normalized equality, same cents/day and Unicode similarity cannot
        # equate either pair.
        changes=[
            ({"Contract Amount":"20000.0"},"singleton"),
            ({"Awardee Organization Name":"Cafe\u0301 Fictional Supplier"},"singleton"),
            ({"Awardee Organization Name":" CAFÉ Fictional Supplier "},"singleton"),
            ({"Award Title":"synthetic award title"},"singleton"),
            ({"Award Date":"20/10/2026 08:30 AM"},"singleton"),
            ({"Published Date(Award)":"22/10/2026 00:00"},"singleton"),
            ({"Notice to Proceed Date":"23/10/2026 00:00"},"singleton"),
            ({"Contract End Date":""},"singleton"),
            ({"Item Budget":"60000.00"},"veto"),
            ({"Quantity":"100.0"},"veto"),
            ({"UOM":"Piece"},"veto"),
            ({"Notice Title":"Different notice text"},"veto"),
            ({"Business Category":"Different optional literal"},"veto"),
            ({"Published Date":"01/10/2026 00:00"},"veto"),
        ]
        rows=[]
        for i,(change,_) in enumerate(changes):
            p=record(96000+i,97000+2*i)
            rows.extend((p,dict(p,**{REF:str(97001+2*i),**change})))
        # This diagnostic compares the recorded requirement context verbatim,
        # not executed quantity; generic lot UOM can be literal context.
        positive=record("96999","97998",**{"UOM":"lot","Quantity":"001.00"})
        rows.extend((positive,dict(positive,**{REF:"97999"})))
        source,stage=self.stage(rows)
        singleton=sum(out=="singleton" for _,out in changes)*2
        veto=sum(out=="veto" for _,out in changes)*2
        total=len(rows)
        result,_,meta=self.audit(stage,coverage([COMPLETE]*total,
            awards=total,ambiguous=0,assessed=singleton+2,bound_digest=total,assessed_digest=singleton+2,
            veto=veto,groups=singleton+1,leads=1,flagged_digest=2,flagged_awards=2,bid_lines=1,tenders=1))
        self.assertEqual(result["leads"],[self.expected_lead(meta,source,positive,
            {"97998":[("2026Q4",total-1,rows[-2])],"97999":[("2026Q4",total,rows[-1])]})])

    def test_strict_core_required_and_no_stitching_from_partial_award_rows(self):
        # Each pair has identical but insufficient recorded context. An absent
        # or malformed cell is not a negative finding or a synthetic match.
        invalid=[
            ({STATUS:"posted"},NONPOSTED),({STATUS:"Posted "},NONPOSTED),({STATUS:"Cancel"},NONPOSTED),
            ({BID:"bad"},UNRESOLVED),({BID:""},UNRESOLVED),({LINE:"0"},UNRESOLVED),({LINE:"01"},UNRESOLVED),
            ({LINE:"１"},UNRESOLVED),({"Solicitation No.":""},INCOMPLETE),
            ({"Notice Title":"N/A"},INCOMPLETE),({"Award Title":"unknown"},INCOMPLETE),
            ({"Classification":""},INCOMPLETE),({"Procurement Mode":"-"},INCOMPLETE),
            ({"Item Name":"\ufffd"},INCOMPLETE),({"UOM":""},INCOMPLETE),
            ({"Awardee Organization Name":"N/A"},INCOMPLETE),
            ({"Funding Instrument":"bad\ufffd"},INCOMPLETE),({"Calendar Type":"bad\u200b"},INCOMPLETE),
            ({"Quantity":"0"},INCOMPLETE),({"Quantity":"1e2"},INCOMPLETE),({"Quantity":"-1"},INCOMPLETE),
            ({"Contract Amount":"1,25.00"},INCOMPLETE),({"Contract Amount":"0"},INCOMPLETE),
            ({"Item Budget":"20.001"},INCOMPLETE),({"Approved Budget of the Contract":"0"},INCOMPLETE),
            ({"Award Date":"31/02/2026"},INCOMPLETE),({"Published Date(Award)":"2026-10-22"},INCOMPLETE),
            ({"Published Date":"01/10/2026 24:00"},INCOMPLETE),({"Closing Date":""},INCOMPLETE),
        ]
        rows=[]
        for i,(change,label) in enumerate(invalid):
            p=record(98000+i,99000+2*i,**change)
            rows.extend((p,dict(p,**{REF:str(99001+2*i)})))
        # No raw row has a complete joint fingerprint for either Award.
        p=record("98999","99991",**{"Awardee Organization Name":""})
        q=dict(p,**{REF:"99992"})
        rows.extend((p,q,dict(p,**{"Awardee Organization Name":"Synthetic supplier","Contract Amount":""}),
                          dict(q,**{"Awardee Organization Name":"Synthetic supplier","Contract Amount":""})))
        _,staged=self.stage(rows)
        awards=len(invalid)*2+2
        labels=[label for _,label in invalid for _ in range(2)]+[INCOMPLETE]*4
        result,_,_=self.audit(staged,coverage(labels,awards=awards,ambiguous=0,assessed=0,
            bound_digest=awards,assessed_digest=0,veto=0,groups=0,leads=0,flagged_digest=0,
            flagged_awards=0,bid_lines=0,tenders=0))
        self.assertEqual((result["status"],result["leads"]),("unavailable",[]))

    def test_attested_header_aliases_optional_layout_and_missing_national_count(self):
        a=record("87501","87511")
        b=dict(a,**{REF:"87512"})
        known_fields=[HEADER_ALIASES.get(h,h) for h in COLUMNS if h!="Calendar Type"]
        source,known=self.stage([a,b],headings=known_fields)
        result,rows,meta=self.audit(known,coverage([COMPLETE]*2,awards=2,ambiguous=0,assessed=2,
            bound_digest=2,assessed_digest=2,veto=0,groups=1,leads=1,flagged_digest=2,
            flagged_awards=2,bid_lines=1,tenders=1))
        expected=self.expected_lead(meta,source,a,{a[REF]:[("2026Q4",1,a)],b[REF]:[("2026Q4",2,b)]},
                                    absent=("calendar_type",))
        self.assertEqual(result["leads"],[expected])
        damaged=copy.deepcopy(rows)
        event=next(r for r in damaged if r["value_origin"]=="decoded_source_cells")
        event["values"]["calendar_type"]="Impossible nonempty absent heading"
        with self.assertRaises(ValueError):AUDIT(damaged,meta)
        alias,_=self.f.stage(known,source,"known-alias","2027Q1")
        alias_rows,alias_meta=archive(alias)
        for name in ("raw_field_count","unavailable_optional_fields","national_records"):
            bad=copy.deepcopy(alias_meta)
            entry,=[e for e in bad if e["release"]=="2027Q1"]
            if name=="national_records":entry["count"].pop(name)
            else:entry.pop(name)
            withheld=AUDIT(alias_rows,bad)
            self.assertEqual((withheld["status"],withheld["leads"]),("unavailable",[]))
            self.assertEqual(withheld["coverage"]["header_unattested_award_rows"],4,name)
        missing=[h for h in COLUMNS if h!="Solicitation No."]
        _,stage=self.stage([a,b],headings=missing)
        doc,_,_=self.audit(stage)
        self.assertEqual((doc["status"],doc["leads"]),("unavailable",[]))
        self.assertEqual(doc["coverage"][UNATTESTED],2)
        extra="Alternate award reference"
        _,stage=self.stage([{**a,extra:"88701"},{**b,extra:"88702"}],headings=[*COLUMNS,extra])
        doc,_,_=self.audit(stage)
        self.assertEqual((doc["status"],doc["leads"]),("unavailable",[]))
        self.assertEqual(doc["coverage"][UNATTESTED],2)
        # Absent optional column and present blank are different layouts.
        # A consistent canonical Award cannot borrow the other layout.
        _,stage=self.stage([dict(a,**{"Calendar Type":""}),dict(b,**{"Calendar Type":""})],
                           base=known,quarter="2027Q1")
        doc,_,_=self.audit(stage)
        self.assertEqual((doc["status"],doc["leads"]),("unavailable",[]))
        self.assertEqual((doc["coverage"]["ambiguous_awards"],doc["coverage"]["assessed_awards"]),(2,0))
        # A later unknown layout refutes the whole same-Award evidence scope,
        # including its previously complete same-file partner group.
        original,first=self.stage([a,b])
        _,mixed=self.stage([{**a,extra:"88701"}],base=first,quarter="2027Q1",headings=[*COLUMNS,extra])
        result,_,_=self.audit(mixed,coverage([COMPLETE]*2+[UNATTESTED],awards=2,ambiguous=0,assessed=1,
            bound_digest=3,assessed_digest=1,veto=0,groups=1,leads=0,flagged_digest=0,flagged_awards=0,bid_lines=0,tenders=0))
        self.assertEqual(result["leads"],[])

    def test_legacy_projection_and_no_decoded_award_is_not_assessed_zero(self):
        only=tender_only(record("88001","88101"))
        _,stage=self.stage([only])
        doc,rows,_=self.audit(stage,coverage([UNUSABLE],awards=0,ambiguous=0,assessed=0,
            bound_digest=0,assessed_digest=0,veto=0,groups=0,leads=0,flagged_digest=0,
            flagged_awards=0,bid_lines=0,tenders=0))
        self.assertEqual((doc["status"],doc["leads"]),("unavailable",[]))
        self.assertTrue(any(r["value_origin"]=="legacy_csv_projection" and
                            r["case_ids"].get("award")=="philgeps:award:200" for r in rows))
        _,stage=self.stage([record("88001","88101")],base=stage,quarter="2027Q1")
        doc,_,_=self.audit(stage)
        self.assertEqual((doc["status"],doc["coverage"]["assessed_awards"],doc["leads"]),("assessed",1,[]))

    def test_corrupt_edition_anchor_full_alias_cells_and_case_metadata_fail_whole(self):
        p=record("87601","87611")
        q=dict(p,**{REF:"87612"})
        source,first=self.stage([p,q])
        alias,_=self.f.stage(first,source,"structural-alias","2027Q1")
        rows,editions=archive(alias)
        index=next(i for i,r in enumerate(rows) if r["source_release"]=="2027Q1" and r["source_record_number"]=="1")
        mutations=[
            (("source_record_number",),"01"),(("source_record_number",),"0"),(("source_record_number",),"2"),
            (("source_record_number",),"999"),(("source_sha256",),"f"*64),(("source_release",),"2028Q1"),
            (("observed_at",),"2099-01-01T00:00:00Z"),(("value_origin",),"legacy_csv_projection"),
            (("case_ids","award"),"philgeps:tender:87611"),(("case_ids","tender"),"philgeps:tender:87602"),
            (("values","buyer"),"OTHER BUYER"),(("values","award_reference"),"00087611"),
            (("values","award_reference"),"87612"),(("values","bid_reference"),"00087601"),
            (("values","buyer_region"),"Different region"),(("values","calendar_type"),"Different calendar"),
            (("values","contract_amount_php"),"20000.00"),(("values","awardee"),17),
            (("publication_dates","award_published_date"),"2099-01-01"),
        ]
        for path,value in mutations:
            bad=copy.deepcopy(rows);node=bad[index]
            for k in path[:-1]:node=node[k]
            node[path[-1]]=value
            with self.subTest(path=path,value=value),self.assertRaises(ValueError):AUDIT(bad,editions)
        for field in ("observed_at","publication_dates","case_ids"):
            bad=copy.deepcopy(rows);bad[index].pop(field)
            with self.subTest(field=field),self.assertRaises(ValueError):AUDIT(bad,editions)
        for field in ("buyer_region","award_reference","line_item_number"):
            bad=copy.deepcopy(rows);bad[index]["values"].pop(field)
            with self.subTest(field=field),self.assertRaises(ValueError):AUDIT(bad,editions)
        bad=copy.deepcopy(rows);bad[index]["extra"]="UNRELATED"
        with self.assertRaises(ValueError):AUDIT(bad,editions)
        bad=copy.deepcopy(rows);bad[index]["values"]["extra"]="UNRELATED"
        with self.assertRaises(ValueError):AUDIT(bad,editions)
        for bad in (rows[:index]+rows[index+1:],rows+[rows[index]]):
            with self.assertRaises(ValueError):AUDIT(bad,editions)
        for field,value in (("raw_field_count",True),("raw_field_count",len(COLUMNS)+1),
                            ("unavailable_optional_fields",["award_reference"]),
                            ("unavailable_optional_fields",["calendar_type","calendar_type"])):
            bad=copy.deepcopy(editions);entry,=[e for e in bad if e["release"]=="2027Q1"];entry[field]=value
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):AUDIT(rows,bad)
        bad=copy.deepcopy(editions);entry,=[e for e in bad if e["release"]=="2027Q1"];entry["count"]["national_records"]+=1
        with self.assertRaises(ValueError):AUDIT(rows,bad)
        bad=copy.deepcopy(editions);entry,=[e for e in bad if e["release"]=="2027Q1"];entry["count"]["tagum_line_item_rows"]+=1
        with self.assertRaises(ValueError):AUDIT(rows,bad)
        good,_,_=self.audit(alias)
        self.assertEqual(len(good["leads"]),1)

    def test_canonical_award_order_large_literal_identity_and_no_normalizing_line(self):
        bid="8"*65
        refs=["9"*66,"10","9","00010","0"+"9"*66]
        rows=[record(bid,ref,line="7"*80) for ref in refs]
        source,stage=self.stage(rows)
        result,_,meta=self.audit(stage,coverage([COMPLETE]*5,awards=3,ambiguous=0,assessed=3,
            bound_digest=3,assessed_digest=3,veto=0,groups=1,leads=1,flagged_digest=3,
            flagged_awards=3,bid_lines=1,tenders=1))
        expected=self.expected_lead(meta,source,rows[0],
            {"9":[("2026Q4",3,rows[2])],"10":[("2026Q4",2,rows[1]),("2026Q4",4,rows[3])],
             "9"*66:[("2026Q4",1,rows[0]),("2026Q4",5,rows[4])]})
        self.assertEqual(result["leads"],[expected])

    def test_output_limits_fail_whole_instead_of_truncating_groups_or_citations(self):
        a=record("87701","87711")
        b=record("87702","87713")
        _,staged=self.stage([a,dict(a,**{REF:"87712"}),dict(a,**{REF:"00087711"}),
                             b,dict(b,**{REF:"87714"})])
        report,rows,editions=self.audit(staged)
        self.assertEqual((len(report["leads"]),report["coverage"]["flagged_awards"]),(2,4))
        citations=sum(len(m["observations"]) for g in report["leads"] for m in g["members"])
        self.assertEqual(citations,5)
        chars=sum(len(json.dumps(g,ensure_ascii=True,allow_nan=False,separators=(",",":"))) for g in report["leads"])
        for name,limit in (("_MAX_LEADS",2),("_MAX_CITATIONS",citations),("_MAX_LEAD_CHARS",chars)):
            with self.subTest(bound=name),patch.object(engine,name,limit):
                self.assertEqual(AUDIT(rows,editions),report)
            with self.subTest(over_bound=name),patch.object(engine,name,limit-1),self.assertRaises(ValueError):
                AUDIT(rows,editions)


if __name__=="__main__":
    unittest.main()
