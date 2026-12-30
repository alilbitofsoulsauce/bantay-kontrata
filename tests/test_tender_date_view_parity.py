"""A source comparison is printable only if its cited cells support distinct closing days."""
import copy
import json
import subprocess
import unittest

import pandas as pd

from refresh_official import date_from_source
from source_observations import disagreement_records
from tools.audit_tender_closing_dates import _bound_report
import test_source_audit_case_index as index_view
import test_tender_clock_view_parity as clock

BID = "9007199254740995"
CASE = "philgeps:tender:" + BID


def produced(*files, alias=False):
    """Independent cells -> real disagreement sidecar -> real private publication report."""
    editions, events, cells = [], [], []
    for i, rows in enumerate(files):
        digest = "abcdef"[i] * 64
        for release in (["2026Q2", "2026Q3"] if alias and not i else ["2026Q2"]):
            stamp = None if not i else "2026-11-03T01:02:03.456789-05:30"
            editions.append({"release": release, "source_sha256": digest, "observed_at": stamp,
                             "value_origin": "decoded_source_cells",
                             "count": {"tagum_line_item_rows": len(rows), "national_records": len(rows)}})
            for number, (bid, raw) in enumerate(rows, 1):
                anchor = {"source_release": release, "source_sha256": digest,
                          "source_record_number": str(number)}
                cells.append({**anchor, "closing_date": raw, "bid_reference": bid})
                events.append({**anchor, "observed_at": stamp, "value_origin": "decoded_source_cells",
                               "case_ids": {"tender": "philgeps:tender:" + bid},
                               "values": {"closing_date": raw, "bid_reference": bid}})
    raw = pd.DataFrame(cells)
    ready = raw.assign(closing_date=raw.closing_date.map(date_from_source))
    sidecar = {"schema_version": 1,
               "disagreements": disagreement_records(raw, ready, ["closing_date"], "bid_reference")}
    return _bound_report(events, editions, sidecar, None)


def pair(left, right, *, alias=False):
    return produced([(BID, left)], [(BID, right)], alias=alias)


CHECK = r"""
const dateKey=keys[1], exactCase=cases.caseId, sibCase=cases.sibCase;
function view(report){return world({[dateKey]:report,[keys[0]]:cases.clock});}
function texts(root){return typeof root==="string"?[root]:[root.textContent,...root.children.flatMap(texts)];}
function withheld(report){
 const w=view(report);
 assert(w.id(d+"Picker").hidden,"malformed date report exposed a selector");
 assert.equal(w.id(d+"Select").children.length,0);
 assert.equal(w.id(d+"Detail").querySelector("button"),null);
 assert.deepEqual(w.options(),[sibCase],"independent clock report should remain routable");
 assert.deepEqual(openRoutes(w,sibCase),[[c,sibCase+"|2024-02-29"]]);
 return w;
}
function printed(w,lead){
 assert.deepEqual(openRoutes(w,lead.case_id),[[d,lead.case_id]]);
 const pane=w.id(d+"Detail"), btn=pane.querySelector("button");btn.fire("click");
 w.events.beforeprint();const ds=texts(pane),ps=texts(w.id("printDossier"));
 for(const group of lead.dates){for(const row of group.observations){
    for(const v of [row.raw_value,row.source_sha256])for(const values of [ds,ps]){
      assert(values.some(s=>s.includes(v)),JSON.stringify(v)+" missing from exact comparison");
    }
 }}
 assert(getText(w.id("printDossier")).includes(lead.case_id));
 assert(!getText(w.id("printDossier")).includes(sibCase));w.events.afterprint();
}
"""


