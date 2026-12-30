"""Local synthetic screen/print coverage for exact curated notice links."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from evidence_cases import RELATIVE_EVIDENCE_PATH, load_evidence_cases


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "dashboard_template.html"
CASES = ROOT / "data" / "official" / "evidence_cases.json"
NODE = os.environ.get("BANTAY_TEST_NODE") or shutil.which("node")

FIXTURE = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(process.argv[1],"utf8");
const saved = JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
const cases = Array.isArray(saved) ? saved : saved.cases;
const legacy = id=>"https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid="+id;
const modern = id=>"https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/"+id;
const missing = "Exact notice link unavailable in this snapshot.";
const fiction = "FICTIONAL TRAINING SCENARIO";
function snippet(from,to){
  const start=source.indexOf(from),end=source.indexOf(to,start+from.length);
  assert(start>=0 && end>start,from);
  return source.slice(start,end);
}
const code=[
  snippet("const evidencePackets =", "/* ---------- BROWSER-ONLY EVIDENCE WORKSHEET"),
  snippet("const unverifiedEvidenceTitle =", "/* ---------- PRINTABLE MODEL TRIAGE DOSSIER"),
].join("\n");
function descendants(item){
  return typeof item==="string" ? [] : [item,...item.children.flatMap(descendants)];
}
const anchors=item=>descendants(item).filter(x=>x.tag==="a");
const text=item=>typeof item==="string" ? item : [item.text,...item.children.map(text)].join(" ").trim();
function fixture(packets){
  const elements=new Map(),events=new Map(),focus=[],prints=[];
  function node(tag,text="",className=""){
    const classes=new Set(className.split(" ").filter(Boolean));
    return {
      tag,text,attrs:new Map(),children:[],hidden:false,parent:null,
      classList:{add(...names){for(const name of names) classes.add(name);}},
      setAttribute(name,value){this.attrs.set(name,value);},
      append(...children){
        for(const child of children) if(typeof child!=="string") child.parent=this;
        this.children.push(...children);
      },
      replaceChildren(...children){this.children=[];this.append(...children);},
      querySelector(selector){
        return this.children.flatMap(descendants).find(child=>selector.startsWith(".")
          ? child.classes.has(selector.slice(1)) : child.tag===selector);
      },
      remove(){this.parent.children=this.parent.children.filter(child=>child!==this);},
      focus(){focus.push(this);},
      classes,
    };
  }
  const id=name=>elements.get(name) ?? elements.set(name,node("div")).get(name);
  const window={
    addEventListener(name,callback){events.set(name,callback);},
    print(){
      events.get("beforeprint")();
      prints.push(id("printDossier"));
    },
  };
  vm.runInNewContext(code+"\ninitializeEvidenceWorkspace();",{
    node,id,window,URL,data:{snapshot_id:"sample-edition-only",evidence_cases:packets},FICTIONAL_NOTICE:fiction,
    money:Intl.NumberFormat("en-PH",{style:"currency",currency:"PHP"}),
    externalLink(label,href){const link=node("a",label);link.href=href;return link;},
    drawEvidenceWorksheet(container){container.append(node("p","Synthetic worksheet only"));},
  });
  const heading=()=>id("evidenceCase").querySelector("h3");
  const screen=id("evidenceCase");
  return {
    id,screen,heading,focus,prints,
    select(index){id("evidenceQueue").children[index].onclick();},
    print(){
      const control=descendants(screen.children[0]).find(x=>x.tag==="button" && x.text==="Print brief");
      assert(control,"the real curated view has a print control");
      control.onclick();
      assert.equal(prints.at(-1),id("printDossier"));
      return id("printDossier");
    },
  };
}
const item=(label,url)=>({
  label, value:"2026-11-06T09:00:00+08:00", amount_php:12345, source_url:url,
  source_section:"Recorded section "+label, excerpt:"Stored excerpt "+label, evidence_note:"Recorded observation only.",
});
function packet(url,reference="90003333",title="Synthetic curated notice"){
  return {
    id:"fixture-curated",title,source_type:"official_notice",official_reference:reference,source_url:url,
    source_label:"Frozen source label",source_version:"Recorded edition 2",source_checked_on:"2026-11-10",
    evidence_outcome:"not_assessable",summary:"Source-only synthetic case.",source_limit:"No claim of compliance.",
    reviewer_prompt:"Compare the archived document.",timeline:[item("Portal close",url)],lot_budgets:[item("Lot one",url)],
  };
}
"""


