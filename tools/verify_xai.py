"""Re-fit the local screens and replay a generated dashboard without opening a review database."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from app import DATA_SCRIPT, load_dashboard_snapshot
from publish_dashboard import snapshot_tender_policy
from release_bundle import model_inputs
from screen import XAI_DIGITS, local_diffi, path_adjustment
from tender_queue_audit import LENSES, _cutoff_stats, _validated_lane
from xai_engine import LiveXAIEngine, XAI_METHODS, xai_attribution_payload


IDS = {"award": "record_id", "tender": "bid_reference", "dpwh": "dpwh_contract_id"}
GROUPS = {"award": "peer_scope", "tender": "classification", "dpwh": "split"}


def verify_tender_lenses(bundle, screen):
    """Recreate both frozen queues, including the contributions and tie-breaks."""
    expected = snapshot_tender_policy(screen)
    # Compare JSON types as well as values. Python considers True equal to 1.
    if (expected["status"] != "ready" or json.dumps(bundle, sort_keys=True, allow_nan=False)
            != json.dumps(expected, sort_keys=True, allow_nan=False)):
        raise ValueError("Tender ranking policy, score, explanation or selection mismatch")
    capacity = bundle["capacity"]
    rows = screen["eval"].sort_values(["anomaly_score", "bid_reference"], ascending=[False, True])
    incumbent = set(rows.bid_reference.head(capacity))
    entries = bundle["by_reference"]
    report = {"capacity": capacity, "checked_rows": len(entries)}
    for lens in LENSES:
        scores, selected = _validated_lane(entries, lens, capacity)
        report[lens] = _cutoff_stats(scores, selected, incumbent, capacity)
    return report


def verify_screen(kind, model, records, screen):
    """Match by ID before comparing. Dashboard order differs from model order."""
    key = IDS[kind]
    rows = screen["all_rows"] if kind == "dpwh" else screen["eval"]
    by_id = {r[key]: r for r in records}
    if len(by_id) != len(records) or len(records) != len(rows) or set(by_id) != set(rows[key]):
        raise ValueError(f"{kind} record identity mismatch")
    ordered = [by_id[identity] for identity in rows[key]]
    names = list(screen["features"].values())
    path_c = float(path_adjustment(screen["forest"].max_samples_))
    if (model["features"] != names or model["feature_keys"] != list(screen["features"])
            or model["cutoffs"] != screen["cutoffs"] or model["tree_base"] != screen["tree_base"]
            or model["path_c"] != path_c):
        raise ValueError(f"{kind} model metadata mismatch")

    x = np.asarray([r["feature_vector"] for r in ordered], dtype=float)
    if not np.array_equal(x, screen["views"]["All" if kind == "dpwh" else "Evaluation"]):
        raise ValueError(f"{kind} feature vector mismatch")
    scores = -screen["forest"].score_samples(x)
    extended, exiffi = screen["extended"].score(screen["scaler"].transform(x), explain=True)
    flags = scores > screen["cutoffs"]["Isolation Forest"]
    extended_flags = extended > screen["cutoffs"]["Extended Isolation Forest"]
    if kind != "dpwh":
        order = sorted(range(len(ordered)), key=lambda i: (-scores[i], ordered[i][key]))
        for rank, i in enumerate(order, 1):
            if type(ordered[i]["rank"]) is not int or ordered[i]["rank"] != rank:
                raise ValueError(f"{kind} rank mismatch")
    for field, expected in (("anomaly_score", scores), ("extended_score", extended),
                            ("review", flags), ("extended_review", extended_flags)):
        if expected.dtype == bool and any(type(r[field]) is not bool for r in ordered):
            raise ValueError(f"{kind} {field} must be boolean")
        if not np.array_equal([r[field] for r in ordered], expected):
            raise ValueError(f"{kind} {field} mismatch")

    # DPWH also displays the training and calibration projects. Its effects matrix
    # only covers evaluation, so use the freshly fitted per-project explanations.
    if kind == "dpwh":
        fresh = {r[key]: r for r in screen["records"]}
    else:
        diffi = local_diffi(screen["forest"], x)
    no_lead = 0
    group_field = GROUPS[kind]
    groups = {}
    for i, record in enumerate(ordered):
        label = rows[group_field].iat[i]
        if record[group_field] != label:
            raise ValueError(f"{kind} {group_field} mismatch at row {i}")
        group = groups.setdefault(label, {"rows": 0, "if_flags": 0, "eif_flags": 0, "both": 0})
        group["rows"] += 1
        group["if_flags"] += int(flags[i])
        group["eif_flags"] += int(extended_flags[i])
        group["both"] += int(flags[i] and extended_flags[i])
        expected = fresh[record[key]] if kind == "dpwh" else xai_attribution_payload(
            screen["effects"][i], diffi[i], exiffi[i], names, flags[i], extended_flags[i],
        )
        for field in (*XAI_METHODS, "consensus"):
            if record[field] != expected[field]:
                raise ValueError(f"{kind} {field} mismatch at row {i}")
        lead = expected["consensus"]["method_tops"]["tree_shap"]
        if record["top_tree_shap"] != lead:
            raise ValueError(f"{kind} unsupported TreeSHAP lead at row {i}")
        no_lead += lead is None

    paths = model["tree_base"] + np.sum([r["tree_shap"] for r in ordered], axis=1)
    score_paths = -np.log2(scores) * path_c
    error = np.abs(paths - score_paths)
    # At most half a unit in the last delivered decimal per feature, plus fit tolerance.
    if (not np.isfinite(error).all() or error.max() > len(names) * 0.5 * 10 ** -XAI_DIGITS + 1e-8
            or not np.allclose([r["tree_path_length"] for r in ordered], score_paths, atol=1e-8, rtol=0)):
        raise ValueError(f"{kind} path reconstruction failed")
    return {
        "checked_rows": len(records), "evaluation_rows": len(screen["eval"]),
        f"by_{group_field}": groups,
        "no_unique_shap_lead": no_lead, "max_exported_path_error": float(error.max()),
        "max_reconstructed_score_error": float(np.max(np.abs(2 ** (-paths / path_c) - scores))),
    }


def verify_scenarios(engine, kind, records):
    """Replay the displayed changes in domain units, including unsuccessful searches."""
    tested = crossings = 0
    for row in records:
        if not row["review"]:
            continue
        cf = row["counterfactual"]
        changes = {c["key"]: c["to_val"] for c in cf["changes"]}
        if len(changes) != cf["sparsity"] or len(changes) != len(cf["changes"]):
            raise ValueError(f"{kind} inconsistent scenario changes")
        result = engine.simulate_whatif({
            "kind": kind, "record_id": row[IDS[kind]], "overrides": changes,
        })
        if (result["original_score"] != row["anomaly_score"] or cf["original_score"] != row["anomaly_score"]
                or result["cutoff"] != cf["cutoff"] or result["anomaly_score"] != cf["recourse_score"]
                or cf["valid"] != (not result["review"])):
            raise ValueError(f"{kind} scenario does not reproduce its reported score or cutoff decision")
        tested += 1
        crossings += int(cf["valid"])
    return {"scenarios_checked": tested, "cutoff_crossings": crossings}


def verify(dashboard, data_dir):
    snapshot = load_dashboard_snapshot(dashboard)
    if snapshot.expected_inputs != model_inputs(data_dir, ROOT):
        raise ValueError("Rebuild the dashboard with the current scoring code and data before replay.")
    data = json.loads(snapshot.served_html.split(DATA_SCRIPT, 1)[1].split("</script>", 1)[0])
    engine = LiveXAIEngine(data_dir)
    engine.ensure_loaded()
    report = {"snapshot_id": snapshot.snapshot_id}
    for kind in IDS:
        records = data["projects"] if kind == "dpwh" else data[kind]["records"]
        report[kind] = verify_screen(kind, data[kind], records, getattr(engine, kind + "_screen"))
        report[kind].update(verify_scenarios(engine, kind, records))
    report["tender"]["ranking_lenses"] = verify_tender_lenses(data["tender_model_comparison"], engine.tender_screen)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dashboard", type=Path)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    print(json.dumps(verify(args.dashboard, args.data), indent=2, allow_nan=False))
