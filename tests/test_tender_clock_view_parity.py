"""Closing-clock leads must be supported by the *cited* raw cells before display or print."""
import copy
import json
import subprocess
import unittest

from tender_closing_clock_audit import audit_closing_clocks
import test_source_audit_case_index as index_view

BID = "9007199254740993"
CASE = "philgeps:tender:" + BID


def produced(*files, alias=False):
    """Use the real engine; each tuple is a separate file's raw cells for one tender."""
    editions, events = [], []
    for i, values in enumerate(files):
        digest = chr(ord("a") + i) * 64
        stamp = None if not i else "2024-03-01T00:00:00.123456+08:00"
        for release in (["2024Q1", "2024Q2"] if alias and i == 0 else ["2024Q1"]):
            editions.append({"release": release, "source_sha256": digest,
                             "value_origin": "decoded_source_cells", "observed_at": stamp,
                             "count": {"tagum_line_item_rows": len(values), "national_records": 20}})
            for number, value in enumerate(values, 1):
                events.append({"source_release": release, "source_sha256": digest,
                               "source_record_number": str(number), "observed_at": stamp,
                               "value_origin": "decoded_source_cells",
                               "case_ids": {"tender": CASE},
                               "values": {"bid_reference": "00" + BID, "closing_date": value}})
    return audit_closing_clocks(events, editions)


CHECK = r"""
const clockKey=keys[0], exactCase=cases.caseId, sibling="philgeps:tender:77";
const sib={schema_version:1,status:"assessed",
 coverage:{source_rows:1,decoded_rows:1,legacy_rows:0,unusable_bid_rows:0,incomplete_rows:0,
   indeterminate_rows:0,comparable_rows:1,bound_tenders:1,ambiguous_tenders:0,assessed_tenders:1,unassessed_tenders:0},
 leads:[{case_id:sibling,bid_reference:"77",status:"recorded_closing_before_publication",
   observations:[{source_release:"2024Q1",source_sha256:"f".repeat(64),source_record_number:"1",
    observed_at:null,raw_published_date:"22/10/2024",raw_closing_date:"19/10/2024"}]}]};
function view(report){return world({[clockKey]:report,[keys[4]]:sib});}
function withheld(report){
 const w=view(report);
 assert(w.id(c+"Picker").hidden,"unsupported clock report exposed its selector");
 assert.equal(w.id(c+"Select").children.length,0);
 assert.equal(w.id(c+"Detail").querySelector("button"),null);
 assert.deepEqual(w.options(),[sibling],"a malformed clock must not hide a valid sibling");
 assert(!w.status().includes("Distinct cases: 2."));
 assert.deepEqual(openRoutes(w,sibling),[[n,sibling]]);
 return w;
}
function citationCells(w){return w.id(c+"Detail").querySelector("ol").children.map(li=>li.querySelector("strong").textContent);}
"""


