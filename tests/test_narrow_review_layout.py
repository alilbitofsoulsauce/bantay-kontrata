"""Regression for reflow of an intact, 64-character snapshot ID in tender ranking briefs."""
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "dashboard_template.html"
DIGEST = "d3d24601774e5d83b9e1d774f8efe85cf31a323c65d0df4bb2adf463ca150795"


def report_source(template):
    return template.split("function tenderLensReport(", 1)[1].split("\nfunction tenderFilter(", 1)[0]


def chromium():
    for name in ("chromium", "chromium-browser", "google-chrome", "chrome"):
        exe = shutil.which(name)
        if exe:
            return exe
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if root := os.getenv(env):
            exe = Path(root) / "Google/Chrome/Application/chrome.exe"
            if exe.is_file():
                return str(exe)
    return None


class NarrowReviewLayoutTests(unittest.TestCase):
    def test_report_identifiers_have_scoped_screen_reflow(self):
        source = TEMPLATE.read_text(encoding="utf-8")
        # Verify the rule applies to the node that actually carries both source IDs,
        # not a neighboring heading, the whole inspector, or the print stylesheet.
        call = re.search(r'node\("p",\s*"Bid ".*?" · Policy ".*?,\s*"([^"]+)"\)\)',
                         report_source(source), re.S)
        self.assertIsNotNone(call)
        css = source.split("<style>", 1)[1].split("</style>", 1)[0]
        classes = set(call[1].split()) - {"small"}
        self.assertTrue(any(re.search(
            r"@media screen\s*\{(?:(?!@media).)*?\." + re.escape(name) +
            r"\s*\{[^{}]*\boverflow-wrap\s*:\s*anywhere\b", css, re.S)
            for name in classes), "The ranking report ID needs a scoped wrapping rule")

    @unittest.skipUnless(chromium(), "Native Chromium needed to measure text fragments")
    def test_source_identifier_reflows_without_clipping_or_changing_it(self):
        source = TEMPLATE.read_text(encoding="utf-8")
        css = source.split("<style>", 1)[1].split("</style>", 1)[0]
        # Use the actual report function and stylesheet in the inspector geometry;
        # fake only the data lookups. No real case data, server or network needed.
        fixture = ('''<!doctype html><meta charset=utf-8><style>''' + css + '''</style>
          <main class="wrap"><div class="review-layout" id="tenderLayout" data-pane="case">
          <section class="card review-queue"></section>
          <section class="card review-inspector" id="tenderInspector"></section></div></main>
          <script>
          const data={snapshot_id:"''' + DIGEST + '''"};
          const tenderLensNames={mixed:"Budget and timing",timing:"Timing"};
          const tenderLensBundle=()=>({version:"tender-model-policy-v1"});
          const tenderCutoffTie=()=>null;
          // Two branches: timing has a ranked row, mixed is unavailable in this edition.
          const tenderLensRow=(d,lens)=>lens==="timing"
            ? {entry:{rank:1,queued:true,active:true,score:0.7}, detail:{timing_percentile:80}}
            : null;
          const number=new Intl.NumberFormat("en-PH"), money=new Intl.NumberFormat("en-PH");
          const tenderPeerScopeLabel=s=>s||"Unavailable";
          const factBlock=facts=>node("div",facts.map(x=>x.join(": ")).join(" "));
          function node(tag,text,cls){const e=document.createElement(tag);
            e.textContent=text;e.className=cls||"";return e}
          function tenderLensReport(''' + report_source(source) + '''
          function measure(lens) {
            const container=document.getElementById("tenderInspector");
            container.replaceChildren();
            tenderLensReport(container,{bid_reference:"991701"},lens);
            const p=container.querySelector("p"), text=p.firstChild;
            const start=text.data.indexOf(data.snapshot_id);
            const range=new Range();range.setStart(text,start);range.setEnd(text,start+64);
            const rects=Array.from(range.getClientRects());
            const box=p.getBoundingClientRect();
            return {width:innerWidth,page:document.documentElement.scrollWidth,
              fragments:rects.length, fits:rects.every(r=>r.left>=box.left-1 && r.right<=box.right+1),
              text:p.textContent};
          }
          </script>''')
        # An iframe gives exact viewport widths even on platforms where the top-level
        # headless window enforces a larger minimum width. Dimensions are synchronous.
        driver = '''<!doctype html><meta charset=utf-8><output id="measured"></output>
        <script>const results=[];
        for(const w of [320,390,600,1100]) {
          const f=document.createElement('iframe');f.style.cssText='height:800px;border:0;width:'+w+'px';
          document.body.append(f);
          const d=f.contentDocument;d.open();d.write(FIXTURE);d.close();
          for(const lens of ['timing','mixed']) results.push(f.contentWindow.measure(lens));
          f.remove();
        }
        document.getElementById('measured').textContent=JSON.stringify(results);</script>'''.replace(
            "FIXTURE", json.dumps(fixture).replace("<", r"\u003c"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.html"
            path.write_text(driver, encoding="utf-8")
            result = subprocess.run([
                chromium(), "--headless=new", "--disable-gpu", "--disable-extensions",
                "--disable-background-networking", "--disable-component-update", "--disable-sync",
                "--no-first-run", "--no-default-browser-check", "--host-resolver-rules=MAP * ~NOTFOUND",
                "--user-data-dir=" + str(Path(tmp) / "profile"), "--dump-dom", path.as_uri(),
            ], capture_output=True, encoding="utf-8", errors="replace", timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr[-1000:])
        output = re.search(r'<output id="measured">(\[.*?\])</output>', result.stdout)
        self.assertIsNotNone(output, "Headless browser did not complete the layout probe")
        rows = json.loads(html.unescape(output[1]))
        self.assertEqual([r["width"] for r in rows], [320, 320, 390, 390, 600, 600, 1100, 1100])
        for row in rows:
            with self.subTest(width=row["width"]):
                self.assertEqual(row["text"], f"Bid 991701 · Snapshot {DIGEST} · Policy tender-model-policy-v1")
                self.assertLessEqual(row["page"], row["width"])
                self.assertTrue(row["fits"], "Actual source characters extend beyond their paragraph")
                if row["width"] <= 390:
                    self.assertGreater(row["fragments"], 1)


if __name__ == "__main__":
    unittest.main()
