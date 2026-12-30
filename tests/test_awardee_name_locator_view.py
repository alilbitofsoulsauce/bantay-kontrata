"""Exercise the private awardee locator controls with actual staged synthetic originals."""
import json
import subprocess
import unittest

import test_refresh_official as staging
import test_source_amount_locator_view as downloads
from source_observations import sha256
from source_row_verifier import verify_source_row
from tools.audit_awardee_name_conflicts import report

FEATURE = "awardee_name_conflict_audit"
SNAP = "9" * 64

# Share the connected DOM, beforeprint, tab and local Blob URL harness. Only the
# target panel/report and native text semantics change; production renderer and verifier are unmocked.
_MONEY = 'const feature="source_amount_conflict_audit", panel="sourceAmountConflictAudit";'
# In a real DOM, textContent includes descendant text. The shared compact
# stub stores its own leaf text instead; faithfully simulate child text here
# to exercise the index's return link attached to the source case paragraph.
_NATIVE_TEXT = "textContent:String(txt)"
_NATIVE_DOM = r"""_ownText:String(txt),
      get textContent(){return this._ownText+this.children.map(x=>typeof x==="string"?x:x.textContent).join("");},
      set textContent(v){for(const x of this.children)if(typeof x!=="string")x.parentElement=null;
        this.children=[];this._ownText=String(v);}
      """
if downloads.HARNESS.count(_MONEY) != 1 or downloads.HARNESS.count(_NATIVE_TEXT) != 1:
    raise AssertionError("Shared locator harness contract changed.")
HARNESS = downloads.HARNESS.replace(_NATIVE_TEXT, _NATIVE_DOM.rstrip()).replace(_MONEY, '''
const feature="awardee_name_conflict_audit",panel="awardeeNameConflictAudit";
if(!panels.includes(panel))panels.push(panel);
''')

def source_row(ref, name):
    return {**staging.award_fields("610", ref, "500"), "Awardee Organization Name": name,
            "Award Title": "PRIVATE_MARKER", "Notice Title": "PRIVATE_MARKER"}