@unittest.skipUnless(NODE, "Node is required for curated evidence link regressions.")
class CuratedEvidenceNoticeTests(unittest.TestCase):
    def invoke(self, checks, cases_path=CASES):
        result = subprocess.run(
            [NODE, "-e", FIXTURE + checks, str(TEMPLATE), str(cases_path)],
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_shipped_legacy_and_synthetic_modern_keep_exact_links_in_screen_and_print(self):
        self.invoke(r"""
const shipped=cases.find(x=>x.id==="tagum-11424537");
assert.equal(shipped.source_url,legacy(shipped.official_reference));
const publishedModern=packet(modern("90003333"),"90003333","Second source-only case");
const f=fixture([shipped,publishedModern]);
for(const [index,chosen] of [shipped,publishedModern].entries()){
  if(index===1){
    f.select(index);
    assert.equal(f.focus.at(-1),f.heading());
    assert.equal(f.id("evidenceQueue").children[index].attrs.get("aria-pressed"),"true");
  }
  assert.equal(f.heading().text,chosen.title);
  assert.equal(f.screen.querySelector(".brief-callout").querySelector("p").text,chosen.summary);
  assert.equal(f.screen.querySelector(".brief-next").querySelector("p").text,chosen.reviewer_prompt);
  const primary=anchors(f.screen.children[0]);
  assert.deepEqual(primary.map(a=>[a.text,a.href]),[["Open official notice",chosen.source_url]]);
  const report=f.print();
  const observations=[...chosen.timeline,...chosen.lot_budgets];
  assert.deepEqual(anchors(report).map(a=>a.href),Array(1+observations.length).fill(chosen.source_url));
  assert.equal(anchors(report)[0].text,chosen.source_label);
  assert.ok(text(report).includes(chosen.source_url),"exact source URL is printed as selectable text");
  for(const row of observations) assert.ok(text(report).includes(row.source_section));
  assert.match(text(report),/Scoring mode: evidence only. No model score was computed/);
  assert.doesNotMatch(text(report),/Synthetic worksheet only/);
}
""")

    def test_mismatched_missing_and_unknown_notice_links_do_not_leave_an_exact_cta_or_copyable_url(self):
        self.invoke(r"""
const expected="90003333", valid=legacy(expected);
for(const [url,reference] of [
  [legacy("90003334"),expected],
  ["https://philgeps.gov.ph/Indexes/Index",expected],
  ["https://example.gov.ph/record/90003333",expected],
  [null,expected],
  [valid," 90003333 "],
  [valid,null],
]){
  const example=packet(url,reference);
  example.timeline[0].source_url=valid; // Even an independently matching child cannot rescue an unbound packet.
  const f=fixture([example]);
  assert.deepEqual(anchors(f.screen),[]);
  assert.ok(text(f.screen.children[0]).includes(missing),"screen header explains the unavailable exact source");
  const report=f.print();
  assert.deepEqual(anchors(report),[]);
  assert.ok(text(report).includes(missing));
  if(url) assert.ok(!text(report).includes(url),"unbound destination is not offered as a print citation");
  assert.ok(!text(report).includes(valid),"no per-row fallback when the packet source is unbound");
  for(const imprint of ["Recorded edition 2","Checked 2026-11-10","Stored excerpt Portal close",
                        "Recorded section Portal close","Stored excerpt Lot one","Recorded section Lot one"]){
    assert.ok(text(report).includes(imprint),"the stored locator/observation survives: "+imprint);
  }
}
""")

    def test_row_link_requires_the_same_raw_packet_url_even_for_same_reference_in_different_route(self):
        self.invoke(r"""
const reference="90003333", chosen=packet(legacy(reference));
chosen.timeline=[
  item("Exact paired row",chosen.source_url),
  item("Other reference",legacy("90003334")),
  item("Different route",modern(reference)),
];
chosen.lot_budgets=[item("Uncited lot",null),item("Generic archive","https://philgeps.gov.ph/Indexes/Index")];
const f=fixture([chosen]);
assert.equal(anchors(f.screen.children[0]).length,1);
const report=f.print();
const expected=[
  ["Frozen source label",chosen.source_url],
  ["Source: Recorded section Exact paired row",chosen.source_url],
];
assert.deepEqual(anchors(report).map(a=>[a.text,a.href]),expected);
assert.deepEqual(anchors(f.screen).slice(1).map(a=>[a.text,a.href]),expected);
for(const row of [...chosen.timeline,...chosen.lot_budgets]){
  assert.ok(text(report).includes(row.excerpt));
  assert.ok(text(report).includes(row.source_section));
  if(row.source_url && row.source_url!==chosen.source_url){
    assert.ok(!text(report).includes(row.source_url),"do not print a different stored URL as the packet's citation");
  }
}
""")

    def test_unbound_legacy_documented_notice_cannot_be_presented_as_evidence(self):
        self.invoke(r"""
const reference="90003333", right=legacy(reference), wrong=legacy("90003334");
function documented(id,title,url){
  const example=packet(url,reference,title);
  example.id=id;
  example.evidence_outcome="documented_discrepancy";
  example.timeline=[
    ["bid_submission","Submission","2026-11-05T17:00:00+08:00"],
    ["portal_close","Portal close","2026-11-06T09:00:00+08:00"],
    ["bid_opening","Opening","2026-11-06T09:00:00+08:00"],
  ].map(([role,label,value])=>{
    const {amount_php,...observation}=item(label,url);
    return {...observation,role,value};
  });
  const {value,...lot}=item("Lot one",url);
  example.lot_budgets=[lot];
  return example;
}
for(const [packetUrl, rowUrl] of [[wrong,wrong],[right,wrong],[right,null]]){
  const safe=documented("bound-control","Bound control",right);
  const unsafe=documented("unbound-control","UNBOUND_TITLE",packetUrl);
  unsafe.summary="UNBOUND_CLAIM";
  unsafe.timeline[0].source_url=rowUrl;
  const f=fixture([safe,unsafe]);
  assert.match(text(f.screen),/Source discrepancy documented/);
  assert.doesNotMatch(text(f.id("evidenceQueue")),/UNBOUND_TITLE/);
  f.select(1);
  assert.equal(f.focus.at(-1),f.heading());
  for(const pane of [f.screen,f.print()]){
    assert.match(text(pane),/Evidence packet could not be verified/);
    assert.doesNotMatch(text(pane),/UNBOUND_TITLE|UNBOUND_CLAIM|Stored excerpt|Source discrepancy documented|Synthetic worksheet only/);
    assert.deepEqual(anchors(pane),[]);
  }
  f.select(0);
  assert.match(text(f.screen),/Source discrepancy documented/);
  assert.equal(anchors(f.screen.children[0])[0].href,right);
}
""")

    def test_refreshed_edition_uses_its_own_summary_prompt_and_three_distinct_roles(self):
        data = json.loads(CASES.read_text(encoding="utf-8"))
        packets = data if isinstance(data, list) else data["cases"]
        refreshed = next(packet for packet in packets if packet["id"] == "tagum-11424537")
        refreshed.update(
            summary="Synthetic edition: portal closing is 9:00 a.m. and opening is 10:00 a.m.; submission is the previous day.",
            reviewer_prompt="Synthetic next check: compare the superseding notice and its revised schedule.",
            source_version="Synthetic later edition: recorded opening moved to 10:00 a.m.",
        )
        opening = next(item for item in refreshed["timeline"] if item["role"] == "bid_opening")
        opening.update(
            value="2024-11-26T10:00:00+08:00",
            excerpt="November 26, 2024, 10:00 AM",
            evidence_note="This synthetic edition lists opening one hour after portal closing.",
        )
        with TemporaryDirectory(prefix="synthetic-curated-notice-") as directory:
            root = Path(directory)
            path = root / RELATIVE_EVIDENCE_PATH
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps([refreshed]), encoding="utf-8")
            self.assertEqual(load_evidence_cases(root), [refreshed])
            self.invoke(r"""
const [edition]=cases;
assert.equal(edition.id,"tagum-11424537");
assert.equal(edition.source_url,legacy(edition.official_reference));
assert.equal(edition.evidence_outcome,"documented_discrepancy");
const f=fixture([edition]);
const report=f.print();

// Pin the visible screen panels: the old nested printed detail already showed the current packet text.
const callout=f.screen.querySelector(".brief-callout");
const next=f.screen.querySelector(".brief-next");
assert.equal(callout.querySelector("p").text,edition.summary);
assert.equal(next.querySelector("p").text,edition.reviewer_prompt);
for(const view of [f.screen,report]){
  const rendered=text(view);
  assert.ok(rendered.includes(edition.summary));
  assert.ok(rendered.includes(edition.reviewer_prompt));
  assert.ok(rendered.includes(edition.source_version));
  assert.doesNotMatch(rendered,/The portal close matches bid opening, not the submission deadline\./);
  assert.doesNotMatch(rendered,/Check the signed invitation, bid bulletins, and lot-level award documents\./);
  assert.ok(anchors(view).length>0);
  assert.ok(anchors(view).every(a=>a.href===edition.source_url));
}

const expected={
  bid_submission:/\b25\b.*(?:\b5:00\s*PM|\b17:00).*\(PHT\)/i,
  bid_opening:/\b26\b.*\b10:00\b.*\(PHT\)/i,
  portal_close:/\b26\b.*\b0?9:00\b.*\(PHT\)/i,
};
for(const entry of edition.timeline){
  const screenEntry=descendants(f.screen).find(x=>x.tag==="dt" && x.text===entry.label);
  const printEntry=descendants(report).find(x=>x.tag==="li" && x.children[0]?.text===entry.label);
  assert.match(screenEntry.parent.children[1].text,expected[entry.role]);
  assert.match(printEntry.querySelector("span").text,expected[entry.role]);
}
""", cases_path=path)

    def test_same_minute_different_recorded_seconds_survive_screen_and_print(self):
        source = "https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=90003333"
        recorded = [
            ("bid_submission", "2026-07-01T01:00:05+00:00"),
            ("portal_close", "2026-07-01T09:00:50+08:00"),
            ("bid_opening", "2026-07-01T09:01:00+08:00"),
        ]
        case = dict(
            id="synthetic-clock-test", title="Synthetic timing fixture", summary="Two recorded clocks differ.",
            source_limit="Not an adjudication.", source_label="Synthetic notice fixture",
            reviewer_prompt="Check the cited edition.", official_reference="90003333",
            evidence_outcome="documented_discrepancy", source_type="official_notice", source_url=source,
            source_version="Synthetic edition", source_checked_on="2026-07-01", lot_budgets=[],
            timeline=[dict(role=role, label=role, value=value, source_url=source, source_section=role,
                           excerpt="Synthetic timestamp field", evidence_note="Source field only.")
                      for role, value in recorded],
        )
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / RELATIVE_EVIDENCE_PATH
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps([case]), encoding="utf-8")
            self.assertEqual(load_evidence_cases(root), [case])
            self.invoke(r"""
const [edition]=cases, f=fixture([edition]), report=f.print();
const clocks={bid_submission:/\b9:00:05\s*AM\s*\(PHT\)/i,
              portal_close:/\b9:00:50\s*AM\s*\(PHT\)/i,
              bid_opening:/\b9:01\s*AM\s*\(PHT\)/i};
for(const row of edition.timeline){
  const cell=descendants(f.screen).find(x=>x.tag==="dt" && x.text===row.label).parent.children[1];
  const item=descendants(report).find(x=>x.tag==="li" && x.children[0]?.text===row.label);
  assert.match(cell.text,clocks[row.role]);
  assert.match(item.querySelector("span").text,clocks[row.role]);
}
""", cases_path=path)

    def test_fictional_packet_remains_unassessable_and_has_no_source_links(self):
        self.invoke(r"""
const training=cases.find(x=>x.source_type==="synthetic_example");
const f=fixture([{...training,source_url:legacy("90003333")}]);
assert.equal(f.screen.querySelector(".brief-callout").querySelector("p").text,"Training case. No verified source or score.");
const report=f.print();
for(const view of [f.screen,report]){
  assert.deepEqual(anchors(view),[]);
  assert.match(text(view),/FICTIONAL TRAINING SCENARIO/);
  assert.match(text(view),/Unresolved/);
  assert.ok(!text(view).includes(legacy("90003333")));
}
assert.match(text(report),/No model score was computed/);
assert.doesNotMatch(text(report),/Synthetic worksheet only/);
""")
