"""Producer and shipped-view regressions for documented deadline claims (synthetic only)."""
import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from evidence_cases import _validate_cases

if __package__:
    from .test_curated_evidence_notice import FIXTURE, NODE, TEMPLATE
else:
    from test_curated_evidence_notice import FIXTURE, NODE, TEMPLATE


def official(reference="901"):
    url = "https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/" + reference
    fields = dict(source_url=url, source_section="Schedule box",
                  excerpt="Synthetic source text", evidence_note="Recorded value only")
    times = [
        ("bid_submission", "2028-02-29T23:59:59-01:00"),
        ("portal_close", "2028-03-01T08:00:00+07:00"),
        ("bid_opening", "2028-03-01T09:00:00+07:00"),
    ]
    return dict(
        id="example-" + reference, title="Official example " + reference,
        summary="Compare the stated submission and portal clocks.",
        source_limit="Not an adjudication.", source_label="Fictional source locator",
        reviewer_prompt="Compare both cited fields.", official_reference=reference,
        evidence_outcome="documented_discrepancy", source_type="official_notice",
        source_url=url, source_version="Synthetic edition", source_checked_on="2028-03-01",
        timeline=[dict(fields, role=role, label=role, value=stamp) for role, stamp in times],
        lot_budgets=[dict(fields, label="Lot one", amount_php=1)],
    )


def corrupt(path, value):
    packet = official("902")
    packet["title"] = "WITHHELD_TITLE"
    packet["summary"] = "WITHHELD_SUMMARY"
    packet["lot_budgets"][0]["excerpt"] = "WITHHELD_EXCERPT"
    target = packet
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return packet


NEUTRAL = r"""
const [good,...bad] = cases;
const problems=[];
for(const [n,casePacket] of bad.entries()) {
  const f=fixture([good,casePacket]);
  try {
    assert.equal(f.heading().text,good.title);
    assert.ok(text(f.print()).includes(good.title)); // Stale printed claims must be replaced, not appended to.
    assert.doesNotMatch(text(f.id("evidenceQueue")),/WITHHELD_/);
    f.select(1);
    assert.equal(f.focus.at(-1),f.heading());
    for(const pane of [f.screen,f.print()]){
      assert.match(text(pane),/Evidence packet could not be verified/);
      assert.doesNotMatch(text(pane),/WITHHELD_|Source discrepancy documented|Synthetic worksheet only|Add a review note/);
      assert.ok(!text(pane).includes(good.title));
      assert.deepEqual(anchors(pane),[]);
    }
    assert.equal(descendants(f.id("printDossier")).filter(x=>x.tag==="h1").length,1);
    f.select(0);
    assert.match(text(f.screen),/Source discrepancy documented/);
    assert.equal(anchors(f.print())[0].href,good.source_url);
  } catch (e) { problems.push("variant "+(n+1)+": "+e.message); }
}
assert.deepEqual(problems,[]);
"""


