"""Read staged closing-date disagreements, retaining only archive-bound, cross-file evidence."""
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path
import stat

from refresh_official import date_from_source, number_id
from source_observations import DISAGREEMENTS_FILE, EXCLUSIONS_FILE, OBSERVATIONS_FILE
from tender_closing_clock_audit import audit_closing_clocks
from tools.audit_tender_closing_clocks import (
    _MAX_ARCHIVE, _MAX_MANIFEST, _file, _legacy, _node, _observations, _parse,
)


def _unavailable(reason, coverage=None):
    return {"schema_version": 1, "status": "unavailable", "reason": reason,
            "coverage": coverage, "leads": []}


def _document(stack, path, limit, *, optional=False):
    try:
        handle = stack.enter_context(_file(path, limit))
    except FileNotFoundError:
        if optional:
            return None
        raise
    raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Staged document exceeds read limit.")
    return _parse(raw)


def _entries(doc, field):
    if type(doc.get("schema_version")) is not int or doc["schema_version"] != 1 or not isinstance(doc.get(field), list):
        raise ValueError("Invalid staged sidecar schema.")
    for entry in doc[field]:
        if not isinstance(entry, dict):
            raise ValueError("Invalid staged sidecar entry.")
        yield entry


def _validate_disagreements(sidecar, by_case):
    """An omitted case, omitted contributor, substituted raw cell or stale date is not a negative."""
    expected = {case: rows for case, rows in by_case.items() if len({v[0] for v in rows.values()}) > 1}
    seen = set()
    for item in _entries(sidecar, "disagreements"):
        case = item.get("case_id")
        if not isinstance(case, str):
            raise ValueError("Invalid staged case identifier.")
        if not case.startswith("philgeps:tender:") or item.get("field") != "closing_date":
            continue
        if case not in expected or case in seen or item.get("status") != "unresolved":
            raise ValueError("Unexpected or duplicate closing-date disagreement.")
        seen.add(case)
        if not isinstance(item.get("values"), list):
            raise ValueError("Invalid disagreement values.")
        source_rows = expected[case]
        cited, days = set(), set()
        for group in item["values"]:
            if not isinstance(group, dict):
                raise ValueError("Invalid disagreement group.")
            day = group.get("normalized_value")
            rows = group.get("observations")
            if not isinstance(day, str) or day in days or not isinstance(rows, list) or not rows:
                raise ValueError("Missing or duplicate disagreement date.")
            days.add(day)
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("Invalid disagreement citation.")
                key = tuple(row.get(k) for k in ("source_release", "source_sha256", "source_record_number"))
                if not all(isinstance(k, str) for k in key) or key not in source_rows or key in cited:
                    raise ValueError("Missing, repeated or unrelated source row.")
                observed_day, raw, _, _ = source_rows[key]
                if day != observed_day or row.get("raw_value") != raw:
                    raise ValueError("Disagreement citation does not match its archived source cell.")
                cited.add(key)
        if cited != source_rows.keys():
            raise ValueError("Incomplete closing-date disagreement citations.")
    if seen != expected.keys():
        raise ValueError("Staged closing-date disagreement set is incomplete.")


def _listed_exclusions(doc, leads):
    if doc is None:
        return set()
    keys = {lead["case_id"]: lead["bid_reference"] for lead in leads}
    listed, seen = set(), set()
    for row in _entries(doc, "excluded_cases"):
        case = row.get("case_id")
        if not isinstance(case, str):
            raise ValueError("Invalid exclusion identifier.")
        if case not in keys:
            continue
        if (case in seen or row.get("kind") != "tender" or row.get("official_reference") != keys[case]
                or not isinstance(row.get("reasons"), dict)):
            raise ValueError("Inconsistent closing-date exclusion identity.")
        seen.add(case)
        if row["reasons"].get("closing_date") == "unresolved_disagreement":
            listed.add(case)
    return listed


