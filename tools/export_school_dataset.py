"""Build or check an isolated, reproducible school pack from official legacy Tagum projections."""
import argparse
from collections import Counter
import csv
from datetime import date
from decimal import Decimal
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
CATALOG = "https://philgeps.gov.ph/CmsHomePages/open-data"
SCHEMA = "bantay-kontrata-school-data-v1"
SOURCE = {
    "tenders": "tagum_philgeps_tenders.csv", "awards": "tagum_philgeps_awards.csv", "provenance": "provenance.json",
}
TENDER_INPUT = ("bid_reference", "published_date", "closing_date", "approved_budget_php", "classification",
                "procurement_mode", "source_releases")
AWARD_INPUT = ("award_reference", "bid_reference", "award_date", "award_published_date", "contract_amount_php",
               "approved_budget_php", "classification", "procurement_mode", "source_releases")
TENDER_COLUMNS = ("tender_key", "published_local_date", "observed_portal_close_local_date", "observed_portal_days",
                  "approved_budget_php", "classification_code", "mode_code", "source_quarters", "calendar_year")
AWARD_COLUMNS = ("award_key", "linked_tender_key", "tender_link_status", "award_local_date", "award_publication_local_date",
                 "contract_amount_php", "approved_budget_php", "classification_code", "mode_code", "source_quarters",
                 "calendar_year")
EDITION_COLUMNS = ("source_quarter", "publisher_system", "publisher_sha256", "publisher_download", "source_bytes")
CLASS = {
    "Goods": "goods",
    "Goods - General Support Services": "general_support_goods",
    "Civil Works": "civil_works",
    "Consulting Services": "consulting_services",
}
MODE = {
    "Public Bidding": "public_bidding",
    "Negotiated Procurement - Small Value Procurement (Sec. 53.9)": "small_value_sec_53_9",
    "Negotiated Procurement - Small Value Procurement (Sec. 34)": "small_value_sec_34",
    "Shopping - Ordinary/Regular Office Supplies & Equipment (Sec. 52.1.b)": "shopping_sec_52_1_b",
    "Negotiated Procurement - Two Failed Biddings (Sec. 53.1)": "two_failed_biddings_sec_53_1",
    "Direct Retail Purchase of POL and Airline Tickets (Sec. 53.14)": "direct_retail_sec_53_14",
    "Direct Contracting (Sec. 50)": "direct_contracting_sec_50",
    "Negotiated Procurement - Emergency Cases (Sec. 53.2)": "emergency_sec_53_2",
    "Negotiated Procurement - Agency to Agency (Sec. 53.5)": "agency_to_agency_sec_53_5",
}
DICTIONARY_COLUMNS = ("dataset", "field", "type", "definition")
CODE_COLUMNS = ("kind", "code", "source_category")
MANIFEST = "manifest.json"
MEMBERS = {"START_HERE.md", "tenders.csv", "awards.csv", "source_editions.csv", "data_dictionary.csv", "category_codes.csv"}
MAX_MEMBER = 16 * 1024 * 1024
DIGEST = re.compile(r"[0-9a-f]{64}")
QUARTER = re.compile(r"20[0-9]{2}Q[1-4]")

START_HERE = """# Bantay Kontrata school dataset

A reduced factual research extract for classroom use, not a fraud dataset or a complete record of Tagum city purchasing.
Open tenders.csv and awards.csv separately. Link linked_tender_key to tender_key only when tender_link_status = linked.
Do not add tender budgets and award amounts together. Multiple award rows can link to one tender; do not infer a lot-level allocation.
Dates are local calendar dates (Asia/Manila), not timestamps. The observed posting-to-portal-close date interval is not the document-verified submission period.
The CSVs come from retained quarterly downloads, not snapshots observed at posting time. A historical row can reflect later edits.
Do not use a tender's later award or other outcomes as original scoring inputs. Chronological splits alone do not prove as-of availability.
No supplier names, bidder data, category free text, legal findings, reviewer notes/labels, or model scores are included.
Keys are deterministic pseudonyms for joins, not privacy guarantees. Public source facts (including dates and amounts) may allow linkage.
The modern PhilGEPS 28-notice workflow fixture, third-party award archive, DPWH mirror and map files are excluded.
No raw government files or attachments are redistributed here. Consult the publisher's terms before external redistribution.
See data_dictionary.csv, category_codes.csv and manifest.json. SHA-256 verifies bytes, not truth, rights or completeness.
Source: Procurement Service – PhilGEPS (Legacy 1.5). https://philgeps.gov.ph/CmsHomePages/open-data
"""

