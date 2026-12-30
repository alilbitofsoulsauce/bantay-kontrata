"""Test award-period reconciliation against retained synthetic decoded rows, not merged awards."""
import copy
import csv
import json
import unittest

import test_refresh_official as staging
from award_contract_period_audit import audit_award_contract_periods
from refresh_official import AWARD_FILE, LINE_FILE
from source_observations import OBSERVATIONS_FILE, sha256


START = "20/10/2026"
END = "19/10/2026"
SENTINEL = "UNRELATED-SYNTHETIC-AWARD-FIELD"


def award(ref, start, end, bid="901", **extra):
    return dict(staging.award_fields(bid, ref, "6100"), **{
        "Contract Effectivity Date": start,
        "Contract End Date": end,
        "Notice Title": SENTINEL,
        **extra,
    })


def inputs(stage):
    folder = stage / "official"
    with (folder / OBSERVATIONS_FILE).open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    return rows, staging.json_file(folder / "provenance.json")["files"]


class AwardContractPeriodTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The importer reads two real, local synthetic CSVs, including a skipped
        # non-buyer multiline record before the first retained national row.
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.fx = fx
        cls.base = fx.fixture_base()
        # A legacy projection with both dates reversed must not seed a lead.
        legacy = cls.base / "official" / LINE_FILE
        with legacy.open(encoding="utf-8", newline="") as f:
            row, = csv.DictReader(f)
        row.update(contract_effectivity_date=START, contract_end_date=END)
        staging.csv_file(legacy, row.keys(), [row])
        cls.first = fx.source(
            "period-a.csv",
            award("599", START, END, **{"Procuring Entity (PE)": "OTHER BUYER", "Notice Title": "two\nlines"}),
            award("00501", "20/10/2026 9:05 AM", " 19/10/2026 ", **{"Award Date": ""}),
            award("00501", "20/10/2026 9:05 AM", " 19/10/2026 ", **{"Award Date": ""}),
            award("502", START, ""),                        # false if merged with edition B
            award("503", "21/10/2026 23:59", "21/10/2026 00:01"),  # same local DAY
            award("504", START, END),                        # supersession not established
            award("505", START, END),                        # contradictory partial row in B
            award("506", START + " cancelled", END),         # permissive importer prefix is not evidence
            award("507", "31/02/2026", END),
            award("invalid", START, END, bid="501"),         # tender ID is not award ID
            award("508", END, START),                        # ordinary positive period
        )
        cls.second = fx.source(
            "period-b.csv", award("502", "", END), award("504", END, START),
            award("505", "18/10/2026", ""), award("509", START, "19/10/2026 09:99"),
        )
        cls.one, _ = fx.stage(cls.base, cls.first, "stage-a")
        cls.two, _ = fx.stage(cls.one, cls.second, "stage-b")

    def test_real_stage_lead_exact_award_and_raw_cells_no_scored_membership(self):
        rows, editions = inputs(self.two)
        result = audit_award_contract_periods(rows, editions)
        self.assertEqual((result["schema_version"], result["status"]), (1, "assessed"))
        lead, = result["leads"]
        self.assertEqual((lead["case_id"], lead["award_reference"], lead["status"]),
                         ("philgeps:award:501", "501", "recorded_reversed_contract_period"))
        self.assertEqual((lead["effectivity_date"], lead["end_date"]), ("2026-10-20", "2026-10-19"))
        observed_at = next(e["observed_at"] for e in editions if e["source_sha256"] == sha256(self.first))
        self.assertCountEqual(
            [(r["source_release"], r["source_sha256"], r["source_record_number"], r["observed_at"],
              r["raw_effectivity_date"], r["raw_end_date"]) for r in lead["observations"]],
            [("2026Q4", sha256(self.first), n, observed_at, "20/10/2026 9:05 AM", " 19/10/2026 ")
             for n in ("2", "3")],
        )
        self.assertEqual(result, audit_award_contract_periods(rows[::-1], editions[::-1]))
        self.assertNotIn(SENTINEL, json.dumps(result))
        self.assertNotIn("Fictional Supplier", json.dumps(result))
        self.assertEqual(result["coverage"]["assessed_awards"], 3)  # reversed 501, equal 503, forward 508
        self.assertEqual(result["coverage"]["ambiguous_awards"], 2)
        with (self.two / "official" / AWARD_FILE).open(encoding="utf-8", newline="") as f:
            projection = {r["award_reference"]: r for r in csv.DictReader(f)}
        self.assertNotIn("501", projection)  # missing required award date; still source evidence
        # Baseline regression: the actual summary shows a reversal for award 502
        # although neither edition recorded the two cells on the same row.
        self.assertEqual((projection["502"]["contract_effectivity_date"], projection["502"]["contract_end_date"]),
                         ("2026-10-20", "2026-10-19"))

    def test_missing_legacy_and_unsupported_text_not_assessed_zero(self):
        alternate = self.fx.source("only-incomplete.csv", award("600", "20/10/2026 OOPS", END),
                                   award("601", START, ""))
        stage, _ = self.fx.stage(self.base, alternate, "unsupported")
        result = audit_award_contract_periods(*inputs(stage))
        self.assertEqual((result["status"], result["coverage"]["assessed_awards"], result["leads"]),
                         ("unavailable", 0, []))
        self.assertEqual(result["coverage"]["legacy_rows"], 1)
        supported = self.fx.source("comparable.csv", award("602", START, START))
        stage, _ = self.fx.stage(stage, supported, "stable")
        result = audit_award_contract_periods(*inputs(stage))
        self.assertEqual((result["status"], result["coverage"]["assessed_awards"], result["leads"]),
                         ("assessed", 1, []))

    def test_edition_alias_keeps_one_award_and_cannot_change_period(self):
        aliased, _ = self.fx.stage(self.one, self.first, "aliased", "2027Q1")
        rows, editions = inputs(aliased)
        lead, = [lead for lead in audit_award_contract_periods(rows, editions)["leads"]
                 if lead["award_reference"] == "501"]
        self.assertEqual({r["source_sha256"] for r in lead["observations"]}, {sha256(self.first)})
        alias = next(row for row in rows if row["source_release"] == "2027Q1"
                     and row["source_record_number"] == "2")
        for field, changed in (("contract_effectivity_date", "20/10/2026"),
                               ("contract_end_date", " 19/10/2026  "),
                               ("award_reference", "501")):
            with self.subTest(field=field):
                changed_rows = copy.deepcopy(rows)
                changed_rows[rows.index(alias)]["values"][field] = changed
                with self.assertRaises(ValueError):
                    audit_award_contract_periods(changed_rows, editions)

    def test_unbound_provenance_fails_without_substituting_a_case(self):
        rows, editions = inputs(self.one)
        idx = next(i for i, r in enumerate(rows) if r["source_sha256"] == sha256(self.first)
                   and r["source_record_number"] == "2")
        for key, invalid in (("source_record_number", "999"), ("source_record_number", "02"),
                             ("source_sha256", "a" * 64), ("source_release", "2025Q4"),
                             ("observed_at", "2031-01-01T01:02:03Z"),
                             ("value_origin", "legacy_csv_projection"),
                             ("case_ids", {"award": "philgeps:award:901", "tender": "philgeps:tender:901"})):
            with self.subTest(key=key, value=invalid):
                altered = copy.deepcopy(rows)
                altered[idx][key] = invalid
                with self.assertRaises(ValueError):
                    audit_award_contract_periods(altered, editions)
        wrong_buyer = copy.deepcopy(rows)
        wrong_buyer[idx]["values"]["buyer"] = "OTHER BUYER"
        with self.assertRaises(ValueError):
            audit_award_contract_periods(wrong_buyer, editions)
        for altered in (rows[:idx] + rows[idx+1:], rows + [rows[idx]]):
            with self.assertRaises(ValueError):
                audit_award_contract_periods(altered, editions)
