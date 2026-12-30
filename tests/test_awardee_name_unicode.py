"""The shipped awardee-text key must follow the producer, not the browser's ICU."""
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import unicodedata as u
import unittest

from awardee_name_conflict_audit import _name_key
from tools.generate_awardee_name_js import BEGIN, END, render

ROOT = Path(__file__).resolve().parents[1]


class AwardeeNameUnicodeTests(unittest.TestCase):
    def shipped(self):
        s = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")
        self.assertEqual(s.count(BEGIN), 1)
        self.assertEqual(s.count(END), 1)
        return s[s.index(BEGIN):s.index(END) + len(END)]

    @unittest.skipUnless(sys.version_info[:2] == (3, 12), "generator requires the project's pinned runtime")
    def test_generated_section_is_current(self):
        self.assertEqual(self.shipped(), render())

    @unittest.skipUnless(shutil.which("node") and u.unidata_version == "15.0.0",
                         "Node and the producer's pinned Unicode database required")
    def test_shipped_nfc_casefold_whitespace_placeholders_and_scalar_sort(self):
        rng = random.Random(180106)
        samples = [
            "A\u0897\u0323 Trading", "A\u0323\u0897 Trading", "\uff41", "\U00010428",
            "Straße", "STRASSE", "Ñ", "n\u0303", "\ufb03", "Σςσ", "İ", "한", "한",
            "\u0301\u0315\u0300a", "N.A. Supply", "N / A.", "T.B.D.", "N A",
            "unknown", "none", "⚙", "\u200d Trading", "A\ufeffB", "\ud800", "\udfff",
            "A\u0085B", "A\x1cB", "a,\u2009. B", "A\u2028 B", "A.B & Co., Inc.",
        ]
        interesting = []
        for n in range(0x110000):
            ch = chr(n)
            if u.decomposition(ch) or u.combining(ch) or ch.casefold() != ch or ch.isspace():
                interesting.append(ch)
        samples.extend("A" + ch + "Z" for ch in interesting)
        # Random sequences cover leading non-starters, blocking, equal-class order,
        # exclusions and casefold expansions. Python's normalizer is independent.
        marks = [ch for ch in interesting if u.combining(ch)]
        for _ in range(450):
            samples.append("".join(rng.choice(interesting) + rng.choice(marks) for _ in range(6)))
        values = [_name_key(s) for s in samples]
        results = [val if isinstance(val, str) else None for val in values]
        js = (self.shipped() + "\nconst cases=" + json.dumps(samples, ensure_ascii=True)
              + ";\nprocess.stdout.write(JSON.stringify([cases.map(awardeeNameKey),"
                "cases.slice(0,26).sort(awardeeNameScalarCompare)]));")
        done = subprocess.run([shutil.which("node"), "-"], input=js, encoding="utf-8",
                              capture_output=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        actual, ordered = json.loads(done.stdout)
        self.assertEqual(len(actual), len(results))
        for s, want, got in zip(samples, results, actual):
            self.assertEqual(got, want, ascii(s))
        self.assertEqual(ordered, sorted(samples[:26]))
        self.assertNotEqual(results[0], results[1])
