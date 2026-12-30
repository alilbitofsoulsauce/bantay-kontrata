"""Metadata-only original-row downloads for the private Award publication chronology audit."""
import json
import subprocess
import unittest

import test_awardee_name_locator_view as connected
import test_refresh_official as staging
from source_observations import sha256
from source_row_verifier import verify_source_row
from test_award_publication_chronology_audit import row as record
from tools.audit_tender_closing_clocks import report as clock_report
from tools.audit_award_publication_chronology import report

AUDIT = "award_publication_chronology_audit"
SNAP = "e1" * 32
FIELDS = ["award_reference", "award_date", "award_published_date"]
# Reuse the local Blob/denied-download harness and native descendant
# textContent semantics. The production renderer, index and verifier run as-is.
_OLD = 'const feature="awardee_name_conflict_audit",panel="awardeeNameConflictAudit";'
assert connected.HARNESS.count(_OLD) == 1
HARNESS = connected.HARNESS.replace(
    _OLD, 'const feature="award_publication_chronology_audit",panel="awardPublicationChronologyAudit";'
).replace('fixture={snapshot_id:snap};','fixture={snapshot_id:snap,...(spec.siblings||{})};') + r"""
const question="Recorded Award publication before Award Date";
function exactBody(body,loc){
 equalBody(body,loc);
 assert.equal(body,JSON.stringify(loc,null,2)+"\n","file and fallback keep the exact v1 bytes");
 assert.doesNotMatch(body,/PRIVATE_MARKER|Imported:|https?:|\.csv|raw_award|observed_at/);
}
"""

NODE, ROOT = connected.downloads.shared.index.NODE, connected.downloads.shared.index.ROOT


