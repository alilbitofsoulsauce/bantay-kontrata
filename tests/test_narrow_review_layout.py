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
    # Ubuntu runners can have both a packaged Chrome with a sandbox profile
    # and an unpacked Chromium snapshot without one. Honor the runner's choice.
    if "CHROME_BIN" in os.environ:
        exe = Path(os.environ["CHROME_BIN"])
        try:
            valid = exe.is_absolute() and exe.is_file() and os.access(exe, os.X_OK)
        except OSError:  # E.g. overly long or inaccessible path; do not log it.
            valid = False
        if not valid:
            raise RuntimeError("CHROME_BIN must name an absolute executable file")
        if os.name == "nt" and exe.suffix.lower() != ".exe":
            raise RuntimeError("CHROME_BIN must name a native .exe file on Windows")
        return str(exe)
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        # Ask specifically for a native binary on Windows. A same-name batch
        # wrapper earlier in PATH must not mask a later genuine executable.
        exe = shutil.which(name + ".exe" if os.name == "nt" else name)
        if exe and (os.name != "nt" or Path(exe).suffix.lower() == ".exe"):
            return exe
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if root := os.getenv(env):
            exe = Path(root) / "Google/Chrome/Application/chrome.exe"
            if exe.is_file():
                return str(exe)
    return None


def browser_failure_context(executable, stderr):
    # CI logs may be public. Only return known browser names and fixed clues
    # from either end of stderr, never paths, command lines or arbitrary logs.
    name = Path(executable).name.lower()
    if name not in {"google-chrome", "google-chrome-stable", "chromium",
                    "chromium-browser", "chrome", "chrome.exe"}:
        name = "configured browser"
    clues = ("No usable sandbox", "ZygoteHostImpl::Init", "zygote_host_impl_linux.cc",
             "Failed to move to new namespace", "Operation not permitted", "Permission denied",
             "AppArmor", "SIGABRT", "No space left on device", "DevToolsActivePort")

    def summary(sample):
        if isinstance(sample, bytes):  # TimeoutExpired.stderr is bytes even in text mode.
            sample = sample.decode("utf-8", errors="replace")
        sample = sample.casefold()
        return ", ".join(clue for clue in clues if clue.casefold() in sample) or "no recognized clue"

    stderr = stderr or ""
    first = summary(stderr[:1024])
    if len(stderr) <= 1024:
        return f"browser={name}; stderr start: {first}"
    return f"browser={name}; stderr start: {first}; stderr end: {summary(stderr[-1024:])}"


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

    def test_source_identifier_reflows_without_clipping_or_changing_it(self):
        executable = chromium()
        if executable is None:
            if os.environ.get("GITHUB_ACTIONS") == "true":
                self.fail("Native Chrome or Chromium is required for the GitHub Actions layout probe")
            self.skipTest("Native Chromium needed to measure text fragments")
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
            command = [
                executable, "--headless=new", "--disable-gpu", "--disable-extensions",
                "--disable-background-networking", "--disable-component-update", "--disable-sync",
                "--no-first-run", "--no-default-browser-check", "--host-resolver-rules=MAP * ~NOTFOUND",
                "--user-data-dir=" + str(Path(tmp) / "profile"), "--dump-dom", path.as_uri(),
            ]
            try:
                result = subprocess.run(command, capture_output=True, encoding="utf-8",
                                        errors="replace", timeout=45)
            except subprocess.TimeoutExpired as exc:
                raise AssertionError("Layout probe timed out: " +
                                     browser_failure_context(executable, exc.stderr)) from None
            except OSError as exc:
                raise AssertionError(f"Layout probe could not start (errno={exc.errno}): " +
                                     browser_failure_context(executable, None)) from None
        self.assertEqual(result.returncode, 0, browser_failure_context(executable, result.stderr))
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
