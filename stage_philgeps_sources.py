"""Stage Tagum tender observations without altering the operational archive or scoring any case.

Example: python stage_philgeps_sources.py --input legacy 2026Q3 old.csv
         --input modern 2026Q3 new.csv --output PATH_OUTSIDE_CHECKOUT/report.json
Use --probe on an unrecognized CSV to see its exact header and digest without projecting it.
"""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile


ROOT = Path(__file__).resolve().parent
OPEN_DATA = "https://philgeps.gov.ph/CmsHomePages/open-data"
LEGACY_LINK = "https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid="
BUYERS = {"CITY OF TAGUM, DAVAO DEL NORTE", "CITY OF TAGUM DAVAO DEL NORTE"}
LEGACY = {
    "buyer": "Procuring Entity (PE)", "reference": "Bid Reference No.", "title": "Notice Title",
    "published": "Published Date", "portal_close": "Closing Date", "abc": "Approved Budget of the Contract",
    "mode": "Procurement Mode", "classification": "Classification", "status": "Bid Notice Status",
}
LEGACY_OPTIONAL = {
    "solicitation": "Solicitation No.", "line_item": "Line Item No", "item_name": "Item Name",
    "item_budget": "Item Budget", "award_reference": "Award Reference No.",
}
# Only verified extract schemas belong here; reading a bulletin table is a different operation.
MODERN_HEADER = """Procuring Entity (PE)|Region|Province|City/Municipality|Government Branch|PE Organization Type|PE Organization Type (Grouped)|Bid Reference No.|Notice Title|Classification|Procurement Mode|Procurement Category|Source of Funds|Applicable Procurement Rules|Approved Budget for the Contract (ABC)|Published Date|Closing Date|Area of Delivery/Project Location|Delivery Period/Contract Duration|Lot Type|Item Code|Item/Lot Name|Item/Lot Description|Quantity|Unit of Measure|Item Budget|Bid Notice Status|Award Reference No.|Award Title|UNSPSC Code|Item/Lot Name|Published Date (Award)|Award Date|Contract Amount|Award Notice Status (Item)|Notice to Proceed Date|Contract Effectivity Date|Contract End Date|Awardee Organization Name|Country of Awardee|Region of Awardee|Province of Awardee|City/Municipality of Awardee|Awardee Size (MSME Category)|Awardee Joint Venture""".split("|")
MODERN_POS = {"buyer": 0, "reference": 7, "title": 8, "classification": 9, "mode": 10, "abc": 14,
              "published": 15, "portal_close": 16, "lot_type": 19, "item_code": 20,
              "tender_item_lot_name": 21, "item_description": 22, "quantity": 23, "uom": 24,
              "item_budget": 25, "status": 26, "award_reference": 27, "award_item_lot_name": 30}
# This is a known publisher digest, not a requirement that every future release have identical bytes.
KNOWN_EDITIONS = {"12b6a9d1da51720e950f734a1aed2f14644b3aae022e4cf04c1f4ccb0c1bcd1d": ("legacy", "2026Q3"),
                  "d67815f0e30e969c6b47db40369ffb4755d2701a721fa66130ab67e4457c7dcc": ("modern", "2026Q3")}
PROFILES = {"legacy": (LEGACY, LEGACY_OPTIONAL)}
NULL_ID = {"", "0", "-", "null", "n/a", "na"}


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def identity(path):
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size


def field(value):
    # The legacy release sometimes contains Windows-1252 bytes inside an otherwise UTF-8 stream.
    return re.sub(r"[\udc80-\udcff]+", lambda m: m[0].encode("utf-8", "surrogateescape").decode("cp1252", "replace"), value)


def is_city(value):
    return " ".join(value.upper().split()) in BUYERS


def ref(value):
    value = value.strip()
    return value if re.fullmatch(r"[1-9][0-9]{0,31}", value) else None


