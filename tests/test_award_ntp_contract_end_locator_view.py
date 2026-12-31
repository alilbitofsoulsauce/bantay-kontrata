"""Actual private Award NTP/end source-locator downloads and exact original replay."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_awardee_name_locator_view as connected
import test_refresh_official as staging
from refresh_official import COLUMNS, HEADER_ALIASES
from source_observations import sha256
from tools.audit_award_ntp_contract_end_chronology import report
from tools.audit_tender_closing_clocks import report as clock_report

AUDIT="award_ntp_contract_end_chronology_audit"
SNAP="e1"*32
FIELDS=["award_reference","bid_reference","award_notice_status","notice_to_proceed_date","contract_end_date"]
HEADINGS=["Award Reference No.","Bid Reference No.","Award Notice Status","Notice to Proceed Date","Contract End Date"]
HUGE_AWARD="9"*65
HUGE_BID="8"*66
PRIVATE="PRIVATE_MARKER"

# Existing connected DOM, native descendant textContent, observed local Blob
# APIs, keyboard-style source-index routing, exact print/return lifecycle.
_OLD='const feature="awardee_name_conflict_audit",panel="awardeeNameConflictAudit";'
assert connected.HARNESS.count(_OLD)==1
HARNESS=connected.HARNESS.replace(
    _OLD,'const feature="award_ntp_contract_end_chronology_audit",panel="awardNtpContractEndChronologyAudit";'
).replace('fixture={snapshot_id:snap};','fixture={snapshot_id:snap,...(spec.siblings||{})};'
).replace('const label="Logical CSV row "+loc.source_record_number;',
          'const label="Logical CSV data row "+loc.source_record_number+" (header excluded)";'
).replace('return {id,render,data,open,choose,pick,origin,backs,route,document,tab:',
          'return {ctx,run,id,render,data,open,choose,pick,origin,backs,route,document,tab:'
).replace('get parentNode(){return this.parentElement;},',
          'get parentNode(){return this.parentElement;},closest(q){for(let e=this;e;e=e.parentElement)if(q==="[hidden]"&&e.hidden)return e;return null;},'
)+r"""
const question="Recorded Notice to Proceed after Contract End Date";
const only=(xs,label)=>{assert.equal(xs.length,1,label);return xs[0];};
const printButton=w=>only(all(w.detail).filter(e=>e.id===panel+"Print"),"selected Print");
function exactBody(body,loc){
 equalBody(body,loc);assert.equal(body,JSON.stringify(loc,null,2)+"\n","exact ordered v1 JSON/fallback bytes");
 assert.doesNotMatch(body,/PRIVATE_MARKER|Imported:|https?:|\.csv|raw_award|raw_bid|observed_at|tender_case_id|review_note/i);
}
function filename(loc){
 return "bantay-award-ntp-end-"+loc.source_release+"-"+loc.source_sha256+
        (loc.source_record_number.length<=32?"-row-"+loc.source_record_number:"")+".json";
}
function labelMatches(label,loc){
 for(const word of ["Award "+loc.case_id.split(":").at(-1),"Notice to Proceed / Contract End Date",
                    "edition "+loc.source_release,"logical row "+loc.source_record_number,"file "+loc.source_sha256])
  assert(label.includes(word),label+" missing "+word);
}
function selected(w,loc,throughIndex=true){
 if(throughIndex){w.pick(loc.case_id);return w.route(question,panel,loc.case_id);}
 w.show(loc.case_id);return [];
}
function clicked(w,item,loc){
 const b=only(saves(item),"one per-citation explicit control"),n=w.downloads.length;
 assert.equal(b.tag,"button");assert.equal(b.type,"button");
 const name=b.getAttribute("aria-label");assert(name.includes(b.textContent));labelMatches(name,loc);
 b.click();assert.equal(w.downloads.length,n+1);
 const dl=w.downloads.at(-1);assert.equal(dl.type,"application/json");assert.equal(dl.name,filename(loc));exactBody(dl.body,loc);
 const f=only(fields(item),"selectable read-only manual fallback");assert(f.readOnly&&f.tag==="textarea");
 assert.equal(f.value,dl.body);labelMatches(f.getAttribute("aria-label"),loc);
 return dl;
}
function neutral(w){const body=w.before();assert(!body.includes("philgeps:")&&!body.includes("PRIVATE_MARKER"),body);
 assert(!saves(w.id("printDossier")).length&&!fields(w.id("printDossier")).length);w.after();}
