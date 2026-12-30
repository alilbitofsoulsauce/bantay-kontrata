"""Same-case/same-role source amount comparisons on synthetic decoded observations."""
import copy
import unittest

from refresh_official import BUYER, COLUMNS
from source_amount_conflict_audit import audit_source_amount_conflicts as audit


STAMP = "2026-12-01T07:00:00Z"


def bundle(*datasets):
    """Each dataset is (release, digest character, [(raw award, amount, raw bid, ABC)])."""
    events, editions = [], []
    for release, char, rows in datasets:
        digest = char * 64
        editions.append(dict(release=release, source_sha256=digest, observed_at=STAMP,
                             value_origin="decoded_source_cells",
                             count=dict(national_records=len(rows)+3, tagum_line_item_rows=len(rows))))
        for n, (award, amount, bid, budget) in enumerate(rows, 2):
            cells = dict.fromkeys(COLUMNS.values(), "")
            cells.update(buyer=BUYER, award_reference=award, contract_amount_php=amount,
                         bid_reference=bid, approved_budget_php=budget, item_budget_php="999.99",
                         award_title="SYNTHETIC PRIVATE TITLE", awardee="SYNTHETIC PRIVATE SUPPLIER")
            ids = {}
            for kind, raw in (("award", award), ("tender", bid)):
                digits = raw.strip()
                if digits.isascii() and digits.isdecimal() and digits.lstrip("0"):
                    ids[kind] = f"philgeps:{kind}:{digits.lstrip('0')}"
            events.append(dict(source_release=release, source_sha256=digest, source_record_number=str(n),
                               observed_at=STAMP, value_origin="decoded_source_cells",
                               case_ids=ids, values=cells, publication_dates={}))
    return events, editions


def coverage(doc, *keys):
    return tuple(doc["coverage"][k] for k in keys)


