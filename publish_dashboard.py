"""Rebuild the offline dashboard, ranked tables, XAI layers, and validation report from bundled sources."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from hashlib import sha256
import json
import os
import sys
from pathlib import Path, PureWindowsPath
import tempfile
from typing import Any

import numpy as np
import pandas as pd

from evidence_cases import load_evidence_cases
from integration import OFFICIAL_EVIDENCE, build_integrated_data
from release_bundle import (
    CASE_INDEX_NAME, CASE_INDEX_SCHEMA, MODEL_INPUT_NAME, activate_release, case_fingerprints,
    copy_release_data, install_release, json_bytes, model_inputs, validate_dpwh_review_identities,
)
from screen import ROOT, evaluate, local_diffi, path_adjustment, run_screen, scenario_amount
from tender_model_policy import build_tender_model_comparison
from tender_screen import evaluate_tenders, run_tender_screen, tender_window_scenario
from xai_engine import (
    build_procurement_intelligence,
    compute_2d_decision_surface,
    compute_counterfactual_recourse,
    compute_imbalance_diffi,
    xai_attribution_payload,
    find_nearest_peers,
    global_diffi_payload,
    run_dpwh_screen,
    statutory_procurement_checks,
)

AWARD_EXPORT = [
    "record_id", "reference_id", "contract_no", "award_date", "award_title", "notice_title",
    "awardee_name", "category", "contract_amount", "peer_median_php", "peer_scope",
    "vendor_share_pct", "vendor_category_30d", "days_to_quarter_end", "category_365d",
    "anomaly_score", "review", "top_tree_shap", "extended_score", "extended_review",
    *OFFICIAL_EVIDENCE,
]
TENDER_EXPORT = [
    "bid_reference", "solicitation_number", "notice_title", "classification", "procurement_mode",
    "mode_group", "published_date", "closing_date", "bid_notice_status", "approved_budget_php",
    "notice_window_days", "budget_peer_median_php", "window_peer_median_days", "budget_peer_group",
    "window_peer_group", "prior_mode_share", "prior_class_share", "days_to_quarter_end",
    "official_notice_link", "observed_official_awards", "observed_official_award_total_php",
    "observed_award_total_to_abc", "anomaly_score", "review", "top_tree_shap",
    "extended_score", "extended_review", "award_aggregate_status",
]


def guarded_csv(frame: pd.DataFrame, path: Path) -> None:
    """Keep source text from becoming a formula when opened in a spreadsheet."""
    safe = frame.copy()
    for col in safe.select_dtypes(include=["object", "string"]):
        safe[col] = safe[col].astype("string").str.replace(
            r"^(?=\s*[=+\-@\t\r\n])", "'", regex=True,
        )
    safe.to_csv(path, index=False, float_format="%.12g", date_format="%Y-%m-%d")


def records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Convert a DataFrame to JSON-normalized Python record dictionaries."""
    return json.loads(frame.to_json(orient="records", date_format="iso", date_unit="s"))


def scored_awards(result: dict[str, Any], links: pd.DataFrame) -> pd.DataFrame:
    """Attach reconciled official PhilGEPS award and tender evidence to held-out awards."""
    return result["eval"].merge(
        links[["record_id", *OFFICIAL_EVIDENCE]], on="record_id", how="left", validate="one_to_one",
    )


def analyze(data_dir: Path = ROOT / "data") -> dict[str, Any]:
    """Run data reconciliation, award/tender/DPWH anomaly screens, and XAI evaluations."""
    data = build_integrated_data(data_dir)
    award = run_screen(data_dir)
    tender = run_tender_screen(data.tenders)
    dpwh_raw = pd.read_csv(data_dir / "tagum_dpwh.csv", dtype={"dpwh_contract_id": str})
    dpwh = run_dpwh_screen(dpwh_raw, data.flood_links)
    award_rows = scored_awards(award, data.award_links)
    coverage = {
        **data.counts,
        "evaluation_awards_with_official_id": int(award_rows.official_award_reference.notna().sum()),
        "evaluation_awards_with_official_tender": int(award_rows.approved_budget_php.notna().sum()),
        "award_flags_with_official_id": int((award_rows.review & award_rows.official_award_reference.notna()).sum()),
        "award_flags_with_official_tender": int((award_rows.review & award_rows.approved_budget_php.notna()).sum()),
    }
    dpwh_metrics = {
        "n_flags": int(dpwh["eval"]["review"].sum()),
        "n_extended_flags": int(dpwh["eval"]["extended_review"].sum()),
        "n_both": int((dpwh["eval"]["review"] & dpwh["eval"]["extended_review"]).sum()),
        "maximum_shap_error": float(dpwh["path_errors"].max()),
    }
    return {
        "data": data,
        "award": award,
        "tender": tender,
        "dpwh": dpwh,
        "award_rows": award_rows,
        "metrics": {
            "coverage": coverage,
            "award": evaluate(award),
            "tender": evaluate_tenders(tender),
            "dpwh": dpwh_metrics,
        },
    }


