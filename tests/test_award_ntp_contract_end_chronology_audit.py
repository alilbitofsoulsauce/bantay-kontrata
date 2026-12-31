"""Synthetic same-row Award NTP vs contract end checks (never an actual work finding)."""
import copy
import csv
import json
from collections import Counter
import unittest

import test_refresh_official as staging
from award_ntp_contract_end_chronology_audit import audit_award_ntp_contract_end_chronology as audit
from award_contract_period_audit import audit_award_contract_periods
from award_ntp_chronology_audit import audit_award_ntp_chronology
from refresh_official import AWARD_FILE, COLUMNS, HEADER_ALIASES, LINE_FILE
from source_observations import OBSERVATIONS_FILE, sha256


D19, D20, D21, D22 = ("19/10/2026", "20/10/2026", "21/10/2026", "22/10/2026")
NTP, END, STATUS = "Notice to Proceed Date", "Contract End Date", "Award Notice Status"
PRIVATE = "UNRELATED_SYNTHETIC_NTP_CONTRACT_END_TITLE"


def record(ref, ntp, end, *, bid="900", status="Posted", **extra):
    row = staging.award_fields(bid, ref, "3100")
    row.update({NTP: ntp, END: end, STATUS: status,
                "Award Date": D19, "Contract Effectivity Date": D19,
                "Published Date(Award)": D22, "Award Title": PRIVATE,
                "Bid Notice Status": "Awarded"})
    row.update(extra)
    return row


def archive(root):
    official = root / "official"
    return ([json.loads(line) for line in (official / OBSERVATIONS_FILE).read_text(encoding="utf-8").splitlines()],
            staging.json_file(official / "provenance.json")["files"])


COMPLETE, INCOMPLETE = "complete_date_rows", "incomplete_date_rows"
NONPOSTED, UNLINKED = "nonposted_award_rows", "unlinked_award_rows"
UNUSABLE, UNATTESTED = "unusable_award_rows", "header_unattested_award_rows"


class AwardNtpContractEndChronologyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)
        cls.f = f
        cls.base = f.fixture_base()
        # A legacy projection may look reversed and Posted but never supplies
        # decoded, jointly recorded source cells.
        path = cls.base / "official" / LINE_FILE
        with path.open(encoding="utf-8", newline="") as source:
            legacy, = csv.DictReader(source)
        legacy.update(notice_to_proceed_date=D21, contract_end_date=D20, award_notice_status="Posted")
        staging.csv_file(path, legacy.keys(), [legacy])

        # Explicit row classifications are hand-labelled, not derived using
        # the production classifier or the normalized merged values.
        cls.a_rows = [
            (record("999", D21, D20, **{"Procuring Entity (PE)": "OTHER BUYER",
                                        "Award Title": "two\r\nphysical lines"}), None),
            (record(" 00501 ", "21/10/2026 8:05 AM", " 20/10/2026 ", bid=" 00501 "), COMPLETE),
            (record("501", D21, D20, bid="501"), COMPLETE),
            (record("502", D21, ""), INCOMPLETE),             # split pair in B
            (record("503", "21/10/2026 23:59", "21/10/2026 00:01"), COMPLETE),
            (record("504", D19, D20), COMPLETE),
            (record("505", D20, D20), COMPLETE),
            (record("506", "", D20, **{"Award Date": D22, "Contract Effectivity Date": D22}), INCOMPLETE),
            (record("507", D21, D20), COMPLETE),              # Cancel sibling in B
            (record("508", D21, D20, status="Cancel"), NONPOSTED),
            (record("509", D21, D20, status="Unknown"), NONPOSTED),
            (record("510", D21, D20, status="Posted "), NONPOSTED),
            (record("511", D21, D20), COMPLETE),              # competing partial NTP
            (record("512", D21, D20), COMPLETE),              # malformed explicit end
            (record("513", D21, D20), COMPLETE),              # conflicting complete pair
            (record("514", D21, D20), COMPLETE),              # missing-only partial in B
            (record("515", "2026-10-21", D20), INCOMPLETE),    # unsupported ISO lexeme
            (record("broken", D21, D20, bid="501"), UNUSABLE), # same-number Tender not an Award
            (record("516", D21, "", **{"Contract Effectivity Date": D19}), INCOMPLETE),
            (record("517", D21, D20), COMPLETE),              # missing bid on other row allowed
            (record("518", D21, D20, bid=""), UNLINKED),
            (record("519", D21, D20), COMPLETE),              # rival positive bid in B
            (record("520", D21, D20), COMPLETE),              # explicit malformed bid in B
            (record("521", D21, D20), COMPLETE),              # missing status on other row
            (record("522", D21, D20, status=""), NONPOSTED),
        ]
        cls.b_rows = [
            (record("502", "", D20), INCOMPLETE),
            (record("507", "", "", status="Cancel"), NONPOSTED),
            (record("511", D22, ""), INCOMPLETE),
            (record("512", "", "31/02/2026"), INCOMPLETE),
            (record("513", D21, D22), COMPLETE),
            (record("514", " - ", " n/A "), INCOMPLETE),
            (record("501", D21, D20, bid="000501"), COMPLETE),
            (record("517", D21, "", bid="0"), UNLINKED),
            (record("519", "", D20, bid="901"), INCOMPLETE),
            (record("520", "", "", bid="bad"), UNLINKED),
            (record("521", D21, "", status=""), NONPOSTED),
        ]
        cls.a = f.source("first-source.csv", *(row for row, _ in cls.a_rows))
        cls.b = f.source("second-source.csv", *(row for row, _ in cls.b_rows))
        cls.first, _ = f.stage(cls.base, cls.a, "first", "2026Q4")
        cls.stage, _ = f.stage(cls.first, cls.b, "second", "2027Q1")
        cls.alias, _ = f.stage(cls.stage, cls.a, "aliased-first", "2027Q2")

    def coverage(self, labels):
        c = Counter(label for _, label in labels if label is not None)
        decoded = sum(c.values())
        return {
            "source_rows": decoded + 1, "decoded_rows": decoded, "legacy_rows": 1,
            **{k: c[k] for k in (UNUSABLE, UNATTESTED, NONPOSTED, UNLINKED, INCOMPLETE, COMPLETE)},
            "bound_awards": 22, "ambiguous_awards": 7, "assessed_awards": 6, "unassessed_awards": 9,
            "header_unattested_awards": 0, "nonposted_awards": 6,
        }

    def citation(self, editions, release, digest, n, raw):
        meta, = [e for e in editions if e["release"] == release and e["source_sha256"] == digest]
        return {
            "source_release": release, "source_sha256": digest, "source_record_number": str(n),
            "observed_at": meta["observed_at"], "raw_award_reference": raw["Award Reference No."],
            "raw_bid_reference": raw["Bid Reference No."],
            "raw_award_notice_status": raw[STATUS],
            "raw_notice_to_proceed_date": raw[NTP], "raw_contract_end_date": raw[END],
        }

    def lead(self, award, bid, observations, ntp="2026-10-21", end="2026-10-20"):
        return {
            "case_id": "philgeps:award:" + award, "award_reference": award,
            "tender_case_id": "philgeps:tender:" + bid, "bid_reference": bid,
            "status": "recorded_ntp_after_contract_end", "notice_to_proceed_date": ntp,
            "contract_end_date": end, "observations": observations,
        }

    def test_actual_import_one_day_reversal_alias_and_scope_not_merged_or_same_number_tender(self):
        rows, editions = archive(self.stage)
        before = copy.deepcopy((rows, editions))
        report = audit(iter(rows), editions)
        self.assertEqual((rows, editions), before)
        self.assertEqual(report, audit(reversed(rows), editions[::-1]))
        self.assertEqual(set(report), {"schema_version", "status", "coverage", "leads"})
        self.assertEqual((report["schema_version"], report["status"]), (1, "assessed"))
        self.assertEqual(report["coverage"], self.coverage(self.a_rows + self.b_rows))

        def observe(release, original, n):
            inventory = self.a_rows if original == self.a else self.b_rows
            # Original source ordinals include the out-of-scope multiline row.
            return self.citation(editions, release, sha256(original), n, inventory[n - 1][0])
        # A same-date pair repeats across two distinct digests and two rows in
        # the first extract, but is still one typed Award. No derived raw dates.
        expected = [
            self.lead("501", "501", [observe("2026Q4", self.a, 2), observe("2026Q4", self.a, 3),
                                      observe("2027Q1", self.b, 7)]),
            self.lead("514", "900", [observe("2026Q4", self.a, 16)]),
            self.lead("517", "900", [observe("2026Q4", self.a, 20)]),
        ]
        self.assertEqual(report["leads"], expected)
        for prior in (audit_award_contract_periods, audit_award_ntp_chronology):
            self.assertNotIn("philgeps:award:501", [lead["case_id"] for lead in prior(rows, editions)["leads"]])
        with (self.stage / "official" / AWARD_FILE).open(encoding="utf-8", newline="") as source:
            merged = {r["award_reference"]: r for r in csv.DictReader(source)}
        self.assertEqual((merged["502"]["notice_to_proceed_date"], merged["502"]["contract_end_date"]),
                         ("2026-10-21", "2026-10-20"))
        self.assertNotIn("philgeps:award:502", [lead["case_id"] for lead in report["leads"]])
        self.assertTrue(any(r["case_ids"] == {"tender": "philgeps:tender:501"} for r in rows))
        self.assertNotIn(PRIVATE, json.dumps(report))
        self.assertNotIn("Fictional Supplier", json.dumps(report))

        alias_rows, alias_meta = archive(self.alias)
        replay = audit(alias_rows, alias_meta)
        self.assertEqual(replay["coverage"], self.coverage(self.a_rows + self.b_rows + self.a_rows))
        self.assertEqual([l["case_id"] for l in replay["leads"]], [l["case_id"] for l in expected])
        for lead, prior in zip(replay["leads"], expected):
            extra = [self.citation(alias_meta, "2027Q2", sha256(self.a), int(o["source_record_number"]),
                                   self.a_rows[int(o["source_record_number"]) - 1][0])
                     for o in prior["observations"] if o["source_release"] == "2026Q4"]
            self.assertEqual(lead, {**prior, "observations": prior["observations"] + extra})
        self.assertEqual(replay, audit(alias_rows[::-1], alias_meta[::-1]))

    def test_strict_local_day_placeholders_same_day_clocks_and_leap_day(self):
        # Invalid explicit dates on a sibling row veto a complete pair, even
        # if the permissive importer recovers a calendar prefix. Missing
        # placeholders do not fill gaps and do not contradict a valid pair.
        invalid = ("31/02/2026", D21 + " revised", D21 + " 24:00", D21 + " 12:03:61",
                   "2026-10-21", "21/10/2026 00:30 AM", "２１/１０/２０２６", "0")
        rows = [record("701", "01/03/2024", "29/02/2024"),
                record("702", "29/02/2025", D20),
                record("703", "  n/a  ", D20),
                record("704", "21/10/2026 11:59 PM", "21/10/2026 00:01")]
        for i, raw in enumerate(invalid, 710):
            rows.extend([record(str(i), D21, D20),
                         record(str(i), raw, "") if i % 2 == 0 else record(str(i), "", raw)])
        for blank in ("", "NULL", "-", "n/a", "na"):
            rows.append(record("701", blank, ""))
        source = self.f.source("strict-dates.csv", *rows)
        staged, _ = self.f.stage(self.base, source, "strict-dates")
        result = audit(*archive(staged))
        self.assertEqual(result["status"], "assessed")
        c = result["coverage"]
        self.assertEqual((c["bound_awards"], c["assessed_awards"], c["ambiguous_awards"], c["unassessed_awards"]),
                         (12, 2, 9, 1))
        lead, = result["leads"]
        self.assertEqual((lead["award_reference"], lead["notice_to_proceed_date"], lead["contract_end_date"]),
                         ("701", "2024-03-01", "2024-02-29"))
        self.assertEqual(len(lead["observations"]), 1)

    def test_header_proof_known_alias_and_missing_optional_vs_extra_unattested_rows(self):
        headings = [HEADER_ALIASES.get(k, k) for k in COLUMNS if k != "Calendar Type"]
        ordinary = record("901", D21, D20)
        aliased = {HEADER_ALIASES.get(k, k): v for k, v in ordinary.items() if k != "Calendar Type"}
        first = staging.csv_file(self.f.root / "known-headers.csv", headings, [aliased])
        known, _ = self.f.stage(self.base, first, "known-layout", "2026Q4")
        rows, meta = archive(known)
        good = audit(rows, meta)
        self.assertEqual([x["award_reference"] for x in good["leads"]], ["901"])
        entry, = [m for m in meta if m["source_sha256"] == sha256(first)]
        self.assertEqual(entry["raw_field_count"], len(COLUMNS) - 1)
        self.assertEqual(entry["unavailable_optional_fields"], ["calendar_type"])
        extra_heading = "Contract End Date (Alternate)"
        extra = staging.csv_file(self.f.root / "unaccounted-heading.csv", [*COLUMNS, extra_heading],
                                 [{**ordinary, extra_heading: D22},
                                  {**record("902", D21, D20), extra_heading: D22}])
        mixed, _ = self.f.stage(known, extra, "unattested-layout", "2027Q1")
        result = audit(*archive(mixed))
        self.assertEqual((result["status"], result["leads"]), ("unavailable", []))
        c = result["coverage"]
        self.assertEqual((c["header_unattested_award_rows"], c["header_unattested_awards"],
                          c["assessed_awards"], c["unassessed_awards"], c["ambiguous_awards"]), (2, 2, 0, 2, 0))

        # A missing attestation on one alias cannot be reconstructed using a
        # different alias. The entire exact raw digest's rows are unattested.
        replayed, _ = self.f.stage(known, first, "known-alias", "2027Q2")
        alias_rows, alias_meta = archive(replayed)
        for key in ("raw_field_count", "unavailable_optional_fields"):
            altered = copy.deepcopy(alias_meta)
            replay, = [m for m in altered if m["release"] == "2027Q2"]
            replay.pop(key)
            withheld = audit(alias_rows, altered)
            self.assertEqual((withheld["status"], withheld["leads"]), ("unavailable", []))
            self.assertEqual((withheld["coverage"]["header_unattested_award_rows"],
                              withheld["coverage"]["header_unattested_awards"]), (2, 1))
        altered_rows = copy.deepcopy(rows)
        event, = [e for e in altered_rows if e["source_sha256"] == sha256(first)]
        event["values"]["calendar_type"] = "Impossible cell under absent heading"
        with self.assertRaises(ValueError):
            audit(altered_rows, meta)

    def test_corrupt_alias_digest_cells_case_ids_and_header_metadata_are_not_assessed_zero(self):
        rows, editions = archive(self.alias)
        index = next(i for i, row in enumerate(rows) if row["source_release"] == "2027Q2"
                     and row["source_record_number"] == "2")
        for path, value in (
            (("source_record_number",), "02"), (("source_record_number",), "999"),
            (("source_record_number",), "1"), (("source_sha256",), "f" * 64),
            (("source_release",), "2027Q3"), (("observed_at",), "2040-01-01T00:00:00Z"),
            (("value_origin",), "legacy_csv_projection"),
            (("case_ids", "award"), "philgeps:tender:501"),
            (("case_ids", "tender"), "philgeps:tender:502"),
            (("values", "buyer"), "OTHER BUYER"),
            (("values", "award_reference"), "501"), (("values", "bid_reference"), "501"),
            (("values", "award_notice_status"), "Cancel"),
            (("values", "notice_to_proceed_date"), D21), (("values", "contract_end_date"), D20),
            (("values", "award_title"), "Different synthetic literal"),
            (("publication_dates", "published_date"), "2099-01-01"),
        ):
            with self.subTest(field=path):
                changed = copy.deepcopy(rows)
                target = changed[index]
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                with self.assertRaises(ValueError):
                    audit(changed, editions)
        for changed in (rows[:index] + rows[index + 1:], rows + [rows[index]]):
            with self.assertRaises(ValueError):
                audit(changed, editions)
        for name, value in (
            ("raw_field_count", len(COLUMNS) + 1), ("raw_field_count", True),
            ("unavailable_optional_fields", ["notice_to_proceed_date"]),
            ("unavailable_optional_fields", ["calendar_type", "calendar_type"]),
        ):
            with self.subTest(metadata=name, value=value):
                altered = copy.deepcopy(editions)
                replay, = [e for e in altered if e["release"] == "2027Q2"]
                replay[name] = value
                with self.assertRaises(ValueError):
                    audit(rows, altered)
        altered = copy.deepcopy(editions)
        replay, = [e for e in altered if e["release"] == "2027Q2"]
        replay["count"]["national_records"] += 1
        with self.assertRaises(ValueError):
            audit(rows, altered)

    def test_unknown_missing_status_or_bid_does_not_mean_clear_or_chosen_current_status(self):
        rows = [record("990", D21, D20, status="Cancel"),
                record("991", D21, D20, status=""),
                record("992", D21, D20, status="posted"),
                record("993", D21, D20, bid=""),
                record("994", D21, ""), record("994", "", D20),
                record("995", D21, D20), record("995", "", "", status=""),
                record("996", D21, D20), record("996", "", "", status="Cancel")]
        staged, _ = self.f.stage(self.base, self.f.source("unknown-only.csv", *rows), "unknown-only")
        doc = audit(*archive(staged))
        self.assertEqual((doc["status"], doc["leads"]), ("unavailable", []))
        c = doc["coverage"]
        self.assertEqual((c["bound_awards"], c["assessed_awards"], c["ambiguous_awards"],
                          c["unassessed_awards"], c["nonposted_awards"]), (7, 0, 1, 6, 5))
        staged, _ = self.f.stage(staged, self.f.source("one-equal.csv", record("997", D20, D20)), "one-equal", "2027Q1")
        doc = audit(*archive(staged))
        self.assertEqual((doc["status"], doc["coverage"]["assessed_awards"], doc["leads"]), ("assessed", 1, []))


if __name__ == "__main__":
    unittest.main()
