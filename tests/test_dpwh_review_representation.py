"""Same authoritative DPWH record representation for seal, review and UI (synthetic only)."""
from contextlib import closing
import copy
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import unittest
from unittest.mock import patch

import app
import dpwh_release_chronology_fixture as source_fixture
from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology
import publish_dashboard as publisher
import release_bundle as bundle
import test_dpwh_review_identity as identity


ROOT = Path(__file__).resolve().parents[1]
ORPHAN = "Legacy DPWH records contain review IDs outside the authoritative project list."
DUPLICATE = "DPWH contract IDs must be unique within each dashboard record list."
NOTE = "SYNTHETIC_HISTORICAL_ORPHAN_NOTE"
ORPHAN_TITLE = "SYNTHETIC_ORPHAN_ONLY_RECORD"
LEGACY_TITLE = "SYNTHETIC_LEGACY_SCORED_COPY"
TYPED = {"award:0007", "tender:0007"}


class DPWHReviewRepresentationTests(unittest.TestCase):
    def setUp(self):
        self.fx = identity.DPWHReviewIdentityTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.scratch
        self.modern = [
            source_fixture.project("0007", title="Synthetic exact leading-zero project"),
            source_fixture.project("7", title="Synthetic exact seven", end=source_fixture.START),
            source_fixture.project("Case", title="Synthetic uppercase case"),
            source_fixture.project("case", title="Synthetic lowercase case"),
            source_fixture.project(" 0007", title="Synthetic literal space"),
            source_fixture.project("0007 ", title="Synthetic literal trailing space"),
            source_fixture.project("old/id", title="Synthetic historical spelling"),
        ]
        for i, row in enumerate(self.modern, 1):
            row["barangay"] = "Fixture area"
            row["variance_days"] = i
            row["contract_cost_php"] = 10 * i
        self.legacy_copy = dict(self.modern[0], title=LEGACY_TITLE, contract_cost_php=99999)
        self.orphan = dict(self.modern[1], title=ORPHAN_TITLE)
        self.fx.analysis = self.analysis

    @staticmethod
    def analysis():
        result = identity.DPWHReviewIdentityTests.analysis()
        result["award_rows"].at[0, "record_id"] = "0007"
        result["tender"]["eval"].at[0, "bid_reference"] = "0007"
        return result

    def shape(self, **representation):
        return {
            "award": {"records": [{"record_id": "0007", "notice_title": "Separate Award"}]},
            "tender": {"records": [{"bid_reference": "0007", "notice_title": "Separate Tender"}]},
            **copy.deepcopy(representation),
        }

    def invalid_shapes(self):
        return {
            "leading-zero-orphan": self.shape(projects=self.modern[:1],
                                             dpwh={"records": [self.legacy_copy, self.orphan]}),
            "case-orphan": self.shape(projects=[self.modern[2]], dpwh={"records": [self.modern[3]]}),
            "space-orphan": self.shape(projects=[self.modern[0]], dpwh={"records": [self.modern[4]]}),
            "no-usable-modern-id": self.shape(projects=[{}, {"dpwh_contract_id": ""}],
                                              dpwh={"records": [self.orphan]}),
            "truthy-nonlist-modern": self.shape(projects={"not": "a record list"},
                                               dpwh={"records": [self.orphan]}),
        }

    def valid_shapes(self):
        return {
            "modern": (self.shape(projects=self.modern, dpwh={"metrics": {}}), self.modern),
            "subset-overlap": (self.shape(projects=self.modern,
                                          dpwh={"records": [self.legacy_copy, self.modern[3]]}), self.modern),
            "legacy-only": (self.shape(dpwh={"records": self.modern}), self.modern),
            "empty-modern": (self.shape(projects=[], dpwh={"records": self.modern}), self.modern),
            # Preserve the prior Python selector for falsy JSON placeholders:
            # the guard is not a general schema/taxonomy tightening.
            "null-modern": (self.shape(projects=None, dpwh={"records": self.modern}), self.modern),
            "empty-object-modern": (self.shape(projects={}, dpwh={"records": self.modern}), self.modern),
            "empty-string-modern": (self.shape(projects="", dpwh={"records": self.modern}), self.modern),
            "zero-modern": (self.shape(projects=0, dpwh={"records": self.modern}), self.modern),
            "false-modern": (self.shape(projects=False, dpwh={"records": self.modern}), self.modern),
            "truthy-nonlist-no-legacy-id": (self.shape(projects={"old": 1}, dpwh={"records": [{}, None]}), []),
        }

    def refuse(self, operation, error=ValueError, message=ORPHAN):
        with self.assertRaises(error) as err:
            operation()
        self.assertIn(message, str(err.exception))
        for text in (NOTE, ORPHAN_TITLE, LEGACY_TITLE, "dpwh:7", str(self.root)):
            self.assertNotIn(text, str(err.exception))

    def test_direct_and_sealed_publication_reject_orphans_before_any_output_or_activation(self):
        prior = self.root / "prior-review-output"
        releases = self.root / "existing-release-root"
        shape = self.valid_shapes()["subset-overlap"][0]
        self.fx.run_cli(shape, "--data", self.fx.data_dir, "--output", prior)
        self.fx.run_cli(shape, "--data", self.fx.data_dir, "--release-root", releases, "--activate")
        before = identity.files(prior)
        source_before = identity.files(self.fx.data_dir)
        releases_before = identity.files(releases)
        view_id = bundle.active_release(releases)[1]
        absent = self.root / "must-not-be-created"
        for name, bad in self.invalid_shapes().items():
            with self.subTest(shape=name):
                dataset = self.fx.dataset(bad)
                self.refuse(lambda: bundle.validate_dpwh_review_identities(dataset))
                self.refuse(lambda: bundle.case_fingerprints(dataset))
                self.refuse(lambda: publisher.publish(self.analysis(), prior, self.fx.data_dir, dataset=dataset))
                self.refuse(lambda: self.fx.run_cli(bad, "--data", self.fx.data_dir, "--output", absent))
                self.refuse(lambda: self.fx.run_cli(bad, "--data", self.fx.data_dir, "--release-root", releases, "--activate"))
                self.assertEqual(identity.files(prior), before)
                self.assertFalse(absent.exists())
                self.assertEqual(identity.files(releases), releases_before)
                self.assertEqual(bundle.active_release(releases)[1], view_id)
                self.assertEqual(identity.files(self.fx.data_dir), source_before)

    def test_independent_old_sealed_packet_with_orphan_cannot_install_verify_or_replace_pointer(self):
        releases = self.root / "installed"
        releases.mkdir()
        stage = self.root / "valid-stage"
        good_id, good_snap, good_model = self.fx.packet(stage, self.valid_shapes()["modern"][0])
        _, good_edition = bundle.install_release(stage, releases, good_snap, good_model)
        bundle.activate_release(releases, good_id)
        bad = self.invalid_shapes()["leading-zero-orphan"]
        stage = self.root / "manually-built-historical-packet"
        rid, snap, model = self.fx.packet(stage, bad)
        old = json.loads((stage / bundle.CASE_INDEX_NAME).read_bytes())["cases"]
        self.assertIn("dpwh:0007", old)
        self.assertNotIn("dpwh:7", old)
        # This packet has self-consistent canonical snapshot, raw manifest,
        # model input descriptor and the prior valid index algorithm.
        before = identity.files(releases)
        staged = identity.files(stage)
        self.refuse(lambda: bundle.verify_release(stage, rid))
        self.refuse(lambda: bundle.install_release(stage, releases, snap, model))
        self.assertEqual(identity.files(stage), staged)
        self.assertEqual(identity.files(releases), before)
        self.assertFalse((releases / "editions" / rid).exists())
        installed = releases / "editions" / rid
        shutil.copytree(stage, installed)
        captured = identity.files(releases)
        self.refuse(lambda: bundle.verify_release(installed, rid))
        self.refuse(lambda: bundle.activate_release(releases, rid))
        self.assertEqual(identity.files(releases), captured)
        self.assertEqual(bundle.active_release(releases)[:2], (good_edition, good_id))

    def test_historical_orphan_note_not_reassigned_deleted_or_migrated(self):
        bad = self.invalid_shapes()["leading-zero-orphan"]
        stage = self.root / "old-stage"
        rid, snapshot, _ = self.fx.packet(stage, bad)
        old_root = self.root / "old-release-root"
        old_edition = old_root / "editions" / rid
        shutil.copytree(stage, old_edition)
        # Recreate a pointer written before the new semantic guard existed.
        (old_root / "active.json").write_bytes(bundle.json_bytes({"release_id": rid}))
        page = old_edition / bundle.DASHBOARD_PATH
        data = self.fx.dataset(bad)
        old_index = identity.legacy_fingerprints(data)
        # Historical bug: union of keys registered the hidden legacy-only
        # record, while the canonical case index had only the modern record.
        old_keys = TYPED | {"dpwh:0007", "dpwh:7"}
        self.assertEqual(set(old_index), old_keys - {"dpwh:7"})
        historical = app.DashboardSnapshot(
            served_html=page.read_text(encoding="utf-8"), snapshot_id=snapshot,
            keys=old_keys, counts={"awards": 1, "tenders": 1, "dpwh": 2},
            fingerprints=old_index, expected_inputs=data["model_inputs"],
        )
        db = self.root / "historical-review.sqlite3"
        # Only the test fixture's historical loader is stubbed while creating
        # that pre-fix note via the real local review API. All subsequent
        # validation/initialization and storage checks use production code.
        with patch.object(app, "load_dashboard_snapshot", return_value=historical):
            client = self.fx.local(db, dashboard=page)
            saved = client.put("/api/reviews", json={
                "schema": app.REVIEW_SCHEMA, "snapshot_id": snapshot, "revision": 0, "source": "edit",
                "entries": [{"key": "dpwh:7", "status": "needs_documents", "reviewer": "Synthetic",
                             "evidence_url": "", "evidence_ref": "Fictional", "notes": NOTE}],
            })
            self.assertEqual(saved.status_code, 200, saved.get_json())
            original_state = saved.get_json()
            history = client.get("/api/reviews/history", query_string={"snapshot_id": snapshot}).get_json()
        self.assertEqual(original_state["entries"][0]["notes"], NOTE)
        self.assertEqual([h["revision"] for h in history["history"]], [1])
        old_db = db.read_bytes()
        old_files = identity.files(old_root)
        absent = self.root / "missing-parent" / "should-not-init.sqlite3"
        for target in (db, absent):
            with patch.object(app, "initialize_store",
                              side_effect=AssertionError("Orphan initialized store")) as initialize:
                self.refuse(lambda: app.load_dashboard_snapshot(page), RuntimeError)
                self.refuse(lambda: self.fx.local(target, dashboard=page), RuntimeError)
                self.refuse(lambda: self.fx.local(target, release_root=old_root), RuntimeError)
                initialize.assert_not_called()
            self.assertEqual(db.read_bytes(), old_db)
            self.assertFalse(absent.parent.exists())
            self.assertEqual(identity.files(old_root), old_files)
        # A corrected, different valid snapshot is not authorization to
        # reattach old notes. Work on a new SQLite copy; preserve the original.
        working = self.root / "new-working-copy.sqlite3"
        shutil.copyfile(db, working)
        repaired = self.shape(projects=self.modern[:2], dpwh={"records": [self.legacy_copy]})
        valid_page = self.root / "corrected-view.html"
        current = self.fx.write_page(valid_page, self.fx.dataset(repaired))
        self.assertNotEqual(current, snapshot)
        valid = self.fx.local(working, dashboard=valid_page)
        self.assertEqual(valid.get("/api/reviews", query_string={"snapshot_id": current}).get_json(), {
            "schema": app.REVIEW_SCHEMA, "snapshot_id": current, "revision": 0, "entries": [],
        })
        self.assertEqual(valid.get("/api/reviews", query_string={"snapshot_id": snapshot}).get_json(), original_state)
        self.assertEqual(valid.get("/api/reviews/history", query_string={"snapshot_id": snapshot}).get_json(), history)
        with closing(sqlite3.connect(working.resolve().as_uri() + "?mode=ro", uri=True)) as ledger:
            self.assertEqual(ledger.execute("SELECT snapshot_id, case_key FROM review_entries").fetchall(),
                             [(snapshot, "dpwh:7")])
        self.assertEqual(db.read_bytes(), old_db)

    def test_valid_authoritative_shapes_preserve_exact_old_fingerprints_keys_and_duplicate_refusal(self):
        for name, (shape, rows) in self.valid_shapes().items():
            with self.subTest(shape=name):
                data = self.fx.dataset(shape)
                selected = bundle.dpwh_review_records(data)
                self.assertEqual(selected, rows)
                self.assertIsNone(bundle.validate_dpwh_review_identities(data))
                fingerprints = identity.legacy_fingerprints(data)
                expected = TYPED | {"dpwh:" + r["dpwh_contract_id"] for r in rows}
                self.assertEqual(set(fingerprints), expected)
                self.assertEqual(bundle.case_fingerprints(data), fingerprints)
                page = self.root / (name + ".html")
                snapshot = self.fx.write_page(page, data)
                parsed = app.load_dashboard_snapshot(page)
                self.assertEqual((parsed.snapshot_id, parsed.keys, parsed.fingerprints),
                                 (snapshot, expected, fingerprints))
                self.assertEqual(parsed.counts["dpwh"], len(rows))
                direct = self.root / ("direct-" + name)
                output = publisher.publish(self.analysis(), direct, self.fx.data_dir, dataset=data)
                self.assertEqual(app.load_dashboard_snapshot(output).keys, expected)
                stage = self.root / ("sealed-" + name)
                rid, _, _ = self.fx.packet(stage, shape)
                self.assertEqual(bundle.verify_release(stage, rid)["snapshot_id"], snapshot)
        a = self.modern[0]
        for shape in (
            self.shape(projects=[a, a], dpwh={"records": [self.orphan]}),
            self.shape(projects=[a], dpwh={"records": [a, a]}),
            self.shape(dpwh={"records": [a, a]}),
        ):
            self.refuse(lambda: bundle.validate_dpwh_review_identities(self.fx.dataset(shape)), message=DUPLICATE)

    @unittest.skipUnless(shutil.which("node"), "Node required for shipped dashboard UI")
    def test_shipped_template_and_review_workflow_choose_one_authoritative_record_pool(self):
        # Each case is independently labelled. Use the actual getter, maps,
        # view records, review-key map, queue filter, map rollup and coverage
        # from the shipped source, not a reimplementation of selection.
        cases = []
        for name, (shape, rows) in self.valid_shapes().items():
            cases.append((name, self.fx.dataset(shape), rows, None))
        for name, shape in self.invalid_shapes().items():
            cases.append((name, self.fx.dataset(shape), [], None))
        duplicate = self.modern[0]
        cases.append(("duplicate-modern", self.fx.dataset(
            self.shape(projects=[duplicate, duplicate], dpwh={"records": [duplicate]})), [], None))
        cases.append(("duplicate-legacy", self.fx.dataset(
            self.shape(projects=[duplicate], dpwh={"records": [duplicate, duplicate]})), [], None))
        # Even an old model descriptor does not manufacture a score from a
        # legacy record without the actual computed score/status fields.
        cases.append(("legacy-with-model-metadata-not-scores", self.fx.dataset(self.shape(
            dpwh={"records": self.modern, "features": ["a", "b", "c", "d", "e"],
                  "cutoffs": {"Isolation Forest": 0.5, "Extended Isolation Forest": 0.5}})),
                      self.modern, None))
        # In a legacy-only source-shaped view, a copied chronology report is
        # not allowed to bind to the fallback review records instead of the
        # specifically published modern curated projection.
        source = self.root / "actual-synthetic-source"
        source.mkdir()
        one = self.modern[:1]
        original = source / "original.csv"
        original.write_bytes(source_fixture.csv_bytes(one))
        edition, rid = source_fixture.seal(source, "curated", one, source_fixture.sha(original.read_bytes()))
        report = audit_dpwh_release_completion_chronology(original, release_root=edition.parents[1], release_id=rid)
        self.assertEqual([lead["dpwh_contract_id"] for lead in report["leads"]], ["0007"])
        for name, shape, rows, available in (
            ("chronology-modern", self.shape(projects=one), one, True),
            ("chronology-legacy", self.shape(dpwh={"records": one}), one, False),
            ("chronology-empty-modern", self.shape(projects=[], dpwh={"records": one}), one, False),
            ("chronology-orphan", self.shape(projects=one, dpwh={"records": [one[0], self.orphan]}),
             [], False),
        ):
            cases.append((name, {**self.fx.dataset(shape), "dpwh_release_completion_chronology_audit": report},
                          rows, available))

        # Fixture cases carry literal expected rows, not the result of calling
        # the production Python selector. Compare the independently labelled UI
        # behavior with the same exact keys and source-facing row/amount roles.
        program = "const cases=" + json.dumps(cases, ensure_ascii=True) + ";\n" + r"""
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const html=fs.readFileSync(process.argv[2],"utf8"),workflow=fs.readFileSync(process.argv[3],"utf8");
function part(src,a,b){
 const from=src.indexOf(a),to=src.indexOf(b,from+a.length);
 assert(from>=0&&to>from,a+" -> "+b);return src.slice(from,to);
}
const code=[
 part(html,"const DPWH_SCORE_UNAVAILABLE","const solicitationKey"),
 part(html,"const reviewViews =","function showReviewCase("),
 workflow.slice(0,workflow.indexOf("let reviewStore = null;")),
 part(html,"function projectFilter(","function readDpwhChronology("),
 part(html,"function readDpwhChronology(","function showDpwhChronologyControls("),
 part(html,"function getBarangayRollups(","function drawProjectDetail("),
 part(html,"const CHOROPLETH_PALETTES","function observedBarangayScheduleMean("),
].join("\n");
const plain=x=>JSON.parse(JSON.stringify(x)), keys=rows=>rows.map(r=>r.dpwh_contract_id);
for(const [name,payload,expected,chronology] of cases){
 const data=structuredClone(payload),before=JSON.stringify(data);
 data.snapshot_id="f".repeat(64);
 const unchanged=JSON.stringify(data),nodes=new Map();
 const id=k=>{if(!nodes.has(k))nodes.set(k,{value:k==="dpwhSort"?"recent":"",checked:false});return nodes.get(k);};
 const noop=()=>{};
 const world={data,document:{documentElement:{dataset:{reviewStore:"server",reviewMode:"local"}}},
   awardState:{},tenderState:{},projectState:{},awardFilter:noop,tenderFilter:noop,awardTitle:noop,
   drawAward:noop,drawTender:noop,drawProjectInspector:noop, id,
   clean:v=>String(v??"").toLowerCase(),matchesReviewStatus:()=>true,
   polygons:[{name:"Fixture area"}],numOr:(v,b)=>typeof v==="number"&&Number.isFinite(v)?v:b,
   money:{format:String},number:{format:String}};
 vm.createContext(world);
 vm.runInContext(code,world);
 const run=s=>vm.runInContext(s,world);
 const actual=plain(run("dpwhReviewRecords(data)"));
 assert.deepEqual(actual,expected,name+": exact authoritative rows");
 assert.deepEqual(plain(run("Array.from(recordMaps.dpwh.values())")),expected,name+": exact map values");
 assert.deepEqual(plain(run("reviewViews.dpwh.records()")),expected,name+": review view records");
 assert.deepEqual(plain(run("Array.from(reviewRecords.keys()).sort()")),[
    "award:0007","tender:0007",...keys(expected).map(k=>"dpwh:"+k)
 ].sort(),name+": exact typed keys");
 assert(run("Array.from(reviewRecords.values()).filter(r=>r.kind==='dpwh').every(r=>recordMaps.dpwh.get(r.d.dpwh_contract_id)===r.d)"),
        name+": review and map share authoritative objects");
 assert.deepEqual(plain(run("projectFilter().map(r=>r.dpwh_contract_id).sort()")),keys(expected).sort(),name+": queue");
 assert.equal(run("dpwhHasScores"),false,name+": no invented computed score");
 assert.equal(run("dpwhAllScored"),false,name+": no invented full score coverage");
 const rollup=plain(run("getBarangayRollups().get('Fixture area')"));
 assert.equal(rollup.project_count,expected.length,name+": map count");
 assert.equal(rollup.flagged_count,0,name+": no fake flags");
 assert.equal(rollup.total_cost_php,expected.reduce((sum,r)=>sum+r.contract_cost_php,0),name+": exact cost role");
 assert.equal(rollup.delay_n,expected.length,name+": map schedule observations");
 assert.deepEqual(plain(run("barangayScheduleCoverage.get('Fixture area')")),
                  {total:expected.length,observed:expected.length},name+": coverage from same pool");
 if(chronology===null){assert.equal(run("dpwhChronologyView()"),undefined,name+": absent report");}
 else if(chronology){assert(run("dpwhChronologyView()?.byId.has('0007')"),name+": modern source evidence");}
 else{assert(!run("dpwhChronologyView()"),name+": no private source comparison on fallback or invalid pool");}
 assert.equal(JSON.stringify(data),unchanged,name+": no dataset mutation");
}
process.stdout.write(String(cases.length));
"""
        result = subprocess.run([shutil.which("node"), "-", str(ROOT / "dashboard_template.html"),
                                 str(ROOT / "review_workflow.js")], input=program, cwd=ROOT,
                                capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(int(result.stdout), len(cases))


if __name__ == "__main__":
    unittest.main()