def _summarize_recourse_metrics(values: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute validity rate and mean sparsity across primary Isolation Forest flagged cases."""
    flagged_cfs = [
        row["counterfactual"]
        for row in values
        if row.get("review") and isinstance(row.get("counterfactual"), dict)
    ]
    if not flagged_cfs:
        return {"flagged_cases": 0, "valid_count": 0, "validity_rate": 0.0, "mean_sparsity": 0.0}
    valid_cfs = [cf for cf in flagged_cfs if cf.get("valid")]
    mean_sparsity = float(np.mean([cf["sparsity"] for cf in valid_cfs])) if valid_cfs else 0.0
    return {
        "flagged_cases": len(flagged_cfs),
        "valid_count": len(valid_cfs),
        "validity_rate": round(len(valid_cfs) / len(flagged_cfs), 4),
        "mean_sparsity": round(mean_sparsity, 3),
    }


def model_view(
    kind: str,
    result: dict[str, Any],
    metrics: dict[str, Any],
    rows: pd.DataFrame,
    fields: list[str],
    date_field: str,
    row_key: str,
    peer_group_col: str,
    scenario_fn: Any,
) -> dict[str, Any]:
    """Build enriched dashboard payload for a chronological anomaly screen (award or tender)."""
    test = result["views"]["Evaluation"]
    cutoff = float(result["cutoffs"]["Isolation Forest"])
    diffi = local_diffi(result["forest"], test)
    global_diffi, imb_diffi = compute_imbalance_diffi(
        result["forest"], test, outlier_mask=(rows["review"].to_numpy(dtype=bool))
    )
    feature_names = list(result["features"].values())
    feature_keys = list(result["features"].keys())
    values = records(rows[fields + ["tree_path_length"]])

    for i, record in enumerate(values):
        record[date_field] = str(record[date_field])[:10]
        record["feature_vector"] = test[i].tolist()
        record["anomaly_score"] = float(rows.iloc[i]["anomaly_score"])
        record["extended_score"] = float(rows.iloc[i]["extended_score"])
        record.update(xai_attribution_payload(
            result["effects"][i], diffi[i], result["exiffi"][i], feature_names,
            bool(record["review"]), bool(record["extended_review"]),
        ))
        record["imbalance_diffi"] = imb_diffi[i].round(7).tolist()
        record["statutory_flags"] = statutory_procurement_checks(kind, record)
        record["peer_ids"] = find_nearest_peers(
            rows,
            test,
            i,
            peer_group_col,
            str(rows.iloc[i][peer_group_col] or ""),
            row_key,
            exclude_id=str(record[row_key]),
            k=4,
        )
        if record["review"]:
            record["scenario"] = scenario_fn(rows.iloc[i], test[i], result)
        if record["review"] or record["extended_review"]:
            record["counterfactual"] = compute_counterfactual_recourse(kind, record, test[i], result)
        else:
            record["counterfactual"] = None

    values.sort(key=lambda row: (-row["anomaly_score"], row[row_key]))
    for rank, row in enumerate(values, start=1):
        row["rank"] = rank

    recourse_summary = _summarize_recourse_metrics(values)
    enriched_metrics = {**metrics, "counterfactual_recourse": recourse_summary}

    dates = pd.to_datetime(rows[date_field])
    monthly = (
        rows.groupby(dates.dt.strftime("%Y-%m"))
        .agg(scored=("review", "size"), reviews=("review", "sum"))
        .reset_index(names="month").to_dict(orient="records")
    )
    periods = result["processed"].groupby("split")[date_field].agg(rows="size", start="min", end="max")
    periods["usable_rows"] = pd.Series({name: len(frame) for name, frame in result["groups"].items()})
    periods["usable_rows"] = periods["usable_rows"].fillna(0).astype(int)
    path_c = float(path_adjustment(int(result["forest"].max_samples_)))
    surfaces = [
        compute_2d_decision_surface(result, 0, 1, grid_size=24),
        compute_2d_decision_surface(result, 0, 2, grid_size=24),
    ]

    return {
        "records": values,
        "monthly": monthly,
        "periods": records(periods.reset_index()),
        "tree_base": result["tree_base"],
        "path_c": path_c,
        "features": feature_names,
        "feature_keys": feature_keys,
        "global_diffi": global_diffi_payload(global_diffi, rows["review"].to_numpy(dtype=bool)),
        "mean_abs_shap": [round(float(v), 6) for v in np.mean(np.abs(result["effects"]), axis=0)],
        "mean_local_diffi": [round(float(v), 6) for v in np.mean(diffi, axis=0)],
        "mean_exiffi": [round(float(v), 6) for v in np.mean(result["exiffi"], axis=0)],
        "surfaces": surfaces,
        "cutoffs": result["cutoffs"],
        "metrics": enriched_metrics,
        "calibration_review_count": int((result["calibration_scores"]["Isolation Forest"] > cutoff).sum()),
    }


def _dpwh_model_view(dpwh: dict[str, Any], dpwh_metrics: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build enriched DPWH project list and DPWH model metadata for the dashboard."""
    all_rows = dpwh.get("all_rows", dpwh["eval"])
    x_all = dpwh["views"].get("All", dpwh["views"]["Evaluation"])
    positions = {str(key): i for i, key in enumerate(all_rows["dpwh_contract_id"])}
    project_records: list[dict[str, Any]] = []
    for rec in dpwh["records"]:
        item = dict(rec)
        cid = str(item["dpwh_contract_id"])
        pos = positions[cid]
        item["feature_vector"] = x_all[pos].tolist()
        item["anomaly_score"] = float(all_rows.iloc[pos]["anomaly_score"])
        item["extended_score"] = float(all_rows.iloc[pos]["extended_score"])
        item.pop("waterfall", None)
        item.pop("recourse", None)
        item.pop("statutory_checks", None)
        project_records.append(item)

    evaluation_ids = set(dpwh["eval"]["dpwh_contract_id"].astype(str))
    recourse_summary = _summarize_recourse_metrics([
        row for row in project_records if str(row["dpwh_contract_id"]) in evaluation_ids
    ])
    cutoff = float(dpwh["cutoffs"]["Isolation Forest"])
    path_c = float(path_adjustment(int(dpwh["forest"].max_samples_)))
    dpwh_periods: list[dict[str, Any]] = []
    for split_name in ("Training", "Calibration", "Evaluation"):
        grp = dpwh["groups"][split_name]
        yrs = grp["infra_year"].dropna().astype(int)
        start_yr = f"{int(yrs.min())}-01-01" if len(yrs) else "2016-01-01"
        end_yr = f"{int(yrs.max())}-12-31" if len(yrs) else "2025-12-31"
        dpwh_periods.append({
            "split": split_name,
            "rows": int(len(grp)),
            "usable_rows": int(len(grp)),
            "start": start_yr,
            "end": end_yr,
        })
    dpwh_meta = {
        "records": project_records,
        "periods": dpwh_periods,
        "features": list(dpwh["features"].values()),
        "feature_keys": list(dpwh["features"].keys()),
        "tree_base": dpwh["tree_base"],
        "path_c": path_c,
        "cutoffs": dpwh["cutoffs"],
        "global_diffi": dpwh["global_xai"]["global_diffi"],
        "mean_abs_shap": dpwh["global_xai"]["mean_abs_shap"],
        "mean_local_diffi": dpwh["global_xai"]["mean_local_diffi"],
        "mean_exiffi": dpwh["global_xai"]["mean_exiffi"],
        "surfaces": dpwh["surfaces"],
        "barangay_summary": dpwh["barangay_summary"],
        "calibration_review_count": int((dpwh["calibration_scores"]["Isolation Forest"] > cutoff).sum()),
        "metrics": {**dpwh_metrics, "counterfactual_recourse": recourse_summary},
    }
    if dpwh.get("recorded_cost_check_available") is True:
        dpwh_meta["recorded_cost_check_available"] = True
    return project_records, dpwh_meta


def snapshot_tender_policy(tender_result: dict[str, Any]) -> dict[str, Any]:
    """Bind the offline comparator to this snapshot without changing live-model rollback identity."""
    comparison = build_tender_model_comparison(tender_result)
    return {
        **comparison,
        "source_sha256": {
            name: sha256((ROOT / name).read_bytes()).hexdigest()
            for name in ("peer_tail.py", "tender_model_policy.py")
        },
    }


def dashboard_data(analysis: dict[str, Any], data_dir: Path) -> dict[str, Any]:
    """Assemble the complete canonical JSON dataset embedded into Bantay_Kontrata_Dashboard.html."""
    stats = analysis["metrics"]
    award = model_view(
        "award",
        analysis["award"],
        stats["award"],
        analysis["award_rows"],
        AWARD_EXPORT,
        "award_date",
        "record_id",
        "category",
        scenario_amount,
    )
    tender = model_view(
        "tender",
        analysis["tender"],
        stats["tender"],
        analysis["tender"]["eval"],
        TENDER_EXPORT,
        "published_date",
        "bid_reference",
        "mode_group",
        tender_window_scenario,
    )
    project_records, dpwh_meta = _dpwh_model_view(analysis["dpwh"], stats["dpwh"])
    # Avoid duplicating 336 project rows twice in JSON: dpwh_meta exposes metadata; projects holds rows
    dpwh_summary = {k: v for k, v in dpwh_meta.items() if k != "records"}
    intelligence = build_procurement_intelligence(analysis["data"], analysis["award_rows"])
    boundaries = json.loads((data_dir / "tagum_barangays.geojson").read_text(encoding="utf-8"))
    stats["award"] = award["metrics"]
    stats["tender"] = tender["metrics"]
    stats["dpwh"] = dpwh_summary["metrics"]
    return {
        "award": award,
        "tender": tender,
        "dpwh": dpwh_summary,
        "intelligence": intelligence,
        "coverage": stats["coverage"],
        "projects": project_records,
        "barangays": boundaries,
        "tender_model_comparison": snapshot_tender_policy(analysis["tender"]),
        "evidence_cases": load_evidence_cases(data_dir),
        "model_inputs": model_inputs(data_dir, ROOT),
    }


def export_ranked(rows: pd.DataFrame, fields: list[str], key: str, path: Path) -> None:
    """Write ranked evaluation records to CSV with spreadsheet formula protection."""
    ranked = rows.sort_values(["anomaly_score", key], ascending=[False, True])[fields].copy()
    ranked.insert(0, "rank", range(1, len(ranked) + 1))
    guarded_csv(ranked, path)


def _load_dashboard_shell() -> tuple[str, str]:
    """Read the two literal slots once; never interpret inserted text as template syntax."""
    template = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")
    workflow_marker, data_marker = "__REVIEW_WORKFLOW__", "__DASHBOARD_DATA__"

    def slot(marker: str) -> int:
        first = position = template.find(marker)
        count = 0
        while position != -1:
            count += 1
            position = template.find(marker, position + 1)  # Includes overlapping spellings.
        if count != 1:
            raise ValueError(f"Dashboard template must contain {marker} exactly once; found {count}.")
        return first

    w, d = slot(workflow_marker), slot(data_marker)
    w_end, d_end = w + len(workflow_marker), d + len(data_marker)
    if not (w_end <= d or d_end <= w):
        raise ValueError("Dashboard template markers must not overlap.")
    workflow = (ROOT / "review_workflow.js").read_text(encoding="utf-8")
    if w_end <= d:
        return template[:w] + workflow + template[w_end:d], template[d_end:]
    return template[:d], template[d_end:w] + workflow + template[w_end:]


_DPWH_RELEASE_AUDIT = "dpwh_release_completion_chronology_audit"
_DPWH_TARGET_AUDIT = "dpwh_release_target_chronology_audit"
_DPWH_TARGET_BINDING = "dpwh_release_target_chronology_binding"
_DPWH_TARGET_FLAG = "--include-dpwh-release-target-chronology-audit"
_DPWH_TARGET_INJECTED = "DPWH target evidence must be generated from the original and a verified source release."
_AWARD_NTP_END_AUDIT = "award_ntp_contract_end_chronology_audit"
_AWARD_NTP_END_FLAG = "--include-award-ntp-contract-end-chronology-audit"
_AWARD_NTP_END_INJECTED = "Award NTP/end evidence must be generated from the explicit verified input stage."
_AWARD_REPEATED_AUDIT = "award_repeated_fingerprint_audit"
_AWARD_REPEATED_BINDING = "award_repeated_fingerprint_binding"
_AWARD_REPEATED_FLAG = "--include-award-repeated-fingerprint-audit"
_AWARD_REPEATED_INJECTED = "Repeated Award fingerprint evidence must be generated from the explicit verified input stage."
_AWARD_REPEATED_PROVENANCE = "official/provenance.json"
_AWARD_REPEATED_OBSERVATION = "official/source_observations.jsonl"
_AWARD_REPEATED_MAX_EDITIONS = 10_000
_AWARD_REPEATED_MAX_BINDING_CHARS = 1024 * 1024


_AWARD_LINE_ITEM_BUDGET_AUDIT = "award_line_item_budget_audit"
_AWARD_LINE_ITEM_BUDGET_BINDING = "award_line_item_budget_binding"
_AWARD_LINE_ITEM_BUDGET_FLAG = "--include-award-line-item-budget-audit"
_AWARD_LINE_ITEM_BUDGET_INJECTED = "Award line-item budget evidence must be generated from the explicit verified input stage."
_AWARD_LINE_ITEM_BUDGET_PROVENANCE = "official/provenance.json"
_AWARD_LINE_ITEM_BUDGET_OBSERVATION = "official/source_observations.jsonl"
_AWARD_LINE_ITEM_BUDGET_MAX_EDITIONS = 10_000
_AWARD_LINE_ITEM_BUDGET_MAX_BINDING_CHARS = 1024 * 1024


def _award_ntp_end_mode(argv: list[str]) -> bool:
    # Distinctive malformed/abbreviated new options also use the strict parser
    # and fail closed. The older shared-prefix shorthand still means legacy NTP.
    return any(arg.startswith("--include-award-ntp-co") for arg in argv)


def _award_repeated_mode(argv: list[str]) -> bool:
    # Do not register a new private option for an older shared-prefix parser.
    # Any distinct abbreviation or malformed opt-in gets the strict parser.
    return any(arg.startswith("--include-award-r") for arg in argv)


def _award_line_item_budget_mode(argv: list[str]) -> bool:
    # Register only the distinctive prefix. Legacy shared-prefix argparse
    # behavior stays unchanged; malformed new options fail closed.
    return any(arg.startswith("--include-award-l") for arg in argv)


def _dpwh_target_mode(argv: list[str]) -> bool:
    # Register this distinct private mode only when its own prefix was used.
    # Legacy shared-prefix parsing must not change or opt into new evidence.
    return any(arg.startswith("--include-dpwh-release-t") for arg in argv)


def _private_output(
    output: Path, data_dir: Path, source_roots: tuple[str, ...], error: str,
    parent_stat: os.stat_result | None = None,
) -> tuple[Path, os.stat_result]:
    """Reserve nothing yet; never place a private report in source or repository paths."""
    from dpwh_release_completion_chronology_audit import _local_path

    try:
        parent = _local_path(output.parent, directory=True).resolve(strict=True)
        observed = parent.stat()
        if parent_stat is not None and not os.path.samestat(parent_stat, observed):
            raise ValueError
        name = output.name
        if (not name or len(name) > 200 or not name.isprintable() or name in {".", ".."}
                or name.endswith((" ", ".")) or any(c in name for c in '/\\:<>"|?*')
                or PureWindowsPath(name).is_reserved()):
            raise ValueError
        dest = parent / name
        protected = [p.resolve(strict=True) for p in (
            ROOT, _local_path(data_dir, directory=True),
            *(_local_path(root, directory=True) for root in source_roots),
        )]
        # Short DOS names and alternate drive spellings can refer to the same
        # physical directory without the same lexical prefix.
        if (any(dest.is_relative_to(p) for p in protected)
                or any(ancestor.samefile(p) for ancestor in (parent, *parent.parents) for p in protected)
                or (parent_stat is None and os.path.lexists(dest))):
            raise ValueError
        return dest, observed
    except (OSError, TypeError, ValueError, RuntimeError):
        raise ValueError(error) from None


def _dpwh_private_output(
    output: Path, data_dir: Path, source_root: str, parent_stat: os.stat_result | None = None,
) -> tuple[Path, os.stat_result]:
    return _private_output(
        output, data_dir, (source_root,),
        "Private DPWH output must be a new local directory outside the repository, data and source release.",
        parent_stat,
    )


def _award_ntp_end_private_output(
    output: Path, data_dir: Path, parent_stat: os.stat_result | None = None,
) -> tuple[Path, os.stat_result]:
    return _private_output(
        output, data_dir, (),
        "Private Award NTP/end output must be a new local directory outside the repository and data.",
        parent_stat,
    )


def _award_repeated_fingerprint_private_output(
    output: Path, data_dir: Path, parent_stat: os.stat_result | None = None,
) -> tuple[Path, os.stat_result]:
    return _private_output(
        output, data_dir, (),
        "Private repeated Award output must be a new local directory outside the repository and data.",
        parent_stat,
    )


def _award_line_item_budget_private_output(
    output: Path, data_dir: Path, parent_stat: os.stat_result | None = None,
) -> tuple[Path, os.stat_result]:
    return _private_output(
        output, data_dir, (),
        "Private Award line-item budget output must be a new local directory outside the repository and data.",
        parent_stat,
    )


def _check_dpwh_scoring_inputs(data_dir: Path, report: dict[str, Any]) -> None:
    """Match exact file bytes, not a normalized model-input digest or a project ID."""
    from dpwh_release_completion_chronology_audit import _pinned_bytes
    from release_bundle import MAX_FILE_BYTES, MAX_MANIFEST_BYTES

    try:
        release = report["release"]
        _pinned_bytes(data_dir / "provenance.json", release["provenance_sha256"], MAX_MANIFEST_BYTES)
        _pinned_bytes(data_dir / "tagum_dpwh.csv", release["projection_sha256"], MAX_FILE_BYTES)
    except (KeyError, OSError, TypeError, ValueError, RuntimeError):
        raise ValueError("DPWH scoring inputs do not match the selected release evidence.") from None


def _publish_private_artifacts(
    analysis: dict[str, Any], dataset: dict[str, Any], output: Path,
    data_dir: Path, shell: tuple[str, str], check_parent: Callable[[], None], *,
    award_ntp_end_report: dict[str, Any] | None = None,
    dpwh_target_payload: tuple[dict[str, Any], dict[str, Any]] | None = None,
    award_repeated_payload: tuple[dict[str, Any], dict[str, Any]] | None = None,
    award_line_item_budget_payload: tuple[dict[str, Any], dict[str, Any]] | None = None,
    check_inputs: Callable[[], None] | None = None,
) -> Path:
    """Build complete artifacts off-path, then exclusively claim a NEW destination."""
    check_parent()
    with tempfile.TemporaryDirectory(prefix=".bantay-private-", dir=output.parent) as work:
        completed = Path(work)
        dashboard = _publish(
            analysis, completed, data_dir, shell, dataset=dataset,
            **({"award_ntp_end_report": award_ntp_end_report} if award_ntp_end_report is not None else {}),
            **({"dpwh_target_payload": dpwh_target_payload} if dpwh_target_payload is not None else {}),
            **({"award_repeated_payload": award_repeated_payload} if award_repeated_payload is not None else {}),
            **({"award_line_item_budget_payload": award_line_item_budget_payload}
               if award_line_item_budget_payload is not None else {}),
        )
        if check_inputs is not None:
            check_inputs()
        check_parent()
        # Unlike renaming a directory onto output on POSIX, this cannot replace
        # an empty directory created by another invocation during the build.
        output.mkdir(mode=0o700, exist_ok=False)
        moved = []
        try:
            for artifact in completed.iterdir():
                dest = output / artifact.name
                artifact.rename(dest)
                moved.append(dest)
        except OSError:
            for dest in reversed(moved):
                dest.rename(completed / dest.name)
            output.rmdir()
            raise
    return output / dashboard.name


def _publish_private_dpwh_artifacts(
    analysis: dict[str, Any], dataset: dict[str, Any], output: Path,
    data_dir: Path, shell: tuple[str, str], check_parent: Callable[[], None],
) -> Path:
    return _publish_private_artifacts(analysis, dataset, output, data_dir, shell, check_parent)


def _verified_dpwh_target_report(dpwh_source: tuple[str, str, str]) -> dict[str, Any]:
    """Generate the actual local audit; never accept a precomputed report."""
    from dpwh_release_target_chronology_audit import (
        LIMITATIONS, REVIEWER_CHECK, _status_ok, audit_dpwh_release_target_chronology,
    )
    from dpwh_release_completion_chronology_audit import _object, _pinned_bytes
    from release_bundle import MANIFEST_NAME, MAX_MANIFEST_BYTES
    from tools.audit_dpwh_release_target_chronology import _report_valid

    original, source_root, source_id = dpwh_source
    try:
        report = audit_dpwh_release_target_chronology(
            original, release_root=source_root, release_id=source_id,
        )
        if not _report_valid(report, source_id, None, LIMITATIONS, REVIEWER_CHECK, _status_ok):
            raise ValueError
        # Independently match the exact manifest ID and report's raw member
        # digests and source snapshot. No second open of the original.
        manifest = _object(_pinned_bytes(
            Path(source_root) / "editions" / source_id / MANIFEST_NAME, source_id, MAX_MANIFEST_BYTES,
        ))
        release = report["release"]
        if (manifest["snapshot_id"] != release["snapshot_id"]
                or manifest["files"]["data/provenance.json"] != release["provenance_sha256"]
                or manifest["files"]["data/tagum_dpwh.csv"] != release["projection_sha256"]):
            raise ValueError
        return report
    except (KeyError, OSError, TypeError, ValueError, AttributeError, RuntimeError, OverflowError):
        raise ValueError("Cannot build the private DPWH target audit from the selected original and release.") from None


def _target_scoring_binding(
    data_dir: Path, report: dict[str, Any],
) -> tuple[dict[str, Any], frozenset[str]]:
    """Verify exact scoring copies/tuples and produce metadata-only browser binding."""
    import csv

    from dpwh_release_target_chronology_audit import FIELDS, _projection
    from dpwh_release_completion_chronology_audit import _object, _pinned_bytes, _text_sha
    from release_bundle import MAX_FILE_BYTES, MAX_MANIFEST_BYTES

    try:
        release = report["release"]
        provenance = _pinned_bytes(data_dir / "provenance.json", release["provenance_sha256"], MAX_MANIFEST_BYTES)
        projection = _pinned_bytes(data_dir / "tagum_dpwh.csv", release["projection_sha256"], MAX_FILE_BYTES)
        if _object(provenance)["dpwh"]["sha256"] != report["source"]["sha256"]:
            raise ValueError
        fields, projected = _projection(projection)
        if list(fields) != report["projection_fields"] or len(projected) != report["coverage"]["projection_rows"]:
            raise ValueError
        seen = set()
        for lead in report["leads"]:
            key = lead["dpwh_contract_id"]
            if (key in seen or key not in projected
                    or lead["raw_cells"] != dict(zip(FIELDS, projected[key]))):
                raise ValueError
            seen.add(key)
        return {
            "schema": "dpwh-release-target-chronology-binding/v1",
            "source_release_id": release["release_id"],
            "source_snapshot_id": release["snapshot_id"],
            "source_provenance_sha256": release["provenance_sha256"],
            "source_projection_sha256": release["projection_sha256"],
            "model_provenance_text_sha256": _text_sha(provenance),
            "model_projection_text_sha256": _text_sha(projection),
        }, frozenset(projected)
    except (KeyError, OSError, TypeError, ValueError, AttributeError, RuntimeError, csv.Error, OverflowError):
        raise ValueError("DPWH target scoring inputs do not match the selected release evidence.") from None


def _reject_dpwh_target_injection(dataset: dict[str, Any]) -> None:
    if _DPWH_TARGET_AUDIT in dataset or _DPWH_TARGET_BINDING in dataset:
        raise ValueError(_DPWH_TARGET_INJECTED)


def _validate_dpwh_target_dataset(
    dataset: dict[str, Any], binding: dict[str, Any], projection_ids: frozenset[str],
) -> None:
    """Bind the modern reviewer queue and model inputs without rewriting model cells."""
    from release_bundle import MODEL_INPUT_SCHEMA

    _reject_dpwh_target_injection(dataset)
    if _DPWH_RELEASE_AUDIT in dataset or _AWARD_NTP_END_AUDIT in dataset:
        raise ValueError("Private DPWH target publication cannot include other private source reports.")
    validate_dpwh_review_identities(dataset)
    try:
        projects = dataset["projects"]
        if type(projects) is not list:
            raise ValueError
        ids = set()
        for row in projects:
            key = row["dpwh_contract_id"]
            if type(row) is not dict or type(key) is not str or key in ids:
                raise ValueError
            ids.add(key)
        # Do not accept the legacy review fallback for evidence bound to the
        # modern projection. Literal title/status may have been normalized by
        # the scoring reader; they remain untouched, separate from raw evidence.
        legacy = dataset.get("dpwh")
        if (ids != projection_ids or len(projects) != len(projection_ids)
                or (not projects and isinstance(legacy, dict) and legacy.get("records"))):
            raise ValueError
        descriptor = dataset["model_inputs"]
        if (type(descriptor) is not dict or descriptor["schema"] != MODEL_INPUT_SCHEMA
                or type(descriptor["data"]) is not dict
                or descriptor["data"]["provenance.json"] != binding["model_provenance_text_sha256"]
                or descriptor["data"]["tagum_dpwh.csv"] != binding["model_projection_text_sha256"]):
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError, RuntimeError):
        raise ValueError("The modern DPWH review queue or scoring descriptor does not match the target evidence.") from None


