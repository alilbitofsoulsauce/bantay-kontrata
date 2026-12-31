"""Actual offline process tests for repeated Award fingerprint original replay."""
from collections import Counter
import copy
import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import test_refresh_official as staging
import test_award_repeated_fingerprints_cli as fixture
from refresh_official import COLUMNS, HEADER_ALIASES
from source_observations import OBSERVATIONS_FILE, sha256
from tools import audit_award_repeated_fingerprints as audit_cli


TOOLS = Path(__file__).resolve().parents[1] / "tools"
CLI = TOOLS / "verify_award_repeated_fingerprint_source_row.py"
OLD_SINGLE = TOOLS / "verify_source_row.py"
OLD_BATCH = TOOLS / "verify_source_rows.py"
SCHEMA = "bantay-award-repeated-fingerprint-source-locator/v1"
FIELDS = [
    "award_reference", "buyer", "bid_reference", "solicitation_number",
    "notice_title", "classification", "procurement_mode", "published_date",
    "closing_date", "approved_budget_php", "line_item_number", "item_name",
    "quantity", "unit_of_measure", "item_budget_php", "award_title", "awardee",
    "award_date", "award_published_date", "contract_amount_php", "award_notice_status",
]
OLD_FIELDS = ["award_reference", "bid_reference", "award_notice_status",
              "notice_to_proceed_date", "contract_end_date"]
OLD_AUDIT = "award_ntp_contract_end_chronology_audit"
PROV, ARCHIVE = Path("official/provenance.json"), Path("official") / OBSERVATIONS_FILE
RELEASE, ALIAS, OTHER = "2026Q4", "2027Q2", "2027Q1"
PRIVATE = "PRIVATE_UNRELATED_SOURCE_ROW_OR_PATH"
SELECTED = 'Selected "quoted", Café &amp; 工'
PAYEE = 'Café &amp; 工 Synthetic Supplier'
OTHER_LINE = "PRIVATE_OTHER_NUMBERED_LINE"
ERROR = {"status": "error", "error": "invalid_or_incomplete_input"}
ARG_ERROR = {"status": "error", "error": "invalid_arguments"}


def selected(ref, **extra):
    return fixture.record(ref, title=SELECTED,
                          **{"Awardee Organization Name": PAYEE, **extra})


def raw_cells(row, fields=FIELDS):
    headings = {name: heading for heading, name in COLUMNS.items()}
    return {name: row[headings[name]] for name in fields}


def events(stage):
    return [json.loads(line) for line in (stage / ARCHIVE).read_text(encoding="utf-8").splitlines()]


def manifest(stage):
    return json.loads((stage / PROV).read_text(encoding="utf-8"))


