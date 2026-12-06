# Fresh procurement data: coverage and evidence intake

**Checked 6 December 2026, Philippine time.** This is a reproducible source inventory for work on future reviews. It is not a new training set, a count of all City of Tagum transactions, or a model evaluation.

## What was available

| Source | What we checked | Use now |
|---|---|---|
| [PhilGEPS Open Data](https://philgeps.gov.ph/CmsHomePages/open-data) | The 2026 legacy and modern quarterly archives both still list Q4 as “Soon.” Previously verified 2026 Q3 legacy data had 201 distinct city tenders ending September 26; the modern Q3 file had no matching city buyer. | Keep the existing quarterly data lineage. Do not interpret a missing archive or zero matching rows in one file as no procurement. |
| [Modern Former Opportunities](https://philgeps.gov.ph/Indexes/getFormerOpportunities), November 16–22 | [Bounded capture](fixtures/tagum_modern_former_opportunities_20261116_20261122.json), 28 displayed city notices. | Workflow fixtures only. Notice 143437 and its known amendment are a teaching example, not an untouched comparison record. |
| Modern Former Opportunities, November 23–29 | [Second bounded capture](fixtures/tagum_modern_former_opportunities_20261123_20261129.json), 11 displayed city notices. The expanded results view did not retain the original agency filters; a complete City of Tagum count is not established. | Reproducible observation, not verified publication-time features. Distinguish displayed Closed and Failed statuses from outcomes independently judged under a rubric. |
| Department of Agriculture FFEDIS | [Two public City of Tagum Sagip Saka examples](fixtures/tagum_sagip_saka_evidence_examples_202611.json): [PR 100-26-10-02645](https://www.ffedis.da.gov.ph/negotiated-procurement/public/view/8604) and [PR 100-26-11-02911](https://www.ffedis.da.gov.ph/negotiated-procurement/public/view/9135). | Separate procurement portal and mode, with source-specific references. Do not add them to the PhilGEPS denominator or assume an award link from matching titles. “No file uploaded” describes one observation, not whether an award occurred. |

[PS-DBM Advisory 2026-30](https://ps-philgeps.gov.ph/home/index.php/about-ps/news/8914-final-batch-of-philgeps-1-5-decommissioning-and-full-implementation-of-the-mphilgeps-ebidding-facility-for-all-procuring-entities) identifies October 31, 2026 as the last day for new postings on PhilGEPS 1.5 in the final phase, which included LGUs. New activity was directed to mPhilGEPS from November 1. Separate that platform transition from any actual change in City procurement volume, field availability, or risk.

Across the two modern captures: **39 distinct displayed references** (no overlap), all Goods; 37 Closed and 2 Failed, with 20 Competitive Bidding and 19 Small Value Procurement. Neither listing supplies a usable original budget record. The two individually checked examples are intentionally not untouched cases. At 26 seats, reviewing 39 records is about 67% of the roster, not a 5% experiment.

The City Government is the procuring entity for the retained records. A listing that mentions Tagum as its location, or names the Schools Division, provincial government, a state university, or a DPWH office, is not automatically a city-government record.

## Capture and validate a bounded source

1. In the modern Former Opportunities bulletin, fix the buyer and **publication** date bounds before reading results. Record the query values, local observed time, coverage of the displayed result set, any missing pagination or result-count evidence, and source URLs. Do not infer the nationwide count or broaden the screen after outcomes are known.
2. Preserve the raw display status, observed portal closing field, and source-specific reference separately. Fetch no attachments as part of the inventory. Legal bid submission, bid opening, portal close and amendment publication are different events. Compare the original notice and superseding bulletins before deciding what official date can be supported.
3. Stage the two Former Opportunities captures locally. This command reads only existing fixture files, validates their source and timestamps, and writes a deterministic, unscored JSON inventory outside the checkout:

   ```text
   python -B stage_philgeps_bulletin.py --input docs/fixtures/tagum_modern_former_opportunities_20261116_20261122.json --input docs/fixtures/tagum_modern_former_opportunities_20261123_20261129.json --output ABSOLUTE_SCRATCH_FOLDER/Tagum-Modern-Bulletin-Inventory.json
   ```

   For pinned verification, supply one `--expected-sha256` for each input, in the same order: `c392c866eafdeda3363ff1260814377c441ca0a1d9e4bd9b83c264a3d9d60605` and `1c23046235dd30ed7ab1a5b11240bed146dc0ea9d122db943f91a374d10865fe`. Keep this inventory separate from `stage_philgeps_sources.py`, production projections, release folders, scoring inputs and review notes. A later observation never silently overwrites an earlier one.
4. Use exact verified buyer and same-system tender reference. Record optional overlap as a candidate until confirmed with buyer, solicitation and dated source documents. The [modern Award Notices board](https://philgeps.gov.ph/Indexes/getAwardNotices) can look up a known modern bid reference; a blank search is not proof there was no award. It cannot be used to guess a legacy join or map a notice-level award to one lot.

## Worked deadline examples (unscored)

See [separate event observations](fixtures/tagum_deadline_evidence_pair_202611.json). For [modern notice 126253](https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/126253), the [approved supplement](https://philgeps.gov.ph/Indexes/tender_corr_details/126253) lists December 1 at 17:00 PHT as revised submission and December 2 at 09:00 as revised opening. The linked signed PDF on page 2 corroborates the change in opening date from December 1 to December 2; its table does not give a revised submission cutoff. In its explanatory text it references November 30 as the initial cutoff, unlike the original structured notice. Keep that disagreement visible; neither source shows what was enforced.

For [notice 161873](https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/161873), the invitation shows December 1 at 17:00 submission and December 2 at 09:00 opening, while the portal close says December 2 at 08:30. That display difference is not evidence of a legal violation. The portal displays zero supplements on the detail checked; this does not rule out an amendment elsewhere.

## Pre-close evidence seed

We also checked [two Open Opportunities notices](fixtures/tagum_modern_preclose_seed_20261206.json) before their displayed closes, on December 6 at 20:56 PHT. [187997](https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/187997) displayed December 14 at 17:00 and [188142](https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/188142) displayed December 9 at 08:30. That is a dated observation before closing, not evidence they were first visible at the portal's displayed midnight publication time. The two records stay outside the Former Opportunities inventory and scoring. A later check should preserve both observation times and record only explicit dated amendments, not infer them from a changed listing.

## What would make records model-ready

At minimum, verify the acquisition-frame denominator or explicitly bound it; document missing weekdays, filters, exclusions and overlap; preserve first-seen source versions; and verify any amended date or amount against a timestamped official record. Report individually checked detail links, each required publication-time feature's coverage, conflicting or unresolved identities, and abstentions as counts with their denominators. Structured dates being present is not the same as a verified publication-time feature.

Most of these listed records were observed after they closed and only as bulletin rows. Do not use the later status, any later award, or wording visible in a newer revision as publication-time features or as labels. A prospective capture can archive a dated copy at first public observation, track revisions rather than replacing the old bytes, and record unavailable evidence explicitly. Real evaluation still needs a frozen review capacity and independent, blinded reviewer judgments under the [fresh tender pilot](FRESH_TENDER_PILOT.md). No extra bulletin or Sagip Saka records were scored, trained on, or promoted to the dashboard.