@unittest.skipUnless(downloads.shared.index.NODE, "Node required for shipped locator controls")
class AwardeeNameLocatorViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)
        names = [
            (' North "Mill"\r\nTrading &amp; Co ', "A\u0897\u0323 Trading"),
            ("South Reed Works", "A\u0323\u0897 Trading"),
        ]
        refs = [(" 00610 ", "611"), ("610", " 00611 ")]
        a = f.source("a.csv", staging.source_fields("7", **{
            "Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "quoted\nmultiline"}),
            *[source_row(r, n) for r, n in zip(refs[0], names[0])])
        b = f.source("b.csv", *[source_row(r, n) for r, n in zip(refs[1], names[1])])
        cls.stage = f.fixture_base()
        cls.cells, cls.files, cls.expected = {}, {}, []
        for release, file, index, first in [("2026Q4", a, 0, 2), ("2027Q1", b, 1, 1),
                                             ("2027Q2", a, 0, 2)]:
            cls.stage, _ = f.stage(cls.stage, file, release, release)
            digest = sha256(file)
            cls.files[digest] = file
            for i in range(2):
                case = "philgeps:award:" + str(610 + i)
                cls.expected.append({"schema_version": 1, "source_system": "philgeps_quarterly",
                    "audit": FEATURE, "selection_key": case, "case_id": case, "field": "awardee",
                    "source_release": release, "source_sha256": digest,
                    "source_record_number": str(first+i), "fields": ["award_reference", "awardee"],
                    "dashboard_snapshot_id": SNAP})
                cls.cells[case, digest] = {"award_reference": refs[index][i], "awardee": names[index][i]}
        cls.packet = report(cls.stage)
        if len(cls.packet["leads"]) != 2:
            raise AssertionError("Two real synthetic awardee discrepancies are required.")
        inconsistent = f.source("third-inconsistent.csv", source_row("610", "Third Name"),
                                source_row("610", "Fourth Name"))
        coherent = f.source("third-coherent.csv", source_row("610", "Third Name"))
        cls.stage_b, _ = f.stage(cls.stage, inconsistent, "ambiguous", "2027Q3")
        cls.stage_c, _ = f.stage(cls.stage, coherent, "coherent", "2027Q3")

    def check(self, script):
        program = "const [packet,expected,snap]=" + json.dumps([self.packet, self.expected, SNAP]) + ";\n"
        root = downloads.shared.index.ROOT
        result = subprocess.run([downloads.shared.index.NODE, "-", str(root / "dashboard_template.html")],
                                input=program+HARNESS+script, encoding="utf-8", capture_output=True,
                                cwd=root, timeout=35)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_each_explicit_metadata_only_download_replays_its_exact_original(self):
        out = self.check(r"""
const w=view(), actual=[], labels=new Set();
for(const lead of packet.leads){
 w.show(lead.case_id);assert.equal(saves(w.detail).length,3);
 assert.equal(fields(w.detail).length,0);
 for(const loc of expected.filter(l=>l.case_id===lead.case_id)){
  const item=row(w,loc), [button]=saves(item), o=lead.observations.find(x=>x.source_release===loc.source_release);
  assert.equal(w.downloads.length,actual.length,"selection never downloads");
  assert.deepEqual(all(item).filter(e=>e.tag==="strong").map(e=>e.textContent),
    [o.raw_award_reference,o.raw_awardee],"literal raw source cells still visible");
  assert.equal(button.tag,"button");assert.equal(button.type,"button");
  button.click();const dl=w.downloads.at(-1);
  assert.equal(w.downloads.length,actual.length+1);equalBody(dl.body,loc);
  assert.equal(dl.name,"bantay-awardee-"+loc.source_release+"-"+loc.source_sha256+"-row-"+loc.source_record_number+".json");
  assert.equal(dl.type,"application/json");const [f]=fields(item);
  assert(f.readOnly&&f.tag==="textarea");assert.equal(f.value,dl.body);
  for(const e of [button,f]){
   const a=e.getAttribute("aria-label");assert(a&&/awardee/i.test(a));assert(a.includes(loc.case_id.split(":").at(-1)));
   assert(a.includes(loc.source_sha256)&&a.includes(loc.source_release)&&a.includes("logical row "+loc.source_record_number));
   assert(!labels.has(a),"observable names uniquely distinguish each citation");labels.add(a);
  }
  actual.push(JSON.parse(dl.body));
 }
}
assert.equal(new Set(w.downloads.map(d=>d.name)).size,6);w.flush();
assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());process.stdout.write(JSON.stringify(actual));
""")
        actual = json.loads(out)
        self.assertCountEqual(actual, self.expected)
        for loc in actual:
            case, digest = loc["case_id"], loc["source_sha256"]
            result = verify_source_row(self.stage, self.files[digest], loc)
            self.assertEqual(result, {"status": "matched", "schema_version": 1,
                                      "cells": self.cells[case, digest]})
        # The locator is not a receipt for an old dashboard. Even the intact
        # original can stop matching when the supplied evidence no longer
        # supports the comparison; a larger coherent comparison can still match.
        one = next(l for l in actual if l["case_id"] == "philgeps:award:610")
        file = self.files[one["source_sha256"]]
        self.assertEqual(verify_source_row(self.stage_b, file, one),
                         {"status": "mismatch", "schema_version": 1})
        self.assertEqual(verify_source_row(self.stage_c, file, one),
                         verify_source_row(self.stage, file, one))

    def test_index_return_link_does_not_change_exact_case_caption_binding(self):
        # Index selection appends a contextual link inside the case paragraph.
        # A native aggregate textContent check of that paragraph would reject
        # the legitimate selection even though its own caption is unchanged.
        self.check(r"""
const w=view(),loc=expected[0];w.pick(loc.case_id);
const [,back]=w.route("Different recorded awardee names",panel,loc.case_id);
const caseLine=back.parentElement,caption=all(caseLine).find(e=>e.tag==="span"&&e.textContent.includes(loc.case_id));
assert(caption&&caption.parentElement===caseLine&&caseLine.parentElement===w.detail);
assert(caseLine.textContent.includes("Back to source audit case"));
assert.notEqual(caseLine.textContent,caption.textContent,"native textContent includes its return link");
const item=row(w,loc),save=saves(item)[0];save.click();
assert.equal(w.downloads.length,1);equalBody(w.downloads[0].body,loc);
const original=caption.textContent;caption.textContent=original.replace("610","611");
save.click();assert.equal(w.downloads.length,1,"changing the visible exact case cannot export an old locator");
assert(!fields(item).length,"stale invocation clears the old fallback");
""")

    def test_fallback_is_exact_readonly_and_cleared_when_leaving(self):
        self.check(r"""
for(const why of ["select","clear","collapse","tab","back"]){
 const w=view(packet,{download:"blocked",snapshot:"bad"}),loc={...expected[0]};delete loc.dashboard_snapshot_id;
 w.pick(loc.case_id);const [,back]=w.route("Different recorded awardee names",panel,loc.case_id);
 const item=row(w,loc),b=saves(item)[0];assert(b);b.click();
 const [f]=fields(item);assert(f.readOnly&&f.tag==="textarea");equalBody(f.value,loc);
 assert.equal(w.downloads.length,0);const attempts=w.attempts.length;
 if(why==="select")w.choose(panel,expected[1].case_id);
 if(why==="clear")w.choose(panel,"");
 if(why==="collapse"){w.open(panel,false);w.open(panel,true);}
 if(why==="tab"){w.tab(1);w.tab(0);}
 if(why==="back")back.click();
 assert(!f.isConnected,why);assert(!fields(w.detail).length,why);b.click();
 assert.equal(w.attempts.length,attempts,why);assert(!fields(w.detail).length,why);
 w.flush();assert.equal(w.revoked.length,w.urls.size);
}
""")

    def test_detached_or_relabelled_controls_cannot_export_metadata(self):
        self.check(r"""
for(const why of ["report","snapshot","raw-source","source-row","route","rerender","button","raw-label","move-item"]){
 const w=view(),loc=expected[0];w.show(loc.case_id);
 const item=row(w,loc),old=saves(item)[0],other=row(w,expected.find(l=>l.case_id===loc.case_id&&l.source_sha256!==loc.source_sha256));
 assert(old&&other!==item);
 const l=w.data[feature].leads.find(l=>l.case_id===loc.case_id),o=l.observations.find(o=>o.source_release===loc.source_release);
 if(why==="report")w.data[feature]=structuredClone(w.data[feature]);
 if(why==="snapshot")w.data.snapshot_id="0".repeat(64);
 if(why==="raw-source")o.raw_awardee=o.raw_awardee.trim();
 if(why==="source-row")o.source_record_number="77";
 if(why==="route")w.id(panel+"Select").sourceIndexRoutes[0].qualifier="supplier";
 if(why==="rerender"){w.render(panel);w.show(loc.case_id);}
 if(why==="button")other.append(old);
 if(why==="raw-label")all(item).filter(e=>e.tag==="strong")[1].textContent="Another Name";
 if(why==="move-item")other.append(item);
 old.click();assert.equal(w.urls.size,0,why);assert(!fields(w.detail).length,why);
}
""")

    def test_print_contains_only_selected_source_not_locator_or_fallback(self):
        self.check(r"""
const loc=expected[0],w=view();w.show(loc.case_id);
saves(row(w,loc))[0].click();assert.equal(fields(w.detail).length,1);
const print=all(w.detail).find(e=>e.id===panel+"Print");print.click();
const body=w.before(),d=w.id("printDossier");assert(body.includes(loc.case_id)&&body.includes(loc.source_sha256));
assert(!body.includes(expected[1].case_id));assert(!saves(d).length&&!fields(d).length);
assert.doesNotMatch(body,/selection_key|save source locator|source_system/i);w.after();
w.choose(panel,"");assert(!w.before().includes("philgeps:"));assert.equal(w.downloads.length,1);
""")

    def test_missing_incoherent_unassessed_and_demo_have_no_controls(self):
        self.check(r"""
const bad=structuredClone(packet);bad.leads[0].observations[0].comparison_key="invented";
const counts=Object.fromEntries(Object.keys(packet.coverage).map(k=>[k,0]));
const legacy={schema_version:1,status:"unavailable",coverage:{...counts,source_rows:1,legacy_rows:1},leads:[]};
const zero={schema_version:1,status:"assessed",coverage:{...counts,source_rows:2,decoded_rows:2,bound_awards:1,assessed_awards:1},leads:[]};
for(const [doc,s] of [[null,{}],[bad,{}],[legacy,{}],[zero,{}],[packet,{demo:true}],[packet,{demo:undefined}]]){
 const w=view(doc,s);w.show(expected[0].case_id);assert(!saves(w.detail).length&&!fields(w.detail).length);
 assert.equal(w.urls.size,0);
}
""")

    def test_exact_verifier_byte_limit_never_truncates_identifiers(self):
        self.check(r"""
const base=expected[0],measured=view();measured.show(base.case_id);
saves(row(measured,base))[0].click();const size=Buffer.byteLength(measured.downloads[0].body,"utf8");
for(const target of [16383,16384,16385]){
 const n=target-size;assert(n>0);const ref="610"+"8".repeat(Math.floor(n/2)),rec=base.source_record_number+(n%2?"9":"");
 const loc={...base,source_record_number:rec,case_id:"philgeps:award:"+ref};loc.selection_key=loc.case_id;
 const doc=structuredClone(packet),l=doc.leads.find(e=>e.case_id===base.case_id);l.case_id=loc.case_id;
 for(const o of l.observations){o.raw_award_reference=ref;if(o.source_sha256===base.source_sha256)o.source_record_number=rec;}
 const w=view(doc);w.show(loc.case_id);const item=row(w,loc);
 if(target>16384){assert(!saves(item).length&&!fields(item).length);assert.match(text(item),/size limit/i);assert.equal(w.urls.size,0);}
 else{saves(item)[0].click();const body=w.downloads[0].body;assert.equal(Buffer.byteLength(body),target);equalBody(body,loc);}
}
""")


if __name__ == "__main__":
    unittest.main()