def _bound_report(events, editions, disagreements, exclusions):
    by_case = defaultdict(dict)

    def indexed():
        for row in events:
            # Shared reader must first validate manifest identity, source-row bounds, counts,
            # duplicate/digest-alias checks, import clock and canonical decoded tender IDs.
            yield row
            values = row.get("values")
            ids = row.get("case_ids")
            if not isinstance(values, dict) or not isinstance(ids, dict):
                raise ValueError("Archived source cells are unavailable.")
            raw_bid, raw = values.get("bid_reference"), values.get("closing_date")
            if not isinstance(raw_bid, str) or not isinstance(raw, str):
                raise ValueError("Invalid archived tender or closing-date cell.")
            bid = number_id(raw_bid)
            case = "philgeps:tender:" + bid if bid else None
            if ids.get("tender") != case:
                raise ValueError("Source tender identifier mismatch.")
            day = date_from_source(raw)
            if case and day:
                key = row["source_release"], row["source_sha256"], row["source_record_number"]
                by_case[case][key] = day, raw, row["value_origin"], row.get("observed_at")

    # Its *clock* results are intentionally not used as a closing-day signal.
    audit_closing_clocks(indexed(), editions)
    _validate_disagreements(disagreements, by_case)
    comparable = 0
    leads = []
    for case, rows in sorted(by_case.items()):
        days_per_digest = defaultdict(set)
        for (_, digest, _), (day, _, origin, _) in rows.items():
            if origin == "decoded_source_cells":
                days_per_digest[digest].add(day)
        stable = {digest for digest, days in days_per_digest.items() if len(days) == 1}
        if len(stable) < 2:
            continue
        comparable += 1
        # The sidecar must already contain this case, with every same-day contributor.
        if len({next(iter(days_per_digest[k])) for k in stable}) < 2:
            continue
        dates = defaultdict(list)
        for (release, digest, number), (day, raw, origin, stamp) in rows.items():
            if origin == "decoded_source_cells" and digest in stable:
                dates[day].append({"source_release": release, "source_sha256": digest,
                                   "source_record_number": number, "raw_value": raw, "observed_at": stamp})
        def order(anchor):
            n = anchor["source_record_number"]
            return anchor["source_release"], anchor["source_sha256"], len(n), n
        leads.append({"case_id": case, "bid_reference": case.rsplit(":", 1)[1],
                      "status": "unresolved_closing_date_difference",
                      "dates": [{"normalized_value": day, "observations": sorted(dates[day], key=order)}
                                for day in sorted(dates)]})
    listed = _listed_exclusions(exclusions, leads)
    for lead in leads:
        lead["excluded_for_unresolved_closing_date"] = lead["case_id"] in listed
    coverage = {"comparable_tenders": comparable}
    if not comparable:
        return _unavailable("no_comparable_tenders", coverage)
    return {"schema_version": 1, "status": "assessed", "coverage": coverage, "leads": leads}


def report(stage_dir):
    """Build the optional date report only from four fixed files in this local stage."""
    stage = Path(stage_dir)
    if ".." in stage.parts or (stage.drive and not stage.root):
        raise ValueError("Supply a local staging root without parent traversal.")
    stage = stage.absolute()
    if str(stage).startswith(("//", "\\\\")):
        raise ValueError("Supply a local staging root.")
    for directory in (*reversed(stage.parents), stage, stage / "official"):
        _node(directory, stat.S_ISDIR)
    official = stage / "official"
    with ExitStack() as stack:
        manifest = _document(stack, official / "provenance.json", _MAX_MANIFEST)
        files = manifest.get("files")
        if not isinstance(files, list) or not files:
            raise ValueError("Missing edition manifest.")
        if "evidence_schema_version" not in manifest:
            if not _legacy(files):
                raise ValueError("Unsupported stage manifest.")
            for name in (OBSERVATIONS_FILE, DISAGREEMENTS_FILE, EXCLUSIONS_FILE):
                try:
                    (official / name).lstat()
                except FileNotFoundError:
                    continue
                raise ValueError("Unexpected evidence sidecar without a versioned manifest.")
            return _unavailable("observation_archive_unavailable")
        if type(manifest["evidence_schema_version"]) is not int or manifest["evidence_schema_version"] != 1:
            raise ValueError("Unsupported evidence schema.")
        archive = stack.enter_context(_file(official / OBSERVATIONS_FILE, _MAX_ARCHIVE))
        disagreements = _document(stack, official / DISAGREEMENTS_FILE, _MAX_ARCHIVE, optional=True)
        if disagreements is None:
            return _unavailable("disagreement_sidecar_unavailable")
        exclusions = _document(stack, official / EXCLUSIONS_FILE, _MAX_ARCHIVE, optional=True)
        return _bound_report(_observations(archive), files, disagreements, exclusions)
