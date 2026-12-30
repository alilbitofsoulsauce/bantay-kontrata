# Fresh Tagum tender pilot: from source files to a blind comparison

For the later source research and reusable checks on the two November captures, see the [fresh bulletin evidence inventory](BULLETIN_EVIDENCE_INTAKE.md). The original 12-case worksheet below is unchanged.

**Purpose.** Ask which queue, at the same review capacity, yields more *document-supported follow-up questions* with an acceptable review workload. This is not a fraud classifier or a legal-compliance test. A successful import is not a successful model evaluation. Keep raw files, worksheets, coordinator keys and reviewer notes outside the release and live review database. This runbook does not contain human labels or authorize publication.

## 1. Freeze the question before opening new outcomes

Record the following in a dated pilot manifest: official buyer identity and allowed verified aliases; included portals and their coverage; chronological start/end (Asia/Manila); triage time definition; input, policy and model hashes; budget; tie-break rule; random control seed; permitted evidence types and observation horizon; exclusion rules; and what result would justify a second test. Use the first untouched **complete** time window after the period used for model choice. Do not add the known Pagsabangan case, known training fixtures, or handpicked illustrative notices to a blind test.

Choose a decision time that matches the claimed use. For a period-end review queue, score at the declared roster freeze, not using records or revisions discovered later. For a publication-time claim, freeze **each notice's original** public facts at publication. Select the cohort by publication, not by whether it later closed, had an award, kept accessible attachments, or appeared suspicious. A search of Former Opportunities alone is a closed-notice workflow sample, not the denominator of all posted tenders. For outcome evidence allow the same stated follow-up horizon per notice (for example, the first 30 days after its triage date); leave not-yet-mature outcomes pending. Store UTC and local event time, original precision, version, retrieval timestamp, official URL and file hash. Retrieval date is not proof of earlier availability. If a publication-time snapshot cannot be reconstructed, use the case only in a clearly marked retrospective or prospective-collection exercise.

## 2. Audit identity, coverage and model inputs