def _publish_dpwh_target_dashboard(
    data_dir: Path, output: Path, shell: tuple[str, str], dpwh_source: tuple[str, str, str],
) -> tuple[dict[str, Any], Path]:
    supplied_output = output
    _, source_root, _ = dpwh_source
    output, parent_stat = _dpwh_private_output(supplied_output, data_dir, source_root)

    def check_output_parent() -> None:
        checked, _ = _dpwh_private_output(supplied_output, data_dir, source_root, parent_stat)
        if checked != output:
            raise ValueError("The private output parent changed; use a stable destination.")

    report = _verified_dpwh_target_report(dpwh_source)
    _check_dpwh_scoring_inputs(data_dir, report)
    with tempfile.TemporaryDirectory(prefix="bantay-dpwh-target-inputs-") as work:
        staged_data = Path(work)
        copy_release_data(data_dir, staged_data)
        binding, projection_ids = _target_scoring_binding(staged_data, report)
        analysis = analyze(staged_data)
        dataset = dashboard_data(analysis, staged_data)
        _check_dpwh_scoring_inputs(staged_data, report)
        _validate_dpwh_target_dataset(dataset, binding, projection_ids)
        dashboard = _publish_private_artifacts(
            analysis, dataset, output, staged_data, shell, check_output_parent,
            dpwh_target_payload=(report, binding),
            check_inputs=lambda: _check_dpwh_scoring_inputs(staged_data, report),
        )
    return analysis, dashboard


def _private_stage_input_pins(data_dir: Path, error: str) -> dict[str, str]:
    """Pin the exact inventory copied for scoring, not its normalized text digests."""
    import re
    import stat

    from dpwh_chronology_source_verifier import _local_argument
    from release_bundle import MAX_FILES, MAX_FILE_BYTES, SOURCE_NAMES, release_data_paths
    from tools.audit_award_ntp_chronology import _official_dir
    from tools.audit_tender_closing_clocks import _MAX_ARCHIVE, _MAX_MANIFEST, _file, _node

    try:
        # The enumerator's paths are immediate children of this root or its
        # official directory. Check both directory chains before reading files.
        official = _official_dir(_local_argument(data_dir))
        root = official.parent
        selected = set()
        # Preflight the same allowed names before is_file(): a dangling link,
        # junction or nonregular entry must not disappear from the inventory.
        for name in SOURCE_NAMES:
            path = root / name
            try:
                _node(path, stat.S_ISREG)
            except FileNotFoundError:
                continue
            selected.add(path)
        for path in official.iterdir():
            if re.fullmatch(r"[A-Za-z0-9_-]+\.(?:csv|json|jsonl)", path.name):
                _node(path, stat.S_ISREG)
                selected.add(path)
                if len(selected) > MAX_FILES:
                    raise ValueError
        paths = release_data_paths(root)
        if len(paths) > MAX_FILES or set(paths) != selected:
            raise ValueError
        pins = {}
        for path in paths:
            name = path.relative_to(root).as_posix()
            limit = min(MAX_FILE_BYTES, {
                "official/provenance.json": _MAX_MANIFEST,
                "official/source_observations.jsonl": _MAX_ARCHIVE,
            }.get(name, MAX_FILE_BYTES))
            digest, total = sha256(), 0
            with _file(path, limit) as stream:
                while block := stream.read(min(1024 * 1024, limit - total + 1)):
                    total += len(block)
                    if total > limit:
                        raise ValueError
                    digest.update(block)
            pins[name] = digest.hexdigest()
        if "official/provenance.json" not in pins:
            raise ValueError
        return pins
    except (OSError, TypeError, ValueError, RuntimeError, OverflowError):
        raise ValueError(error) from None


def _award_ntp_end_input_pins(data_dir: Path) -> dict[str, str]:
    return _private_stage_input_pins(data_dir, "Cannot pin the private Award NTP/end stage inputs.")