"""

NODE,ROOT=connected.downloads.shared.index.NODE,connected.downloads.shared.index.ROOT
TOOLS=ROOT/"tools"


@unittest.skipUnless(NODE,"Node required for shipped locator controls")
class AwardNtpContractEndLocatorViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f=staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)
        cls.root=f.root
        base=f.fixture_base()
        cls.missing=report(base)

        def row(ref,bid="610",ntp="21/10/2026",end="20/10/2026",**extra):
            return {**staging.award_fields(bid,ref,"3250.00"),"Award Title":PRIVATE+' title "quoted"\r\nsecond',
                    "Awardee Organization Name":PRIVATE+" supplier","Award Notice Status":"Posted",
                    "Notice to Proceed Date":ntp,"Contract End Date":end,
                    "Award Date":"19/10/2026","Published Date(Award)":"22/10/2026",
                    "Contract Effectivity Date":"20/10/2026","Closing Date":"19/10/2026 09:00",**extra}

        # First row is out of scope but has the same Award reference. CSV data
        # row numbers must not become physical line counts or filtered indices.
        a_rows=[
          row("610",**{"Procuring Entity (PE)":"OTHER BUYER","Award Title":"outside\r\nmultiline"}),
          row(" \t00610 "," 00610 ","\t21/10/2026 08:05 AM"," 20/10/2026 23:59:59 "),
          row("610","610","21/10/2026","20/10/2026"),
          row("611","611","01/03/2000 0:08:59","29/02/2000",**{"Award Date":"28/02/2000"}),
          row("612","612","21/10/2026",""),            # split in B
          row("610","0","21/10/2026",""),              # full-scope partial original sibling
          row("\u008500"+HUGE_AWARD+"\u001f","\u008500"+HUGE_BID+"\u001f",
              "02/03/2024","29/02/2024",**{"Award Date":"28/02/2024"}),
        ]
        b_rows=[
          row("610",**{"Procuring Entity (PE)":"OTHER BUYER"}),
          row("00610"," 0610 ","21/10/2026 11:30 PM","20/10/2026",**{"Closing Date":"19/10/2026 15:00"}),
          row("612","612","","20/10/2026"),
          staging.source_fields("610",**{"Closing Date":"19/10/2026 15:00"}),
        ]
        a=f.source("A-private.csv",*a_rows)
        # A genuine alternate TSV header layout, with a recognized header alias
        # and absent optional heading. Both digests share release 2026Q4.
        b=cls.root/"B-aliased-header.tsv"
        headings=[HEADER_ALIASES.get(k,k) for k in COLUMNS if k!="Calendar Type"]
        with b.open("w",encoding="utf8",newline="") as stream:
            wr=csv.DictWriter(stream,fieldnames=headings,delimiter="\t")
            wr.writeheader()
            wr.writerows({HEADER_ALIASES.get(k,k):v for k,v in row0.items()
                          if k!="Calendar Type"} for row0 in b_rows)
        cls.expected,cls.cells,cls.originals=[],{},{}
        cls.stage=base
        # Hand-enumerated eligible source rows; not derived from the emitted JSON.
        for i,(release,original,raw,selected) in enumerate([
                ("2026Q4",a,a_rows,(2,3,4,7)),("2026Q4",b,b_rows,(2,)),
                ("2027Q1",a,a_rows,(2,3,4,7))]):
            cls.stage,_=f.stage(cls.stage,original,"source-"+str(i),release)
            digest=sha256(original);cls.originals[digest]=original
            for n in selected:
                raw_row=raw[n-1];ref=raw_row["Award Reference No."].strip().lstrip("0")
                case="philgeps:award:"+ref
                loc=dict(schema_version=1,source_system="philgeps_quarterly",audit=AUDIT,
                         selection_key=case,case_id=case,source_release=release,source_sha256=digest,
                         source_record_number=str(n),fields=FIELDS,dashboard_snapshot_id=SNAP)
                cls.expected.append(loc)
                cls.cells[digest,str(n)]={key:raw_row[heading] for key,heading in zip(FIELDS,HEADINGS,strict=True)}
        cls.packet=report(cls.stage)
        cls.clocks=clock_report(cls.stage)
        assert [l["award_reference"] for l in cls.packet["leads"]]==["610","611",HUGE_AWARD]
        assert [l["case_id"] for l in cls.clocks["leads"]]==["philgeps:tender:610"]
        assert sum(len(l["observations"]) for l in cls.packet["leads"])==len(cls.expected)==9
        for lead in cls.packet["leads"]:
            for obs in lead["observations"]:
                assert {k:obs["raw_"+k] for k in FIELDS}==cls.cells[obs["source_sha256"],obs["source_record_number"]]
        unavailable,_=f.stage(base,f.source("split-only.csv",row("630","630","21/10/2026",""),
                                             row("630","630","","20/10/2026")),"split-only")
        zero,_=f.stage(base,f.source("same-day.csv",row("631","631","20/10/2026 23:59","20/10/2026 00:01")),"zero")
        cls.unavailable,cls.zero=report(unavailable),report(zero)
        assert cls.unavailable["status"]=="unavailable" and cls.zero["status"]=="assessed"

    def check(self,script):
        program="const [packet,expected,snap,clocks,missing,unavailable,zero]="+json.dumps(
            [self.packet,self.expected,SNAP,self.clocks,self.missing,self.unavailable,self.zero])+";\n"
        p=subprocess.run([NODE,"-",str(ROOT/"dashboard_template.html")],input=program+HARNESS+script,
                         cwd=ROOT,encoding="utf8",capture_output=True,timeout=60)
        self.assertEqual(p.returncode,0,p.stderr)
        return p.stdout

    def batch(self,pairs,*,expected_status):
        args=[sys.executable,"-I","-B","-X","utf8",str(TOOLS/"verify_source_rows.py"),"--stage-dir",str(self.stage)]
        for file,src in pairs:args.extend(("--pair",str(file),str(src)))
        p=subprocess.run(args,cwd=self.root,encoding="utf8",capture_output=True,timeout=60)
        self.assertEqual(p.returncode,expected_status,p.stderr)
        self.assertEqual(p.stderr,"")
        self.assertNotIn(PRIVATE,p.stdout)
        return json.loads(p.stdout)

    def test_each_explicit_actual_download_replays_only_five_original_cells(self):
        actual=json.loads(self.check(r"""