DICT = {
    "tender_key": ("pseudonymous ID", "Tender key; join target. Not a PhilGEPS reference."),
    "published_local_date": ("ISO date", "Publication calendar date as retained in the official projection."),
    "observed_portal_close_local_date": ("ISO date", "Portal closing calendar date; not the legal deadline or opening time."),
    "observed_portal_days": ("integer, calendar days", "Observed portal close date minus publication date."),
    "approved_budget_php": ("decimal, Philippine pesos", "Published approved budget; not actual spend."),
    "classification_code": ("code", "Controlled classification; see category_codes.csv."),
    "mode_code": ("code", "Controlled reported procurement mode; not a legal conclusion."),
    "source_quarters": ("pipe-separated quarter labels", "Quarter labels with provenance in source_editions.csv; not per-row proof of as-of values."),
    "calendar_year": ("year", "Year of tender publication or award date; descriptive only."),
    "award_key": ("pseudonymous ID", "Award key; not a PhilGEPS reference."),
    "linked_tender_key": ("nullable pseudonymous ID", "Present only for an observed link in this export; not award-to-lot allocation."),
    "tender_link_status": ("code", "linked, reference_not_present, or outside_export."),
    "award_local_date": ("ISO date", "Award calendar date as retained in official projection, not contract performance/date of payment."),
    "award_publication_local_date": ("ISO date", "Award notice publication calendar date."),
    "contract_amount_php": ("decimal, Philippine pesos", "Published award amount; not cash paid or adjusted project cost."),
    "source_quarter": ("quarter label", "Quarter of a legacy quarterly edition; one quarter may have multiple editions."),
    "publisher_system": ("code", "Legacy PhilGEPS 1.5; not the modern bulletin or quarterly feed."),
    "publisher_sha256": ("digest", "Publisher download digest recorded by repository provenance; original national file not included."),
    "publisher_download": ("URL", "Recorded official catalog download link; access can change."),
    "source_bytes": ("integer, bytes", "Recorded size of the publisher download."),
}


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def load_input(folder):
    result = {}
    for name, filename in SOURCE.items():
        path = folder / filename
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_MEMBER:
            raise ValueError(f"Expected a regular bounded input: {filename}")
        result[name] = path.read_bytes()
        if len(result[name]) > MAX_MEMBER:
            raise ValueError(f"Input is too large: {filename}")
    return result


def input_rows(raw, columns, name):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader, None)
    if not header or len(set(header)) != len(header) or set(columns) - set(header):
        raise ValueError(f"{name}: expected canonical fields and unique CSV headers.")
    positions = {field: header.index(field) for field in columns}
    for rownum, row in enumerate(reader, 2):
        if len(row) != len(header):
            raise ValueError(f"{name}: invalid width at record {rownum}.")
        yield rownum, {k: row[i].strip() for k, i in positions.items()}


def official_id(v):
    if not re.fullmatch("[1-9][0-9]{0,31}", v):
        raise ValueError("missing or malformed official identifier")
    return v


def pseudonym(kind, official_ref):
    return f"{kind.upper()}-" + sha(f"{SCHEMA}:{kind}:{official_ref}".encode())[:24]


def iso(v):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        raise ValueError("unavailable or malformed source date")
    return date.fromisoformat(v)