def _award_repeated_fingerprint_input_pins(data_dir: Path) -> dict[str, str]:
    pins = _private_stage_input_pins(data_dir, "Cannot pin the private repeated Award stage inputs.")
    if _AWARD_REPEATED_PROVENANCE not in pins or _AWARD_REPEATED_OBSERVATION not in pins:
        raise ValueError("Private repeated Award publication requires the versioned source observation archive.")
    return pins


def _award_line_item_budget_input_pins(data_dir: Path) -> dict[str, str]:
    pins = _private_stage_input_pins(data_dir, "Cannot pin the private Award line-item budget stage inputs.")
    if _AWARD_LINE_ITEM_BUDGET_PROVENANCE not in pins or _AWARD_LINE_ITEM_BUDGET_OBSERVATION not in pins:
        raise ValueError("Private Award line-item budget publication requires the versioned source observation archive.")
    return pins


def _award_ntp_end_report(data_dir: Path) -> dict[str, Any]:
    from tools.audit_award_ntp_contract_end_chronology import report

    try:
        return report(data_dir)
    except (KeyError, OSError, TypeError, ValueError, RuntimeError, OverflowError):
        raise ValueError("Cannot build the private Award NTP/end audit from this input stage.") from None


def _publish_award_ntp_end_dashboard(
    data_dir: Path, output: Path, shell: tuple[str, str],
) -> tuple[dict[str, Any], Path]:
    supplied_output = output
    output, parent_stat = _award_ntp_end_private_output(supplied_output, data_dir)

    def check_output_parent() -> None:
        checked, _ = _award_ntp_end_private_output(supplied_output, data_dir, parent_stat)
        if checked != output:
            raise ValueError("The private output parent changed; use a stable destination.")

    expected_pins = _award_ntp_end_input_pins(data_dir)
    expected_report = _award_ntp_end_report(data_dir)

    def check_pins(staged_data: Path) -> None:
        if _award_ntp_end_input_pins(staged_data) != expected_pins:
            raise ValueError("The private Award NTP/end scoring inputs changed; retry from a stable stage.")

    with tempfile.TemporaryDirectory(prefix="bantay-award-ntp-end-inputs-") as work:
        staged_data = Path(work)
        try:
            copy_release_data(data_dir, staged_data)
        except (OSError, TypeError, ValueError, RuntimeError):
            raise ValueError("Cannot stage the private Award NTP/end scoring inputs.") from None
        check_pins(staged_data)
        report = _award_ntp_end_report(staged_data)
        if report != expected_report:
            raise ValueError("The private Award NTP/end source audit changed while staging.")
        analysis = analyze(staged_data)
        dataset = dashboard_data(analysis, staged_data)
        check_pins(staged_data)
        if _AWARD_NTP_END_AUDIT in dataset:
            raise ValueError(_AWARD_NTP_END_INJECTED)
        dashboard = _publish_private_artifacts(
            analysis, dataset, output, staged_data, shell, check_output_parent,
            award_ntp_end_report=report, check_inputs=lambda: check_pins(staged_data),
        )
    return analysis, dashboard


def _award_repeated_fingerprint_report(data_dir: Path) -> dict[str, Any]:
    try:
        from tools.audit_award_repeated_fingerprints import report

        checked = report(data_dir)
        # The standalone CLI may report valid legacy archive absence, but a
        # private source-bound dashboard needs the exact versioned archive.
        if type(checked) is not dict or checked.get("coverage") is None or "reason" in checked:
            raise ValueError
        return checked
    except (KeyError, OSError, TypeError, ValueError, RuntimeError, OverflowError, AttributeError, ImportError):
        raise ValueError("Cannot build the private repeated Award audit from this input stage.") from None


def _award_repeated_text_pin(path: Path, expected: str) -> str:
    """Hash raw and universal-newline UTF-8 text in ONE bounded archive capture."""
    import codecs
    import io

    from tools.audit_tender_closing_clocks import _MAX_ARCHIVE, _file

    raw, text, total = sha256(), sha256(), 0
    decoder = io.IncrementalNewlineDecoder(codecs.getincrementaldecoder("utf-8")("strict"), True)
    with _file(path, _MAX_ARCHIVE) as stream:
        while block := stream.read(min(1024 * 1024, _MAX_ARCHIVE - total + 1)):
            total += len(block)
            if total > _MAX_ARCHIVE:
                raise ValueError("Source observation archive exceeds read limit.")
            raw.update(block)
            text.update(decoder.decode(block).encode("utf-8"))
        text.update(decoder.decode(b"", final=True).encode("utf-8"))
    if raw.hexdigest() != expected:
        raise ValueError("The private repeated Award source archive changed.")
    return text.hexdigest()


def _award_repeated_fingerprint_binding(
    data_dir: Path, report: dict[str, Any], pins: dict[str, str],
) -> dict[str, Any]:
    """Bind the exact copied stage to the model's text hashes and minimal edition metadata."""
    from award_publication_chronology_audit import _editions
    from award_repeated_fingerprint_audit import LIMITATIONS, REVIEWER_CHECK
    from dpwh_chronology_source_verifier import _local_argument
    from refresh_official import COLUMNS
    from release_bundle import is_digest
    from source_observations import OBSERVATIONS_FILE, parse_evidence_object
    from tender_closing_clock_audit import _DECODED
    from tools.audit_award_ntp_chronology import _official_dir
    from tools.audit_award_repeated_fingerprints import _report_valid
    from tools.audit_tender_closing_clocks import _MAX_MANIFEST, _file

    try:
        official = _official_dir(_local_argument(data_dir))
        raw_provenance_pin = pins[_AWARD_REPEATED_PROVENANCE]
        raw_observation_pin = pins[_AWARD_REPEATED_OBSERVATION]
        if not is_digest(raw_provenance_pin) or not is_digest(raw_observation_pin):
            raise ValueError
        with _file(official / "provenance.json", _MAX_MANIFEST) as stream:
            raw = stream.read(_MAX_MANIFEST + 1)
            if len(raw) > _MAX_MANIFEST or sha256(raw).hexdigest() != raw_provenance_pin:
                raise ValueError
        decoded = raw.decode("utf-8")
        manifest = parse_evidence_object(decoded)
        files = manifest["files"]
        if (type(manifest.get("evidence_schema_version")) is not int
                or manifest["evidence_schema_version"] != 1 or type(files) is not list
                or not 1 <= len(files) <= _AWARD_REPEATED_MAX_EDITIONS
                or type(report) is not dict or set(report) != {
                    "schema_version", "status", "coverage", "leads", "reviewer_check", "limitations",
                } or report["reviewer_check"] != REVIEWER_CHECK or report["limitations"] != LIMITATIONS
                or not _report_valid({k: report[k] for k in ("schema_version", "status", "coverage", "leads")}, files)):
            raise ValueError
        indexed, _, _ = _editions(files)
        editions = []
        for entry in sorted(files, key=lambda e: (e["release"], e["source_sha256"])):
            release, digest = entry["release"], entry["source_sha256"]
            retained, origin, stamp, national = indexed[(release, digest)]
            # Legacy metadata cannot attest decoded headers or import time.
            width = entry.get("raw_field_count") if origin == _DECODED else None
            omitted = entry.get("unavailable_optional_fields") if origin == _DECODED else None
            # Browser ordinals are decimal strings, but these counters must
            # be represented losslessly as integers in the embedded JSON.
            if (not 0 <= retained <= 2**53 - 1
                    or (national is not None and not retained <= national <= 2**53 - 1)
                    or (width is not None and not 1 <= width <= 2**53 - 1)):
                raise ValueError
            editions.append({
                "release": release, "source_sha256": digest, "value_origin": origin,
                "retained_rows": retained, "national_records": national, "raw_field_count": width,
                "unavailable_optional_fields": (
                    [k for k in COLUMNS.values() if k in omitted] if omitted is not None else None
                ),
                "observed_at": stamp if origin == _DECODED else None,
            })
        binding = {
            "schema": "award-repeated-fingerprint-binding/v1",
            "provenance_sha256": raw_provenance_pin,
            "observation_sha256": raw_observation_pin,
            "model_provenance_text_sha256": sha256(
                decoded.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
            ).hexdigest(),
            "model_observation_text_sha256": _award_repeated_text_pin(
                official / OBSERVATIONS_FILE, raw_observation_pin,
            ),
            "editions": editions,
        }
        if len(json.dumps(binding, ensure_ascii=True, allow_nan=False, separators=(",", ":"))) > _AWARD_REPEATED_MAX_BINDING_CHARS:
            raise ValueError
        return binding
    except (KeyError, OSError, TypeError, ValueError, RuntimeError, OverflowError, AttributeError, ImportError):
        raise ValueError("Cannot bind the private repeated Award audit to this versioned stage.") from None


def _reject_award_repeated_injection(dataset: dict[str, Any]) -> None:
    if _AWARD_REPEATED_AUDIT in dataset or _AWARD_REPEATED_BINDING in dataset:
        raise ValueError(_AWARD_REPEATED_INJECTED)


def _reject_award_repeated_other_reports(dataset: dict[str, Any]) -> None:
    # Exclusive only in the new direct mode. Do not reinterpret the existing
    # optional-report paths or their older combinations.
    if any(isinstance(k, str) and (k.endswith(("_audit", "_binding")) or k == "award_status_context")
           for k in dataset):
        raise ValueError("Private repeated Award publication cannot include other source reports.")


def _validate_award_repeated_fingerprint_dataset(
    dataset: dict[str, Any], binding: dict[str, Any], pins: dict[str, str],
) -> None:
    from release_bundle import MODEL_INPUT_SCHEMA, MODEL_SOURCES, is_digest

    _reject_award_repeated_injection(dataset)
    _reject_award_repeated_other_reports(dataset)
    # The model's Award/Tender tables need not contain every source Award.
    # This is a source-group diagnostic, not a new scored case or a linkage.
    validate_dpwh_review_identities(dataset)
    try:
        descriptor = dataset["model_inputs"]
        if (type(descriptor) is not dict or set(descriptor) != {"schema", "data", "scoring_code"}
                or descriptor["schema"] != MODEL_INPUT_SCHEMA or type(descriptor["data"]) is not dict
                or set(descriptor["data"]) != set(pins)
                or not all(is_digest(v) for v in descriptor["data"].values())
                or descriptor["data"][_AWARD_REPEATED_PROVENANCE] != binding["model_provenance_text_sha256"]
                or descriptor["data"][_AWARD_REPEATED_OBSERVATION] != binding["model_observation_text_sha256"]
                or type(descriptor["scoring_code"]) is not dict
                or set(descriptor["scoring_code"]) != set(MODEL_SOURCES)
                or not all(is_digest(v) for v in descriptor["scoring_code"].values())):
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError, RuntimeError):
        raise ValueError("The scoring descriptor does not match the private repeated Award source evidence.") from None


