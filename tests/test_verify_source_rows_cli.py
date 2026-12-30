"""Offline process-level checks for explicitly paired original extract locators."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

import test_refresh_official as staging
import test_source_row_verifier as fixtures


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools" / "verify_source_rows.py"
SINGLE = ROOT / "tools" / "verify_source_row.py"
SECRET = "BATCH_FILE_OR_NOTE_NOT_OUTPUT"


class VerifySourceRowsCommandTests(unittest.TestCase):
    def setUp(self):
        self.fx = staging.RefreshSnapshotTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.root
        self.legacy = self.fx.fixture_base()
        def row(award, bid, **rest):
            return fixtures.record(award, bid, **{"Notice Title": SECRET, **rest})
        self.a = self.fx.source(SECRET + ".csv",
            row("9", "20", **{"Procuring Entity (PE)": fixtures.DECOY, "Notice Title": "first\nnational row"}),
            row("0009", "00020"), row("09", "020"))
        self.b = self.fx.source("b.csv", row("9", "100"))
        self.c = self.fx.source("c.csv", row("0009", "00020"))
        self.stage = self.legacy
        for i, (f, q) in enumerate([(self.a, "2026Q4"), (self.b, "2026Q4"),
                                    (self.c, "2026Q4"), (self.a, "2027Q1")]):
            self.stage, _ = self.fx.stage(self.stage, f, f"stage-{i}", q)
        self.loc = fixtures.locator(self.a)

    def save(self, name, value):
        f = self.root / name
        f.write_text(json.dumps(value), encoding="utf-8")
        return f

    def invoke(self, cli, *args):
        before = fixtures.fingerprints(self.root)
        p = subprocess.run([sys.executable, "-I", "-B", str(cli), *map(str, args)],
                           cwd=self.root, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(fixtures.fingerprints(self.root), before)
        for marker in (SECRET, fixtures.PRIVATE, fixtures.DECOY, str(self.root), "Traceback"):
            self.assertNotIn(marker, p.stdout + p.stderr)
        return p

    def batch(self, pairs, expected_code, stage=None):
        args = ["--stage-dir", self.stage if stage is None else stage]
        for loc, src in pairs:
            args.extend(["--pair", loc, src])
        p = self.invoke(CLI, *args)
        self.assertEqual((p.returncode, p.stderr), (expected_code, ""))
        out = json.loads(p.stdout)
        self.assertEqual(set(out), {"schema_version", "results"})
        self.assertEqual(out["schema_version"], 1)
        self.assertEqual([i["index"] for i in out["results"]], list(range(1, len(pairs) + 1)))
        return out["results"]

    def single(self, loc, src):
        p = self.invoke(SINGLE, "--stage-dir", self.stage, "--locator-file", loc, "--source-file", src)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return json.loads(p.stdout)

    def test_ordered_pairs_reproduce_single_for_rows_aliases_and_distinct_originals(self):
        cases = [(self.loc, self.a), ({**self.loc, "source_record_number":"3"}, self.a),
                 (fixtures.locator(self.b, "100", "1"), self.b), (fixtures.locator(self.c, "20", "1"), self.c),
                 ({**self.loc, "source_release":"2027Q1", "dashboard_snapshot_id":"a" * 64}, self.a)]
        locs = [self.save(f"{i}.json", loc) for i, (loc, _) in enumerate(cases)]
        pairs = list(zip(locs, [source for _, source in cases]))
        rows = self.batch(pairs + pairs[:1], 0)
        for i, (loc, source) in enumerate(cases):
            single = self.single(locs[i], source)
            self.assertEqual(rows[i], {"index":i+1,"locator":loc,"status":"matched","cells":single["cells"]})
        self.assertEqual(rows[-1], {**rows[0], "index":6})
        self.assertEqual(rows[0]["cells"], rows[3]["cells"])  # same raw pair, not the same citation
        self.assertNotEqual(rows[0]["locator"]["source_sha256"], rows[3]["locator"]["source_sha256"])
        self.assertEqual(rows[1]["cells"], {"award_reference":"09","bid_reference":"020"})

    def test_mixed_statuses_remain_paired_and_only_matches_have_cells(self):
        good = self.save("loc.json", self.loc)
        wrong = {**self.loc, "source_record_number":"1"}
        bad_row = self.save("wrong.json", wrong)
        extra = self.save("bad.json", {**self.loc, SECRET:SECRET})
        absent = self.root / "missing.csv"
        # Same exact requested digest, but the supplied original in position 2 is different.
        rows = self.batch([(good,self.a),(good,self.b),(bad_row,self.a),(extra,self.a),
                           (good,absent),(good,self.stage),(good,self.a)], 1)
        self.assertEqual(rows, [
            {"index":1,"locator":self.loc,"status":"matched","cells":{"award_reference":"0009","bid_reference":"00020"}},
            {"index":2,"locator":self.loc,"status":"mismatch"},
            {"index":3,"locator":wrong,"status":"mismatch"},
            {"index":4,"status":"error"},
            {"index":5,"locator":self.loc,"status":"unavailable"},
            {"index":6,"locator":self.loc,"status":"error"},
            {"index":7,"locator":self.loc,"status":"matched","cells":{"award_reference":"0009","bid_reference":"00020"}},
        ])

    def test_locator_limits_strict_json_and_local_paths(self):
        good = self.save("exact.json", self.loc)
        raw = good.read_bytes()
        good.write_bytes(b"\xef\xbb\xbf" + raw + b" " * (16384 - 3 - len(raw)))
        invalid = []
        for i, blob in enumerate((good.read_bytes()+b" ", b'{"n":NaN}', raw[:-1]+b',"schema_version":1}',
                                  b"{bad", json.dumps({**self.loc, "fields":["awardee"]}).encode())):
            f = self.root / f"bad-{i}.json"
            f.write_bytes(blob)
            invalid.append((f,self.a))
        invalid.append((self.stage,self.a))
        invalid.append((self.root / ".." / self.root.name / good.name,self.a))
        rows = self.batch(invalid + [(good,self.a)], 1)
        for i, res in enumerate(rows[:-1]):
            self.assertEqual(res, {"index":i+1,"status":"error"})
        self.assertEqual(rows[-1]["status"], "matched")
        # No filesystem probing for UNC inputs or Windows drive-relative inputs is needed.
        res, = self.batch([(good,self.root / ".." / self.root.name / self.a.name)], 1)
        self.assertEqual(res, {"index":1,"locator":self.loc,"status":"error"})

    def test_changes_and_invalid_stages_never_reuse_a_prior_match(self):
        loc = self.save("loc.json",self.loc)
        self.assertEqual(self.batch([(loc,self.a)],0)[0]["status"], "matched")
        res, = self.batch([(loc,self.a)],1,stage=self.legacy)
        self.assertEqual(res, {"index":1,"status":"unavailable","locator":self.loc})
        old = self.a.read_bytes()
        altered = old.replace(b"00020",b"00021")
        self.assertNotEqual(old, altered)
        self.a.write_bytes(altered)
        res, = self.batch([(loc,self.a)],1)
        self.assertEqual(res, {"index":1,"status":"mismatch","locator":self.loc})
        self.a.write_bytes(old)
        (self.stage/"official"/"source_observations.jsonl").write_text("{"+SECRET, encoding="utf-8")
        results = self.batch([(loc,self.a),(loc,self.a)],1)
        self.assertEqual(results, [{"index":i,"status":"error","locator":self.loc} for i in (1,2)])

    def test_between_pair_changes_do_not_share_verification_state(self):
        # Inject changes between completed checks, not during a guarded read.
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from tools import verify_source_rows as batch

        loc = self.save("loc.json", self.loc)
        archive = self.stage / "official" / "source_observations.jsonl"
        original, staged, locator_bytes = self.a.read_bytes(), archive.read_bytes(), loc.read_bytes()
        real_check = batch._check_pair

        def step(i, *args):
            if i == 2:
                self.a.write_bytes(original.replace(b"00020", b"00021"))
            elif i == 3:
                self.a.write_bytes(original)
                archive.write_bytes(b"{")
            elif i == 4:
                archive.write_bytes(staged)
                loc.write_bytes(b"{")
            elif i == 5:
                loc.write_bytes(locator_bytes)
            return real_check(i, *args)

        out = StringIO()
        with patch.object(batch, "_check_pair", side_effect=step), redirect_stdout(out):
            code = batch.main(["--stage-dir", str(self.stage)] + ["--pair", str(loc), str(self.a)] * 5)
        self.assertEqual(code, 1)
        rows = json.loads(out.getvalue())["results"]
        self.assertEqual([r["status"] for r in rows], ["matched", "mismatch", "error", "error", "matched"])
        for r in rows[1:4]:
            self.assertNotIn("cells", r)
        self.assertNotIn("locator", rows[3])
        self.assertEqual(rows[0], {**rows[4], "index": 1})

    def test_exact_cli_pair_bounds_and_sanitized_usage(self):
        loc = self.save("loc.json",self.loc)
        pair = ["--pair",loc,self.a]
        stage = ["--stage-dir", self.stage]
        for args in ([],stage,stage+pair*17,stage+stage+pair,["--stage",self.stage]+pair,
                     stage+["--pair",loc],stage+["--pai",loc,self.a]):
            p = self.invoke(CLI,*args)
            self.assertEqual((p.returncode,p.stdout),(2,""))
            self.assertEqual(json.loads(p.stderr),{"status":"error","error":"invalid_arguments"})
        self.assertEqual(len(self.batch([(loc,self.a)]*16, 0)),16)


if __name__ == "__main__":
    unittest.main()
