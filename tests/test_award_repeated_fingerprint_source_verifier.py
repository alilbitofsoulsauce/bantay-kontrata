"""Replay repeated-Award locators against actual decoded staged source data.

Every source extract is synthetic; stages are built using the real importer and
observation writer. Forged-stage controls recompute both raw stage pins and
preserve valid derived metadata, counts and selected lead cells. No live data,
network, dashboard, or source modification is involved.
"""
import csv
import io
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

import award_repeated_fingerprint_source_verifier as verifier
from refresh_official import COLUMNS, HEADER_ALIASES, source_release, number_id, date_from_source
from source_observations import OBSERVATIONS_FILE, _case_and_publication, sha256, write_json, write_observations
from source_row_verifier import verify_source_row
from test_award_repeated_fingerprint_audit import (
    REF, BID, LINE, CORE, MAPPED_TO_SOURCE, record, tender_only, line_two,
)
from tools.audit_award_repeated_fingerprints import report

SCHEMA = "bantay-award-repeated-fingerprint-source-locator/v1"
FIELDS = ["award_reference", *CORE]
KEYS = ("schema", "case_id", "bid_reference", "line_item_number",
        "group_first_award_reference", "source_release", "source_sha256",
        "source_record_number", "stage_provenance_sha256", "stage_observation_sha256", "fields")
DIGESTS = ("source_sha256", "stage_provenance_sha256", "stage_observation_sha256")
RELEASES = ("2026Q4", "2027Q1")
PRIVATE = "UNRELATED_SYNTHETIC_PRIVATE_SOURCE_CELL"
LIMIT = 16 * 1024


def cells(row):
    return {k: row[MAPPED_TO_SOURCE[k]] for k in FIELDS}


def raw_csv(rows, *, headings=None, delimiter=",", bom=False, cp1252_rows=(), bad_width=False):
    """Construct actual distinct byte spellings; no production CSV encoder used."""
    headings = list(COLUMNS if headings is None else headings)
    reverse = {alias: field for field, alias in HEADER_ALIASES.items()}

    def encode(values, encoding):
        text = io.StringIO(newline="")
        csv.writer(text, delimiter=delimiter, lineterminator="\r\n").writerow(values)
        return text.getvalue().encode(encoding)

    raw = (b"\xef\xbb\xbf" if bom else b"") + encode(headings, "utf-8")
    for ordinal, row in enumerate(rows, 1):
        raw += encode([row.get(reverse.get(h, h), "") for h in headings],
                      "cp1252" if ordinal in cp1252_rows else "utf-8")
    if bad_width:
        # This malformed national row would be skipped by the regular buyer
        # projection. It must not be treated as proven outside the replay scope.
        raw += encode(["OTHER BUYER", PRIVATE], "utf-8")
    return raw