def read_header(handle):
    first = handle.readline()
    if not first or first.lstrip().startswith("<"):
        raise ValueError("Expected a CSV export, not an empty input or HTML page.")
    delimiter = "\t" if first.count("\t") > first.count(",") else ","
    handle.seek(0)
    parser = csv.reader(handle, delimiter=delimiter, strict=True)
    header = next(parser)
    if len(header) < 2 or any(not x.strip() or field(x) != x for x in header):
        raise ValueError("Unrecognized, blank, invalidly encoded CSV column names.")
    return header, delimiter, parser


def scan(system, quarter, filename, probe=False):
    if system not in ("legacy", "modern") or not re.fullmatch(r"20[0-9]{2}Q[1-4]", quarter):
        raise ValueError("Use legacy or modern and a quarter such as 2026Q3.")
    path = Path(filename)
    before = identity(path)
    sha = digest(path)
    if sha in KNOWN_EDITIONS and KNOWN_EDITIONS[sha] != (system, quarter):
        raise ValueError("Source digest does not match the declared system and quarter.")
    key = f"{system}:{quarter}:{sha}"
    metadata = {"edition_id": key, "source_system": system, "declared_quarter": quarter,
                "sha256": sha, "bytes": before[-1], "publisher_catalog": OPEN_DATA,
                "identity_basis": "known_publisher_digest" if sha in KNOWN_EDITIONS else "caller_declaration_only"}
    rows, rejected = [], []
    stats = Counter()
    with path.open(encoding="utf-8-sig", errors="surrogateescape" if system == "legacy" else "strict", newline="") as source:
        header, delimiter, parser = read_header(source)
        metadata.update(columns=header, delimiter=delimiter)
        if not probe:
            if system == "modern":
                # Identical labels in tender and award sections have different meanings. Reject drift.
                if header != MODERN_HEADER:
                    raise ValueError("modern schema mismatch; use --probe to compare the ordered publisher headers.")
                mapping = MODERN_POS
            elif system not in PROFILES:
                raise ValueError(f"{system} quarterly CSV profile not verified. Use --probe; no records staged.")
            else:
                if len(set(header)) != len(header):
                    raise ValueError("legacy schema mismatch; repeated CSV column names.")
                required, optional = PROFILES[system]
                missing = sorted(set(required.values()) - set(header))
                if missing:
                    raise ValueError(f"{system} schema mismatch; missing {', '.join(missing)}. No records staged.")
                mapping = {k: header.index(v) for k, v in (required | optional).items() if v in header}
            source_buyer = mapping["buyer"]
            for number, cells in enumerate(parser, 1):
                stats["csv_records"] += 1
                if source_buyer >= len(cells):
                    stats["malformed_buyer_unreadable"] += 1
                    continue
                city = is_city(cells[source_buyer])
                if len(cells) != len(header):
                    key2 = "malformed_city" if city else "malformed_outside_city"
                    stats[key2] += 1
                    if city:
                        rejected.append({"record_number": number, "reason": "invalid_row_width"})
                    continue
                if not city:
                    continue
                stats["city_rows_correct_width"] += 1
                values = {k: field(cells[i]) for k, i in mapping.items()}
                bid = ref(values["reference"])
                if not bid:
                    rejected.append({"record_number": number, "reason": "missing_or_invalid_tender_reference"})
                    continue
                raw_award = values.get("award_reference", "").strip()
                award = ref(raw_award)
                # Same-row award references are provenance only, not award-to-lot or cross-stream joins.
                if not award and raw_award.casefold() not in NULL_ID:
                    stats["invalid_award_reference"] += 1
                link = LEGACY_LINK + bid if system == "legacy" else None
                rows.append({"record_number": number, "case_id": f"{system}:tender:{bid}",
                             "award_pointer": f"{system}:award:{award}" if award else None,
                             "official_notice_url": link, "raw": values})
    if before != identity(path):
        raise ValueError("The CSV changed while being read. Restart with a stable copy.")
    if probe:
        return metadata
    status = ("city_rows_staged_with_quarantine" if rows and rejected else
              "city_rows_staged" if rows else "all_matched_city_rows_quarantined" if rejected else
              "no_configured_city_buyer_match")
    metadata.update(counts=dict(sorted(stats.items())), coverage_status=status, projected_rows=len(rows),
                    rejected_city_rows=len(rejected), observations=rows, rejections=rejected)
    return metadata


