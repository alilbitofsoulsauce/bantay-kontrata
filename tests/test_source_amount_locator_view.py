"""Replay the money conflict panel's exact local downloads against original synthetic CSVs."""
import json
import subprocess
import unittest

import test_refresh_official as staging
import test_source_audit_case_return as shared
from source_observations import sha256
from source_row_verifier import verify_source_row
from tools.audit_source_amount_conflicts import report

FEATURE = "source_amount_conflict_audit"
SNAP = "1" * 64

# Reuse the actual source-index, tab, print and focus handlers. Add observable
# local browser download APIs to its connected DOM before production startup.
MARK = "  run(code);"
assert shared.HARNESS.count(MARK) == 1
HARNESS = shared.HARNESS.replace(MARK, "  installBrowser(ctx); " + MARK) + r"""
const feature="source_amount_conflict_audit", panel="sourceAmountConflictAudit";
const saves=n=>all(n).filter(e=>e.classList.contains("source-locator-save"));
const fields=n=>all(n).filter(e=>e.classList.contains("source-locator-json"));
let browserState,settings,fixture;
function installBrowser(ctx){
  const urls=new Map(),revoked=[],downloads=[],timers=[],attempts=[];
  browserState={urls,revoked,downloads,timers,attempts};
  const node=ctx.node;
  ctx.node=(tag,...args)=>{
    const e=node(tag,...args);
    if(tag==="a"){const dispatch=e.click.bind(e);e.download="";e.click=()=>{
      if(!e.download){assert(!/^https?:/i.test(e.href||""));return dispatch();}
      assert(e.isConnected,"anchor attached for local download");
      const blob=urls.get(e.href);assert(blob,"local Blob URL only");attempts.push(e.href);
      if(settings.download==="blocked")throw Error("blocked download");
      downloads.push({name:e.download,body:blob.body,href:e.href,type:blob.type});
    };}
    return e;
  };
  ctx.document.createElement=ctx.node;
  const localURL=class extends URL{
    static createObjectURL(b){
      if(settings.download==="unsupported")throw Error("no object URL support");
      const href="blob:fixture/"+(urls.size+1);urls.set(href,b);return href;
    }
    static revokeObjectURL(href){assert(urls.has(href));revoked.push(href);}
  };
  const blob=class {constructor(parts,opts){this.body=parts.join("");this.type=opts.type;}};
  Object.assign(ctx,{URL:localURL,Blob:blob,TextEncoder,setTimeout:fn=>timers.push(fn),
    publicReviewDemo:settings.demo});
  Object.assign(ctx.window,{URL:localURL,Blob:blob,setTimeout:ctx.setTimeout});
  for(const obj of [ctx,ctx.window])for(const k of ["navigator","fetch","localStorage","sessionStorage","reviewLog"])
    if(!Object.hasOwn(obj,k))Object.defineProperty(obj,k,{get(){assert.fail("Unexpected private or network access: "+k)}});
}
function view(doc=packet,spec={}){
  settings={demo:false,...spec};fixture={snapshot_id:snap};
  if(doc!==null)fixture[feature]=structuredClone(doc);
  if(Object.hasOwn(spec,"snapshot"))fixture.snapshot_id=spec.snapshot;
  const w=world();Object.assign(w,browserState);
  w.detail=w.id(panel+"Detail");w.flush=()=>{while(w.timers.length)w.timers.shift()();};
  w.show=k=>{w.open(panel,true);w.choose(panel,k);};
  return w;
}
function row(w,loc){
  const label="Logical CSV row "+loc.source_record_number;
  const els=all(w.detail).filter(e=>e.tag==="li"&&text(e).includes(loc.source_sha256)&&
    all(e).some(p=>p.textContent.includes(loc.source_release)&&p.textContent.endsWith(label)));
  assert.equal(els.length,1,"one exact source release, digest and logical row");
  return els[0];
}
function equalBody(body,loc){
  assert.equal(typeof body,"string");assert.deepEqual(JSON.parse(body),loc);
  assert(body.endsWith("\n"));assert(Buffer.byteLength(body,"utf8")<=16384);
  assert(!body.includes("PRIVATE_MARKER"),"no fixture titles/notes");
}
"""


