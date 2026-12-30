"""Comparable *recorded* Tender labels; neither a method-switch nor a legality test."""
import copy
import csv
import json
import unittest

import test_refresh_official as staging
from refresh_official import TENDER_FILE
from source_observations import DISAGREEMENTS_FILE, EXCLUSIONS_FILE, OBSERVATIONS_FILE, sha256
from tender_procurement_mode_audit import audit_tender_procurement_modes as audit


PUBLIC, DIRECT = "Public Bidding", "Direct Contracting"
RULES = "Implementing Rules and Regulations"
FUNDING = "Government of the Philippines (GOP)"
INSTRUMENT = "Budget for the Contract Approved by the Sanggunian"
PRIVATE = "awarded bidder not a Tender comparison field"


def notice(ref, mode, **overrides):
    return staging.source_fields(ref, **{
        "Procurement Mode": mode, "Applicable Procurement Rules": RULES,
        "Funding Source": FUNDING, "Funding Instrument": INSTRUMENT,
        "Notice Title": "Supply of pumps, phase 1", "Classification": "Goods",
        "Solicitation No.": "P-2026-10", **overrides,
    })


def archive(stage):
    root = stage / "official"
    with (root / OBSERVATIONS_FILE).open(encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh]
    return rows, staging.json_file(root / "provenance.json")["files"]


class TenderProcurementModeAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.fx = fx
        cls.base = fx.fixture_base()
        # Distinct digest, same nominal quarter. The first national row spans two
        # physical lines but is outside the buyer's scope. Its mode cannot corroborate.
        cls.a = fx.source("mode-a.csv",
            notice("701", DIRECT, **{"Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "two\r\nlines"}),
            notice(" 000701 ", PUBLIC), notice("701", PUBLIC),
            notice("702", PUBLIC), notice("703", "Negotiated Procurement - Small Value Procurement"),
            notice("704", PUBLIC), notice("704", DIRECT), notice("705", PUBLIC),
            notice("706", PUBLIC), notice("707", PUBLIC), notice("708", PUBLIC),
            notice("710", PUBLIC), notice("712", PUBLIC),
            notice("799", DIRECT, **{"Award Reference No.": "701", "Award Title": PRIVATE,
                                      "Awardee Organization Name": PRIVATE, "Contract Amount": "100.00"}),
            notice("bad", DIRECT, **{"Award Reference No.": "710"}))
        cls.b = fx.source("mode-b.csv",
            notice("701", DIRECT), notice("702", PUBLIC), notice("703", "Small Value Procurement"),
            notice("704", DIRECT), notice("705", DIRECT, **{"Applicable Procurement Rules": ""}),
            notice("706", DIRECT, **{"Notice Title": "Supply of pumps, phase 2"}),
            notice("707", DIRECT, **{"Solicitation No.": "P-2026-11"}),
            notice("708", DIRECT, **{"Funding Instrument": "Different recorded funding instrument"}),
            notice("711", DIRECT), notice("712", "direct contracting"))
        cls.first, _ = fx.stage(cls.base, cls.a, "only-a", "2026Q4")
        cls.two, _ = fx.stage(cls.first, cls.b, "two", "2026Q4")
        cls.alias, _ = fx.stage(cls.two, cls.a, "alias", "2027Q1")

    def test_exact_citations_for_unscored_tender_not_award_or_similar_title(self):
        root = self.two / "official"
        changes = staging.json_file(root / DISAGREEMENTS_FILE)["disagreements"]
        raw_conflict = [x for x in changes if x["field"] == "procurement_mode"]
        self.assertTrue(any(x["case_id"] == "philgeps:tender:701" for x in raw_conflict))
        # The generic conflict register also receives unlike taxonomy strings. It
        # does not attest these are two comparable observed options across files.
        self.assertTrue(any(x["case_id"] == "philgeps:tender:703" for x in raw_conflict))
        ex = staging.json_file(root / EXCLUSIONS_FILE)["excluded_cases"]
        self.assertTrue(any(x["case_id"] == "philgeps:tender:701"
                            and "procurement_mode" in x["reasons"] for x in ex))
        with (root / TENDER_FILE).open(encoding="utf-8", newline="") as fh:
            self.assertNotIn("701", {x["bid_reference"] for x in csv.DictReader(fh)})
        rows, editions = archive(self.alias)
        saved = copy.deepcopy((rows, editions))
        doc = audit(iter(rows), editions)
        self.assertEqual((rows, editions), saved)
        self.assertEqual(doc, audit(reversed(rows), list(reversed(editions))))
        self.assertEqual((doc["status"], doc["schema_version"]), ("assessed", 1))
        lead, = doc["leads"]
        self.assertEqual(lead["case_id"], "philgeps:tender:701")
        self.assertEqual(lead["status"], "recorded_procurement_mode_label_disagreement")
        self.assertEqual(lead["field"], "procurement_mode")
        self.assertEqual(lead["labels"], [DIRECT, PUBLIC])
        expected = []
        for release, src, pairs in (
                ("2026Q4", self.a, (("2", " 000701 ", PUBLIC), ("3", "701", PUBLIC))),
                ("2026Q4", self.b, (("1", "701", DIRECT),)),
                ("2027Q1", self.a, (("2", " 000701 ", PUBLIC), ("3", "701", PUBLIC)))):
            digest = sha256(src)
            stamp = next(e["observed_at"] for e in editions if e["release"] == release
                         and e["source_sha256"] == digest)
            for n, ref, mode in pairs:
                expected.append(dict(source_release=release, source_sha256=digest,
                                     source_record_number=n, observed_at=stamp,
                                     raw_bid_reference=ref, raw_procurement_mode=mode,
                                     raw_applicable_procurement_rules=RULES, raw_funding_source=FUNDING,
                                     raw_funding_instrument=INSTRUMENT, raw_notice_title="Supply of pumps, phase 1",
                                     raw_classification="Goods", raw_solicitation_number="P-2026-10",
                                     raw_procurement_category="", raw_business_category=""))
        self.assertCountEqual(lead["observations"], expected)
        self.assertNotIn(PRIVATE, json.dumps(doc))

    def test_coverage_aliases_are_not_independent_confirmation(self):
        first = audit(*archive(self.first))
        self.assertEqual((first["status"], first["leads"]), ("unavailable", []))
        replay, _ = self.fx.stage(self.first, self.a, "aliased-only", "2027Q4")
        only_replayed = audit(*archive(replay))
        self.assertEqual((only_replayed["status"], only_replayed["coverage"]["assessed_tenders"],
                          only_replayed["leads"]), ("unavailable", 0, []))
        two = audit(*archive(self.two))
        aliased = audit(*archive(self.alias))
        c = two["coverage"]
        self.assertEqual(c["assessed_tenders"], 2)  # 701 differs; 702 agrees.
        self.assertEqual(c["legacy_rows"], 1)
        self.assertEqual(c["unusable_tender_rows"], 1)
        self.assertEqual(c["bound_tenders"], c["assessed_tenders"] + c["unassessed_tenders"] + c["ambiguous_tenders"])
        for field in ("bound_tenders", "ambiguous_tenders", "assessed_tenders", "unassessed_tenders"):
            self.assertEqual(c[field], aliased["coverage"][field])
        self.assertGreater(aliased["coverage"]["source_rows"], c["source_rows"])

    def test_unknown_third_observation_vetoes_otherwise_eligible_pair(self):
        for i, kwargs in enumerate((
                {"Procurement Mode": "Negotiated Procurement - Small Value Procurement"},
                {"Applicable Procurement Rules": ""}, {"Funding Source": ""}, {"Classification": "Services"},
                {"Notice Title": "Scope changed"}, {"Solicitation No.": "CORRECTED"},
                {"Business Category": "Contrasting category"}, {"Procurement Category": "Contrasting category"},
                {"Procurement Mode": "Public Bidding (amended)"}, {"Procurement Mode": ""},
                {"Procurement Mode": "Public Bidding "}, {"Applicable Procurement Rules": RULES+" "},
                {"Funding Source": FUNDING.upper()}, {"Funding Instrument": ""})):
            with self.subTest(kwargs=kwargs):
                row = notice("701", DIRECT, **kwargs)
                original = self.fx.source("third-%s.csv" % i, row)
                stage, _ = self.fx.stage(self.two, original, "third-%s" % i, "2027Q2")
                doc = audit(*archive(stage))
                self.assertEqual(doc["leads"], [])
                self.assertEqual(doc["coverage"]["assessed_tenders"], 1)

    def test_original_files_comparable_in_same_or_different_quarters(self):
        later, _ = self.fx.stage(self.first, self.b, "later-quarter", "2027Q3")
        a, b = audit(*archive(self.two)), audit(*archive(later))
        self.assertEqual(a["coverage"], b["coverage"])
        self.assertEqual([l["case_id"] for l in a["leads"]], [l["case_id"] for l in b["leads"]])
        self.assertEqual([l["labels"] for l in a["leads"]], [l["labels"] for l in b["leads"]])

    def test_corrupt_stage_is_not_assessed_zero(self):
        rows, eds = archive(self.alias)
        i = next(i for i, r in enumerate(rows) if r["source_release"] == "2027Q1"
                 and r["source_record_number"] == "2")
        for path, value in (
                (("source_record_number",), "02"), (("source_record_number",), "99"),
                (("source_sha256",), "d"*64), (("observed_at",), "2099-01-01T00:00:00Z"),
                (("case_ids", "tender"), "philgeps:award:701"), (("values", "buyer"), "OTHER BUYER"),
                (("values", "procurement_mode"), DIRECT), (("values", "bid_reference"), "701"),
                (("values", "applicable_procurement_rules"), RULES+" "),
                (("values", "funding_source"), FUNDING+" "), (("values", "notice_title"), "Different scope")):
            altered = copy.deepcopy(rows)
            target = altered[i]
            for k in path[:-1]:
                target = target[k]
            target[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                audit(altered, eds)
        for bad in (rows[:i] + rows[i+1:], rows + [rows[i]]):
            with self.assertRaises(ValueError):
                audit(bad, eds)

    def test_source_field_availability_is_not_a_recorded_value(self):
        # The actual importer represents an absent optional header as "" and stores
        # its absence separately. There is no positive comparison for that digest.
        source = self.fx.root / "optional-rules-absent.csv"
        fields = [h for h in staging.COLUMNS if h != "Applicable Procurement Rules"]
        row = notice("701", DIRECT)
        del row["Applicable Procurement Rules"]
        staging.csv_file(source, fields, [row])
        stage, _ = self.fx.stage(self.two, source, "absent-rules", "2027Q2")
        rows, eds = archive(stage)
        e = next(e for e in eds if e["source_sha256"] == sha256(source))
        self.assertEqual(e["unavailable_optional_fields"], ["applicable_procurement_rules"])
        result = audit(rows, eds)
        self.assertEqual((result["leads"], result["coverage"]["assessed_tenders"]), ([], 1))

        # A nonempty raw cell cannot originate from an absent header. Use a file
        # with no release alias so the check is independent of alias consistency.
        rows, eds = archive(self.two)
        e = next(e for e in eds if e["source_sha256"] == sha256(self.b))
        e["unavailable_optional_fields"] = ["applicable_procurement_rules"]
        with self.assertRaises(ValueError):
            audit(rows, eds)

        # All business-category strings in A are empty, but one alias claims the
        # header was absent and the other says it was present. Identical bytes
        # cannot have two different header-availability descriptions.
        rows, eds = archive(self.alias)
        e = next(e for e in eds if e["release"] == "2027Q1")
        e["unavailable_optional_fields"] = ["business_category"]
        with self.assertRaises(ValueError):
            audit(rows, eds)

        # A genuinely present empty category field is allowed in the positive
        # fixture. An absent header yields the same synthesized blank in the row,
        # but there is no original cell to cite. Another stage lacks all header
        # availability metadata. Neither can export an apparent raw blank.
        source = self.fx.root / "optional-category-absent.csv"
        staging.csv_file(source, [h for h in staging.COLUMNS if h != "Business Category"],
                         [notice("701", DIRECT)])
        stage, _ = self.fx.stage(self.two, source, "absent-category", "2027Q2")
        rows, eds = archive(stage)
        self.assertEqual(audit(rows, eds)["leads"], [])
        rows, eds = archive(self.two)
        e = next(e for e in eds if e["source_sha256"] == sha256(self.b))
        del e["unavailable_optional_fields"]
        doc = audit(rows, eds)
        self.assertEqual((doc["status"], doc["coverage"]["assessed_tenders"], doc["leads"]),
                         ("unavailable", 0, []))