def _publish_award_repeated_fingerprint_dashboard(
    data_dir: Path, output: Path, shell: tuple[str, str],
) -> tuple[dict[str, Any], Path]:
    supplied_output = output
    output, parent_stat = _award_repeated_fingerprint_private_output(supplied_output, data_dir)

    def check_output_parent() -> None:
        checked, _ = _award_repeated_fingerprint_private_output(supplied_output, data_dir, parent_stat)
        if checked != output:
            raise ValueError("The private output parent changed; use a stable destination.")

    expected_pins = _award_repeated_fingerprint_input_pins(data_dir)
    expected_report = _award_repeated_fingerprint_report(data_dir)

    def check_pins(staged_data: Path) -> None:
        if _award_repeated_fingerprint_input_pins(staged_data) != expected_pins:
            raise ValueError("The private repeated Award scoring inputs changed; retry from a stable stage.")

    with tempfile.TemporaryDirectory(prefix="bantay-award-repeated-inputs-") as work:
        staged_data = Path(work)
        try:
            copy_release_data(data_dir, staged_data)
        except (OSError, TypeError, ValueError, RuntimeError):
            raise ValueError("Cannot stage the private repeated Award scoring inputs.") from None
        check_pins(staged_data)
        report = _award_repeated_fingerprint_report(staged_data)
        if report != expected_report:
            raise ValueError("The private repeated Award source audit changed while staging.")
        binding = _award_repeated_fingerprint_binding(staged_data, report, expected_pins)
        # Recheck after evidence reads as well as immediately after copying,
        # so the first fit cannot start on a persistently changed input.
        check_pins(staged_data)
        analysis = analyze(staged_data)
        dataset = dashboard_data(analysis, staged_data)
        check_pins(staged_data)
        _validate_award_repeated_fingerprint_dataset(dataset, binding, expected_pins)
        dashboard = _publish_private_artifacts(
            analysis, dataset, output, staged_data, shell, check_output_parent,
            award_repeated_payload=(report, binding), check_inputs=lambda: check_pins(staged_data),
        )
    return analysis, dashboard


def _award_line_item_budget_report(data_dir: Path) -> dict[str, Any]:
    try:
        from tools.audit_award_line_item_budgets import report

        checked = report(data_dir)
        # The standalone CLI may report valid legacy archive absence, but a
        # private source-bound dashboard needs the exact versioned archive.
        if type(checked) is not dict or checked.get("coverage") is None or "reason" in checked:
            raise ValueError
        return checked
    except (KeyError, OSError, TypeError, ValueError, RuntimeError, OverflowError, AttributeError, ImportError, MemoryError):
        raise ValueError("Cannot build the private Award line-item budget audit from this input stage.") from None


def _award_line_item_budget_binding(
    data_dir: Path, report: dict[str, Any], pins: dict[str, str],
) -> dict[str, Any]:
    """Bind the exact copied stage to the model's text hashes and minimal edition metadata."""
    from award_publication_chronology_audit import _editions
    from award_line_item_budget_audit import LIMITATIONS, REVIEWER_CHECK
    from dpwh_chronology_source_verifier import _local_argument
    from refresh_official import COLUMNS
    from release_bundle import is_digest
    from source_observations import OBSERVATIONS_FILE, parse_evidence_object
    from tender_closing_clock_audit import _DECODED
    from tools.audit_award_ntp_chronology import _official_dir
    from tools.audit_award_line_item_budgets import _report_valid
    from tools.audit_tender_closing_clocks import _MAX_MANIFEST, _file

    try:
        official = _official_dir(_local_argument(data_dir))
        raw_provenance_pin = pins[_AWARD_LINE_ITEM_BUDGET_PROVENANCE]
        raw_observation_pin = pins[_AWARD_LINE_ITEM_BUDGET_OBSERVATION]
        if not is_digest(raw_provenance_pin) or not is_digest(raw_observation_pin):
            raise ValueError
        with _file(official / "provenance.json", _MAX_MANIFEST) as stream:
            raw = stream.read(_MAX_MANIFEST + 1)
            if len(raw) > _MAX_MANIFEST or sha256(raw).hexdigest() != raw_provenance_pin:
                raise ValueError
        decoded = raw.decode("utf-8")
        manifest = parse_evidence_object(decoded)
        files = manifest["files"]
        if (type(manifest.get("evidence_schema_version")) is not int
                or manifest["evidence_schema_version"] != 1 or type(files) is not list
                or not 1 <= len(files) <= _AWARD_LINE_ITEM_BUDGET_MAX_EDITIONS
                or type(report) is not dict or set(report) != {
                    "schema_version", "status", "coverage", "leads", "reviewer_check", "limitations",
                } or report["reviewer_check"] != REVIEWER_CHECK or report["limitations"] != LIMITATIONS
                or not _report_valid({k: report[k] for k in ("schema_version", "status", "coverage", "leads")}, files)):
            raise ValueError
        indexed, _, _ = _editions(files)
        editions = []
        for entry in sorted(files, key=lambda e: (e["release"], e["source_sha256"])):
            release, digest = entry["release"], entry["source_sha256"]
            retained, origin, stamp, national = indexed[(release, digest)]
            # Legacy metadata cannot attest decoded headers or import time.
            width = entry.get("raw_field_count") if origin == _DECODED else None
            omitted = entry.get("unavailable_optional_fields") if origin == _DECODED else None
            # Browser ordinals are decimal strings, but these counters must
            # be represented losslessly as integers in the embedded JSON.
            if (not 0 <= retained <= 2**53 - 1
                    or (national is not None and not retained <= national <= 2**53 - 1)
                    or (width is not None and not 1 <= width <= 2**53 - 1)):
                raise ValueError
            editions.append({
                "release": release, "source_sha256": digest, "value_origin": origin,
                "retained_rows": retained, "national_records": national, "raw_field_count": width,
                "unavailable_optional_fields": (
                    [k for k in COLUMNS.values() if k in omitted] if omitted is not None else None
                ),
                "observed_at": stamp if origin == _DECODED else None,
            })
        binding = {
            "schema": "award-line-item-budget-binding/v1",
            "provenance_sha256": raw_provenance_pin,
            "observation_sha256": raw_observation_pin,
            "model_provenance_text_sha256": sha256(
                decoded.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
            ).hexdigest(),
            "model_observation_text_sha256": _award_repeated_text_pin(
                official / OBSERVATIONS_FILE, raw_observation_pin,
            ),
            "editions": editions,
        }
        if len(json.dumps(binding, ensure_ascii=True, allow_nan=False, separators=(",", ":"))) > _AWARD_LINE_ITEM_BUDGET_MAX_BINDING_CHARS:
            raise ValueError
        return binding
    except (KeyError, OSError, TypeError, ValueError, RuntimeError, OverflowError, AttributeError, ImportError, MemoryError):
        raise ValueError("Cannot bind the private Award line-item budget audit to this versioned stage.") from None


def _reject_award_line_item_budget_injection(dataset: dict[str, Any]) -> None:
    if _AWARD_LINE_ITEM_BUDGET_AUDIT in dataset or _AWARD_LINE_ITEM_BUDGET_BINDING in dataset:
        raise ValueError(_AWARD_LINE_ITEM_BUDGET_INJECTED)


def _reject_award_line_item_budget_other_reports(dataset: dict[str, Any]) -> None:
    # Exclusive only in the new direct mode. Do not reinterpret the existing
    # optional-report paths or their older combinations.
    if any(isinstance(k, str) and (k.endswith(("_audit", "_binding")) or k == "award_status_context")
           for k in dataset):
        raise ValueError("Private Award line-item budget publication cannot include other source reports.")


def _validate_award_line_item_budget_dataset(
    dataset: dict[str, Any], binding: dict[str, Any], pins: dict[str, str],
) -> None:
    from release_bundle import MODEL_INPUT_SCHEMA, MODEL_SOURCES, is_digest

    _reject_award_line_item_budget_injection(dataset)
    _reject_award_line_item_budget_other_reports(dataset)
    # The model's Award/Tender tables need not contain every source Award.
    # This is a source-role diagnostic, not a new scored case or a linkage.
    validate_dpwh_review_identities(dataset)
    try:
        descriptor = dataset["model_inputs"]
        if (type(descriptor) is not dict or set(descriptor) != {"schema", "data", "scoring_code"}
                or descriptor["schema"] != MODEL_INPUT_SCHEMA or type(descriptor["data"]) is not dict
                or set(descriptor["data"]) != set(pins)
                or not all(is_digest(v) for v in descriptor["data"].values())
                or descriptor["data"][_AWARD_LINE_ITEM_BUDGET_PROVENANCE] != binding["model_provenance_text_sha256"]
                or descriptor["data"][_AWARD_LINE_ITEM_BUDGET_OBSERVATION] != binding["model_observation_text_sha256"]
                or type(descriptor["scoring_code"]) is not dict
                or set(descriptor["scoring_code"]) != set(MODEL_SOURCES)
                or not all(is_digest(v) for v in descriptor["scoring_code"].values())):
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError, RuntimeError):
        raise ValueError("The scoring descriptor does not match the private Award line-item budget source evidence.") from None


def _publish_award_line_item_budget_dashboard(
    data_dir: Path, output: Path, shell: tuple[str, str],
) -> tuple[dict[str, Any], Path]:
    supplied_output = output
    output, parent_stat = _award_line_item_budget_private_output(supplied_output, data_dir)

    def check_output_parent() -> None:
        checked, _ = _award_line_item_budget_private_output(supplied_output, data_dir, parent_stat)
        if checked != output:
            raise ValueError("The private output parent changed; use a stable destination.")

    expected_pins = _award_line_item_budget_input_pins(data_dir)
    expected_report = _award_line_item_budget_report(data_dir)

    def check_pins(staged_data: Path) -> None:
        if _award_line_item_budget_input_pins(staged_data) != expected_pins:
            raise ValueError("The private Award line-item budget scoring inputs changed; retry from a stable stage.")

    with tempfile.TemporaryDirectory(prefix="bantay-award-line-item-budget-inputs-") as work:
        staged_data = Path(work)
        try:
            copy_release_data(data_dir, staged_data)
        except (OSError, TypeError, ValueError, RuntimeError):
            raise ValueError("Cannot stage the private Award line-item budget scoring inputs.") from None
        check_pins(staged_data)
        report = _award_line_item_budget_report(staged_data)
        if report != expected_report:
            raise ValueError("The private Award line-item budget source audit changed while staging.")
        binding = _award_line_item_budget_binding(staged_data, report, expected_pins)
        # Recheck after evidence reads as well as immediately after copying,
        # so the first fit cannot start on a persistently changed input.
        check_pins(staged_data)
        analysis = analyze(staged_data)
        dataset = dashboard_data(analysis, staged_data)
        check_pins(staged_data)
        _validate_award_line_item_budget_dataset(dataset, binding, expected_pins)
        # The independent source hashes are necessary but not sufficient to
        # trust the entire emitted scoring descriptor. Recompute the live
        # normalized input and code identities on the same checked copy.
        if dataset["model_inputs"] != model_inputs(staged_data, ROOT):
            raise ValueError("The scoring descriptor does not describe the frozen private Award line-item budget inputs.")
        check_pins(staged_data)
        dashboard = _publish_private_artifacts(
            analysis, dataset, output, staged_data, shell, check_output_parent,
            award_line_item_budget_payload=(report, binding), check_inputs=lambda: check_pins(staged_data),
        )
    return analysis, dashboard


def publish(
    analysis: dict[str, Any], output: Path, data_dir: Path = ROOT / "data", *,
    dataset: dict[str, Any] | None = None,
) -> Path:
    """Render Bantay_Kontrata_Dashboard.html, ranked CSV tables, crosswalks, and validation.json."""
    if dataset is not None and _DPWH_RELEASE_AUDIT in dataset:
        raise ValueError("DPWH release evidence must be generated from the original and a verified release.")
    if dataset is not None and _AWARD_NTP_END_AUDIT in dataset:
        raise ValueError(_AWARD_NTP_END_INJECTED)
    if dataset is not None:
        _reject_dpwh_target_injection(dataset)
        _reject_award_repeated_injection(dataset)
        _reject_award_line_item_budget_injection(dataset)
    return _publish(analysis, output, data_dir, _load_dashboard_shell(), dataset=dataset)