@unittest.skipUnless(shared.index.NODE, "Node.js is required for dashboard JS regression")
class SourceAmountLocatorViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)

        def cells(award, bid, price, abc):
            return {**staging.award_fields(bid, award, price),
                    "Approved Budget of the Contract": abc, "Award Title": "PRIVATE_MARKER"}

        files = [
            (fx.source("A.csv", staging.source_fields("7", **{
                "Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "quoted\nmultiline"}),
                cells(" 00501 ", "501", " \u20b1 1,000.01 ", "1,900.10")),
             "2", (" 00501 ", " \u20b1 1,000.01 ", "501", "1,900.10")),
            (fx.source("B.csv", cells("501", " 00501 ", "1000.02", "1850.10")),
             "1", ("501", "1000.02", " 00501 ", "1850.10")),
        ]
        cls.stage = fx.fixture_base()
        cls.expected, cls.cells, cls.originals = [], {}, {}
        for i, (release, (f, row, raw)) in enumerate([
            ("2026Q4", files[0]), ("2027Q1", files[1]), ("2027Q2", files[0])
        ]):
            cls.stage, _ = fx.stage(cls.stage, f, "save-" + str(i), release)
            digest = sha256(f)
            cls.originals[digest] = f
            for kind, field, ref, values in [
                ("award", "contract_amount_php", "award_reference", raw[:2]),
                ("tender", "approved_budget_php", "bid_reference", raw[2:]),
            ]:
                case = "philgeps:" + kind + ":501"
                cls.expected.append(dict(schema_version=1, source_system="philgeps_quarterly",
                    audit=FEATURE, selection_key=case + "|" + field, case_id=case, field=field,
                    source_release=release, source_sha256=digest, source_record_number=row,
                    fields=[ref, field], dashboard_snapshot_id=SNAP))
                cls.cells[kind, digest] = dict(zip((ref, field), values))
        cls.packet = report(cls.stage)
        if len(cls.packet["leads"]) != 2:
            raise AssertionError("Expected separate same-number Award and Tender conflicts.")

    def check(self, script):
        program = "const [packet,expected,snap]=" + json.dumps([self.packet, self.expected, SNAP]) + ";\n"
        run = subprocess.run([shared.index.NODE, "-", str(shared.index.ROOT / "dashboard_template.html")],
                             input=program+HARNESS+script, encoding="utf-8", capture_output=True,
                             cwd=shared.index.ROOT, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout

    def test_explicit_local_downloads_replay_both_roles_and_alias_rows(self):
        out = self.check(r"""
const w=view(),actual=[];
for(const lead of packet.leads){
  const k=lead.case_id+"|"+lead.field;w.show(k);
  assert.equal(saves(w.detail).length,3);assert.equal(fields(w.detail).length,0);
  assert.equal(w.downloads.length,actual.length,"selecting a comparison never starts a download");
  for(const loc of expected.filter(x=>x.selection_key===k)){
    const item=row(w,loc),[b]=saves(item);
    assert.equal(b.tag,"button");assert.equal(b.type,"button");
    const label=b.getAttribute("aria-label");assert(label&&label.includes(loc.source_release));
    b.click();
    assert.equal(w.downloads.length,actual.length+1);const dl=w.downloads.at(-1);
    assert.equal(dl.type,"application/json");const role=loc.case_id.split(":")[1];
    assert.equal(dl.name,"bantay-"+role+"-"+loc.source_release+"-"+loc.source_sha256+"-row-"+loc.source_record_number+".json");
    const [f]=fields(item);assert(f&&f.tag==="textarea"&&f.readOnly);
    const fallbackName=f.getAttribute("aria-label");
    for(const name of [label,fallbackName]){
      assert(name&&name.toLowerCase().includes(role)&&name.includes("501")&&name.includes(loc.source_release));
      assert(name.includes("logical row "+loc.source_record_number)&&name.includes(loc.source_sha256));
    }
    assert.equal(f.value,dl.body);equalBody(dl.body,loc);actual.push(JSON.parse(dl.body));
  }
}
assert.equal(new Set(w.downloads.map(d=>d.name)).size,6);
w.flush();assert.deepEqual(w.revoked.sort(),[...w.urls.keys()].sort());
process.stdout.write(JSON.stringify(actual));
""")
        actual = json.loads(out)
        self.assertCountEqual(actual, self.expected)
        for loc in actual:
            digest = loc["source_sha256"]
            role = loc["case_id"].split(":")[1]
            result = verify_source_row(self.stage, self.originals[digest], loc)
            self.assertEqual(result["status"], "matched")
            self.assertEqual(result["cells"], self.cells[role, digest])

    def test_exact_selectable_fallback_when_download_is_blocked(self):
        self.check(r"""
for(const download of ["blocked","unsupported"]){
 const w=view(packet,{download,snapshot:"not a digest"}),loc={...expected[0]};
 delete loc.dashboard_snapshot_id;w.show(loc.selection_key);const item=row(w,loc);
 assert.equal(fields(item).length,0);saves(item)[0].click();const [f]=fields(item);
 assert(f&&f.readOnly&&f.tag==="textarea");equalBody(f.value,loc);
 assert.equal(w.downloads.length,0);w.flush();
 assert.equal(w.revoked.length,w.urls.size,"revoke even after a blocked anchor click");
}
""")

    def test_invalid_absent_legacy_unassessed_zero_and_demo_do_not_offer_locators(self):
        self.check(r"""
const invalid=structuredClone(packet);invalid.leads[0].observations[0].raw_reference="502";
const empty={schema_version:1,status:"unavailable",coverage:{...Object.fromEntries(
 Object.keys(packet.coverage).map(k=>[k,0])),source_rows:2,legacy_rows:2},leads:[]};
const zero={...empty,status:"assessed",coverage:{...empty.coverage,decoded_rows:2,legacy_rows:0,
 bound_case_fields:1,assessed_case_fields:1}};
for(const [doc,settings] of [[null,{}],[invalid,{}],[empty,{}],[zero,{}],[packet,{demo:true}],
 [packet,{demo:undefined}]]){
 const w=view(doc,settings);w.show(expected[0].selection_key);
 assert.equal(saves(w.detail).length,0);assert.equal(fields(w.detail).length,0);assert.equal(w.urls.size,0);
}
""")

    def test_relabelled_role_and_route_cannot_create_locator(self):
        self.check(r"""
const loc=expected[0],w=view();
const lead=w.data[feature].leads.find(l=>l.case_id===loc.case_id);
const route=w.id(panel+"Select").sourceIndexRoutes.find(r=>r.value===loc.selection_key);
assert(lead&&route);
lead.field="approved_budget_php";route.qualifier=lead.field;
w.show(loc.selection_key);
assert.equal(saves(w.detail).length,0,"route value is still the originally validated Award amount");
assert.equal(fields(w.detail).length,0);assert.equal(w.urls.size,0);
""")

    def test_stale_controls_do_not_download_or_recreate_text(self):
        self.check(r"""
for(const why of ["clear","select-back","rerender","report","snapshot","remove-observation",
  "edit-anchor","collapse-reopen","tab-return","index-return"]){
 const w=view(),loc=expected[0];w.pick(loc.case_id);
 const [,back]=w.route("Different recorded amounts",panel,loc.selection_key);
 const item=row(w,loc),old=saves(item)[0];assert(old,"row control");
 if(why==="clear")w.choose(panel,"");
 if(why==="select-back"){w.choose(panel,expected[1].selection_key);w.choose(panel,loc.selection_key);}
 if(why==="rerender"){w.render(panel);w.choose(panel,loc.selection_key);}
 if(why==="report")w.data[feature]=structuredClone(w.data[feature]);
 if(why==="snapshot")w.data.snapshot_id="0".repeat(64);
 if(why==="remove-observation"||why==="edit-anchor"){
   const lead=w.data[feature].leads.find(l=>l.case_id===loc.case_id);
   const i=lead.observations.findIndex(o=>o.source_release===loc.source_release&&o.source_sha256===loc.source_sha256);
   assert(i>=0);if(why==="edit-anchor")lead.observations[i].source_record_number="77";else lead.observations.splice(i,1);
 }
 if(why==="collapse-reopen"){w.open(panel,false);w.open(panel,true);}
 if(why==="tab-return"){w.tab(1);w.tab(0);}
 if(why==="index-return"){back.click();}
 old.click();assert.equal(w.urls.size,0,why);assert.equal(fields(item).length,0,why);
 assert.equal(fields(w.detail).length,0,why);
}
""")

    def test_print_excludes_controls_fallback_and_other_role(self):
        self.check(r"""
for(const loc of expected.slice(0,2)){
 const w=view();w.show(loc.selection_key);
 const item=row(w,loc);saves(item)[0].click();assert.equal(fields(item).length,1);
 const button=all(w.detail).find(e=>e.id===panel+"Print");assert(button);button.click();
 const printed=w.before(),d=w.id("printDossier");
 assert(printed.includes(loc.case_id)&&printed.includes(loc.source_sha256));
 assert(!printed.includes(expected.slice(0,2).find(o=>o.case_id!==loc.case_id).case_id));
 assert(!saves(d).length&&!fields(d).length);
 assert.doesNotMatch(printed,/source_system|selection_key|save source locator|PRIVATE_MARKER/i);
 w.after();w.choose(panel,"");assert(!w.before().includes("philgeps:"));
 assert.equal(w.downloads.length,1,"print never requests a second download");
}
""")

    def test_exact_16k_boundary_never_exports_truncated_json(self):
        # The verifier accepts at most 16 KiB. Decimal IDs are strings, not
        # JS numbers; preserve the full ID twice, in case_id and selection_key.
        self.check(r"""
const base=expected[0],measured=view();measured.show(base.selection_key);
saves(row(measured,base))[0].click();const initialBytes=Buffer.byteLength(measured.downloads[0].body);
for(const target of [16383,16384,16385]){
 const extra=target-initialBytes;assert(extra>0);
 const ref="501"+"8".repeat(Math.floor(extra/2)),rec=base.source_record_number+(extra%2?"9":"");
 const loc={...base,case_id:"philgeps:award:"+ref,source_record_number:rec};
 loc.selection_key=loc.case_id+"|"+loc.field;
 const doc=structuredClone(packet);
 for(const l of doc.leads){
   const isAward=l.case_id===base.case_id;if(isAward)l.case_id=loc.case_id;
   for(const o of l.observations){
     if(isAward)o.raw_reference=ref;
     if(o.source_sha256===base.source_sha256)o.source_record_number=rec;
   }
 }
 const w=view(doc);w.show(loc.selection_key);const item=row(w,loc);
 if(target>16384){
   assert(!saves(item).length&&!fields(item).length);
   assert.match(text(item),/size limit/i);assert.equal(w.urls.size,0);
 }else{
   assert.equal(saves(item).length,1);saves(item)[0].click();assert.equal(w.downloads.length,1);
   const body=w.downloads[0].body;assert.equal(Buffer.byteLength(body),target);equalBody(body,loc);
 }
}
""")

if __name__ == "__main__":
    unittest.main()
