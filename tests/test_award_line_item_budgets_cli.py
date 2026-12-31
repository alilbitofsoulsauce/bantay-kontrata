"""Actual private source-stage CLI regressions for Award Contract Amount vs Item Budget."""
import copy
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

import test_refresh_official as staging
import test_award_repeated_fingerprints_cli as fixture
from refresh_official import COLUMNS, HEADER_ALIASES
from source_observations import OBSERVATIONS_FILE, sha256


TOOLS = Path(__file__).resolve().parents[1] / "tools"
CLI = TOOLS / "audit_award_line_item_budgets.py"
PRIOR = TOOLS / "audit_award_notice_budget.py"
FEATURE = "recorded_award_above_item_budget_within_notice_abc"
PRIVATE = "PRIVATE_NONLEAD_AWARD_OR_SOURCE_PATH"
TITLE = 'Selected pumps &amp; valves "A"'
RAW_FIELDS = [
    "buyer", "bid_reference", "solicitation_number", "notice_title", "classification",
    "procurement_mode", "published_date", "closing_date", "approved_budget_php",
    "line_item_number", "item_name", "quantity", "unit_of_measure", "item_budget_php",
    "award_title", "awardee", "award_date", "award_published_date", "contract_amount_php",
    "award_notice_status",
]
RELEASE, LATER, ALIAS = "2026Q4", "2027Q1", "2027Q2"


def row(award, bid, line="1", item="20,000.00", contract="30,000.00", abc="100,000.00",
        *, status="Posted", title=TITLE, **extra):
    return fixture.record(award, bid=bid, status=status, title=title, **{
        "Line Item No": line, "Item Name": 'Valve, series "A" &amp; fittings' if line == "1" else "Spare valve " + line,
        "Quantity": "2" if line == "1" else "7", "UOM": "piece",
        "Item Budget": item, "Contract Amount": contract, "Approved Budget of the Contract": abc,
        "Awardee Organization Name": "Synthetic Literal &amp; Co.", **extra,
    })


def tender(bid, line="2", item="80,000.00", abc="100,000.00", *, title=TITLE, **extra):
    return fixture.tender_only(row("", bid, line, item, "", abc, title=title, **extra))


def raw_cells(raw):
    headings = {value: key for key, value in COLUMNS.items()}
    return {key: raw[headings[key]] for key in RAW_FIELDS}


class AwardLineItemBudgetsCommandTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.root
        self.base = self.fx.fixture_base()

    def inventory(self):
        return {p.relative_to(self.root): (
            p.lstat().st_mtime_ns, p.lstat().st_size, sha256(p) if p.is_file() else None,
        ) for p in self.root.rglob("*")}

    def invoke(self, *args, tool=CLI, bootstrap=None):
        before = self.inventory()
        env = {key: value for key, value in os.environ.items() if not key.upper().startswith("BANTAY_")}
        env.update(BANTAY_DATA_DIR=str(self.root / "never-select-this-stage"),
                   BANTAY_DB_PATH=str(self.root / "never-read-review.sqlite"))
        command = [sys.executable, "-I", "-B", "-X", "utf8"]
        command += ["-c", bootstrap] if bootstrap is not None else [str(tool)]
        proc = subprocess.run([*command, *map(str, args)], cwd=self.root, env=env,
                              capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(self.inventory(), before, "The CLI must not modify the stage, original or cwd")
        for forbidden in (PRIVATE, str(self.root), "Fictional Supplier", "Traceback",
                          "never-select-this-stage", "never-read-review.sqlite"):
            self.assertNotIn(forbidden, proc.stdout + proc.stderr)
        return proc

    def invalid(self, *args, usage=False):
        proc = self.invoke(*args)
        self.assertEqual((proc.returncode, proc.stdout, json.loads(proc.stderr)),
                         (2 if usage else 1, "", {"status": "error",
                            "error": "invalid_arguments" if usage else "invalid_or_incomplete_stage"}))

    def report(self, stage):
        from tools import audit_award_line_item_budgets as cli
        result = self.invoke("--stage-dir", stage)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        doc = json.loads(result.stdout)
        before = self.inventory()
        self.assertEqual(cli.report(stage), doc)
        self.assertEqual(self.inventory(), before)
        self.assertEqual(doc["schema_version"], 1)
        self.assertIs(type(doc["schema_version"]), int)
        self.assertIsInstance(doc["reviewer_check"], str)
        self.assertIsInstance(doc["limitations"], str)
        self.assertIn("payment", doc["limitations"].lower())
        self.assertIn("quantity", doc["limitations"].lower())
        self.assertIn("clearance", doc["limitations"].lower())
        return doc, result.stdout

    def main_stage(self):
        bid = " 00610 "
        first = row(" 00610 ", bid, item=" 20,000.00 ", contract="₱ 20,000.01")
        duplicate = {**first, "Award Reference No.": "610"}
        # The first non-buyer data record spans two physical lines. A row
        # ordinal still counts a logical CSV record (header excluded).
        a_rows = [
            row("999", "999", title=PRIVATE, **{"Procuring Entity (PE)": "OTHER BUYER",
                                               "Notice Title": PRIVATE + "\r\nforeign physical line"}),
            first, duplicate,
            tender(bid),
            row("611", bid, "2", "80,000.00", "80,000.00"),
            # Both recorded line budgets are individually <= notice ABC.
            # Their 60k + 60k total is irrelevant to this per-Award check.
            row("650", "650", "1", "60,000.00", "59,999.99", title=PRIVATE),
            row("651", "650", "2", "60,000.00", "60,000.00", title=PRIVATE),
            row("660", "660", "1", "30,000.00", "100,000.01", title=PRIVATE),
            tender("660", item="30,000.00", title=PRIVATE),
            row("670", "670", title=PRIVATE),
        ]
        b_rows = [
            # A second line present in another physical file cannot establish
            # the two separately recorded lines for Award 670 in source A.
            tender("670", title=PRIVATE),
            row("720", "720", "1", "99,999.99", "100,000.00", title="Selected exact ceiling"),
            tender("720", item="1.00", title="Selected exact ceiling"),
            row("730", "730", status="Cancel", title=PRIVATE),
            tender("730", title=PRIVATE),
            # Exact same Award fingerprint, but no second known line of Bid
            # 610 in this physical digest. No winning/latest-edition rule.
            duplicate,
        ]
        a = self.fx.source("a-private-original.csv", *a_rows)
        b = self.fx.source("b-private-original.csv", *b_rows)
        first_stage, _ = self.fx.stage(self.base, a, "first-stage", RELEASE)
        second_stage, _ = self.fx.stage(first_stage, b, "second-stage", LATER)
        alias_stage, _ = self.fx.stage(second_stage, a, "aliased-stage", ALIAS)
        return a, b, a_rows, b_rows, first_stage, alias_stage

    @staticmethod
    def expected_lead(award, bid, line, source, raw, editions, selected, amounts, other_lines=1,
                      fingerprint_fields=None):
        item, contract, abc, difference = amounts
        digest = sha256(source)
        observations = []
        for release, ordinal, raw_ref in selected:
            entry, = [e for e in editions if e["release"] == release and e["source_sha256"] == digest]
            observations.append({
                "source_release": release, "source_sha256": digest, "source_record_number": str(ordinal),
                "observed_at": entry["observed_at"], "raw_award_reference": raw_ref,
            })
        return {
            "case_id": "philgeps:award:" + award, "award_reference": award,
            "tender_case_id": "philgeps:tender:" + bid, "bid_reference": bid,
            "line_item_number": line, "source_sha256": digest, "status": FEATURE,
            "fingerprint_fields": ([name for name in COLUMNS.values() if name != "award_reference"]
                                   if fingerprint_fields is None else fingerprint_fields),
            "other_recorded_budgeted_line_count": other_lines,
            "item_budget_centavos": item, "contract_amount_centavos": contract,
            "approved_budget_centavos": abc, "difference_centavos": difference,
            "raw_cells": raw_cells(raw), "observations": observations,
        }

    def test_real_one_cent_same_award_and_two_lines_alias_and_abc_role_parity(self):
        a, b, a_rows, b_rows, first, stage = self.main_stage()
        self.assertNotEqual(sha256(a), sha256(b))
        prior = self.invoke("--stage-dir", stage, tool=PRIOR)
        self.assertEqual((prior.returncode, prior.stderr), (0, ""))
        self.assertEqual([lead["award_reference"] for lead in json.loads(prior.stdout)["leads"]], ["660"])

        # No merged projection or unrelated report is a source of these cells.
        for filename in (staging.LINE_FILE, staging.AWARD_FILE, staging.TENDER_FILE,
                         "scoring_exclusions.json", "source_disagreements.json"):
            (stage / "official" / filename).write_text(PRIVATE, encoding="utf-8")
        report, serialized = self.report(stage)
        self.assertEqual(set(report), {"schema_version", "status", "coverage", "leads",
                                      "reviewer_check", "limitations"})
        self.assertEqual(report["status"], "assessed")
        self.assertEqual(report["coverage"], {
            "source_rows": 25, "decoded_rows": 24, "legacy_rows": 1,
            "unusable_award_rows": 7, "header_unattested_award_rows": 0,
            "nonposted_award_rows": 1, "unresolved_award_rows": 0,
            "incomplete_fingerprint_award_rows": 0, "complete_fingerprint_award_rows": 16,
            "bound_awards": 8, "ambiguous_awards": 0, "assessed_awards": 6, "unassessed_awards": 2,
            "bound_digest_awards": 9, "ambiguous_digest_awards": 0, "unassessed_digest_awards": 3,
            "assessed_digest_awards": 6, "scope_veto_digest_awards": 0,
            "insufficient_budgeted_lines_digest_awards": 2,
            "at_or_below_item_budget_digest_awards": 3, "above_notice_abc_digest_awards": 1,
            "flagged_digest_awards": 2, "flagged_awards": 2, "flagged_bid_line_pairs": 2, "flagged_tenders": 2,
        })
        self.assertTrue(all(type(n) is int for n in report["coverage"].values()))
        editions = staging.json_file(stage / "official" / "provenance.json")["files"]
        with a.open(encoding="utf-8", newline="") as source:
            originals_a = list(csv.DictReader(source))
        with b.open(encoding="utf-8", newline="") as source:
            originals_b = list(csv.DictReader(source))
        self.assertEqual(len(originals_a), 10)
        self.assertEqual(len(originals_b), 6)
        expected = [
            self.expected_lead("610", "610", "1", a, originals_a[1], editions,
                [(release, n, originals_a[n-1]["Award Reference No."])
                 for release in (RELEASE, ALIAS) for n in (2, 3)],
                ("2000000", "2000001", "10000000", "1")),
            self.expected_lead("720", "720", "1", b, originals_b[1], editions,
                [(LATER, 2, originals_b[1]["Award Reference No."])],
                ("9999999", "10000000", "10000000", "1")),
        ]
        self.assertEqual(report["leads"], expected)
        self.assertTrue(all(list(lead["raw_cells"]) == RAW_FIELDS for lead in report["leads"]))
        self.assertEqual(report["leads"][0]["raw_cells"]["quantity"], "2")
        self.assertEqual(report["leads"][0]["raw_cells"]["item_budget_php"], " 20,000.00 ")
        self.assertEqual(report["leads"][0]["raw_cells"]["contract_amount_php"], "₱ 20,000.01")
        self.assertEqual([lead["award_reference"] for lead in report["leads"]], ["610", "720"])
        self.assertNotIn(sha256(b), json.dumps(report["leads"][0]))
        for marker in (a.name, b.name, "first-stage", "second-stage", "aliased-stage"):
            self.assertNotIn(marker, serialized)
        self.assertEqual(self.invoke("--stage-dir", stage, tool=PRIOR).stdout, prior.stdout)

        # Alias transport order is not a historical winning value. Canonical
        # output and all source row anchors remain byte-for-byte identical.
        manifest = stage / "official" / "provenance.json"
        archive = stage / "official" / OBSERVATIONS_FILE
        meta = staging.json_file(manifest)
        meta["files"].reverse()
        manifest.write_text(json.dumps(meta), encoding="utf-8")
        archive.write_bytes(b"".join(reversed(archive.read_bytes().splitlines(keepends=True))))
        self.assertEqual(self.report(stage), (report, serialized))
        earlier, _ = self.report(first)
        self.assertEqual([lead["award_reference"] for lead in earlier["leads"]], ["610"])
        self.assertEqual(len(earlier["leads"][0]["observations"]), 2)

    def test_scope_veto_ambiguous_award_and_insufficient_lines_are_not_clearance(self):
        # Each independent Bid is labelled by its intended scope outcome.
        # The strict staged checker may not invent a missing second line,
        # divide a multi-line Award, ignore conflicting sibling roles, or
        # combine cells from separate rows or source digests.
        rows = [
            row("901", "901"),                                      # insufficient
            row("902", "902"), tender("902"), tender("902", ""),     # unnumbered item
            row("903", "903"), tender("903", item="0"),              # unknown/nonpositive role
            row("904", "904"), tender("904", item="100,000.01"),     # other line > ABC
            row("905", "905"), tender("905"), tender("905", "1", "20,000.01"), # competing line
            row("906", "906"), tender("906", abc="100,000.01"),     # competing notice
            row("907", "907"), row("907", "907", "2", "80,000.00", "90,000.00"), # same Award multi-line
            row("908", "908", contract=""), row("908", "908", item=""), tender("908"), # never stitch
            row("909", "909"), row("909", "909", status="Cancel"), tender("909"), # nonposted sibling
            row("910", "910"), tender("910"), row("broken", "910"), # orphan Award-bearing
            row("911", "911"), row("912", "911", "2", "80,000.00", "80,000.01", status="Unknown"),
            # A separately recorded valid complete Cancel Award is context,
            # not the selected Posted candidate or a net/active obligation.
            row("913", "913"), row("914", "913", "2", "80,000.00", "80,000.01", status="Cancel"),
            tender("913", "", "", **{"Item Name": "", "Quantity": "", "UOM": ""}), # genuine no-item summary
            # A complete other Award > ABC has its own existing amount role,
            # but does not invalidate a distinct coherent line's narrow lead.
            row("915", "915"), row("916", "915", "2", "80,000.00", "100,000.01"),
            row("917", "917"), row("918", "917", "2", "80,000.00", "80,000.01",
                                     **{"Awardee Organization Name": ""}),
            row("919", "919"), tender("919"), tender("919", "3", "100.00"),
            row("920", "920"), tender("920"),
            row("921", "921"), tender("921"),
        ]
        a = self.fx.source("scope-a.csv", *rows)
        b = self.fx.source("scope-b.csv", row("920", "999"), tender("999"),
                           row("921", "921", contract="19,999.99"), tender("921"))
        one, _ = self.fx.stage(self.base, a, "scope-first", RELEASE)
        stage, _ = self.fx.stage(one, b, "scope-second", LATER)
        report, _ = self.report(stage)
        self.assertEqual(report["status"], "assessed")
        self.assertEqual([lead["award_reference"] for lead in report["leads"]], ["913", "915", "919"])
        self.assertEqual([lead["other_recorded_budgeted_line_count"] for lead in report["leads"]], [1, 1, 2])
        c = report["coverage"]
        expected = {
            "bound_awards": 21, "ambiguous_awards": 3, "assessed_awards": 4, "unassessed_awards": 14,
            "bound_digest_awards": 23, "ambiguous_digest_awards": 5, "assessed_digest_awards": 4,
            "unassessed_digest_awards": 14, "scope_veto_digest_awards": 8,
            "insufficient_budgeted_lines_digest_awards": 1, "at_or_below_item_budget_digest_awards": 0,
            "above_notice_abc_digest_awards": 1, "flagged_digest_awards": 3,
            "flagged_awards": 3, "flagged_bid_line_pairs": 3, "flagged_tenders": 3,
        }
        self.assertEqual({k: c[k] for k in expected}, expected)
        self.assertEqual(c["source_rows"], c["decoded_rows"] + c["legacy_rows"])
        self.assertEqual(c["decoded_rows"], sum(c[name] for name in (
            "unusable_award_rows", "header_unattested_award_rows", "nonposted_award_rows",
            "unresolved_award_rows", "incomplete_fingerprint_award_rows", "complete_fingerprint_award_rows",
        )))

    def test_assessed_zero_vs_unavailable_and_known_optional_header_attestation(self):
        one = self.fx.source("one.csv", row("951", "951"))
        stage, _ = self.fx.stage(self.base, one, "one-line")
        doc, _ = self.report(stage)
        self.assertEqual((doc["status"], doc["leads"], doc["coverage"]["insufficient_budgeted_lines_digest_awards"]),
                         ("unavailable", [], 1))
        assessed = self.fx.source("equal.csv", row("952", "952", contract="20,000.00"), tender("952"))
        stage, _ = self.fx.stage(self.base, assessed, "assessed-zero")
        doc, _ = self.report(stage)
        self.assertEqual((doc["status"], doc["leads"], doc["coverage"]["at_or_below_item_budget_digest_awards"]),
                         ("assessed", [], 1))

        # Known alternate headers and genuinely absent optional Calendar
        # Type must retain exactly the present fingerprint fields.
        headings = [HEADER_ALIASES.get(h, h) for h in COLUMNS if h != "Calendar Type"]
        raw = row("953", "953")
        original = staging.csv_file(self.root / "known-layout.csv", headings,
            [{HEADER_ALIASES.get(k, k): v for k, v in source.items() if k != "Calendar Type"}
             for source in (raw, tender("953"))])
        stage, _ = self.fx.stage(self.base, original, "known-layout", RELEASE)
        doc, _ = self.report(stage)
        meta = staging.json_file(stage / "official" / "provenance.json")["files"]
        expected = self.expected_lead("953", "953", "1", original, raw, meta,
            [(RELEASE, 1, "953")], ("2000000", "3000000", "10000000", "1000000"),
            fingerprint_fields=[name for name in COLUMNS.values() if name not in ("award_reference", "calendar_type")])
        self.assertEqual(doc["leads"], [expected])

        # An unaccounted raw heading cannot be supplied from a canonical
        # parsed table or from a different release. All its rows are unassessed.
        extra = "Undocumented line price"
        unverified = staging.csv_file(self.root / "extra-layout.csv", [*COLUMNS, extra],
            [{**row("954", "954"), extra: "100"}, {**tender("954"), extra: "200"}])
        stage, _ = self.fx.stage(self.base, unverified, "unattested")
        doc, _ = self.report(stage)
        self.assertEqual((doc["status"], doc["leads"], doc["coverage"]["header_unattested_award_rows"]),
                         ("unavailable", [], 1))

    def test_legacy_absence_missing_national_proof_or_damaged_versioned_archive(self):
        doc, _ = self.report(self.base)
        self.assertEqual(set(doc), {"schema_version", "status", "reason", "coverage", "leads",
                                   "reviewer_check", "limitations"})
        self.assertEqual((doc["status"], doc["reason"], doc["coverage"], doc["leads"]),
                         ("unavailable", "observation_archive_unavailable", None, []))
        unexpected = self.base / "official" / OBSERVATIONS_FILE
        unexpected.write_bytes(b"{}\n")
        self.invalid("--stage-dir", self.base)
        unexpected.unlink()

        source = self.fx.source("alias-proof.csv", row("961", "961"), tender("961"))
        first, _ = self.fx.stage(self.base, source, "proof-first", RELEASE)
        stage, _ = self.fx.stage(first, source, "proof-alias", ALIAS)
        prov = stage / "official" / "provenance.json"
        archive = stage / "official" / OBSERVATIONS_FILE
        good_prov = prov.read_bytes()
        good_rows = archive.read_bytes()
        report, raw = self.report(stage)
        for missing in ("national_records", "raw_field_count"):
            with self.subTest(missing=missing):
                meta = json.loads(good_prov)
                entry, = [e for e in meta["files"] if e["release"] == ALIAS]
                if missing == "national_records":
                    del entry["count"][missing]
                else:
                    del entry[missing]
                prov.write_text(json.dumps(meta), encoding="utf-8")
                withheld, _ = self.report(stage)
                self.assertEqual((withheld["status"], withheld["leads"],
                                  withheld["coverage"]["header_unattested_award_rows"]),
                                 ("unavailable", [], 2))
        prov.write_bytes(good_prov)
        rows = [json.loads(line) for line in good_rows.splitlines()]
        changed = copy.deepcopy(rows)
        alias, = [e for e in changed if e["source_release"] == ALIAS and e["source_record_number"] == "2"]
        alias["values"]["funding_instrument"] = PRIVATE
        archive.write_bytes(b"".join((json.dumps(e) + "\n").encode("utf-8") for e in changed))
        self.invalid("--stage-dir", stage)
        archive.write_bytes(good_rows[:-1] + b'\n{"duplicate":1,"duplicate":2}\n')
        self.invalid("--stage-dir", stage)
        archive.write_bytes(good_rows)
        meta = json.loads(good_prov)
        meta["files"][-1]["count"]["tagum_line_item_rows"] += 1
        prov.write_text(json.dumps(meta), encoding="utf-8")
        self.invalid("--stage-dir", stage)
        prov.write_bytes(good_prov)
        for malformed in (b'{"files":[],"files":[]}', b"\xff",
                          json.dumps({**json.loads(good_prov), "evidence_schema_version": True}).encode("utf-8"),
                          b" " * (8 * 1024 * 1024 + 1)):
            prov.write_bytes(malformed)
            self.invalid("--stage-dir", stage)
        prov.write_bytes(good_prov)
        for malformed in (b"", b"\xff", b'{"a":1e999}', b" " * (2 * 1024 * 1024 + 1) + b"\n"):
            archive.write_bytes(malformed)
            self.invalid("--stage-dir", stage)
        archive.unlink()
        self.invalid("--stage-dir", stage)
        archive.mkdir()
        self.invalid("--stage-dir", stage)
        archive.rmdir()
        archive.write_bytes(good_rows)
        self.assertEqual(self.report(stage), (report, raw))

    def test_explicit_stage_once_bad_arguments_and_unsafe_path_refuse_privately(self):
        for args in ((), ("--stage", self.base), ("--stage-dir", self.base, "--stage-dir", self.base),
                     ("--original", PRIVATE), ("--stage-dir", self.base, "--output", PRIVATE),
                     ("--stage-dir",)):
            with self.subTest(args=args):
                self.invalid(*args, usage=True)
        directory = self.root / "nested"
        directory.mkdir()
        for path in ("", "-", "https://invalid.example/" + PRIVATE, "//invalid.example/share/" + PRIVATE,
                     "C:relative", directory / ".." / self.base.name, self.base / "official",
                     self.base / "official" / "provenance.json", self.root / "missing-stage"):
            with self.subTest(path=path):
                self.invalid("--stage-dir", path)

    def test_independent_cli_output_guard_refuses_malformed_role_coverage_citation_and_limits(self):
        source = self.fx.source("adapter-source.csv", row("971", "971"), tender("971"))
        one, _ = self.fx.stage(self.base, source, "adapter-first", RELEASE)
        stage, _ = self.fx.stage(one, source, "adapter-alias", ALIAS)
        report, raw = self.report(stage)
        original = {key: report[key] for key in ("schema_version", "status", "coverage", "leads")}
        bootstrap = f"""
import contextlib, copy, io, json, sys
from unittest.mock import patch
sys.path.insert(0, {str(TOOLS.parent)!r})
import award_line_item_budget_audit as engine
from tools import audit_award_line_item_budgets as cli
good=json.loads({json.dumps(original,ensure_ascii=True)!r})
raw={raw!r}
args=sys.argv[1:]
def run(value,limit=None):
    stdout,stderr=io.StringIO(),io.StringIO()
    with contextlib.ExitStack() as stack:
        stack.enter_context(contextlib.redirect_stdout(stdout))
        stack.enter_context(contextlib.redirect_stderr(stderr))
        stack.enter_context(patch.object(engine,'audit_award_line_item_budgets',return_value=value))
        if limit:
            stack.enter_context(patch.object(cli,limit[0],limit[1]))
        code=cli.main(args)
    return code,stdout.getvalue(),stderr.getvalue()
assert run(good)==(0,raw,'')
cases=[]
def edit(path,value):
    bad=copy.deepcopy(good)
    target=bad
    for key in path[:-1]:
        target=target[key]
    target[path[-1]]=value
    cases.append(bad)
lead=('leads',0)
obs=(*lead,'observations',0)
edit(('extra',),{PRIVATE!r})
edit(('schema_version',),True)
edit(('status',),'unavailable')
edit(('coverage','source_rows'),999)
edit(('coverage','flagged_awards'),0)
edit((*lead,'case_id'),'philgeps:tender:971')
edit((*lead,'other_recorded_budgeted_line_count'),0)
edit((*lead,'other_recorded_budgeted_line_count'),True)
# The exact physical inventory has two rows per alias: one selected and
# one other line. Two supporting lines cannot fit in either alias.
edit((*lead,'other_recorded_budgeted_line_count'),2)
edit((*lead,'difference_centavos'),'2')
edit((*lead,'item_budget_centavos'),'3000000')
edit((*lead,'contract_amount_centavos'),'10000001')
edit((*lead,'approved_budget_centavos'),'2999999')
edit((*lead,'raw_cells','award_notice_status'),'Cancel')
edit((*lead,'raw_cells','item_budget_php'),'1,25.00')
edit((*lead,'raw_cells','unreported'),{PRIVATE!r})
edit((*lead,'raw_cells','awardee'),'\\u202e'+{PRIVATE!r})
edit((*lead,'fingerprint_fields'),good['leads'][0]['fingerprint_fields'][:-1])
edit((*lead,'source_sha256'),'f'*64)
edit((*obs,'source_release'),'2027Q3')
edit((*obs,'source_record_number'),'01')
edit((*obs,'raw_award_reference'),'999')
edit((*obs,'path'),{PRIVATE!r})
edit((*lead,'observations'),good['leads'][0]['observations'][:1])
edit((*lead,'observations'),[good['leads'][0]['observations'][0]]*2)
faults=[run(case) for case in cases]
faults += [run(good,limit) for limit in (
    ('_MAX_LEADS',0),('_MAX_CITATIONS',1),('_MAX_LEAD_CHARS',1))]
for code,output,error in faults:
    assert code==1 and output==''
    assert json.loads(error)=={{'status':'error','error':'invalid_or_incomplete_stage'}}
print(json.dumps({{'refused':len(faults),'positive':1}}))
"""
        result = self.invoke("--stage-dir", stage, bootstrap=bootstrap)
        self.assertEqual((result.returncode, result.stderr, json.loads(result.stdout)), (0, "", {
            "refused": 28, "positive": 1,
        }))
        self.assertEqual(self.report(stage), (report, raw))


if __name__ == "__main__":
    unittest.main()