const w=view(packet,{siblings:{tender_closing_clock_audit:clocks}}),out=[],names=new Set();
for(const lead of packet.leads){
 const [origin,back]=selected(w,expected.find(x=>x.case_id===lead.case_id));
 assert.equal(saves(w.detail).length,lead.observations.length);
 assert.equal(fields(w.detail).length,0);assert.equal(w.downloads.length,out.length,"case selection must not download");
 for(const loc of expected.filter(x=>x.case_id===lead.case_id)){
  const item=row(w,loc),o=lead.observations.find(r=>r.source_release===loc.source_release&&
       r.source_sha256===loc.source_sha256&&r.source_record_number===loc.source_record_number);
  assert(o);assert.deepEqual(all(item).filter(e=>e.tag==="strong").map(e=>e.textContent),
      loc.fields.map(k=>o["raw_"+k]));
  const dl=clicked(w,item,loc),button=only(saves(item)),fallback=only(fields(item));
  for(const el of [button,fallback]){const label=el.getAttribute("aria-label");assert(!names.has(label));names.add(label);}
  out.push(dl);
 }
 back.click();assert.strictEqual(w.document.activeElement,origin);assert(!fields(w.detail).length);
}
assert.equal(out.length,expected.length);assert.equal(new Set(out.map(d=>d.name)).size,expected.length);
w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());process.stdout.write(JSON.stringify(out));
"""))
        self.assertEqual(len(actual),9)
        files=[]
        for i,item in enumerate(actual):
            loc=json.loads(item["body"])
            self.assertEqual(list(loc),list(self.expected[0]))
            self.assertIn(loc,self.expected)
            path=self.root/("actual-blob-%02d.json"%i)
            path.write_bytes(item["body"].encode("utf8"))
            files.append((path,loc))
        # Actual process-level ordered batch revalidates every original pair.
        reversed_pairs=list(reversed(files))
        good=self.batch([(p,self.originals[l["source_sha256"]]) for p,l in reversed_pairs],expected_status=0)
        want=[{"index":i,"status":"matched","locator":l,
               "cells":self.cells[l["source_sha256"],l["source_record_number"]]}
              for i,(_,l) in enumerate(reversed_pairs,1)]
        self.assertEqual(good,{"schema_version":1,"results":want})
        for v in good["results"]:self.assertEqual(list(v["cells"]),FIELDS)
        wrong=self.batch([(p,next(o for d,o in self.originals.items() if d!=l["source_sha256"]))
                          for p,l in files],expected_status=1)
        self.assertEqual(wrong,{"schema_version":1,"results":[{"index":i,"status":"mismatch","locator":l}
                                                            for i,(_,l) in enumerate(files,1)]})
        # Viewer snapshot is metadata context, not the cited source identity:
        # the actual verifier also accepts a metadata-only locator without it.
        loc=dict(files[0][1]);loc.pop("dashboard_snapshot_id")
        path=self.root/"optional-viewer-context.json";path.write_text(json.dumps(loc),encoding="utf8")
        p=subprocess.run([sys.executable,"-I","-B","-X","utf8",str(TOOLS/"verify_source_row.py"),
                          "--stage-dir",str(self.stage),"--source-file",str(self.originals[loc["source_sha256"]]),
                          "--locator-file",str(path)],cwd=self.root,capture_output=True,encoding="utf8",timeout=60)
        self.assertEqual((p.returncode,json.loads(p.stdout),p.stderr),(0,{"schema_version":1,"status":"matched",
            "cells":self.cells[loc["source_sha256"],loc["source_record_number"]]},""))

    def test_blocked_or_unsupported_fallback_is_exact_and_cleared_on_navigation(self):
        self.check(r"""
