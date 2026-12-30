"""Only opted-in private builds may carry same-row Award publication evidence."""
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import publish_dashboard as publisher
import release_bundle as bundle
import test_publish_tender_procurement_mode_audit as mode
import test_publish_award_ntp_chronology_audit as ntp
import test_publish_awardee_name_conflict_audit as names
import test_publish_source_amount_conflict_audit as money
from test_award_publication_chronology_cli import source_row
import test_refresh_official as staging
from source_observations import OBSERVATIONS_FILE, sha256
from tools.audit_award_publication_chronology import report


KEY = "award_publication_chronology_audit"
FLAG = "--include-award-publication-chronology-audit"
REF = " 00610 "


class AwardPublicationChronologyPublisherTests(unittest.TestCase):
    run_cli = staticmethod(money.SourceAmountConflictPublicationTests.run_cli)
    dataset = staticmethod(money.SourceAmountConflictPublicationTests.dataset)

    @classmethod
    def setUpClass(cls):
        fx = staging.RefreshSnapshotTests()
        fx.setUp()
        cls.addClassCleanup(fx.doCleanups)
        cls.legacy = fx.fixture_base()

        def first(file, raw_ref):
            return fx.source(file, staging.source_fields("4", **{
                "Procuring Entity (PE)": "OTHER", "Notice Title": "two\nlines"}),
                source_row("91", raw_ref, "21/10/2026", "20/10/2026"),
                source_row("93", "612", "21/10/2026", ""))
        cls.first = first("first.csv", REF)
        second = fx.source("partial.csv", source_row("93", "612", "", "20/10/2026"))
        a, _ = fx.stage(cls.legacy, cls.first, "a")
        b, _ = fx.stage(cls.legacy, first("revised.csv", "610"), "b")
        cls.original, _ = fx.stage(a, second, "original", "2027Q1")
        cls.revised, _ = fx.stage(b, second, "revised", "2027Q1")
        same = fx.source("equal.csv", source_row("91", "610", "21/10/2026", "21/10/2026"))
        cls.same, _ = fx.stage(cls.legacy, same, "same")
        # Even a complete reversal becomes unassessed if another edition for
        # that same Award has an unprojected, potentially competing date heading.
        extra = "Publish Date(Award)"
        headings = list(staging.COLUMNS) + [extra]
        uncertain = staging.csv_file(fx.root / "unmapped.csv", headings,
            [{**source_row("91", "610", "21/10/2026", "20/10/2026"), extra: "22/10/2026"}])
        cls.unknown, _ = fx.stage(a, uncertain, "uncertain", "2027Q1")

    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory()))
        self.stage = self.tmp / "stage"
        shutil.copytree(self.original, self.stage)
        self.fit = self.enterContext(patch.object(publisher, "analyze", side_effect=lambda _: money.pub.analysis_fixture()))
        self.enterContext(patch.object(publisher, "dashboard_data", side_effect=self.dataset))

    def test_private_flag_exact_source_rows_independent_switches_rankings_unchanged(self):
        expected = report(self.stage)
        lead, = expected["leads"]
        self.assertEqual((lead["case_id"], lead["award_date"], lead["award_published_date"]),
                         ("philgeps:award:610", "2026-10-21", "2026-10-20"))
        anchor, = lead["observations"]
        self.assertEqual(tuple(anchor[k] for k in ("source_release", "source_sha256", "source_record_number",
                         "raw_award_reference", "raw_award_date", "raw_award_published_date")),
                         ("2026Q4", sha256(self.first), "2", REF, "21/10/2026", "20/10/2026"))
        self.assertEqual(lead["status"], "recorded_award_publication_before_award")
        self.assertEqual(expected["coverage"]["unassessed_awards"], 1)  # split rows never combine
        options = [(FLAG, KEY, expected), (mode.FLAG, mode.KEY, mode.report(self.stage)),
                   (ntp.FLAG, ntp.KEY, ntp.report(self.stage)), (names.FLAG, names.KEY, names.report(self.stage)),
                   *((f, k, fn(self.stage)) for f, k, _, fn in money.OPTIONS)]
        all_ids = tuple(range(len(options)))
        choices = [(), (0,), *((0, i) for i in all_ids[1:]), all_ids[1:], all_ids]
        ids = set()
        out = self.tmp / "out"
        for selected in choices:
            with self.subTest(selected=selected):
                self.run_cli("--data", self.stage, "--output", out, *(options[i][0] for i in selected))
                html = out / money.period.HTML
                data = money.pub.payload(html)
                sid = data.pop("snapshot_id")
                self.assertEqual(data, {**self.dataset(None, self.stage), **{options[i][1]: options[i][2] for i in selected}})
                self.assertEqual(sid, money.pub.snapshot(data))
                ids.add(sid)
                ranked = {p.name: p.read_bytes() for p in out.glob("*.csv")}
                self.assertEqual(len(ranked), 5)
                metrics = staging.json_file(out / "validation.json")
                self.assertEqual(metrics.pop("snapshot_id"), sid)
                if not selected:
                    baseline = ranked, metrics
                    self.assertNotIn(sha256(self.first).encode("ascii"), html.read_bytes())
                else:
                    self.assertEqual((ranked, metrics), baseline)
        self.assertEqual(len(ids), len(choices))
        # The same output directory can be reused. A later default build
        # must not retain a previously opted-in private report or its citations.
        self.run_cli("--data", self.stage, "--output", out)
        self.assertNotIn(KEY, money.pub.payload(out / money.period.HTML))
        self.assertNotIn(sha256(self.first).encode("ascii"), (out / money.period.HTML).read_bytes())

    def test_legacy_unavailable_and_assessed_equal(self):
        out = self.tmp / "out"
        for stage, status in ((self.legacy, "unavailable"), (self.same, "assessed")):
            with self.subTest(status=status):
                self.run_cli(FLAG, "--data", stage, "--output", out)
                data = money.pub.payload(out / money.period.HTML)[KEY]
                self.assertEqual(data, report(stage))
                self.assertEqual((data["status"], data["leads"]), (status, []))
                if status == "unavailable":
                    self.assertIsNone(data["coverage"])
                else:
                    self.assertEqual(data["coverage"]["assessed_awards"], 1)

    def test_unattested_header_prevents_clean_or_adverse_finding(self):
        out = self.tmp / "uncertain"
        self.run_cli(FLAG, "--data", self.unknown, "--output", out)
        result = money.pub.payload(out / money.period.HTML)[KEY]
        self.assertEqual(result, report(self.unknown))
        self.assertEqual((result["status"], result["leads"]), ("unavailable", []))
        counts = result["coverage"]
        # 610 has a genuine canonical reversal and an unattested edition;
        # 612 has only a partial date pair. Neither was assessed.
        self.assertEqual(tuple(counts[k] for k in ("bound_awards", "assessed_awards",
                         "ambiguous_awards", "unassessed_awards", "header_unattested_award_rows",
                         "header_unattested_awards")), (2, 0, 0, 2, 1, 1))

    def test_frozen_private_direct_and_sealed_stage_not_replaced_original(self):
        expected = report(self.original)
        changed = report(self.revised)
        self.assertEqual(changed["coverage"], expected["coverage"])
        for k in ("case_id", "award_date", "award_published_date"):
            self.assertEqual(changed["leads"][0][k], expected["leads"][0][k])
        self.assertNotEqual(changed["leads"][0]["observations"], expected["leads"][0]["observations"])

        def mutate_after_copy(src, dst):
            bundle.copy_release_data(src, dst)
            shutil.copytree(self.revised, src, dirs_exist_ok=True)

        def checked_fit(root):
            self.assertNotEqual(Path(root).resolve(), self.stage.resolve())
            self.assertEqual(report(root), expected)
            return money.pub.analysis_fixture()

        for destflag in ("--output", "--release-root"):
            with self.subTest(dest=destflag):
                shutil.copytree(self.original, self.stage, dirs_exist_ok=True)
                dest = self.tmp / destflag.strip("-")
                sealed = destflag == "--release-root"
                if sealed:
                    old_id, old = publisher.publish_release(self.stage, dest)
                with patch.object(publisher, "copy_release_data", side_effect=mutate_after_copy), \
                        patch.object(publisher, "analyze", side_effect=checked_fit) as fit:
                    self.run_cli(FLAG, "--data", self.stage, destflag, dest)
                fit.assert_called_once()
                self.assertEqual(report(self.stage), changed)
                if sealed:
                    new, = (p for p in (dest / "editions").iterdir() if p != old)
                    self.assertEqual(report(new / "data"), expected)
                    self.assertEqual(bundle.verify_release(new, new.name)["model_input_id"],
                                     bundle.verify_release(old, old_id)["model_input_id"])
                    self.assertEqual((new / bundle.CASE_INDEX_NAME).read_bytes(), (old / bundle.CASE_INDEX_NAME).read_bytes())
                    self.assertFalse((dest / "active.json").exists())
                    html = new / bundle.DASHBOARD_PATH
                else:
                    html = dest / money.period.HTML
                self.assertEqual(money.pub.payload(html)[KEY], expected)

    def test_divergent_citations_missing_or_malformed_after_copy_never_publish(self):
        dest, out = self.tmp / "releases", self.tmp / "out"
        old_id, old = publisher.publish_release(self.stage, dest, activate=True)
        pointer = (dest / "active.json").read_bytes()
        out.mkdir()
        (out / money.period.HTML).write_bytes(b"untouched")
        for broken in ("divergent source locators", "missing", "malformed", "forged projection",
                       "invalid header count", "header coverage changed"):
            def changed_copy(src, dst):
                bundle.copy_release_data(self.revised if broken == "divergent source locators" else src, dst)
                archive = Path(dst) / "official" / OBSERVATIONS_FILE
                if broken == "missing":
                    archive.unlink()
                elif broken == "malformed":
                    archive.write_bytes(b"{bad\n")
                elif broken == "forged projection":
                    rows = [json.loads(line) for line in archive.read_bytes().splitlines()]
                    row = next(r for r in rows if r["value_origin"] == "decoded_source_cells"
                               and r["publication_dates"]["award_published_date"])
                    row["publication_dates"]["award_published_date"] = "2030-01-01"
                    archive.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
                elif broken in ("invalid header count", "header coverage changed"):
                    path = archive.with_name("provenance.json")
                    manifest = staging.json_file(path)
                    edition = next(e for e in manifest["files"] if e["source_sha256"] == sha256(self.first))
                    if broken == "invalid header count":
                        edition["raw_field_count"] = True
                    else:
                        del edition["raw_field_count"]
                    path.write_text(json.dumps(manifest), encoding="utf-8")
            for args in (("--output", out), ("--release-root", dest, "--activate")):
                with self.subTest(broken=broken, args=args), patch.object(publisher, "copy_release_data", side_effect=changed_copy):
                    self.fit.reset_mock()
                    with self.assertRaises(ValueError):
                        self.run_cli(FLAG, "--data", self.stage, *args)
                    self.fit.assert_not_called()
                    self.assertEqual({p.name: p.read_bytes() for p in out.iterdir()}, {money.period.HTML: b"untouched"})
                    self.assertEqual((dest / "active.json").read_bytes(), pointer)
                    self.assertEqual(list((dest / "editions").iterdir()), [old])
                    bundle.verify_release(old, old_id)

    def test_explicit_stage_destination_and_no_external_report(self):
        out, dest = self.tmp / "out", self.tmp / "releases"
        for args in (("--data", self.stage), ("--output", out), ("--release-root", dest),
                     ("--data", self.stage, "--output", out, "--release-root", dest),
                     ("--data", self.stage, "--output", out, "external.json"),
                     ("--data", self.stage, "--release-root", dest, "--activate-existing", "f"*64),
                     ("--data", self.stage, "--output", out, "--activate")):
            with self.subTest(args=args), patch.object(publisher, "activate_release") as activate:
                with self.assertRaises(SystemExit) as err:
                    self.run_cli(FLAG, *args)
                self.assertEqual(err.exception.code, 2)
                activate.assert_not_called()
        self.fit.assert_not_called()
        self.assertFalse(out.exists())
        self.assertFalse(dest.exists())
