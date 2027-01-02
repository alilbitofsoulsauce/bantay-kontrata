"""Register-first Case Workspace regressions with synthetic evidence.

Check the actual template structure, then reuse the shipped curated and staged
source-index JavaScript harnesses. Nothing opens a source URL, fits a model,
or reads a reviewer store. The native keyboard/layout check is a separate gate.
"""
import copy
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from . import test_curated_evidence_notice as curated
    from . import test_curated_evidence_semantics as semantics
    from . import test_source_audit_case_index as index
    from . import test_source_audit_case_return as source_return
else:
    import test_curated_evidence_notice as curated
    import test_curated_evidence_semantics as semantics
    import test_source_audit_case_index as index
    import test_source_audit_case_return as source_return


TEMPLATE = curated.TEMPLATE
AUDITS = (
    "sourceAuditIndex",
    "tenderClockAudit",
    "tenderClosingDateAudit",
    "tenderProcurementModeAudit",
    "tenderLineItemQuantityAudit",
    "tenderLineItemBudgetAudit",
    "tenderLineItemNoticeBudgetAudit",
    "awardPublicationChronologyAudit",
    "awardNtpChronologyAudit",
    "awardNtpContractEndChronologyAudit",
    "awardRepeatedFingerprintAudit",
    "awardLineItemBudgetAudit",
    "awardContractPeriodAudit",
    "awardStatusContext",
    "awardBidReferenceAudit",
    "awardNoticeBudgetAudit",
    "awardTenderChronologyAudit",
    "tenderNoticeOrderAudit",
    "awardeeNameConflictAudit",
    "sourceAmountConflictAudit",
    "sourceAmountSyntaxAudit",
)
OPT_IN = {
    "sourceAuditIndex", "tenderProcurementModeAudit",
    "tenderLineItemQuantityAudit", "tenderLineItemBudgetAudit",
    "tenderLineItemNoticeBudgetAudit", "awardPublicationChronologyAudit",
    "awardNtpChronologyAudit", "awardNtpContractEndChronologyAudit",
    "awardRepeatedFingerprintAudit", "awardLineItemBudgetAudit",
    "awardeeNameConflictAudit", "sourceAmountConflictAudit",
}


class Element:
    def __init__(self, tag, attrs):
        self.tag = tag
        self.attrs = dict(attrs)
        self.children = []
        self.parts = []

    def all(self):
        yield self
        for child in self.children:
            yield from child.all()

    def text(self):
        return " ".join(" ".join(self.parts).split())


class EvidenceMarkup(HTMLParser):
    """Parse only the actual Case Workspace subtree, not JS source fragments."""

    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = None
        self.stack = []
        self.feed(html)
        self.close()
        if self.root is None or self.stack:
            raise AssertionError("Case Workspace subtree missing or unclosed")

    def handle_starttag(self, tag, attrs):
        element = Element(tag, attrs)
        if not self.stack:
            if tag == "section" and element.attrs.get("id") == "evidence":
                if self.root is not None:
                    raise AssertionError("duplicate Case Workspace")
                self.root = element
                self.stack.append(element)
            return
        self.stack[-1].children.append(element)
        if tag not in self.VOID:
            self.stack.append(element)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.stack:
            if self.stack[-1].tag != tag:
                raise AssertionError("unexpected closing tag in Case Workspace: " + tag)
            self.stack.pop()

    def handle_data(self, data):
        if self.stack:
            self.stack[-1].parts.append(data)


def replace_once(harness, old, new):
    """Adapt only the test fixture's host nodes/events, not production code."""
    if harness.count(old) != 1:
        raise AssertionError("fixture adapter marker missing or ambiguous: " + old)
    return harness.replace(old, new, 1)