@unittest.skipUnless(index_view.NODE, "Node.js required for shipped dashboard Javascript")
class ClosingDateSourceParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = pair("19/10/2026", "20/10/2026")
        cls.alias = pair("19/10/2026", "20/10/2026", alias=True)
        cls.clock = clock.produced(("29/2/2024 09:00",), ("29/2/2024 15:00",))

    def node(self, assertions, **fixtures):
        fixtures.update(caseId=CASE, clock=self.clock, sibCase=clock.CASE)
        js = "const cases=" + json.dumps(fixtures, ensure_ascii=True) + ";\n" + index_view.HARNESS + CHECK + assertions
        run = subprocess.run([index_view.NODE, "-", str(index_view.ROOT / "dashboard_template.html")],
                             input=js, encoding="utf-8", capture_output=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_real_producer_preserves_literal_rows_aliases_unicode_and_gregorian_days(self):
        options = [("1/2/0001", "2/02/0001"),
                   ("29/2/2000  arbitrary <source> text", "1/3/2000 13:05:22"),
                   ("\x1c9/2/٢٠٢٤\x85suffix  ", "10/2/２０２４\tAFTER"),
                   ("31/12/9998", "1/1/9999")]
        reports = [pair(a, b, alias=True) for a, b in options]
        # Same file may have different dates for *different* bids/rows. Do not apply
        # the one-stable-date-per-digest requirement to an archive as a whole.
        reports += [produced([(BID, "19/10/2026"), ("72", "3/4/2026")],
                             [(BID, "20/10/2026"), ("72", "7/4/2026")], alias=True)]
        self.assertEqual([len(r["leads"]) for r in reports], [1, 1, 1, 1, 2])
        for report in reports:
            for lead in report["leads"]:
                self.assertEqual(sum(len(g["observations"]) for g in lead["dates"]), 3)
        self.node("for(const r of cases.reports){const w=view(r);for(const lead of r.leads)printed(w,lead);}",
                  reports=reports)

    def test_raw_cell_must_actually_parse_to_group_date(self):
        self.assertEqual(pair("19/10/2026", "19/10/2026 20:00")["leads"], [])
        self.node(r"""
for(const v of ["19/10/2026", "19/10/2026 23:00", "2026-10-20", "20-10-2026", "20/10/2026Z",
  "20/10/2026\uFEFFsuffix", "\uFEFF20/10/2026", "20/10/0000", "29/2/1900", "31/4/2026", "", null]){
 const x=structuredClone(cases.base);x.leads[0].dates[1].observations[0].raw_value=v;withheld(x);
}
for(const [day,raw] of [["0000-01-01","1/1/0000"],["1900-02-29","29/2/1900"],["2026-10-20\n","20/10/2026"]]){
 const x=structuredClone(cases.base),g=x.leads[0].dates[1];g.normalized_value=day;g.observations[0].raw_value=raw;withheld(x);
}
""", base=self.base)

    def test_stable_digest_per_bid_and_exact_alias_cells(self):
        # Conflicting rows in one digest cannot establish a cross-file closing date.
        self.assertEqual(produced([(BID, "19/10/2026"), (BID, "20/10/2026")],
                                  [(BID, "20/10/2026")])["leads"], [])
        self.node(r"""
let x=structuredClone(cases.base),[left,right]=x.leads[0].dates;
// Two distinct digests remain overall; one digest now contradicts itself on a second logical row.
right.observations.push({...right.observations[0],source_record_number:"2",source_sha256:left.observations[0].source_sha256,
 observed_at:left.observations[0].observed_at});withheld(x);
x=structuredClone(cases.alias);
const alias=x.leads[0].dates[0].observations.find(o=>o.source_release==="2026Q3");
alias.raw_value+=" (same day, different cell text)";withheld(x);
x=structuredClone(cases.base);x.leads[0].dates[0].observations.push({...x.leads[0].dates[0].observations[0]});withheld(x);
""", base=self.base, alias=self.alias)

    def test_same_source_row_cannot_belong_to_two_tender_ids_even_under_alias(self):
        self.node(r"""
for(const alias of [false,true]){
 const x=structuredClone(cases.base),l=structuredClone(x.leads[0]);l.case_id="philgeps:tender:72";l.bid_reference="72";
 for(const g of l.dates)for(const o of g.observations)if(alias)o.source_release="2026Q4";
 x.leads.push(l);x.coverage.comparable_tenders=2;withheld(x);
}
""", base=self.base)

    def test_invalid_scope_coverage_timestamp_and_locator_do_not_register(self):
        self.node(r"""
for(const edit of [
 x=>x.coverage.comparable_tenders=0,x=>x.coverage.comparable_tenders="1",x=>delete x.coverage.comparable_tenders,
 x=>x.leads[0].case_id=exactCase.replace("tender","award"),
 x=>x.leads[0].dates[0].observations[0].observed_at="2026-02-30T01:00:00Z",
 x=>x.leads[0].dates[0].observations[0].observed_at="2026-10-19T01:00:00",
 x=>x.leads[0].dates[0].observations[0].observed_at="2026-10-19T24:00:00Z",
 x=>x.leads[0].dates[0].observations[0].source_record_number="01",
 x=>x.leads[0].dates[0].observations[0].source_sha256+="\n"
]){const x=structuredClone(cases.base);edit(x);withheld(x);}
""", base=self.base)

    def test_replacing_selected_report_with_malformed_report_discards_stale_print_and_index(self):
        bad = copy.deepcopy(self.base)
        bad["leads"][0]["dates"][1]["observations"][0]["raw_value"] = "19/10/2026"
        self.node(r"""
const w=view(cases.base);assert.deepEqual(openRoutes(w,exactCase),[[d,exactCase]]);
const stale=w.buttons()[0];w.id(d+"Detail").querySelector("button").fire("click");w.data[dateKey]=cases.bad;
w.render(d);w.render(idx);stale.fire("click");w.events.beforeprint();
assert(!getText(w.id("printDossier")).includes(exactCase));w.events.afterprint();
assert(w.id(d+"Picker").hidden);assert.deepEqual(w.options(),[sibCase]);
assert.deepEqual(openRoutes(w,sibCase),[[c,sibCase+"|2024-02-29"]]);
""", base=self.base, bad=bad)


if __name__ == "__main__":
    unittest.main()