for(const [download,why] of [["blocked","choose"],["unsupported","clear"],["blocked","collapse"],
   ["unsupported","tab"],["blocked","return"],["blocked","choose-back"],["blocked","render-back"]]){
 const w=view(packet,{download}),loc=expected[0],[,back]=selected(w,loc);
 const item=row(w,loc),b=only(saves(item));assert.equal(fields(item).length,0);
 for(let i=0;i<2;i++){b.click();const f=only(fields(item));assert(f.readOnly&&f.tag==="textarea");exactBody(f.value,loc);}
 const f=only(fields(item));assert.match(text(item),/Download unavailable/i);assert.equal(w.downloads.length,0);
 const attempts=w.attempts.length,n=w.urls.size;
 if(why==="choose")w.choose(panel,"philgeps:award:611");
 if(why==="clear")w.choose(panel,"");
 if(why==="collapse"){w.open(panel,false);w.open(panel,true);}
 if(why==="tab"){w.tab(1);w.tab(0);}
 if(why==="return")back.click();
 if(why==="choose-back"){w.choose(panel,"philgeps:award:611");w.choose(panel,loc.case_id);}
 if(why==="render-back"){w.render(panel);w.show(loc.case_id);}
 assert(!f.isConnected,why);b.click();assert(!fields(w.detail).length,why);
 assert.equal(w.attempts.length,attempts,why);assert.equal(w.urls.size,n,why);
 w.flush();assert.equal(w.revoked.length,w.urls.size);
}
""")

    def test_stale_row_report_snapshot_option_and_visible_metadata_cannot_download_again(self):
        self.check(r"""
const choices=["case-caption","bid-caption","snapshot","viewer-line","report-copy","report-content","route","route-copy",
 "selected-option-text","selected-option-replaced","date-line","visible-ordinal","visible-hash","visible-stamp",
 "replaced-observation","row-order","button-moved","button-hidden","button-label","button-text","button-disabled",
 "selector-detached","selector-disabled","picker-hidden","panel-hidden","workspace-hidden","hidden-ancestor","demo",
 ...Array.from({length:5},(_,i)=>"raw-"+i),...Array.from({length:5},(_,i)=>"role-"+i)];