@unittest.skipUnless(index_view.NODE, "Node.js required for dashboard Javascript regression")
class ClosingClockSourceParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = produced(("29/2/2024 09:00",), ("29/2/2024 15:00",))
        cls.alias = produced(("29/2/2024 09:00",), ("29/2/2024 15:00",), alias=True)
        cls.multi = produced((" 29/02/2024\t09:00 aM ", "29/2/2024 09:00:05"),
                             ("29/2/2024 9:00:50 AM",), ("29/2/2024 09:00",),
                             ("29/2/2024 12:00 aM", "29/2/2024 12:00 PM"), alias=True)
        assert len(cls.multi["leads"]) == 1
        assert cls.multi["coverage"]["ambiguous_digest_groups"] == 1

    def node(self, js, **fixtures):
        fixtures.update(caseId=CASE)
        code = "const cases=" + json.dumps(fixtures, ensure_ascii=True) + ";\n" + index_view.HARNESS + CHECK + js
        res = subprocess.run([index_view.NODE, "-", str(index_view.ROOT / "dashboard_template.html")],
                             input=code, capture_output=True, encoding="utf-8", timeout=25)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_engine_outputs_keep_digest_intersections_aliases_and_literal_rows(self):
        first_day = "29/2/2024 "
        good = [self.multi, produced((first_day+"12:00 AM",), (first_day+"12:00 pm",)),
                produced((first_day+"09:00:00",), (first_day+"09:00:01",)),
                produced(("1/1/0001 0:00",), ("01/01/0001 23:59:59",))]
        self.node(r"""
for(const report of cases.good){
 const w=view(report), lead=report.leads[0], route=exactCase+"|"+lead.closing_date;
 assert.deepEqual(openRoutes(w,exactCase),[[c,route]]);
 assert.deepEqual(citationCells(w),lead.observations.map(row=>row.raw_value));
 const button=w.id(c+"Detail").querySelector("button");button.fire("click");w.events.beforeprint();
 const out=getText(w.id("printDossier"));
 for(const row of lead.observations)assert(out.includes(row.source_sha256));
 assert(out.includes(exactCase)&&!out.includes(sibling));w.events.afterprint();
}
""", good=good)

    def test_identical_or_overlapping_precision_never_becomes_a_lead(self):
        for second in ("09:00", "09:00:00", "09:00:59 AM"):
            control = produced(("29/2/2024 09:00",), ("29/02/2024 " + second,))
            self.assertEqual((control["status"], control["leads"]), ("assessed", []))
        self.node(r"""
for(const v of ["29/2/2024 09:00","29/02/2024 9:00:00 am","29/2/2024 09:00:59"]){
 const x=structuredClone(cases.base);x.leads[0].observations[1].raw_value=v;withheld(x);
}
""", base=self.base)

    def test_invalid_source_day_precision_or_syntax_are_not_printable(self):
        self.node(r"""
for(const v of ["29/2/2024","28/2/2024 15:00","30/2/2024 15:00","29/2/2023 15:00",
    "29/2/2024 24:00","29/2/2024 00:00 PM","29/2/2024 12:60","29/2/2024 12:00:60",
    "29/2/2024 3:00pm","29/2/2024 15:00Z","29/2/2024 15:00\n","29/2/2024 15:00 <recorded>"]){
 const x=structuredClone(cases.base);x.leads[0].observations[1].raw_value=v;withheld(x);
}
for(const d of ["2023-02-29","2024-02-28"]){
 const x=structuredClone(cases.base);x.leads[0].closing_date=d;withheld(x);
}
""", base=self.base)

    def test_incoherent_within_digest_and_alias_do_not_count_as_independent_clocks(self):
        control = produced(("29/2/2024 09:00", "29/2/2024 10:00"), ("29/2/2024 15:00",))
        self.assertEqual(control["status"], "unavailable")
        self.assertEqual(control["coverage"]["ambiguous_digest_groups"], 1)
        self.node(r"""
let x=structuredClone(cases.base);
let row=x.leads[0].observations[0];
x.leads[0].observations.push({...row,source_record_number:"2",raw_value:"29/2/2024 10:00"});
for(const k of ["source_rows","decoded_rows","explicit_clock_rows"])x.coverage[k]++;
withheld(x);
x=structuredClone(cases.alias);
const alias=x.leads[0].observations.find(o=>o.source_release==="2024Q2");
// Same file, same logical row: even semantically equivalent but differently
// spelled cell text is not another valid observation for this locator.
alias.raw_value="29/02/2024 09:00";withheld(x);
x=structuredClone(cases.base);x.leads[0].observations.push({...x.leads[0].observations[0]});
for(const k of ["source_rows","decoded_rows","explicit_clock_rows"])x.coverage[k]++;
withheld(x);
""", base=self.base, alias=self.alias)

    def test_hard_errors_in_provenance_scope_and_coverage_do_not_register_routes(self):
        self.node(r"""
for(const edit of [
 x=>x.leads[0].case_id=exactCase.replace("tender","award"),
 x=>x.leads[0].observations[0].observed_at="2024-02-30T10:00:00Z",
 x=>x.leads[0].observations[0].source_record_number="01",
 x=>x.leads[0].observations[0].source_sha256+="\n",
 x=>x.coverage.source_rows=0,
 x=>x.coverage.explicit_clock_rows=1,
 x=>x.coverage.comparable_tender_days=3,
 x=>x.coverage.ambiguous_digest_groups=1,
 x=>x.coverage.unusable_clock_rows=-1,
 x=>{delete x.coverage.date_only_rows;}
]){
 const x=structuredClone(cases.base);edit(x);withheld(x);
}
""", base=self.base)

    def test_revalidation_drops_stale_index_and_old_print_intent(self):
        bad = copy.deepcopy(self.base)
        bad["leads"][0]["observations"][1]["raw_value"] = "29/2/2024 09:00:20"
        self.node(r"""
const w=view(cases.base);
assert.equal(openRoutes(w,exactCase).length,1);
const stale=w.buttons()[0], oldPrint=w.id(c+"Detail").querySelector("button");
oldPrint.fire("click");w.data[clockKey]=cases.bad;
w.render(c);w.render(idx);
stale.fire("click");w.events.beforeprint();
assert(!getText(w.id("printDossier")).includes(exactCase));w.events.afterprint();
assert(w.id(c+"Picker").hidden);assert.deepEqual(w.options(),[sibling]);
assert.deepEqual(openRoutes(w,sibling),[[n,sibling]]);
""", base=self.base, bad=bad)


if __name__ == "__main__":
    unittest.main()