def assemble(inputs, probe=False):
    if not inputs:
        raise ValueError("Supply at least one --input SYSTEM QUARTER CSV.")
    editions = {}
    digests = {}
    for system, quarter, path in inputs:
        ed = scan(system, quarter, path, probe)
        scope = system, quarter
        if ed["sha256"] in digests and digests[ed["sha256"]] != scope:
            raise ValueError("Identical input bytes were declared for different systems or quarters; verify provenance.")
        digests[ed["sha256"]] = scope
        editions[ed["edition_id"]] = ed
    editions = [editions[k] for k in sorted(editions)]
    output = {"schema_version": 1, "kind": "source_probe" if probe else "unscored_tender_intake",
              "editions": editions, "provenance": "System and quarter declared by caller. Hash the unmodified publisher file.",
              "coverage": "Inputs only, not complete city coverage or eligibility for a chronological holdout."}
    if probe:
        return output
    cases = defaultdict(list)
    refs = defaultdict(set)
    solicitations = defaultdict(set)
    for ed in editions:
        for row in ed["observations"]:
            cid = row["case_id"]
            cases[cid].append([ed["edition_id"], row["record_number"]])
            refs[cid.split(":")[-1]].add(cid)
            sol = " ".join(row["raw"].get("solicitation", "").upper().split())
            if sol.casefold() not in NULL_ID:
                solicitations[sol].add(cid)
    def cross(index):
        return {k: sorted(v) for k, v in sorted(index.items()) if len({i.split(":")[0] for i in v}) > 1}
    output.update(case_anchors=dict(sorted(cases.items())), distinct_tenders=len(cases),
                  cross_system_same_reference_not_joined=cross(refs),
                  cross_system_same_city_solicitation_candidates_not_joined=cross(solicitations),
                  timing_policy="Publication and portal close are raw observations only; not official submission or opening times.",
                  grouping_policy="Retain all editions and line items; no inferred supersession, cross-post merge, or lot award.")
    return output


def save(result, output):
    # This research tool must never write into the checkout, review DB, or production dashboard.
    target = Path(output).resolve()
    if target.is_relative_to(ROOT) or target.suffix.lower() != ".json":
        raise ValueError("Choose a scratch .json file outside the checkout.")
    data = (json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
    if any((p / "active.json").is_file() or (p / "manifest.json").is_file() for p in target.parents):
        raise ValueError("Choose an independent scratch folder, not a sealed release or manifest directory.")
    if target.exists():
        if target.is_file() and target.read_bytes() == data:
            return "identical"
        raise ValueError("Output already exists with different content; choose a new snapshot.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as staging:
        temp = Path(staging.name)
        try:
            staging.write(data)
            staging.flush()
            os.fsync(staging.fileno())
        except BaseException:
            staging.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        # Publish complete bytes, atomically refuse to replace any concurrent writer.
        os.link(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    return "created"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", nargs=3, action="append", required=True, metavar=("SYSTEM", "QUARTER", "CSV"))
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--probe", action="store_true", help="Header + SHA-256 only; supports unknown schemas.")
    args = p.parse_args(argv)
    try:
        report = assemble(args.input, args.probe)
        state = save(report, args.output)
    except (OSError, ValueError, csv.Error) as exc:
        p.exit(2, f"Not staged: {exc}\n")
    print(json.dumps({"output": str(args.output), "state": state, "editions": len(report["editions"]),
                      "distinct_tenders": report.get("distinct_tenders"), "kind": report["kind"]}))


if __name__ == "__main__":
    main()