for(const why of choices){
 const w=view(),loc=expected[0],[,back]=selected(w,loc);
 const item=row(w,loc),b=only(saves(item)),l=w.data[feature].leads.find(x=>x.case_id===loc.case_id);
 const o=l.observations.find(x=>x.source_release===loc.source_release&&x.source_sha256===loc.source_sha256&&x.source_record_number===loc.source_record_number);
 clicked(w,item,loc);assert.equal(w.downloads.length,1);assert.equal(w.urls.size,1);
 const caption=all(back.parentElement).find(x=>x.tag==="span"&&x.textContent.includes(loc.case_id));
 const select=w.id(panel+"Select"),opt=select.options.find(x=>x.value===loc.case_id);
 if(why==="case-caption")caption.textContent="Award 611 | Case ID: philgeps:award:611";
 if(why==="bid-caption")all(w.detail).find(x=>x.tag==="p"&&x.textContent.startsWith("Recorded Bid reference:")).textContent+=" altered";
 if(why==="snapshot")w.data.snapshot_id="8".repeat(64);
 if(why==="viewer-line")all(w.detail).find(x=>x.tag==="p"&&x.textContent.startsWith("Snapshot:")).textContent+="0";
 if(why==="report-copy")w.data[feature]=structuredClone(w.data[feature]);
 if(why==="report-content")o.raw_contract_end_date="19/10/2026";
 if(why==="route")select.sourceIndexRoutes.find(r=>r.caseId===loc.case_id).qualifier="other";
 if(why==="route-copy")select.sourceIndexRoutes=structuredClone(select.sourceIndexRoutes);
 if(why==="selected-option-text")opt.textContent="Award 611";
 if(why==="selected-option-replaced"){const replacement=w.ctx.node("option",opt.textContent);replacement.value=opt.value;opt.remove();select.append(replacement);}
 if(why==="date-line")all(w.detail).find(x=>x.tag==="p"&&x.textContent.includes("Recorded local calendar days")).textContent+=" altered";
 if(why==="visible-ordinal")all(item).find(x=>x.tag==="p"&&x.textContent.includes("Logical CSV data row")).textContent+=" altered";
 if(why==="visible-hash")all(item).find(x=>x.tag==="p"&&x.textContent.includes("Source SHA-256")).textContent+="0";
 if(why==="visible-stamp")all(item).find(x=>x.tag==="p"&&/Imported:|Import time/.test(x.textContent)).textContent+="0";
 if(why==="replaced-observation")l.observations[l.observations.indexOf(o)]=structuredClone(o);
 if(why==="row-order")item.parentElement.append(item);
 if(why==="button-moved")row(w,expected[1]).append(b);
 if(why==="button-hidden")b.hidden=true;
 if(why==="button-label")b.setAttribute("aria-label","Different source");
 if(why==="button-text")b.textContent="Another locator";
 if(why==="button-disabled")b.disabled=true;
 if(why==="selector-detached")select.remove();
 if(why==="selector-disabled")select.disabled=true;
 if(why==="picker-hidden")w.id(panel+"Picker").hidden=true;
 if(why==="panel-hidden")w.id(panel).hidden=true;
 if(why==="workspace-hidden")w.id("evidence").hidden=true;
 if(why==="hidden-ancestor"){const old=w.id(panel).parentElement,wrap=w.ctx.node("div");wrap.hidden=true;old.append(wrap);wrap.append(w.id(panel));}
 if(why==="demo")w.ctx.publicReviewDemo=true;
 if(why.startsWith("raw-"))all(item).filter(e=>e.tag==="strong")[+why.at(-1)].textContent+=" ";
 if(why.startsWith("role-"))all(item).filter(e=>e.tag==="p"&&e.textContent.includes("(raw cell)"))[+why.at(-1)].textContent+=" altered";
 b.click();assert.equal(w.downloads.length,1,why);assert.equal(w.urls.size,1,why);
 assert(!fields(item).length,why);
}
""")

    def test_old_failed_callback_never_clears_a_new_render_fallback(self):
        self.check(r"""
const w=view(),loc=expected[0];
w.show(loc.case_id);const oldItem=row(w,loc),old=only(saves(oldItem));clicked(w,oldItem,loc);
w.show("philgeps:award:611");const currentLoc=expected.find(x=>x.case_id==="philgeps:award:611");
const item=row(w,currentLoc);clicked(w,item,currentLoc);const f=only(fields(item)),n=w.downloads.length;
old.click();assert.equal(w.downloads.length,n);assert(f.isConnected&&f===only(fields(item)));
assert.equal(f.value,JSON.stringify(currentLoc,null,2)+"\n");
""")

    def test_absent_demo_unavailable_unassessed_and_invalid_viewer_never_expose_locator(self):
        self.check(r"""