@unittest.skipUnless(NODE, "Node required for shipped dashboard controls")
class AwardPublicationLocatorViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)
        a_cells = [(" 00610 ", "\t21/10/2026 08:05 AM", " 20/10/2026 "),
                   ("610", "21/10/2026 23:59", "20/10/2026 00:01"),
                   ("611", "01/03/2024", "29/02/2024")]
        b_cells = [("00610", "21/10/2026", "20/10/2026 1:00 pm")]

        def entry(raw, closing_clock):
            return record(*raw, **{"Bid Reference No.": "610", "Award Title": "PRIVATE_MARKER",
                                   "Closing Date": "19/10/2026 " + closing_clock})

        # Logical CSV row 2, despite a non-Tagum quoted multiline first row.
        a = f.source("A.csv", record("900", "", "", **{
            "Procuring Entity (PE)": "OTHER BUYER", "Award Title": "first\r\nsecond"}),
            *(entry(raw, "09:00") for raw in a_cells), record("612", "21/10/2026", ""))
        b = f.source("B.csv", record("901", "", "", **{"Procuring Entity (PE)": "OTHER BUYER"}),
                     entry(b_cells[0], "15:00"), record("612", "", "20/10/2026"))
        # Two distinct files collide on release/typed case/row. The later release
        # aliases the first file, not the row with the same ordinal in the second.
        cls.expected, cls.cells, cls.originals = [], {}, {}
        cls.stage = f.fixture_base()
        for i, (release, original, first, rows) in enumerate([
                ("2026Q4", a, 2, a_cells), ("2026Q4", b, 2, b_cells), ("2027Q1", a, 2, a_cells)]):
            cls.stage, _ = f.stage(cls.stage, original, "stage-" + str(i), release)
            digest = sha256(original)
            cls.originals[digest] = original
            for n, raw in enumerate(rows, first):
                case = "philgeps:award:" + str(int(raw[0]))
                loc = dict(schema_version=1, source_system="philgeps_quarterly", audit=AUDIT,
                           selection_key=case, case_id=case, source_release=release, source_sha256=digest,
                           source_record_number=str(n), fields=FIELDS, dashboard_snapshot_id=SNAP)
                cls.expected.append(loc)
                cls.cells[digest, str(n)] = dict(zip(FIELDS, raw))
        cls.packet = report(cls.stage)
        cls.clocks = clock_report(cls.stage)
        assert [x["case_id"] for x in cls.clocks["leads"]] == ["philgeps:tender:610"]
        assert [x["case_id"] for x in cls.packet["leads"]] == ["philgeps:award:610", "philgeps:award:611"]

    def check(self, script):
        program = "const [packet,expected,snap,clocks]=" + json.dumps([self.packet, self.expected, SNAP, self.clocks]) + ";\n"
        r = subprocess.run([NODE, "-", str(ROOT / "dashboard_template.html")], input=program+HARNESS+script,
                           capture_output=True, encoding="utf8", timeout=35, cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_download_each_actual_original_row_from_index_and_verify_literal_cells(self):
        actual = json.loads(self.check(r"""
const w=view(),out=[],names=new Set();
for(const lead of packet.leads){
 w.pick(lead.case_id);w.route(question,panel,lead.case_id);
 assert.equal(saves(w.detail).length,lead.observations.length);
 assert.equal(fields(w.detail).length,0);
 for(const loc of expected.filter(l=>l.case_id===lead.case_id)){
  const item=row(w,loc),[button]=saves(item),o=lead.observations.find(r=>
   r.source_release===loc.source_release&&r.source_sha256===loc.source_sha256&&r.source_record_number===loc.source_record_number);
  assert.deepEqual(all(item).filter(e=>e.tag==="strong").map(e=>e.textContent),
     [o.raw_award_reference,o.raw_award_date,o.raw_award_published_date]);
  assert.equal(w.downloads.length,out.length,"no automatic download");
  assert(button&&button.tag==="button"&&button.type==="button");assert(button.getAttribute("aria-label").includes(button.textContent));button.click();
  const dl=w.downloads.at(-1);assert.equal(w.downloads.length,out.length+1);exactBody(dl.body,loc);
  assert.equal(dl.name,"bantay-award-publication-"+loc.source_release+"-"+loc.source_sha256+"-row-"+loc.source_record_number+".json");
  assert.equal(dl.type,"application/json");const [f]=fields(item);
  assert(f.readOnly&&f.tag==="textarea");assert.equal(f.value,dl.body);
  for(const el of [button,f]){
   const label=el.getAttribute("aria-label");
   for(const term of ["Award "+loc.case_id.split(":").at(-1),"publication",loc.source_sha256,
                       loc.source_release,"logical row "+loc.source_record_number])assert(label.toLowerCase().includes(term.toLowerCase()),label);
   assert(!names.has(label));names.add(label);
  }
  out.push(JSON.parse(dl.body));
 }
}
assert.equal(new Set(w.downloads.map(x=>x.name)).size,expected.length);
w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());process.stdout.write(JSON.stringify(out));
"""))
        self.assertCountEqual(actual, self.expected)
        for loc in reversed(actual):
            digest, n = loc["source_sha256"], loc["source_record_number"]
            self.assertEqual(verify_source_row(self.stage, self.originals[digest], loc), dict(
                status="matched", schema_version=1, cells=self.cells[digest, n]))
            other = next(src for h, src in self.originals.items() if h != digest)
            self.assertEqual(verify_source_row(self.stage, other, loc), {"status": "mismatch", "schema_version": 1})

    def test_denied_or_unsupported_download_exact_fallback_dies_on_navigation(self):
        self.check(r"""
for(const [download,why] of [["blocked","choose"],["unsupported","clear"],["blocked","collapse"],
                             ["unsupported","tab"],["blocked","return"],["blocked","choose-back"],["blocked","render-back"]]){
 const w=view(packet,{download,snapshot:"unavailable"}),loc={...expected[0]};delete loc.dashboard_snapshot_id;
 w.pick(loc.case_id);const [,back]=w.route(question,panel,loc.case_id);
 const item=row(w,loc),button=saves(item)[0];button.click();
 const [f]=fields(item);assert(f&&f.tag==="textarea"&&f.readOnly);exactBody(f.value,loc);
 assert.match(text(item),/Download unavailable/i);
 const n=w.attempts.length;assert.equal(w.downloads.length,0);
 if(why==="choose")w.choose(panel,"philgeps:award:611");
 if(why==="clear")w.choose(panel,"");
 if(why==="collapse"){w.open(panel,false);w.open(panel,true);}
 if(why==="tab"){w.tab(1);w.tab(0);}
 if(why==="return")back.click();
 if(why==="choose-back"){w.choose(panel,"philgeps:award:611");w.choose(panel,loc.case_id);}
 if(why==="render-back"){w.render(panel);w.show(loc.case_id);}
 assert(!f.isConnected,why);button.click();assert(!fields(w.detail).length,why);
 assert.equal(w.attempts.length,n,why);w.flush();assert.equal(w.revoked.length,w.urls.size);
}
""")

    def test_stale_saved_control_clears_old_json_and_never_downloads_other_row(self):
        self.check(r"""
for(const why of ["case","snapshot","report","route","raw-0","raw-1","raw-2","role-0","role-1","role-2",
                  "visible-row","visible-hash","observed-at","visible-dates","source-spelling","button","row-position","snapshot-line","hidden","detached-select","replaced-observation"]){
 const w=view(),loc=expected[0];w.pick(loc.case_id);const [,back]=w.route(question,panel,loc.case_id);
 const item=row(w,loc),button=saves(item)[0];button.click();assert.equal(w.downloads.length,1);
 const nativeParagraph=back.parentElement,label=all(nativeParagraph).find(e=>e.tag==="span"&&e.textContent.includes(loc.case_id));
 assert(label&&nativeParagraph.textContent.includes("Back to source audit case"));
 const o=w.data[feature].leads.find(l=>l.case_id===loc.case_id).observations.find(o=>
    o.source_release===loc.source_release&&o.source_sha256===loc.source_sha256&&o.source_record_number===loc.source_record_number);
 if(why==="case")label.textContent="Award 611 | Case ID: philgeps:award:611";
 if(why==="snapshot")w.data.snapshot_id="8".repeat(64);
 if(why==="report")w.data[feature]=structuredClone(w.data[feature]);
 if(why==="route")w.id(panel+"Select").sourceIndexRoutes.find(r=>r.caseId===loc.case_id).qualifier="tender";
 if(why.startsWith("raw-"))all(item).filter(e=>e.tag==="strong")[+why.at(-1)].textContent+=" ";
 if(why.startsWith("role-"))all(item).filter(e=>e.tag==="p"&&e.textContent.includes("(raw cell)"))[+why.at(-1)].textContent+=" changed";
 if(why==="visible-row")all(item).find(e=>e.tag==="p"&&e.textContent.includes("Logical CSV row")).textContent+="9";
 if(why==="visible-hash")all(item).find(e=>e.tag==="p"&&e.textContent.includes("Source SHA-256")).textContent+="0";
 if(why==="observed-at")all(item).find(e=>e.tag==="p"&&/Imported:|Import time/.test(e.textContent)).textContent+="0";
 if(why==="visible-dates")all(w.detail).find(e=>e.tag==="p"&&e.textContent.includes("Recorded local days")).textContent+="9";
 if(why==="source-spelling")o.raw_award_reference=o.raw_award_reference.trim();
 if(why==="hidden")w.id("evidence").hidden=true;
 if(why==="detached-select")w.id(panel+"Select").remove();
 if(why==="snapshot-line")all(w.detail).find(e=>e.tag==="p"&&e.textContent.startsWith("Snapshot:")).textContent+="9";
 if(why==="replaced-observation"){const obs=w.data[feature].leads.find(l=>l.case_id===loc.case_id).observations;
   obs[obs.indexOf(o)]=structuredClone(o);}
 if(why==="button")row(w,expected[1]).append(button);
 if(why==="row-position")item.parentElement.append(item);
 button.click();assert.equal(w.downloads.length,1,why);
 assert.equal(fields(item).length,0,why);assert.equal(w.urls.size,1,why);
}
""")

    def test_unavailable_demo_split_and_print_have_no_locator_leak(self):
        self.check(r"""
const c=Object.fromEntries(Object.keys(packet.coverage).map(k=>[k,0]));
const legacy={schema_version:1,status:"unavailable",coverage:{...c,source_rows:1,legacy_rows:1},leads:[]};
const zero={schema_version:1,status:"assessed",coverage:{...c,source_rows:1,decoded_rows:1,
 bound_awards:1,assessed_awards:1,complete_date_rows:1},leads:[]};
const bad=structuredClone(packet);bad.leads[0].observations[0].raw_award_published_date="not a date";
for(const [doc,s] of [[null,{}],[legacy,{}],[zero,{}],[bad,{}],[packet,{demo:true}],[packet,{demo:undefined}]]){
 const w=view(doc,s);w.show(expected[0].case_id);assert(!saves(w.detail).length&&!fields(w.detail).length);
 assert.equal(w.urls.size,0);
}
const w=view(),loc=expected[0];w.show("philgeps:award:612");assert(!saves(w.detail).length);
w.show(loc.case_id);saves(row(w,loc))[0].click();
all(w.detail).find(e=>e.id===panel+"Print").click();const body=w.before(),ds=w.id("printDossier");
assert(body.includes(loc.case_id)&&body.includes(loc.source_sha256));assert(!body.includes("philgeps:award:611"));
assert(!saves(ds).length&&!fields(ds).length);assert.doesNotMatch(body,/source_system|selection_key|save source locator|PRIVATE_MARKER/i);
w.after();w.choose(panel,"");assert(!w.before().includes("philgeps:"));assert.equal(w.downloads.length,1);
""")

    def test_same_number_tender_route_cannot_export_award_locator(self):
        self.check(r"""
const aw="philgeps:award:610",te="philgeps:tender:610",loc=expected[0];
const w=view(packet,{siblings:{tender_closing_clock_audit:clocks}});
w.pick(aw);const [,back]=w.route(question,panel,aw),old=saves(row(w,loc))[0];old.click();
assert.equal(w.downloads.length,1);back.click();w.pick(te);
const buttons=all(w.id(idx+"Detail")).filter(e=>e.tag==="button");assert.equal(buttons.length,1);
assert(!text(buttons[0]).includes(question));w.route(text(buttons[0]),clock,te+"|2026-10-19");
assert(!fields(w.detail).length);old.click();assert.equal(w.downloads.length,1);
assert(!saves(w.id(clock+"Detail")).length,"No Award controls attached to the Tender's source rows");
w.choose(panel,te);assert(!saves(w.detail).length&&!fields(w.detail).length);
assert(!w.before().includes(aw));w.after();
""")

    def test_verifier_limit_is_exact_and_long_row_numbers_survive_unchanged(self):
        self.check(r"""
const base=expected[1],measured=view();measured.show(base.case_id);
saves(row(measured,base))[0].click();const size=Buffer.byteLength(measured.downloads[0].body);
for(const target of [16383,16384,16385]){
 const loc={...base,source_record_number:base.source_record_number+"5".repeat(target-size)};
 const doc=structuredClone(packet);
 for(const l of doc.leads)for(const o of l.observations)
  if(o.source_sha256===base.source_sha256&&o.source_record_number===base.source_record_number)o.source_record_number=loc.source_record_number;
 const w=view(doc);w.show(loc.case_id);const item=row(w,loc);
 if(target>16384){
  assert(!saves(item).length&&!fields(item).length);assert.match(text(item),/size limit/i);assert.equal(w.urls.size,0);
 }else{
  saves(item)[0].click();const dl=w.downloads[0];assert.equal(Buffer.byteLength(dl.body),target);exactBody(dl.body,loc);
  assert.equal(dl.name,"bantay-award-publication-"+loc.source_release+"-"+loc.source_sha256+".json");
 }
}
""")


if __name__ == "__main__":
    unittest.main()
