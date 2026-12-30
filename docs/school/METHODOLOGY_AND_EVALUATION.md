# Methodology and evaluation

**Project:** Bantay Kontrata Tagum, an explainable procurement review prototype. **Evidence base:** the local Tagum edition and experiments documented on 6 December 2026. This report describes the prototype and its evaluation; it is not an audit opinion, a city deployment, or a legal determination.

## Research question and scope

At a fixed review capacity, can an explainable, date-ordered triage system prioritize unusual procurement records and route a reviewer to primary documents, without treating an anomaly as a verdict? This study answers the **software feasibility** and **synthetic sensitivity** parts of that question. A separate blind reviewer study is required to answer whether the ranking improves actual document review.

The study area is the city buyer in the official PhilGEPS extracts; the historical award archive and DPWH context are separate sources. The system does not score individual integrity, infer corruption or bidder counts, authenticate documents, establish statutory compliance, or claim generalization to other cities. It does not establish use, endorsement, or approval by the City of Tagum, BAC, COA, or DPWH. Read the companion [dataset card](DATASET_CARD.md) for the unit of observation, source grain and coverage.

## Pipeline and controls

1. **Acquire and preserve.** Retain source type, raw file digest, release, original row reference and official link where known. The letter case and punctuation of an agency label, a portal reference, and a procurement opportunity are not interchangeable. Keep 1.5 and mPhilGEPS source identities separate; a modern file with zero verified city rows is not a city with zero procurement activity.
2. **Project release rows.** Repeated quarterly rows and lot observations are not independent tenders. The projected legacy CSVs group by positive reference and retain nonblank conflicts instead of averaging conflicting values or silently guessing. Awards may link to a tender at the tender grain only when a valid source reference exists. Historical archive reconciliation accepts a unique two-way match on date, amount, normalized awardee and a shared normalized title; plausible matches remain possible overlaps.
3. **Engineer features using earlier observations.** Tenders use approved budget relative to a peer median, posting-to-portal-close interval relative to peers, prior mode and classification shares, and days to quarter end. Use up to 365 prior calendar days, strictly excluding the same day. Budget peers use mode plus classification where supported, then mode, then broader city history; timing peers use mode then broader history. The specific peer minimum is 15; fallback is not evidence of equivalence. Awards use peer-relative amounts, prior vendor activity and category context (365-day and 30-day windows), and quarter timing. No later award outcome is a tender input. DPWH is a retrospective infrastructure screen with contract cost/ABC, peer budget, schedule variance, planned duration and earlier barangay concentration; training-only imputation must not be confused with an observed date or amount.
4. **Fit, calibrate, evaluate.** Fit each forest on earlier training rows; fit EIF scaling and DPWH imputation on training only. Set the forest alert threshold at the upper-tail calibration cutoff (95th percentile, with strictly greater evaluation scores flagged); separately freeze an equal-budget ranking to compare methods. Calendar order prevents leakage from future and same-day peer rows, but an extract collected later may contain revisions. It cannot establish what the reviewer could see on original publication day. Completion information on infrastructure is retrospective, not a predictor available before completion.
5. **Explain, then verify.** Standard Isolation Forest uses axis-aligned random splits, while Extended Isolation Forest uses oblique hyperplanes. A shorter path suggests unusual inputs relative to the fitted reference, not a probability. TreeSHAP attributes the Isolation Forest's adjusted path length and the display maps it to score; DIFFI and imbalance-weighted importance are structural model explanations, and ExIFFI-style oblique importance explains splits in the extended forest. None establishes causation. A bounded counterfactual answers a model-only “what if”; it is not advice to change a procurement decision or avoid scrutiny. Observed portal timing, actual announced bid deadline, opening time, evidence disposition and review notes are separate.

## Chronological evaluation design

| Stage | Warm-up and training | Calibration | Evaluation used in this study |
|---|---|---|---|
| Tender financial/timing inputs | 302 warm-up tenders before 1 April 2024; training 1,101 usable rows, 2 April–28 December 2024 | 1,476 rows, 10 January–27 December 2025 | 516 rows, 6 January–26 September 2026 |
| Archive awards | 2017 warm-up; 2018–2023 training | 2024 archive | 1,317 archive awards in 2025; official matches add evidence context, not labels |
| DPWH infrastructure | 228 contracts dated 2016–2021 | 48 contracts dated 2022–2023 | 60 contracts dated 2024–2025; 336 overall in descriptive maps, not 336 held out |

The tender counts and exact dates are in the [replay artifact](../tender_diversification_replay_v1.json), and the original stage-level observations are in [validation.json](../../review/validation.json). The same 516 tenders were used for several comparisons; they are not a fresh independent confirmation of the selected lenses.

**Rankers.** The dashboard retains incumbent Isolation Forest plus two opt-in tender lenses. PeerTail uses training-centered empirical directional tails for high peer-relative budgets and short peer-relative portal intervals, with a scale fitted on calibration data. The mixed score combines the leading calibrated contribution with one-tenth of the other, divided by 1.10; inactive directions contribute zero. The timing lens ranks timing alone. A fixed stable tie-break reproduces the order but does not make any tied case more important. Contextual joint rarity, alternating budget/timing lanes, and reciprocal-rank fusion stayed research-only; no award or DPWH model promotion resulted. See the [model decision](../TENDER_MODEL_DECISION.md) and [challenger methods](../OVERNIGHT_TENDER_CHALLENGERS.md).

## Findings: three different kinds of evidence