def money(v):
    # Preserve exact centavo amounts; do not silently round or accept formulas.
    if not re.fullmatch(r"\d{1,14}\.\d{2}", v, re.ASCII) or not Decimal(v) > 0:
        raise ValueError("unavailable or malformed positive centavo amount")
    return v


def encode(v, codebook):
    if v not in codebook:
        raise ValueError("unmapped controlled category; re-check the publisher taxonomy before refreshing")
    return codebook[v]


def editions(raw):
    obj = json.loads(raw)
    if obj.get("publisher_portal") != CATALOG or obj.get("buyer_filter") != "CITY OF TAGUM, DAVAO DEL NORTE":
        raise ValueError("Expected canonical legacy Tagum publisher catalog and buyer scope.")
    found = {}
    for e in obj["files"]:
        q, d, u, n = e["release"], e["source_sha256"], e["download_page"], e["source_bytes"]
        parsed = urlsplit(u)
        if (not QUARTER.fullmatch(q) or not DIGEST.fullmatch(d) or not isinstance(n, int) or n < 1
                or parsed.scheme != "https" or parsed.netloc != "drive.google.com"
                or not re.fullmatch(r"/file/d/[A-Za-z0-9_-]+/view", parsed.path)
                or parsed.query or parsed.fragment):
            raise ValueError("Malformed official source edition metadata.")
        if (q, d) in found:
            raise ValueError("Duplicate official source edition metadata.")
        found[q, d] = (q, "philgeps_legacy_1_5", d, u, n)
    if not found:
        raise ValueError("No official source editions found.")
    return [found[k] for k in sorted(found)]


def quarter_codes(raw, valid):
    seq = raw.split("|")
    if any(q not in valid for q in seq) or len(set(seq)) != len(seq):
        raise ValueError("unavailable source quarter for row")
    # Quarters record an observation, not necessarily a same-quarter publication; keep the source labels.
    return "|".join(sorted(seq))


def create_projection(src):
    sources = editions(src["provenance"])
    known_quarters = {r[0] for r in sources}
    tender, awards, t_keys, a_keys = [], [], {}, set()
    tender_ids = set()
    for i, r in input_rows(src["tenders"], TENDER_INPUT, "tenders"):
        try:
            ref = official_id(r["bid_reference"])
            key = pseudonym("t", ref)
            if ref in t_keys or key in tender_ids:
                raise ValueError("duplicate tender key")
            published, close = iso(r["published_date"]), iso(r["closing_date"])
            if close <= published:
                raise ValueError("nonpositive observed portal interval")
            tender.append((key, published.isoformat(), close.isoformat(), (close-published).days,
                           money(r["approved_budget_php"]), encode(r["classification"], CLASS),
                           encode(r["procurement_mode"], MODE), quarter_codes(r["source_releases"], known_quarters),
                           published.year))
            t_keys[ref] = key
            tender_ids.add(key)
        except ValueError as exc:
            raise ValueError(f"tenders row {i}: {exc}") from exc
    for i, r in input_rows(src["awards"], AWARD_INPUT, "awards"):
        try:
            key = pseudonym("a", official_id(r["award_reference"]))
            if key in a_keys:
                raise ValueError("duplicate award key")
            ref = official_id(r["bid_reference"]) if r["bid_reference"] else None
            link = t_keys.get(ref)
            status = "linked" if link else "reference_not_present" if ref is None else "outside_export"
            day, published = iso(r["award_date"]), iso(r["award_published_date"])
            awards.append((key, link or "", status, day.isoformat(), published.isoformat(), money(r["contract_amount_php"]),
                           money(r["approved_budget_php"]), encode(r["classification"], CLASS), encode(r["procurement_mode"], MODE),
                           quarter_codes(r["source_releases"], known_quarters), day.year))
            a_keys.add(key)
        except ValueError as exc:
            raise ValueError(f"awards row {i}: {exc}") from exc
    if not tender or not awards:
        raise ValueError("Both official input projections must have data.")
    return sorted(tender, key=lambda r:(r[1],r[0])), sorted(awards, key=lambda r:(r[3],r[0])), sources


