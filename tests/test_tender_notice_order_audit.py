"""Check tender chronology on decoded synthetic source rows, not scoring projections."""
import copy
import json
import unittest

import test_refresh_official as staging
from integration import BUYER
from source_observations import EXCLUSIONS_FILE, OBSERVATIONS_FILE, sha256
from tender_notice_order_audit import audit_tender_notice_order


DAY = "20/10/2026"
AM = DAY + " 09:00"
PM = DAY + " 15:00"
STAMP = "2026-11-02T10:15:00Z"
SENTINEL = "Unrelated synthetic tender title"


def edition(digit, n, release="2026Q4", origin="decoded_source_cells"):
    return {"release": release, "source_sha256": digit * 64, "value_origin": origin,
            "observed_at": STAMP if origin == "decoded_source_cells" else None,
            "count": {"tagum_line_item_rows": n, "national_records": n}}


def row(meta, number, bid, pub, close):
    ref = bid.strip().lstrip("0") if bid.strip().isascii() and bid.strip().isdecimal() else ""
    return {"source_release": meta["release"], "source_sha256": meta["source_sha256"],
            "source_record_number": str(number), "observed_at": meta["observed_at"],
            "value_origin": meta["value_origin"],
            "case_ids": {"tender": "philgeps:tender:" + ref} if ref else {"award": "philgeps:award:101"},
            "values": {"buyer": BUYER, "bid_reference": bid, "published_date": pub,
                       "closing_date": close, "notice_title": SENTINEL}}


def single(pub, close):
    meta = edition("a", 1)
    return audit_tender_notice_order([row(meta, 1, "101", pub, close)], [meta])


