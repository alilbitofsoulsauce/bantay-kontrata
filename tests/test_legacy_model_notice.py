"""Synthetic coverage for served model provenance notices."""
import gzip
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app import ROOT, create_app
from release_bundle import json_bytes, model_inputs


NOTICE = {
    "legacy": (
        "legacyModelInputNotice",
        "This dashboard has no model-input record. Live scoring may be available, "
        "but its inputs are not verified against this snapshot.",
    ),
    "mismatch": (
        "mismatchedModelInputNotice",
        "Live scoring unavailable: this server could not verify that its model inputs match this saved snapshot. "
        "You can still review the saved snapshot.",
    ),
}


class CapturedMarkup(HTMLParser):
    """Inspect semantic content and the sealed dataset separately."""
    def __init__(self, body):
        super().__init__(convert_charrefs=True)
        self.note_attrs = []
        self.note_text = []
        self.dataset = []
        self.in_note = False
        self.in_dataset = False
        self.in_body = False
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "body":
            self.in_body = True
        if attrs.get("id") in {notice_id for notice_id, _ in NOTICE.values()}:
            self.note_attrs.append((tag, attrs, self.in_body))
            self.in_note = True
        if tag == "script" and attrs.get("id") == "dataset" and attrs.get("type") == "application/json":
            self.in_dataset = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_dataset = False
        if self.in_note and self.note_attrs[-1][0] == tag:
            self.in_note = False
        if tag == "body":
            self.in_body = False

    def handle_data(self, data):
        if self.in_dataset:
            self.dataset.append(data)
        elif self.in_note:
            self.note_text.append(data)


class SyntheticEngine:
    def __init__(self):
        self.calls = []

    def get_meta(self):
        self.calls.append("meta")
        return {"presets": [], "fixture": "injected model, no fit"}

    def score_custom_tender(self, payload):
        self.calls.append(("score", payload))
        return {"fixture": payload["fixture"], "status": "synthetic"}


class LegacyProvenanceNoticeTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix="bantay-legacy-banner-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.db = self.root / "never-created" / "demo.sqlite3"
        self.inputs = self.root / "model inputs"
        self.inputs.mkdir()
        (self.inputs / "tagum_dpwh.csv").write_bytes(b"fixture,value\nalpha,10\n")

    def fixture(self, name, descriptor=None, *, with_body=True):
        dataset = {
            "award": {"records": [{"record_id": "fixture-award"}]},
            "tender": {"records": [{"bid_reference": "99001001", "notice_title": "Synthetic"}]},
            "evidence_cases": [],
        }
        if descriptor is not None:
            dataset["model_inputs"] = descriptor
        canonical = json.dumps(dataset, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
        snapshot = sha256(canonical.encode("utf-8")).hexdigest()
        dataset["snapshot_id"] = snapshot
        source = self.root / f"{name}.html"
        opening, closing = ('<body class="fixture">', '</body>') if with_body else ("", "")
        source.write_text(
            '<html lang="en"><head><title>Synthetic provenance fixture</title></head>' + opening
            + '<header id="snapshotBanner">Static copy</header><main>Visible fixture</main>'
            + '<script id="dataset" type="application/json">' + json.dumps(dataset) + "</script>" + closing + "</html>",
            encoding="utf-8",
        )
        return source, dataset

    def client(self, path, engine, data_dir=None):
        return create_app(
            db_path=self.db, dashboard_path=path, data_dir=self.inputs if data_dir is None else data_dir,
            xai_engine=engine, review_mode="demo", review_token="", trusted_hosts=["localhost"],
            trusted_proxy=False, release_root="",
        ).test_client()

    def assert_health(self, client, dataset, verification, ready):
        response = client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["snapshot_id"], dataset["snapshot_id"])
        self.assertEqual(body["review_mode"], "demo")
        self.assertIs(body["db_ready"], False)
        self.assertIs(body["live_xai_available"], ready)
        self.assertIs(body["live_xai_warmed"], ready)
        self.assertEqual(body["release"]["verification"], verification)
        self.assertIsNone(body["release"]["release_id"])
        model_id = sha256(json_bytes(dataset["model_inputs"])).hexdigest() if "model_inputs" in dataset else None
        self.assertEqual(body["release"]["model_input_id"], model_id)
        return model_id

    def assert_html(self, client, dataset, *, notice):
        plain = client.get("/", headers={"Accept-Encoding": "identity"})
        compressed = client.get("/", headers={"Accept-Encoding": "gzip"})
        again = client.get("/", headers={"Accept-Encoding": "gzip"})
        self.assertEqual((plain.status_code, compressed.status_code), (200, 200))
        self.assertIsNone(plain.headers.get("Content-Encoding"))
        self.assertEqual(compressed.headers.get("Content-Encoding"), "gzip")
        self.assertIn("Accept-Encoding", compressed.headers["Vary"])
        self.assertEqual(compressed.data, again.data)
        self.assertEqual(gzip.decompress(compressed.data), plain.data)
        html = plain.get_data(as_text=True)
        self.assertIn('data-review-mode="demo"', html)
        parsed = CapturedMarkup(html)
        self.assertEqual(json.loads("".join(parsed.dataset)), dataset)
        if notice is not None:
            notice_id, expected = NOTICE[notice]
            self.assertEqual(len(parsed.note_attrs), 1)
            tag, attrs, in_body = parsed.note_attrs[0]
            self.assertTrue(in_body)
            self.assertEqual(tag, "aside")
            self.assertEqual(attrs.get("id"), notice_id)
            self.assertEqual(attrs.get("aria-label"), "Live scoring provenance")
            self.assertNotIn("hidden", attrs)
            self.assertNotEqual(attrs.get("aria-hidden"), "true")
            self.assertEqual(" ".join("".join(parsed.note_text).split()), expected)
            self.assertLess(html.index(f'id="{notice_id}"'), html.index('id="snapshotBanner"'))
        else:
            self.assertFalse(parsed.note_attrs)
            self.assertFalse(parsed.note_text)
        return html


    def test_legacy_note_serves_without_mutating_artifact_or_changing_demo_and_live_metadata(self):
        path, dataset = self.fixture("legacy")
        original = path.read_bytes()
        prior_data = (self.inputs / "tagum_dpwh.csv").read_bytes()
        fake = SyntheticEngine()
        with patch("app.sqlite3.connect", side_effect=AssertionError("Legacy demo opened SQLite")):
            client = self.client(path, fake)
            self.assert_html(client, dataset, notice="legacy")
            self.assertIsNone(self.assert_health(client, dataset, "legacy_unverified", True))
            meta = client.get("/api/xai/meta")
            self.assertEqual(meta.status_code, 200)
            self.assertEqual(meta.get_json(), {"presets": [], "fixture": "injected model, no fit"})
            self.assertEqual(meta.headers["X-Bantay-Snapshot"], dataset["snapshot_id"])
            self.assertEqual(meta.headers["X-Bantay-Verification"], "legacy_unverified")
            self.assertNotIn("X-Bantay-Model-Inputs", meta.headers)
            self.assertNotIn("X-Bantay-Release", meta.headers)

            score = client.post("/api/xai/score-tender", json={"fixture": "synthetic-only"})
            self.assertEqual(score.status_code, 200)
            self.assertEqual(score.get_json(), {"fixture": "synthetic-only", "status": "synthetic"})
            self.assertEqual(score.headers["X-Bantay-Verification"], "legacy_unverified")
            self.assertEqual(fake.calls, ["meta", ("score", {"fixture": "synthetic-only"})])
        self.assertFalse(self.db.parent.exists())
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual((self.inputs / "tagum_dpwh.csv").read_bytes(), prior_data)

    def test_only_mismatch_discloses_unverified_inputs_while_verified_and_snapshot_behavior_stay_the_same(self):
        descriptor = model_inputs(self.inputs, ROOT)
        path, dataset = self.fixture("bound", descriptor)
        original = path.read_bytes()
        alternate = self.root / "mismatched inputs"
        alternate.mkdir()
        (alternate / "tagum_dpwh.csv").write_bytes(b"fixture,value\nalpha,20\n")
        missing = self.root / "missing inputs"
        for state, ready, model_path in (
            ("verified", True, self.inputs), ("mismatch", False, alternate), ("mismatch", False, missing),
        ):
            with self.subTest(verification=state, input_path=model_path.name):
                fake = SyntheticEngine()
                with patch("app.sqlite3.connect", side_effect=AssertionError("Demo opened SQLite")):
                    client = self.client(path, fake, model_path)
                    self.assert_html(client, dataset, notice=None if ready else "mismatch")
                    model_id = self.assert_health(client, dataset, state, ready)
                    meta = client.get("/api/xai/meta")
                    self.assertEqual(meta.status_code, 200 if ready else 503)
                    self.assertEqual(meta.headers["X-Bantay-Snapshot"], dataset["snapshot_id"])
                    self.assertEqual(meta.headers["X-Bantay-Model-Inputs"], model_id)
                    self.assertEqual(meta.headers["X-Bantay-Verification"], state)
                    if not ready:
                        score = client.post("/api/xai/score-tender", json={"fixture": "blocked test"})
                        self.assertEqual(score.status_code, 503)
                        self.assertEqual(score.headers["X-Bantay-Verification"], "mismatch")
                    self.assertEqual(fake.calls, ["meta"] if ready else [])
                self.assertFalse(self.db.parent.exists())
                self.assertEqual(path.read_bytes(), original)
        self.assertFalse(missing.exists())

    def test_legacy_without_an_explicit_body_opening_does_not_rewrite_dataset_or_status(self):
        path, dataset = self.fixture("missing-body", with_body=False)
        original = path.read_bytes()
        client = self.client(path, SyntheticEngine())
        self.assert_html(client, dataset, notice=None)
        self.assert_health(client, dataset, "legacy_unverified", True)
        self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