def csv_bytes(header, rows):
    f = io.StringIO(newline="")
    w = csv.writer(f, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return f.getvalue().encode("utf-8")


def entry(zip_file, name, blob):
    info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    zip_file.writestr(info, blob)


def summary_counts(tenders, awards, sources):
    if not tenders or not awards or not sources:
        raise ValueError("Both data tables and the source edition inventory must have rows.")
    tender_dates = [row[1] for row in tenders]
    award_dates = [row[3] for row in awards]
    return {
        "tenders": {"rows": len(tenders), "min_publication_date": min(tender_dates),
                    "max_publication_date": max(tender_dates),
                    "rows_by_publication_year": dict(sorted(Counter(day[:4] for day in tender_dates).items()))},
        "awards": {"rows": len(awards), "min_award_date": min(award_dates), "max_award_date": max(award_dates),
                   "rows_by_award_year": dict(sorted(Counter(day[:4] for day in award_dates).items())),
                   "tender_link_status": dict(sorted(Counter(row[2] for row in awards).items()))},
        "source_editions": len(sources),
    }


def pack(folder):
    src = load_input(folder)
    tenders, awards, sources = create_projection(src)
    dic = []
    for name, columns in (("tenders.csv", TENDER_COLUMNS), ("awards.csv", AWARD_COLUMNS), ("source_editions.csv", EDITION_COLUMNS)):
        dic.extend((name, field, *DICT[field]) for field in columns)
    codes = [(kind, code, value) for kind, book in (("classification", CLASS), ("mode", MODE)) for value, code in sorted(book.items())]
    files = {
        "START_HERE.md": START_HERE.encode("utf-8"),
        "tenders.csv": csv_bytes(TENDER_COLUMNS, tenders),
        "awards.csv": csv_bytes(AWARD_COLUMNS, awards),
        "source_editions.csv": csv_bytes(EDITION_COLUMNS, sources),
        "data_dictionary.csv": csv_bytes(DICTIONARY_COLUMNS, dic),
        "category_codes.csv": csv_bytes(CODE_COLUMNS, codes),
    }
    assert set(files) == MEMBERS
    counts = summary_counts(tenders, awards, sources)
    manifest = {
        "schema": SCHEMA, "scope": "Classroom research; official legacy PhilGEPS City of Tagum observed projections only",
        "license": "No new license granted for underlying source material; see publisher terms.",
        "approved_uses": "Descriptive exploration and reproducible workflow demonstrations, not claims of irregularity or complete coverage.",
        "source_catalog": CATALOG, "time_zone_for_source_calendar_dates": "Asia/Manila",
        "source_inputs": {SOURCE[key]: {"sha256": sha(value), "bytes": len(value)} for key,value in src.items()},
        "counts": counts, "files": {k: {"sha256": sha(v), "bytes": len(v)} for k,v in sorted(files.items())},
        "coverage_limit": "Observed quarter extracts and local canonical input as recorded; no completeness guarantee.",
    }
    files[MANIFEST] = (json.dumps(manifest, ensure_ascii=False, allow_nan=False, indent=2, sort_keys=True)+"\n").encode("utf-8")
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as z:
        for key, value in sorted(files.items()):
            entry(z, key, value)
    return buffer.getvalue(), manifest


def verified_csv(data, member, columns):
    reader = csv.reader(io.StringIO(data.decode("utf-8"), newline=""), strict=True)
    if next(reader, None) != list(columns):
        raise ValueError(f"Unexpected CSV header for {member}.")
    rows = []
    for num, row in enumerate(reader, 2):
        if len(row) != len(columns):
            raise ValueError(f"Unexpected CSV row width for {member}, record {num}.")
        rows.append(row)
    return rows


def verify(path):
    headers = {"tenders.csv": TENDER_COLUMNS, "awards.csv": AWARD_COLUMNS,
               "source_editions.csv": EDITION_COLUMNS, "data_dictionary.csv": DICTIONARY_COLUMNS,
               "category_codes.csv": CODE_COLUMNS}
    with ZipFile(path, "r") as z:
        names = z.namelist()
        if len(names) != len(MEMBERS) + 1 or set(names) != MEMBERS | {MANIFEST}:
            raise ValueError("Unexpected, missing, or duplicate dataset members.")
        for member in z.infolist():
            if member.file_size > MAX_MEMBER:
                raise ValueError("Archive member exceeds size bound.")
        manifest = json.loads(z.read(MANIFEST))
        if (not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA
                or not isinstance(manifest.get("files"), dict) or set(manifest["files"]) != MEMBERS):
            raise ValueError("Unsupported manifest schema or file inventory.")
        tables = {}
        for member in sorted(MEMBERS):
            value = z.read(member)
            ed = manifest["files"][member]
            if not isinstance(ed, dict) or ed.get("bytes") != len(value) or ed.get("sha256") != sha(value):
                raise ValueError(f"Manifest byte verification failed for {member}.")
            if member in headers:
                tables[member] = verified_csv(value, member, headers[member])
        tenders, awards = tables["tenders.csv"], tables["awards.csv"]
        for name, rows, date_col in (("tenders.csv", tenders, 1), ("awards.csv", awards, 3)):
            if any(str(iso(row[date_col]).year) != row[-1] for row in rows):
                raise ValueError(f"CSV calendar year does not match the source date in {name}.")
        valid_statuses = {"linked", "reference_not_present", "outside_export"}
        if any(row[2] not in valid_statuses for row in awards):
            raise ValueError("Unexpected tender link status in awards.csv.")
        counts = summary_counts(tenders, awards, tables["source_editions.csv"])
        if json.dumps(manifest.get("counts"), sort_keys=True) != json.dumps(counts, sort_keys=True):
            raise ValueError("Manifest counts or date coverage do not match the CSV data.")
        return manifest


def save(target, data):
    target = target.resolve()
    if target.is_relative_to(ROOT) or target.suffix.lower() != ".zip":
        raise ValueError("Choose a scratch .zip outside the checkout.")
    if any((p / "active.json").is_file() or (p / MANIFEST).is_file() for p in target.parents):
        raise ValueError("Choose a separate folder, not a sealed release directory.")
    if target.exists():
        if target.is_file() and target.stat().st_size == len(data) and target.read_bytes() == data:
            return "identical"
        raise ValueError("Destination already contains a different artifact.")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.link(tmp, target)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return "created"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(required=True, dest="command")
    build = sub.add_parser("build", help="Write an isolated dataset ZIP")
    build.add_argument("--official", type=Path, default=ROOT / "data" / "official")
    build.add_argument("--output", type=Path, required=True)
    check = sub.add_parser("verify", help="Verify inventory, member checksums, CSV headers and coverage")
    check.add_argument("path", type=Path)
    check.add_argument("--expected-sha256", help="Compare the ZIP with a separately trusted SHA-256")
    args = p.parse_args(argv)
    try:
        if args.command == "build":
            blob, m = pack(args.official)
            state = save(args.output, blob)
            digest = sha(blob)
        else:
            expected = args.expected_sha256
            if expected is not None:
                expected = expected.lower()
                if not DIGEST.fullmatch(expected):
                    raise ValueError("Expected SHA-256 must be a 64-character hexadecimal digest.")
            with args.path.open("rb") as handle:
                m = verify(handle)
                handle.seek(0)
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
            if expected is not None and digest != expected:
                raise ValueError("ZIP does not match the trusted SHA-256.")
            state = "verified"
    except (OSError, ValueError, LookupError, TypeError, BadZipFile, csv.Error) as exc:
        p.exit(2, f"Dataset pack not completed: {exc}\n")
    print(json.dumps({"state": state, "sha256": digest, "counts": m["counts"]}, sort_keys=True))


if __name__ == "__main__":
    main()
