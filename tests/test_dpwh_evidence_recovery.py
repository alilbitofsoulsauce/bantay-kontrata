"""Fresh-root synthetic drill: restore saved reviews and replay separate DPWH evidence.

The writable review session uses an ordinary sealed viewing edition, never
the direct private chronology HTML. The documented full SQLite backup and
the source locator/original/source seal are independent recovery objects.
"""
from contextlib import closing
import gzip
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from app import REVIEW_SCHEMA, create_app
from dpwh_release_chronology_fixture import START, csv_bytes, project, seal, sha
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology
from release_bundle import activate_release, active_release, verify_release
import test_v2_releases as viewing_fixtures


ROOT = Path(__file__).resolve().parents[1]
AVAILABILITY = ROOT / "tools" / "check_dpwh_original_availability.py"
REPLAY = ROOT / "tools" / "verify_dpwh_chronology_source_row.py"
CASE = "dpwh:007"
FIELDS = ["dpwh_contract_id", "title", "status", "start_date", "actual_end_date"]
NOTES = "SYNTHETIC_PRIVATE_REVIEW_NOTE"
OUTSIDE = "OFF_SCOPE_SYNTHETIC_RECOVERY_ROW"
SIBLING = "OTHER_SYNTHETIC_RECOVERY_LEAD"
SELECTED = 'Fictional Tagum work &amp; "literal",\r\n second line \u5de5\u7a0b'


class DPWHEvidenceRecoveryTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix="synthetic-dpwh-fresh-recovery-")
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.viewing = viewing_fixtures.VersionedReleaseTests()
        self.viewing.setUp()
        self.addCleanup(self.viewing.doCleanups)
        self.fresh = self.scratch / "new recovery"
        self.fresh.mkdir()

    def tree(self):
        # The running fixture and entirely new paths contain only generated
        # test data. Use content and mtime, not access time changed by reading.
        return {
            (str(root), p.relative_to(root)): (
                p.lstat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for root in (self.scratch, self.viewing.root)
            for p in root.rglob("*")
        }

    def local_client(self, *, release_root, database):
        return create_app(
            db_path=database, release_root=release_root,
            review_mode="local", review_token="", trusted_hosts=["localhost"],
            trusted_proxy=False, xai_engine=viewing_fixtures.FakeEngine(),
        ).test_client()

    def get(self, client, path, **query):
        response = client.get(path, query_string=query)
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def copy_new_file(self, source, destination):
        self.assertFalse(destination.exists())
        with source.open("rb") as inp, destination.open("xb") as out:
            shutil.copyfileobj(inp, out)
        self.assertEqual(destination.read_bytes(), source.read_bytes())

    def copy_edition(self, edition, destination_root, rid):
        target = destination_root / "editions" / rid
        self.assertFalse(target.exists())
        shutil.copytree(edition, target)
        self.assertEqual(verify_release(target, rid), verify_release(edition, rid))
        self.assertEqual({
            p.relative_to(target): p.read_bytes() for p in target.rglob("*") if p.is_file()
        }, {
            p.relative_to(edition): p.read_bytes() for p in edition.rglob("*") if p.is_file()
        })
        return target

    def run_tool(self, tool, args, *, view_root, db):
        before = self.tree()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("BANTAY_")}
        # Even explicitly supplying these unrelated application settings
        # cannot redirect the selected source or initialize the review store.
        env.update(BANTAY_RELEASE_ROOT=str(view_root), BANTAY_DB_PATH=str(db))
        run = subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(tool), *map(str, args)],
            cwd=self.fresh, env=env, capture_output=True, timeout=45,
        )
        self.assertEqual(self.tree(), before)
        for hidden in (NOTES, OUTSIDE, SIBLING, str(self.scratch), str(self.viewing.root)):
            self.assertNotIn(hidden.encode("utf-8"), run.stdout + run.stderr)
        self.assertNotIn(b"Traceback", run.stdout + run.stderr)
        return run

    def availability(self, source_root, rid, candidates, *, view_root, db):
        args = ["--release-root", source_root, "--release-id", rid]
        for candidate in candidates:
            args.extend(["--candidate", candidate])
        return self.run_tool(AVAILABILITY, args, view_root=view_root, db=db)

    def replay(self, source_root, original, locator, *, view_root, db):
        return self.run_tool(REPLAY, ["--release-root", source_root, "--original", original,
                                     "--locator", locator], view_root=view_root, db=db)

    def expect_availability(self, run, expected_sha, rid, statuses):
        self.assertEqual(run.returncode, 0 if "byte_match" in statuses else 1)
        self.assertEqual(run.stderr, b"")
        report = json.loads(run.stdout)
        self.assertEqual(report["release"]["release_id"], rid)
        self.assertEqual(report["expected_source_sha256"], expected_sha)
        self.assertEqual(report["candidates"], [
            {"ordinal": i, "status": status} for i, status in enumerate(statuses, 1)])
        self.assertEqual(report["coverage"], {
            "candidates": len(statuses), "byte_match": statuses.count("byte_match"),
            "byte_mismatch": statuses.count("byte_mismatch"), "unavailable": statuses.count("unavailable"),
        })
        self.assertNotIn(b"Fictional Tagum work", run.stdout)
        return report

    def expect_refusal(self, run, status):
        self.assertEqual((run.returncode, run.stderr), (1, b""))
        self.assertEqual(json.loads(run.stdout), {"schema_version": 1, "status": status})
        self.assertNotIn(b"Fictional Tagum work", run.stdout)

    def test_new_review_store_and_exact_view_survive_independent_source_recovery_failures(self):
        # The source report uses header-inclusive original logical records,
        # not the shuffled projection or a physical line after a quote.
        selected = project("007", title=SELECTED)
        sibling = project("7", title=SIBLING)
        outsider = project("NATIONAL-ONLY", title=OUTSIDE + "\r\nsecond physical line")
        clean = project("CLEAN", end=START)
        source = self.scratch / "original private archive"
        source.mkdir()
        raw_text = csv_bytes([outsider, selected, sibling, clean])
        original = source / "national original.csv.gz"
        original.write_bytes(gzip.compress(raw_text, mtime=1))
        source_sha = sha(original.read_bytes())
        source_edition, source_id = seal(
            source, "curated", [clean, sibling, selected], source_sha, input_rows=4)
        source_root = source_edition.parents[1]
        manifest = verify_release(source_edition, source_id)
        report = audit_dpwh_release_completion_chronology(
            original, release_root=source_root, release_id=source_id)
        self.assertEqual([(x["dpwh_contract_id"], x["source_csv_row"]) for x in report["leads"]],
                         [("007", 3), ("7", 4)])
        self.assertEqual(report["release"]["snapshot_id"], manifest["snapshot_id"])
        self.assertFalse((source_root / "active.json").exists())
        locator = {
            "schema": "bantay-dpwh-chronology-source-locator/v1",
            "dpwh_contract_id": "007", "source_csv_row": 3, "source_sha256": source_sha,
            "source_format": "gzip", "source_release_id": source_id,
            "source_snapshot_id": manifest["snapshot_id"],
            "source_provenance_sha256": manifest["files"]["data/provenance.json"],
            "source_projection_sha256": manifest["files"]["data/tagum_dpwh.csv"],
            "fields": FIELDS,
        }
        original_locator = source / "saved metadata-only locator.json"
        original_locator.write_bytes((json.dumps(locator, ensure_ascii=True, indent=2) + "\n").encode("utf-8"))
        saved_locator_bytes = original_locator.read_bytes()
        self.assertNotIn(b"Fictional Tagum work", saved_locator_bytes)

        # The existing ordinary sealed viewing fixture is application-loadable
        # and keeps server notes. The separate DPWH source edition is not the
        # viewing snapshot and is never activated for the SQLite session.
        view_id, view_snapshot, view_edition = self.viewing.edition(
            "review-view", 10, projects=[selected, sibling, clean])
        self.assertNotEqual(view_id, source_id)
        self.assertNotEqual(view_snapshot, locator["source_snapshot_id"])
        activate_release(self.viewing.releases, view_id)
        client = self.local_client(release_root=self.viewing.releases, database=self.viewing.db)
        health = self.get(client, "/api/health")
        self.assertEqual((health["snapshot_id"], health["review_mode"], health["db_ready"]),
                         (view_snapshot, "local", True))
        self.assertEqual((health["release"]["release_id"], health["release"]["verification"]),
                         (view_id, "verified"))
        for revision, note in enumerate((NOTES + ": first draft", NOTES + ": updated, obtain signed record")):
            request = self.viewing.review(view_snapshot, CASE)
            request["revision"] = revision
            request["entries"][0]["notes"] = note
            saved = client.put("/api/reviews", json=request)
            self.assertEqual(saved.status_code, 200, saved.get_json())
            self.assertEqual(saved.get_json()["revision"], revision + 1)

        state = self.get(client, "/api/reviews", snapshot_id=view_snapshot)
        history = self.get(client, "/api/reviews/history", snapshot_id=view_snapshot)
        case_history = self.get(client, "/api/reviews/history", snapshot_id=view_snapshot, case_key=CASE)
        self.assertEqual(state["schema"], REVIEW_SCHEMA)
        self.assertEqual(state["entries"][0]["key"], CASE)
        self.assertEqual(state["entries"][0]["notes"], NOTES + ": updated, obtain signed record")
        self.assertEqual(state["revision"], 2)
        self.assertEqual([x["revision"] for x in history["history"]], [2, 1])
        self.assertEqual([x["entries"][0]["notes"] for x in history["history"]],
                         [NOTES + ": updated, obtain signed record", NOTES + ": first draft"])
        self.assertEqual(case_history, history)
        # No further writes through this client. Connections are closed by the request.
        del client

        previous_avail = self.availability(source_root, source_id, [original],
                                          view_root=self.viewing.releases, db=self.viewing.db)
        self.expect_availability(previous_avail, source_sha, source_id, ["byte_match"])
        previous_replay = self.replay(source_root, original, original_locator,
                                      view_root=self.viewing.releases, db=self.viewing.db)
        self.assertEqual((previous_replay.returncode, previous_replay.stderr), (0, b""))
        self.assertEqual(json.loads(previous_replay.stdout), {
            "schema_version": 1, "status": "matched", "locator": locator,
            "cells": {field: selected[field] for field in FIELDS},
        })

        # Rehearse the runbook's full SQLite backup (not portable JSON). Stop
        # editing, open the source read-only, use sqlite backup into a vendor-
        # independent new file, and validate the completed copy.
        db_original = self.viewing.db.read_bytes()
        backup_dir = self.scratch / "backup retained unchanged"
        backup_dir.mkdir()
        backup = backup_dir / "reviews.sqlite3"
        with backup.open("xb"):
            pass
        with closing(sqlite3.connect(self.viewing.db.resolve(strict=True).as_uri() + "?mode=ro", uri=True)) as db:
            with closing(sqlite3.connect(backup)) as destination:
                db.backup(destination)
                self.assertEqual(destination.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
        self.assertEqual(self.viewing.db.read_bytes(), db_original)
        backup_bytes = backup.read_bytes()

        # Restore to entirely different directories; the viewer and source
        # have independently explicit roots and the working DB is in neither.
        working_db = self.fresh / "fresh working reviews.sqlite3"
        self.copy_new_file(backup, working_db)
        fresh_view = self.fresh / "viewing releases"
        recovered_view = self.copy_edition(view_edition, fresh_view, view_id)
        self.assertFalse((fresh_view / "active.json").exists())
        activate_release(fresh_view, view_id)  # ordinary viewing release only
        self.assertEqual(active_release(fresh_view)[:2], (recovered_view, view_id))
        restored = self.local_client(release_root=fresh_view, database=working_db)
        fresh_source = self.fresh / "separate evidence releases"
        (fresh_source / "editions").mkdir(parents=True)
        exact = self.fresh / "recovered container renamed"
        self.copy_new_file(original, exact)
        recovered_locator = self.fresh / "recovered citation.json"
        self.copy_new_file(original_locator, recovered_locator)

        def assert_restored():
            h = self.get(restored, "/api/health")
            self.assertEqual((h["snapshot_id"], h["review_mode"], h["db_ready"]), (view_snapshot, "local", True))
            self.assertEqual((h["release"]["release_id"], h["release"]["verification"]), (view_id, "verified"))
            self.assertEqual(self.get(restored, "/api/reviews", snapshot_id=view_snapshot), state)
            self.assertEqual(self.get(restored, "/api/reviews/history", snapshot_id=view_snapshot), history)
            self.assertEqual(self.get(restored, "/api/reviews/history", snapshot_id=view_snapshot, case_key=CASE),
                             case_history)
            # A source snapshot is not a review snapshot, even for the same
            # literal contract. Replaying evidence must not create one.
            other = restored.get("/api/reviews", query_string={"snapshot_id": locator["source_snapshot_id"]})
            self.assertEqual(other.status_code, 409)
            self.assertNotIn(NOTES, other.get_data(as_text=True))
            with closing(sqlite3.connect(working_db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                self.assertEqual(db.execute("SELECT snapshot_id, revision FROM review_snapshots").fetchall(),
                                 [(view_snapshot, 2)])
            self.assertEqual(self.viewing.db.read_bytes(), db_original)
            self.assertEqual(backup.read_bytes(), backup_bytes)
            self.assertEqual(sha(original.read_bytes()), source_sha)
            self.assertEqual(original_locator.read_bytes(), saved_locator_bytes)
            self.assertEqual(verify_release(source_edition, source_id), manifest)
            self.assertEqual(recovered_locator.read_bytes(), saved_locator_bytes)
            self.assertFalse((fresh_source / "active.json").exists())
            self.assertFalse((fresh_view / "editions" / source_id).exists())
            self.assertEqual(active_release(fresh_view)[:2], (recovered_view, view_id))

        args = {"view_root": fresh_view, "db": working_db}
        assert_restored()
        # Loss A: exact container and locator, but no selected source seal.
        run = self.availability(fresh_source, source_id, [exact], **args)
        self.assertEqual((run.returncode, run.stdout, json.loads(run.stderr)),
                         (1, b"", {"status": "error", "error": "invalid_or_unverified_release"}))
        self.expect_refusal(self.replay(fresh_source, exact, recovered_locator, **args), "unavailable")
        assert_restored()

        # Loss B: recover the exact selected seal; absent original and
        # independently re-gzipped text still do not permit any source cells.
        self.copy_edition(source_edition, fresh_source, source_id)
        missing = self.fresh / "missing original.gz"
        recompressed = self.fresh / "repacked but not exact.gz"
        recompressed.write_bytes(gzip.compress(raw_text, mtime=2))
        self.assertEqual(gzip.decompress(exact.read_bytes()), gzip.decompress(recompressed.read_bytes()))
        self.assertNotEqual(sha(recompressed.read_bytes()), source_sha)
        self.expect_availability(self.availability(fresh_source, source_id, [missing, recompressed], **args),
                                 source_sha, source_id, ["unavailable", "byte_mismatch"])
        for supplied in (missing, recompressed):
            self.expect_refusal(self.replay(fresh_source, supplied, recovered_locator, **args), "unavailable")
            assert_restored()

        # Loss C: source is available, but a well-formed locator changed the
        # selected logical row to the different same-number contract's row.
        wrong_locator = self.fresh / "wrong record locator.json"
        wrong_locator.write_bytes(json.dumps({**locator, "source_csv_row": 4}).encode("utf-8"))
        now_avail = self.availability(fresh_source, source_id, [exact], **args)
        self.expect_availability(now_avail, source_sha, source_id, ["byte_match"])
        self.assertEqual(now_avail.stdout, previous_avail.stdout)
        self.expect_refusal(self.replay(fresh_source, exact, wrong_locator, **args), "mismatch")
        assert_restored()

        # Exact successful replay is a separate source-cell result; it does
        # not update or adjudicate the restored note or its immutable history.
        final = self.replay(fresh_source, exact, recovered_locator, **args)
        self.assertEqual((final.returncode, final.stderr, final.stdout),
                         (0, b"", previous_replay.stdout))
        self.assertEqual(json.loads(final.stdout), {
            "schema_version": 1, "status": "matched", "locator": locator,
            "cells": {field: selected[field] for field in FIELDS},
        })
        assert_restored()


if __name__ == "__main__":
    unittest.main()