### 1. Synthetic ranking and technical diagnostics

The corrected replay always ranked all 516 records at **26 seats** (about 5% capacity); 10, 26 or 52 rows received deliberately planted budget, timing, or joint alterations. Trial draws were seeded and shared across methods. In the later nine-workload replay, the table below reports equal-family recall of planted changes at **10 edits**, rounded to one decimal. Recall is hits divided by edits; precision is hits divided by 26. Unedited examples are not verified clean records, and overlapping repetitions are not independent replications.

| Method | Family-balanced synthetic recall | Weakest isolated family |
|---|---:|---:|
| Observed portal interval only | 58.4% | 7.2% |
| PeerTail | 55.0% | 20.9% |
| Alternating budget and timing lanes | 54.3% | 10.3% |
| Reciprocal-rank fusion | 52.4% | 11.9% |
| Contextual joint rarity | 43.4% | 13.4% |
| Isolation Forest incumbent | 4.7% | 2.2% |

The simple timing lens did well for timing-shaped edits. PeerTail recovered more of its weakest isolated edit family. The [separate six-scenario experiment, v2](../tender_policy_full_cohort_v2.json) corrects the raw comparator to use observed calendar days. The [archived v1](../tender_policy_full_cohort_v1.json) called its peer-normalized interval comparator raw. These six-scenario results have a different workload mix and must not be pooled with this table. Not one result is an estimate of real anomaly, fraud or noncompliance detection.

On untouched records, the timing-only cutoff tied **42 tenders for nine seats**; mixed PeerTail tied **eight for three**. Both filled 26 seats. Timing and incumbent had zero overlap at this capacity even under alternative timing tie-breaks. Mixed PeerTail's overlap with incumbent is three to five depending on the tied cases. These are exact selection properties, not quality measures. See the [sealed queue audit](../TENDER_QUEUE_AUDIT.md).

Technical checks address implementation only. On historical rows, maximum tender TreeSHAP path-additivity error was approximately 3.91 × 10⁻¹⁴ and the mean rank Spearman was 0.976 across eight refits ([validation report](../../review/validation.json)). Stable or numerically exact explanations need not be correct statements about the external world. The Jervis overnight challenger checkpoint passed 118 automated project tests before the subsequent intake work. The test count is a historical verification point, not the current suite size or human-study sample. Re-run the [local validator](../../tools/validate_project.py) for the current checkout.

### 2. Real-document demonstration, not outcome validation

[Official notice 11424537](https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=11424537) for Pagsabangan reports a **25 November 2024, 5:00 p.m.** bid-submission deadline and a **26 November 2024, 9:00 a.m.** bid-opening time (Asia/Manila); the portal close matches the opening time in that notice. Two line-item budgets, ₱323,791 and ₱702,876, sum to the displayed tender budget of ₱1,026,667, with no supported award-to-lot assignment from the notice alone. This verifies the importance of separating events and amounts. The evidence workspace also has one clearly fictional unresolved case; it is not mixed into the official dataset or used as a label. The [two-case workflow](../v2-evidence-workflow.md) shows what the reviewer can cite.

### 3. Human evaluation is planned, not completed

Use the [fresh tender pilot](../FRESH_TENDER_PILOT.md) to pre-register a new window, time-stamped original features, models, capacity, evidence horizon and rubric. Two independent reviewers, blinded to model and rank, review the union of the queues and a random outside-queue comparison sample. Report supported follow-ups per review seat, unresolved cases, elapsed minutes, overlaps and tie sensitivity; these are review usefulness measures, not fraud prevalence or recall. The modern 28-notice closed-listing fixture and blank 12-case worksheet test retrieval and reconstructability only. No completed independent reviewer outcomes, recruitment, agreement statistic, validated lead yield or adoption is claimed. Keep the current default until a meaningful gain is replicated in a second untouched period.

## Reproduction and references

- From the root, in the pinned Python 3.12 validation environment with Node available, run `python -B tools/validate_project.py all` for isolated tests and rebuild. Build outputs are temporary. Sealed editions and the [Rust verification tool](../../tools/evidence-cli/README.md) support integrity and rollback checks, not source authentication.
- Synthetic benchmarks: `python -B benchmark_tender_challengers.py --help` and the [machine-readable replay results, seeds and input hashes](../tender_diversification_replay_v1.json). Reuse those hashes when comparing results; report any different inputs, runtime or method version.
- Methods: [Liu et al., Isolation Forest](https://doi.org/10.1109/ICDM.2008.17); [Hariri et al., Extended Isolation Forest](https://arxiv.org/abs/1811.02141); [Lundberg et al., tree feature attribution](https://arxiv.org/abs/1802.03888); [Carletti et al., DIFFI](https://www.sciencedirect.com/science/article/pii/S0952197622007205); [Arcudi et al., ExIFFI](https://www.sciencedirect.com/science/article/pii/S0952197624015677).
- Review and timing context: [PhilGEPS notice field guide](https://notices.philgeps.gov.ph/geps/helppages/public/help_SplashBidNoticeAbstractUI.htm); [Open Contracting Partnership indicator guide](https://www.open-contracting.org/resources/red-flags-in-public-procurement-a-guide-to-using-data-to-detect-and-mitigate-risks/); [Cardinal R003](https://cardinal.readthedocs.io/en/latest/cli/indicators/R/003.html) distinguishes document availability to submission from generic portal timing. Cardinal's default threshold is not a Philippine legal rule.
