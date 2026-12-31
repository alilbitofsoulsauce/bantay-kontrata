"""Read-only, same-role comparison of amounts in synthetic sealed DPWH editions."""
from hashlib import sha256
from pathlib import Path
from unittest import mock
import unittest

import test_dpwh_edition_compare as edition
from release_bundle import DASHBOARD_PATH, verify_release
from tools.compare_dpwh_editions import compare_dpwh_editions
from tools.audit_dpwh_edition_amounts import audit_dpwh_edition_amounts


BUDGET = "abc_php"
COST = "contract_cost_php"


class DpwhEditionAmountAuditTests(unittest.TestCase):
    def setUp(self):
        fixture = edition.DpwhEditionComparisonTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.root = fixture.root
        self.seal = fixture.seal

    def tree(self):
        # Include file mtimes, not access times: a non-mutating read can update atime.
        return {
            p.relative_to(self.root).as_posix(): (
                p.stat().st_mtime_ns, sha256(p.read_bytes()).digest()
            ) if p.is_file() else None
            for p in self.root.rglob("*")
        }

    def compare(self, left, right):
        before = self.tree()
        try:
            return audit_dpwh_edition_amounts(left, right)
        finally:
            self.assertEqual(before, self.tree())
            self.assertFalse((self.root / "sealed" / "active.json").exists())
            self.assertFalse(any(p.suffix.lower() in {".db", ".sqlite", ".sqlite3"} for p in self.root.rglob("*")))

    def test_amount_changes_below_existing_cost_cutoff_are_exact_and_same_role_only(self):
        # All costs are below ABC. The existing contract comparison deliberately
        # covers six other selected fields; an unchanged result there is not money equality.
        costs = edition.project("SYN-COST", abc_php=100_000, contract_cost_php=80_000)
        budgets = edition.project("SYN-ABC", abc_php=50_000, contract_cost_php=44_000)
        both = edition.project("SYN-BOTH", abc_php=8100.08, contract_cost_php=7999.99)
        left, left_id = self.seal("left", [costs, budgets, both])
        right, right_id = self.seal("right", [
            dict(both, abc_php=8100.07, contract_cost_php=8000),
            dict(costs, contract_cost_php=95_000), dict(budgets, abc_php=55_000),
        ])
        old = compare_dpwh_editions(left, right, "SYN-COST")
        self.assertEqual(old["comparison"], "same_selected_recorded_fields")
        self.assertEqual(set(old["fields"]), set(edition.FIELDS))
        report = self.compare(left, right)
        self.assertEqual(report["left"], left_id)
        self.assertEqual(report["right"], right_id)
        self.assertFalse(report["same_snapshot"])
        self.assertEqual(report["schema"], "dpwh-edition-amounts/v1")
        leads = [
            {"case_key": "dpwh:SYN-ABC", "field": BUDGET, "left": "50000.00", "right": "55000.00"},
            {"case_key": "dpwh:SYN-BOTH", "field": BUDGET, "left": "8100.08", "right": "8100.07"},
            {"case_key": "dpwh:SYN-BOTH", "field": COST, "left": "7999.99", "right": "8000.00"},
            {"case_key": "dpwh:SYN-COST", "field": COST, "left": "80000.00", "right": "95000.00"},
        ]
        self.assertEqual(report["leads"], leads)
        self.assertEqual(report["coverage"]["fields"], {
            BUDGET: {"same": 1, "changed": 2, "unknown": 0},
            COST: {"same": 1, "changed": 2, "unknown": 0},
        })
        self.assertEqual(self.compare(right, left)["leads"], [
            {**l, "left": l["right"], "right": l["left"]} for l in leads
        ])
        self.assertEqual(compare_dpwh_editions(left, right, "SYN-COST"), old)

    def test_invalid_or_absent_role_never_borrows_other_fields_or_same_id_scored_copy(self):
        invalid = [None, 0, -5, True, "700.00", 700.001, []]
        left_rows, right_rows = [], []
        for i, bad in enumerate(invalid):
            a = edition.project(f"SYN-INVALID-{i}", abc_php=1000, contract_cost_php=700.01)
            b = dict(a, contract_cost_php=bad, abc_php=bad, cost_abc_ratio=.70,
                     contract_amount_php=900, approved_budget_php=1100, cost_abc_ratio_feat=.70)
            left_rows.append(a)
            right_rows.append(b)
        left_rows += [edition.project("SYN-ABSENT", abc_php=1500, contract_cost_php=300),
                      edition.project("SYN-MIXED", abc_php=.01, contract_cost_php=15)]
        right_rows += [edition.project("SYN-ABSENT", amount_php=400, planned_cost_php=300),
                       edition.project("SYN-MIXED", abc_php=.02)]
        left, _ = self.seal("left", left_rows)
        right, _ = self.seal("right", right_rows, legacy=[
            dict(a, abc_php=1050, contract_cost_php=750) for a in left_rows
        ])
        report = self.compare(left, right)
        n = len(left_rows)
        self.assertEqual(report["coverage"]["matched_ids"], n)
        self.assertEqual(report["coverage"]["fields"], {
            BUDGET: {"same": 0, "changed": 1, "unknown": n - 1},
            COST: {"same": 0, "changed": 0, "unknown": n},
        })
        self.assertEqual(report["leads"], [
            {"case_key": "dpwh:SYN-MIXED", "field": BUDGET, "left": "0.01", "right": "0.02"}
        ])
        identical = self.compare(right, right)
        self.assertTrue(identical["same_snapshot"])
        self.assertEqual(identical["leads"], [])
        self.assertEqual(identical["coverage"]["fields"][COST]["unknown"], n)

    def test_duplicate_seals_refuse_and_defensive_id_coverage_remains_case_sensitive(self):
        def row(i, amt):
            return edition.project(i, abc_php=1000, contract_cost_php=amt)
        left_rows = [row("SYN-U", 50), row("SYN-D1", 60), row("SYN-D1", 61), row("SYN-D2", 70),
                     row("SYN-CASE", 80), row("SYN-PREFIX", 90), row(None, 100), row(" ", 110)]
        right_rows = [row("SYN-D1", 65), row("SYN-D2", 75), row("SYN-D2", 75), row("SYN-U", 50),
                      row("syn-case", 81), row("SYN-PREFIX-1", 91), row(False, 111)]
        left, left_id = self.seal("left", left_rows, historical_duplicate=True)
        right, right_id = self.seal("right", right_rows, historical_duplicate=True)
        valid, _ = self.seal("unique", [row("SYN-U", 50)])
        for path, identity in ((left, left_id), (right, right_id)):
            with self.assertRaisesRegex(ValueError, "DPWH contract IDs must be unique"):
                verify_release(path, identity["release_id"])
        with self.assertRaisesRegex(ValueError, "Could not verify the left release"):
            self.compare(left, right)
        with self.assertRaisesRegex(ValueError, "Could not verify the right release"):
            self.compare(valid, right)

        # A sealed duplicate packet now fails as a whole. Retain the previous
        # stricter downstream inventory/amount-partition oracle separately:
        # _index must still never arbitrarily choose a duplicate row if given
        # an already decoded snapshot. Only the earlier verification is stubbed.
        snapshots = {left: (left_id, left_rows), right: (right_id, right_rows)}
        def decoded(directory, _side, *, exact_decimals=False):
            self.assertTrue(exact_decimals)
            identity, rows = snapshots[directory]
            return identity, {"projects": rows}
        with mock.patch("tools.audit_dpwh_edition_amounts._verified_snapshot", side_effect=decoded):
            report = self.compare(left, right)
        self.assertEqual(report["leads"], [])
        self.assertEqual(report["coverage"], {
            "left": {"rows": 8, "invalid_id_rows": 2, "duplicate_ids": 1},
            "right": {"rows": 7, "invalid_id_rows": 1, "duplicate_ids": 1},
            "left_only_ids": 2, "right_only_ids": 2, "ambiguous_shared_ids": 2, "matched_ids": 1,
            "fields": {BUDGET: {"same": 1, "changed": 0, "unknown": 0},
                       COST: {"same": 1, "changed": 0, "unknown": 0}},
        })
        left_rev, left_rev_id = self.seal("left-reversed", left_rows[::-1], historical_duplicate=True)
        right_rev, right_rev_id = self.seal("right-reversed", right_rows[::-1], historical_duplicate=True)
        with self.assertRaisesRegex(ValueError, "Could not verify the left release"):
            self.compare(left_rev, right_rev)
        with self.assertRaisesRegex(ValueError, "Could not verify the right release"):
            self.compare(valid, right_rev)
        snapshots.update({left_rev: (left_rev_id, left_rows[::-1]), right_rev: (right_rev_id, right_rows[::-1])})
        with mock.patch("tools.audit_dpwh_edition_amounts._verified_snapshot", side_effect=decoded):
            reordered = self.compare(left_rev, right_rev)
        self.assertEqual(report["coverage"], reordered["coverage"])
        self.assertEqual(report["leads"], reordered["leads"])

    def test_exact_json_fraction_cannot_be_rounded_to_a_source_lead(self):
        # A sealed JSON number may spell finer-than-centavo precision, even when
        # the usual binary float reader displays a shorter value. Seal the exact bytes.
        left, _ = self.seal("left", [edition.project(abc_php=950, contract_cost_php=500)])
        original_install = edition.install_release

        def seal_precise_number(stage, *args):
            artifact = Path(stage) / DASHBOARD_PATH
            raw = artifact.read_bytes()
            token = b'"contract_cost_php":700.0'
            self.assertEqual(raw.count(token), 1)
            artifact.write_bytes(raw.replace(token, b'"contract_cost_php":700.000000000000000000001'))
            return original_install(stage, *args)

        with mock.patch.object(edition, "install_release", side_effect=seal_precise_number):
            right, ids = self.seal("right", [edition.project(abc_php=949.99, contract_cost_php=700.0)])
        self.assertEqual(verify_release(right, ids["release_id"])["snapshot_id"], ids["snapshot_id"])
        report = self.compare(left, right)
        self.assertEqual(report["coverage"]["fields"][COST], {"same": 0, "changed": 0, "unknown": 1})
        self.assertEqual(report["leads"], [
            {"case_key": "dpwh:" + edition.CONTRACT, "field": BUDGET, "left": "950.00", "right": "949.99"}
        ])

    def test_noncanonical_project_list_and_damaged_release_fail_without_partial_results(self):
        left, _ = self.seal("left", [edition.project(abc_php=100, contract_cost_php=50)])
        legacy, _ = self.seal("legacy", legacy=[edition.project(abc_php=120, contract_cost_php=60)])
        with self.assertRaisesRegex(ValueError, "No canonical DPWH project list in the right release"):
            self.compare(left, legacy)
        damaged, _ = self.seal("damaged", [edition.project(abc_php=130, contract_cost_php=70)])
        with (damaged / DASHBOARD_PATH).open("ab") as f:
            f.write(b"\n<!-- Synthetic fixture changed after sealing -->\n")
        with self.assertRaisesRegex(ValueError, "^Could not verify the right release\\.$"):
            self.compare(left, damaged)
