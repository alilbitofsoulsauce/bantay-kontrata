"""Recorded awardee-name text is compared only on the same award in distinct decoded files."""
import copy
import unittest

from awardee_name_conflict_audit import audit_awardee_name_conflicts as audit
from refresh_official import BUYER, COLUMNS


STAMP = "2026-10-30T12:00:00Z"
PRIVATE = "PRIVATE UNRELATED TITLE"


def bundle(*datasets):
    """Each dataset has (release, digest character, [(raw award, raw awardee, raw bid)])."""
    events, editions = [], []
    for release, char, rows in datasets:
        digest = char * 64
        editions.append(dict(release=release, source_sha256=digest, observed_at=STAMP,
                             value_origin="decoded_source_cells",
                             count=dict(national_records=len(rows) + 3, tagum_line_item_rows=len(rows))))
        for n, (award, name, bid) in enumerate(rows, 2):
            values = dict.fromkeys(COLUMNS.values(), "")
            values.update(buyer=BUYER, award_reference=award, awardee=name, bid_reference=bid,
                          award_title=PRIVATE, account_code=PRIVATE)
            ids = {}
            for kind, raw in (("award", award), ("tender", bid)):
                token = raw.strip()
                if token.isascii() and token.isdecimal() and token.lstrip("0"):
                    ids[kind] = "philgeps:" + kind + ":" + token.lstrip("0")
            events.append(dict(source_release=release, source_sha256=digest, source_record_number=str(n),
                               observed_at=STAMP, value_origin="decoded_source_cells",
                               case_ids=ids, values=values, publication_dates={}))
    return events, editions


