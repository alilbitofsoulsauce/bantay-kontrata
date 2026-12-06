# PeerTail: experimental procurement queue ranker

**Status: research-only opt-in.** The existing live scorer and published snapshot are unchanged. This benchmark is not trained on, and does not produce, corruption, noncompliance, or fraud labels. A short observed portal interval may not be the submission deadline. Verify the original documents.

## Run on the project data edition

Use the project's validated Python environment and existing requirements. From the repository root:

```powershell
python -m unittest discover -s tests -p "*peer_tail.py" -v
python benchmark_peer_tail.py --output peer-tail-benchmark.local.json
python rank_peer_tail.py --rank-output "$env:TEMP\peertail-review-queue.csv"
python rank_peer_tail.py --explain-id "REPLACE_WITH_A_HELD_OUT_REFERENCE"
```

Use `--data-dir <directory>` to replay another supplied edition; do not compare revisions without checking the input digest list and temporal coverage. The opt-in queue exports only the top 5% of eligible held-out tenders, with four columns: PhilGEPS reference, experimental score, leading channel, and an outside-training-support flag. Choose a fresh local CSV path; the command refuses to overwrite. Use any exact reference from the CSV with the last command for a local JSON explanation. Neither command changes the dashboard or exports supplier names. Keep reports local unless sharing is separately approved. These commands have no network steps and do not alter the edition.

## Frozen policy

- **Awards:** compare amount relative to its historical peer median in both directions. For a vendor-history channel, take the lower calibrated tail percentile of prior overall vendor share and prior same-category vendor award count: one high number alone cannot make a high joint score.
- **Tenders:** use the upper budget-to-peer tail and the lower observed posting-interval-to-peer tail. Do not turn that interval into a statutory assertion.
- Each feature uses a training median, smoothed empirical midranks against the training distribution, and a rank scale fitted only on calibration rows. Directionally inactive features contribute zero. Extreme values saturate at the support and are marked as outside training support rather than extrapolated. A nonfinite or malformed scoring matrix is rejected.
- Combine the leading channel plus 10% of the other, divided by 1.10. The explanation returns exactly the two numeric terms that sum to the returned ranking score. The score is not a probability or an independent confirmation.
- Compare at the **same top 5% budget** against the released Isolation Forest, Extended Isolation Forest, the maximum calibrated univariate tail (strong simple union), a single focused count/window rule, and the original absolute amount/budget-only rule. The run also reports average precision and paired score direction. Because this replay injects exactly K records each time, precision@K and recall@K are numerically equal here only.
- Award features follow the existing pre-2018 warm-up, 2018–2023 training, 2024 calibration and 2025 evaluation boundary. Tender features follow pre-April-2024 warm-up, April–December 2024 training, 2025 calibration and the 2026 evaluation boundary. Exact observed start and end dates and row counts are in the JSON. The batch model fit does not see evaluation rows. DPWH is not part of this candidate study.
- Freeze replay and tie seeds before scoring (15073 for substitutions, 99041 for ties); timing is non-deterministic. Trial draws use canonically sorted IDs, and equal scores are ordered by a seed/trial salted hash of stable ID, not source file order.
- Replay moderate and original stress magnitudes: awards ×0.25, ×0.5, ×2, ×4 and +4/+12 prior vendor counts (also ×2 combined with +4); tenders ×2, ×4, intervals shortened by 1.5 or 2, and ×2/×4 budgets combined with shortened intervals. Replacements preserve the held-out cohort size. History-burst probes apply only where the existing recorded volume allows the substitution.

The replay measures ranking of known feature edits, not anomaly ground truth on unaltered records. The edits exercise the very features these models use, and the trials overlap. There are no independent replications or user-outcome estimates. A model change deserves a later blinded review study: give reviewers the same time budget and measure source-supported findings, false confident claims, abstentions, and time to disposition.

## Measured on Jervis

Python 3.12.10, NumPy 2.4.6, pandas 3.1.2, scikit-learn 1.9.1. The [full benchmark artifact](peer_tail_benchmark_v1.json) records the input hashes, exact dates, row counts, seeds, each comparator’s result, and timing scope. Six focused contract tests passed.

