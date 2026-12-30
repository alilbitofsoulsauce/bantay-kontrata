"""Offline field test using the December 2026 City of Tagum mPhilGEPS capture.

The application keeps its normal freshness check. Separate experimental results
use short modern-only reference series and never enter the operational queue.
"""
import argparse
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from app import DATA_SCRIPT, create_app, load_dashboard_snapshot
from release_bundle import model_inputs
from screen import MIN_PEERS, explain_paths, local_diffi, path_adjustment
from tender_screen import TENDER_FEATURES, tender_features, tender_prior_context
from tools.verify_xai import verify_screen
from xai_engine import LiveXAIEngine, XAI_METHODS, xai_attribution_payload

CAPTURE = ROOT / "docs/fixtures/tagum_mphilgeps_nov_dec_2026.json"
CAPTURE_SHA = "835698aba8d2de0377003ed5b4a40a740b902273d23544a554807eaec56d86e4"
START = "2026-12-01"
BUYER = "CITY OF TAGUM DAVAO DEL NORTE"


def load_capture(path=CAPTURE):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != CAPTURE_SHA:
        raise ValueError("Unexpected source capture digest.")
    data = json.loads(raw)
    records = data["records"]
    observed = Counter(r["listing_capture"] for r in records)
    for query in data["captures"]:
        if observed[query["capture"]] != query["rows"]:
            raise ValueError("Listing count mismatch.")
    for r in records:
        if (r["buyer"] != BUYER or r["source"] != "https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/" + r["ref"]
                or not "2026-11-01" <= r["published_date"] <= "2026-12-26"):
            raise ValueError("Unexpected buyer, source or publication period.")
    return records


def request_payload(row):
    return {
        "published_date": row["published_date"], "closing_date": row["closing"][:10],
        "procurement_mode": row["procurement_mode"], "classification": row["classification"],
        "approved_budget_php": float(row["approved_budget_php"]),
    }


def original_interval(row):
    """A documented submission date is a sensitivity input, never an inferred original portal close."""
    if row["supplements"] == 0:
        return None
    event = row["schedule"]
    if (row["supplements"] != 1 or event["approved_submission"] != row["closing"]
            or not row["published_date"] < event["document_publication"] < event["original_submission"]
            < event["approved_submission"]):
        raise ValueError("The evidence does not support this deadline scenario.")
    return (date.fromisoformat(event["original_submission"][:10]) - date.fromisoformat(row["published_date"])).days


def build_cases(records, fixed=False):
    """Use earlier observed modern notices only. The fixed comparison stops at November 30."""
    frame = pd.DataFrame([dict(request_payload(r), bid_reference=r["ref"]) for r in records])
    if not frame.bid_reference.is_unique:
        raise ValueError("Duplicate modern tender reference.")
    frame["notice_window_days"] = (pd.to_datetime(frame.closing_date) - pd.to_datetime(frame.published_date)).dt.days
    if not frame.notice_window_days.between(1, 365).all() or not frame.approved_budget_php.gt(0).all():
        raise ValueError("Invalid budget or portal interval.")
    frame = tender_features(frame)
    cases = frame[frame.published_date >= START].copy().set_index("bid_reference")
    if cases.empty or cases.prior_tender_count.min() < MIN_PEERS:
        raise ValueError("Insufficient earlier notices for the short-history experiment.")
    if fixed:
        prior = frame[frame.published_date < START]
        args = [prior[c].to_numpy() for c in ("approved_budget_php", "notice_window_days", "mode_group", "classification")]
        for key, row in cases.iterrows():
            context = tender_prior_context(*args, row.mode_group, row.classification, 0, len(prior))
            for field, value in context.items():
                cases.at[key, field] = value
        cases["prior_tender_count"] = len(prior)
        cases["budget_log_ratio"] = np.log10(cases.approved_budget_php / cases.budget_peer_median_php)
        cases["window_log_ratio"] = np.log10(cases.notice_window_days / cases.window_peer_median_days)
    return cases


def live_check(engine, dashboard, snapshot_id, records):
    """Submit the unaltered dates through the genuine local API using a disposable review store."""
    results = {}
    with TemporaryDirectory() as tmp:
        client = create_app(db_path=Path(tmp) / "test.sqlite", dashboard_path=dashboard,
                            data_dir=ROOT / "data", review_mode="local", release_root="",
                            xai_engine=engine).test_client()
        for row in records:
            response = client.post("/api/xai/score-tender", json=request_payload(row),
                                   headers={"X-Bantay-Snapshot": snapshot_id})
            if response.status_code != 200 or response.headers.get("X-Bantay-Verification") != "verified":
                raise ValueError("The live API did not verify this edition.")
            result = response.get_json()
            if (result["status"] != "abstained" or result["scoring_status"] != "insufficient_history"
                    or result["history"]["days_beyond_history"] <= 0
                    or any(result[k] is not None for k in ("review", "extended_review", "anomaly_score",
                                                            "extended_score", "consensus", "waterfall"))):
                raise ValueError("Expected an unscored response for this dated edition.")
            results[row["ref"]] = result["history"]["days_beyond_history"]
    return results