class TenderNoticeOrderAuditTests(unittest.TestCase):
    def test_real_staged_writer_same_exclusion_three_different_source_orders(self):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        def tender(bid, pub, close):
            return staging.source_fields(bid, **{"Published Date": pub, "Closing Date": close,
                                                  "Notice Title": SENTINEL})
        raw_pub, raw_close = " 20/10/2026 3:00 PM ", "20/10/2026 9:00 AM"
        sample = fx.source("order.csv",
                           staging.source_fields("500", **{"Procuring Entity (PE)": "OTHER BUYER",
                                                            "Notice Title": "two\nlines"}),
                           tender("00101", raw_pub, raw_close), tender("102", AM, PM),
                           tender("103", DAY, PM))
        stage, _ = fx.stage(fx.fixture_base(), sample, "staged")
        official = stage / "official"
        with (official / OBSERVATIONS_FILE).open(encoding="utf-8") as handle:
            events = [json.loads(line) for line in handle]
        editions = staging.json_file(official / "provenance.json")["files"]
        exclusions = staging.json_file(official / EXCLUSIONS_FILE)["excluded_cases"]
        self.assertEqual({r["case_id"]: r["reasons"] for r in exclusions}, {
            f"philgeps:tender:{bid}": {"closing_date": "non_positive_notice_window"}
            for bid in ("101", "102", "103")
        })
        report = audit_tender_notice_order(events, editions)
        self.assertEqual((report["schema_version"], report["status"]), (1, "assessed"))
        stamp = next(e["observed_at"] for e in editions if e["source_sha256"] == sha256(sample))
        self.assertEqual(report["leads"], [{"case_id": "philgeps:tender:101", "bid_reference": "101",
            "status": "recorded_closing_before_publication", "observations": [{
                "source_release": "2026Q4", "source_sha256": sha256(sample), "source_record_number": "2",
                "observed_at": stamp, "raw_published_date": raw_pub, "raw_closing_date": raw_close}]}])
        self.assertEqual(report["coverage"], {
            "source_rows": 4, "decoded_rows": 3, "legacy_rows": 1, "unusable_bid_rows": 0,
            "incomplete_rows": 0, "indeterminate_rows": 1, "comparable_rows": 2,
            "bound_tenders": 3, "assessed_tenders": 2, "ambiguous_tenders": 0,
            "unassessed_tenders": 1})
        self.assertNotIn(SENTINEL, json.dumps(report))

    def test_interval_edges_precision_and_unsupported_cells(self):
        for pub, close, kind, reverse in [
            ("21/10/2026", DAY, "comparable_rows", True),
            (DAY, "21/10/2026", "comparable_rows", False),
            (DAY + " 12:00 PM", DAY + " 11:59", "comparable_rows", True),
            (DAY + " 12:00 AM", DAY + " 00:01", "comparable_rows", False),
            (DAY + " 09:01:00", AM, "comparable_rows", True),
            (AM, AM + ":05", "indeterminate_rows", False),
            (AM + ":59", AM, "indeterminate_rows", False),
            (AM + ":01", AM + ":01", "indeterminate_rows", False),
            (AM + ":01", AM + ":00", "comparable_rows", True),
            (DAY, AM + ":00", "indeterminate_rows", False),
            (PM, DAY, "indeterminate_rows", False),
            ("29/02/2025", "28/02/2025", "incomplete_rows", False),
            (PM + " UTC", AM, "incomplete_rows", False),
            (PM, DAY + " 09:00:60", "incomplete_rows", False),
        ]:
            with self.subTest(pub=pub, close=close):
                report = single(pub, close)
                self.assertEqual(report["coverage"][kind], 1)
                self.assertEqual(report["coverage"]["assessed_tenders"], int(kind == "comparable_rows"))
                self.assertEqual(report["status"], "assessed" if kind == "comparable_rows" else "unavailable")
                self.assertEqual(len(report["leads"]), int(reverse))

    def test_individually_indeterminate_and_split_rows_never_synthesize_order(self):
        a, b = edition("a", 2), edition("b", 2)
        events = [row(a, 1, "101", AM + ":55", AM), row(b, 1, "101", AM, AM + ":04"),
                  row(a, 2, "102", PM, ""), row(b, 2, "102", "", AM)]
        report = audit_tender_notice_order(events, [a, b])
        self.assertEqual(report["leads"], [])
        self.assertEqual(report["status"], "unavailable")
        self.assertEqual(report["coverage"]["incomplete_rows"], 2)
        self.assertEqual(report["coverage"]["indeterminate_rows"], 2)
        self.assertEqual(report["coverage"]["assessed_tenders"], 0)
        self.assertEqual(report["coverage"]["ambiguous_tenders"], 0)

    def test_competing_rows_and_partials_abstain_compatible_precision_does_not_vote(self):
        a, b = edition("a", 6), edition("b", 6)
        events = [row(a, 1, "101", PM, AM), row(b, 1, "101", AM, PM),  # contrary order
                  row(a, 2, "102", PM, AM), row(b, 2, "102", "21/10/2026", ""),  # partial different day
                  row(a, 3, "103", PM, AM), row(b, 3, "103", "", AM + ":00"),
                  row(a, 4, "104", PM, AM), row(b, 4, "104", "", DAY + " 08:59:59"),
                  row(a, 5, "105", PM, AM), row(b, 5, "105", "20/10/2026", ""),
                  row(a, 6, "106", PM, ""), row(b, 6, "106", AM, "")]  # conflicts with no pair
        report = audit_tender_notice_order(events, [a, b])
        self.assertEqual([item["bid_reference"] for item in report["leads"]], ["103", "105"])
        for lead in report["leads"]:
            observation, = lead["observations"]
            self.assertEqual((observation["source_sha256"], observation["raw_published_date"],
                              observation["raw_closing_date"]), ("a" * 64, PM, AM))
        self.assertEqual(report["coverage"]["ambiguous_tenders"], 4)
        self.assertEqual(report["coverage"]["assessed_tenders"], 2)
        self.assertEqual(report, audit_tender_notice_order(events[::-1], [b, a]))

    def test_alias_rows_cited_once_per_locator_no_legacy_or_award_borrowing(self):
        a = edition("a", 2)
        alias = edition("a", 2, release="2026Q3")
        legacy = edition("b", 1, origin="legacy_csv_projection")
        events = [row(m, i, bid, PM, AM) for m in (alias, a)
                  for i, bid in [(1, "00072"), (2, "INVALID")]]
        events.append(row(legacy, 1, "101", PM, AM))
        report = audit_tender_notice_order(events, [a, alias, legacy])
        lead, = report["leads"]
        self.assertEqual(lead["case_id"], "philgeps:tender:72")
        self.assertEqual([(o["source_release"], o["source_record_number"]) for o in lead["observations"]],
                         [("2026Q3", "1"), ("2026Q4", "1")])
        self.assertEqual(report["coverage"]["assessed_tenders"], 1)
        self.assertEqual(report["coverage"]["unusable_bid_rows"], 2)
        self.assertEqual(report["coverage"]["legacy_rows"], 1)
        self.assertEqual(report, audit_tender_notice_order(events[::-1], [legacy, alias, a]))
        for key, val in (("published_date", PM + ":01"), ("closing_date", AM + ":59"),
                         ("bid_reference", "72")):
            with self.subTest(key=key):
                broken = copy.deepcopy(events)
                broken[0]["values"][key] = val
                with self.assertRaises(ValueError):
                    audit_tender_notice_order(broken, [a, alias, legacy])

    def test_unbound_source_id_or_invalid_manifest_fails_closed(self):
        a = edition("a", 1)
        r = row(a, 1, "101", PM, AM)
        for attr, value in [("case_ids", {"tender": "philgeps:tender:102"}),
                            ("source_release", "2026Q1"), ("source_sha256", "b" * 64),
                            ("value_origin", "legacy_csv_projection"), ("source_record_number", "01"),
                            ("source_record_number", "2"), ("observed_at", None)]:
            with self.subTest(attr=attr, value=value), self.assertRaises(ValueError):
                audit_tender_notice_order([{**r, attr: value}], [a])
        for field, val in (("buyer", "UNRELATED BUYER"), ("published_date", None),
                           ("closing_date", 19), ("bid_reference", False)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit_tender_notice_order([{**r, "values": {**r["values"], field: val}}], [a])
        for events, editions in (([r, r], [a]), ([r], [a, a]), ([], [a]),
                                 ([r], [{**a, "count": {"tagum_line_item_rows": 1, "national_records": 0}}])):
            with self.assertRaises(ValueError):
                audit_tender_notice_order(events, editions)