def _publish(
    analysis: dict[str, Any], output: Path, data_dir: Path, shell: tuple[str, str], *,
    dataset: dict[str, Any] | None = None, award_ntp_end_report: dict[str, Any] | None = None,
    dpwh_target_payload: tuple[dict[str, Any], dict[str, Any]] | None = None,
    award_repeated_payload: tuple[dict[str, Any], dict[str, Any]] | None = None,
    award_line_item_budget_payload: tuple[dict[str, Any], dict[str, Any]] | None = None,
) -> Path:
    data = dict(dataset) if dataset is not None else dashboard_data(analysis, data_dir)
    _reject_dpwh_target_injection(data)
    _reject_award_repeated_injection(data)
    _reject_award_line_item_budget_injection(data)
    if award_line_item_budget_payload is not None:
        if award_ntp_end_report is not None or dpwh_target_payload is not None or award_repeated_payload is not None:
            raise ValueError("Private Award line-item budget publication cannot include other source reports.")
        _reject_award_line_item_budget_other_reports(data)
        data[_AWARD_LINE_ITEM_BUDGET_AUDIT], data[_AWARD_LINE_ITEM_BUDGET_BINDING] = award_line_item_budget_payload
    if award_repeated_payload is not None:
        if award_ntp_end_report is not None or dpwh_target_payload is not None:
            raise ValueError("Private repeated Award publication cannot include other source reports.")
        _reject_award_repeated_other_reports(data)
        data[_AWARD_REPEATED_AUDIT], data[_AWARD_REPEATED_BINDING] = award_repeated_payload
    if dpwh_target_payload is not None:
        if award_ntp_end_report is not None or _DPWH_RELEASE_AUDIT in data or _AWARD_NTP_END_AUDIT in data:
            raise ValueError("Private DPWH target publication cannot include other private source reports.")
        data[_DPWH_TARGET_AUDIT], data[_DPWH_TARGET_BINDING] = dpwh_target_payload
    if _AWARD_NTP_END_AUDIT in data:
        raise ValueError(_AWARD_NTP_END_INJECTED)
    if award_ntp_end_report is not None:
        data[_AWARD_NTP_END_AUDIT] = award_ntp_end_report
    # A duplicate DPWH review identity could attach notes to the wrong record.
    # Reject it before deriving an identity or touching any output artifacts.
    validate_dpwh_review_identities(data)
    snapshot_bytes = json.dumps(
        data, ensure_ascii=True, allow_nan=False, separators=(",", ":"), sort_keys=True,
    ).encode("utf-8")
    data["snapshot_id"] = sha256(snapshot_bytes).hexdigest()
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    output.mkdir(exist_ok=True, parents=True)
    dashboard = output / "Bantay_Kontrata_Dashboard.html"
    html = payload.replace("<", r"\u003c").join(shell)
    dashboard.write_text(html, encoding="utf-8")
    export_ranked(analysis["award_rows"], AWARD_EXPORT, "record_id", output / "tagum_2025_ranked_awards.csv")
    tender_rows = analysis["tender"]["eval"]
    tender_years = pd.to_datetime(tender_rows.published_date).dt.year
    first, last = tender_years.min(), tender_years.max()
    period = str(first) if first == last else f"{first}-{last}"
    export_ranked(
        tender_rows, TENDER_EXPORT, "bid_reference", output / f"tagum_{period}_ranked_tenders.csv",
    )
    integrated = analysis["data"]
    for file, frame in [
        ("tagum_award_register.csv", integrated.award_register),
        ("tagum_award_links.csv", integrated.award_links),
        ("tagum_possible_award_overlaps.csv", integrated.unresolved_links),
    ]:
        guarded_csv(frame, output / file)
    (output / "validation.json").write_text(
        json.dumps({**analysis["metrics"], "snapshot_id": data["snapshot_id"]}, indent=2, ensure_ascii=False)
        + "\n", encoding="utf-8",
    )
    return dashboard


def _audit_reports(
    data_dir: Path, *, clocks: bool, dates: bool, periods: bool = False, amounts: bool = False,
    notice_order: bool = False, award_chronology: bool = False, award_budget: bool = False,
    bid_reference: bool = False, award_status: bool = False, amount_conflicts: bool = False,
    awardee_name_conflicts: bool = False, ntp_chronology: bool = False, procurement_modes: bool = False,
    publication_chronology: bool = False, line_item_quantities: bool = False, line_item_budgets: bool = False,
    line_item_notice_budgets: bool = False,
) -> dict[str, Any]:
    """Compute only the requested reports, from validated evidence on this stage."""
    if line_item_notice_budgets:
        import unicodedata
        if unicodedata.unidata_version != "15.0.0":
            raise ValueError("Tender item-versus-notice budget publication requires Unicode 15.0.0 (pinned Python 3.12).")
    if line_item_budgets:
        import unicodedata
        if unicodedata.unidata_version != "15.0.0":
            raise ValueError("Tender line-item budget publication requires Unicode 15.0.0 (pinned Python 3.12).")
    if line_item_quantities:
        import unicodedata
        if unicodedata.unidata_version != "15.0.0":
            raise ValueError("Tender line-item quantity publication requires Unicode 15.0.0 (pinned Python 3.12).")
    if procurement_modes:
        import unicodedata
        if unicodedata.unidata_version != "15.0.0":
            raise ValueError("Tender procurement-mode publication requires Unicode 15.0.0 (pinned Python 3.12).")
    if awardee_name_conflicts:
        import unicodedata
        # The browser validates the same recorded names against these Unicode rules.
        if unicodedata.unidata_version != "15.0.0":
            raise ValueError("Awardee-name dashboard publication requires Unicode 15.0.0 (pinned Python 3.12).")
    reports = {}
    try:
        if clocks:
            from tools.audit_tender_closing_clocks import report as clock_report
            reports["tender_closing_clock_audit"] = clock_report(data_dir)
        if dates:
            from tools.audit_tender_closing_dates import report as date_report
            reports["tender_closing_date_audit"] = date_report(data_dir)
        if periods:
            from tools.audit_award_contract_periods import report as period_report
            reports["award_contract_period_audit"] = period_report(data_dir)
        if amounts:
            from tools.audit_source_amount_syntax import report as amount_report
            reports["source_amount_syntax_audit"] = amount_report(data_dir)
        if amount_conflicts:
            from tools.audit_source_amount_conflicts import report as conflict_report
            reports["source_amount_conflict_audit"] = conflict_report(data_dir)
        if awardee_name_conflicts:
            from tools.audit_awardee_name_conflicts import report as awardee_report
            reports["awardee_name_conflict_audit"] = awardee_report(data_dir)
        if procurement_modes:
            from tools.audit_tender_procurement_modes import report as mode_report
            reports["tender_procurement_mode_audit"] = mode_report(data_dir)
        if line_item_quantities:
            from tools.audit_tender_line_item_quantities import report as quantity_report
            reports["tender_line_item_quantity_audit"] = quantity_report(data_dir)
        if line_item_budgets:
            from tools.audit_tender_line_item_budgets import report as line_budget_report
            reports["tender_line_item_budget_audit"] = line_budget_report(data_dir)
        if line_item_notice_budgets:
            from tools.audit_tender_line_item_notice_budgets import report as item_notice_budget_report
            reports["tender_line_item_notice_budget_audit"] = item_notice_budget_report(data_dir)
        if ntp_chronology:
            from tools.audit_award_ntp_chronology import report as ntp_report
            reports["award_ntp_chronology_audit"] = ntp_report(data_dir)
        if publication_chronology:
            from tools.audit_award_publication_chronology import report as publication_report
            reports["award_publication_chronology_audit"] = publication_report(data_dir)
        if notice_order:
            from tools.audit_tender_notice_order import report as notice_order_report
            reports["tender_notice_order_audit"] = notice_order_report(data_dir)
        if award_chronology:
            from tools.audit_award_tender_chronology import report as award_chronology_report
            reports["award_tender_chronology_audit"] = award_chronology_report(data_dir)
        if award_budget:
            from tools.audit_award_notice_budget import report as award_budget_report
            reports["award_notice_budget_audit"] = award_budget_report(data_dir)
        if bid_reference:
            from tools.audit_award_bid_references import report as bid_reference_report
            reports["award_bid_reference_audit"] = bid_reference_report(data_dir)
        if award_status:
            from tools.audit_award_status_context import report as status_context
            reports["award_status_context"] = status_context(data_dir)
    except (KeyError, OSError, TypeError, ValueError, OverflowError, RecursionError):
        raise ValueError("Cannot build the requested source audit from this input stage.") from None
    return reports


