"""Disposable synthetic release fixtures shared by DPWH chronology tests.

No network, real procurement records, live review data, or application imports.
Construct an actual versioned release via its public installer and verifier.
"""

import csv
from hashlib import sha256
import io
from pathlib import Path

from release_bundle import (
    CASE_INDEX_NAME, CASE_INDEX_SCHEMA, DASHBOARD_PATH, MODEL_INPUT_NAME, VALIDATION_PATH,
    case_fingerprints, install_release, json_bytes, model_inputs,
)

ROOT = Path(__file__).resolve().parents[1]
START, BEFORE, AFTER = "2024-03-01", "2024-02-29", "2024-03-02"
FIELDS = (
    "dpwh_contract_id", "title", "province", "location_psgc", "lon", "lat", "status",
    "type_of_work", "infra_year", "start_date", "target_end_date", "actual_end_date",
    "abc_php", "contract_cost_php", "source_url",
)
PROJECTION_FIELDS = (
    "dpwh_contract_id", "title", "status", "type_of_work", "infra_year",
    "start_date", "target_end_date", "actual_end_date", "variance_days",
    "abc_php", "contract_cost_php", "cost_abc_ratio", "lat", "lon",
    "barangay", "location_basis", "source_url",
)


def sha(data):
    return sha256(data).hexdigest()


def project(key, *, title="Tagum City fictional culvert", status="Completed",
            start=START, end=BEFORE, target=AFTER):
    return {
        "dpwh_contract_id": key, "title": title, "province": "Davao del Norte",
        "location_psgc": "", "lon": "", "lat": "", "status": status,
        "type_of_work": "Synthetic", "infra_year": 2024, "start_date": start,
        "target_end_date": target, "actual_end_date": end, "abc_php": 1000,
        "contract_cost_php": 900, "source_url": "", "variance_days": "",
        "cost_abc_ratio": 0.9, "barangay": "", "location_basis": "Tagum title only",
    }


def csv_bytes(rows, *, fields=FIELDS, newline="\r\n"):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator=newline, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def provenance_for(rows, original_sha, *, input_rows=None):
    return {
        "extracted_utc": "2026-01-01",
        "dpwh": {
            "source": "https://lovethephilippines.com/data/files/dpwh_projects.csv.gz",
            "sha256": original_sha, "input_rows": len(rows) if input_rows is None else input_rows,
            "rows_written": len(rows), "mapped_rows": 0, "valid_variance_rows": 0,
            "valid_ratio_rows": len(rows),
        },
    }


def seal(scratch, name, rows, original_sha, *, provenance_override=None,
         projection_bytes=None, dashboard_projects=None, input_rows=None,
         omit_provenance=False, omit_projection=False, model_override=None):
    stage = scratch / name
    data = stage / "data"
    data.mkdir(parents=True)
    if not omit_projection:
        (data / "tagum_dpwh.csv").write_bytes(
            csv_bytes(rows, fields=PROJECTION_FIELDS) if projection_bytes is None else projection_bytes
        )
    if not omit_provenance:
        provenance = (provenance_for(rows, original_sha, input_rows=input_rows)
                      if provenance_override is None else provenance_override)
        (data / "provenance.json").write_bytes(
            provenance if isinstance(provenance, bytes) else json_bytes(provenance)
        )
    model = model_inputs(data, ROOT)
    if model_override is not None:
        model_override(model)
    projects = ([{f: row.get(f, "") for f in PROJECTION_FIELDS} for row in rows]
                if dashboard_projects is None else dashboard_projects)
    payload = {"model_inputs": model, "evidence_cases": [], "projects": projects,
               "dpwh": {"records": []}}
    snapshot = sha(json_bytes(payload).rstrip(b"\n"))
    artifact = stage / DASHBOARD_PATH
    artifact.parent.mkdir()
    artifact.write_bytes(b'<script id="dataset" type="application/json">'
                         + json_bytes({**payload, "snapshot_id": snapshot}) + b"</script>")
    (stage / VALIDATION_PATH).write_bytes(json_bytes({"snapshot_id": snapshot}))
    (stage / MODEL_INPUT_NAME).write_bytes(json_bytes(model))
    (stage / CASE_INDEX_NAME).write_bytes(json_bytes({
        "schema": CASE_INDEX_SCHEMA, "cases": case_fingerprints(payload),
    }))
    root = scratch / "sealed"
    root.mkdir(exist_ok=True)
    release_id, path = install_release(stage, root, snapshot, sha(json_bytes(model)))
    return path, release_id
