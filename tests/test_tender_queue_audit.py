"""Aggregate audit tests; no real case records or reviewer notes are fixtures."""
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from blind_tender_review import digest
from release_bundle import (
    CASE_INDEX_NAME, CASE_INDEX_SCHEMA, DASHBOARD_PATH, MODEL_INPUT_NAME,
    MODEL_INPUT_SCHEMA, VALIDATION_PATH, activate_release, case_fingerprints,
    install_release, json_bytes,
)
from tender_queue_audit import LENSES, _cutoff_stats, _tie_key, audit_dashboard, audit_release


def seal(payload):
    data = {k: v for k, v in payload.items() if k != "snapshot_id"}
    return dict(data, snapshot_id=digest(data))


def fixture(n=60):
    refs = [str(99910000 + i) for i in range(n)]
    by_ref = {ref: {} for ref in refs}
    scores = {ref: (.9 if i < 2 else .7 if i < 6 else 0) for i, ref in enumerate(refs)}
    for lens in LENSES:
        vals = (scores if lens == "mixed" else {ref: .5 if i == 8 else 0 for i, ref in enumerate(refs)})
        for rank, ref in enumerate(sorted(refs, key=lambda ref: (-vals[ref], _tie_key(ref), ref)), 1):
            active = vals[ref] > 0
            by_ref[ref][lens] = {"score": vals[ref], "rank": rank, "active": active, "queued": active and rank <= 3}
    return seal({
        "model_inputs": {"schema": MODEL_INPUT_SCHEMA},
        "evidence_cases": [],
        "tender": {"records": [{"bid_reference": ref, "published_date": "2026-02-03",
                                "rank": i + 1, "notice_title": "Synthetic fixture"}
                               for i, ref in enumerate(refs)]},
        "tender_model_comparison": {
            "version": "tender-model-policy-v1", "status": "ready", "queue_share": .05,
            "capacity": 3, "eligible_count": n, "excluded_evaluation_count": 0,
            "periods": {label: {"start": f"{year}-01-01", "end": f"{year}-12-31", "count": n}
                        for label, year in (("training", 2024), ("calibration", 2025), ("evaluation", 2026))},
            "by_reference": by_ref,
        },
    })