def write_stage(stage, rows, meta=None):
    """Only disposable synthetic stage edits; preserve each edition's declared retained count."""
    (stage / ARCHIVE).write_bytes(b"".join(
        (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        for row in rows))
    meta = manifest(stage) if meta is None else meta
    counts = Counter((r["source_release"], r["source_sha256"]) for r in rows)
    for entry in meta["files"]:
        entry["count"]["tagum_line_item_rows"] = counts[entry["release"], entry["source_sha256"]]
    (stage / PROV).write_bytes(json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8") + b"\n")


class AwardRepeatedFingerprintSourceVerifierCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)
        cls.fx = f
        cls.root = f.root
        cls.base = f.fixture_base()
        line2 = selected("604", **{"Line Item No": "2", "Item Name": OTHER_LINE,
                                  "Award Title": OTHER_LINE})
        cls.a_rows = [
            selected("999", **{"Procuring Entity (PE)": "OTHER BUYER",
                               "Notice Title": PRIVATE + "\r\nprior multiline physical record"}),
            selected(" 00601 "), selected("602"), selected("601"),
            fixture.tender_only(selected("")),
            fixture.tender_only(line2),
            line2,
            fixture.record("701", bid="710", title=PRIVATE),
            selected("601", **{"Procuring Entity (PE)": "OTHER BUYER", "Award Title": PRIVATE}),
        ]
        cls.a = f.source("selected original.csv", *cls.a_rows)
        # Real mixed encoding: UTF-8 characters remain; invalid UTF-8 e9 is
        # decoded using the importer's CP1252 cell fallback. A re-saved UTF-8
        # file may look identical but is not the cited raw original.
        body = cls.a.read_bytes()
        assert b"Caf\xc3\xa9" in body and "工".encode("utf-8") in body
        cls.a.write_bytes(body.replace(b"Caf\xc3\xa9", b"Caf\xe9"))
        cls.b = f.source("other original.csv", fixture.record("702", bid="710", title=PRIVATE))
        cls.first, _ = f.stage(cls.base, cls.a, "first", RELEASE)
        second, _ = f.stage(cls.first, cls.b, "other", OTHER)
        cls.stage, _ = f.stage(second, cls.a, "aliased", ALIAS)
        cls.digest = sha256(cls.a)
        cls.other_digest = sha256(cls.b)
        report = audit_cli.report(cls.stage)
        if ([m["award_reference"] for m in report["leads"][0]["members"]] != ["601", "602"]
                or len(report["leads"]) != 1):
            raise AssertionError("Fixture needs exactly the two-member original group")
        cls.lead = report["leads"][0]
        cls.loc = cls.locator(cls.stage, cls.a)
        cls.positive = raw_cells(cls.a_rows[1])

    @staticmethod
    def locator(stage, source, *, case="philgeps:award:601", bid="610", line="1",
                first="601", release=RELEASE, ordinal="2"):
        return {
            "schema": SCHEMA, "case_id": case, "bid_reference": bid,
            "line_item_number": line, "group_first_award_reference": first,
            "source_release": release, "source_sha256": sha256(source),
            "source_record_number": ordinal, "stage_provenance_sha256": sha256(stage / PROV),
            "stage_observation_sha256": sha256(stage / ARCHIVE),
            "fields": FIELDS,
        }

    def tree(self):
        return {p.relative_to(self.root): (p.lstat().st_mtime_ns, p.lstat().st_size,
                   sha256(p) if p.is_file() else None) for p in self.root.rglob("*")}

    def save(self, value, name="source-locator.json"):
        path = self.root / name
        raw = json.dumps(value, ensure_ascii=True).encode("ascii") if isinstance(value, dict) else value
        path.write_bytes(raw)
        return path

    def args(self, *, stage=None, source=None, loc=None):
        if loc is None:
            loc = self.save(self.loc)
        elif isinstance(loc, (dict, bytes)):
            loc = self.save(loc)
        return ["--stage-dir", self.stage if stage is None else stage,
                "--source-file", self.a if source is None else source,
                "--locator-file", loc]

    def invoke(self, *args, tool=CLI, script=None):
        before = self.tree()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("BANTAY_")}
        env.update(BANTAY_DATA_DIR=str(self.root / "never-implicit-data"),
                   BANTAY_DB_PATH=str(self.root / "never-private-review.sqlite"))
        command = [sys.executable, "-I", "-B", "-X", "utf8"]
        command += ["-c", script] if script is not None else [str(tool)]
        run = subprocess.run([*command, *map(str, args)], cwd=self.root, env=env,
                             capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(self.tree(), before)
        for forbidden in (PRIVATE, OTHER_LINE, str(self.root), "never-implicit-data",
                          "never-private-review", "Fictional Supplier", "Traceback"):
            self.assertNotIn(forbidden, run.stdout + run.stderr)
        return run

    def match(self, cells=None, **args):
        expected = self.positive if cells is None else cells
        run = self.invoke(*self.args(**args))
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        doc = json.loads(run.stdout)
        self.assertEqual(doc, {"schema_version": 1, "status": "matched", "cells": expected})
        self.assertEqual(list(doc["cells"]), FIELDS)
        self.assertEqual(len(doc["cells"]), 21)
        # The complete scope was checked, but only the selected raw values
        # leave this command (no locator echo, stage inventory or other cells).
        for field in ("contract_effectivity_date", "contract_end_date", "notice_to_proceed_date",
                      "funding_instrument", "fingerprint_fields", "members", "observations"):
            self.assertNotIn(field, doc["cells"])
        self.assertNotIn("source_sha256", run.stdout)
        self.assertNotIn("stage_provenance_sha256", run.stdout)
        return run.stdout

    def refuse(self, *, status=None, usage=False, raw_args=None, **args):
        run = self.invoke(*(self.args(**args) if raw_args is None else raw_args))
        for forbidden in ("Selected", "Synthetic Supplier", '"cells"', '"locator"', '"leads"', '"coverage"'):
            self.assertNotIn(forbidden, run.stdout + run.stderr)
        if status is not None:
            self.assertEqual((run.returncode, run.stderr), (1, ""))
            self.assertEqual(json.loads(run.stdout), {"schema_version": 1, "status": status})
        else:
            self.assertEqual((run.returncode, run.stdout, json.loads(run.stderr)),
                             (2 if usage else 1, "", ARG_ERROR if usage else ERROR))
        return run

    def copy_stage(self, name):
        return shutil.copytree(self.stage, self.root / name)

    def check_lead(self, stage, source=None, *, release=RELEASE, ordinal="2"):
        source = self.a if source is None else source
        doc = audit_cli.report(stage)
        chosen = [lead for lead in doc["leads"] if lead["source_sha256"] == sha256(source)
                  and lead["bid_reference"] == "610" and lead["line_item_number"] == "1"]
        lead, = chosen
        self.assertEqual(lead["members"][0]["award_reference"], "601")
        member, = [m for m in lead["members"] if m["case_id"] == "philgeps:award:601"]
        self.assertIn((release, ordinal), [(o["source_release"], o["source_record_number"])
                                          for o in member["observations"]])
        return lead

    def test_exact_literal_21_cells_original_alias_relative_and_resave(self):
        # Header-exclusive logical row 2 follows a quoted multiline nonbuyer
        # row. Other Bid, same-number nonbuyer Award and the other line remain
        # outside the selected raw result.
        loc = self.loc
        self.assertEqual(len(loc), 11)
        first = self.match()
        self.assertEqual(json.loads(first)["cells"]["award_reference"], " 00601 ")
        self.assertEqual(json.loads(first)["cells"]["bid_reference"], " 00610 ")
        self.assertEqual(json.loads(first)["cells"]["awardee"], PAYEE)
        path = self.save(loc)
        self.assertEqual(first, self.match(stage=self.stage.name, source=self.a.name, loc=path.name))
        renamed = self.root / "same exact original bytes.txt"
        renamed.write_bytes(self.a.read_bytes())
        self.assertEqual(first, self.match(source=renamed))
        alias = self.locator(self.stage, self.a, release=ALIAS)
        self.assertEqual(first, self.match(loc=alias))
        second = self.locator(self.stage, self.a, case="philgeps:award:602", ordinal="3", release=ALIAS)
        self.match(raw_cells(self.a_rows[2]), loc=second)
        repeat = self.locator(self.stage, self.a, ordinal="4")
        self.match(raw_cells(self.a_rows[3]), loc=repeat)
        # Exact stage and original hashes are distinct from decoded equality.
        renamed.write_bytes(self.a.read_bytes().replace(b"Caf\xe9", b"Caf\xc3\xa9"))
        self.assertNotEqual(sha256(renamed), self.digest)
        self.refuse(source=renamed, status="mismatch")
        self.refuse(source=self.b, status="mismatch")
        self.refuse(source=self.root / "missing original.csv", status="unavailable")
        self.refuse(stage=self.root / "missing stage", status="unavailable")

    def test_tsv_known_header_alias_and_optional_unavailable_bound_exactly(self):
        # Actual TSV/BOM/known alternate headers with one permitted absent
        # optional column. The selected 21 values are still literal mapped cells.
        rows = self.a_rows[:3]
        headings = [HEADER_ALIASES.get(h, h) for h in COLUMNS if h != "Calendar Type"]
        source = self.root / "known-layout.tsv"
        mapped = [{HEADER_ALIASES.get(h, h): v for h, v in row.items() if h != "Calendar Type"} for row in rows]
        with source.open("w", encoding="utf-8-sig", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=headings, delimiter="\t")
            writer.writeheader()
            writer.writerows(mapped)
        source.write_bytes(source.read_bytes().replace(b"Caf\xc3\xa9", b"Caf\xe9"))
        stage, _ = self.fx.stage(self.base, source, "known-layout-tsv", RELEASE)
        lead = self.check_lead(stage, source)
        self.assertNotIn("calendar_type", lead["fingerprint_fields"])
        self.match(raw_cells(rows[1]), stage=stage, source=source, loc=self.locator(stage, source))
        meta = manifest(stage)
        edition, = [e for e in meta["files"] if e["source_sha256"] == sha256(source)]
        self.assertEqual((edition["raw_field_count"], edition["column_separator"],
                          edition["unavailable_optional_fields"]),
                         (len(COLUMNS) - 1, "tab", ["calendar_type"]))

    def test_exact_stage_raw_pin_drift_and_malformed_evidence_do_not_fallback(self):
        for name in (PROV, ARCHIVE):
            stage = self.copy_stage("raw-pin-" + name.stem)
            path = stage / name
            good = path.read_bytes()
            altered = good.replace(b"\r\n", b"\n") if b"\r\n" in good else good.replace(b"\n", b"\r\n")
            self.assertNotEqual(good, altered)
            loc = self.locator(stage, self.a)
            path.write_bytes(altered)
            self.assertEqual(self.check_lead(stage), self.lead)
            self.refuse(stage=stage, loc=loc, status="mismatch")
            # Newly and explicitly pinned equivalent transport can verify;
            # the old locator cannot silently retarget a different stage.
            self.match(stage=stage, loc=self.locator(stage, self.a))
        for name in (PROV, ARCHIVE):
            stage = self.copy_stage("damaged-" + name.stem)
            path = stage / name
            raw = path.read_bytes()
            path.write_bytes(b'{"duplicate":1,"duplicate":2}\n')
            self.refuse(stage=stage, loc=self.locator(stage, self.a), status="unavailable")
            path.write_bytes(raw)
            loc = self.locator(stage, self.a)
            path.unlink()
            self.refuse(stage=stage, loc=loc, status="unavailable")
        legacy = {**self.loc, "stage_provenance_sha256": sha256(self.base / PROV)}
        self.refuse(stage=self.base, loc=legacy, status="unavailable")

    def test_forged_pins_still_require_all_same_bid_lines_and_all_37_fields(self):
        # No selected 21 cell changes, and the actual strict staged audit
        # continues to emit the selected member and a genuine-looking group.
        # Recompute both raw stage pins to rule out a simple stale-hash check.
        for variant in ("drop-repeated-member-row", "drop-other-line", "change-unshown-other-line",
                        "change-all-group-unshown", "reassign-other-line-bid", "relocate-other-line",
                        "fabricate-extra-bid-row", "change-tender-only"):
            with self.subTest(variant=variant):
                stage = self.copy_stage("forged-" + variant)
                transformed = []
                for event in events(stage):
                    if event["source_sha256"] != self.digest:
                        transformed.append(event)
                        continue
                    n, v = event["source_record_number"], event["values"]
                    if (variant == "drop-repeated-member-row" and n == "4"
                            or variant == "drop-other-line" and n == "7"):
                        continue
                    if variant == "change-unshown-other-line" and n == "7":
                        v["contract_effectivity_date"] = "22/10/2026"
                    elif variant == "change-all-group-unshown" and n in ("2", "3", "4"):
                        v["notice_to_proceed_date"] = "23/10/2026"
                    elif variant == "reassign-other-line-bid" and n in ("6", "7"):
                        # Competing line context is moved out of the selected
                        # recorded Bid without changing the edition count.
                        v["bid_reference"] = "990"
                        event["case_ids"]["tender"] = "philgeps:tender:990"
                    elif variant == "relocate-other-line" and n in ("7", "8"):
                        event["source_record_number"] = "8" if n == "7" else "7"
                    elif variant == "fabricate-extra-bid-row" and n == "8":
                        # Replace unrelated same-file row with a fabricated
                        # additional Award on an existing numbered line.
                        fabricated = raw_cells(selected("799", **{"Line Item No": "2",
                            "Item Name": OTHER_LINE, "Award Title": OTHER_LINE}), list(COLUMNS.values()))
                        v.update(fabricated)
                        event["case_ids"] = {"award": "philgeps:award:799", "tender": "philgeps:tender:610"}
                    elif variant == "change-tender-only" and n == "5":
                        # Non-award row has no member key; unshown exact cell
                        # text must still reconcile with the original scope.
                        v["award_reference"] = "0"
                    transformed.append(event)
                write_stage(stage, transformed)
                lead = self.check_lead(stage)
                self.assertEqual(lead["raw_cells"], self.lead["raw_cells"])
                locator = self.locator(stage, self.a)
                self.assertNotEqual(locator["stage_observation_sha256"], self.loc["stage_observation_sha256"])
                self.refuse(stage=stage, loc=locator, status="mismatch")

    def test_forged_omitted_group_award_on_another_bid_or_line_is_not_replayed(self):
        # With the supplied original intact the extra same-Award row defeats
        # a complete consistent one-line Award scope. Dropping it can fool
        # the stage-only audit even with recomputed raw pins. Full union replay
        # must consider this Award on ANY recorded Bid/line in the original.
        for variant in ("other-bid", "other-line"):
            with self.subTest(variant=variant):
                if variant == "other-bid":
                    sibling = fixture.record("601", bid="990", title=SELECTED,
                                             **{"Awardee Organization Name": PAYEE})
                else:
                    sibling = selected("601", **{"Line Item No": "2", "Item Name": OTHER_LINE})
                source = self.fx.source("original-with-" + variant + ".csv", *self.a_rows[:3], sibling)
                stage, _ = self.fx.stage(self.base, source, "scope-" + variant, RELEASE)
                before = audit_cli.report(stage)
                self.assertEqual(before["leads"], [])
                changed = [e for e in events(stage) if not
                           (e["source_sha256"] == sha256(source) and e["source_record_number"] == "4")]
                write_stage(stage, changed)
                self.check_lead(stage, source)
                self.refuse(stage=stage, source=source, loc=self.locator(stage, source), status="mismatch")

    def test_other_digest_or_unclaimed_bid_is_not_authenticated_by_selected_replay(self):
        # Changes to an unrelated row are outside the union for this exact
        # supplied original, while the re-run audit remains consistent. A hit
        # still reports only the selected 21 values, not archive authenticity.
        for variant in ("same-digest-unrelated-bid", "other-digest"):
            stage = self.copy_stage("outside-scope-" + variant)
            edited = events(stage)
            for event in edited:
                if (variant == "same-digest-unrelated-bid" and event["source_sha256"] == self.digest
                        and event["source_record_number"] == "8"
                        or variant == "other-digest" and event["source_sha256"] == self.other_digest):
                    event["values"]["award_title"] = PRIVATE + " separately changed"
            write_stage(stage, edited)
            self.assertEqual(self.check_lead(stage)["raw_cells"], self.lead["raw_cells"])
            # No inference for another digest or an unrelated Bid; do not
            # emit its private changed literal or any sibling reference.
            self.match(stage=stage, loc=self.locator(stage, self.a))

    def test_typed_group_citation_and_release_metadata_must_be_exact(self):
        for field, value in (
            ("source_release", "2027Q3"), ("source_record_number", "99999"),
            ("source_record_number", "3"), ("case_id", "philgeps:award:602"),
            ("case_id", "philgeps:award:604"), ("bid_reference", "710"),
            ("line_item_number", "2"), ("group_first_award_reference", "600"),
            ("source_sha256", "f" * 64), ("stage_provenance_sha256", "f" * 64),
            ("stage_observation_sha256", "f" * 64),
        ):
            with self.subTest(field=field, value=value):
                self.refuse(loc={**self.loc, field: value}, status="mismatch")
        alias_absent = self.locator(self.first, self.a, release=ALIAS)
        self.refuse(stage=self.first, loc=alias_absent, status="mismatch")
        # Valid non-member anchor even with exact stage/source metadata.
        other_line = self.locator(self.stage, self.a, case="philgeps:award:604", line="2",
                                 first="604", ordinal="7")
        self.refuse(loc=other_line, status="mismatch")
        # One alias cannot silently replace the selected alias's exact cells.
        stage = self.copy_stage("changed-alias")
        changed = events(stage)
        event, = [e for e in changed if e["source_release"] == ALIAS and e["source_record_number"] == "7"]
        event["values"]["contract_effectivity_date"] = "22/10/2026"
        write_stage(stage, changed)
        self.refuse(stage=stage, loc=self.locator(stage, self.a), status="unavailable")

    def test_valid_looking_stage_metadata_cannot_relabel_actual_original_structure(self):
        for variant in ("source-bytes", "national-count", "separator", "missing-source-bytes"):
            with self.subTest(variant=variant):
                stage = self.copy_stage("metadata-" + variant)
                meta = manifest(stage)
                for e in meta["files"]:
                    if e["source_sha256"] != self.digest:
                        continue
                    if variant == "source-bytes":
                        e["source_bytes"] += 1
                    elif variant == "national-count":
                        e["count"]["national_records"] += 1
                    elif variant == "separator":
                        e["column_separator"] = "tab"
                    else:
                        e.pop("source_bytes")
                (stage / PROV).write_bytes(json.dumps(meta, ensure_ascii=False).encode("utf-8") + b"\n")
                self.check_lead(stage)
                self.refuse(stage=stage, loc=self.locator(stage, self.a),
                            status="unavailable" if variant == "missing-source-bytes" else "mismatch")

    def test_metadata_16kib_bom_duplicate_and_strict_role_and_shape(self):
        raw = json.dumps(self.loc, ensure_ascii=True).encode("ascii")
        for prefix in (b"", b"\xef\xbb\xbf"):
            for size in (16384, 16385):
                with self.subTest(bom=bool(prefix), size=size):
                    body = (prefix + raw).ljust(size, b" ")
                    if size == 16384:
                        self.match(loc=body)
                    else:
                        self.refuse(loc=body)
        bad = (
            {**self.loc, "schema": "other-schema"},
            {**self.loc, "case_id": "philgeps:tender:601"},
            {**self.loc, "case_id": "philgeps:award:0601"},
            {**self.loc, "bid_reference": "0610"},
            {**self.loc, "line_item_number": 1},
            {**self.loc, "group_first_award_reference": "0601"},
            {**self.loc, "source_record_number": "02"},
            {**self.loc, "source_record_number": 2},
            {**self.loc, "source_record_number": True},
            {**self.loc, "source_release": "2026Q5"},
            {**self.loc, "source_sha256": self.digest.upper()},
            {**self.loc, "stage_observation_sha256": "f" * 64 + "\n"},
            {**self.loc, "fields": list(reversed(FIELDS))},
            {**self.loc, "fields": OLD_FIELDS},
            {**self.loc, "dashboard_snapshot_id": "f" * 64},
            {**self.loc, "raw_cells": self.positive},
            {k: v for k, v in self.loc.items() if k != "stage_provenance_sha256"},
            rb'{"\u0073chema":"' + PRIVATE.encode() + b'",' + raw[1:],
            raw[:-1] + b',"source_record_number":"2"}',
            b"\xef\xbb\xbf\xef\xbb\xbf" + raw,
            b"\xff" + raw, b"[]", b'{"schema":NaN}', raw + b"extra",
        )
        for variant in bad:
            with self.subTest(kind=type(variant).__name__, number=bad.index(variant)):
                self.refuse(loc=variant)

    def test_exact_once_arguments_and_unsafe_paths_report_generic_errors(self):
        args = self.args()
        for malformed in ((), args[:-2], args[2:], [*args, "--source-file", self.a],
                          [*args, "--locator-file", self.save(self.loc)], [*args, "--stage-dir", self.stage],
                          ["--stage", *args[1:]], ["--stage-dir", "", *args[2:]], [*args, "--output", PRIVATE]):
            self.refuse(raw_args=malformed, usage=True)
        for path, role in (
            ("https://example.invalid/" + PRIVATE, "stage"),
            ("//invalid.example/share/" + PRIVATE, "source"),
            ("private:stream", "loc"), ("C:relative", "source"),
            (self.root / ".." / self.root.name / self.a.name, "source"),
            (self.root / ".." / self.root.name / "source-locator.json", "loc"),
            ("-", "stage"),
        ):
            with self.subTest(path=path, role=role):
                self.refuse(**{role: path})
        self.refuse(loc=self.root / "missing-locator.json")
        self.refuse(loc=self.root)
        self.refuse(source=self.root, status="unavailable")
        linked_source, linked_locator = self.root / "linked-source.csv", self.root / "linked-locator.json"
        linked_stage = self.root / "linked-stage"
        path = self.save(self.loc)
        try:
            linked_source.symlink_to(self.a)
            linked_locator.symlink_to(path)
            linked_stage.symlink_to(self.stage, target_is_directory=True)
        except (OSError, NotImplementedError):
            return
        self.refuse(source=linked_source, status="unavailable")
        self.refuse(stage=linked_stage, status="unavailable")
        self.refuse(loc=linked_locator)

    def test_old_single_and_batch_protected_roles_exact_byte_parity(self):
        old = {
            "schema_version": 1, "source_system": "philgeps_quarterly", "audit": OLD_AUDIT,
            "selection_key": self.loc["case_id"], "case_id": self.loc["case_id"],
            "source_release": RELEASE, "source_sha256": self.digest, "source_record_number": "2",
            "fields": OLD_FIELDS,
        }
        alias = {**old, "selection_key": "philgeps:award:602", "case_id": "philgeps:award:602",
                 "source_release": ALIAS, "source_record_number": "3"}
        p1, p2 = self.save(old, "old-first.json"), self.save(alias, "old-second.json")
        one = ["--stage-dir", self.stage, "--source-file", self.a, "--locator-file", p1]
        many = ["--stage-dir", self.stage, "--pair", p1, self.a, "--pair", p2, self.a]
        first, batch = self.invoke(*one, tool=OLD_SINGLE), self.invoke(*many, tool=OLD_BATCH)
        expected_old = {"schema_version": 1, "status": "matched", "cells": raw_cells(self.a_rows[1], OLD_FIELDS)}
        self.assertEqual((first.returncode, first.stderr, json.loads(first.stdout)), (0, "", expected_old))
        self.assertEqual(first.stdout, json.dumps(expected_old, ensure_ascii=True, indent=2) + "\n")
        self.assertEqual((batch.returncode, batch.stderr, json.loads(batch.stdout)), (0, "", {
            "schema_version": 1, "results": [
                {"index": 1, "status": "matched", "locator": old, "cells": raw_cells(self.a_rows[1], OLD_FIELDS)},
                {"index": 2, "status": "matched", "locator": alias, "cells": raw_cells(self.a_rows[2], OLD_FIELDS)},
            ],
        }))
        self.match()
        self.refuse(loc=old)
        foreign = self.invoke(*self.args(), tool=OLD_SINGLE)
        self.assertEqual((foreign.returncode, foreign.stdout, json.loads(foreign.stderr)), (1, "", ERROR))
        self.assertEqual(self.invoke(*one, tool=OLD_SINGLE).stdout, first.stdout)
        self.assertEqual(self.invoke(*many, tool=OLD_BATCH).stdout, batch.stdout)

    def test_independent_adapter_result_guard_refuses_malformed_or_extra_cells(self):
        expected = {"schema_version": 1, "status": "matched", "cells": self.positive}
        script = f"""
import contextlib,copy,io,json,sys
from unittest.mock import patch
sys.path.insert(0,{str(TOOLS.parent)!r})
import award_repeated_fingerprint_source_verifier as engine
from tools import verify_award_repeated_fingerprint_source_row as cli
good=json.loads({json.dumps(expected,ensure_ascii=True)!r})
args=sys.argv[1:]
def run(reply,limit=False):
    out,err=io.StringIO(),io.StringIO()
    with contextlib.ExitStack() as stack:
        stack.enter_context(contextlib.redirect_stdout(out))
        stack.enter_context(contextlib.redirect_stderr(err))
        stack.enter_context(patch.object(engine,'verify_award_repeated_fingerprint_source_row',return_value=reply))
        if limit:
            stack.enter_context(patch.object(cli,'_MAX_CELL_CHARS',1))
        status=cli.main(args)
    return status,out.getvalue(),err.getvalue()
status,out,err=run(good)
assert (status,json.loads(out),err)==(0,good,'')
for st in ('mismatch','unavailable'):
    reply={{'schema_version':1,'status':st}}
    code,output,error=run(reply)
    assert (code,json.loads(output),error)==(1,reply,'')
faults=[]
def edit(path,value):
    result=copy.deepcopy(good)
    cur=result
    for key in path[:-1]:
        cur=cur[key]
    cur[path[-1]]=value
    faults.append(result)
edit(('extra',),{PRIVATE!r})
edit(('schema_version',),True)
edit(('status',),'error')
edit(('cells','unreported'),{PRIVATE!r})
edit(('cells','buyer'),'OTHER BUYER')
edit(('cells','award_notice_status'),'Cancel')
edit(('cells','bid_reference'),'0')
edit(('cells','line_item_number'),'01')
edit(('cells','award_reference'),3)
edit(('cells','contract_amount_php'),'1,25.00')
edit(('cells','quantity'),'0')
edit(('cells','award_date'),'31/02/2026')
edit(('cells','awardee'),'\\u202e'+{PRIVATE!r})
edit(('cells','notice_title'),'')
edit(('cells',),dict(reversed(list(good['cells'].items()))))
faults += [{{'schema_version':1,'status':'mismatch','cells':good['cells']}},
           {{'schema_version':1,'status':'unavailable','locator':{PRIVATE!r}}},
           {{'schema_version':1,'status':'matched'}}]
results=[run(f) for f in faults]+[run(good,limit=True)]
for code,output,error in results:
    assert code==1 and output=='' and json.loads(error)=={ERROR!r}
print(json.dumps({{'refused':len(results),'positive':3}}))
"""
        result = self.invoke(*self.args(), script=script)
        self.assertEqual((result.returncode, result.stderr, json.loads(result.stdout)), (0, "", {
            "refused": 19, "positive": 3,
        }))


if __name__ == "__main__":
    unittest.main()