class CaseWorkspaceMarkupTests(unittest.TestCase):
    def setUp(self):
        self.workspace = EvidenceMarkup(TEMPLATE.read_text(encoding="utf-8")).root

    def element(self, ident):
        matches = [n for n in self.workspace.all() if n.attrs.get("id") == ident]
        self.assertEqual(len(matches), 1, ident)
        return matches[0]

    def test_case_register_precedes_all_source_comparisons(self):
        layout = self.element("preparedCaseLayout")
        heading = self.element("sourceComparisons")
        empty = self.element("preparedCaseEmpty")
        children = self.workspace.children
        self.assertEqual(layout.tag, "div")
        self.assertIn("evidence-layout", layout.attrs.get("class", "").split())
        self.assertIn(layout, children)
        self.assertIn(empty, children)
        self.assertIn(heading, children)
        self.assertLess(children.index(empty), children.index(layout))
        self.assertLess(children.index(layout), children.index(heading))
        self.assertNotIn("hidden", layout.attrs)
        self.assertEqual(empty.tag, "p")
        self.assertIn("hidden", empty.attrs)
        self.assertIn("No prepared case files in this snapshot", empty.text())
        self.assertIn("Source comparisons", empty.text())
        self.assertIn("Queue scores do not substitute for source-backed assessment", empty.text())
        self.assertIn(self.element("evidenceQueue"), list(layout.all()))
        self.assertIn(self.element("evidenceCase"), list(layout.all()))
        details = [n for n in children if n.tag == "details"]
        self.assertEqual(tuple(n.attrs.get("id") for n in details), AUDITS)
        self.assertTrue(all(children.index(n) > children.index(heading) for n in details))

    def test_native_jump_preserves_record_shortcuts_and_opt_in_source_panels(self):
        heading = self.element("sourceComparisons")
        self.assertEqual(heading.tag, "h3")
        self.assertEqual(heading.attrs.get("tabindex"), "-1")
        self.assertEqual(heading.text(), "Source comparisons")
        shortcuts = [n for n in self.workspace.all()
                     if "evidence-shortcuts" in n.attrs.get("class", "").split()]
        self.assertEqual(len(shortcuts), 1)
        links = [n for n in shortcuts[0].all() if n.tag == "a"]
        self.assertEqual(len(links), 1)
        jump = links[0]
        self.assertEqual(jump.attrs.get("href"), "#sourceComparisons")
        self.assertEqual(jump.text(), "Source comparisons")
        self.assertNotIn("target", jump.attrs)
        self.assertFalse(any(key.startswith("on") for key in jump.attrs), "native fragment only")
        for ident in ("shortcutTender", "shortcutAward"):
            self.assertIn(self.element(ident), list(shortcuts[0].all()))
            self.assertEqual(self.element(ident).tag, "button")
        for ident in AUDITS:
            audit = self.element(ident)
            self.assertNotIn("open", audit.attrs, ident)
            self.assertEqual("hidden" in audit.attrs, ident in OPT_IN, ident)
            for suffix in ("Status", "Picker", "Detail"):
                self.assertIn(self.element(ident + suffix), list(audit.all()))
        self.assertIn("This list is ordered by record type and reference, not risk.",
                      " ".join(n.text() for n in self.element("sourceAuditIndex").all()))


CURATED = replace_once(
    curated.FIXTURE,
    "    id,screen,heading,focus,prints,\n",
    "    id,screen,heading,focus,prints,\n"
    "    before(){events.get('beforeprint')();return id('printDossier');},\n"
    "    after(){events.get('afterprint')();},\n",
)


# The small curated fixture creates elements on demand. Mirror the actual HTML
# default for the empty hint so the nonempty branch tests existing markup as
# well as the initializer, without requiring a needless JavaScript assignment.
CURATED = replace_once(
    CURATED,
    '  vm.runInNewContext(code+"\\ninitializeEvidenceWorkspace();",{',
    '  const emptyTag=source.match(/<p\\b[^>]*\\bid="preparedCaseEmpty"[^>]*>/);\n'
    '  if(emptyTag) id("preparedCaseEmpty").hidden=/\\shidden(?:\\s|=|>)/.test(emptyTag[0]);\n'
    '  vm.runInNewContext(code+"\\ninitializeEvidenceWorkspace();",{',
)


