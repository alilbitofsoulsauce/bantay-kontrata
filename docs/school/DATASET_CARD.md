# Dataset card: Bantay Kontrata Tagum

**Version described:** observed legacy PhilGEPS edition through 2026 Q3, with separately documented 2026 Q4 bulletin workflow examples. **Intended audience:** school research, reproducible descriptive exploration and an explainable review demonstration. **Not supplied:** fraud ground truth, reviewer labels, a complete procurement ledger, or permissions for public redistribution. Model evaluation and limits are in the [methodology](METHODOLOGY_AND_EVALUATION.md).

## Scope and provenance

The primary buyer scope is the City of Tagum, Davao del Norte, not every agency with a Tagum address. Legacy PhilGEPS 1.5 quarterly source rows use `CITY OF TAGUM, DAVAO DEL NORTE`. The modern bulletin showed `CITY OF TAGUM DAVAO DEL NORTE`; location string, fuzzy agency name, or numeric reference alone is not proof of identity. Province, university, hospital, water district and separate barangay procuring entities are outside this city-buyer extract.

| Collection | Source, grain and time | Observed size | School dataset ZIP |
|---|---|---:|---|
| Official legacy source line items | [PS–PhilGEPS Open Data](https://philgeps.gov.ph/CmsHomePages/open-data); city-filtered observations in eleven quarterly releases 2024 Q1–2026 Q3, retained with source release and row locator. A tender or award may repeat across source lines and editions. | 5,842 source rows | Not copied |
| Official tender projection | One row per positive legacy bid reference after field checks. Publication from 5 January 2024 to 26 September 2026. | 3,395: 1,403 in 2024; 1,476 in 2025; 516 in 2026 | Reduced table |
| Official award projection | One row per positive legacy award reference with a dated, positive contract amount. Award dates 2 January 2024 to 29 September 2025. | 3,193: 1,871 in 2024; 1,322 in 2025; no rows dated 2026 in this extract | Reduced table |
| Older award archive | BetterGovPH [pinned parquet mirror](https://huggingface.co/datasets/bettergovph/philgeps-data/resolve/b98de579579e8c7e79bac2a22ac7491549db6d0d/philgeps.parquet); observed city archive rows, 18 January 2017 to 8 December 2025. Local extraction on 15 November 2026 removed 475 observational duplicates from 11,780 selected rows. IDs in that archive are not assumed to be official references. | 11,305 archive rows; 12,300 *reconciled register rows* after adding 3,193 official awards and subtracting 2,198 uniquely linked records | Excluded |
| Infrastructure and map context | Local extract from the [Love the Philippines DPWH data mirror](https://lovethephilippines.com/data) linked to the [DPWH Transparency Portal](https://transparency.dpwh.gov.ph/); 2016–2025 infrastructure-year contracts. [Barangay boundaries release](https://github.com/bendlikeabamboo/barangay-boundaries-repository/releases/tag/v2026.4.13.0); flood matches via a [public flood-data mirror](https://github.com/rukku/sumbongsapangulo.ph-datasets). | 336 unique contracts; 235 mapped; 23 boundary features; 10 flood-map links. Coverage gaps do not imply absence of work. | Excluded |
| Modern bulletin workflow fixture | [Former Opportunities](https://philgeps.gov.ph/Indexes/getFormerOpportunities), fixed agency search and publication dates 16–22 November 2026; all observed results closed, one notice detail/amendment checked for the worked example. Separate from model data and not a census. | 28 distinct displayed notices, 12 selected for a blank source-retrieval worksheet, zero adjudicated labels | Excluded |

Release dates are not necessarily publication or award dates. See [official source and coverage notes](../../data/official/README.md), [official release fingerprints](../../data/official/provenance.json), [coverage counts](../../data/official/coverage.json) and [archive and map fingerprints](../../data/provenance.json). Source fingerprints document the bytes used, not anyone's endorsement or the truth of a record.

### New portal and missingness checks

The 2026 Q3 catalog links were checked against downloaded bytes: the legacy file had 308 exact-buyer source lines and 201 distinct city bid references (1 July–26 September), with no populated city award IDs; the modern quarterly file had **zero verified city rows**, not a city-wide total. The later modern bulletin independently shows city activity. In the inspected catalog, both 2026 Q4 files were listed as “Soon”; check the publisher anew before treating this as current. The [separate intake tool](../../stage_philgeps_sources.py) records edition and source-aware case identity, but does not score modern rows or promote them to the existing legacy in-app projection. An unverified schema can be probed without inferring mapped records. Keep official submission deadline, opening time, form availability and observed portal close distinct; a latest-page capture is not proof of original publication-time values. See the [bounded bulletin fixture](../fixtures/tagum_modern_former_opportunities_20261116_20261122.json) and [pilot protocol](../FRESH_TENDER_PILOT.md).

## Schema and responsible joins

Two classroom data tables use **deterministic pseudonymous** identifiers, not the official notice IDs. These are not anonymization or a privacy guarantee; amounts, dates and other publicly reported values could permit linkage. The ZIP also supplies a dictionary, controlled category codes, edition metadata and manifest checksums.

| Table | What one row represents | Key fields and units |
|---|---|---|
| `tenders.csv` | One validated legacy tender reference, not one lot or bidder | `tender_key`; tender publication and observed portal close as local ISO dates (Asia/Manila), their calendar-day difference, approved budget in Philippine pesos, procurement classification and mode codes, source quarters |
| `awards.csv` | One validated legacy award reference, not a payment or delivery | `award_key`; optional `linked_tender_key`; link status; local award and award-publication dates; recorded contract amount and award-level approved budget in PHP; controlled classification and mode codes, source quarters |
| `source_editions.csv` | One publisher edition identified by retained quarter and source digest | Publisher system, quarter, SHA-256, download link and source byte count; no raw national file |
| `data_dictionary.csv`, `category_codes.csv`, `manifest.json` | Schema, controlled term mapping and artifact provenance | Field units, labels from published category descriptions, input and member hashes, row counts and dates |

Join only when `tender_link_status = linked` and match `linked_tender_key` to `tender_key`. There are **2,531** linked awards and **662** with no bid reference in this edition. More than one award may link to one tender; do not copy a full tender budget into every lot result or pool award amounts with budgets. The legacy award table does not provide a defensible independent tender-level budget substitute for many missing links: of the 662 unlinked awards, 658 have award-level ABC equal to the reported contract amount. A zero or blank identifier is missing, not evidence that no tender or award occurred. Source release conflicts are withheld from fields or excluded from score eligibility as documented. The older archive has 1,765 possible unresolved pairs over 326 register rows; these are not extra matches or fraud indicators.

Restrict research to descriptive analysis of dates, amounts, reported modes, evidence availability and reproducible temporal experiments. Do not estimate spending totals by adding tenders to awards, infer actual cash paid from a reported contract amount, derive bidder counts from lot rows, infer missing awards were never issued, describe category codes as a legal classification, use a tag or score as an outcome label, or read barangay shading as proof of wrongdoing. Differences between years and portals can reflect coverage, amendments, or reporting changes. Do not use the latest quarter export to claim a publication-time model baseline without historical data versions.

## Build and integrity verification

From the repository root in the validated Python environment, choose a new directory outside the checkout and sealed release. Example in PowerShell:

~~~powershell
$dst = Join-Path $env:TEMP ("bantay-school-" + [guid]::NewGuid() + ".zip")
python -B tools/export_school_dataset.py build --output $dst
python -B tools/export_school_dataset.py verify $dst
~~~

The [exporter](../../tools/export_school_dataset.py) allowlists output fields and archive members. The ZIP excludes direct supplier or bidder identifiers, bids/bidder details, personal contact data, free-text notice descriptions, attachments, model scores and flags, labels, reviewer notes, modern fixtures and third-party data. Build output, source downloads and any completed review notes belong outside tracked/public folders. The verifier checks the artifact's expected member inventory and checksums; compare against the separately trusted build fingerprint if provenance matters. Neither check proves completeness or the right to share.

## Source-use and citation notes

Cite **Procurement Service – PhilGEPS, Open Data, legacy PhilGEPS 1.5**, the specific observed editions and the ZIP manifest; cite the [official notice](https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=11424537) for the worked example, not the classroom pseudonym. The Open Data catalog offers downloads; this package assumes no blanket republication license. Check [PhilGEPS Internet Notices terms](https://philgeps.gov.ph/CMS_DOCUMENTS/TC_Policy/1640056854_TERMS%20AND%20CONDITION_Final%20v2.pdf) and source-specific reuse terms before any external distribution. For archive/DPWH/map work, cite the exact separately licensed source and transformation (the DPWH mirror declares CC BY 4.0 for its derived work), not a license for this app as if it covered all upstream data. No new rights to source material are granted. Keep the scope classroom/internal unless the intended distribution and relevant terms have been checked.
