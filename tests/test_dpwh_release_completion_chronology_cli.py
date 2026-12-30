"""Real process boundary for an explicitly selected synthetic DPWH release."""
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from dpwh_release_chronology_fixture import START, csv_bytes, project, seal, sha
from release_bundle import json_bytes


CLI = Path(__file__).resolve().parents[1] / "tools" / "audit_dpwh_completion_chronology.py"
PRIVATE = "UNRELATED_FICTIONAL_OFF_SCOPE_TEXT"
OLD_RAW = (b"dpwh_contract_id,title,status,start_date,actual_end_date\r\n"
           b"SYN-A,Fictional works,Completed,2026-06-10,2026-06-09\r\n")
# Frozen before adding release arguments; only platform newline translation differs.
OLD_REPORT_SHA = "ad70e2684a398c268a483f976b8b511ca847a33c923e83aa2fab121f81b1ff63"


class DpwhReleaseCompletionChronologyCliTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix="synthetic-dpwh-release-cli-")
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.member = project("SYN-LEAD", title='Tagum City "fictional", culvert')
        self.equal = project("SYN-EQUAL", end=START)
        self.outside = project("SYN-OFF-SCOPE", title=PRIVATE + "\r\nsecond line")
        self.outside["source_url"] = PRIVATE
        self.original = self.scratch / "original synthetic source.csv"
        self.raw = csv_bytes([self.outside, self.member, self.equal])
        self.original.write_bytes(self.raw)
        self.release, self.release_id = self.make_release("selected", [self.member, self.equal])
        self.release_root = self.release.parents[1]

    def make_release(self, name, rows, **overrides):
        return seal(self.scratch, name, rows, overrides.pop("original_sha", sha(self.raw)),
                    input_rows=3, **overrides)

    def tree(self):
        return {p.relative_to(self.scratch): (p.lstat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in self.scratch.rglob("*")}

    def invoke(self, *args):
        before = self.tree()
        env = {k: v for k, v in os.environ.items() if not k.startswith("BANTAY_")}
        env.update(BANTAY_RELEASE_ROOT=str(self.scratch / "wrong-env-release"),
                   BANTAY_DB_PATH=str(self.scratch / "unused-review.sqlite3"))
        run = subprocess.run([sys.executable, "-I", "-B", "-S", str(CLI), *map(str, args)],
                             cwd=self.scratch, env=env, capture_output=True, timeout=45)
        self.assertEqual(before, self.tree())
        self.assertNotIn(os.fsencode(self.scratch), run.stdout + run.stderr)
        self.assertNotIn(b"Traceback", run.stdout + run.stderr)
        return run

    def args(self, *, original=None, release_id=None, root=None):
        return ["--original", self.original if original is None else original,
                "--release-root", self.release_root if root is None else root,
                "--release-id", self.release_id if release_id is None else release_id]

    def invalid(self, *args, usage=False):
        run = self.invoke(*args)
        self.assertEqual((run.returncode, run.stdout), (2 if usage else 1, b""))
        self.assertEqual(json.loads(run.stderr), {
            "status": "error", "error": "invalid_arguments" if usage else "invalid_or_unverified_original",
        })
        self.assertNotIn(PRIVATE.encode(), run.stderr)

    def test_supplied_mode_retains_frozen_output_and_ignores_release_context(self):
        path = self.scratch / "frozen-old.csv"
        path.write_bytes(OLD_RAW)
        # Existing environment and pointer cannot upgrade plain file mode.
        (self.release_root / "active.json").write_bytes(json_bytes({"release_id": self.release_id}))
        run = self.invoke("--original", path)
        pinned = self.invoke("--original", path, "--expected-sha256", sha(OLD_RAW))
        self.assertEqual((run.returncode, run.stderr, pinned.returncode, pinned.stderr), (0, b"", 0, b""))
        self.assertEqual(run.stdout, pinned.stdout)
        self.assertEqual(sha256(run.stdout.replace(b"\r\n", b"\n")).hexdigest(), OLD_REPORT_SHA)
        self.assertEqual(json.loads(run.stdout)["scope"], "supplied_file")

    def test_explicit_release_pair_binds_projection_not_active_pointer_and_preserves_original_row(self):
        _, other_id = self.make_release("other", [self.equal])
        self.assertNotEqual(other_id, self.release_id)
        (self.release_root / "active.json").write_bytes(json_bytes({"release_id": other_id}))
        # The original contains three rows; the first contains a quoted line break.
        # This case is the third full-source logical record, not a projection row.
        run = self.invoke(*self.args())
        pin_run = self.invoke(*self.args(), "--expected-sha256", sha(self.raw))
        self.assertEqual((run.returncode, run.stderr, pin_run.returncode, pin_run.stderr), (0, b"", 0, b""))
        self.assertEqual(run.stdout, pin_run.stdout)
        self.assertNotIn(PRIVATE.encode(), run.stdout)
        self.assertNotIn(b"SYN-OFF-SCOPE", run.stdout)
        data = json.loads(run.stdout)
        self.assertEqual((data["schema"], data["scope"], data["source"]["sha256"]),
                         ("dpwh-release-completion-chronology/v1", "verified_release_projection", sha(self.raw)))
        manifest = json.loads((self.release / "manifest.json").read_bytes())
        self.assertEqual(data["release"], {
            "release_id": self.release_id, "snapshot_id": manifest["snapshot_id"],
            "provenance_sha256": manifest["files"]["data/provenance.json"],
            "projection_sha256": manifest["files"]["data/tagum_dpwh.csv"],
        })
        coverage = data["coverage"]
        self.assertEqual([coverage[k] for k in ("projection_rows", "source_rows", "out_of_scope_ids",
                                               "assessed_ids", "no_reversal_ids", "lead_ids")],
                         [2, 3, 1, 2, 1, 1])
        lead, = data["leads"]
        self.assertEqual((lead["dpwh_contract_id"], lead["source_csv_row"], lead["source_sha256"]),
                         ("SYN-LEAD", 3, sha(self.raw)))
        self.assertEqual(lead["raw_cells"], {f: self.member[f] for f in
                                            ("dpwh_contract_id", "title", "status", "start_date", "actual_end_date")})
        other_run = self.invoke(*self.args(release_id=other_id))
        self.assertEqual((other_run.returncode, other_run.stderr), (0, b""))
        other_data = json.loads(other_run.stdout)
        self.assertEqual(other_data["release"]["release_id"], other_id)
        self.assertEqual(other_data["leads"], [])
        self.assertEqual(other_data["coverage"]["assessed_ids"], 1)

    def test_release_arguments_must_be_an_explicit_nonduplicated_pair(self):
        for args in (("--original", self.original, "--release-root", self.release_root),
                     ("--original", self.original, "--release-id", self.release_id),
                     ("--release-root", self.release_root, "--release-id", self.release_id),
                     (*self.args(), "--release-root", self.release_root),
                     (*self.args(), "--release-id", self.release_id),
                     (*self.args(), "--expected-sha256", "a" * 64, "--expected-sha256", "a" * 64),
                     ("--original", self.original, "--release-ro", self.release_root, "--release-id", self.release_id),
                     (*self.args(), "--use-active-release", PRIVATE)):
            with self.subTest(args=args):
                self.invalid(*args, usage=True)
        for root in ("", "https://example.invalid/" + PRIVATE, "file:///release",
                     "//example.invalid/share/private", r"\\example.invalid\share\private",
                     self.release, self.scratch / PRIVATE):
            with self.subTest(root=root):
                self.invalid(*self.args(root=root))
        for release_id in ("", "0" * 64, self.release_id.upper(), "../" + PRIVATE):
            with self.subTest(release_id=release_id):
                self.invalid(*self.args(release_id=release_id))

    def test_digest_must_pin_exact_container_and_agree_with_explicit_pin(self):
        compressed = self.scratch / "original.csv.gz"
        compressed.write_bytes(gzip.compress(self.raw, mtime=2024))
        zipped_sha = sha(compressed.read_bytes())
        _, zipped_id = self.make_release("compressed", [self.member, self.equal], original_sha=zipped_sha)
        run = self.invoke(*self.args(original=compressed, release_id=zipped_id), "--expected-sha256", zipped_sha)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        data = json.loads(run.stdout)
        self.assertEqual((data["source"]["sha256"], data["source"]["format"]), (zipped_sha, "gzip"))
        self.invalid(*self.args(original=compressed))
        self.invalid(*self.args(release_id=zipped_id))
        self.invalid(*self.args(), "--expected-sha256", zipped_sha)
        self.invalid(*self.args(original=compressed, release_id=zipped_id), "--expected-sha256", sha(self.raw))
        compressed.write_bytes(gzip.compress(self.raw, mtime=2025))
        self.invalid(*self.args(original=compressed, release_id=zipped_id))

    def test_selected_id_with_mismatched_tuple_or_absent_raw_is_not_assessed(self):
        changed = {**self.member, "title": PRIVATE}
        missing = project("SYN-NOT-IN-ORIGINAL", title=PRIVATE)
        _, selected = self.make_release("unbound", [changed, missing, self.equal])
        run = self.invoke(*self.args(release_id=selected))
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        self.assertNotIn(PRIVATE.encode(), run.stdout)
        doc = json.loads(run.stdout)
        self.assertEqual(doc["scope"], "verified_release_projection")
        self.assertEqual(doc["leads"], [])
        coverage = doc["coverage"]
        self.assertEqual([coverage[k] for k in ("projection_rows", "unbound_projection_ids",
                                               "projection_tuple_mismatch_ids", "requested_ids_not_present",
                                               "assessed_ids", "no_reversal_ids", "lead_ids")],
                         [3, 2, 1, 1, 1, 1, 0])

    def test_seal_damage_or_missing_proof_never_falls_back_to_file(self):
        # A valid ordinary seal still lacks the evidence required by this audit.
        for name, opts in (("no-provenance", {"omit_provenance": True}),
                           ("no-projection", {"omit_projection": True}),
                           ("invalid-pin", {"original_sha": PRIVATE}),
                           ("wrong-pin", {"original_sha": "0" * 64})):
            with self.subTest(name=name):
                _, release_id = self.make_release(name, [self.member, self.equal], **opts)
                self.invalid(*self.args(release_id=release_id))
        provenance = self.release / "data" / "provenance.json"
        provenance.write_bytes(provenance.read_bytes() + b" ")
        self.invalid(*self.args())
        # The exact same original is still processable in explicit file mode.
        run = self.invoke("--original", self.original)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        self.assertEqual(json.loads(run.stdout)["scope"], "supplied_file")


if __name__ == "__main__":
    unittest.main()