@unittest.skipUnless(curated.NODE, "Node is required for register-first curated evidence regressions.")
class CaseWorkspaceCuratedTests(unittest.TestCase):
    def invoke(self, packets, checks):
        with TemporaryDirectory() as directory:
            fixture = Path(directory) / "synthetic-packets.json"
            fixture.write_text(json.dumps(packets, ensure_ascii=True), encoding="utf-8")
            result = subprocess.run([curated.NODE, "-e", CURATED + checks,
                                     str(TEMPLATE), str(fixture)],
                                    capture_output=True, encoding="utf-8", timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_empty_register_hides_both_columns_and_uncaptured_print_is_neutral(self):
        self.invoke([], r"""
const f=fixture([]);
assert.equal(f.id("preparedCaseLayout").hidden,true,"hide both prepared-case columns when empty");
assert.equal(f.id("preparedCaseEmpty").hidden,false);
assert.equal(f.id("evidenceQueue").children.filter(x=>x.tag==="button").length,0);
assert.equal(f.focus.length,0);
assert.equal(f.prints.length,0);
assert.match(text(f.before()),/To export a specific result/);
assert.deepEqual(anchors(f.id("printDossier")),[]);
f.after();
""")

    def test_valid_unverified_and_fictional_prepared_cases_keep_exact_screen_and_print(self):
        good = semantics.official("901")
        withheld = copy.deepcopy(semantics.official("902"))
        withheld["title"] = "WITHHELD_TITLE"
        withheld["summary"] = "WITHHELD_SUMMARY"
        withheld["source_url"] = semantics.official("905")["source_url"]
        fictional = copy.deepcopy(semantics.official("903"))
        fictional.update(title="Synthetic training only", source_type="synthetic_example",
                         evidence_outcome="not_assessable")
        self.invoke([good, withheld, fictional], r"""
const [good,withheld,fictional]=cases, f=fixture(cases);
assert.equal(f.id("preparedCaseLayout").hidden,false);
assert.equal(f.id("preparedCaseEmpty").hidden,true,"no empty hint above a prepared register");
const rows=f.id("evidenceQueue").children;
assert.equal(rows.length,3);
assert.deepEqual(rows.map(x=>x.attrs.get("aria-pressed")),["true","false","false"]);
assert.equal(f.heading().text,good.title);
assert.match(text(f.screen),/Source discrepancy documented/);
assert.equal(anchors(f.screen.children[0])[0].href,good.source_url);
assert.match(text(f.before()),/To export a specific result/,"ambient initial print is neutral");
f.after();
assert.equal(anchors(f.print())[0].href,good.source_url);
assert.doesNotMatch(text(f.id("printDossier")),/WITHHELD_|Synthetic training only/);
f.after();

f.select(1);
assert.equal(f.focus.at(-1),f.heading());
assert.deepEqual(rows.map(x=>x.attrs.get("aria-pressed")),["false","true","false"]);
for (const pane of [f.screen,f.print()]){
  assert.match(text(pane),/Evidence packet could not be verified/);
  assert.doesNotMatch(text(pane),/WITHHELD_|Source discrepancy documented/);
  assert.deepEqual(anchors(pane),[]);
}
f.after();

f.select(2);
assert.equal(f.focus.at(-1),f.heading());
assert.deepEqual(rows.map(x=>x.attrs.get("aria-pressed")),["false","false","true"]);
for (const pane of [f.screen,f.print()]){
  assert.match(text(pane),/FICTIONAL TRAINING SCENARIO/);
  assert.deepEqual(anchors(pane),[]);
  assert.ok(!text(pane).includes(fictional.source_url));
}
f.after();

f.select(0);
assert.equal(f.focus.at(-1),f.heading());
assert.equal(f.prints.length,3);
assert.match(text(f.screen),/Source discrepancy documented/);
assert.equal(anchors(f.print())[0].href,good.source_url);
f.after();
""")


# The existing connected source-return fixture runs actual validated staged source
# reports and makes any model/reviewer storage access fail. Add our empty register
# to this host and exercise the actual initializer before rendering its panels.
SOURCE_HOST = replace_once(
    source_return.HARNESS,
    '  id("evidence").append(id("evidenceQueue"),id("evidenceCase"));document.body.append(id("printDossier"));',
    '  id("preparedCaseLayout").append(id("evidenceQueue"),id("evidenceCase"));\n'
    '  id("evidence").append(id("preparedCaseEmpty"),id("preparedCaseLayout"),id("sourceComparisons"));\n'
    '  document.body.append(id("printDossier"));',
)
SOURCE_HOST = replace_once(
    SOURCE_HOST,
    'run(code);for(const k of panels)render(k);',
    'run(code);run("initializeEvidenceWorkspace()");for(const k of panels)render(k);',
)


@unittest.skipUnless(index.NODE, "Node is required for the staged source-only route regression.")
class CaseWorkspaceSourceOnlyTests(unittest.TestCase):
    assert_nonempty = staticmethod(index.SourceAuditCaseIndexTests.assert_nonempty)

    @classmethod
    def setUpClass(cls):
        index.SourceAuditCaseIndexTests.setUpClass.__func__(cls)

    def test_empty_prepared_register_leaves_exact_source_only_index_and_selected_print_available(self):
        checks = r"""
const w=world();
assert.equal(w.id("preparedCaseLayout").hidden,true);
assert.equal(w.id("preparedCaseEmpty").hidden,false);
assert.equal(w.id(idx).hidden,false,"the source-only index is independent of prepared packets");
assert.match(w.before(),/To export a specific result/);
w.after();
w.pick(A);
const [start,back]=w.route("Reversed contract period",period,A);
assert.equal(w.id(period+"Select").value,A);
assert.equal(w.document.activeElement,w.id(period+"Select"));
assert.match(w.before(),/To export a specific result/,"source selection alone does not print it");
w.after();
const print=all(w.id(period+"Detail")).find(n=>n.tag==="button" && text(n)==="Print / Save source comparison");
assert(print?.isConnected,"explicit comparison print control remains attached");
print.click();
assert.equal(w.prints(),1);
const selected=w.before();
assert.match(selected,/source comparison/);
assert.ok(selected.includes(A),"exact typed Award selection");
assert.ok(!selected.includes(T),"same-number Tender is not substituted");
w.after();
back.click();
assert.strictEqual(w.document.activeElement,start);
assert.match(w.before(),/To export a specific result/);
w.after();

w.pick(T);
const [noticeStart,noticeBack]=w.route("Closing before publication",notice,T);
assert.equal(w.id(notice+"Select").value,T);
assert.notStrictEqual(noticeStart,start);
noticeBack.click();
assert.strictEqual(w.document.activeElement,noticeStart);
assert.equal(w.prints(),1,"navigation did not invoke print");
assert.match(w.before(),/To export a specific result/);
w.after();
"""
        program = "const fixture=" + json.dumps(self.reports, ensure_ascii=True) + ";\n" + SOURCE_HOST + checks
        result = subprocess.run([index.NODE, "-", str(TEMPLATE)], cwd=index.ROOT, input=program,
                                capture_output=True, encoding="utf-8", timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