const bad=structuredClone(packet);bad.leads[0].observations[0].raw_contract_end_date="not a date";
for(const [doc,s] of [[null,{}],[missing,{}],[unavailable,{}],[zero,{}],[bad,{}],
 [packet,{demo:true}],[packet,{demo:undefined}],[packet,{snapshot:"not a digest"}]]){
 const w=view(doc,s);w.show(expected[0].case_id);
 assert(!saves(w.detail).length&&!fields(w.detail).length);assert.equal(w.urls.size,0);neutral(w);
}
const w=view(packet,{siblings:{tender_closing_clock_audit:clocks}});
w.show("philgeps:award:612");assert(!saves(w.detail).length);
const loc=expected[0];const [,back]=selected(w,loc);const old=only(saves(row(w,loc)));
clicked(w,row(w,loc),loc);back.click();w.pick("philgeps:tender:610");
const qs=all(w.id(idx+"Detail")).filter(e=>e.tag==="button");assert.equal(qs.length,1);
assert(!text(qs[0]).includes(question));w.route(text(qs[0]),clock,"philgeps:tender:610|2026-10-19");
old.click();assert.equal(w.downloads.length,1);assert(!fields(w.detail).length);
assert(!saves(w.id(clock+"Detail")).length);w.choose(panel,"philgeps:tender:610");assert(!saves(w.detail).length);neutral(w);
""")

    def test_selected_print_keeps_exact_citations_but_never_locator_controls_or_fallback(self):
        self.check(r"""
const w=view(),loc=expected[0];const [,back]=selected(w,loc);
const item=row(w,loc);clicked(w,item,loc);assert(fields(w.detail).length);
printButton(w).click();const body=w.before(),ds=w.id("printDossier");
assert(body.includes(loc.case_id)&&body.includes(loc.source_sha256)&&body.includes("header excluded"));
assert(body.includes("Recorded Bid reference:"));assert(!body.includes("philgeps:award:611"));
assert.doesNotMatch(body,/Save source locator|Locator JSON|source_system|selection_key|PRIVATE_MARKER/i);
assert(!saves(ds).length&&!fields(ds).length&& !all(ds).some(n=>n.tag==="button"));
back.click();assert(!fields(w.detail).length);neutral(w);
assert.equal(w.downloads.length,1);
""")

    def test_exact_16_kib_limit_safe_filename_and_unchanged_legacy_helper_bytes(self):
        self.check(r"""
const base=expected[0],measured=view();measured.show(base.case_id);
clicked(measured,row(measured,base),base);const size=Buffer.byteLength(measured.downloads[0].body);
for(const target of [16383,16384,16385]){
 const loc={...base,source_record_number:base.source_record_number+"5".repeat(target-size)};
 const doc=structuredClone(packet);
 for(const l of doc.leads)for(const o of l.observations)
  if(o.source_sha256===base.source_sha256&&o.source_record_number===base.source_record_number)o.source_record_number=loc.source_record_number;
 const w=view(doc);w.show(loc.case_id);const item=row(w,loc);
 if(target>16384){assert(!saves(item).length&&!fields(item).length);assert.match(text(item),/size limit/i);assert.equal(w.urls.size,0);}
 else{const dl=clicked(w,item,loc);assert.equal(Buffer.byteLength(dl.body),target);
   assert.equal(dl.name,"bantay-award-ntp-end-"+loc.source_release+"-"+loc.source_sha256+".json");}
}
const w=view(),item=w.ctx.node("div");w.ctx.document.body.append(item);
const legacy={schema_version:1,source_system:"philgeps_quarterly",audit:"award_publication_chronology_audit",
 selection_key:"philgeps:award:7",case_id:"philgeps:award:7",source_release:"2026Q4",source_sha256:"a".repeat(64),
 source_record_number:"2",fields:["award_reference","award_date","award_published_date"],dashboard_snapshot_id:snap};
Object.assign(w.ctx,{legacyItem:item,legacyLocator:legacy});
w.run('addLocalSourceLocatorControl(legacyItem,legacyLocator,"Award 7 source","legacy.json",()=>true,"Award 7 JSON",true)');
only(saves(item)).click();const dl=w.downloads[0];assert.equal(dl.name,"legacy.json");
assert.equal(dl.body,JSON.stringify(legacy,null,2)+"\n");assert.equal(only(fields(item)).value,dl.body);
w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
""")


if __name__=="__main__":
    unittest.main()