1. Retrieve each offered stream from the [official PhilGEPS downloads page](https://philgeps.gov.ph/CmsHomePages/open-data). If using the [modern bulletin](https://philgeps.gov.ph/Indexes/getFormerOpportunities), record query dates, filters, total count, pagination and accessible results. Record unavailable streams explicitly. Never treat a listing without a downloadable file as a zero-row release.
2. Stage each system and edition separately. Record source, quarter, SHA-256, raw buyer label, record kind, reference, raw values, source-specific route and lot identifiers. Key by **system + kind + reference**; keep edition/provenance separately. Do not collapse distinct buyers merely located in Tagum, name variants without official corroboration, or identical reference numbers across systems. Where two postings may be the same procurement, keep them linked for inspection and count one independently reviewed opportunity only when source evidence supports it; unresolved cross-post groups should not cross training/evaluation or count as independent wins.
3. Check the meaning, units and granularity of all five existing tender inputs. They depend on budget in PHP, posting-to-portal-close *calendar days*, procurement mode, classification, and publication day of quarter. Remove award amounts, known later revisions, final status, review notes and later attachments from scoring. Preserve announced submission deadline, form-sales cutoff and opening time as **separate** events. Never substitute one for the portal close. If separate lots repeat the tender total or if the notice instead contains only lot budgets, verify the tender-level amount against official evidence; do not sum repeated amounts or assume an award-to-lot match.
4. Freeze original fitted parameters and historical calibration. The existing feature builder looks back 365 days, excluding the same day, and falls back to broader peers when fewer than 15 mode-specific records exist. Document per-system history coverage, unknown modes/classes, fallback group and sample size, missingness, date precision, tied scores and values outside training support. An “all city” fallback on a sparsely captured *single feed* is not a validated all-city baseline. Never silently refit, reuse a later quarter revision as historical truth, or let rows from the other source duplicate the peer history. If fields are not demonstrably equivalent, abstain from scoring that stream. If mapping and prior coverage pass, score modern records in a separate **shadow cohort** with the frozen model; compare performance within source before proposing a mixed-source queue. Report abstention and coverage denominators.

### Running the intake (stages evidence only)

From the repository root, with two downloaded local CSVs and an output path **outside** the checkout:

~~~shell
python stage_philgeps_sources.py --input legacy 2026Q3 PATH_TO_LEGACY.csv --input modern 2026Q3 PATH_TO_MODERN.csv --output ABSOLUTE_SCRATCH_FOLDER/intake.json
~~~

Add `--probe` and choose a different output filename to record only headers and file digests, including for unknown schemas. A full stage is not a claim that both files were online, covered identical publication dates, or contained eligible city cases. The modern export is not guaranteed to supply a resolvable public-notice URL from the numeric reference; verify each official link through the appropriate bulletin before sending evidence to reviewers. The intake JSON does not produce scores or review outcomes.

### A 12-case dry run that can be done now

The [bounded modern bulletin fixture](fixtures/tagum_modern_former_opportunities_20261116_20261122.json) records 28 distinct displayed closed notices from the city buyer for publication dates 16–22 November 2026. That is one official portal, one status, one stated filter and one retrieval, not certified coverage of every city posting. [Notice 143437](https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/143437) has a [separate amendment record](https://philgeps.gov.ph/Indexes/tender_corr_details/143437); use it as a worked example of why a retrospective portal close does not prove the original publication-time close. Do not blind-test it.

For a **source-routing usability check only**, set 143437 aside. Sort the other distinct references by SHA-256 of the literal UTF-8 string `tagum-doc-dry-run-v1|modern|<decimal reference>`, using the reference as a hash-tie breaker, and take the first 12. Use a copy of the [blank worksheet for those exact 12 notices](fixtures/tagum_modern_rubric_dry_run_12.csv) outside the checkout; its [sampling and field metadata](fixtures/tagum_modern_rubric_dry_run_12.metadata.json) define the operational checks, not lead labels. Do not replace unreachable notices. For each selected row open the official notice, locate or mark missing each relevant event, distinguish the field's date and time precision, check amendment/attachment availability, and record official URL, evidence date, page/section and minutes spent. Mark original-date reconstructability as yes/no/unknown **without assigning a follow-up or fraud label**. Report the number attempted out of 12, number of links/attachments retrievable and fields recoverable. These human-examined examples stay out of any untouched test. Using 26 of these 28 would occupy ~93% of this display, not a 5% review queue.

## 3. Allocate review slots and controls

Preselect incumbent Isolation Forest, portal-interval lens, and mixed PeerTail. Freeze exactly one ranked list per method per declared cohort; an aggregate retrospective top-K does not represent real-time top-K selection. Freeze IDs, scores, ordering, reasons for exclusions and capacity *before* reviewers see the records. When a method has too few active cases, report unfilled seats; do not convert abstentions to picks or silently reduce K after observing results.

- **Workflows only:** a dozen older independent cases can train the rubric; a few fresh source examples can test routing. Neither supports a winner.
- **An absolute 26-seat pilot:** every method needs at least 26 active candidates to compare equal, filled queues, and meaningful differences need unique selections. With full adjudication, review the deduplicated union once, plus up to 12 randomly sampled opportunities outside *all* queues; record pool size and inclusion probability. The maximum workload is 78 unique queue cases + 12 controls = 90 unique cases per reviewer (before a separate optional full cutoff-tie audit). Fewer cases suffice when queues overlap. If queues coincide there is no contrast at that cutoff; if no controls exist, report it.
- **A 5%-capacity policy:** K=26 is roughly 5% of **520** eligible notices, not of 40. If the fresh fixed period is small, report the actual K/N or predeclare a different 5%-capacity design before inspecting labels. Do not call a 26-of-40 experiment a deployment-like 5% queue. No minimum data count alone supplies statistical power: unique queue differences, lead frequency, independent periods, unresolved cases and per-reviewer variance matter.

### Existing CLI and its boundary

`blind_tender_review.py` can freeze a verified, *legacy, numeric-reference* dashboard and draw a blinded comparison between **two** methods. See [tested commands](BLIND_TENDER_REVIEW.md). Its four strata include the records in neither of those two queues; that is not a control pool outside three queues. It requires each queue to fill K and its worksheet contains no timing column. Its date-only `--as-of` remains retrospective. The optional [as-seen dashboard receipt](BLIND_TENDER_REVIEW.md#optional-freeze-what-the-coordinator-had-captured-by-a-cutoff) can bind an exact local dashboard dataset to a cutoff. It does not reconstruct what an individual notice originally showed, establish publisher visibility or a legal deadline, or make this a fresh multi-source review. Keep actual effort and adjudication in the [private measurement sidecar](#optional-measure-actual-reviewer-effort), not new columns in the existing worksheet.

**Do not** pass a modern staged manifest to this CLI, strip source prefixes, edit its worksheet columns, invent decimal PhilGEPS IDs, or join two independent sample keys as if they were one sample. For a fresh multi-source, three-method comparison, first require a source-aware roster and review packet (manual coordinator preparation is acceptable): source-explicit evidence identity, common union + controls, distinct opaque review IDs, one frozen evidence bundle per case, separate private mapping and time/adjudication sheet. Keep the mapping away from reviewers. If this is not available, stop after a source/coverage report or use the documented legacy pairwise workflow on a compatible sealed edition. A data intake tool is not a scoring or blinded-evaluation adapter.

## 4. Review, compare and stop

Two reviewers independently classify the same source bundles without method, score, rank, control status or the other reviewer's decision. Use `follow_up_supported` for a specific source-cited discrepancy with a concrete verification question; `no_follow_up_supported` only after sufficient evidence was examined; and `insufficient_evidence` for missing or conflicting evidence. Leave unfinished rows pending. Capture official document, section/page and version, original dispositions, active minutes and later adjudication. With only one reviewer label the result feasibility, not independent validation. Do not present model/assistant judgments as independent human validation.

Report supported leads per K seats, unresolved/pending and underfilled counts, case overlap, abstentions, active minutes and leads per reviewer-hour. A shared case contributes to each queue's potential yield but is adjudicated once per reviewer for actual labor. Show paired differences with overlap removed; unresolved/unsampled cases are not negatives. With partial coverage give logical ranges and, only for a known probability design, design-weighted estimates; these ranges are not confidence intervals. The outside sample is descriptive, not a population fraud-rate or recall estimate. Break results out by source and describe coverage; a new source appearing at the same time as a model change confounds the comparison.

Keep deterministic tie choices as the primary observed result. For s seats tied among n candidates, only if **all n** have been judged and m support follow-up does a hypothetical uniform tie break give expected s*m/n leads from this block (range max(0,s-(n-m)) through min(s,m)). Add the above-cutoff leads separately. If necessary, report a tie-only sensitivity result, not a new deterministic queue.

### Optional: measure actual reviewer effort

Keep the four-column blinded worksheet unchanged. Use a separate private coordinator CSV, one study design per file. Use opaque allocation, reviewer and case IDs rather than names; keep the CSV, mappings, adjudication records and source copies outside the checkout and release.

- **Ranking study (`ranking`):** Same frozen pool and review budget, with the deduplicated union reviewed blind to rank and method. Use the blinded comparison for queue yield. A shared case may count toward both queues’ potential yield; don’t duplicate its actual review time across conditions.
- **Interface study (`ui`):** Same fixed case pool, evidence, rubric and time cap. Randomize or counterbalance which reviewers see which cases and interfaces, balance order, and avoid repeat exposure to the same case per reviewer. Keep independent adjudicators blind to interface assignment. This doesn’t test which ranking selects better cases.

#### Coordinator check: did both interfaces offer the same evidence?

For a fixed-evidence UI comparison, check the **copies offered**, not whether reviewers cited the same page. The dashboard receipt identifies the dataset; the assignment roster identifies who was assigned each case. Neither identifies the documents in a delivery. This is a manual check, not a new worksheet column or a check performed by `reviewer_measurement.py`.

1. **Before assignment**, freeze a private inventory for each opaque case ID. For every expected document, list its role, version and SHA-256 of the captured bytes, or explicitly mark the item unavailable at freeze. Keep master copies, the inventory and the allocation crosswalk in private coordinator storage outside the checkout and release. Give reviewers only their blinded packets. A matching digest checks bytes, not authorship or when they were first available.
2. **At handoff**, use each allocation ID to find its expected case inventory. Independently list the items actually offered in that allocation's packet and hash those copies. Compare each packet to the frozen inventory, including unavailable items. Mark **matched** only for the same complete inventory; log extra, omitted or substituted items as **delivery deviations**. If the delivered copies cannot be checked, record **unknown**, not matched. Never overwrite the original inventory to make a later packet match.
3. **During review**, record separately whether the reviewer could open the material and which version and locator they actually cited. A matched packet does not establish access, complete coverage or a finding. Retain all assignments and report deviations and unknowns by condition; don't attribute the affected contrast to the interface. If measuring source discovery instead, declare that different question before review.

**Synthetic rehearsal.** Case `C7` has notice `N1` and bulletin `B1` (version labels below stand for verified fixture copies). Allocations `Q1` and `Q2` go to different reviewers under A and B. If both packets match the inventory, Q1 may cite N1 and Q2 may cite B1: both deliveries **match**. If Q2 instead receives a later bulletin `B2` or lacks B1, record a **delivery deviation** for Q2 even if both reviewers cite N1. Keep Q2 assigned; this is neither an interface gain nor evidence of no discrepancy.

#### Record attempts and check assignment coverage

Predefine what `A` and `B` mean; the tool does not assign conditions. Run from the repository root:

~~~shell
python -B tools/reviewer_measurement.py --attempts PRIVATE_FOLDER/reviewer-attempts.csv
~~~

Use the exact header below. Each allocation ID is unique; case and reviewer IDs may repeat across allocations.

~~~text
design,condition,allocation_id,reviewer_id,case_id,attempt_status,elapsed_seconds,coordinator_disposition,source_version,source_sha256,evidence_locator,unsupported_assertion,coverage
~~~

- Include source-checking time in actual positive whole seconds for `completed`, `inconclusive`, `timeout` and `abandoned`. For `not_started`, leave time and all three source fields blank; use `unresolved` and set `unsupported_assertion` and `coverage` to `unknown`.
- Only completed attempts can be `confirmed_discrepancy` or `not_confirmed`; otherwise use `unresolved`. Confirmation follows independent adjudication and requires a source version, its SHA-256 and a locator (such as page or field). `not_confirmed` is not a verified negative. The tool checks entries, not the documents or their authenticity.
- Assess unsupported assertions separately (`yes`, `no`, `unknown`) from coverage (`complete`, `partial`, `none`, `unknown`). Inconclusive or missing evidence is not automatically an unsupported assertion.

The JSON reports actual logged work overall and by condition, including elapsed time, coverage, unsupported assertions and distinct cases with a confirmed discrepancy. Distinct-case subtotals can overlap. Minutes per confirmed case use all logged attempt time, including unsuccessful attempts; the ratio is `null` (unknown), not zero, if no case was confirmed. Disclose missing attempt logs separately. The sidecar does not estimate a comparative effect, establish wrongdoing or supply a pilot verdict.

**Optional: check the attempt log against the assignment roster.** Keep the predeclared roster private alongside the attempt log. Use the exact roster header `design,condition,allocation_id,reviewer_id,case_id`, with one row per assignment. Run:

~~~shell
python -B tools/reviewer_measurement.py --attempts PRIVATE_FOLDER/reviewer-attempts.csv --roster PRIVATE_FOLDER/reviewer-roster.csv
~~~

A roster row is an assignment, not a started review. Every logged row must match a roster assignment; unassigned or mismatched rows are rejected. The extra `roster` report lists assigned, logged, missing and explicitly `not_started` allocations overall and for `A` and `B`. The usual `attempts` count still counts only logged starts. A missing log is not a known non-start, zero minutes or a negative outcome. `coverage_complete` means that every assignment has a log row, not that every review was completed or the evidence was sufficient. Assignment-based rates count only logged confirmations; effort still uses logged attempts. Omitting `--roster` preserves the original report. Neither mode changes the blinded worksheet or determines whether a queue or interface works better.

#### Did the evidence support the reason the record was flagged?

Before review, the coordinator freezes one criterion per assignment. Give it an opaque `criterion_id` and keep its definition, applicable case, source editions, required fields and amendment rules in a private key. For a timing flag, for example, the question might be whether the portal and the final applicable notice give different **submission deadlines**. A short posting interval, or a different date for bid opening, does not answer that question. Do not change the criterion to fit a discrepancy found later.

Keep the flag plan and key out of the reviewer packets. Reviewers get the same blinded worksheet and evidence as before, without the flag, rank or criterion. Once their decisions and citations are frozen, the coordinator compares each cited discrepancy with the original criterion. Keep any useful discrepancy in the ordinary report even when it does not explain the flag.

Run the optional report with all four files:

~~~shell
python -B tools/reviewer_measurement.py --attempts PRIVATE_FOLDER/reviewer-attempts.csv --roster PRIVATE_FOLDER/reviewer-roster.csv --flag-plan PRIVATE_FOLDER/flag-plan.csv --flag-adjudications PRIVATE_FOLDER/flag-adjudications.csv
~~~

The plan header is `design,condition,allocation_id,reviewer_id,case_id,criterion_id`. Include every roster assignment once. The adjudication file uses the same header followed by `,outcome`; it can omit assignments not adjudicated. Use one of these outcomes:

- `matched`: the cited discrepancy meets the frozen criterion. `unrelated_discrepancy`: the cited discrepancy is real but concerns something else. Both require a completed, coordinator-confirmed discrepancy, a version, digest and locator, and partial or complete coverage. An unrelated discrepancy leaves the flagged question unresolved.
- `assessed_no_match`: a completed, cited review with complete coverage is logged as `not_confirmed`. This records what the review did not support, not proof of compliance. Use `unassessed` (or omit the adjudication row) if the criterion cannot be judged, including when a relevant amendment is missing.

**Synthetic example:** Three assignments cover three distinct cases. In the first, the applicable notice confirms a deadline discrepancy. In the second, the reviewer confirms an amount discrepancy unrelated to the deadline. The third lacks the necessary amendment. The ordinary result is **two cases with a supported discrepancy**. The flag-specific result is **one match in three assignments** (33.3 per 100 assigned), one unrelated discrepancy and one unassessed. Only one citation per assignment is classified; the latter two assignments do not establish whether the deadline flag was correct.

**Private coordinator example:** The same bid and clock rule can produce separate leads for October 19 and October 20. If the frozen criterion concerns October 19, a verified citation that supports only October 20 is `unrelated_discrepancy`. It does not rule out the October 19 lead, especially if that evidence was unavailable. Freeze the exact source versions and locators offered for the criterion in the private key, not in the blinded worksheet or aggregate report.

The `flag_adjudication` report gives outcome counts and matches per 100 assigned, overall and by condition. Missing adjudications stay in the denominator; an empty group has no rate. The report checks the file relationships, not the documents, when the plan was frozen or whether reviewers received the same evidence. It does not measure corruption, detector accuracy or prospective performance.

**Promotion gate:** before unblinding, choose an operationally meaningful minimum improvement in supported leads per fixed budget and a time ceiling. Do not switch if evidence is incomplete, methods tie, the gain disappears with plausible unresolved or tie outcomes, one source drives an unexplained shift, or reviewer-time tradeoffs exceed the agreed cap. Replicate a useful advantage on a second untouched chronological period. Until then preserve the incumbent and report experimental lenses separately.

Background: [active testing and evaluation sampling](https://proceedings.mlr.press/v139/kossen21a.html); [avoiding data leakage](https://scikit-learn.org/stable/common_pitfalls.html#data-leakage); [PhilGEPS field help](https://notices.philgeps.gov.ph/geps/helppages/public/help_SplashBidNoticeAbstractUI.htm).