class AwardeeNameConflictTests(unittest.TestCase):
    def test_exact_award_and_locators_aliases_legacy_and_sibling_lots(self):
        # The two awards belong to the same bid. Neither the bid nor its other award's
        # payee is a substitute for this award. An identically numbered bid also exists.
        a = [(" 007 ", "  CaFe\u0301, Works. ", "7"), ("7", "CAFÉ\u00a0WORKS", "007"),
             ("11", "SYNTHETIC OTHER LOT", "7"), ("", "SYNTHETIC TENDER-ONLY", "7")]
        b = [("07", "North–East, Inc.", "007"), ("0011", "Synthetic Other Lot.", "7")]
        rows, editions = bundle(("2026Q4", "a", a), ("2026Q4", "b", b), ("2027Q1", "a", a))
        legacy = dict(release="2026Q3", source_sha256="f"*64, count={"tagum_line_item_rows": 1})
        editions.append(legacy)
        rows.append(dict(source_release="2026Q3", source_sha256="f"*64, source_record_number="1",
                         observed_at=None, value_origin="legacy_csv_projection",
                         case_ids={"award": "philgeps:award:7"}, values={"awardee": "Legacy Name"}))
        before = copy.deepcopy((rows, editions))
        doc = audit(iter(rows), editions)
        self.assertEqual(doc, audit(reversed(rows), list(reversed(editions))))
        self.assertEqual((rows, editions), before)
        self.assertEqual((doc["schema_version"], doc["status"]), (1, "assessed"))
        self.assertEqual(doc["coverage"], dict(source_rows=11, decoded_rows=10, legacy_rows=1,
                         unusable_award_rows=2, bound_awards=2, ambiguous_awards=0,
                         assessed_awards=2, unassessed_awards=0))
        lead, = doc["leads"]
        self.assertEqual(set(lead), {"case_id", "field", "status", "comparison_keys", "observations"})
        self.assertEqual((lead["case_id"], lead["field"], lead["status"], lead["comparison_keys"]),
                         ("philgeps:award:7", "awardee", "recorded_awardee_name_disagreement",
                          ["café works", "north–east inc"]))
        wanted = []
        for rel, char, records, key in (("2026Q4", "a", a[:2], "café works"),
                                        ("2026Q4", "b", b[:1], "north–east inc"),
                                        ("2027Q1", "a", a[:2], "café works")):
            for n, (ref, name, _) in enumerate(records, 2):
                wanted.append(dict(source_release=rel, source_sha256=char*64,
                                   source_record_number=str(n), observed_at=STAMP,
                                   raw_award_reference=ref, raw_awardee=name, comparison_key=key))
        self.assertCountEqual(lead["observations"], wanted)
        for other in (PRIVATE, "SYNTHETIC OTHER LOT", "SYNTHETIC TENDER-ONLY", "Legacy Name"):
            self.assertNotIn(other, str(doc))

    def test_name_policy_collapses_formatting_not_substantive_text(self):
        triples = [
            ("1", "Straße Co.", "STRASSE,\tCO"), ("2", "Cafe\u0301", "CAFÉ"),
            ("3", "A.B", "A B"), ("4", "A.B", "AB"), ("5", "Café", "Cafe"),
            ("10", "A-B", "A B"), ("11", "A & B", "A and B"),
            ("12", "A Ltd.", "A Limited"), ("20", "West North", "North West"),
            ("22", "N.A. Industries", "N A"), ("23", "T.B.D. Group", "T B D"),
            ("21", "Ｎame", "Name"),  # No NFKC folding of a full-width letter.
        ]
        a = [(award, first, "800") for award, first, _ in triples]
        b = [(award, second, "800") for award, _, second in triples]
        doc = audit(*bundle(("2026Q1", "a", a), ("2026Q2", "b", b)))
        self.assertEqual((doc["status"], doc["coverage"]["assessed_awards"]), ("assessed", len(triples)))
        self.assertEqual([x["case_id"] for x in doc["leads"]],
                         ["philgeps:award:" + str(n) for n in (4, 5, 10, 11, 12, 20, 21, 22, 23)])

    def test_missing_unsupported_and_within_file_disagreement_partition(self):
        blanks = ("", "  n/A  ", "NULL", "-", "none", "not applicable", "Not Available",
                  "NOT AWARDED", "not yet awarded", "PENDING", "unknown", "TBD", "to be determined",
                  "N.A.", "t. b. d.", " N / A ")
        invalid = ("123", "!!!", "Ltd\u200bCo", "Lab\x00Co", "Name\u202e", "\u0301")
        # Each placeholder is ignored even when two independent usable names disagree.
        a = [(str(i), "Amber", "800") for i in range(1, len(blanks)+len(invalid)+2)]
        b = [(ident, "Blue", bid) for ident, _, bid in a]
        c = [(str(i), raw, "800") for i, raw in enumerate(blanks + invalid, 1)]
        conflicted = a[-1][0]
        a.append((conflicted, "Green", "800"))  # Different keys within a single file.
        a.extend([("80", "pending", "800"), ("81", "Birch", "800")])
        b.extend([("80", "unknown", "800"), ("81", "", "800")])
        doc = audit(*bundle(("2026Q1", "a", a), ("2026Q2", "b", b), ("2026Q3", "c", c)))
        cov = doc["coverage"]
        self.assertEqual((cov["bound_awards"], cov["assessed_awards"], cov["ambiguous_awards"],
                          cov["unassessed_awards"]), (len(blanks)+len(invalid)+3, len(blanks), len(invalid)+1, 2))
        self.assertEqual([r["case_id"] for r in doc["leads"]],
                         ["philgeps:award:" + str(i) for i in range(1, len(blanks)+1)])
        for lead in doc["leads"]:
            self.assertCountEqual([o["raw_awardee"] for o in lead["observations"]], ["Amber", "Blue"])

    def test_distinct_digest_gate_and_assessed_zero_leads(self):
        a = ("2026Q1", "a", [("92", "Name", "800")])
        alias = ("2026Q2", "a", a[2])
        same = ("2026Q3", "b", [("92", "Name.", "800")])
        for groups, status, assessed in (((a, alias), "unavailable", 0), ((a, alias, same), "assessed", 1)):
            with self.subTest(status=status):
                doc = audit(*bundle(*groups))
                self.assertEqual((doc["status"], doc["coverage"]["assessed_awards"], doc["leads"]),
                                 (status, assessed, []))

    def test_malformed_source_identity_and_inconsistent_alias_fail_closed(self):
        row = [("7", "North", "8")]
        events, editions = bundle(("2026Q1", "a", row), ("2026Q2", "a", row))
        for path, value in [
            (("source_record_number",), "02"), (("source_record_number",), "5"),
            (("source_record_number",), "3"),  # Same digest but different row coverage.
            (("source_release",), "2026Q8"), (("source_sha256",), "f"*64),
            (("observed_at",), None), (("value_origin",), "legacy_csv_projection"),
            (("case_ids", "award"), "philgeps:tender:7"), (("case_ids", "tender"), "philgeps:tender:9"),
            (("values", "buyer"), "OTHER BUYER"), (("values", "awardee"), None),
            (("values", "awardee"), "North."),  # Normalized agreement cannot repair damaged raw aliases.
            (("values", "award_reference"), "07"), (("values", "bid_reference"), "08"),
        ]:
            changed = copy.deepcopy(events)
            obj = changed[-1]
            for key in path[:-1]:
                obj = obj[key]
            obj[path[-1]] = value
            with self.subTest(path=path, value=value), self.assertRaises(ValueError):
                audit(changed, editions)
        for bad in (events[:-1], events + [events[-1]]):
            with self.assertRaises(ValueError):
                audit(bad, editions)
