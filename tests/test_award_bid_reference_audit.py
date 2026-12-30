"""Staged, source-only checks for conflicting recorded bid references on an award."""
import copy
import csv
import json
import unittest

import test_refresh_official as staging
from award_bid_reference_audit import audit_award_bid_references as audit
from refresh_official import AWARD_FILE
from source_observations import EXCLUSIONS_FILE, OBSERVATIONS_FILE, sha256


PRIVATE = "Fictional supplier: not part of a relationship citation"


def row(award, bid, **extra):
    return {**staging.award_fields(bid, award, "150"), "Awardee Organization Name": PRIVATE, **extra}


def inputs(stage):
    official = stage / "official"
    with (official / OBSERVATIONS_FILE).open(encoding="utf-8") as src:
        events = [json.loads(line) for line in src]
    return events, staging.json_file(official / "provenance.json")["files"], staging.json_file(official / EXCLUSIONS_FILE)


class AwardBidReferenceTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.base = self.fx.fixture_base()

    def stage(self, name, *records, base=None):
        intake = self.fx.source(name + ".csv", *records)
        stage, _ = self.fx.stage(base or self.base, intake, name)
        return stage, intake

    def test_joint_cells_exact_roles_rows_and_unprojected_award(self):
        # Include an out-of-scope multiline source record so physical lines and
        # filtered row indices cannot accidentally stand in for logical row numbers.
        pri, first = self.stage("first",
            row("88", "8", **{"Procuring Entity (PE)": "OTHER", "Notice Title": "two\nlines"}),
            row("0009", "00020"), row("503", "9", **{"Award Date": ""}),
            row("504", "20"), row("505", "20"), row("006", "0024"),
            row("", "503"), row("510", "999"))
        stage, second = self.stage("second",
            row("9", "100"), row("0503", "020", **{"Award Date": ""}),
            row("504", "20"), row("505", "20"), row("6", "24"),
            row("", "9"), row("BROKEN", "510"), base=pri)
        events, editions, receipt = inputs(stage)
        before = copy.deepcopy((events, editions, receipt))
        # The usual scored projection cannot stand in for the source rows.
        with (stage / "official" / AWARD_FILE).open(encoding="utf-8-sig", newline="") as src:
            scored = {r["award_reference"]: r for r in csv.DictReader(src)}
        self.assertNotIn("503", scored)
        self.assertEqual(scored["9"]["bid_reference"], "")
        self.assertEqual({w["award_case_id"] for w in receipt["withheld_award_links"]}, {"philgeps:award:9"})
        result = audit(events, editions, receipt)
        self.assertEqual(before, (events, editions, receipt))
        self.assertEqual(result, audit(events[::-1], editions[::-1], receipt))
        self.assertEqual((result["schema_version"], result["status"]), (1, "assessed"))
        self.assertEqual([(lead["case_id"], lead["withholding_receipt"]) for lead in result["leads"]],
                         [("philgeps:award:9", "matched"), ("philgeps:award:503", "not_verified")])
        self.assertEqual(result["coverage"]["assessed_awards"], 5)
        self.assertEqual(result["coverage"]["unassessed_awards"], 1)
        da, db = sha256(first), sha256(second)
        stamps = {e["source_sha256"]: e.get("observed_at") for e in editions}
        for lead, award, refs in zip(result["leads"], ("9", "503"), (
            (("20", da, "2", "0009", "00020"), ("100", db, "1", "9", "100")),
            (("9", da, "3", "503", "9"), ("20", db, "2", "0503", "020")))):
            self.assertEqual(lead, {
                "case_id": "philgeps:award:" + award, "award_reference": award,
                "status": "conflicting_recorded_bid_references",
                "withholding_receipt": "matched" if award == "9" else "not_verified",
                "candidates": [
                    {"bid_reference": bid, "tender_case_id": "philgeps:tender:" + bid,
                     "observations": [{"source_release": "2026Q4", "source_sha256": digest,
                         "source_record_number": number, "observed_at": stamps[digest],
                         "raw_award_reference": raw_award, "raw_bid_reference": raw_bid}]}
                    for bid, digest, number, raw_award, raw_bid in refs]})
        self.assertNotIn(PRIVATE, json.dumps(result))

    def test_missing_and_malformed_distinguished_even_with_two_good_digests(self):
        # 501..506 have two valid but different IDs. A third row with an explicit
        # malformed ID must veto; a defined placeholder is no evidence either way.
        ids = [str(i) for i in range(501, 507)]
        pri, _ = self.stage("one", *(row(a, "901") for a in ids), row("507", "901"), row("508", "901"))
        sec, _ = self.stage("two", *(row(a, "902") for a in ids), row("507", "0"), row("508", "BAD"), base=pri)
        stage, _ = self.stage("three", *(row(a, b) for a, b in zip(ids, ("", "0", " N/A ", "-", "00", "BAD"))), base=sec)
        result = audit(*inputs(stage))
        self.assertEqual([r["award_reference"] for r in result["leads"]], ids[:4])
        c = result["coverage"]
        self.assertEqual((c["assessed_awards"], c["ambiguous_awards"], c["unassessed_awards"]), (4, 3, 1))
        self.assertEqual((c["bound_awards"], c["invalid_bid_awards"], c["invalid_bid_rows"], c["missing_bid_rows"]), (8, 3, 3, 5))

    def test_within_digest_conflict_is_not_an_edition_vote_or_a_lead(self):
        pri, _ = self.stage("one", row("501", "10"), row("501", "11"),
                            row("502", "20"), row("0502", "21"), row("503", "30"), row("503", "030"))
        stage, _ = self.stage("two", row("502", "20"), row("503", "31"), base=pri)
        result = audit(*inputs(stage))
        self.assertEqual([r["award_reference"] for r in result["leads"]], ["503"])
        self.assertEqual(result["coverage"]["within_digest_conflict_awards"], 2)
        self.assertEqual(result["coverage"]["ambiguous_awards"], 2)
        self.assertEqual(len(result["leads"][0]["candidates"][0]["observations"]), 2)

    def test_alias_replay_preserves_anchors_but_is_not_a_second_file(self):
        pri, first = self.stage("first", row("00501", "00901"), row("502", "901"))
        alias, _ = self.fx.stage(pri, first, "alias", "2027Q1")
        result = audit(*inputs(alias))
        self.assertEqual((result["leads"], result["coverage"]["assessed_awards"]), ([], 0))
        self.assertEqual(result["coverage"]["unassessed_awards"], 2)
        stage, _ = self.stage("two", row("501", "902"), base=alias)
        result = audit(*inputs(stage))
        lead, = result["leads"]
        self.assertEqual(lead["award_reference"], "501")
        self.assertEqual(result["coverage"]["assessed_awards"], 1)
        self.assertEqual([(o["source_release"], o["source_sha256"], o["source_record_number"])
                          for o in lead["candidates"][0]["observations"]],
                         [(release, sha256(first), "1") for release in ("2026Q4", "2027Q1")])

    def test_receipt_attribution_requires_unique_exact_candidate_set_and_status(self):
        pri, _ = self.stage("one", row("9", "020"))
        sec, _ = self.stage("two", row("09", "2"), base=pri)
        stage, _ = self.stage("three", row("009", "10"), base=sec)
        events, editions, receipt = inputs(stage)
        matched = audit(events, editions, receipt)["leads"][0]
        self.assertEqual(matched["withholding_receipt"], "matched")
        self.assertEqual([r["bid_reference"] for r in matched["candidates"]], ["2", "10", "20"])
        valid, = receipt["withheld_award_links"]
        candidates = valid["candidate_tender_case_ids"]
        def with_rows(*rows):
            return {**receipt, "withheld_award_links": list(rows)}
        reversed_set = {**valid, "candidate_tender_case_ids": candidates[::-1]}
        self.assertEqual(audit(events, editions, with_rows(reversed_set))["leads"][0], matched)
        invalid_rows = [
            [], [valid, copy.deepcopy(valid)], [{**valid, "award_case_id": "philgeps:tender:9"}],
            [{**valid, "status": "invalid_source_value"}],
            *[[{**valid, "candidate_tender_case_ids": refs}] for refs in
              (candidates[:-1], candidates + ["philgeps:tender:21"], candidates + candidates[:1],
               ["philgeps:award:2", "philgeps:tender:10", "philgeps:tender:20"])]]
        for candidate in [None] + [with_rows(*rows) for rows in invalid_rows]:
            with self.subTest(receipt=candidate):
                self.assertEqual(audit(events, editions, candidate)["leads"], [{**matched, "withholding_receipt": "not_verified"}])

    def test_corrupt_manifest_anchors_id_bindings_and_aliases_rejected(self):
        pri, first = self.stage("first", row("00501", "00901"))
        stage, _ = self.fx.stage(pri, first, "alias", "2027Q1")
        rows, editions, _ = inputs(stage)
        idx = next(i for i,e in enumerate(rows) if e["source_release"] == "2027Q1")
        for field, value in (("source_record_number", "01"), ("source_record_number", "2"),
                ("source_sha256", "0"*64), ("observed_at", None),
                ("case_ids", {"award":"philgeps:award:901","tender":"philgeps:tender:501"})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                changed = copy.deepcopy(rows)
                changed[idx][field] = value
                audit(changed, editions)
        for key, value in (("buyer", "OTHER"), ("award_reference", "501"), ("bid_reference", "901"),
                           ("bid_reference", 901)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                changed = copy.deepcopy(rows)
                changed[idx]["values"][key] = value
                audit(changed, editions)
        for changed in (rows[:idx] + rows[idx+1:], rows + [rows[idx]]):
            with self.assertRaises(ValueError):
                audit(changed, editions)
        legacy = audit([r for r in rows if r["source_release"] == "2026Q3"],
                       [e for e in editions if e["release"] == "2026Q3"])
        self.assertEqual((legacy["status"], legacy["leads"], legacy["coverage"]["assessed_awards"]),
                         ("unavailable", [], 0))


if __name__ == "__main__":
    unittest.main()