class AwardRepeatedFingerprintSourceVerifierTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="synthetic-repeated-award-replay-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # Notice and selected siblings contain literal entity, quote and
        # leading-zero spellings. Nonbuyer and optional cells are multiline.
        # The third logical record is cp1252, the second UTF8, yet their
        # compared decoded cells match.
        self.a = record("00088001", " 00088101 ",
                        **{"Notice Title": 'Café tools &amp; "quoted" second segment',
                           "Item Name": 'Pump &amp; valve, "quoted"',
                           "Awardee Organization Name": "Café Fictional Supplier"})
        self.b = dict(self.a, **{REF: "00088102"})
        self.c = dict(self.a, **{REF: "88103"})
        self.nonbuyer = dict(self.a, **{"Procuring Entity (PE)": "OTHER BUYER",
                                       "Award Title": PRIVATE + "\r\nmultiline"})
        self.same_number_tender = tender_only(record("88101", "0",
            **{"Notice Title": PRIVATE + "-same-number-Tender"}))
        self.separate_line = line_two(self.a, "88104")
        self.separate_line_b = dict(self.separate_line, **{REF: "88105"})
        self.other_award = dict(self.a, **{REF: "88106",
            "Awardee Organization Name": PRIVATE + "-separate-fingerprint"})
        self.unrelated = record("999001", "999002",
                                **{"Award Title": PRIVATE + "-outside"})
        self.rows = [
            self.nonbuyer, self.a, self.b, self.c, dict(self.a, **{REF: "88101"}),
            tender_only(self.a), self.separate_line, self.separate_line_b,
            self.other_award, self.same_number_tender, self.unrelated,
        ]
        self.original = self.root / "original national.csv"
        self.original.write_bytes(raw_csv(self.rows, bom=True, cp1252_rows=(3,)))
        self.stage = self.make_stage("stage", [(r, self.original) for r in RELEASES])
        self.locator = self.root / "source locator.json"
        self.digest = sha256(self.original)

    def make_source(self, name, rows, **options):
        source = self.root / name
        source.write_bytes(raw_csv(rows, **options))
        return source

    def make_stage(self, name, editions):
        path = self.root / name
        official = path / "official"
        official.mkdir(parents=True)
        frames, files = [], []
        for release, original in editions:
            frame, meta = source_release(original, release, "")
            frames.append(frame)
            files.append(meta)
        files.sort(key=lambda m: (m["release"], m["source_sha256"]))
        write_observations(official / OBSERVATIONS_FILE, pd.concat(frames, ignore_index=True),
                           COLUMNS.values(), files, number_id, date_from_source)
        write_json(official / "provenance.json", {"evidence_schema_version": 1, "files": files})
        return path

    def pins(self, stage):
        official = stage / "official"
        return {"stage_provenance_sha256": sha256(official / "provenance.json"),
                "stage_observation_sha256": sha256(official / OBSERVATIONS_FILE)}

    def loc(self, *, stage=None, source=None, case="88101", bid="88001", line="1",
            first="88101", row="2", release=RELEASES[0]):
        stage = self.stage if stage is None else stage
        source = self.original if source is None else source
        return {"schema": SCHEMA, "case_id": "philgeps:award:" + case,
                "bid_reference": bid, "line_item_number": line,
                "group_first_award_reference": first, "source_release": release,
                "source_sha256": sha256(source), "source_record_number": row,
                **self.pins(stage), "fields": list(FIELDS)}

    def tree(self):
        # Exclude atime: read-only verification may access data.
        result = {}
        for path in self.root.rglob("*"):
            if path.is_symlink():
                result[str(path.relative_to(self.root))] = (path.lstat().st_mtime_ns, os.readlink(path))
            elif path.is_file():
                result[str(path.relative_to(self.root))] = (path.stat().st_mtime_ns, sha256(path))
        return result

    def invoke(self, *, stage=None, source=None, locator=None, unchanged=True):
        stage = self.stage if stage is None else stage
        source = self.original if source is None else source
        locator = self.locator if locator is None else locator
        before = self.tree() if unchanged else None
        try:
            return verifier.verify_award_repeated_fingerprint_source_row(stage, source, locator)
        finally:
            if unchanged:
                self.assertEqual(self.tree(), before)

    def write_locator(self, loc):
        self.locator.write_bytes(json.dumps(loc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    def check(self, loc, **kw):
        self.write_locator(loc)
        return self.invoke(**kw)

    def exact(self, loc, raw, **kw):
        result = self.check(loc, **kw)
        self.assertEqual(result, {"schema_version": 1, "status": "matched", "cells": cells(raw)})
        self.assertEqual(list(result["cells"]), FIELDS)
        self.assertNotIn(PRIVATE, json.dumps(result))
        self.assertNotIn(str(self.root), json.dumps(result))
        self.assertNotIn("notice_to_proceed_date", result["cells"])
        return result

    def withheld(self, loc, status="mismatch", **kw):
        self.assertEqual(self.check(loc, **kw), {"schema_version": 1, "status": status})

    def invalid(self, raw, **kw):
        self.locator.write_bytes(raw)
        with self.assertRaises(ValueError) as err:
            self.invoke(**kw)
        self.assertEqual(str(err.exception),"Invalid repeated Award source locator or input path.")
        self.assertNotIn(PRIVATE, str(err.exception))
        self.assertNotIn(str(self.root), str(err.exception))
        self.assertNotIn(str(self.locator.name), str(err.exception))
        self.assertNotIn(self.a[REF], str(err.exception))

    def cloned_stage(self, name, stage=None):
        return Path(shutil.copytree(self.stage if stage is None else stage, self.root / name))

    def events(self, stage):
        archive = stage / "official" / OBSERVATIONS_FILE
        return [json.loads(line) for line in archive.read_text(encoding="utf-8").splitlines()]

    def event_file(self, stage, rows):
        path = stage / "official" / OBSERVATIONS_FILE
        path.write_bytes("".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n"
                                 for r in rows).encode("utf-8"))

    def manifest_edit(self, stage, edit):
        path = stage / "official" / "provenance.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        edit(document)
        write_json(path, document)

    def forge_rows(self, stage, ordinal, replacement, *, release=None):
        """Maintain logical anchors, record totals and canonical case metadata."""
        events = self.events(stage)
        n = 0
        for event in events:
            if event["source_record_number"] != str(ordinal) or (release is not None and
                    event["source_release"] != release):
                continue
            mapped = {v: replacement[k] for k, v in COLUMNS.items()}
            event["values"] = mapped
            event.update(_case_and_publication(mapped, number_id, date_from_source))
            n += 1
        self.assertGreater(n, 0)
        self.event_file(stage, events)
        return n

    def selected_group(self, stage, source=None, *, bid="88001", line="1", cases=None):
        source = self.original if source is None else source
        group, = [g for g in report(stage)["leads"] if g["source_sha256"] == sha256(source)
                  and g["bid_reference"] == bid and g["line_item_number"] == line]
        if cases is not None:
            self.assertEqual([m["award_reference"] for m in group["members"]], cases)
        if bid == "88001" and line == "1":
            self.assertEqual(group["raw_cells"], {field: self.a[MAPPED_TO_SOURCE[field]] for field in CORE})
        return group

    def test_actual_importer_aliases_mixed_encoding_logical_anchor_and_exact_21_cells(self):
        metadata = json.loads((self.stage / "official" / "provenance.json").read_text(encoding="utf-8"))["files"]
        self.assertEqual([m["release"] for m in metadata], list(RELEASES))
        for m in metadata:
            self.assertEqual(m["source_sha256"], self.digest)
            self.assertEqual(m["count"]["national_records"], len(self.rows))
            self.assertEqual(m["count"]["tagum_line_item_rows"], len(self.rows) - 1)
            self.assertEqual(m["count"]["tagum_cells_with_windows_encoding_fallback"], 2)
        group = self.selected_group(self.stage, cases=["88101", "88102", "88103"])
        self.assertEqual([o["source_record_number"] for o in group["members"][0]["observations"]],
                         ["2", "5", "2", "5"])
        self.assertEqual(len(report(self.stage)["leads"]), 2)
        before = self.tree()
        for release in RELEASES:
            for raw, ref, ordinal in ((self.a, "88101", "2"), (self.b, "88102", "3"),
                                      (self.c, "88103", "4"), (self.rows[4], "88101", "5")):
                with self.subTest(release=release, ordinal=ordinal):
                    self.exact(self.loc(case=ref, row=ordinal, release=release), raw)
            self.exact(self.loc(case="88105", line="2", first="88104", row="8", release=release),
                       self.separate_line_b)
        # An exact rename doesn't change the captured byte identity.
        renamed = self.root / "renamed TSV-looking file.tsv"
        shutil.copyfile(self.original, renamed)
        self.exact(self.loc(), self.a, source=renamed)
        # Re-encoding all cells as UTF-8 produces identical decoded values and
        # still a valid report, but NOT the original container digest.
        resaved = self.make_source("all utf8.csv", self.rows, bom=True)
        self.assertNotEqual(sha256(resaved), self.digest)
        a, _ = source_release(self.original, RELEASES[0], "")
        b, _ = source_release(resaved, RELEASES[0], "")
        self.assertTrue(a[list(COLUMNS.values())].equals(b[list(COLUMNS.values())]))
        self.withheld(self.loc(), source=resaved)
        changed = self.root / "same-size different container.csv"
        changed.write_bytes(self.original.read_bytes().replace(b"OTHER BUYER", b"other buyer"))
        self.assertEqual(changed.stat().st_size, self.original.stat().st_size)
        self.assertNotEqual(sha256(changed), self.digest)
        self.withheld(self.loc(),source=changed)
        self.assertEqual({k: v for k, v in self.tree().items() if k in before}, before)

    def test_true_tab_known_header_alias_optional_absence_and_huge_literal_ids(self):
        bid = "8" * 75
        x = "9" * 65
        y = "1" + "0" * 65
        line = "7" * 80
        a = record(bid, "0" * 3 + x, line, **{"Award Title": "Literal Café, &amp; value"})
        b = dict(a, **{REF: y})
        headings = [HEADER_ALIASES.get(k, k) for k in COLUMNS if k not in {"Calendar Type", "Delivery Period"}]
        original = self.make_source("synthetic tabs.txt", [a, b],
                                    headings=headings, delimiter="\t", bom=True, cp1252_rows=(2,))
        stage = self.make_stage("stage-tsv", [(RELEASES[0], original)])
        meta, = json.loads((stage / "official" / "provenance.json").read_text(encoding="utf-8"))["files"]
        self.assertEqual(meta["column_separator"], "tab")
        self.assertEqual(set(meta["unavailable_optional_fields"]), {"calendar_type", "delivery_period"})
        g, = report(stage)["leads"]
        self.assertEqual([m["award_reference"] for m in g["members"]], [x, y])
        for raw, ref, row in ((a,x,"1"),(b,y,"2")):
            loc = self.loc(stage=stage, source=original, case=ref, bid=bid, line=line, first=x, row=row)
            self.exact(loc, raw, stage=stage, source=original)

    def test_group_member_and_anchor_are_independent_exact_roles(self):
        loc = self.loc()
        # Valid syntax but no exact group/member/anchor match. No closest
        # reference, same-number Tender, sibling row, or other physical digest.
        variants = [
            {"group_first_award_reference":"88102"}, {"case_id":"philgeps:award:88102"},
            {"case_id":"philgeps:award:88104"}, {"case_id":"philgeps:award:88001"},
            {"case_id":"philgeps:award:88106"}, {"case_id":"philgeps:award:999002"},
            {"bid_reference":"88101"}, {"line_item_number":"2"}, {"source_release":"2027Q2"},
            {"source_record_number":"1"}, {"source_record_number":"3"}, {"source_record_number":"6"},
            {"source_record_number":"8"}, {"source_record_number":"10"}, {"source_record_number":"12"},
            {"source_record_number":"9"*4500}, {"case_id":"philgeps:award:"+"8"*4500},
            {"stage_provenance_sha256":"a"*64}, {"stage_observation_sha256":"b"*64},
        ]
        for change in variants:
            with self.subTest(change=list(change), short=str(change)[:90]):
                self.withheld({**loc, **change})
        self.withheld({**loc, "source_sha256":"f"*64})
        # Another physical digest has overlapping member set and equal visible
        # cells; a valid exact locator for it can match, never interchangeably.
        second = self.make_source("reordered different edition.csv", [self.b, self.a, self.c])
        stage = self.make_stage("multi-digest", [(RELEASES[0],self.original),
                                                (RELEASES[1],second)])
        first_loc = self.loc(stage=stage)
        second_loc = self.loc(stage=stage, source=second, release=RELEASES[1], row="2")
        self.exact(first_loc, self.a, stage=stage)
        self.exact(second_loc, self.a, stage=stage, source=second)
        self.withheld(first_loc, stage=stage, source=second)
        self.withheld(second_loc, stage=stage, source=self.original)

    def test_recomputed_stage_pins_do_not_hide_omitted_or_changed_full_bid_scope(self):
        # A selected-row-only check would pass every attack below. Each forged
        # archive remains a structurally valid stage, aliased rows stay identical,
        # both raw pins are recomputed, selected raw 21 cells unchanged, and the
        # selected group continues to have >=2 distinct Posted Award members.
        attacks = [
            ("omitted-third",4,self.unrelated,["88101","88102"]),
            ("omitted-tender-only",6,tender_only(record("999301","0")),["88101","88102","88103"]),
            ("omitted-other-numbered-line",7,self.unrelated,["88101","88102","88103"]),
            ("unshown-third-field",4,dict(self.c, **{"Contract Effectivity Date":"24/10/2026"}),["88101","88102"]),
            ("same-Bid-different-line-raw",7,dict(self.separate_line, **{"Item Name":"changed exact item"}),["88101","88102","88103"]),
            ("fabricated-extra-group-member",11,dict(self.a, **{REF:"88111"}),["88101","88102","88103","88111"]),
            ("altered-member-raw-spelling",4,dict(self.c, **{REF:"00088103"}),["88101","88102","88103"]),
            ("omitted-duplicate-selected-member",5,self.unrelated,["88101","88102","88103"]),
            ("withheld-other-singleton",9,self.unrelated,["88101","88102","88103"]),
        ]
        before_n = len(self.events(self.stage))
        for name, ordinal, replacement, members in attacks:
            with self.subTest(name=name):
                forged = self.cloned_stage("forged-"+name)
                # Avoid duplicate canonical Award history with different
                # values in the deliberately unrelated replacement.
                replacement = (record("999333","999444") if replacement is self.unrelated else replacement)
                self.assertEqual(self.forge_rows(forged, ordinal, replacement), len(RELEASES))
                self.assertEqual(len(self.events(forged)), before_n)
                self.selected_group(forged, cases=members)
                loc = self.loc(stage=forged)
                self.assertNotEqual(loc["stage_observation_sha256"], self.pins(self.stage)["stage_observation_sha256"])
                self.withheld(loc, stage=forged)
        relocated = self.cloned_stage("scope-rows-relocated")
        events = self.events(relocated)
        for event in events:
            if event["source_record_number"] in ("7","11"):
                event["source_record_number"] = {"7":"11","11":"7"}[event["source_record_number"]]
        self.event_file(relocated,events)
        self.selected_group(relocated,cases=["88101","88102","88103"])
        self.withheld(self.loc(stage=relocated),stage=relocated)
        # All undisclosed same-Award cells can be forged consistently without
        # changing the disclosed fingerprint. The archive's valid group still
        # cannot verify against the exact original.
        forged = self.cloned_stage("forged-hidden-common-field")
        for ordinal in (2,3,4,5):
            replacement = dict(self.rows[ordinal-1], **{"Contract End Date":"22/11/2026"})
            self.forge_rows(forged, ordinal, replacement)
        self.selected_group(forged, cases=["88101","88102","88103"])
        self.withheld(self.loc(stage=forged), stage=forged)
        # Scope is deliberate, not whole national or whole archive replay:
        # unrelated retained buyer row with a different Bid and Award may be
        # changed in a separately pinned structurally valid copy.
        outside = self.cloned_stage("unrelated-valid-stage")
        self.forge_rows(outside,11,dict(self.unrelated, **{"Award Title":"different out-of-scope value"}))
        self.selected_group(outside, cases=["88101","88102","88103"])
        self.exact(self.loc(stage=outside),self.a,stage=outside)

    def test_original_competing_scope_and_member_rows_under_missing_or_other_bid_cannot_be_omitted(self):
        p = self.a
        # These original competitors truthfully prevent some or all group
        # members from being assessed; forged archive elides that competitor
        # with an unrelated same-count row, recreating the eligible group.
        competing = [
            ("tender-conflict",6,tender_only(p, **{"Quantity":"101"})),
            ("tender-notice-conflict",6,tender_only(p, **{"Notice Title":"competing notice"})),
            ("invalid-award-bearing",6,dict(p, **{REF:"bad-ref"})),
            ("malformed-line",6,tender_only(p, **{LINE:"01"})),
            ("member-other-bid",5,dict(self.rows[4], **{BID:"999567"})),
            ("member-missing-bid",5,dict(self.rows[4], **{BID:""})),
            ("member-nonposted",5,dict(self.rows[4], **{"Award Notice Status":"Cancel"})),
            ("member-partial",5,dict(self.rows[4], **{"Awardee Organization Name":""})),
        ]
        for name,ordinal,competitor in competing:
            with self.subTest(name=name):
                rows = list(self.rows)
                rows[ordinal-1] = competitor
                original = self.make_source("original-"+name+".csv", rows)
                honest = self.make_stage("honest-"+name, [(r,original) for r in RELEASES])
                original_groups = [g for g in report(honest)["leads"] if g["bid_reference"] == "88001"
                                   and g["line_item_number"] == "1"]
                members = {m["award_reference"] for g in original_groups for m in g["members"]}
                self.assertNotIn("88101", members)
                loc = self.loc(stage=honest, source=original)
                self.withheld(loc, stage=honest, source=original)
                forged = self.cloned_stage("recomputed-"+name, honest)
                self.assertEqual(self.forge_rows(forged, ordinal, record("989001","989002")), len(RELEASES))
                self.assertEqual(len(self.events(honest)),len(self.events(forged)))
                self.selected_group(forged, source=original, cases=["88101","88102","88103"])
                self.withheld(self.loc(stage=forged,source=original),stage=forged,source=original)

    def test_alias_integrity_and_complete_original_metadata_required(self):
        # Missing metadata isn't supplied by another same-digest alias.
        for field in ("source_bytes","column_separator","character_encoding","raw_field_count",
                      "unavailable_optional_fields","count"):
            with self.subTest(field=field):
                stage = self.cloned_stage("missing-"+field)
                self.manifest_edit(stage,lambda m: m["files"][1].pop(field))
                self.withheld(self.loc(stage=stage),"unavailable",stage=stage)
        stage = self.cloned_stage("missing-national")
        self.manifest_edit(stage,lambda m: m["files"][1]["count"].pop("national_records"))
        self.withheld(self.loc(stage=stage),"unavailable",stage=stage)
        stage = self.cloned_stage("wrong-byte-count")
        self.manifest_edit(stage,lambda m: m["files"][1].update(source_bytes=self.original.stat().st_size+1))
        self.withheld(self.loc(stage=stage),"mismatch",stage=stage)
        stage = self.cloned_stage("wrong-encoding")
        self.manifest_edit(stage,lambda m: m["files"][1].update(character_encoding="invented encoding"))
        self.withheld(self.loc(stage=stage),"mismatch",stage=stage)
        stage = self.cloned_stage("wrong-separator")
        self.manifest_edit(stage,lambda m: m["files"][1].update(column_separator="tab"))
        self.withheld(self.loc(stage=stage),"mismatch",stage=stage)
        stage = self.cloned_stage("wrong-count")
        self.manifest_edit(stage,lambda m:[e["count"].update(national_records=len(self.rows)+1) for e in m["files"]])
        self.withheld(self.loc(stage=stage),"mismatch",stage=stage)
        stage = self.cloned_stage("wrong-fallback-count")
        self.manifest_edit(stage,lambda m: m["files"][1]["count"].update(tagum_cells_with_windows_encoding_fallback=3))
        self.withheld(self.loc(stage=stage),"mismatch",stage=stage)
        # A single forged alias (identical raw source digest) fails the staged
        # audit before selected row output, rather than borrowing the good alias.
        stage = self.cloned_stage("row-alias-disagrees")
        self.forge_rows(stage,4,dict(self.c,**{"Award Title":"rival alias"}),release=RELEASES[1])
        self.withheld(self.loc(stage=stage),"unavailable",stage=stage)

    def test_malformed_width_anywhere_and_unknown_or_ambiguous_headers_never_match(self):
        # Actual importer accepts an unrelated malformed-width national row
        # by skipping it; this verifier must refuse to prove complete scope.
        source = self.make_source("bad width.csv",self.rows,bad_width=True)
        stage = self.make_stage("bad-width-stage",[(RELEASES[0],source)])
        entry, = json.loads((stage/"official"/"provenance.json").read_text(encoding="utf-8"))["files"]
        self.assertEqual(entry["count"]["wrong_number_of_columns"],1)
        self.selected_group(stage,source,cases=["88101","88102","88103"])
        self.withheld(self.loc(stage=stage,source=source),"unavailable",stage=stage,source=source)

        # An invalid original may never produce a stage honestly. Even if an
        # adversary invents metadata/pins for that exact byte container, the
        # production importer must parse and fail on the malformed original.
        for name, appended in (
            ("buyer-wrong-width", self.a["Procuring Entity (PE)"].encode("utf-8")+b",short\r\n"),
            ("unclosed-quote", b'"OTHER BUYER,unterminated\r\n'),
        ):
            with self.subTest(malformed_original=name):
                malformed = self.root/(name+".csv")
                malformed.write_bytes(self.original.read_bytes()+appended)
                forged = self.cloned_stage(name+"-fabricated")
                digest=sha256(malformed)
                self.manifest_edit(forged, lambda m:[
                    (e.update(source_sha256=digest, source_bytes=malformed.stat().st_size),
                     e["count"].update(national_records=len(self.rows)+1)) for e in m["files"]])
                events=self.events(forged)
                for e in events:e["source_sha256"]=digest
                self.event_file(forged,events)
                self.selected_group(forged,malformed,cases=["88101","88102","88103"])
                self.withheld(self.loc(stage=forged,source=malformed),"unavailable",stage=forged,source=malformed)
        for name,headings in (
            ("unknown",[ *COLUMNS, "Unknown extra source heading"]),
            ("alias-duplicate",[ *COLUMNS, HEADER_ALIASES["Funding Source"]]),
        ):
            with self.subTest(name=name):
                source = self.make_source(name+".csv",self.rows,headings=headings)
                stage = self.make_stage(name+"-stage",[(RELEASES[0],source)])
                self.assertEqual(report(stage)["leads"],[])
                self.withheld(self.loc(stage=stage,source=source),"unavailable",stage=stage,source=source)

    def test_raw_stage_binding_no_normalized_text_or_active_pointer_fallback(self):
        original_loc = self.loc()
        for filename in ("provenance.json",OBSERVATIONS_FILE):
            with self.subTest(file=filename):
                name = "repacked-provenance" if filename=="provenance.json" else "repacked-archive"
                stage = self.cloned_stage(name)
                p = stage/"official"/filename
                raw = p.read_bytes()
                self.assertNotIn(b"\r\n",raw)
                p.write_bytes(raw.replace(b"\n",b"\r\n"))
                self.assertNotEqual(self.pins(stage),self.pins(self.stage))
                self.withheld(original_loc,stage=stage)
                self.exact(self.loc(stage=stage),self.a,stage=stage)
        for name in ("provenance.json",OBSERVATIONS_FILE):
            stage = self.cloned_stage("missing-"+name)
            (stage/"official"/name).unlink()
            self.withheld(original_loc,"unavailable",stage=stage)
        # Exact input paths only. A live-looking pointer in a fresh root
        # must not cause searching for the actual stage or other original.
        empty = self.root/"empty-stage";empty.mkdir()
        (empty/"active.json").write_text(json.dumps({"stage":str(self.stage)}),encoding="utf-8")
        self.withheld(original_loc,"unavailable",stage=empty)
        self.withheld(original_loc,"unavailable",source=self.root/"not-found.csv")
        self.withheld(original_loc,"unavailable",source=empty)

    def test_exact_locator_keys_types_bom_size_path_and_deep_json(self):
        loc = self.loc()
        raw = json.dumps(loc,separators=(",",":")).encode("utf-8")
        self.assertEqual(list(loc),list(KEYS))
        bad = [
            {"schema":"bantay-other-source-locator/v1"}, {"case_id":"philgeps:tender:88101"},
            {"case_id":"philgeps:award:088101"}, {"case_id":"philgeps:award:0"},
            {"case_id":"philgeps:award:８８１０１"}, {"case_id":88101},
            {"bid_reference":"088001"}, {"bid_reference":88001}, {"line_item_number":"01"},
            {"line_item_number":True}, {"group_first_award_reference":"0"},
            {"source_release":"2026Q5"}, {"source_record_number":"02"},
            {"source_record_number":2}, {"source_record_number":False}, {"source_record_number":"0"},
            {"source_record_number":"1e0"}, {"fields":FIELDS[::-1]},
            {"fields":FIELDS+["notice_to_proceed_date"]}, {"fields":FIELDS[:-1]},
            {"dashboard_snapshot_id":"a"*64}, {"raw_cells":PRIVATE}, {"source_path":PRIVATE},
        ]
        for d in DIGESTS:
            bad.extend(({d:"A"*64},{d:"x"*64},{d:None},{d:"a"*63}))
        for change in bad:
            with self.subTest(change=str(change)[:160]):
                self.invalid(json.dumps({**loc,**change}).encode("utf-8"))
        for key in loc:
            self.invalid(json.dumps({k:v for k,v in loc.items() if k!=key}).encode("utf-8"))
        for payload in (
            b"",b"[]",b"null",b"{}",b'{"x":NaN}',b'{"x":Infinity}',b'{"x":1e9999}',
            b"\xff"+raw,b"\xef\xbb\xbf\xef\xbb\xbf"+raw,raw+b"x",
            raw[:-1]+b',"case_id":"philgeps:award:88101"}',
            b'{"'+PRIVATE.encode()+b'":'+b'['*1500+b'0'+b']'*1500+b'}',
            raw+b" "*(LIMIT+1-len(raw)),
        ):
            self.invalid(payload)
        for payload in (raw,b"\xef\xbb\xbf"+raw,
                        raw+b" "*(LIMIT-len(raw)),
                        b"\xef\xbb\xbf"+raw+b" "*(LIMIT-len(raw)-3)):
            self.locator.write_bytes(payload)
            self.assertEqual(self.invoke(),{"schema_version":1,"status":"matched","cells":cells(self.a)})
        self.invalid(b"\xef\xbb\xbf"+raw+b" "*(LIMIT-len(raw)-2))
        for key in ("stage","source","locator"):
            for rawpath in ("", "-", "../forbidden", "some/../forbidden",
                            "//server/share/file", r"\\server\share\file", "https://example.invalid/",
                            "source:stream", "bad\nname", "x"*4097):
                with self.subTest(path_arg=key,path=rawpath[:40]):
                    self.invalid(raw,**{key:rawpath})


    def test_bounded_stage_and_original_captures_and_corrupt_stage_json(self):
        loc = self.loc()
        lengths = {
            "_MAX_MANIFEST": (self.stage/"official"/"provenance.json").stat().st_size,
            "_MAX_ARCHIVE": (self.stage/"official"/OBSERVATIONS_FILE).stat().st_size,
            "_MAX_SOURCE": self.original.stat().st_size,
        }
        # Exact inclusive limits with tiny real files: don't allocate a 1GiB
        # sparse file or require an unusual test filesystem.
        for bound,n in lengths.items():
            with self.subTest(bound=bound):
                with patch.object(verifier,bound,n):
                    self.exact(loc,self.a)
                with patch.object(verifier,bound,n-1):
                    self.withheld(loc,"unavailable")
        for i,payload in enumerate((
            b'{"evidence_schema_version":1,"evidence_schema_version":1,"files":[]}',
            b'{"evidence_schema_version":1,"files":[],"x":1e9999}',
            b'{"evidence_schema_version":1,"files":[],"x":NaN}',
            b'{"evidence_schema_version":1,"files":[],"x":'+b'['*1500+b'0'+b']'*1500+b'}',
            b'{"evidence_schema_version":true,"files":[]}',
            b'{"evidence_schema_version":1,"files":null}',
            b'\xff'+PRIVATE.encode(),
        )):
            with self.subTest(manifest=i):
                stage=self.cloned_stage("malformed-manifest-"+str(i))
                (stage/"official"/"provenance.json").write_bytes(payload)
                self.withheld(self.loc(stage=stage),"unavailable",stage=stage)
        for i,payload in enumerate((b'{"values":{},"values":{}}\n',
                                    b'{"values":{"x":1e9999}}\n',
                                    b'{"values":{"x":'+b'['*1500+b'0'+b']'*1500+b'}}\n',
                                    b'{"x":"'+b'X'*(2*1024*1024)+b'"}\n',b'\xff\n')):
            with self.subTest(archive=i):
                stage=self.cloned_stage("malformed-archive-"+str(i))
                (stage/"official"/OBSERVATIONS_FILE).write_bytes(payload)
                self.withheld(self.loc(stage=stage),"unavailable",stage=stage)
        self.invalid(json.dumps(loc).encode("utf-8"),locator=self.stage)

    def test_each_caller_file_captured_once_and_normal_importer_reads_private_copy(self):
        loc=self.loc()
        self.write_locator(loc)
        before=self.tree()
        watched={self.locator:self.locator.name,self.original:self.original.name,
                 self.stage/"official"/"provenance.json":"manifest",
                 self.stage/"official"/OBSERVATIONS_FILE:"observations"}
        opens={name:0 for name in watched.values()}
        real_path_open=Path.open
        real_os_open=os.open

        def count_path(path):
            if isinstance(path,(str,Path)) and (p:=Path(path)) in watched:
                opens[watched[p]]+=1

        def path_open(path,*args,**kwargs):
            count_path(path)
            return real_path_open(path,*args,**kwargs)

        def os_open(path,*args,**kwargs):
            count_path(path)
            return real_os_open(path,*args,**kwargs)

        with patch.object(Path,"open",path_open),patch.object(os,"open",os_open), \
             patch.object(verifier,"source_release",wraps=verifier.source_release) as importer, \
             patch.object(verifier,"audit_award_repeated_fingerprints",
                          wraps=verifier.audit_award_repeated_fingerprints) as audit:
            result=self.invoke(unchanged=False)
        self.assertEqual(result,{"schema_version":1,"status":"matched","cells":cells(self.a)})
        self.assertEqual(opens,{name:1 for name in opens})
        audit.assert_called_once()
        importer.assert_called_once()
        original_copy=Path(importer.call_args.args[0])
        self.assertNotEqual(original_copy,self.original)
        self.assertNotEqual(original_copy.parent,self.original.parent)
        self.assertFalse(original_copy.exists()) # private scratch removed
        self.assertEqual(self.tree(),before)

    def test_changed_caller_during_capture_never_outputs_cells(self):
        loc=self.loc()
        real_open=Path.open
        self.write_locator(loc)
        for target in (self.locator,self.original,self.stage/"official"/"provenance.json",
                       self.stage/"official"/OBSERVATIONS_FILE):
            with self.subTest(captured=target.name):
                # Intercept the actual caller stream only; change mtime after
                # the first nonempty captured block but before _file finishes.
                # Restore the synthetic input after testing the identity guard.
                stat_before=target.stat()
                state={"changed":False}
                class DriftStream:
                    def __init__(self,handle):self.handle=handle
                    def __getattr__(self,key):return getattr(self.handle,key)
                    def __enter__(self):self.handle.__enter__();return self
                    def __exit__(self,*args):return self.handle.__exit__(*args)
                    def read(self,*args,**kwargs):
                        value=self.handle.read(*args,**kwargs)
                        if value and not state["changed"]:
                            os.utime(target,ns=(stat_before.st_atime_ns,stat_before.st_mtime_ns+2_000_000_000))
                            state["changed"]=True
                        return value

                def open_drift(path,*args,**kwargs):
                    handle=real_open(path,*args,**kwargs)
                    return DriftStream(handle) if path==target else handle

                try:
                    with patch.object(Path,"open",open_drift):
                        if target==self.locator:
                            with self.assertRaises(ValueError) as err:self.invoke(unchanged=False)
                            self.assertNotIn(str(self.root),str(err.exception))
                        else:
                            result=self.invoke(unchanged=False)
                            self.assertEqual(result,{"schema_version":1,"status":"unavailable"})
                    self.assertTrue(state["changed"])
                finally:
                    os.utime(target,ns=(stat_before.st_atime_ns,stat_before.st_mtime_ns))
        self.exact(loc,self.a)


    def test_exact_frozen_archive_rechecked_between_report_and_scope_passes(self):
        loc=self.loc()
        original=verifier._staged_scope
        called=[]
        def changed_scratch(frozen, request, members):
            # The stage audit ran on the real original capture. Simulate
            # same-size scratch corruption before the later scope pass, even
            # preserving mtime. It cannot substitute another valid archive.
            raw=frozen.read_bytes()
            changed=raw.replace(b"PRIVATE_OPTIONAL_DELIVERY_SITE",b"PRIVaTE_OPTIONAL_DELIVERY_SITE")
            self.assertNotEqual(changed,raw)
            self.assertEqual(len(changed),len(raw))
            before=frozen.stat()
            frozen.write_bytes(changed)
            os.utime(frozen,ns=(before.st_atime_ns,before.st_mtime_ns))
            called.append(frozen)
            return original(frozen,request,members)
        with patch.object(verifier,"_staged_scope",side_effect=changed_scratch):
            self.withheld(loc,"unavailable")
        self.assertEqual(len(called),1)
        self.assertFalse(called[0].exists())
        self.exact(loc,self.a)


    def test_exact_frozen_original_rechecked_after_import_and_header_validation(self):
        loc=self.loc()
        decoder=verifier.source_release
        called=[]
        def changed_scratch(frozen,release,page):
            frame,metadata=decoder(frozen,release,page)
            # The parsed rows and header remain genuinely sourced: only the
            # captured scratch container is changed after decode. Preserve
            # its length/mtime and ensure the final byte pin is rechecked.
            before=frozen.stat()
            raw=frozen.read_bytes()
            changed=raw.replace(b"OTHER BUYER",b"other buyer")
            self.assertNotEqual(changed,raw)
            self.assertEqual(len(changed),len(raw))
            frozen.write_bytes(changed)
            os.utime(frozen,ns=(before.st_atime_ns,before.st_mtime_ns))
            called.append(frozen)
            return frame,metadata
        with patch.object(verifier,"source_release",side_effect=changed_scratch):
            self.withheld(loc,"unavailable")
        self.assertEqual(len(called),1)
        self.assertFalse(called[0].exists())
        self.exact(loc,self.a)

    def test_symlink_caller_files_and_stage_root_are_not_followed(self):
        loc=self.loc()
        self.write_locator(loc)
        linked_locator=self.root/"linked-locator.json"
        linked_source=self.root/"linked-original.csv"
        linked_stage=self.root/"linked-stage"
        try:
            linked_locator.symlink_to(self.locator)
            linked_source.symlink_to(self.original)
            linked_stage.symlink_to(self.stage,target_is_directory=True)
        except (OSError,NotImplementedError) as exc:
            # Some normal Windows CI accounts cannot create symlinks.
            self.skipTest("File symlinks are unavailable to this test account: "+type(exc).__name__)
        self.invalid(json.dumps(loc).encode("utf-8"),locator=linked_locator)
        self.withheld(loc,"unavailable",source=linked_source)
        self.withheld(loc,"unavailable",stage=linked_stage)
        forged=self.cloned_stage("linked-stage-input")
        manifest=forged/"official"/"provenance.json"
        manifest.unlink()
        manifest.symlink_to(self.stage/"official"/"provenance.json")
        self.withheld(loc,"unavailable",stage=forged)

    def test_legacy_other_route_remains_exact_and_new_role_rejects_old_locator(self):
        a = self.make_source("legacy route a.csv",[record("00020","0009")])
        b = self.make_source("legacy route b.csv",[record("100","9")])
        stage = self.make_stage("stage-old-route",[(RELEASES[0],a),(RELEASES[1],b)])
        loc = {"schema_version":1,"source_system":"philgeps_quarterly",
               "audit":"award_bid_reference_audit","selection_key":"philgeps:award:9",
               "case_id":"philgeps:award:9","candidate_case_id":"philgeps:tender:20",
               "source_release":RELEASES[0],"source_sha256":sha256(a),"source_record_number":"1",
               "fields":["award_reference","bid_reference"]}
        before = self.tree()
        self.assertEqual(verify_source_row(stage,a,loc),
                         {"schema_version":1,"status":"matched","cells":{"award_reference":"0009","bid_reference":"00020"}})
        self.assertEqual(self.tree(),before)
        self.invalid(json.dumps(loc).encode("utf-8"),stage=stage,source=a)
        with self.assertRaises(ValueError):
            verify_source_row(self.stage,self.original,self.loc())


if __name__ == "__main__":
    unittest.main()
