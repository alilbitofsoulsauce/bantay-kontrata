"""Independent synthetic staged-CSV tests for monetary normalization evidence."""
import copy
import csv
import json
import unittest

import test_refresh_official as staging
from refresh_official import AWARD_FILE, TENDER_FILE, money
from source_amount_syntax_audit import audit_source_amount_syntax as audit
from source_observations import OBSERVATIONS_FILE, sha256


PESO = "\u20b1"
SENTINEL = "SYNTHETIC-UNRELATED-TITLE-DO-NOT-EXPORT"


def row(bid, award="", amount="", budget="", **overrides):
    return dict(staging.award_fields(bid, award, amount), **{
        "Approved Budget of the Contract": budget, "Notice Title": SENTINEL, **overrides,
    })


def bundle(stage):
    folder = stage / "official"
    with (folder / OBSERVATIONS_FILE).open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    return rows, staging.json_file(folder / "provenance.json")["files"]


class SourceAmountSyntaxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.fx, cls.base = fx, fx.fixture_base()
        cls.bad_group, cls.bad_peso = " 1,25.00 ", "12" + PESO + "5.00"
        cls.first = fx.source(
            "syntax-a.csv",
            row("998", **{"Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "two\nlines"}),
            row("00901", "00501", cls.bad_group, "32000.50"),
            row("00902", "00502", "75.00", cls.bad_peso),
            row("903", "503", "1,25.00"),              # other numeric namespace in B
            row("904", "504", "1,25.00"),              # third, accepted different value
            row("905", "505", "1_25.00"),              # parser accepts, but outside syntax rule
            row("906", "506", "1.2500E2"),
            row("907", "507", "1,25.00"),              # blank corroborator
            row("908", "508", "1,25.00"),              # malformed in both independent editions
            row("909", "509", PESO + "1,250.00"),
            # Keep the base archive join intact; the only ordinary twin for this award is legacy.
            row("100", "200", "20,00,0.00", "32,000.50", **{"Notice Title": "Refresh test fixture"}),
            row("911", "511", "1,25.00"),              # different same-role amount in B
            row("912", "", "1,25.00"),                 # no award ID, bid is not a substitute
        )
        cls.second = fx.source(
            "syntax-b.csv",
            row("901", "501", "125.00", "32000.50"),
            row("902", "502", "75.00", PESO + "125.00"),
            row("503", "", "", "125.00"),
            row("904", "504", "125.00"), row("904", "504", "2E2"),
            row("905", "505", "125.00"), row("906", "506", "125.00"),
            row("907", "507", ""), row("908", "508", cls.bad_peso),
            row("909", "509", "1250.00"), row("911", "511", "150.00"),
            row("913", "912", "125.00"),
        )
        cls.one, _ = fx.stage(cls.base, cls.first, "first-stage")
        cls.two, _ = fx.stage(cls.one, cls.second, "second-stage")

    def test_real_staged_collision_namespaces_raw_cells_and_citations(self):
        rows, editions = bundle(self.two)
        before = copy.deepcopy((rows, editions))
        result = audit(rows, editions)
        self.assertEqual((result["schema_version"], result["status"]), (1, "assessed"))
        self.assertEqual(result, audit(rows[::-1], editions[::-1]))
        self.assertEqual((rows, editions), before)
        self.assertEqual({(l["case_id"], l["field"]) for l in result["leads"]}, {
            ("philgeps:award:501", "contract_amount_php"), ("philgeps:tender:902", "approved_budget_php")})
        self.assertEqual(len(result["leads"]), 2)
        first, second = sha256(self.first), sha256(self.second)
        self.assertNotEqual(first, second)
        stamps = {e["source_sha256"]: e.get("observed_at") for e in editions}
        anchors = {
            "philgeps:award:501": [(first, "2", self.bad_group), (second, "1", "125.00")],
            "philgeps:tender:902": [(first, "3", self.bad_peso), (second, "2", PESO + "125.00")],
        }
        for lead in result["leads"]:
            self.assertEqual(set(lead), {"case_id", "field", "status", "normalized_value", "observations"})
            self.assertEqual((lead["status"], lead["normalized_value"]), ("apparent_normalization_agreement", "125.00"))
            self.assertCountEqual(lead["observations"], [
                {"source_release": "2026Q4", "source_sha256": digest, "source_record_number": n,
                 "observed_at": stamps[digest], "raw_value": raw,
                 "syntax": "ambiguous_punctuation" if digest == first else "ordinary"}
                for digest, n, raw in anchors[lead["case_id"]]
            ])
        counts = result["coverage"]
        self.assertEqual((counts["decoded_rows"], counts["legacy_rows"], counts["source_rows"]), (24, 1, 25))
        self.assertEqual(sum(counts[k] for k in ("ordinary_cells", "ambiguous_punctuation_cells",
                                                 "unclassified_cells", "unbound_cells")), 2 * counts["decoded_rows"])
        self.assertEqual(counts["conflicting_case_fields"], 2)
        self.assertNotIn(SENTINEL, json.dumps(result))
        self.assertNotIn("Fictional Supplier", json.dumps(result))

    def test_actual_existing_projection_cannot_disambiguate_raw_punctuation(self):
        for raw in (self.bad_group, self.bad_peso, PESO + "125.00", "125.00"):
            self.assertEqual(money(raw), "125.00")
        for filename, key, case, field in (
            (AWARD_FILE, "award_reference", "501", "contract_amount_php"),
            (TENDER_FILE, "bid_reference", "902", "approved_budget_php"),
        ):
            with (self.two / "official" / filename).open(encoding="utf-8", newline="") as f:
                record, = (r for r in csv.DictReader(f) if r[key] == case)
            self.assertEqual(record[field], "125.00")

    def test_ordinary_only_comparison_is_assessed_without_a_lead(self):
        a = self.fx.source("valid-a.csv", row("777", "", "", PESO + "1,250.00"))
        b = self.fx.source("valid-b.csv", row("777", "", "", "1250.0"))
        one, _ = self.fx.stage(self.base, a, "valid-one")
        two, _ = self.fx.stage(one, b, "valid-two")
        result = audit(*bundle(two))
        self.assertEqual((result["status"], result["coverage"]["assessed_case_fields"], result["leads"]),
                         ("assessed", 1, []))

    def test_same_bytes_alias_and_same_file_duplicates_are_not_corroboration(self):
        source = self.fx.source("one-digest.csv", row("888", "777", "1,25.00"), row("888", "777", "125.00"),
                                row("888", "777", "125.00"), row("889"))
        first, _ = self.fx.stage(self.base, source, "only-one")
        aliased, _ = self.fx.stage(first, source, "relabeled-not-independent", "2027Q1")
        rows, editions = bundle(aliased)
        result = audit(rows, editions)
        self.assertEqual((result["status"], result["coverage"]["assessed_case_fields"], result["leads"]),
                         ("unavailable", 0, []))
        idx = next(i for i, r in enumerate(rows) if r["source_release"] == "2027Q1"
                   and r["source_record_number"] == "1")
        # Changing only whitespace / leading zeros preserves the projection but
        # is still an impossible report of the same decoded cell under one SHA.
        for field, value in (("contract_amount_php", " 1,25.00"), ("approved_budget_php", " "),
                             ("award_reference", "0777"), ("bid_reference", "0888")):
            changed = copy.deepcopy(rows)
            changed[idx]["values"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit(changed, editions)

    def test_manifest_buyer_id_and_locator_mismatches_are_errors_not_clean_results(self):
        rows, editions = bundle(self.one)
        idx = next(i for i, r in enumerate(rows) if r["source_sha256"] == sha256(self.first)
                   and r["source_record_number"] == "2")
        for key, value in (("source_record_number", "02"), ("source_record_number", "99"),
                           ("source_sha256", "b"*64), ("source_release", "2025Q2"),
                           ("observed_at", "2040-01-01T00:00:00Z"), ("value_origin", "legacy_csv_projection")):
            changed = copy.deepcopy(rows)
            changed[idx][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                audit(changed, editions)
        for key, subkey, value in (("values", "buyer", "OTHER BUYER"), ("values", "contract_amount_php", None),
                                   ("case_ids", "tender", "philgeps:tender:501"),
                                   ("case_ids", "award", "philgeps:award:901")):
            changed = copy.deepcopy(rows)
            changed[idx][key][subkey] = value
            with self.subTest(subkey=subkey), self.assertRaises(ValueError):
                audit(changed, editions)
        for changed in (rows[:idx] + rows[idx+1:], [*rows, rows[idx]]):
            with self.assertRaises(ValueError):
                audit(changed, editions)
        changed = copy.deepcopy(editions)
        entry = next(e for e in changed if e["source_sha256"] == sha256(self.first))
        entry["count"]["tagum_line_item_rows"] -= 1
        with self.assertRaises(ValueError):
            audit(rows, changed)
