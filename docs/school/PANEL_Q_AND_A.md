# Panel Q&A: Bantay Kontrata Tagum

Use these as answers to rehearse, not claims to read past the evidence. Name the edition and which result you mean: **verified source observation, local software check, synthetic model test, or proposed field evaluation**. The last one is not complete.

## Research question and contribution

### 1. What problem are you solving?

A reviewer has many public notices and limited time to read them. Bantay Kontrata helps decide which records to open first, then connects a review question to the original evidence. It does not replace procurement officers or auditors and does not classify anyone as corrupt.

### 2. What is your research question?

At the same number of review slots, can an explainable queue help a reviewer find more **document-supported follow-up questions** without taking materially more time? We have demonstrated local workflow feasibility and measured sensitivity to controlled edits. The part about actual reviewer yield is a proposed study, not a result.

### 3. What did you contribute beyond the public data and existing algorithms?

We built the review workflow: immutable source editions, date-aware feature comparisons, fixed-budget alternative queues, and a brief that keeps the source facts separate from reviewer notes and model scores. Isolation Forest, TreeSHAP and empirical ranks are not inventions of this project. PeerTail is our task-specific combination of known methods, not a claim of a new state-of-the-art algorithm.

### 4. Why Tagum, and can this generalize across the Philippines?

Tagum is a bounded buyer with identifiable local examples and data we could reconcile. That makes the workflow inspectable. We have not validated weights, categories, reporting coverage, legal context or reviewer behavior in other places. A second city would need its own source audit, held-out period and reviewer study.

### 5. Why not write a few rules, use a bigger model, or train a classifier?

A simple timing rule is a strong baseline and belongs in the comparison. An anomaly model helps rank unusual combinations; a rule helps ask a specific question. A larger or supervised model cannot fix missing, biased outcome labels. An LLM might later point to a passage, but the original source must support the fact. Extra complexity needs to win at the same budget on a fresh cohort.

## Data lineage and integrity

### 6. What does one row represent, and how many records did you use?

The observed legacy edition has **3,395 tender references**, **3,193 official award references** and **11,305 archive award rows**. Reconciliation links 2,198 pairs, yielding **12,300 register rows**: 11,305 + 3,193 − 2,198. These are different datasets and grains, not a sum of unique contracts. **2,531 award rows link to 2,151 distinct tender keys**; 662 award rows lack a bid reference. That is observed linkage, not a city-wide count of awarded tenders. Tender replay used 516 later tenders; 336 DPWH records describe coverage, not holdout size. See the [dataset card](DATASET_CARD.md).

### 7. How did you avoid counting the same procurement twice?

Keep source-system and record-kind identity with each reference. Preserve editions and lot lines separately. For legacy archive-to-official award matches, require a unique two-way match on date, peso amount, normalized awardee and a shared normalized title. If plausible candidates remain, keep them unresolved rather than pick one. Cross-posts between systems require corroboration; a bare reference or similar title is not enough.

### 8. What happens when a field is missing, malformed or contradictory?

Record the reason, keep source observations when appropriate, and withhold an unsupported join, comparison or score. A missing award reference does not show that no award was made. An unknown submission date is not midnight, zero days, or the portal's closing date. Report the denominator excluded and do not treat abstention as a clean outcome.

### 9. Does a portal's closing field tell you the legal bid deadline?