@unittest.skipUnless(NODE, "Node is required to check the shipped evidence workspace.")
class CuratedEvidenceSemanticsTests(unittest.TestCase):
    def render(self, packets, checks):
        with tempfile.TemporaryDirectory(prefix="packet-semantics-") as directory:
            path = Path(directory) / "packets.json"
            path.write_text(json.dumps(packets), encoding="utf-8")
            result = subprocess.run(
                [NODE, "-e", FIXTURE + checks, str(TEMPLATE), str(path)],
                capture_output=True, encoding="utf-8", timeout=30,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def check_rejections(self, variants):
        good = official()
        self.assertEqual(_validate_cases([good]), [good])
        rejected = [corrupt(path, value) for path, value in variants]
        for packet in rejected:
            with self.assertRaises(ValueError):
                _validate_cases([good, packet])
        self.render([good, *rejected], NEUTRAL)

    def test_required_observations_and_distinct_absolute_instants(self):
        timeline = official("902")["timeline"]
        self.check_rejections([
            (["timeline"], []), (["timeline"], timeline[:2]),
            (["timeline", 2, "role"], "portal_close"),
            (["timeline", 1, "value"], "2028-03-01T08:59:59+08:00"),
            (["timeline", 0, "value"], "2027-02-29T09:00:00+08:00"),
            (["timeline", 0, "value"], "2028-02-29T24:00:00+08:00"),
            (["timeline", 0, "value"], "2028-02-29T23:00:00Z"),
            (["timeline", 0, "value"], "2028-02-29T23:00:00.100+08:00"),
        ])

    def test_documented_status_requires_official_edition_and_exact_source(self):
        self.check_rejections([
            (["source_type"], "synthetic_example"), (["source_type"], "unverified"),
            (["source_checked_on"], "2027-02-29"), (["source_version"], " "),
            (["official_reference"], "901"), (["timeline", 0, "source_url"], official()["source_url"]),
            (["lot_budgets", 0, "source_url"], official()["source_url"]),
            (["timeline", 0, "source_section"], ""), (["timeline", 2, "excerpt"], None),
        ])

    def test_invalid_lots_and_noncanonical_documented_payloads(self):
        lots = official("902")["lot_budgets"]
        self.check_rejections([
            (["lot_budgets"], lots + copy.deepcopy(lots)),
            (["lot_budgets", 0, "amount_php"], True),
            (["lot_budgets", 0, "amount_php"], -3),
            (["lot_budgets", 0, "amount_php"], 1.5),
            (["lot_budgets", 0, "unexpected"], "extra"),
            (["id"], "INVALID"), (["reviewer_prompt"], "   "),
        ])

    def test_valid_distinct_second_and_unresolved_training_boundaries(self):
        good = official()
        unresolved = official("903")
        unresolved.update(evidence_outcome="not_assessable", timeline=[])
        training = dict(unresolved, id="training", title="Training example", source_type="synthetic_example",
                        source_url=None, source_checked_on=None, source_version=None, official_reference=None,
                        lot_budgets=[])
        packets = [good, unresolved, training]
        self.assertEqual(_validate_cases(packets), packets)
        self.render(packets, r"""
const f=fixture(cases);
for(const [index,packet] of cases.entries()){
  if(index) f.select(index);
  assert.equal(f.heading().text,packet.title);
  for(const pane of [f.screen,f.print()]){
    if(index===0){
      assert.match(text(pane),/Source discrepancy documented/);
      assert.ok(anchors(pane).length>0);
      assert.ok(anchors(pane).every(a=>a.href===packet.source_url));
    } else {
      assert.match(text(pane),/Unresolved/);
      assert.doesNotMatch(text(pane),/Source discrepancy documented/);
      if(index===2){
        assert.match(text(pane),/FICTIONAL TRAINING SCENARIO/);
        assert.deepEqual(anchors(pane),[]);
      }
    }
  }
}
""")

    def test_duplicate_id_never_selects_another_packets_claim(self):
        first = dict(official(), id="901")
        for duplicate, outcome in (
            ("901", "documented_discrepancy"), ("901", "not_assessable"),
            (901, "not_assessable"), (["901"], "not_assessable"),
        ):
            second = dict(official("902"), id=duplicate, evidence_outcome=outcome)
            with self.subTest(duplicate=duplicate, outcome=outcome):
                with self.assertRaises(ValueError):
                    _validate_cases([first, second])
                self.render([first, second, official("903")], r"""
const f=fixture(cases);
for(const [index,packet] of cases.entries()){
  if(index) f.select(index);
  for(const pane of [f.screen,f.print()]){
    if(index<2){
      assert.match(text(pane),/Evidence packet could not be verified/);
      assert.doesNotMatch(text(pane),/Official example|Source discrepancy documented|Synthetic worksheet only/);
      assert.deepEqual(anchors(pane),[]);
    } else assert.ok(text(pane).includes(packet.title));
  }
}
""")
