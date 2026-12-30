"""A publication-day discrepancy belongs to one exact decoded Award, never its Tender."""
import copy
import csv
import json
import unittest

import test_refresh_official as staging
from award_publication_chronology_audit import audit_award_publication_chronology as audit
from refresh_official import AWARD_FILE, COLUMNS, LINE_FILE
from source_observations import OBSERVATIONS_FILE, sha256


AWARD = "Award Date"
PUB = "Published Date(Award)"
D10, D11, D19, D20 = ("10/10/2026", "11/10/2026", "19/10/2026", "20/10/2026")
# Deliberate role collision: Tender 503 has three different Awards (501, 502, 503).
BID = "503"


def row(award, day, published, **changes):
    result = staging.award_fields(BID, award, "100")
    result.update({AWARD: day, PUB: published, "Published Date": D10,
                   "Notice to Proceed Date": D10, "Contract Effectivity Date": D10,
                   "Award Title": "not part of the comparison"})
    result.update(changes)
    return result


def stage_inputs(stage):
    official = stage / "official"
    with (official / OBSERVATIONS_FILE).open(encoding="utf-8") as handle:
        events = [json.loads(line) for line in handle]
    return events, staging.json_file(official / "provenance.json")["files"]


class AwardPublicationChronologyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.fx, cls.base = fx, fx.fixture_base()

        legacy_path = cls.base / "official" / LINE_FILE
        with legacy_path.open(encoding="utf-8", newline="") as fh:
            legacy, = csv.DictReader(fh)
        legacy["award_published_date"] = D19  # Earlier than its existing 21 Oct award day.
        staging.csv_file(legacy_path, legacy, [legacy])

        cls.a = fx.source(
            "publication-a.csv",
            row("900", D20, D19, **{"Procuring Entity (PE)": "OTHER BUYER", "Award Title": "two\r\nlines"}),
            row("501", D10, D11), row("502", D20, ""),
            row(" 00503 ", "20/10/2026 12:05 AM", " 19/10/2026 23:59:59 "),
            row("503", D20, D19),
            row("504", D20, ""), row("505", "20/10/2026 11:59 PM", "20/10/2026 00:01"),
            row("506", D20, D19), row("507", D20, D19), row("508", D20, D19),
            row("509", "", ""), row("not-an-award", D20, D19),
            row("510", D20, D19), row("511", "", D19),
        )
        b = fx.source("publication-b.csv", row("504", "", D19), row("506", D10, D19),
                      row("507", "", D11), row("508", "31/02/2026", D19),
                      row("510", D20, " n/A "), row("511", D20, ""))
        first, _ = fx.stage(cls.base, cls.a, "first", "2026Q4")
        cls.staged, _ = fx.stage(first, b, "two", "2027Q1")
        cls.alias, _ = fx.stage(cls.staged, cls.a, "again", "2027Q2")

    def test_only_jointly_recorded_days_on_the_same_award_qualify(self):
        # The projected award table fills a pair for both 504 and 511 although
        # neither original row contains both dates. It cannot supply audit evidence.
        with (self.staged / "official" / AWARD_FILE).open(encoding="utf-8", newline="") as fh:
            projected = {r["award_reference"]: (r["award_date"], r["award_published_date"])
                         for r in csv.DictReader(fh)}
        self.assertEqual(projected["503"], ("2026-10-20", "2026-10-19"))
        for split in ("504", "511"):
            self.assertEqual(projected[split], projected["503"])
        events, editions = stage_inputs(self.staged)
        before = copy.deepcopy((events, editions))
        doc = audit(iter(events), editions)
        self.assertEqual((events, editions), before)
        self.assertEqual(doc, audit(reversed(events), editions[::-1]))
        self.assertEqual((doc["schema_version"], doc["status"]), (1, "assessed"))
        self.assertEqual(doc["coverage"], dict(
            source_rows=20, decoded_rows=19, legacy_rows=1, unusable_award_rows=1,
            complete_date_rows=9, incomplete_date_rows=9, header_unattested_award_rows=0,
            header_unattested_awards=0, bound_awards=11, assessed_awards=4,
            ambiguous_awards=3, unassessed_awards=4))
        self.assertEqual([lead["award_reference"] for lead in doc["leads"]], ["503", "510"])

        digest = sha256(self.a)
        stamp = next(e["observed_at"] for e in editions if e["source_sha256"] == digest)
        def citation(n, ref, day, pub):
            return dict(source_release="2026Q4", source_sha256=digest, source_record_number=n,
                        observed_at=stamp, raw_award_reference=ref, raw_award_date=day,
                        raw_award_published_date=pub)
        for lead, award, obs in zip(doc["leads"], ("503", "510"), (
                [citation("4", " 00503 ", "20/10/2026 12:05 AM", " 19/10/2026 23:59:59 "),
                 citation("5", "503", D20, D19)], [citation("13", "510", D20, D19)])):
            self.assertEqual(lead, dict(
                case_id="philgeps:award:" + award, award_reference=award,
                status="recorded_award_publication_before_award", award_date="2026-10-20",
                award_published_date="2026-10-19", observations=obs))
        for other_text in ("not part of the comparison", "Fictional Supplier", "philgeps:tender:503"):
            self.assertNotIn(other_text, json.dumps(doc))

    def test_other_date_roles_do_not_supply_missing_days(self):
        # Neither Tender Published Date, NTP/effectivity dates nor the import
        # time supplies an absent Award publication day (or Award Date).
        rows = [row("701", D20, ""), row("702", "", D19), row("703", D10, D11),
                row("704", D20, D20), row("705", D20, "", **{"Published Date": D19})]
        stage, _ = self.fx.stage(self.base, self.fx.source("roles.csv", *rows), "role-stage")
        doc = audit(*stage_inputs(stage))
        self.assertEqual((doc["status"], doc["leads"], doc["coverage"]["assessed_awards"],
                          doc["coverage"]["unassessed_awards"]), ("assessed", [], 2, 3))

    def test_unmapped_headings_in_either_order_withhold_affected_award_only(self):
        # Intake retains the field count but not arbitrary extra header names.
        # A canonical publication cell plus an unretained competing column
        # cannot prove an unambiguous role, even on an otherwise intact row.
        known = self.fx.source("known.csv", row("710", D20, D19), row("711", D20, D19))
        trusted, _ = self.fx.stage(self.base, known, "known")
        for i, (extra, position) in enumerate((("Publish Date(Award)", "before"),
                                                ("Publish Date(Award)", "after"),
                                                ("Last Updated", "after"))):
            with self.subTest(extra=extra, position=position):
                fields = list(COLUMNS)
                fields.insert(fields.index(PUB) + (position == "after"), extra)
                source = staging.csv_file(self.fx.root / f"extra-{i}.csv", fields, [
                    {**row("710", D20, D19), extra: D20}, {**row("712", D20, D19), extra: D20}])
                mixed, _ = self.fx.stage(trusted, source, f"mixed-{i}", "2027Q1")
                events, editions = stage_inputs(mixed)
                self.assertEqual(next(e["raw_field_count"] for e in editions
                                      if e["source_sha256"] == sha256(source)), len(COLUMNS) + 1)
                doc = audit(events, editions)
                self.assertEqual([l["award_reference"] for l in doc["leads"]], ["711"])
                c = doc["coverage"]
                self.assertEqual((c["assessed_awards"], c["ambiguous_awards"], c["unassessed_awards"],
                                  c["header_unattested_awards"], c["header_unattested_award_rows"]),
                                 (1, 0, 2, 2, 2))
                self.assertEqual(c["decoded_rows"], c["unusable_award_rows"] + c["complete_date_rows"]
                                 + c["incomplete_date_rows"] + c["header_unattested_award_rows"])

    def test_real_absent_optional_column_remains_assessable_but_missing_attestation_does_not(self):
        fields = [h for h in COLUMNS if h != "Calendar Type"]
        src = staging.csv_file(self.fx.root / "optional.csv", fields, [row("713", D20, D19)])
        stage, _ = self.fx.stage(self.base, src, "optional")
        rows, eds = stage_inputs(stage)
        i = next(i for i, e in enumerate(eds) if e["source_sha256"] == sha256(src))
        self.assertEqual((eds[i]["raw_field_count"], eds[i]["unavailable_optional_fields"]),
                         (len(COLUMNS)-1, ["calendar_type"]))
        self.assertEqual([l["award_reference"] for l in audit(rows, eds)["leads"]], ["713"])
        for missing in ("raw_field_count", "unavailable_optional_fields"):
            with self.subTest(missing=missing):
                ed = copy.deepcopy(eds)
                del ed[i][missing]
                doc = audit(rows, ed)
                self.assertEqual((doc["leads"], doc["status"], doc["coverage"]["header_unattested_awards"],
                                  doc["coverage"]["header_unattested_award_rows"]),
                                 ([], "unavailable", 1, 1))
        for value in (True, None, 0, -1, "40", len(COLUMNS)-2):
            with self.subTest(raw_field_count=value):
                ed = copy.deepcopy(eds)
                ed[i]["raw_field_count"] = value
                with self.assertRaises(ValueError):
                    audit(rows, ed)

    def test_publication_projections_checked_for_integrity_not_borrowed_as_raw_evidence(self):
        rows, eds = stage_inputs(self.staged)
        for field in ("published_date", "award_published_date"):
            for mutation in ("delete", "wrong-day", "different-type", "extra"):
                with self.subTest(field=field, mutation=mutation):
                    bad = copy.deepcopy(rows)
                    r = next(e for e in bad if e["source_release"] == "2026Q4"
                             and e["source_record_number"] == "4")
                    if mutation == "delete":
                        del r["publication_dates"][field]
                    elif mutation == "extra":
                        r["publication_dates"]["last_updated"] = "2026-10-10"
                    else:
                        r["publication_dates"][field] = "2026-09-01" if mutation == "wrong-day" else 0
                    with self.assertRaises(ValueError):
                        audit(bad, eds)

    def test_required_header_not_guessed_and_duplicate_heading_rejected_at_intake(self):
        for label, heading in (("alternate", "Publish Date(Award)"),
                               ("unrelated", "Last Updated"), ("missing", None),
                               ("duplicate", PUB)):
            with self.subTest(label=label):
                header = [h for h in COLUMNS if h != PUB]
                if heading is not None:
                    header += [heading] * (2 if label == "duplicate" else 1)
                sample = row("503", D20, D19)
                source = self.fx.root / ("bad-header-" + label + ".csv")
                with source.open("w", encoding="utf-8", newline="") as handle:
                    writer = csv.writer(handle)
                    writer.writerow(header)
                    writer.writerow([D19 if h == heading else sample.get(h, "") for h in header])
                with self.assertRaisesRegex(ValueError, "repeated column names|missing a required column"):
                    self.fx.stage(self.base, source, "bad-" + label)

    def test_missing_and_malformed_are_distinct_even_on_partial_rows(self):
        markers = ("", " n/A ", "NULL", "na", "-")
        bad = ("31/02/2026", D19 + " revised", D19 + " 24:00", D19 + " 9:01:60",
               D19 + " 00:30 AM", "2026-10-19", "１９/１０/２０２６", "pending")
        missing = self.fx.source("markers.csv", *(row(str(800+i), D20, m) for i, m in enumerate(markers)))
        stage, _ = self.fx.stage(self.base, missing, "markers")
        doc = audit(*stage_inputs(stage))
        self.assertEqual((doc["status"], doc["leads"], doc["coverage"]["ambiguous_awards"],
                          doc["coverage"]["unassessed_awards"]), ("unavailable", [], 0, len(markers)))
        rows = [row(str(800+i), D20, D19) for i in range(len(markers))]
        for i, value in enumerate(bad):
            ref = str(820+i)
            rows.extend([row(ref, D20, D19), row(ref, "", value) if i % 2 else row(ref, value, "")])
        mixed = self.fx.source("explicit.csv", *rows)
        staged, _ = self.fx.stage(stage, mixed, "explicit", "2027Q1")
        doc = audit(*stage_inputs(staged))
        self.assertEqual((doc["coverage"]["assessed_awards"], doc["coverage"]["ambiguous_awards"],
                          doc["coverage"]["unassessed_awards"]), (len(markers), len(bad), 0))
        self.assertEqual([(r["award_reference"], len(r["observations"])) for r in doc["leads"]],
                         [(str(800+i), 1) for i in range(len(markers))])

    def test_relabelled_file_adds_anchors_not_independent_cases(self):
        doc = audit(*stage_inputs(self.alias))
        old = audit(*stage_inputs(self.staged))
        self.assertEqual(doc["coverage"]["decoded_rows"], old["coverage"]["decoded_rows"] + 13)
        for field in ("bound_awards", "assessed_awards", "ambiguous_awards", "unassessed_awards"):
            self.assertEqual(doc["coverage"][field], old["coverage"][field])
        self.assertEqual([l["award_reference"] for l in doc["leads"]], ["503", "510"])
        for lead, numbers in zip(doc["leads"], (("4", "5"), ("13",))):
            self.assertEqual([(r["source_release"], r["source_sha256"], r["source_record_number"])
                              for r in lead["observations"]],
                             [(rel, sha256(self.a), n) for rel in ("2026Q4", "2027Q2") for n in numbers])

    def test_damaged_anchors_and_conflicting_alias_cells_reject_the_report(self):
        events, editions = stage_inputs(self.alias)
        i = next(i for i, r in enumerate(events) if r["source_release"] == "2027Q2"
                 and r["source_record_number"] == "4")
        for path, value in (
                (("source_record_number",), "04"), (("source_record_number",), "999"),
                (("source_record_number",), "1"), (("source_sha256",), "f"*64),
                (("observed_at",), "2038-01-01T00:00:00Z"), (("value_origin",), "legacy_csv_projection"),
                (("case_ids", "award"), "philgeps:tender:503"), (("case_ids", "tender"), "philgeps:tender:501"),
                (("values", "buyer"), "OTHER BUYER"), (("values", "bid_reference"), "0503"),
                (("values", "award_reference"), "503"), (("values", "award_date"), D20),
                (("values", "award_published_date"), D19), (("values", "award_published_date"), None)):
            with self.subTest(path=path, value=value):
                damaged = copy.deepcopy(events)
                where = damaged[i] if len(path) == 1 else damaged[i][path[0]]
                where[path[-1]] = value
                with self.assertRaises(ValueError):
                    audit(damaged, editions)
        for damaged in (events[:i] + events[i+1:], events + [events[i]]):
            with self.assertRaises(ValueError):
                audit(damaged, editions)

    def test_same_digest_alias_cannot_supply_missing_attestation(self):
        source = self.fx.source("alias-proof.csv", row("714", D20, D19))
        first, _ = self.fx.stage(self.base, source, "alias-proof-first")
        staged, _ = self.fx.stage(first, source, "alias-proof-second", "2027Q1")
        rows, eds = stage_inputs(staged)
        lead, = audit(rows, eds)["leads"]
        self.assertEqual((lead["award_reference"], len(lead["observations"])), ("714", 2))
        for missing_field in ("raw_field_count", "unavailable_optional_fields"):
            for rel in ("2026Q4", "2027Q1"):
                with self.subTest(field=missing_field, release=rel):
                    bad = copy.deepcopy(eds)
                    del next(e for e in bad if e["release"] == rel)[missing_field]
                    for order in (bad, bad[::-1]):
                        doc = audit(rows, order)
                        self.assertEqual((doc["leads"], doc["status"], doc["coverage"]["unassessed_awards"],
                                          doc["coverage"]["header_unattested_award_rows"]),
                                         ([], "unavailable", 1, 2))
        bad = copy.deepcopy(eds)
        next(e for e in bad if e["release"] == "2027Q1")["raw_field_count"] += 1
        with self.assertRaises(ValueError):
            audit(rows, bad)

    def test_damaged_edition_declarations_never_mean_assessed_zero(self):
        events, editions = stage_inputs(self.alias)
        for field, value in (("national_records", 15), ("tagum_line_item_rows", True),
                             ("unavailable_optional_fields", ["award_published_date"]),
                             ("unavailable_optional_fields", ["solicitation_number"]),
                             ("unavailable_optional_fields", ["solicitation_number"]*2)):
            with self.subTest(field=field, value=value):
                damaged = copy.deepcopy(editions)
                alias = next(e for e in damaged if e["release"] == "2027Q2")
                target = alias if field == "unavailable_optional_fields" else alias["count"]
                target[field] = value
                with self.assertRaises(ValueError):
                    audit(events, damaged)
