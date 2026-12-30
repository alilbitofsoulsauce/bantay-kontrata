# Can reviewers rely on these explanations?

**Use this edition for supervised historical review only.** A reviewer can check which inputs made a record look unusual to a fitted forest. Keep the source documents open. A score cannot establish misconduct, justify an adverse decision, or clear an unflagged case. The bundled history is too old for current intake. The project has yet to demonstrate that its default queue improves human review.

These results cover the bundled Tagum extracts and snapshot `5da970466fa22a3b5da672887ae2b82246948d56bad150f6474a949cd1134846`. Recheck each new build. The assessment leaves the existing ranking and thresholds in place for comparison.

## December 2026 field test

On 27 December in the Philippines, the [open](https://philgeps.gov.ph/Indexes/index) and [former](https://philgeps.gov.ph/Indexes/getFormerOpportunities) mPhilGEPS boards yielded **174 distinct notices** for the City of Tagum. The [captured fields](fixtures/tagum_mphilgeps_nov_dec_2026.json) include the 16 search windows across both boards, source URLs, timestamps, response digests and 13 December schedule supplements. Each notice matched the listing and detail page on reference, buyer heading, procurement mode, classification, publication date and portal close. [Notice 185501](https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/185501) had a blank client field, but the buyer on the listing and detail heading agreed. The boards establish what was displayed, with no guarantee of complete coverage. The [official archive](https://philgeps.gov.ph/CmsHomePages/open-data) still listed both Q4 downloads as pending at capture.

**Operational result.** The original scoring API abstained on all 79 December notices, including 20 open and 59 former opportunities. Its legacy history ended on 26 September. The lookbacks extended 66 to 87 days beyond that history. No live scores, flags or waterfall explanations were returned.

**Separate retrospective experiment.** The [replay](../tools/replay_december_tenders.py) verifies the legacy model against the saved dashboard. It constructs the five inputs from the modern feed alone using 95 November records plus strictly earlier December days. Each test record has 95 to 170 observed predecessors. This shorter reference period cannot replace a full 365-day history. The model and thresholds stayed fixed. Board status, supplements, lot details and later updates were excluded from the feature list. Current notice values may already reflect revisions.

- All four General Support Services notices and none of the 75 Goods notices crossed the Isolation Forest cutoff. Extended Isolation Forest flagged those four plus one Goods notice. Classification frequency led all four Isolation Forest explanations. Those same four were the only cases that lacked enough peers with both matching mode and classification. The sample cannot separate those two effects.
- Switching to 95 November peers for the whole month preserved every threshold decision but changed the leading TreeSHAP feature on 24 of 79 notices. All four IF flags kept the same lead. Single-record and batch outputs agreed. The maximum reconstructed IF score error was below `7.2e-9` across both histories and the 13 date scenarios.
- The 13 approved supplements all moved the listed submission deadline by 16 hours, from 14 December at 5 p.m. to 15 December at 9 a.m. None of those notices crossed either forest's cutoff. Substituting the original submission date for the observed portal close, holding peers fixed, changed six leading explanations and zero flags. This probes date sensitivity. It cannot reconstruct the original portal closing field. See [notice 188355](https://philgeps.gov.ph/Indexes/viewLiveTenderDetails/188355) and its [approved supplement](https://philgeps.gov.ph/Indexes/tender_corr_details/188355).

Keep supplement checks independent of the anomaly queue. These notices share a schedule change and cannot be treated as 13 independent judgments of wrongdoing. A short historical replay cannot establish reviewer benefit, false-positive rates or fraud detection. The reviewed notices should stay out of a future blinded pilot.

Repeat the test using the retained dashboard and Python environment from the [local build](../README.md#run-it-locally). The command reads the pinned capture, uses a temporary review database and prints JSON. It does not change the dashboard.

```powershell
& $py -B tools/replay_december_tenders.py $dashboard
```

## Where the queue can mislead

| Evaluation group | Records | Isolation Forest flags | Extended Isolation Forest flags | Both |
|---|---:|---:|---:|---:|
| Tenders · Civil Works | 19 | 19 | 19 | 19 |
| Tenders · Goods - General Support Services | 23 | 23 | 23 | 23 |
| Tenders · Goods | 474 | 6 | 6 | 3 |
| Awards · same category | 1,146 | 106 | 67 | 63 |
| Awards · citywide fallback | 171 | 0 | 3 | 0 |
| DPWH · held out | 60 | 0 | 2 | 0 |

**Tenders.** In 42 of 48 Isolation Forest flags the strongest path-shortening TreeSHAP contribution was how often that classification appeared in the preceding 365 days. These were all 19 Civil Works and all 23 General Support Services tenders. Within each group, the flag provides no way to pick one notice over another. Agreement between forests offers little independent reassurance here. Compare tenders of similar scope, inspect the actual submission deadline separately from the portal close, and sample unflagged Goods cases.

**Awards.** The fallback group had no Isolation Forest flags. Check whether differences in peer coverage affect the queue before treating it as representative. An absent supplier match describes the available prior extract. It cannot establish that a supplier has never won an award.

**DPWH.** The dashboard displays 336 projects. Of those, 228 were used for training and 48 for calibration. All three Isolation Forest flags came from these two periods. Among the 60 held-out projects, 32 lacked a recorded cost ratio and 36 lacked schedule variance. Check the original project records before interpreting imputed inputs. The global DIFFI comparison is unavailable because the held-out set has no Isolation Forest flags.

Flag rates measure model behavior. Without independently reviewed outcomes they cannot estimate false positive rates, missed cases or reviewer benefit.

## What changes when classification frequency is removed?

**Keep the default for historical comparisons.** Removing the frequency input redistributed the review workload and recovered just one more planted edit across 96 trials. There is no evidence yet that the change improves document review.

The [sensitivity audit](../tools/audit_tender_sensitivity.py) verifies the dashboard against a fresh fit and refits both forests omitting only `prior_class_share`. The 1,101 training, 1,476 calibration and 516 evaluation records stay fixed. Each model recalibrates its own cutoff. Classification still helps define the historical budget comparison group. This experiment isolates the choice to include the frequency feature, without removing every use of classification.

| Tender classification | Original IF flags | IF flags without frequency | Original IF first 26 | IF first 26 without frequency | PeerTail first 26 | Timing first 26 |
|---|---:|---:|---:|---:|---:|---:|
| Civil Works | 19 | 14 | 18 | 12 | 4 | 0 |
| Goods - General Support Services | 23 | 8 | 8 | 6 | 2 | 0 |
| Goods | 6 | 23 | 0 | 8 | 20 | 26 |

The first two columns count every case above the calibrated threshold. The remaining columns compare an equal workload before filtering. Classification frequency led the TreeSHAP explanation for **all 26** of the original first picks. The two IF lists shared 18 records. In eight additional IF fits with seeds 0 through 7, the original model flagged all 19 Civil Works tenders each time. The reduced model flagged 13 or 14.

The budget comparison also matters. For 14 of 19 Civil Works tenders the history contained fewer than 15 tenders with the same mode and classification. Their budget reference included the broader procurement mode. Of those 14, twelve were still flagged by the reduced IF. Check scope, quantities and lot sizes before interpreting budget differences. These counts alone cannot tell us what caused the remaining flags.

**Equal scores at the boundary.** For PeerTail, 8 tenders tied for the last 3 places. For timing, 42 tied for the last 9. A deterministic reference-based tie-break decides membership. Check the tied cases outside the budget before treating the last selected case as more urgent.

The [six-scenario replay](TENDER_MODEL_DECISION.md) planted 10 edits per trial, with 16 paired draws per scenario. Original IF recovered 52 of 960 planted edits (5.42%) and the reduced IF recovered 53 (5.52%). PeerTail recovered 54.69% and timing recovered 58.23%. These scenarios change budgets and posting intervals, which are the signals the two directional lenses use. The trials reuse the same background records. They measure sensitivity to these edits only. The separate challenger experiment below uses a different scenario mix.

To repeat the full comparison from the repository root, use the variables from the [local build instructions](../README.md#run-it-locally). The command reads the retained dashboard and source files and emits aggregate JSON.

```powershell
& $py -B tools/audit_tender_sensitivity.py $dashboard --data .\data
```

## What was verified

The [replay tool](../tools/verify_xai.py) checks the model inputs and refits both forests against the same files. It matches records by ID, compares feature vectors, scores, strict cutoff decisions, TreeSHAP, Local-DIFFI, ExIFFI and consensus, and rescores the displayed scenarios. It checks award and tender ranks, reproduces both alternative tender queues and validates their explanations and tie-breaks. Run it using the [README instructions](../README.md#tests-and-documentation). The generated `validation.json` also includes the refit and sensitivity results.

| Screen | Replayed rows | No unique score-raising TreeSHAP lead | Flagged cases with a scenario | Reached or fell below the IF cutoff |
|---|---:|---:|---:|---:|
| Awards | 1,317 | 173 | 106 | 51 |
| Tenders | 516 | 43 | 48 | 8 |
| DPWH, all periods | 336 | 81 | 3 | 3 |

- Adding the signed TreeSHAP effects to the baseline gives the record's average path length. Shorter paths increase the score. Reconstructing the score from the rounded exported effects differed from direct scoring by less than `8.3e-9` across all 2,169 records. The model uses the direct score for decisions. A tied or absent score-raising contribution gets no lead label.
- On the 154 flagged awards and tenders, substituting the training median for the leading TreeSHAP input lowered the score in every case. Across eight seeded refits, the leading TreeSHAP feature agreed with the original in 97.6% of award comparisons and 98.2% of tender comparisons. Local-DIFFI agreement was 78.2% and 84.1%. Investigate disagreement and avoid relying on a single bar.
- What-if results describe the model's sensitivity to changes in its inputs. Other facts may depend on the changed input. Crossing a cutoff neither resolves a document question nor proves a change is feasible.

## Conditions for an operational pilot

1. Refresh and check source coverage. The scored award archive ends on 8 December 2025 and the legacy tender extract on 26 September 2026. The 365-day lookback excludes the day being scored, so the last possible draft dates under the coverage check are 9 December 2025 and 27 September 2026 respectively. Earlier dates can still have gaps. Verify source versions, dates, supplier identity, comparable budgets, missingness and amendments.
2. Freeze a new time window and follow the [blind tender pilot](FRESH_TENDER_PILOT.md). At equal review capacity, compare the default queue, timing, PeerTail and a random control. Have independent reviewers record document-supported follow-ups and time spent before revealing ranks or explanations. Include unflagged records and predefine a minimum useful improvement. In the existing [synthetic test](OVERNIGHT_TENDER_CHALLENGERS.md), Isolation Forest recovered 4.7% of planted edits in 26 slots, compared with 58.4% for timing and 55.0% for PeerTail. These were artificial edits.
3. Monitor coverage, abstentions, fallback rates, missing inputs, flag rates by group, ranking stability and review outcomes by period. Investigate groups with all or no cases flagged. Pause use if scoring and replay diverge, input definitions change, or the history goes stale. Evaluate awards and DPWH separately before expanding their use.
