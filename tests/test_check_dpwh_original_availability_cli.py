"""Process-level checks for explicit, read-only DPWH original availability."""
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from dpwh_release_chronology_fixture import csv_bytes, project, seal, sha


CLI = Path(__file__).resolve().parents[1] / "tools" / "check_dpwh_original_availability.py"
PRIVATE = "FICTITIOUS_PRIVATE_CANDIDATE_PATH_OR_CELL"
ARGUMENTS = {"status": "error", "error": "invalid_arguments"}
UNVERIFIED = {"status": "error", "error": "invalid_or_unverified_release"}
LIMITATIONS = [
    "A byte_match means the supplied candidate\u2019s raw container SHA-256 matches the DPWH digest recorded in the selected verified release. Candidates were not decoded; this is not source authentication.",
    "A byte_mismatch is only a byte comparison. A resaved or recompressed copy may differ even when its decoded content is the same.",
    "Unavailable entries could not be checked. Only explicitly supplied candidate positions are counted, not distinct originals; this does not establish whether other copies exist.",
    "This check does not reproduce the curated projection or establish a source-row lead, geographic membership, actual work, payment, delay, compliance or wrongdoing."
]


class CheckDpwhOriginalAvailabilityCliTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="synthetic-dpwh-availability-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.rows = [project("SYN-001", title=PRIVATE + '\r\n"quoted"')]
        self.raw = csv_bytes(self.rows)
        self.original = self.make_file(PRIVATE + " source.gz", gzip.compress(self.raw, mtime=1))
        self.resaved = self.make_file("same decoded rows.csv", self.raw)
        self.recompressed = self.make_file("same contents new container.gz", gzip.compress(self.raw, mtime=2))
        self.absent = self.root / "not present.csv"
        self.empty = self.make_file("empty", b"")
        self.edition, self.rid = self.install("selected", self.original)
        self.release_root = self.edition.parents[1]

    def make_file(self, name, contents):
        path = self.root / name
        path.write_bytes(contents)
        return path

    def install(self, name, original=None, **kwargs):
        original = self.original if original is None else original
        return seal(self.root, name, self.rows, sha(original.read_bytes()), **kwargs)

    def args(self, candidates, *, rid=None, release_root=None):
        args = ["--release-root", self.release_root if release_root is None else release_root,
                "--release-id", self.rid if rid is None else rid]
        for path in candidates:
            args += ["--candidate", path]
        return args

    def tree(self):
        # Test-only fixture files are small except the explicitly oversized
        # candidate; compare its metadata without reading 256 MiB into memory.
        tree = {}
        for p in self.root.rglob("*"):
            info = p.lstat()
            tree[p.relative_to(self.root)] = (
                info.st_mtime_ns, info.st_size,
                p.read_bytes() if p.is_file() and info.st_size <= 2 * 1024 * 1024 else None,
            )
        return tree

    def invoke(self, *args):
        before = self.tree()
        env = {k:v for k,v in os.environ.items() if not k.startswith("BANTAY_")}
        env.update(BANTAY_RELEASE_ROOT=str(self.root / "unused-release"),
                   BANTAY_DB_PATH=str(self.root / "unused-review.sqlite3"))
        run = subprocess.run([sys.executable, "-I", "-B", "-S", str(CLI), *map(str,args)],
                             cwd=self.root, env=env, capture_output=True, timeout=60)
        self.assertEqual(before, self.tree())
        for marker in (PRIVATE.encode(), os.fsencode(self.root), b"Traceback",
                       b"same decoded rows", b"same contents new container", b"unused-review",
                       sha(self.resaved.read_bytes()).encode(), sha(self.recompressed.read_bytes()).encode()):
            # The synthetic plain/recompressed digests are not the selected
            # pin (unless deliberately explicitly selected in a separate test).
            self.assertNotIn(marker, run.stdout + run.stderr)
        return run

    def expected(self, edition, rid, original, statuses):
        manifest = json.loads((edition / "manifest.json").read_bytes())
        outcomes = ("byte_match", "byte_mismatch", "unavailable")
        return {
            "schema": "dpwh-original-availability/v1",
            "release": {"release_id": rid, "snapshot_id": manifest["snapshot_id"],
                        "provenance_sha256": manifest["files"]["data/provenance.json"]},
            "expected_source_sha256": sha(original.read_bytes()),
            "coverage": {"candidates": len(statuses), **{s:statuses.count(s) for s in outcomes}},
            "candidates": [{"ordinal": i, "status": s} for i,s in enumerate(statuses, 1)],
            "limitations": LIMITATIONS,
        }

    def report(self, candidates, statuses, *, edition=None, rid=None, original=None):
        original = self.original if original is None else original
        edition = self.edition if edition is None else edition
        rid = self.rid if rid is None else rid
        run = self.invoke(*self.args(candidates, rid=rid))
        self.assertEqual((run.returncode, run.stderr), (0 if "byte_match" in statuses else 1, b""))
        self.assertEqual(json.loads(run.stdout), self.expected(edition, rid, original, statuses))
        return run.stdout

    def invalid(self, *args, usage=False):
        run = self.invoke(*args)
        self.assertEqual((run.returncode, run.stdout, json.loads(run.stderr)),
                         (2 if usage else 1, b"", ARGUMENTS if usage else UNVERIFIED))

    def test_exact_gzip_bytes_ordinal_results_and_no_implicit_discovery(self):
        # The other release has a different pin and the active pointer names it.
        alternate = self.make_file("alternate", b"different fictional bytes")
        _, alternate_id = self.install("alternate edition", alternate)
        (self.release_root / "active.json").write_text(
            json.dumps({"release_id": alternate_id}), encoding="utf-8")
        statuses = ["byte_mismatch","unavailable","byte_match","byte_mismatch","unavailable","byte_match"]
        paths = [self.resaved, self.absent, self.original, self.recompressed, self.empty, self.original]
        output = self.report(paths,statuses)
        relative = self.invoke(*self.args([p.name for p in paths], release_root=self.release_root.name))
        self.assertEqual((relative.returncode, relative.stderr, relative.stdout), (0,b"",output))
        self.assertEqual(gzip.decompress(self.original.read_bytes()), self.resaved.read_bytes())
        self.assertEqual(gzip.decompress(self.recompressed.read_bytes()), self.resaved.read_bytes())
        # The correct file is on disk but not explicitly supplied, so cannot be reported.
        self.report([self.resaved, self.absent, self.recompressed],
                    ["byte_mismatch","unavailable","byte_mismatch"])

    def test_nonempty_non_csv_bytes_are_availability_only_and_unsupported_objects_unavailable(self):
        malformed = self.make_file("malformed gzip container", b"\x1f\x8bnot a gzip member\x00")
        # The exact sealed projection is pinned but not interpreted as CSV.
        edition, rid = self.install("nonempty malformed edition", malformed,
                                    projection_bytes=b"not a valid DPWH projection\r\n")
        oversize = self.root / "too-large"
        with oversize.open("wb") as stream:
            stream.truncate(256 * 1024 * 1024 + 1)
        self.report([malformed,self.original,self.root,self.empty,oversize,self.absent],
                    ["byte_match","byte_mismatch","unavailable","unavailable","unavailable","unavailable"],
                    edition=edition, rid=rid, original=malformed)
        self.report([self.absent,self.root,self.empty,oversize], ["unavailable"]*4)

    def test_candidate_count_bounds_and_explicit_duplicates(self):
        self.report([self.original]*16, ["byte_match"]*16)
        self.invalid(*self.args([]),usage=True)
        self.invalid(*self.args([self.original]*17),usage=True)

    def test_invalid_argument_forms_and_unsafe_lexical_paths_are_sanitized(self):
        args = self.args([self.original])
        for bad in (
            (), tuple(args[2:]), tuple(args[:2]+args[4:]),
            (*args,"--release-id",self.rid), (*args,"--release-root",self.release_root),
            ("--release-ro",*args[1:]), (*args[:-2],"--cand",self.original),
            (*args,"--active",PRIVATE), (*args,PRIVATE),
        ):
            with self.subTest(arguments=bad):
                self.invalid(*bad,usage=True)
        for invalid_id in ("", self.rid.upper(), self.rid+"\n", "f"*63, PRIVATE):
            with self.subTest(release_id=invalid_id):
                self.invalid(*self.args([self.original],rid=invalid_id),usage=True)
        for path in ("", "-", "https://example.invalid/" + PRIVATE, "file:///private",
                     "//example.invalid/share/private", r"\\example.invalid\share\private",
                     self.original.name+":hidden", "../"+PRIVATE, "\u0007"):
            with self.subTest(path=path):
                self.invalid(*self.args([self.original, path]),usage=True)
        self.invalid(*self.args([self.original],release_root="https://example.invalid/"+PRIVATE),usage=True)

    def test_release_integrity_and_explicit_pinned_digest_required(self):
        for rid, root in (("0"*64,self.release_root),(self.rid,self.root/"absent-root"),
                          (self.rid,self.edition)):
            self.invalid(*self.args([self.original],rid=rid,release_root=root))
        for name, kwargs in (
            ("no provenance", {"omit_provenance":True}),
            ("no projection", {"omit_projection":True}),
            ("unbound projection descriptor", {"model_override":
                lambda model: model["data"].pop("tagum_dpwh.csv")}),
            ("inconsistent projection descriptor", {"model_override":
                lambda model: model["data"].update({"tagum_dpwh.csv": "0"*64})}),
            ("invalid source digest", {"provenance_override":{"dpwh":{"sha256":PRIVATE}}}),
            ("no source digest", {"provenance_override":{"dpwh":{}}}),
        ):
            with self.subTest(seal=name):
                _, rid = self.install(name, **kwargs)
                self.invalid(*self.args([self.original],rid=rid))
        prov = self.edition / "data" / "provenance.json"
        prov.write_bytes(prov.read_bytes()+b" ")
        self.invalid(*self.args([self.original]))

    def test_cli_refuses_extra_result_fields_or_inconsistent_counts(self):
        result = self.expected(self.edition,self.rid,self.original,["byte_match"])
        script = """
import json,runpy,sys,types
result=json.loads(sys.stdin.read())
fake=types.ModuleType("dpwh_original_availability")
fake.check_dpwh_original_availability=lambda **kw:result
sys.modules[fake.__name__]=fake
sys.argv=sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
        for reply in (
            dict(result, candidates=[{"ordinal":1,"status":"byte_match","path":PRIVATE}]),
            dict(result, coverage=dict(result["coverage"], byte_match=0)),
            dict(result, release=dict(result["release"], path=PRIVATE)),
            dict(result, limitations=[PRIVATE]),
            dict(result, candidates=[{"ordinal":True,"status":"byte_match"}]),
        ):
            with self.subTest(reply=reply):
                run = subprocess.run(
                    [sys.executable,"-I","-B","-S","-c",script,str(CLI),
                     *map(str,self.args([self.original]))],cwd=self.root,
                    input=json.dumps(reply).encode("utf-8"),capture_output=True,timeout=30,
                )
                self.assertEqual((run.returncode,run.stdout,json.loads(run.stderr)), (1,b"",UNVERIFIED))
                self.assertNotIn(PRIVATE.encode(),run.stdout+run.stderr)


if __name__ == "__main__":
    unittest.main()