def shadow(engine, cases):
    """Verify each individual explanation against an independent batch scoring pass."""
    screen = engine.tender_screen
    x = cases[list(TENDER_FEATURES)].to_numpy(dtype=float)
    forest = screen["forest"]
    scores = -forest.score_samples(x)
    extended, exiffi = screen["extended"].score(screen["scaler"].transform(x), explain=True)
    effects, base, error = explain_paths(forest, x, scores=scores)
    diffi = local_diffi(forest, x)
    names = list(TENDER_FEATURES.values())
    center = np.median(screen["views"]["Training"], axis=0)
    output = {}
    for i, ref in enumerate(cases.index):
        result = engine._score_explained("tender", screen, x[i])
        flags = bool(scores[i] > screen["cutoffs"]["Isolation Forest"])
        oblique = bool(extended[i] > screen["cutoffs"]["Extended Isolation Forest"])
        expected = xai_attribution_payload(effects[i], diffi[i], exiffi[i], names, flags, oblique)
        if (result["anomaly_score"] != scores[i] or result["extended_score"] != extended[i]
                or result["review"] != flags or result["extended_review"] != oblique
                or any(result[k] != expected[k] for k in (*XAI_METHODS, "consensus"))):
            raise ValueError("Individual and batch outputs disagree.")
        reconstructed = 2 ** (-(base + sum(result["tree_shap"])) / path_adjustment(forest.max_samples_))
        lead = result["consensus"]["method_tops"]["tree_shap"]
        drop = None
        if lead is not None:
            j = names.index(lead)
            probe = x[i].copy()
            probe[j] = center[j]
            drop = float(scores[i] + forest.score_samples(probe[None, :])[0])
        output[ref] = {
            "if_score": float(scores[i]), "eif_score": float(extended[i]), "if_flag": flags, "eif_flag": oblique,
            "tree_shap_lead": lead, "score_drop_at_training_median": drop,
            "score_reconstruction_error": abs(float(reconstructed - scores[i])),
            "feature_vector": x[i].tolist(), **expected,
        }
    max_error = max(v["score_reconstruction_error"] for v in output.values())
    if not np.isfinite(max_error) or max_error > 1e-7:
        raise ValueError("Exported effects do not reconstruct the score.")
    flagged = [r for r in output.values() if r["if_flag"]]
    summary = {
        "checked": len(output), "if_flags": len(flagged),
        "eif_flags": sum(v["eif_flag"] for v in output.values()), "both": sum(v["eif_flag"] for v in flagged),
        "if_flag_leads": dict(Counter(v["tree_shap_lead"] or "none" for v in flagged)),
        "if_flags_with_positive_drop": sum((v["score_drop_at_training_median"] or 0) > 0 for v in flagged),
        "max_path_error": float(error.max()), "max_score_reconstruction_error": max_error,
    }
    return output, summary


def run(dashboard):
    snapshot = load_dashboard_snapshot(dashboard)
    if snapshot.expected_inputs != model_inputs(ROOT / "data", ROOT):
        raise ValueError("The saved dashboard and fitted input files do not match.")
    saved = json.loads(snapshot.served_html.split(DATA_SCRIPT, 1)[1].split("</script>", 1)[0])
    engine = LiveXAIEngine(ROOT / "data")
    engine.ensure_loaded()
    model = engine.tender_screen
    verify_screen("tender", saved["tender"], saved["tender"]["records"], model)
    records = load_capture()
    targets = [row for row in records if row["published_date"] >= START]
    gaps = live_check(engine, dashboard, snapshot.snapshot_id, targets)
    cases = build_cases(records)
    rolling, observed = shadow(engine, cases)
    fixed, november = shadow(engine, build_cases(records, fixed=True))
    changed = {r["ref"]: original_interval(r) for r in targets if r["supplements"]}
    scenario = cases.loc[list(changed)].copy()
    scenario["window_log_ratio"] = np.log10(pd.Series(changed) / scenario.window_peer_median_days)
    previous, deadline = shadow(engine, scenario)

    def differences(alternative):
        return {key: sum(rolling[ref][key] != value[key] for ref, value in alternative.items())
                for key in ("if_flag", "eif_flag", "tree_shap_lead")}

    rows = {}
    for ref, row in cases.iterrows():
        rows[ref] = {
            "live": {"status": "abstained", "days_beyond_history": gaps[ref]},
            "prior_count": int(row.prior_tender_count), "budget_group": row.budget_peer_group,
            "budget_median_php": float(row.budget_peer_median_php), "portal_interval_days": int(row.notice_window_days),
            "interval_median_days": float(row.window_peer_median_days),
            "short_history": rolling[ref], "november_only": fixed[ref],
            "original_submission_sensitivity": previous.get(ref),
        }
    return {
        "scope": "Research only. Retrospective short-history tests on modern listings. No operational scores or outcome labels.",
        "snapshot_id": snapshot.snapshot_id, "capture_sha256": CAPTURE_SHA,
        "live_abstentions": len(gaps), "history_end": str(model["processed"].published_day.max().date()),
        "context_records": len(records) - len(targets), "december_boards": dict(Counter(r["listing"] for r in targets)),
        "features": list(TENDER_FEATURES), "feature_names": list(TENDER_FEATURES.values()),
        "cutoffs": {name: v for name, v in model["cutoffs"].items() if name.endswith("Forest")},
        "tree_base": model["tree_base"], "path_c": path_adjustment(model["forest"].max_samples_),
        "short_history": observed, "november_only": november, "changed_with_fixed_history": differences(fixed),
        "original_submission_sensitivity": deadline, "changed_with_original_submission": differences(previous),
        "records": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dashboard", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.dashboard), indent=2, allow_nan=False))
