"""Exercise the repeated Award fingerprint CLI against real offline synthetic stages.

The fixtures describe source observations, not payments or duplicate contracts.
"""
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

import test_refresh_official as staging
from refresh_official import AWARD_FILE, COLUMNS
from source_observations import OBSERVATIONS_FILE, sha256


TOOLS = Path(__file__).resolve().parents[1] / "tools"
CLI = TOOLS / "audit_award_repeated_fingerprints.py"
PRIOR_CLI = TOOLS / "audit_award_ntp_contract_end_chronology.py"
HIDDEN = "PRIVATE_NONLEAD_FINGERPRINT_CONTEXT"
SELECTED = "Synthetic quoted pump &amp; valve"
RAW_FIELDS = [
    "buyer", "bid_reference", "solicitation_number", "notice_title", "classification",
    "procurement_mode", "published_date", "closing_date", "approved_budget_php",
    "line_item_number", "item_name", "quantity", "unit_of_measure", "item_budget_php",
    "award_title", "awardee", "award_date", "award_published_date", "contract_amount_php",
    "award_notice_status",
]


def record(award, *, bid=" 00610 ", title=SELECTED, status="Posted", **extra):
    row = staging.award_fields(bid, award, "20,000.00")
    row.update({
        "Region": "Region XI", "Province": "Davao del Norte", "City/Municipality": "Tagum",
        "Solicitation No.": "SYNTHETIC-REF", "Notice Title": title, "Classification": "Goods",
        "Procurement Mode": "Public Bidding", "Business Category": "Equipment",
        "Procurement Category": "Goods", "Funding Source": "Synthetic funds",
        "Funding Instrument": "Synthetic instrument", "Applicable Procurement Rules": "Synthetic rule",
        "Approved Budget of the Contract": "50,000.00", "Published Date": "01/10/2026",
        "Closing Date": "19/10/2026", "Area of Delivery": "Synthetic location",
        "Contract Duration": "30", "Delivery Period": "30", "Calendar Type": "Calendar Days",
        "Line Item No": "1", "Item Name": 'Pump "A", valve', "Quantity": "10.0", "UOM": "piece",
        "Item Budget": "50,000.00", "Bid Notice Status": "Awarded",
        "Award Title": title, "Published Date(Award)": "21/10/2026", "Award Date": "21/10/2026",
        "Award Notice Status": status, "Notice to Proceed Date": "22/10/2026",
        "Contract Effectivity Date": "21/10/2026", "Contract End Date": "20/10/2026",
        "Awardee Organization Name": "Synthetic Literal &amp; Co.",
    })
    row.update(extra)
    return row


def tender_only(row, **extra):
    row = dict(row)
    for field in (
        "Award Reference No.", "Award Title", "Published Date(Award)", "Award Date",
        "Contract Amount", "Award Notice Status", "Notice to Proceed Date",
        "Contract Effectivity Date", "Contract End Date", "Awardee Organization Name",
    ):
        row[field] = ""
    row.update(extra)
    return row


class AwardRepeatedFingerprintsCliTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.root
        self.base = self.fx.fixture_base()

    def tree(self):
        # Include the entire private scratch tree and every artifact's mtime,
        # not just the two selected evidence files.
        return {p.relative_to(self.root): (
            p.lstat().st_mtime_ns, p.lstat().st_size,
            sha256(p) if p.is_file() else None,
        ) for p in self.root.rglob("*")}

    def invoke(self, *args, script=CLI, bootstrap=None):
        before = self.tree()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("BANTAY_")}
        env.update(BANTAY_DATA_DIR=str(self.root / "never-select-implicitly"),
                   BANTAY_DB_PATH=str(self.root / "never-open-review.sqlite3"))
        result = subprocess.run(
            [sys.executable, "-I", "-B", *([str(script)] if bootstrap is None else ["-c", bootstrap]),
             *map(str, args)],
            cwd=self.root, env=env, capture_output=True, encoding="utf-8", timeout=45,
        )
        self.assertEqual(self.tree(), before)
        for forbidden in (HIDDEN, "Fictional Supplier", str(self.root), "never-open-review",
                          "never-select-implicitly", "Traceback"):
            self.assertNotIn(forbidden, result.stdout + result.stderr)
        return result

    def invalid(self, *args, usage=False):
        result = self.invoke(*args)
        self.assertEqual((result.returncode, result.stdout), (2 if usage else 1, ""))
        self.assertEqual(json.loads(result.stderr), {
            "status": "error", "error": "invalid_arguments" if usage else "invalid_or_incomplete_stage",
        })

    def report(self, stage):
        from tools import audit_award_repeated_fingerprints as cli
        result = self.invoke("--stage-dir", stage)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        doc = json.loads(result.stdout)
        before = self.tree()
        self.assertEqual(cli.report(stage), doc)
        self.assertEqual(self.tree(), before)
        self.assertEqual(doc["schema_version"], 1)
        self.assertIs(type(doc["schema_version"]), int)
        self.assertIsInstance(doc["reviewer_check"], str)
        self.assertIsInstance(doc["limitations"], str)
        self.assertIn("wrongdoing", doc["limitations"].lower())
        self.assertIn("not clearance", doc["limitations"].lower())
        self.assertIn("per-item contract number", doc["limitations"].lower())
        self.assertIn("payment", doc["limitations"].lower())
        return doc, result.stdout

    def test_same_file_members_aliases_cross_file_only_and_logical_rows(self):
        first_rows = [
            record("999", bid="999", title=HIDDEN + "\r\nmultiline",
                   **{"Procuring Entity (PE)": "OTHER BUYER"}),
            record(" 00601 "), record("602"), record("601"),
            record("701", bid="710", title=HIDDEN),
            record("801", bid="810", title=HIDDEN, status="Cancel"),
            tender_only(record("")),
        ]
        a = self.fx.source("first-private-input.csv", *first_rows)
        b = self.fx.source("second-private-input.csv", record("702", bid="710", title=HIDDEN))
        first, _ = self.fx.stage(self.base, a, "first-stage", "2026Q4")
        second, _ = self.fx.stage(first, b, "second-stage", "2027Q1")
        replay, _ = self.fx.stage(second, a, "aliased-stage", "2027Q2")
        official = replay / "official"
        manifest_path, archive = official / "provenance.json", official / OBSERVATIONS_FILE

        # Old diagnostic is a separate date comparison, on these same synthetic
        # rows. It remains operational with an independent expected case set.
        prior = self.invoke("--stage-dir", replay, script=PRIOR_CLI)
        self.assertEqual((prior.returncode, prior.stderr), (0, ""))
        self.assertEqual([l["award_reference"] for l in json.loads(prior.stdout)["leads"]],
                         ["601", "602", "701", "702"])

        # Curated/merged data, model/export artifacts and inherited config must
        # never substitute for the fixed manifest and decoded archive pair.
        for name in (AWARD_FILE, "scoring_exclusions.json", "source_disagreements.json"):
            (official / name).write_text(HIDDEN, encoding="utf-8")
        doc, raw = self.report(replay)
        self.assertEqual(set(doc), {"schema_version", "status", "coverage", "leads",
                                   "reviewer_check", "limitations"})
        self.assertEqual(doc["status"], "assessed")
        expected_coverage = {
            "source_rows": 14, "decoded_rows": 13, "legacy_rows": 1,
            "unusable_award_rows": 2, "header_unattested_award_rows": 0,
            "nonposted_award_rows": 2, "unresolved_award_rows": 0,
            "incomplete_fingerprint_award_rows": 0, "complete_fingerprint_award_rows": 9,
            "bound_awards": 5, "ambiguous_awards": 0, "assessed_awards": 4,
            "unassessed_awards": 1, "bound_digest_awards": 5, "assessed_digest_awards": 4,
            "scope_veto_digest_awards": 0, "assessed_fingerprint_groups": 3,
            "lead_groups": 1, "flagged_digest_awards": 2, "flagged_awards": 2,
            "flagged_bid_line_pairs": 1, "flagged_tenders": 1,
        }
        self.assertEqual(doc["coverage"], expected_coverage)
        self.assertTrue(all(type(v) is int for v in doc["coverage"].values()))

        # Independently verify exact raw literal cells and logical original CSV
        # record numbers, including the nonbuyer multiline row before the two
        # members. Header is excluded; original row 2 is not physical line 2.
        with a.open(encoding="utf-8", newline="") as source:
            originals = list(csv.DictReader(source))
        self.assertEqual(len(originals), 7)
        entries = staging.json_file(manifest_path)["files"]
        digest = sha256(a)
        self.assertNotEqual(digest, sha256(b))
        def cite(release, number):
            meta, = [m for m in entries if m["release"] == release and m["source_sha256"] == digest]
            return {
                "source_release": release, "source_sha256": digest, "source_record_number": str(number),
                "observed_at": meta["observed_at"], "raw_award_reference": originals[number - 1]["Award Reference No."],
            }

        # Leading zero/space Award spellings identify one canonical member;
        # a repeated physical row and alias add anchors, never extra members.
        # 701/702 have identical recorded fields except reference but never
        # a shared original digest, hence no reported group for them.
        expected = {
            "tender_case_id": "philgeps:tender:610", "bid_reference": "610", "line_item_number": "1",
            "source_sha256": digest,
            "status": "distinct_posted_award_references_repeat_recorded_fields",
            "fingerprint_fields": [value for value in COLUMNS.values() if value != "award_reference"],
            "raw_cells": {value: originals[1][heading] for heading, value in COLUMNS.items()
                          if value in RAW_FIELDS},
            "members": [
                {"case_id": "philgeps:award:601", "award_reference": "601",
                 "observations": [cite(r, n) for r in ("2026Q4", "2027Q2") for n in (2, 4)]},
                {"case_id": "philgeps:award:602", "award_reference": "602",
                 "observations": [cite(r, 3) for r in ("2026Q4", "2027Q2")]},
            ],
        }
        self.assertEqual(doc["leads"], [expected])
        self.assertEqual(set(doc["leads"][0]["raw_cells"]), set(RAW_FIELDS))
        for forbidden in (sha256(b), "first-private-input.csv", "second-private-input.csv",
                          "first-stage", "second-stage", "aliased-stage"):
            self.assertNotIn(forbidden, raw)
        self.assertEqual(self.invoke("--stage-dir", replay, script=PRIOR_CLI).stdout, prior.stdout)

        # Reversing transport order leaves the report byte-for-byte unchanged.
        manifest = staging.json_file(manifest_path)
        manifest["files"].reverse()
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        archive.write_bytes(b"".join(reversed(archive.read_bytes().splitlines(keepends=True))))
        self.assertEqual(self.report(replay), (doc, raw))

    def test_nonlead_assessed_vs_unavailable_and_context_veto(self):
        # A complete singleton is assessed but yields zero grouped leads. This
        # cannot be described as clearance, or sum multiple amounts.
        source = self.fx.source("one.csv", record("901"))
        stage, _ = self.fx.stage(self.base, source, "singleton")
        doc, _ = self.report(stage)
        self.assertEqual((doc["status"], doc["leads"]), ("assessed", []))
        self.assertEqual((doc["coverage"]["assessed_digest_awards"],
                          doc["coverage"]["assessed_fingerprint_groups"],
                          doc["coverage"]["lead_groups"]), (1, 1, 0))

        # An unrelated statement of Bid/line context cannot fill gaps or
        # authorize the equal pair when the same digest contradicts it.
        other = self.fx.source("conflicting-context.csv", record("911"), record("912"),
            tender_only(record(""), **{"Item Name": HIDDEN}))
        stage, _ = self.fx.stage(self.base, other, "contradiction")
        doc, _ = self.report(stage)
        self.assertEqual((doc["status"], doc["leads"]), ("unavailable", []))
        self.assertEqual((doc["coverage"]["scope_veto_digest_awards"],
                          doc["coverage"]["assessed_digest_awards"]), (2, 0))

        nonposted, _ = self.fx.stage(self.base, self.fx.source("not-posted.csv",
            record("921", status="Cancel"), record("922", status="posted")), "not-posted")
        doc, _ = self.report(nonposted)
        self.assertEqual((doc["status"], doc["leads"]), ("unavailable", []))
        self.assertEqual((doc["coverage"]["nonposted_award_rows"], doc["coverage"]["assessed_awards"]), (2, 0))

    def test_legacy_missing_archive_and_ambiguous_header(self):
        # Legacy projected bytes, even plausible merged Awards, are not
        # decoded originals. A genuinely unversioned stage reports unavailable.
        official = self.base / "official"
        (official / AWARD_FILE).write_text(HIDDEN, encoding="utf-8")
        doc, _ = self.report(self.base)
        self.assertEqual(set(doc), {"schema_version", "status", "reason", "coverage", "leads",
                                   "reviewer_check", "limitations"})
        self.assertEqual((doc["status"], doc["reason"], doc["coverage"], doc["leads"]),
                         ("unavailable", "observation_archive_unavailable", None, []))
        unexpected = official / OBSERVATIONS_FILE
        unexpected.write_bytes(b"{}\n")
        self.invalid("--stage-dir", self.base)
        unexpected.unlink()
        (official / AWARD_FILE).unlink()

        # The importer can retain a source with an extra undocumented heading.
        # All apparently equal mapped cells still do not prove full equality.
        heading = "Unmapped Award source field"
        raw = staging.csv_file(self.root / "unattested.csv", [*COLUMNS, heading],
                               [{**record("931"), heading: "A"}, {**record("932"), heading: "B"}])
        stage, _ = self.fx.stage(self.base, raw, "unattested")
        doc, _ = self.report(stage)
        self.assertEqual((doc["status"], doc["leads"]), ("unavailable", []))
        self.assertEqual((doc["coverage"]["header_unattested_award_rows"],
                          doc["coverage"]["assessed_digest_awards"]), (2, 0))
        # Missing versioned evidence must fail rather than silently downgrade.
        (stage / "official" / OBSERVATIONS_FILE).unlink()
        self.invalid("--stage-dir", stage)

    def test_malformed_stage_no_partial_report_and_bounded_reads(self):
        first = self.fx.source("malformed-test-source.csv", record("941"), record("942"))
        stage, _ = self.fx.stage(self.base, first, "for-edition", "2026Q4")
        stage, _ = self.fx.stage(stage, first, HIDDEN, "2027Q1")
        official = stage / "official"
        manifest, archive = official / "provenance.json", official / OBSERVATIONS_FILE
        good_meta, good_rows = manifest.read_bytes(), archive.read_bytes()
        doc, raw = self.report(stage)
        self.assertEqual(len(doc["leads"]), 1)
        for corrupt in (
            b"", b"\xff", b'{"duplicate":1,"duplicate":2}', b'{"n":1e999}',
            ('{"unknown":"' + HIDDEN + '"}').encode("utf-8"),
            b" " * (2 * 1024 * 1024 + 1) + b"\n",
        ):
            with self.subTest(archive_size=len(corrupt)):
                archive.write_bytes(corrupt)
                self.invalid("--stage-dir", stage)
        archive.write_bytes(good_rows)
        rows = [json.loads(line) for line in good_rows.splitlines()]
        alias_index = next(i for i, row in enumerate(rows) if row["source_release"] == "2027Q1")
        for field, change in (
            ("source_record_number", "01"), ("source_sha256", "f" * 64),
            ("source_record_number", "999999"), ("observed_at", "2040-01-01T00:00:00Z"),
            ("case_ids", {"award": "philgeps:tender:941"}),
        ):
            with self.subTest(alias=field, change=change):
                edited = json.loads(good_rows.splitlines()[alias_index])
                edited[field] = change
                changed = [*rows[:alias_index], edited, *rows[alias_index + 1:]]
                archive.write_bytes(b"".join((json.dumps(row) + "\n").encode("utf-8") for row in changed))
                self.invalid("--stage-dir", stage)
        # An optional mapped cell outside the disclosed raw_cells still has
        # to agree exactly across aliases.
        edited = json.loads(good_rows.splitlines()[alias_index])
        edited["values"]["funding_instrument"] = HIDDEN
        changed = [*rows[:alias_index], edited, *rows[alias_index + 1:]]
        archive.write_bytes(b"".join((json.dumps(row) + "\n").encode("utf-8") for row in changed))
        self.invalid("--stage-dir", stage)
        # Omitting an archive row/copying another cannot preserve coverage or
        # edition anchor uniqueness.
        for corrupt in (b"".join(good_rows.splitlines(keepends=True)[:-1]),
                        good_rows + good_rows.splitlines(keepends=True)[-1]):
            archive.write_bytes(corrupt)
            self.invalid("--stage-dir", stage)
        archive.write_bytes(good_rows)
        for corrupt in (
            b'{"files":[],"files":[]}', b"\xff",
            json.dumps({**json.loads(good_meta), "evidence_schema_version": True}).encode("utf-8"),
            b" " * (8 * 1024 * 1024 + 1),
        ):
            with self.subTest(manifest_size=len(corrupt)):
                manifest.write_bytes(corrupt)
                self.invalid("--stage-dir", stage)
        manifest.write_bytes(good_meta)
        manifest.unlink()
        self.invalid("--stage-dir", stage)
        manifest.write_bytes(good_meta)
        archive.unlink()
        archive.mkdir()
        self.invalid("--stage-dir", stage)
        archive.rmdir()
        archive.write_bytes(good_rows)
        self.assertEqual(self.report(stage), (doc, raw))

    def test_adapter_rejects_malformed_report_shape_and_output_limits(self):
        # The actual CLI report is the positive control. In an isolated child
        # process, deliberately fault-inject the engine's returned object, not
        # the stage. A future malformed/extra engine field must not leak raw
        # cells or a partial report through the public process adapter.
        source = self.fx.source("adapter.csv", record("951"), record("952"))
        earlier, _ = self.fx.stage(self.base, source, "adapter-first", "2026Q4")
        stage, _ = self.fx.stage(earlier, source, "adapter-replay", "2027Q1")
        original, raw = self.report(stage)
        engine_report = {k: original[k] for k in ("schema_version", "status", "coverage", "leads")}
        bootstrap = f"""
import contextlib, copy, io, json, sys
from unittest.mock import patch
sys.path.insert(0, {str(TOOLS.parent)!r})
import award_repeated_fingerprint_audit as engine
from tools import audit_award_repeated_fingerprints as cli
original = json.loads({json.dumps(engine_report)!r})
expected_raw = {raw!r}
args = sys.argv[1:]
def run(value, limit=None):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.ExitStack() as stack:
        stack.enter_context(contextlib.redirect_stdout(stdout))
        stack.enter_context(contextlib.redirect_stderr(stderr))
        stack.enter_context(patch.object(engine, 'audit_award_repeated_fingerprints', return_value=value))
        if limit:
            stack.enter_context(patch.object(cli, limit[0], limit[1]))
        code = cli.main(args)
    return code, stdout.getvalue(), stderr.getvalue()
assert run(original) == (0, expected_raw, '')
cases = []
def edit(path, value):
    changed = copy.deepcopy(original)
    target = changed
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    cases.append(changed)
lead = ('leads', 0)
member = (*lead, 'members', 0)
observation = (*member, 'observations', 0)
edit(('extra',), {HIDDEN!r})
edit(('schema_version',), True)
edit(('status',), 'unavailable')
edit(('coverage', 'flagged_awards'), 1)
edit(('coverage', 'source_rows'), 999)
edit((*lead, 'source_sha256'), 'f'*64)
edit((*lead, 'raw_cells', 'unreported'), {HIDDEN!r})
edit((*lead, 'raw_cells', 'contract_amount_php'), '1,25.00')
edit((*lead, 'raw_cells', 'awardee'), '\\u202e' + {HIDDEN!r})
edit((*lead, 'fingerprint_fields'), original['leads'][0]['fingerprint_fields'][:-1])
edit((*member, 'case_id'), 'philgeps:tender:951')
edit((*member, 'observations'), original['leads'][0]['members'][0]['observations'][:1])
edit((*observation, 'source_record_number'), '01')
edit((*observation, 'raw_award_reference'), '\\x0b951')
edit((*observation, 'source_path'), {HIDDEN!r})
edit((*lead, 'members', 1, 'observations', 0, 'source_record_number'),
     original['leads'][0]['members'][0]['observations'][0]['source_record_number'])
faults = [run(case) for case in cases]
faults += [run(original, limit) for limit in (
    ('_MAX_LEADS', 0), ('_MAX_CITATIONS', 1), ('_MAX_LEAD_CHARS', 1))]
for code, out, error in faults:
    assert code == 1 and out == ''
    assert json.loads(error) == {{'status':'error','error':'invalid_or_incomplete_stage'}}
print(json.dumps({{'refused': len(faults), 'positive': 1}}))
"""
        result = self.invoke("--stage-dir", stage, bootstrap=bootstrap)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(json.loads(result.stdout), {"refused": 19, "positive": 1})
        self.assertEqual(self.report(stage), (original, raw))

    def test_explicit_local_once_and_no_guessed_or_remote_input(self):
        for args in (
            (), ("--stage", self.base), ("--stage-dir", self.base, "--stage-dir", self.base),
            ("--original", HIDDEN), ("--stage-dir", self.base, "--output", HIDDEN),
            ("--stage-dir",),
        ):
            with self.subTest(args=args):
                self.invalid(*args, usage=True)
        nested = self.root / "nested"
        nested.mkdir()
        for path in (
            "", "-", "https://example.invalid/" + HIDDEN, "//example.invalid/" + HIDDEN,
            "C:relative", nested / ".." / self.base.name, self.base / "official",
            self.base / "official" / "provenance.json", self.root / "missing-stage",
        ):
            with self.subTest(path=path):
                self.invalid("--stage-dir", path)


if __name__ == "__main__":
    unittest.main()
