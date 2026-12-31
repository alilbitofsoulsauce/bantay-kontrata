"""Offline original-source replay for one exact Award-vs-item-budget citation."""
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
import test_award_line_item_budgets_cli as fixture
from test_award_repeated_fingerprint_source_verifier_cli import events, manifest, write_stage
from refresh_official import COLUMNS, HEADER_ALIASES
from source_observations import OBSERVATIONS_FILE, sha256
from tools.audit_award_line_item_budgets import report as audit_report
from tools.audit_award_repeated_fingerprints import report as repeated_report


TOOLS = Path(__file__).resolve().parents[1] / "tools"
CLI = TOOLS / "verify_award_line_item_budget_source_row.py"
REPEATED = TOOLS / "verify_award_repeated_fingerprint_source_row.py"
OLD_SINGLE = TOOLS / "verify_source_row.py"
OLD_BATCH = TOOLS / "verify_source_rows.py"
SCHEMA = "bantay-award-line-item-budget-source-locator/v1"
REPEATED_SCHEMA = "bantay-award-repeated-fingerprint-source-locator/v1"
FIELDS = ["award_reference", "buyer", "bid_reference", "solicitation_number", "notice_title",
          "classification", "procurement_mode", "published_date", "closing_date",
          "approved_budget_php", "line_item_number", "item_name", "quantity", "unit_of_measure",
          "item_budget_php", "award_title", "awardee", "award_date", "award_published_date",
          "contract_amount_php", "award_notice_status"]
OLD_FIELDS = ["award_reference", "bid_reference", "award_notice_status",
              "notice_to_proceed_date", "contract_end_date"]
PROV, ARCHIVE = Path("official/provenance.json"), Path("official") / OBSERVATIONS_FILE
RELEASE, ALIAS, OTHER = "2026Q4", "2027Q2", "2027Q1"
BID = " 00610 "
PRIVATE = "SYNTHETIC_OUTSIDE_ITEM_REPLAY_OR_PRIVATE_PATH"
OTHER_LINE = "SYNTHETIC_OTHER_NUMBERED_LINE_ONLY"
TITLE = 'Selected pumps, "Café" &amp; 工'
PAYEE = 'Café &amp; 工 Synthetic supplier'
ERROR = {"status": "error", "error": "invalid_or_incomplete_input"}
ARG_ERROR = {"status": "error", "error": "invalid_arguments"}


def selected(ref, **overrides):
    return fixture.row(ref, BID, item=" 20,000.00 ", contract="₱ 20,000.01",
                       title=TITLE, **{"Awardee Organization Name": PAYEE, **overrides})


def supporting(**overrides):
    return fixture.tender(BID, item="80,000.00", title=TITLE,
                          **{"Item Name": OTHER_LINE, **overrides})


def raw_cells(row, fields=FIELDS):
    headings = {value: key for key, value in COLUMNS.items()}
    return {key: row[headings[key]] for key in fields}


def replace_values(event, raw, *, award, bid):
    event["values"] = raw_cells(raw, list(COLUMNS.values()))
    event["case_ids"] = {}
    if award:
        event["case_ids"]["award"] = "philgeps:award:" + award
    if bid:
        event["case_ids"]["tender"] = "philgeps:tender:" + bid


class AwardLineItemBudgetSourceVerifierCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = staging.RefreshSnapshotTests()
        f.setUp()
        cls.addClassCleanup(f.doCleanups)
        cls.fx = f
        cls.root = f.root
        cls.base = f.fixture_base()
        primary = selected(" 00610 ")
        duplicate = selected("610")
        other_award = selected("612")
        line2 = fixture.row("611", BID, "2", "80,000.00", "70,000.00", title=TITLE,
                            **{"Item Name": OTHER_LINE, "Award Title": OTHER_LINE})
        cls.a_rows = [
            selected("999", **{"Procuring Entity (PE)": "OTHER BUYER",
                               "Notice Title": PRIVATE + "\r\nprior quoted physical line"}),
            primary, duplicate, other_award, supporting(), line2,
            fixture.row("701", "710", title=PRIVATE),
            selected("610", **{"Procuring Entity (PE)": "OTHER BUYER", "Award Title": PRIVATE}),
        ]
        cls.a = f.source("exact selected original.csv", *cls.a_rows)
        # A true mixed byte stream with some CP1252 and some UTF-8 cells.
        raw = cls.a.read_bytes()
        assert b"Caf\xc3\xa9" in raw and "工".encode("utf-8") in raw
        cls.a.write_bytes(raw.replace(b"Caf\xc3\xa9", b"Caf\xe9"))
        cls.b_rows = [
            duplicate,  # Same complete Award fingerprint, no second line of Bid 610 in B.
            fixture.row("720", "720", item="99,999.99", contract="100,000.00",
                        title="Selected exact notice ceiling"),
            fixture.tender("720", item="1.00", title="Selected exact notice ceiling"),
            fixture.row("702", "730", title=PRIVATE),
        ]
        cls.b = f.source("different original.csv", *cls.b_rows)
        cls.first, _ = f.stage(cls.base, cls.a, "first", RELEASE)
        second, _ = f.stage(cls.first, cls.b, "different", OTHER)
        cls.stage, _ = f.stage(second, cls.a, "aliased", ALIAS)
        cls.digest, cls.other_digest = sha256(cls.a), sha256(cls.b)
        report = audit_report(cls.stage)
        assert [(x["award_reference"], x["source_sha256"]) for x in report["leads"]] == [
            ("610", cls.digest), ("612", cls.digest), ("720", cls.other_digest)], report
        cls.lead = report["leads"][0]
        assert cls.lead["difference_centavos"] == "1"
        assert cls.lead["other_recorded_budgeted_line_count"] == 1
        cls.loc = cls.locator(cls.stage, cls.a)
        cls.positive = raw_cells(primary)

    @staticmethod
    def locator(stage, original, *, award="610", bid="610", line="1", release=RELEASE, ordinal="2"):
        return {
            "schema": SCHEMA, "case_id": "philgeps:award:" + award, "bid_reference": bid,
            "line_item_number": line, "source_release": release, "source_sha256": sha256(original),
            "source_record_number": ordinal, "stage_provenance_sha256": sha256(stage / PROV),
            "stage_observation_sha256": sha256(stage / ARCHIVE), "fields": list(FIELDS),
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
                "--source-file", self.a if source is None else source, "--locator-file", loc]

    def invoke(self, *args, tool=CLI, script=None, cwd=None):
        before = self.tree()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("BANTAY_")}
        env.update(BANTAY_DATA_DIR=str(self.root / "never-implicit-stage"),
                   BANTAY_DB_PATH=str(self.root / "never-private-review.sqlite"))
        command = [sys.executable, "-I", "-B", "-X", "utf8"]
        command += ["-c", script] if script is not None else [str(tool)]
        run = subprocess.run([*command, *map(str, args)], cwd=self.root if cwd is None else cwd,
                             env=env, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(self.tree(), before, "No source, stage, locator or cwd writes")
        for forbidden in (PRIVATE, OTHER_LINE, str(self.root), "never-implicit-stage",
                          "never-private-review", "Fictional Supplier", "Traceback"):
            self.assertNotIn(forbidden, run.stdout + run.stderr)
        return run

    def match(self, cells=None, *, cwd=None, **args):
        expected = self.positive if cells is None else cells
        run = self.invoke(*self.args(**args), cwd=cwd)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        doc = json.loads(run.stdout)
        self.assertEqual(doc, {"schema_version": 1, "status": "matched", "cells": expected})
        self.assertEqual(list(doc["cells"]), FIELDS)
        self.assertEqual(len(doc["cells"]), 21)
        self.assertEqual(run.stdout, json.dumps(doc, ensure_ascii=True, indent=2) + "\n")
        for field in ("contract_effectivity_date", "contract_end_date", "notice_to_proceed_date",
                      "fingerprint_fields", "other_recorded_budgeted_line_count",
                      "item_budget_centavos", "difference_centavos", "observations"):
            self.assertNotIn(field, doc["cells"])
        for field in ("stage_provenance_sha256", "stage_observation_sha256", "source_sha256",
                      "coverage", "leads", "locator"):
            self.assertNotIn('"' + field + '"', run.stdout)
        return run.stdout

    def refuse(self, *, status=None, usage=False, raw_args=None, **args):
        run = self.invoke(*(self.args(**args) if raw_args is None else raw_args))
        for forbidden in ("Selected", "Synthetic supplier", '"cells"', '"locator"', '"leads"', '"coverage"'):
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

    def lead_for(self, stage, original=None, *, award="610", bid="610", line="1",
                 release=RELEASE, ordinal="2"):
        original = self.a if original is None else original
        lead, = [x for x in audit_report(stage)["leads"]
                 if (x["case_id"], x["source_sha256"], x["bid_reference"], x["line_item_number"])
                 == ("philgeps:award:" + award, sha256(original), bid, line)]
        self.assertIn((release, ordinal), [(o["source_release"], o["source_record_number"])
                                         for o in lead["observations"]])
        return lead

    def test_real_original_exact_literal_21_alias_rows_multiline_and_distinct_digest(self):
        self.assertEqual(len(self.loc), 10)
        first = self.match()
        returned = json.loads(first)["cells"]
        self.assertEqual((returned["award_reference"], returned["bid_reference"], returned["awardee"]),
                         (" 00610 ", BID, PAYEE))
        self.assertEqual((returned["item_budget_php"], returned["contract_amount_php"],
                          returned["approved_budget_php"], returned["quantity"]),
                         (" 20,000.00 ", "₱ 20,000.01", "100,000.00", "2"))
        self.assertEqual(first, self.match(loc=self.locator(self.stage, self.a, release=ALIAS)))
        self.match(raw_cells(self.a_rows[2]), loc=self.locator(self.stage, self.a, ordinal="3", release=ALIAS))
        self.match(raw_cells(self.a_rows[3]), loc=self.locator(self.stage, self.a, award="612", ordinal="4"))
        second = self.locator(self.stage, self.b, award="720", bid="720", ordinal="2", release=OTHER)
        self.match(raw_cells(self.b_rows[1]), source=self.b, loc=second)
        # Same canonical Award and same literal amount roles, but no second
        # recorded numbered line in digest B. It is not the selected occurrence.
        b610 = self.locator(self.stage, self.b, ordinal="1", release=OTHER)
        self.refuse(source=self.b, loc=b610, status="mismatch")
        path = self.save(self.loc)
        self.assertEqual(first, self.match(stage=self.stage.name, source=self.a.name, loc=path.name))
        renamed = self.root / "same exact raw digest.renamed"
        renamed.write_bytes(self.a.read_bytes())
        self.assertEqual(first, self.match(source=renamed))
        renamed.write_bytes(self.a.read_bytes().replace(b"Caf\xe9", b"Caf\xc3\xa9"))
        self.assertNotEqual(sha256(renamed), self.digest)
        self.refuse(source=renamed, status="mismatch")
        self.refuse(source=self.b, status="mismatch")

    def test_known_tsv_bom_alias_optional_absence_and_positive_exact_ceiling(self):
        rows = [self.a_rows[0], selected(" 00610 ", **{"Contract Amount": "100,000.00",
                 "Item Budget": "99,999.99"}), supporting(**{"Item Budget": "1.00"})]
        source = self.root / "known-heading.tsv"
        headings = [HEADER_ALIASES.get(h, h) for h in COLUMNS if h != "Calendar Type"]
        translated = [{HEADER_ALIASES.get(k, k): v for k, v in row.items() if k != "Calendar Type"}
                      for row in rows]
        with source.open("w", encoding="utf-8-sig", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=headings, delimiter="\t")
            writer.writeheader()
            writer.writerows(translated)
        source.write_bytes(source.read_bytes().replace(b"Caf\xc3\xa9", b"Caf\xe9"))
        stage, _ = self.fx.stage(self.base, source, "known-tsv", RELEASE)
        lead = self.lead_for(stage, source)
        self.assertEqual((lead["item_budget_centavos"], lead["contract_amount_centavos"],
                          lead["approved_budget_centavos"], lead["difference_centavos"]),
                         ("9999999", "10000000", "10000000", "1"))
        self.assertNotIn("calendar_type", lead["fingerprint_fields"])
        selected_meta, = [e for e in manifest(stage)["files"] if e["source_sha256"] == sha256(source)]
        self.assertEqual((selected_meta["raw_field_count"], selected_meta["column_separator"],
                          selected_meta["unavailable_optional_fields"]),
                         (len(COLUMNS) - 1, "tab", ["calendar_type"]))
        self.match(raw_cells(rows[1]), stage=stage, source=source, loc=self.locator(stage, source))

    def test_stage_raw_pin_drift_bad_archive_and_no_legacy_or_missing_fallback(self):
        for rel in (PROV, ARCHIVE):
            stage = self.copy_stage("raw-pin-" + rel.stem)
            path = stage / rel
            original = path.read_bytes()
            changed = (original.replace(b"\r\n", b"\n") if b"\r\n" in original else
                       original.replace(b"\n", b"\r\n"))
            self.assertNotEqual(original, changed)
            loc = self.locator(stage, self.a)
            path.write_bytes(changed)
            self.assertEqual(self.lead_for(stage), self.lead)
            self.refuse(stage=stage, loc=loc, status="mismatch")
            self.match(stage=stage, loc=self.locator(stage, self.a))
            path.write_bytes(b'{"duplicate":1,"duplicate":2}\n')
            self.refuse(stage=stage, loc=self.locator(stage, self.a), status="unavailable")
            path.write_bytes(original)
            path.unlink()
            self.refuse(stage=stage, loc=loc, status="unavailable")
        legacy = {**self.loc, "stage_provenance_sha256": sha256(self.base / PROV)}
        self.refuse(stage=self.base, loc=legacy, status="unavailable")
        self.refuse(stage=self.root / "missing stage", status="unavailable")
        self.refuse(source=self.root / "missing original.csv", status="unavailable")

    def test_fresh_repins_do_not_hide_full_same_bid_scope_or_unshown_fields(self):
        # Every in-scope edit preserves the visible selected lead after the
        # strict staged audit and retains the edition row counts (except the
        # explicit omitted selected duplicate). The original pins are newly
        # explicit. A row-only or digest-only replay would be unsafe.
        for variant in ("selected-duplicate-omitted", "hidden-other-line", "hidden-selected-all",
                        "reassign-other-line", "relocate-other-line", "fabricate-scope-row",
                        "change-tender-only"):
            with self.subTest(variant=variant):
                stage = self.copy_stage("forged-" + variant)
                transformed = []
                for event in events(stage):
                    digest, n, v = event["source_sha256"], event["source_record_number"], event["values"]
                    if variant == "hidden-selected-all" and digest in (self.digest, self.other_digest):
                        if event["case_ids"].get("award") == "philgeps:award:610":
                            v["notice_to_proceed_date"] = "23/10/2026"
                    if digest != self.digest:
                        transformed.append(event)
                        continue
                    if variant == "selected-duplicate-omitted" and n == "3":
                        continue
                    if variant == "hidden-other-line" and n == "6":
                        v["contract_effectivity_date"] = "22/10/2026"
                    elif variant == "reassign-other-line" and n == "6":
                        # The remaining genuine Tender-only line 2 is sufficient
                        # for the stage comparison, but this missing other Award
                        # row is still part of the selected original's full Bid.
                        v["bid_reference"] = "990"
                        event["case_ids"]["tender"] = "philgeps:tender:990"
                    elif variant == "relocate-other-line" and n in ("6", "7"):
                        event["source_record_number"] = "7" if n == "6" else "6"
                    elif variant == "fabricate-scope-row" and n == "7":
                        forged = {**self.a_rows[5], "Award Reference No.": "799"}
                        replace_values(event, forged, award="799", bid="610")
                    elif variant == "change-tender-only" and n == "5":
                        # A true Tender-only scope row has no Award key.
                        v["award_reference"] = "0"
                    transformed.append(event)
                write_stage(stage, transformed)
                lead = self.lead_for(stage)
                self.assertEqual(lead["raw_cells"], self.lead["raw_cells"])
                self.assertEqual(lead["other_recorded_budgeted_line_count"], 1)
                loc = self.locator(stage, self.a)
                self.assertNotEqual(loc["stage_observation_sha256"], self.loc["stage_observation_sha256"])
                if variant != "selected-duplicate-omitted":
                    self.assertEqual([e["count"]["tagum_line_item_rows"] for e in manifest(stage)["files"]],
                                     [e["count"]["tagum_line_item_rows"] for e in manifest(self.stage)["files"]])
                self.refuse(stage=stage, loc=loc, status="mismatch")

    def test_original_selected_award_sibling_any_bid_or_line_cannot_be_hidden(self):
        for variant, sibling in (
            ("other-bid", fixture.row("610", "991", title=TITLE)),
            ("missing-bid", fixture.row("610", "", title=TITLE)),
            ("different-line", fixture.row("610", BID, "2", "80,000.00", "70,000.00", title=TITLE,
                                           **{"Item Name": OTHER_LINE})),
        ):
            with self.subTest(variant=variant):
                source = self.fx.source("original-with-" + variant + ".csv",
                    self.a_rows[0], self.a_rows[1], self.a_rows[4], sibling)
                first, _ = self.fx.stage(self.base, source, "contradiction-" + variant, RELEASE)
                stage, _ = self.fx.stage(first, source, "contradiction-alias-" + variant, ALIAS)
                self.assertFalse(any(x["case_id"] == self.loc["case_id"] for x in audit_report(stage)["leads"]))
                # Conceal the sibling from every alias without changing the
                # original's claimed national or retained row count.
                edited = events(stage)
                for event in edited:
                    if event["source_sha256"] == sha256(source) and event["source_record_number"] == "4":
                        replace_values(event, fixture.row("799", "990", title=PRIVATE), award="799", bid="990")
                before = [e["count"]["tagum_line_item_rows"] for e in manifest(stage)["files"]]
                write_stage(stage, edited)
                self.assertEqual([e["count"]["tagum_line_item_rows"] for e in manifest(stage)["files"]], before)
                lead = self.lead_for(stage, source)
                self.assertEqual(lead["raw_cells"], self.lead["raw_cells"])
                self.refuse(stage=stage, source=source, loc=self.locator(stage, source), status="mismatch")

    def test_other_digest_and_unrelated_bid_are_not_claimed_by_selected_replay(self):
        # The selected Award singleton union does not authenticate unrelated
        # same-file or separately sourced procurement. The stage digest is
        # still explicit and its complete staged audit must recompute.
        for variant in ("unrelated-same-digest", "unrelated-other-digest"):
            stage = self.copy_stage("outside-" + variant)
            changed = events(stage)
            for event in changed:
                if (variant == "unrelated-same-digest" and event["source_sha256"] == self.digest
                        and event["source_record_number"] == "7"
                        or variant == "unrelated-other-digest" and event["source_sha256"] == self.other_digest
                        and event["source_record_number"] == "4"):
                    event["values"]["award_title"] = PRIVATE + " separately changed"
            write_stage(stage, changed)
            self.assertEqual(self.lead_for(stage)["raw_cells"], self.lead["raw_cells"])
            self.match(stage=stage, loc=self.locator(stage, self.a))

    def test_exact_typed_occurrence_and_selected_anchor_alias_metadata(self):
        for field, value in (
            ("source_release", "2027Q3"), ("source_record_number", "99999"),
            ("source_record_number", "4"), ("case_id", "philgeps:award:612"),
            ("case_id", "philgeps:award:611"), ("bid_reference", "710"),
            ("line_item_number", "2"), ("source_sha256", "f" * 64),
            ("stage_provenance_sha256", "f" * 64), ("stage_observation_sha256", "f" * 64),
        ):
            with self.subTest(field=field, value=value):
                self.refuse(loc={**self.loc, field: value}, status="mismatch")
        absent = self.locator(self.first, self.a, release=ALIAS)
        self.refuse(stage=self.first, loc=absent, status="mismatch")
        # The line 2 Award is complete but not flagged. Its literal fields
        # cannot be borrowed as if it were this selected narrow comparison.
        unflagged = self.locator(self.stage, self.a, award="611", line="2", ordinal="6")
        self.refuse(loc=unflagged, status="mismatch")
        stage = self.copy_stage("changed-one-alias")
        rows = events(stage)
        event, = [e for e in rows if e["source_sha256"] == self.digest
                  and e["source_release"] == ALIAS and e["source_record_number"] == "6"]
        event["values"]["contract_effectivity_date"] = "22/10/2026"
        write_stage(stage, rows)
        self.refuse(stage=stage, loc=self.locator(stage, self.a), status="unavailable")

    def test_original_layout_counts_and_alias_proof_cannot_be_relabeled(self):
        for variant in ("bytes", "national", "separator", "encoding", "missing-bytes", "missing-national"):
            with self.subTest(variant=variant):
                stage = self.copy_stage("metadata-" + variant)
                meta = manifest(stage)
                for e in meta["files"]:
                    if e["source_sha256"] != self.digest:
                        continue
                    if variant == "bytes":
                        e["source_bytes"] += 1
                    elif variant == "national":
                        e["count"]["national_records"] += 1
                    elif variant == "separator":
                        e["column_separator"] = "tab"
                    elif variant == "encoding":
                        e["character_encoding"] = "synthetic-different-encoding"
                    elif variant == "missing-bytes":
                        e.pop("source_bytes")
                    elif e["release"] == ALIAS:
                        e["count"].pop("national_records")
                (stage / PROV).write_bytes(json.dumps(meta, ensure_ascii=False).encode("utf-8") + b"\n")
                if variant != "missing-national":
                    self.lead_for(stage)
                self.refuse(stage=stage, loc=self.locator(stage, self.a),
                            status="unavailable" if variant.startswith("missing") else "mismatch")
        # Importer may retain a usable buyer row from an otherwise malformed
        # national record layout, but the original replay must not assert full
        # scope across any malformed-width source record.
        rows = [self.a_rows[1], self.a_rows[4]]
        raw = self.fx.source("malformed-width-original.csv", *rows)
        with raw.open("ab") as stream:
            stream.write(b"OTHER BUYER,too,few,columns\r\n")
        stage, _ = self.fx.stage(self.base, raw, "malformed-width", RELEASE)
        loc = self.locator(stage, raw, ordinal="1")
        self.refuse(stage=stage, source=raw, loc=loc, status="unavailable")
        headings = [*COLUMNS, "Unmapped header"]
        with_extra = [{**r, "Unmapped header": PRIVATE} for r in rows]
        raw = staging.csv_file(self.root / "unattested-extra.csv", headings, with_extra)
        stage, _ = self.fx.stage(self.base, raw, "unattested-extra", RELEASE)
        self.refuse(stage=stage, source=raw, loc=self.locator(stage, raw, ordinal="1"), status="unavailable")

    def test_exact_10_key_locator_bom_16kib_role_and_canonical_types(self):
        raw = json.dumps(self.loc, ensure_ascii=True).encode("ascii")
        for prefix in (b"", b"\xef\xbb\xbf"):
            for size in (16384, 16385):
                body = (prefix + raw).ljust(size, b" ")
                with self.subTest(bom=bool(prefix), size=size):
                    if size == 16384:
                        self.match(loc=body)
                    else:
                        self.refuse(loc=body)
        bad = (
            {**self.loc, "schema": REPEATED_SCHEMA},
            {**self.loc, "case_id": "philgeps:tender:610"},
            {**self.loc, "case_id": "philgeps:award:0610"},
            {**self.loc, "bid_reference": "0610"},
            {**self.loc, "line_item_number": 1},
            {**self.loc, "line_item_number": "01"},
            {**self.loc, "source_record_number": "02"},
            {**self.loc, "source_record_number": 2},
            {**self.loc, "source_record_number": True},
            {**self.loc, "source_release": "2026Q5"},
            {**self.loc, "source_sha256": self.digest.upper()},
            {**self.loc, "stage_observation_sha256": "f" * 64 + "\n"},
            {**self.loc, "fields": list(reversed(FIELDS))},
            {**self.loc, "fields": OLD_FIELDS},
            {**self.loc, "group_first_award_reference": "610"},
            {**self.loc, "dashboard_snapshot_id": "f" * 64},
            {**self.loc, "raw_cells": self.positive},
            {k: v for k, v in self.loc.items() if k != "stage_provenance_sha256"},
            rb'{"\u0073chema":"' + PRIVATE.encode() + b'",' + raw[1:],
            raw[:-1] + b',"source_record_number":"2"}',
            b"\xef\xbb\xbf\xef\xbb\xbf" + raw, b"\xff" + raw,
            b"[]", b'{"schema":NaN}', raw + b"extra",
            b'{"schema":' + b"[" * 1000 + b"null" + b"]" * 1000 + b"}",
        )
        # Run a real process once for each distinct malformed transport/shape.
        for n, value in enumerate(bad):
            with self.subTest(n=n):
                self.refuse(loc=value)

    def test_exact_once_arguments_and_unsafe_local_paths(self):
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

    def test_cold_fresh_root_exact_four_files_and_raw_reserialize_mismatch(self):
        fresh = self.root / "cold item-budget handoff"
        fresh.mkdir()
        stage = fresh / "restored private stage"
        (stage / "official").mkdir(parents=True)
        for path in (PROV, ARCHIVE):
            shutil.copy2(self.stage / path, stage / path)
        original = fresh / "renamed original.tsv"
        locator = fresh / "renamed metadata.json"
        shutil.copy2(self.a, original)
        saved = self.save(self.loc, "cold saved metadata.json")
        shutil.copy2(saved, locator)
        self.assertEqual({p.relative_to(fresh).as_posix() for p in fresh.rglob("*") if p.is_file()},
                         {"restored private stage/" + PROV.as_posix(),
                          "restored private stage/" + ARCHIVE.as_posix(),
                          original.name, locator.name})
        baseline = self.match()
        self.assertEqual(baseline, self.match(stage=stage.name, source=original.name, loc=locator.name, cwd=fresh))
        # The original locator cannot silently retarget semantically identical
        # reserialization of either of the two raw stage files.
        for rel in (PROV, ARCHIVE):
            path = stage / rel
            raw = path.read_bytes()
            if rel == PROV:
                saved_object = json.loads(raw)
                changed = (json.dumps(saved_object, ensure_ascii=False, indent=4) + "\n").encode("utf-8")
                self.assertEqual(json.loads(changed), saved_object)
            else:
                saved_rows = [json.loads(line) for line in raw.splitlines()]
                changed = "".join(json.dumps(row, ensure_ascii=False, separators=(", ", ": ")) + "\n"
                                  for row in saved_rows).encode("utf-8")
                self.assertEqual([json.loads(line) for line in changed.splitlines()], saved_rows)
            self.assertNotEqual(changed, raw)
            path.write_bytes(changed)
            self.refuse(stage=stage, source=original, loc=locator, status="mismatch")
            path.write_bytes(raw)
        self.assertFalse((fresh / "never-private-review.sqlite").exists())
        self.assertEqual(baseline, self.match(stage=stage, source=original, loc=locator))

    def test_old_repeated_and_generic_single_batch_are_exact_and_role_isolated(self):
        group, = [g for g in repeated_report(self.stage)["leads"] if g["source_sha256"] == self.digest
                  and g["bid_reference"] == "610" and g["line_item_number"] == "1"]
        self.assertEqual([m["award_reference"] for m in group["members"]], ["610", "612"])
        repeated = {**self.loc, "schema": REPEATED_SCHEMA, "group_first_award_reference": "610"}
        repeated_path = self.save(repeated, "old-repeated.json")
        repeated_args = self.args(loc=repeated_path)
        expected = {"schema_version": 1, "status": "matched", "cells": self.positive}
        prior = self.invoke(*repeated_args, tool=REPEATED)
        self.assertEqual((prior.returncode, prior.stderr, json.loads(prior.stdout)), (0, "", expected))
        self.assertEqual(prior.stdout, json.dumps(expected, ensure_ascii=True, indent=2) + "\n")
        old = {"schema_version": 1, "source_system": "philgeps_quarterly",
               "audit": "award_ntp_contract_end_chronology_audit",
               "selection_key": self.loc["case_id"], "case_id": self.loc["case_id"],
               "source_release": RELEASE, "source_sha256": self.digest, "source_record_number": "2",
               "fields": OLD_FIELDS}
        alias = {**old, "source_release": ALIAS, "source_record_number": "3"}
        p1, p2 = self.save(old, "old-single.json"), self.save(alias, "old-alias.json")
        args_one = ["--stage-dir", self.stage, "--source-file", self.a, "--locator-file", p1]
        args_many = ["--stage-dir", self.stage, "--pair", p1, self.a, "--pair", p2, self.a]
        one, many = self.invoke(*args_one, tool=OLD_SINGLE), self.invoke(*args_many, tool=OLD_BATCH)
        expected_old = {"schema_version": 1, "status": "matched", "cells": raw_cells(self.a_rows[1], OLD_FIELDS)}
        self.assertEqual((one.returncode, one.stderr, json.loads(one.stdout)), (0, "", expected_old))
        self.assertEqual(one.stdout, json.dumps(expected_old, ensure_ascii=True, indent=2) + "\n")
        self.assertEqual((many.returncode, many.stderr, json.loads(many.stdout)), (0, "", {
            "schema_version": 1, "results": [
                {"index": 1, "status": "matched", "locator": old, "cells": raw_cells(self.a_rows[1], OLD_FIELDS)},
                {"index": 2, "status": "matched", "locator": alias, "cells": raw_cells(self.a_rows[2], OLD_FIELDS)},
            ],
        }))
        self.assertEqual(self.match(), prior.stdout)
        self.refuse(loc=repeated)
        self.refuse(loc=old)
        for tool in (REPEATED, OLD_SINGLE):
            foreign = self.invoke(*self.args(), tool=tool)
            self.assertEqual((foreign.returncode, foreign.stdout, json.loads(foreign.stderr)), (1, "", ERROR))
        for old_run, args, tool in ((prior, repeated_args, REPEATED), (one, args_one, OLD_SINGLE),
                                    (many, args_many, OLD_BATCH)):
            again = self.invoke(*args, tool=tool)
            self.assertEqual((again.returncode, again.stdout, again.stderr),
                             (old_run.returncode, old_run.stdout, old_run.stderr))

    def test_independent_adapter_exact_order_roles_arbitrary_cents_and_output_limit(self):
        expected = {"schema_version": 1, "status": "matched", "cells": self.positive}
        script = f"""
import contextlib,copy,io,json,sys
from unittest.mock import patch
sys.path.insert(0,{str(TOOLS.parent)!r})
import award_line_item_budget_source_verifier as engine
from tools import verify_award_line_item_budget_source_row as cli
good=json.loads({json.dumps(expected,ensure_ascii=True)!r})
args=sys.argv[1:]
def run(reply,limit=None):
    out,err=io.StringIO(),io.StringIO()
    with contextlib.ExitStack() as stack:
        stack.enter_context(contextlib.redirect_stdout(out))
        stack.enter_context(contextlib.redirect_stderr(err))
        stack.enter_context(patch.object(engine,'verify_award_line_item_budget_source_row',return_value=reply))
        if limit is not None:
            stack.enter_context(patch.object(cli,'_MAX_CELL_CHARS',limit))
        status=cli.main(args)
    return status,out.getvalue(),err.getvalue()
code,out,err=run(good)
assert (code,json.loads(out),err)==(0,good,'')
for st in ('mismatch','unavailable'):
    reply={{'schema_version':1,'status':st}}
    code,out,err=run(reply)
    assert (code,json.loads(out),err)==(1,reply,'')
# A one-cent difference at a size beyond Python's decimal-int conversion
# limit must still be compared exactly, never via floating point.
huge=copy.deepcopy(good)
huge['cells']['item_budget_php']='9'*4350+'.99'
huge['cells']['contract_amount_php']='1'+'0'*4350+'.00'
huge['cells']['approved_budget_php']=huge['cells']['contract_amount_php']
code,out,err=run(huge)
assert (code,json.loads(out),err)==(0,huge,'')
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
edit(('cells','item_budget_php'),'0.00')
edit(('cells','contract_amount_php'),'20,000.00')
edit(('cells','contract_amount_php'),'19,999.99')
edit(('cells','approved_budget_php'),'20,000.00')
edit(('cells','approved_budget_php'),'20,000.005')
edit(('cells','quantity'),'0')
edit(('cells','award_date'),'31/02/2026')
edit(('cells','awardee'),'\\u202e'+{PRIVATE!r})
edit(('cells','notice_title'),'')
edit(('cells',),dict(reversed(list(good['cells'].items()))))
faults += [{{'schema_version':1,'status':'mismatch','cells':good['cells']}},
           {{'schema_version':1,'status':'unavailable','locator':{PRIVATE!r}}},
           {{'schema_version':1,'status':'matched'}}]
# Equal and above-ABC enormous strings are not narrow one-cent leads.
bad_huge=copy.deepcopy(huge)
bad_huge['cells']['contract_amount_php']=bad_huge['cells']['item_budget_php']
faults.append(bad_huge)
bad_huge=copy.deepcopy(huge)
bad_huge['cells']['approved_budget_php']=bad_huge['cells']['item_budget_php']
faults.append(bad_huge)
# Test exact conservative pretty ASCII output bound without allocating
# an 8 MiB public response. Use the actual boundary after all role checks.
assert cli._MAX_CELL_CHARS==8*1024*1024
pretty=json.dumps(good,allow_nan=False,ensure_ascii=True,indent=2)
transport=len(pretty)+pretty.count('\\n')+2
code,out,err=run(good,limit=transport)
assert (code,json.loads(out),err)==(0,good,'')
results=[run(f) for f in faults]+[run(good,limit=1),run(good,limit=transport-1)]
for code,out,err in results:
    assert code==1 and out=='' and json.loads(err)=={ERROR!r}
print(json.dumps({{'refused':len(results),'positive':5}}))
"""
        result = self.invoke(*self.args(), script=script)
        self.assertEqual((result.returncode, result.stderr, json.loads(result.stdout)),
                         (0, "", {"refused": 27, "positive": 5}))


    def test_shape_valid_tampered_report_support_count_and_alias_anchor_inventory_withheld(self):
        # These two envelopes are feasible on aggregate row counts and keep
        # the selected exact citation. Only actual selected scope re-checks
        # can distinguish them from the real audit result.
        script = f"""
import contextlib,copy,io,json,sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,{str(TOOLS.parent)!r})
import award_line_item_budget_source_verifier as engine
from tools import verify_award_line_item_budget_source_row as cli
from tools.audit_award_line_item_budgets import _report_valid
actual=engine.audit_award_line_item_budgets
scope=engine._scope_matches_lead
capture=engine._capture_file
args=sys.argv[1:]
def run(variant):
    out,err=io.StringIO(),io.StringIO()
    proofs,captures=[],[]
    def report(rows,files):
        result=actual(rows,files)  # consume the exact pinned archive fully
        if variant=='count':
            for lead in result['leads']:
                if lead['source_sha256']=={self.digest!r} and lead['bid_reference']=='610':
                    lead['other_recorded_budgeted_line_count']+=1
        elif variant=='anchor':
            lead,=[r for r in result['leads'] if r['case_id']=='philgeps:award:610'
                   and r['source_sha256']=={self.digest!r}]
            lead['observations']=[o for o in lead['observations'] if o['source_record_number']!='3']
        assert _report_valid(result,files),variant
        return result
    def scope_proof(*values,**kwargs):
        valid=scope(*values,**kwargs)
        proofs.append(valid)
        return valid
    def capture_file(path,dst,limit):
        captures.append(Path(path).name)
        return capture(path,dst,limit)
    with contextlib.redirect_stdout(out),contextlib.redirect_stderr(err), \\
            patch.object(engine,'audit_award_line_item_budgets',side_effect=report), \\
            patch.object(engine,'_scope_matches_lead',side_effect=scope_proof), \\
            patch.object(engine,'_capture_file',side_effect=capture_file):
        status=cli.main(args)
    return status,json.loads(out.getvalue()),err.getvalue(),proofs,captures
positive=run('actual')
assert positive[:3]==(0,{{'schema_version':1,'status':'matched','cells':json.loads({json.dumps(self.positive,ensure_ascii=True)!r})}},'') and positive[3]==[True]
assert positive[4]==[{OBSERVATIONS_FILE!r},{self.a.name!r}]
for variant in ('count','anchor'):
    result=run(variant)
    assert result==(1,{{'schema_version':1,'status':'unavailable'}},'',[False],[{OBSERVATIONS_FILE!r}]),(variant,result)
print(json.dumps({{'shape_valid_refused':2,'positive':1}}))
"""
        run = self.invoke(*self.args(), script=script)
        self.assertEqual((run.returncode, run.stderr, json.loads(run.stdout)),
                         (0, "", {"shape_valid_refused": 2, "positive": 1}))

if __name__ == "__main__":
    unittest.main()
