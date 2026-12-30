"""Exercise the exact two-edition offline HTML CLI on disposable sealed fixtures."""
from html.parser import HTMLParser
import json
import os
import unittest

import test_dpwh_edition_amount_cli as fixture
from release_bundle import DASHBOARD_PATH, json_bytes


VIEW = fixture.ROOT / "tools" / "render_dpwh_edition_amounts.py"


class Document(HTMLParser):
    """Index static text by element ID (including decoded HTML characters)."""
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
            "param", "source", "track", "wbr"}

    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.stack = []
        self.text = {}
        self.feed(raw)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        name = attrs.get("id")
        if name:
            if name in self.text:
                raise AssertionError(f"Duplicate ID: {name}")
            self.text[name] = []
        if tag not in self.VOID:
            self.stack.append((tag, name))

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_data(self, data):
        for _, name in self.stack:
            if name:
                self.text[name].append(data)

    def value(self, name):
        return " ".join(self.text[name]).strip()


class DpwhEditionAmountViewTests(unittest.TestCase):
    def setUp(self):
        helper = fixture.DpwhEditionAmountCliTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        self.helper = helper
        self.seal = helper.seal
        # An active pointer and reviewer DB sentinel must not affect either exact input.
        (helper.root / "active.json").write_bytes(json_bytes({"release_id": "c" * 64}))
        (helper.scratch / "unused-reviews.sqlite3").write_bytes(b"PRIVATE_REVIEW_SENTINEL")

    def render(self, left, right):
        run = self.helper.invoke("--left", left, "--right", right, cli=VIEW)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        text = run.stdout.decode("ascii")
        self.assertTrue(text.lstrip().lower().startswith("<!doctype html>"))
        self.assertNotIn(fixture.HIDDEN, text)
        self.assertNotIn("PRIVATE_REVIEW_SENTINEL", text)
        return text, Document(text)

    def test_exact_changed_roles_amounts_and_signed_difference_survive_html(self):
        project = fixture.project
        big = 2 ** 53
        left, lid = self.seal("left", [project("SYN-X", 100.01, big),
                                       project("SYN-X-1", None, 99)])
        right, rid = self.seal("right", [project("SYN-X-1", None, 99),
                                         project("SYN-X", 100.00, big + 1)])
        args = ("--left", left, "--right", right)
        before = self.helper.invoke(*args).stdout
        _, doc = self.render(left, right)
        self.assertEqual(json.loads(doc.value("leadData")), [
            ["dpwh:SYN-X", "abc_php", "₱100.01", "₱100.00", "-₱0.01"],
            ["dpwh:SYN-X", "contract_cost_php", "₱9,007,199,254,740,992.00",
             "₱9,007,199,254,740,993.00", "+₱1.00"],
        ])
        for identity in (lid, rid):
            for value in identity.values():
                self.assertIn(value, doc.value("editionPair"))
        self.assertNotIn("SYN-X", doc.value("printDossier"))
        for phrase in ("chronology", "payment", "wrongdoing"):
            self.assertIn(phrase, doc.value("limitations").lower())
        self.assertEqual(self.helper.invoke(*args).stdout, before)
        self.assertEqual([lead["field"] for lead in json.loads(before)["leads"]],
                         ["abc_php", "contract_cost_php"])

    def test_printable_identifier_is_data_only_and_page_has_no_outward_resource(self):
        key = 'SYN-<sample> "ñ" & 3'
        left, _ = self.seal("left", [fixture.project(key, 100, 90)])
        right, _ = self.seal("right", [fixture.project(key, 100, 91)])
        html, doc = self.render(left, right)
        self.assertEqual(json.loads(doc.value("leadData"))[0][:2],
                         ["dpwh:" + key, "contract_cost_php"])
        self.assertNotIn("<sample>", doc.value("leadData"))
        self.assertNotIn("sample", [tag for tag, _ in doc.tags])
        for tag, attrs in doc.tags:
            for attr in ("src", "srcset", "action", "poster", "srcdoc"):
                self.assertNotIn(attr, attrs, (tag, attr))
            if tag == "object":
                self.assertNotIn("data", attrs)
            if "href" in attrs:
                self.assertTrue(attrs["href"].startswith("#"), attrs["href"])
        policies = [a.get("content", "") for tag, a in doc.tags if tag == "meta" and
                    a.get("http-equiv", "").lower() == "content-security-policy"]
        self.assertEqual(len(policies), 1)
        self.assertIn("default-src 'none'", policies[0])
        self.assertNotIn(str(self.helper.scratch), html)
        self.assertEqual(html, self.render(left, right)[0])

    def test_no_comparable_and_no_difference_do_not_have_the_same_coverage(self):
        good, _ = self.seal("good", [fixture.project("SYN", 100, 90)])
        gaps, _ = self.seal("gaps", [fixture.project("SYN", None, None)])
        partial, _ = self.seal("partial", [fixture.project("SYN", 100, None)])
        unknown_html, unknown = self.render(good, gaps)
        same_html, same = self.render(good, good)
        partial_html, partly = self.render(good, partial)
        self.assertIn("No comparable amount pairs", unknown_html)
        self.assertIn("No differences among comparable amounts", same_html)
        self.assertIn("Some matched amounts could not be assessed", partial_html)
        self.assertIn("not independent observations", same.value("editionPair"))
        for doc in (unknown, same, partly):
            self.assertEqual(json.loads(doc.value("leadData")), [])
            self.assertIn("unknown", doc.value("coverage").lower())
            self.assertNotIn("SYN", doc.value("printDossier"))
        # Each row's three counts are Same / Changed / Unknown. A zero-lead
        # result can mean no assessed pairs, assessed matches or partial coverage.
        for doc, abc, cost in ((unknown, "0 0 1", "0 0 1"),
                               (same, "1 0 0", "1 0 0"),
                               (partly, "1 0 0", "0 0 1")):
            coverage = " ".join(doc.value("coverage").split())
            self.assertIn("Approved budget (ABC) " + abc, coverage)
            self.assertIn("Recorded contract cost " + cost, coverage)

    def test_no_implicit_pair_and_no_partial_html_on_invalid_seal(self):
        good, _ = self.seal("good", [fixture.project("SYN", 100, 90)])
        bad, _ = self.seal("bad", [fixture.project("SYN", 100, 91)])
        with (bad / DASHBOARD_PATH).open("ab") as f:
            f.write(b"\n<!-- synthetic change after seal -->")
        for args in ((), ("--left", good), ("--left", good, "--right", bad),
                     ("--left", self.helper.root, "--right", good)):
            with self.subTest(args=args):
                result = self.helper.invoke(*args, cli=VIEW)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")
                self.assertTrue(result.stderr.strip())
                self.assertNotIn(os.fsencode(self.helper.scratch), result.stderr)


if __name__ == "__main__":
    unittest.main()