def _analyze_dashboard_copy(
    staged_data: Path, expected_reports: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    # Recompute on the private scoring input copy; never merge a separate report file.
    reports = _audit_reports(staged_data, clocks="tender_closing_clock_audit" in expected_reports,
                             dates="tender_closing_date_audit" in expected_reports,
                             periods="award_contract_period_audit" in expected_reports,
                             amounts="source_amount_syntax_audit" in expected_reports,
                             amount_conflicts="source_amount_conflict_audit" in expected_reports,
                             awardee_name_conflicts="awardee_name_conflict_audit" in expected_reports,
                             procurement_modes="tender_procurement_mode_audit" in expected_reports,
                             line_item_quantities="tender_line_item_quantity_audit" in expected_reports,
                             line_item_budgets="tender_line_item_budget_audit" in expected_reports,
                             line_item_notice_budgets="tender_line_item_notice_budget_audit" in expected_reports,
                             ntp_chronology="award_ntp_chronology_audit" in expected_reports,
                             publication_chronology="award_publication_chronology_audit" in expected_reports,
                             notice_order="tender_notice_order_audit" in expected_reports,
                             award_chronology="award_tender_chronology_audit" in expected_reports,
                             award_budget="award_notice_budget_audit" in expected_reports,
                             bid_reference="award_bid_reference_audit" in expected_reports,
                             award_status="award_status_context" in expected_reports)
    if reports != expected_reports:
        raise ValueError("The source audit evidence changed while staging; retry from a stable stage.")
    analysis = analyze(staged_data)
    dataset = dashboard_data(analysis, staged_data)
    dataset.update(reports)
    return analysis, dataset


def _publish_audited_dashboard(
    data_dir: Path, output: Path, shell: tuple[str, str], *, clocks: bool, dates: bool,
    periods: bool = False, amounts: bool = False, notice_order: bool = False,
    award_chronology: bool = False, award_budget: bool = False, bid_reference: bool = False,
    award_status: bool = False, amount_conflicts: bool = False,
    awardee_name_conflicts: bool = False, ntp_chronology: bool = False, procurement_modes: bool = False,
    publication_chronology: bool = False, line_item_quantities: bool = False, line_item_budgets: bool = False,
    line_item_notice_budgets: bool = False,
    dpwh_source: tuple[str, str, str] | None = None,
) -> tuple[dict[str, Any], Path]:
    dpwh_report = None
    if dpwh_source is not None:
        from dpwh_release_completion_chronology_audit import audit_dpwh_release_completion_chronology

        original, source_root, source_id = dpwh_source
        supplied_output = output
        output, parent_stat = _dpwh_private_output(supplied_output, data_dir, source_root)

        def check_output_parent() -> None:
            checked, _ = _dpwh_private_output(supplied_output, data_dir, source_root, parent_stat)
            if checked != output:
                raise ValueError("The private output parent changed; use a stable destination.")

        dpwh_report = audit_dpwh_release_completion_chronology(
            original, release_root=source_root, release_id=source_id,
        )
        _check_dpwh_scoring_inputs(data_dir, dpwh_report)
    # Retain the readers' path guards before copying files for fit and publication.
    expected_reports = _audit_reports(data_dir, clocks=clocks, dates=dates, periods=periods,
                                      amounts=amounts, amount_conflicts=amount_conflicts, notice_order=notice_order,
                                      procurement_modes=procurement_modes,
                                      line_item_quantities=line_item_quantities,
                                      line_item_budgets=line_item_budgets,
                                      line_item_notice_budgets=line_item_notice_budgets,
                                      awardee_name_conflicts=awardee_name_conflicts, ntp_chronology=ntp_chronology,
                                      publication_chronology=publication_chronology,
                                      award_chronology=award_chronology, award_budget=award_budget,
                                      bid_reference=bid_reference, award_status=award_status)
    with tempfile.TemporaryDirectory(prefix="bantay-audit-inputs-") as work:
        staged_data = Path(work)
        copy_release_data(data_dir, staged_data)
        if dpwh_report is not None:
            # Rebind on the private scoring copy BEFORE fitting. The source
            # report used frozen original bytes; no separate JSON is accepted.
            _check_dpwh_scoring_inputs(staged_data, dpwh_report)
        analysis, dataset = _analyze_dashboard_copy(staged_data, expected_reports)
        if dpwh_report is None:
            dashboard = _publish(analysis, output, staged_data, shell, dataset=dataset)
        else:
            _check_dpwh_scoring_inputs(staged_data, dpwh_report)
            dataset[_DPWH_RELEASE_AUDIT] = dpwh_report
            dashboard = _publish_private_dpwh_artifacts(analysis, dataset, output, staged_data, shell, check_output_parent)
    return analysis, dashboard


def publish_release(
    data_dir: Path, release_root: Path, *, activate: bool = False,
    include_tender_clock_audit: bool = False, include_tender_closing_date_audit: bool = False,
    include_award_contract_period_audit: bool = False, include_source_amount_syntax_audit: bool = False,
    include_tender_notice_order_audit: bool = False, include_award_tender_chronology_audit: bool = False,
    include_award_notice_budget_audit: bool = False, include_award_bid_reference_audit: bool = False,
    include_award_status_context: bool = False, include_source_amount_conflict_audit: bool = False,
    include_tender_procurement_mode_audit: bool = False,
    include_tender_line_item_quantity_audit: bool = False,
    include_tender_line_item_budget_audit: bool = False,
    include_tender_line_item_notice_budget_audit: bool = False,
    include_awardee_name_conflict_audit: bool = False, include_award_ntp_chronology_audit: bool = False,
    include_award_publication_chronology_audit: bool = False,
) -> tuple[str, Path]:
    """Compile and verify a whole edition on staged inputs; activate only if requested."""
    shell = _load_dashboard_shell()
    expected_reports = _audit_reports(data_dir, clocks=include_tender_clock_audit,
                                      dates=include_tender_closing_date_audit, periods=include_award_contract_period_audit,
                                      amounts=include_source_amount_syntax_audit,
                                      amount_conflicts=include_source_amount_conflict_audit,
                                      awardee_name_conflicts=include_awardee_name_conflict_audit,
                                      procurement_modes=include_tender_procurement_mode_audit,
                                      line_item_quantities=include_tender_line_item_quantity_audit,
                                      line_item_budgets=include_tender_line_item_budget_audit,
                                      line_item_notice_budgets=include_tender_line_item_notice_budget_audit,
                                      ntp_chronology=include_award_ntp_chronology_audit,
                                      publication_chronology=include_award_publication_chronology_audit,
                                      notice_order=include_tender_notice_order_audit,
                                      award_chronology=include_award_tender_chronology_audit,
                                      award_budget=include_award_notice_budget_audit,
                                      bid_reference=include_award_bid_reference_audit,
                                      award_status=include_award_status_context)
    release_root.mkdir(parents=True, exist_ok=True)
    # Use a same-filesystem temporary directory for the final atomic rename.
    with tempfile.TemporaryDirectory(prefix=".stage-", dir=release_root) as work:
        stage = Path(work) / "packet"
        staged_data = stage / "data"
        staged_data.mkdir(parents=True)
        copy_release_data(data_dir, staged_data)
        analysis, dataset = _analyze_dashboard_copy(staged_data, expected_reports)
        _reject_dpwh_target_injection(dataset)
        _reject_award_repeated_injection(dataset)
        _reject_award_line_item_budget_injection(dataset)
        validate_dpwh_review_identities(dataset)
        verified_inputs = json_bytes(dataset["model_inputs"])
        (stage / MODEL_INPUT_NAME).write_bytes(verified_inputs)
        (stage / CASE_INDEX_NAME).write_bytes(json_bytes({
            "schema": CASE_INDEX_SCHEMA, "cases": case_fingerprints(dataset),
        }))
        _publish(analysis, stage / "dashboard", staged_data, shell, dataset=dataset)
        report = json.loads((stage / "dashboard" / "validation.json").read_text(encoding="utf-8"))
        release_id, destination = install_release(
            stage, release_root, report["snapshot_id"], sha256(verified_inputs).hexdigest(),
        )
    if activate:
        activate_release(release_root, release_id)
    return release_id, destination


def main() -> None:
    """CLI entrypoint to rebuild all dashboard and review artifacts."""
    argv = sys.argv[1:]
    award_ntp_end_requested = _award_ntp_end_mode(argv)
    dpwh_target_requested = _dpwh_target_mode(argv)
    award_repeated_requested = _award_repeated_mode(argv)
    award_line_item_budget_requested = _award_line_item_budget_mode(argv)
    if award_ntp_end_requested or dpwh_target_requested or award_repeated_requested or award_line_item_budget_requested:
        from tools.audit_tender_closing_clocks import _Parser

        parser = _Parser(description=__doc__, allow_abbrev=False)
    else:
        parser = argparse.ArgumentParser(description=__doc__)
    # The new flag must be spelled in full. Register it only when selected (or
    # for help), so existing shared-prefix abbreviations still mean what they did.
    if award_ntp_end_requested or any(arg in ("--help", "-h") for arg in argv):
        parser.add_argument(_AWARD_NTP_END_FLAG, action="count", default=0,
                            help="Private same-row Award NTP/end evidence; requires explicit data and new direct output, no other audit flags")
    else:
        parser.set_defaults(include_award_ntp_contract_end_chronology_audit=0)
    if dpwh_target_requested or any(arg in ("--help", "-h") for arg in argv):
        parser.add_argument(_DPWH_TARGET_FLAG, action="count", default=0,
                            help="Private DPWH target chronology evidence; requires explicit original/source release, data and new direct output, no other audit flags")
    else:
        parser.set_defaults(include_dpwh_release_target_chronology_audit=0)
    if award_repeated_requested or any(arg in ("--help", "-h") for arg in argv):
        parser.add_argument(_AWARD_REPEATED_FLAG, action="count", default=0,
                            help="Private repeated Award extract fingerprints; explicit versioned data and new direct output, no other audit flags")
    else:
        parser.set_defaults(include_award_repeated_fingerprint_audit=0)
    if award_line_item_budget_requested or any(arg in ("--help", "-h") for arg in argv):
        parser.add_argument(_AWARD_LINE_ITEM_BUDGET_FLAG, action="count", default=0,
                            help="Private Award amount versus recorded Item Budget within ABC; explicit versioned data and new direct output, no other audit flags")
    else:
        parser.set_defaults(include_award_line_item_budget_audit=0)
    # Retain original spellings and occurrence counts until private-mode checks;
    # outside this opt-in, argparse's original last-value-wins behavior is kept.
    parser.add_argument("--data", action="append", metavar="DATA", help="Source data directory (default: bundled data)")
    parser.add_argument("--output", action="append", metavar="OUTPUT", help="Direct build output directory (default: review)")
    parser.add_argument("--include-tender-clock-audit", action="store_true",
                        help="Include source-only tender closing-clock leads from the explicit input stage")
    parser.add_argument("--include-tender-closing-date-audit", action="store_true",
                        help="Include source-only tender closing-date disagreements from the explicit input stage")
    parser.add_argument("--include-award-contract-period-audit", action="store_true",
                        help="Include private award contract-period source rows from the explicit input stage")
    parser.add_argument("--include-source-amount-syntax-audit", action="store_true",
                        help="Include private source amount-spelling comparisons from the explicit input stage")
    parser.add_argument("--include-source-amount-conflict-audit", action="store_true",
                        help="Embed private same-role recorded amount disagreements from the explicit input stage")
    parser.add_argument("--include-awardee-name-conflict-audit", action="store_true",
                        help="Embed awardee-name text disagreements from the explicit input stage; keep private")
    parser.add_argument("--include-tender-procurement-mode-audit", action="store_true",
                        help="Embed source-only Tender procurement-mode label comparisons; keep the output private")
    parser.add_argument("--include-tender-line-item-quantity-audit", action="store_true",
                        help="Embed recorded requested quantities for matching tender lines; keep the output private")
    parser.add_argument("--include-tender-line-item-budget-audit", action="store_true",
                        help="Embed recorded item budgets for matching tender lines; keep the output private")
    parser.add_argument("--include-tender-line-item-notice-budget-audit", action="store_true",
                        help="Embed comparisons of item budget and notice-level ABC from the same tender row; keep private")
    parser.add_argument("--include-award-ntp-chronology-audit", action="store_true",
                        help="Embed private same-row Award Date and Notice to Proceed Date comparisons")
    parser.add_argument("--include-award-publication-chronology-audit", action="store_true",
                        help="Embed private same-row Award Date and Published Date(Award) comparisons")
    parser.add_argument("--include-tender-notice-order-audit", action="store_true",
                        help="Embed private tender notice-order source rows; keep the output private")
    parser.add_argument("--include-award-tender-chronology-audit", action="store_true",
                        help="Embed private award-date versus tender-closing source rows; keep the output private")
    parser.add_argument("--include-award-notice-budget-audit", action="store_true",
                        help="Embed private award amount versus notice budget source rows; keep the output private")
    parser.add_argument("--include-award-bid-reference-audit", action="store_true",
                        help="Embed private award-to-bid reference source rows; keep the output private")
    parser.add_argument("--include-award-status-context", action="store_true",
                        help="Embed recorded award notice labels and source citations; keep the output private")
    parser.add_argument("--include-dpwh-release-completion-chronology-audit", action="count", default=0,
                        help="Include private DPWH original-row chronology leads bound to an explicit source release")
    parser.add_argument("--dpwh-original", action="append", metavar="FILE",
                        help="Explicit local original CSV or GZip for the private release chronology check")
    parser.add_argument("--dpwh-source-release-root", action="append", metavar="DIR",
                        help="Source release root containing editions (never an install destination)")
    parser.add_argument("--dpwh-source-release-id", action="append", metavar="HEX",
                        help="Exact source edition; the active pointer is never selected")
    parser.add_argument("--release-root", type=Path, help="Install a verified, immutable edition here")
    activation = parser.add_mutually_exclusive_group()
    activation.add_argument("--activate", action="store_true", help="Activate the newly verified edition")
    activation.add_argument("--activate-existing", metavar="ID", help="Activate a previous verified edition")
    args = parser.parse_args()
    if (args.activate or args.activate_existing) and args.release_root is None:
        parser.error("--activate and --activate-existing require --release-root")
    dpwh_source = None
    dpwh_target_source = None
    source_args = (args.dpwh_original, args.dpwh_source_release_root, args.dpwh_source_release_id)
    if args.include_award_line_item_budget_audit:
        other_audit = any(value for name, value in vars(args).items()
                          if name.startswith("include_") and name != "include_award_line_item_budget_audit")
        if (args.include_award_line_item_budget_audit != 1 or other_audit
                or any(v is not None for v in source_args) or args.release_root is not None
                or args.activate or args.activate_existing is not None
                or len(args.data or []) != 1 or len(args.output or []) != 1):
            parser.error("Private Award line-item budget audit requires its flag, one --data and one new --output, without other audits or release installation/activation")
        from dpwh_chronology_source_verifier import _local_argument

        try:
            _local_argument(args.data[0])
            _local_argument(args.output[0])
        except (ValueError, TypeError, OSError):
            parser.error("Private Award line-item budget paths must be explicit local paths without parent traversal")
    elif args.include_award_repeated_fingerprint_audit:
        other_audit = any(value for name, value in vars(args).items()
                          if name.startswith("include_") and name != "include_award_repeated_fingerprint_audit")
        if (args.include_award_repeated_fingerprint_audit != 1 or other_audit
                or any(v is not None for v in source_args) or args.release_root is not None
                or args.activate or args.activate_existing is not None
                or len(args.data or []) != 1 or len(args.output or []) != 1):
            parser.error("Private repeated Award audit requires its flag, one --data and one new --output, without other audits or release installation/activation")
        from dpwh_chronology_source_verifier import _local_argument

        try:
            _local_argument(args.data[0])
            _local_argument(args.output[0])
        except (ValueError, TypeError, OSError):
            parser.error("Private repeated Award paths must be explicit local paths without parent traversal")
    elif args.include_dpwh_release_target_chronology_audit:
        other_audit = any(value for name, value in vars(args).items()
                          if name.startswith("include_") and name != "include_dpwh_release_target_chronology_audit")
        from dpwh_chronology_source_verifier import _local_argument
        from release_bundle import is_digest

        if (args.include_dpwh_release_target_chronology_audit != 1 or other_audit
                or any(v is None or len(v) != 1 for v in source_args)
                or len(args.data or []) != 1 or len(args.output or []) != 1
                or args.release_root is not None or args.activate or args.activate_existing is not None
                or not is_digest(args.dpwh_source_release_id[0])):
            parser.error("Private DPWH target chronology requires its flag, one of each source argument, one --data and a new --output, without other audits or release installation/activation")
        try:
            for value in (args.data[0], args.output[0], args.dpwh_original[0], args.dpwh_source_release_root[0]):
                _local_argument(value)
        except (ValueError, TypeError, OSError):
            parser.error("Private DPWH target inputs and output must be explicit local paths without parent traversal")
        dpwh_target_source = (args.dpwh_original[0], args.dpwh_source_release_root[0], args.dpwh_source_release_id[0])
    elif args.include_award_ntp_contract_end_chronology_audit:
        other_audit = any(value for name, value in vars(args).items()
                          if name.startswith("include_") and name != "include_award_ntp_contract_end_chronology_audit")
        if (args.include_award_ntp_contract_end_chronology_audit != 1 or other_audit
                or any(v is not None for v in source_args) or args.release_root is not None
                or args.activate or args.activate_existing is not None
                or len(args.data or []) != 1 or len(args.output or []) != 1):
            parser.error("Private Award NTP/end requires its flag, one --data and one new --output, without other audits or release installation/activation")
        from dpwh_chronology_source_verifier import _local_argument

        try:
            _local_argument(args.data[0])
            _local_argument(args.output[0])
        except (ValueError, TypeError):
            parser.error("Private Award NTP/end paths must be explicit local paths without parent traversal")
    elif args.include_dpwh_release_completion_chronology_audit or any(v is not None for v in source_args):
        # Reparse only the new mode: an abbreviation must never opt into
        # including private cells. Legacy invocations retain their old parser.
        parser.allow_abbrev = False
        args, extra = parser.parse_known_args()
        if extra:
            parser.error("Spell private DPWH publication options in full")
        source_args = (args.dpwh_original, args.dpwh_source_release_root, args.dpwh_source_release_id)
        if (args.include_dpwh_release_completion_chronology_audit != 1
                or any(v is None or len(v) != 1 for v in source_args)):
            parser.error("Private DPWH chronology requires its flag and each of its three source arguments exactly once")
        if (len(args.data or []) != 1 or len(args.output or []) != 1 or args.release_root is not None
                or args.activate or args.activate_existing is not None):
            parser.error("Private DPWH chronology requires exactly one --data and a new --output, without installation or activation")
        from tools.audit_dpwh_completion_chronology import _local_argument

        for value in (args.data[0], args.output[0], args.dpwh_original[0], args.dpwh_source_release_root[0]):
            try:
                _local_argument(value)
                if ".." in value.replace("\\", "/").split("/"):
                    raise ValueError
            except ValueError:
                parser.error("Private DPWH inputs and output must be explicit local paths without parent traversal")
        dpwh_source = (args.dpwh_original[0], args.dpwh_source_release_root[0], args.dpwh_source_release_id[0])
    args.data = Path(args.data[-1]) if args.data is not None else None
    args.output = Path(args.output[-1]) if args.output is not None else None
    audited = (dpwh_source is not None or args.include_tender_clock_audit or args.include_tender_closing_date_audit
               or args.include_award_contract_period_audit or args.include_source_amount_syntax_audit
               or args.include_tender_notice_order_audit or args.include_award_tender_chronology_audit
               or args.include_award_notice_budget_audit or args.include_award_bid_reference_audit
               or args.include_award_status_context or args.include_source_amount_conflict_audit
               or args.include_awardee_name_conflict_audit or args.include_award_ntp_chronology_audit
               or args.include_award_publication_chronology_audit
               or args.include_tender_line_item_quantity_audit
               or args.include_tender_line_item_budget_audit
               or args.include_tender_line_item_notice_budget_audit
               or args.include_tender_procurement_mode_audit)
    if audited:
        if args.activate_existing:
            parser.error("Audit flags cannot modify an existing release")
        if args.output is not None and args.release_root is not None:
            parser.error("Audit flags require exactly one destination: --output or --release-root")
        if args.data is None or (args.output is None and args.release_root is None):
            parser.error("Audit flags require explicit --data and --output or --release-root")
    data_dir = args.data if args.data is not None else ROOT / "data"
    output = args.output if args.output is not None else ROOT / "review"
    if args.activate_existing:
        activate_release(args.release_root, args.activate_existing)
        print(f"Activated {args.activate_existing}; restart the app to change editions.")
        return
    if args.release_root is not None:
        release_id, destination = publish_release(
            data_dir, args.release_root, activate=args.activate,
            include_tender_clock_audit=args.include_tender_clock_audit,
            include_tender_closing_date_audit=args.include_tender_closing_date_audit,
            include_award_contract_period_audit=args.include_award_contract_period_audit,
            include_source_amount_syntax_audit=args.include_source_amount_syntax_audit,
            include_source_amount_conflict_audit=args.include_source_amount_conflict_audit,
            include_awardee_name_conflict_audit=args.include_awardee_name_conflict_audit,
            include_tender_procurement_mode_audit=args.include_tender_procurement_mode_audit,
            include_tender_line_item_quantity_audit=args.include_tender_line_item_quantity_audit,
            **({"include_tender_line_item_budget_audit": True} if args.include_tender_line_item_budget_audit else {}),
            **({"include_tender_line_item_notice_budget_audit": True}
               if args.include_tender_line_item_notice_budget_audit else {}),
            include_award_ntp_chronology_audit=args.include_award_ntp_chronology_audit,
            include_award_publication_chronology_audit=args.include_award_publication_chronology_audit,
            include_tender_notice_order_audit=args.include_tender_notice_order_audit,
            include_award_tender_chronology_audit=args.include_award_tender_chronology_audit,
            include_award_notice_budget_audit=args.include_award_notice_budget_audit,
            include_award_bid_reference_audit=args.include_award_bid_reference_audit,
            include_award_status_context=args.include_award_status_context,
        )
        print(f"{release_id} {destination}")
        return
    shell = _load_dashboard_shell()
    if args.include_award_line_item_budget_audit:
        analysis, dashboard = _publish_award_line_item_budget_dashboard(data_dir, output, shell)
    elif args.include_award_repeated_fingerprint_audit:
        analysis, dashboard = _publish_award_repeated_fingerprint_dashboard(data_dir, output, shell)
    elif dpwh_target_source is not None:
        analysis, dashboard = _publish_dpwh_target_dashboard(data_dir, output, shell, dpwh_target_source)
    elif args.include_award_ntp_contract_end_chronology_audit:
        analysis, dashboard = _publish_award_ntp_end_dashboard(data_dir, output, shell)
    elif audited:
        analysis, dashboard = _publish_audited_dashboard(
            data_dir, output, shell, clocks=args.include_tender_clock_audit,
            dates=args.include_tender_closing_date_audit, periods=args.include_award_contract_period_audit,
            amounts=args.include_source_amount_syntax_audit, notice_order=args.include_tender_notice_order_audit,
            award_chronology=args.include_award_tender_chronology_audit,
            award_budget=args.include_award_notice_budget_audit,
            bid_reference=args.include_award_bid_reference_audit,
            **({"dpwh_source": dpwh_source} if dpwh_source is not None else {}),
            **({"award_status": True} if args.include_award_status_context else {}),
            **({"amount_conflicts": True} if args.include_source_amount_conflict_audit else {}),
            **({"awardee_name_conflicts": True} if args.include_awardee_name_conflict_audit else {}),
            **({"procurement_modes": True} if args.include_tender_procurement_mode_audit else {}),
            **({"line_item_quantities": True} if args.include_tender_line_item_quantity_audit else {}),
            **({"line_item_budgets": True} if args.include_tender_line_item_budget_audit else {}),
            **({"line_item_notice_budgets": True} if args.include_tender_line_item_notice_budget_audit else {}),
            **({"ntp_chronology": True} if args.include_award_ntp_chronology_audit else {}),
            **({"publication_chronology": True} if args.include_award_publication_chronology_audit else {}),
        )
    else:
        analysis = analyze(data_dir)
        dashboard = _publish(analysis, output, data_dir, shell)
    print(dashboard)
    for label, model_name in [("awards", "award"), ("tenders", "tender"), ("DPWH projects", "dpwh")]:
        model = analysis[model_name]
        flags = analysis["metrics"][model_name]["n_flags"]
        print(f"{len(model['eval']):,} {label} scored. {flags:,} above the review cutoff.")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, TypeError, ValueError, RuntimeError, OverflowError):
        if _award_line_item_budget_mode(sys.argv[1:]):
            print('{"status":"error","error":"private_award_line_item_budget_build_failed"}', file=sys.stderr)
            raise SystemExit(1) from None
        if _award_repeated_mode(sys.argv[1:]):
            print('{"status":"error","error":"private_award_repeated_fingerprint_build_failed"}', file=sys.stderr)
            raise SystemExit(1) from None
        if _dpwh_target_mode(sys.argv[1:]):
            print('{"status":"error","error":"private_dpwh_target_build_failed"}', file=sys.stderr)
            raise SystemExit(1) from None
        if not _award_ntp_end_mode(sys.argv[1:]):
            raise
        print('{"status":"error","error":"private_award_ntp_end_build_failed"}', file=sys.stderr)
        raise SystemExit(1) from None
    except (AttributeError, ImportError):
        if _award_line_item_budget_mode(sys.argv[1:]):
            print('{"status":"error","error":"private_award_line_item_budget_build_failed"}', file=sys.stderr)
            raise SystemExit(1) from None
        if not _award_repeated_mode(sys.argv[1:]):
            raise
        print('{"status":"error","error":"private_award_repeated_fingerprint_build_failed"}', file=sys.stderr)
        raise SystemExit(1) from None
    except MemoryError:
        if not _award_line_item_budget_mode(sys.argv[1:]):
            raise
        print('{"status":"error","error":"private_award_line_item_budget_build_failed"}', file=sys.stderr)
        raise SystemExit(1) from None
