"""Real offline CLI and fixed-stage errors for Award NTP vs contract end (synthetic only)."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

import test_refresh_official as staging
import test_award_ntp_contract_end_chronology_audit as fixtures
from refresh_official import AWARD_FILE, COLUMNS
from source_observations import OBSERVATIONS_FILE, sha256
from tools import audit_award_ntp_contract_end_chronology as cli


CLI = Path(__file__).resolve().parents[1] / "tools" / "audit_award_ntp_contract_end_chronology.py"
PRIVATE = "PRIVATE_SYNTHETIC_MERGED_OUTPUT_OR_PATH"
D19, D20, D21 = fixtures.D19, fixtures.D20, fixtures.D21
record = fixtures.record


class AwardNtpContractEndChronologyCliTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.root
        self.base = self.fx.fixture_base()

    def tree(self):
        return {
            p.relative_to(self.root): (p.lstat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in self.root.rglob("*")
        }

    def invoke(self, *args):
        before = self.tree()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("BANTAY_")}
        env.update(BANTAY_DATA_DIR=str(self.root / "not-the-selected-stage"),
                   BANTAY_DB_PATH=str(self.root / "never-open-review.sqlite3"))
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(CLI), *map(str, args)],
            cwd=self.root, env=env, capture_output=True, encoding="utf-8", timeout=45,
        )
        self.assertEqual(self.tree(), before)
        for forbidden in (PRIVATE, fixtures.PRIVATE, "Fictional Supplier", str(self.root),
                          "never-open-review", "Traceback"):
            self.assertNotIn(forbidden, result.stdout + result.stderr)
        return result

    def invalid(self, *args, usage=False):
        result = self.invoke(*args)
        self.assertEqual((result.returncode, result.stdout), (2 if usage else 1, ""))
        self.assertEqual(json.loads(result.stderr), {
            "status": "error", "error": "invalid_arguments" if usage else "invalid_or_incomplete_stage",
        })

    def report(self, stage):
        result = self.invoke("--stage-dir", stage)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        doc = json.loads(result.stdout)
        before = self.tree()
        self.assertEqual(cli.report(stage), doc)
        self.assertEqual(self.tree(), before)
        return doc, result.stdout

    def test_real_source_ordinal_alias_and_same_award_scope_not_merged_projection(self):
        original = self.fx.source("a.csv",
            record("999", D21, D20, **{"Procuring Entity (PE)": "OTHER BUYER",
                                      "Award Title": "first\r\nsecond line"}),
            record(" 00610 ", "21/10/2026 8:05 AM", " 20/10/2026 ", bid=" 00610 "),
            record("611", D20, D20), record("612", D21, ""),
            record("613", D21, D20, status="Cancel"), record("broken", D21, D20, bid="610"))
        second = self.fx.source("b.csv", record("612", "", D20))
        first, _ = self.fx.stage(self.base, original, "one", "2026Q4")
        merged, _ = self.fx.stage(first, second, "two", "2027Q1")
        alias, _ = self.fx.stage(merged, original, "alias", "2027Q2")
        official = alias / "official"
        # Only the verified manifest and observation archive are evidence.
        # A damaged merged CSV, stale exclusion receipt or private score file
        # cannot substitute dates or prevent replay of these original rows.
        for name in (AWARD_FILE, "scoring_exclusions.json", "source_disagreements.json"):
            (official / name).write_text(PRIVATE, encoding="utf-8")
        doc, raw = self.report(alias)
        self.assertEqual((doc["schema_version"], doc["status"]), (1, "assessed"))
        self.assertEqual(set(doc), {"schema_version", "status", "coverage", "leads",
                                   "reviewer_check", "limitations"})
        c = doc["coverage"]
        self.assertEqual((c["bound_awards"], c["assessed_awards"], c["ambiguous_awards"],
                          c["unassessed_awards"], c["nonposted_awards"], c["legacy_rows"]), (4, 2, 0, 2, 1, 1))
        lead, = doc["leads"]
        meta = staging.json_file(official / "provenance.json")["files"]
        digest = sha256(original)
        self.assertEqual(lead, {
            "case_id": "philgeps:award:610", "award_reference": "610",
            "tender_case_id": "philgeps:tender:610", "bid_reference": "610",
            "status": "recorded_ntp_after_contract_end", "notice_to_proceed_date": "2026-10-21",
            "contract_end_date": "2026-10-20",
            "observations": [{
                "source_release": release, "source_sha256": digest, "source_record_number": "2",
                "observed_at": next(m["observed_at"] for m in meta if m["release"] == release
                                    and m["source_sha256"] == digest),
                "raw_award_reference": " 00610 ", "raw_bid_reference": " 00610 ",
                "raw_award_notice_status": "Posted", "raw_notice_to_proceed_date": "21/10/2026 8:05 AM",
                "raw_contract_end_date": " 20/10/2026 ",
            } for release in ("2026Q4", "2027Q2")],
        })
        self.assertIn("Notice to Proceed", doc["reviewer_check"])
        self.assertIn("contract", doc["reviewer_check"].lower())
        self.assertIn("corruption", doc["limitations"].lower())
        # Reverse transport order, not source dates. No chronology of edition
        # publication is inferred from these labels.
        manifest, observations = official / "provenance.json", official / OBSERVATIONS_FILE
        manifest_data = staging.json_file(manifest)
        manifest_data["files"].reverse()
        manifest.write_text(json.dumps(manifest_data), encoding="utf-8")
        observations.write_bytes(b"".join(reversed(observations.read_bytes().splitlines(keepends=True))))
        self.assertEqual(self.report(alias), (doc, raw))

    def test_legacy_unavailable_is_not_assessed_and_missing_versioned_archive_refuses(self):
        official = self.base / "official"
        (official / AWARD_FILE).write_text(PRIVATE, encoding="utf-8")
        doc, _ = self.report(self.base)
        self.assertEqual((doc["schema_version"], doc["status"], doc["reason"], doc["coverage"], doc["leads"]),
                         (1, "unavailable", "observation_archive_unavailable", None, []))
        unexpected = official / OBSERVATIONS_FILE
        unexpected.write_bytes(b"{}\n")
        self.invalid("--stage-dir", self.base)
        unexpected.unlink()
        (official / AWARD_FILE).unlink()

        stage, _ = self.fx.stage(self.base, self.fx.source("source.csv", record("900", D21, D20)), "versioned")
        archive = stage / "official" / OBSERVATIONS_FILE
        archive.unlink()
        self.invalid("--stage-dir", stage)

    def test_malformed_manifest_and_archive_fails_generic_no_partial_evidence_or_path(self):
        stage, _ = self.fx.stage(self.base, self.fx.source("source.csv", record("901", D21, D20)), PRIVATE)
        official = stage / "official"
        manifest, observations = official / "provenance.json", official / OBSERVATIONS_FILE
        meta, original = manifest.read_bytes(), observations.read_bytes()
        for corrupt in (b"", b"\xff", b'{"duplicate":1,"duplicate":2}', b'{"other":1e999}',
                        ('{"irrelevant":"' + PRIVATE + '"}').encode("utf-8")):
            with self.subTest(archive=corrupt[:16]):
                observations.write_bytes(corrupt)
                self.invalid("--stage-dir", stage)
        observations.write_bytes(original)
        # Same number of event lines and apparently valid source cells do not
        # authorize a citation to a different raw digest.
        rows = [json.loads(line) for line in original.splitlines()]
        decoded, = [row for row in rows if row["value_origin"] == "decoded_source_cells"]
        decoded["source_sha256"] = "f" * 64
        observations.write_bytes(b"".join((json.dumps(row) + "\n").encode("utf-8") for row in rows))
        self.invalid("--stage-dir", stage)
        observations.write_bytes(original)
        for corrupt in (b'{"files":[],"files":[]}', b"\xff",
                        json.dumps({**json.loads(meta), "evidence_schema_version": True}).encode("utf-8")):
            with self.subTest(manifest=corrupt[:16]):
                manifest.write_bytes(corrupt)
                self.invalid("--stage-dir", stage)
        manifest.write_bytes(meta)
        doc, _ = self.report(stage)
        self.assertEqual([x["award_reference"] for x in doc["leads"]], ["901"])

    def test_unattested_header_and_nonposted_only_are_unavailable_not_clear(self):
        extra = "Notice to Proceed Date (Unknown Alternate)"
        raw = staging.csv_file(self.root / "extra-header.csv", [*COLUMNS, extra],
                               [{**record("920", D21, D20), extra: D19}])
        a, _ = self.fx.stage(self.base, raw, "extra-heading", "2026Q4")
        b, _ = self.fx.stage(a, self.fx.source("nonposted.csv", record("921", D21, D20, status="Cancel")),
                             "nonposted", "2027Q1")
        doc, _ = self.report(b)
        self.assertEqual((doc["status"], doc["leads"]), ("unavailable", []))
        c = doc["coverage"]
        self.assertEqual((c["bound_awards"], c["assessed_awards"], c["unassessed_awards"],
                          c["header_unattested_awards"], c["nonposted_awards"]), (2, 0, 2, 1, 1))

    def test_explicit_root_once_and_no_unsafe_or_guessed_source(self):
        for args in ((), ("--stage", self.base), ("--stage-dir", self.base, "--stage-dir", self.base),
                     ("--original", PRIVATE)):
            with self.subTest(args=args):
                self.invalid(*args, usage=True)
        nested = self.root / "nested"
        nested.mkdir()
        for path in ("", nested / ".." / self.base.name, self.base / "official",
                     self.base / "official" / "provenance.json", self.root / "missing-stage"):
            with self.subTest(path=path):
                self.invalid("--stage-dir", path)


if __name__ == "__main__":
    unittest.main()