| Domain | Training | Calibration | Held out |
|---|---|---|---|
| Awards | 7,807 (2018-01-04 to 2023-12-29) | 1,578 (2024-01-03 to 2024-12-28) | 1,317 (2025-01-02 to 2025-12-08) |
| Tenders | 1,101 (2024-04-02 to 2024-12-28) | 1,476 (2025-01-10 to 2025-12-27) | 516 (2026-01-06 to 2026-09-26) |

Equal weight per scenario, measured at the same queue size:

| Domain | Method | Recall at K | Average precision |
|---|---|---:|---:|
| award | PeerTail experimental | 9.7% | 0.096 |
| award | Tail union | 9.8% | 0.099 |
| award | Count/window only | 8.9% | 0.104 |
| award | Amount/budget only | 8.2% | 0.085 |
| award | IF | 12.3% | 0.108 |
| award | EIF | 9.5% | 0.113 |
| tender | PeerTail experimental | 48.9% | 0.523 |
| tender | Tail union | 34.9% | 0.382 |
| tender | Count/window only | 52.8% | 0.528 |
| tender | Amount/budget only | 12.2% | 0.131 |
| tender | IF | 4.3% | 0.109 |
| tender | EIF | 4.4% | 0.137 |

### Scenario comparison

The “best comparator” columns can describe different methods; they are a breakdown for diagnosis, not a deployable policy that knows the injected scenario.

| Domain | Injected change | K | PeerTail recall | Best comparator recall | PeerTail AP | Best comparator AP |
|---|---|---:|---:|---|---:|---|
| award | Amount ×0.25 | 66 | 9.6% | Amount/budget only 8.9% | 0.104 | Amount/budget only 0.098 |
| award | Amount ×0.5 | 66 | 4.1% | IF 6.1% | 0.061 | Amount/budget only 0.064 |
| award | Amount ×2 | 66 | 8.6% | Amount/budget only 9.7% | 0.074 | Amount/budget only 0.078 |
| award | Amount ×4 | 66 | 15.1% | Amount/budget only 17.6% | 0.137 | Amount/budget only 0.147 |
| award | Vendor history +4 | 45 | 7.8% | IF 12.2% | 0.078 | Count/window only 0.130 |
| award | Vendor history +12 | 25 | 10.0% | IF 27.5% | 0.108 | EIF 0.298 |
| award | Amount ×2 and history +4 | 45 | 12.9% | IF 14.4% | 0.111 | Count/window only 0.130 |
| tender | Budget ×2 | 26 | 14.9% | Tail union 12.0% | 0.136 | Tail union 0.109 |
| tender | Budget ×4 | 26 | 24.8% | Tail union 20.0% | 0.256 | Amount/budget only 0.227 |
| tender | Window ÷1.5 | 26 | 44.0% | Count/window only 58.9% | 0.439 | Count/window only 0.645 |
| tender | Window ÷2 | 26 | 60.1% | Count/window only 82.7% | 0.632 | Count/window only 0.797 |
| tender | Budget ×2 and window ÷2 | 26 | 71.6% | Count/window only 82.5% | 0.807 | Count/window only 0.804 |
| tender | Budget ×4 and window ÷2 | 26 | 77.9% | Count/window only 82.0% | 0.869 | Count/window only 0.802 |

### Model decision

**Keep Isolation Forest as the application default.** The candidate improves tender ranking versus the general tail union and forests in this synthetic replay, especially when pricing and timing are jointly changed. It loses to the focused window rule on both macro metrics: it spends queue slots on unusual budgets in window-only scenarios. On awards it loses to models that rank historical vendor bursts well, including the 12-award burst case (10.0% recall versus 27.5% for Isolation Forest). The simplest usable policy may be different for a window-led review than for a combined queue; revisit promotion only after blinded review with documented outcomes.

In five warm rank-only batches, PeerTail and its simple tail comparators took a median 1.91 ms across all 1,317 awards and 0.48 ms across all 516 tenders. Axis-aligned Isolation Forest took 53.31 ms and 27.86 ms. These are one laptop run, not endpoint latency benchmarks, and exclude source loading, feature engineering and SHAP.