class SourceAmountConflictTests(unittest.TestCase):
    def test_distinct_roles_same_numeric_id_exact_anchors_and_aliases(self):
        first = [("0042", " \u20b1 1,000.10 ", "42", "20000"),
                 ("42", "1000.1", "00042", "20,000.00")]
        second = [("42", "999.99", "00042", "100,000")]
        events, editions = bundle(("2026Q4", "a", first), ("2026Q4", "b", second),
                                  ("2027Q1", "a", first))
        before = copy.deepcopy((events, editions))
        doc = audit(iter(events), editions)
        self.assertEqual((events, editions), before)
        self.assertEqual(doc, audit(reversed(events), list(reversed(editions))))
        self.assertEqual((doc["schema_version"], doc["status"]), (1, "assessed"))
        self.assertEqual(doc["coverage"]["assessed_case_fields"], 2)
        self.assertEqual(coverage(doc, "source_rows", "decoded_rows", "legacy_rows"), (5, 5, 0))
        leads = {x["case_id"]: x for x in doc["leads"]}
        self.assertEqual((len(doc["leads"]), set(leads)), (2, {"philgeps:award:42", "philgeps:tender:42"}))
        for kind, field, expected, first_cents, second_cents, raw_col, ref_col in (
            ("award", "contract_amount_php", ["99999", "100010"], "100010", "99999", 1, 0),
            ("tender", "approved_budget_php", ["2000000", "10000000"], "2000000", "10000000", 3, 2),
        ):
            lead = leads[f"philgeps:{kind}:42"]
            self.assertEqual(set(lead), {"case_id", "field", "status", "values_centavos", "observations"})
            self.assertEqual((lead["field"], lead["status"], lead["values_centavos"]),
                             (field, "recorded_amount_disagreement", expected))
            wanted = []
            for release, char, rows, cents in (("2026Q4", "a", first, first_cents),
                                               ("2026Q4", "b", second, second_cents),
                                               ("2027Q1", "a", first, first_cents)):
                for n, row in enumerate(rows, 2):
                    wanted.append({"source_release": release, "source_sha256": char * 64,
                                   "source_record_number": str(n), "observed_at": STAMP,
                                   "raw_reference": row[ref_col], "raw_value": row[raw_col],
                                   "amount_centavos": cents})
            self.assertCountEqual(lead["observations"], wanted)
        self.assertNotIn("SYNTHETIC PRIVATE", str(doc))

    def test_coverage_separates_missing_unsupported_internal_disagreement_and_agreement(self):
        # 1/2 refer to separate fields on different cases; neither can supply the other's value.
        first = [("1", "10", "", ""), ("", "", "2", "10"), ("3", "100", "", ""),
                 ("4", "100", "", ""), ("5", "100", "", ""), ("6", "0", "", ""),
                 ("7", "100", "", ""), ("7", "300", "", ""), ("8", "100.00", "", ""),
                 ("9", "", "", "")]
        second = [("", "", "1", "20"), ("2", "20", "", ""), ("3", "200", "", ""),
                  ("4", "200", "", ""), ("5", "200", "", ""), ("6", "12", "", ""),
                  ("7", "200", "", ""), ("8", "0100", "", ""), ("9", " N/A ", "", "")]
        third = [("3", " - ", "", ""), ("4", "1,0.00", "", ""), ("5", "0.00", "", "")]
        doc = audit(*bundle(("2026Q1", "a", first), ("2026Q2", "b", second), ("2026Q3", "c", third)))
        self.assertEqual([r["case_id"] for r in doc["leads"]], ["philgeps:award:3"])
        self.assertEqual(len(doc["leads"][0]["observations"]), 2)
        self.assertEqual(coverage(doc, "bound_case_fields", "ambiguous_case_fields", "assessed_case_fields",
                                  "unassessed_case_fields"), (11, 4, 2, 5))

    def test_alias_only_vs_assessed_equal_vs_one_cent_at_arbitrary_precision(self):
        big = "9" * 4500
        first = [("9", big + ".01", "", "")]
        one = ("2026Q1", "a", first)
        alias = ("2026Q2", "a", first)
        equal = ("2026Q3", "b", [("9", "0" + big + ".01", "", "")])
        other = ("2026Q4", "c", [("9", big + ".02", "", "")])
        for groups, status, assessed in (([one, alias], "unavailable", 0),
                                          ([one, alias, equal], "assessed", 1)):
            doc = audit(*bundle(*groups))
            self.assertEqual((doc["status"], doc["coverage"]["assessed_case_fields"], doc["leads"]),
                             (status, assessed, []))
        doc = audit(*bundle(one, alias, equal, other))
        lead, = doc["leads"]
        self.assertEqual(lead["values_centavos"], [big + "01", big + "02"])
        self.assertEqual(len(lead["observations"]), 4)

    def test_damaged_identity_anchors_scope_and_aliases_never_become_clean_results(self):
        records = [("04", "10", "08", "20"), ("04", "10.00", "08", "20")]
        rows, editions = bundle(("2026Q1", "a", records), ("2026Q2", "a", records))
        for path, value in [
            (("source_record_number",), "02"), (("source_record_number",), "6"),
            (("source_release",), "2026Q9"), (("observed_at",), None),
            (("source_sha256",), "b" * 64), (("value_origin",), "legacy_csv_projection"),
            (("case_ids", "award"), "philgeps:tender:4"), (("case_ids", "tender"), "philgeps:tender:3"),
            (("values", "buyer"), "OTHER BUYER"), (("values", "contract_amount_php"), 10),
            (("values", "approved_budget_php"), "20 "), (("values", "award_reference"), "4"),
        ]:
            changed = copy.deepcopy(rows)
            obj = changed[-1]
            for key in path[:-1]:
                obj = obj[key]
            obj[path[-1]] = value
            with self.subTest(path=path, value=value), self.assertRaises(ValueError):
                audit(changed, editions)
        for bad in (rows[:-1], rows + [rows[-1]]):
            with self.assertRaises(ValueError):
                audit(bad, editions)
        alias_moved = copy.deepcopy(rows)
        alias_moved[-1]["source_record_number"] = "4"
        with self.assertRaises(ValueError):
            audit(alias_moved, editions)