class TenderQueueAuditTests(unittest.TestCase):
    def test_cutoff_split_and_underfill_have_different_meaning(self):
        source = fixture()
        output = audit_dashboard(source)
        mixed = output["lenses"]["mixed"]
        timing = output["lenses"]["timing"]
        self.assertEqual((mixed["required_slots"], mixed["tie_break_dependent_slots"], mixed["unfilled_slots"]),
                         (2, 1, 0))
        self.assertEqual((mixed["cutoff_equal_records"], mixed["cutoff_slots"]), (4, 1))
        self.assertEqual((mixed["overlap_with_incumbent"]["min"], mixed["overlap_with_incumbent"]["max"]), (2, 3))
        self.assertEqual((timing["selected"], timing["required_slots"], timing["unfilled_slots"]), (1, 1, 2))
        self.assertEqual(timing["inactive_records"], 59)
        self.assertEqual(timing["overlap_with_incumbent"], {"observed": 0, "min": 0, "max": 0})
        rendered = json.dumps(output, allow_nan=False)
        self.assertNotIn("99910000", rendered)
        self.assertNotIn("Synthetic fixture", rendered)
        self.assertNotIn('"score"', rendered)
        self.assertNotIn('"rank"', rendered)

    def test_tie_at_cutoff_is_not_arbitrary_if_whole_block_is_selected(self):
        scores = {"a": 2, "b": 1, "c": 1, "d": .5}
        chosen = {"a", "b", "c"}
        a = _cutoff_stats(scores, chosen, chosen, 3)
        self.assertEqual((a["cutoff_equal_records"], a["cutoff_slots"], a["required_slots"],
                          a["tie_break_dependent_slots"]), (2, 2, 3, 0))
        self.assertEqual(a["overlap_with_incumbent"], {"observed": 3, "min": 3, "max": 3})

    def test_unique_cutoff_and_empty_lane(self):
        a = _cutoff_stats({"a": 2, "b": 1}, {"a"}, {"a"}, 1)
        self.assertEqual((a["cutoff_equal_records"], a["required_slots"], a["tie_break_dependent_slots"]), (1, 1, 0))
        b = _cutoff_stats({}, set(), {"a"}, 2)
        self.assertEqual((b["cutoff_equal_records"], b["selected"], b["unfilled_slots"]), (0, 0, 2))

    def test_bounds_match_enumerating_every_tie_selection(self):
        above, tie = {"a", "b"}, {"c", "d", "e", "f", "g"}
        scores = {**dict.fromkeys(above, 3), **dict.fromkeys(tie, 2), "h": 1}
        for capacity in range(3, 8):
            possibilities = [above | set(combo) for combo in combinations(sorted(tie), capacity - len(above))]
            for num in range(9):
                for subset in combinations(scores, num):
                    incumbent = set(subset)
                    overlaps = [len(s & incumbent) for s in possibilities]
                    report = _cutoff_stats(scores, possibilities[0], incumbent, capacity)
                    self.assertEqual(report["overlap_with_incumbent"],
                                     {"observed": overlaps[0], "min": min(overlaps), "max": max(overlaps)})

    def test_hash_or_bad_resealed_schema_refuses_to_audit(self):
        for bad in ("changed_bytes", "unknown_version", "unavailable", "altered_capacity", "wrong_historical_day",
                    "view_identity", "not_zero_when_inactive", "swapped_tie", "incumbent_rank_duplicate"):
            with self.subTest(bad=bad):
                fixture_value = fixture()
                model = fixture_value["tender_model_comparison"]
                ref_index = model["by_reference"]
                refs = list(ref_index)
                if bad == "changed_bytes": model["capacity"] += 1
                elif bad == "unknown_version": model["version"] = "future"
                elif bad == "unavailable": model["status"] = "unavailable"
                elif bad == "altered_capacity": model["capacity"] += 1
                elif bad == "wrong_historical_day":
                    model["periods"]["calibration"]["end"] = "2026-01-01"
                elif bad == "view_identity": ref_index["99999901"] = ref_index.pop(refs[0])
                elif bad == "not_zero_when_inactive": ref_index[refs[-1]]["timing"]["score"] = .21
                elif bad == "swapped_tie":
                    left, right = ref_index[refs[0]]["mixed"], ref_index[refs[1]]["mixed"]
                    left["rank"], right["rank"] = right["rank"], left["rank"]
                elif bad == "incumbent_rank_duplicate":
                    fixture_value["tender"]["records"][0]["rank"] = 2
                payload = fixture_value if bad == "changed_bytes" else seal(fixture_value)
                with self.assertRaises(ValueError):
                    audit_dashboard(payload)

    def test_not_scored_and_inactive_are_distinct(self):
        value = fixture()
        model = value["tender_model_comparison"]
        entries = model["by_reference"]
        ref, _ = max(entries.items(), key=lambda pair: pair[1]["mixed"]["rank"])
        entries.pop(ref)
        for lens in LENSES:
            for rank, item in enumerate(sorted(entries.values(), key=lambda r: r[lens]["rank"]), 1):
                item[lens]["rank"] = rank
        model["eligible_count"] -= 1
        model["excluded_evaluation_count"] = 1
        audited = audit_dashboard(seal(value))
        self.assertEqual((audited["eligible_records"], audited["not_scored_records"]), (59, 1))
        self.assertEqual(audited["lenses"]["mixed"]["inactive_records"], 53)

    def test_sealed_release_and_post_seal_edit(self):
        value = fixture()
        data = {k: v for k, v in value.items() if k != "snapshot_id"}
        with TemporaryDirectory() as name:
            folder = Path(name)
            stage, releases = folder / "stage", folder / "releases"
            (stage / DASHBOARD_PATH).parent.mkdir(parents=True)
            releases.mkdir()
            (stage / DASHBOARD_PATH).write_text(
                '<script id="dataset" type="application/json">' + json.dumps(value) + '</script>',
                encoding="utf-8",
            )
            descriptor = json_bytes(value["model_inputs"])
            (stage / MODEL_INPUT_NAME).write_bytes(descriptor)
            (stage / VALIDATION_PATH).write_bytes(json_bytes({"snapshot_id": value["snapshot_id"]}))
            (stage / CASE_INDEX_NAME).write_bytes(json_bytes({
                "schema": CASE_INDEX_SCHEMA, "cases": case_fingerprints(data),
            }))
            release, location = install_release(stage, releases, value["snapshot_id"], sha256(descriptor).hexdigest())
            activate_release(releases, release)
            self.assertEqual(audit_release(releases, release)["release_id"], release)
            with self.assertRaisesRegex(ValueError, "expected release ID"):
                audit_release(releases, "0" * 64)
            html = location / DASHBOARD_PATH
            html.write_text(html.read_text(encoding="utf-8") + "\n<!-- Changed after seal -->", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "integrity"):
                audit_release(releases)


if __name__ == "__main__":
    unittest.main()