Not necessarily. In [notice 11424537](https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=11424537), the portal close is **26 Nov 2024, 09:00 PHT**, matching bid opening. The invitation listed submission by **25 Nov, 17:00 PHT**. The notice establishes that the displayed fields differ, not what was enforced. Check the signed invitation and any superseding bulletin. See [PhilGEPS's field guide](https://notices.philgeps.gov.ph/geps/helppages/public/help_SplashBidNoticeAbstractUI.htm).

### 10. Why can't you use the total tender budget for a single award?

Scope must match. In the same notice, the **₱323,791** and **₱702,876** lot budgets sum to **₱1,026,667**. An award linked to the notice is not automatically linked to a specific lot. Request a lot-level Notice of Award or comparable official record. Also, a published award amount is not evidence of cash paid, or of overpricing.

### 11. Does the modern PhilGEPS export prove Tagum had no tenders?

No. The checked Q3 file contained **zero verified city matches in that file**, not a census. A separate, bounded November bulletin search yielded 28 displayed Tagum notices; 12 were selected for a blank worksheet, not scored or labeled. Same-quarter sources can differ in format, coverage and identifiers. We stage them separately and require feature/coverage checks before any modern-portal scoring. See the [fresh pilot](../FRESH_TENDER_PILOT.md).

## Modeling and explainability

### 12. What features does the tender screen use?

Peer-relative approved budget, peer-relative portal interval, prior procurement-mode share, prior classification share, and days to quarter end. For reference groups it uses up to 365 prior days, excluding the same day; sparse groups fall back to broader peers. No later award outcome, later status, or reviewer note belongs in tender scoring. Budget and interval are not legal thresholds.

### 13. How did you split data and limit look-ahead?

For the tender replay, earlier 2024 records warm up features and provide **1,101 fit rows**, 2025 supplies **1,476 calibration rows**, and the eligible 2026 evaluation has **516 rows**. Earlier dates only enter peer features. But a retrospective download can include amended values that were not visible on publication day. A prospective claim requires dated, first-seen source versions and auditable amendment history.

### 14. How do Isolation Forest and Extended Isolation Forest differ?

Both isolate observations using randomized trees. Standard Isolation Forest splits along one feature at a time; Extended Isolation Forest can split at an angle through several features. An unusual point tends to need fewer splits. The forest's normalized path-based score is a measure relative to its fitted data, not a probability of wrongdoing.

### 15. What is PeerTail mathematically?

Take the high-budget tail and short-interval tail on peer-relative features. Compare directional distances from training medians using smoothed empirical midranks, then calibrate their ranks on a separate historical period. If the resulting channel scores are `u` (budget) and `v` (timing), the mixed score is `(max(u,v) + 0.10 × min(u,v)) / 1.10`; the timing-only lens uses `v`. Inactive directions contribute zero. The two parts add to the score but are not independent confirmations. See the [model decision](../TENDER_MODEL_DECISION.md).

### 16. What do TreeSHAP, DIFFI and ExIFFI actually explain?

TreeSHAP explains which features move the standard forest's modeled path length away from a reference; the interface maps path length to score. DIFFI-style explanations use tree depth and split imbalance. ExIFFI-style explanations use the extended forest's split directions. They explain model behavior. Even a numerically exact attribution or a lower simulated score does not establish cause, compliance, or a recommended procurement decision.

### 17. What does a score above the cutoff mean?

It means this score crossed a historical calibration reference. Forest flags use a score strictly above the calibrated 95th percentile; the proportion flagged later can differ from 5%. A **26-slot queue** is a separate capacity decision. A high score is not a finding, a low score is not clearance, and a record outside training support should be marked rather than assigned an extrapolated probability.

### 18. Why show multiple rankings instead of one score?

The questions differ. Timing-only is for short observed intervals, PeerTail balances timing and budget, and the incumbent forest ranks broader patterns. The score scales and explanations are not interchangeable. Extra challengers were tested offline, not promoted. Compare queues under the same workload and evidence access, rather than use a majority vote to declare suspicious cases.

## Evaluation and inference

### 19. What were the headline results, exactly?

In the **later nine-workload replay**, on 516 historical evaluation tenders at **26 review slots**, the approximately **2% injection** condition (10 planted edits) yielded family-balanced recall of **58.4% timing, 55.0% PeerTail, 54.3% alternating lanes, 52.4% reciprocal-rank fusion, 43.4% contextual joint rarity, and 4.7% incumbent Isolation Forest**. On the weakest isolated family, PeerTail recovered 20.9% versus timing's 7.2%. A different earlier workload mixes edits differently; do not combine results. See the [replay report](../OVERNIGHT_TENDER_CHALLENGERS.md).

### 20. Why isn't 58.4% the app's accuracy?

Recall here is **planted changes retrieved ÷ changes planted**, averaged across the specified workload families and seeded draws. Synthetic precision at 26 is **planted changes retrieved ÷ 26**. The edited rows are known interventions, not fraud cases; unedited rows are not verified negatives. Family selection favors certain features, repeated draws reuse the same cohort, and neither metric is accuracy on real reviews.

### 21. How do ties affect the results?

On the unaltered edition, timing had **42 tied for its last nine seats**; mixed PeerTail had eight tied for three. A stable tie-break makes the displayed queue reproducible, not more correct. If all 42 tied notices were judged and `m` had supported leads, a uniform tie-break would contribute `9m/42` on average, with range `max(0, 9 − (42 − m))` to `min(9, m)`, plus leads above the tie. Reviewing only the selected nine cannot establish `m`. See the [cutoff audit](../TENDER_QUEUE_AUDIT.md).

### 22. Is the challenger ready to replace the current default?

No. Timing leads on timing-shaped workloads; PeerTail handles some budget-only or mixed questions better. The replay cannot establish real-review advantage, and the tie sensitivity is material. Keep Isolation Forest as the default and show the alternative lenses until a frozen, blinded comparison demonstrates useful improvement and a later untouched period confirms it.

### 23. How would you run the blind reviewer study?

Freeze the time window, source versions, cutoff, data/features, ranking methods, budget, and rubric before outcomes are opened. Pool and deduplicate the compared queues, add a small random outside-queue comparison set, and hide method, score, rank and inclusion route. Give all cases equivalent source access. Prefer two independent reviewers, document disagreement, and adjudicate against a cited source. Keep the known demonstration case outside the study. See the [pilot](../FRESH_TENDER_PILOT.md).

### 24. What outcome would justify promotion, and what if the test is inconclusive?

Compare supported leads per assigned slots, unresolved cases, and reviewer time. A lead needs a specific next verification step backed by an exact source location; unavailable documents stay unresolved. Pre-agree a worthwhile gain and acceptable workload, quantify paired uncertainty with overlap and procurement grouping handled, then confirm on a second period. If evidence is too thin or an uplift is unclear, keep the incumbent. A small control sample does not estimate city-wide recall or fraud prevalence.

## Demonstration, privacy and deployment

### 25. What should I demonstrate if the network or live model fails?

Use the verified local snapshot and the two prepared examples. Explain that the real case is a transcribed source observation; say when you cannot open the link live. The second is fictional and intentionally lacks a verified denominator. Print or preview the evidence-only brief; never fabricate a live score or a PDF result. See the [five-minute demo](DEFENSE_AND_DEMO.md).

### 26. Where do notes go, and why not publish the whole dataset or backup?

Evidence-worksheet notes are browser-local and excluded from the brief; demo worksheets are in-memory. Served case reviews use a separate local SQLite database, with snapshot-scoped notes and revision history. A JSON review export isn't a full SQLite backup. The classroom data kit minimizes columns and uses deterministic pseudonyms, not guaranteed anonymization. Keep notes, keys and backups private; public notices do not automatically authorize republication of every derivative file.

### 27. What does the release verifier prove, and what does it not prove?

If someone alters both the files and their manifest, a self-consistent bundle can still pass its own hash checks. Compare the **manifest digest** with the expected edition ID obtained separately from a trusted channel. A hash-looking folder name is not a trust anchor. This verifies the selected bytes, not the document issuer or its claims. Local checks covered navigation, isolation, restart and backup/restore, not production readiness. See the [acceptance record](ACCEPTANCE_REPORT.md) and [verifier guide](../../tools/evidence-cli/README.md).

### 28. Is the app ready to deploy to an agency?

It is ready for a tested local school demonstration, not an agency rollout. A real pilot needs an approved scope and data handling, staff identity and access controls, HTTPS and a restricted origin, tested backup/recovery, and independent reviewer and operational validation. The institution, not the app, decides role ownership, deprovisioning and retention. A shared review token cannot revoke a single former reviewer; reviewer names are not authenticated identities. No city, BAC, COA or DPWH adoption, approval or endorsement has been verified. See the [operator runbook](OPERATOR_RUNBOOK.md).

### 29. How would you reverse a bad release or recover notes?

Verify and reactivate a previously sealed edition, restart, and check its snapshot ID and case views. Edition rollback changes the data being served, not the SQLite database. For recovery, restore a validated SQLite backup into a new private path and check notes and revision history before switching. A matching-snapshot JSON import restores individual review entries and records a new import event, not the prior audit trail.

**If asked “What do you know for sure?”** We verified a concrete difference in source fields, built a local workflow that preserves the difference, and measured defined synthetic ranking behavior. We have not verified real-world fraud detection, reviewer lift, or institutional deployment.
