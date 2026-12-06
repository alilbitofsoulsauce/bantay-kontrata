# Tender-ranking challengers: results and how to try them

**Decision: do not change the live default.** Keep the published timing-only
view for a focused timing pass and PeerTail for a review that needs stronger
budget coverage. Treat all new methods as local research candidates until
blinded reviewers establish whether they improve document-supported follow-up.

## What was implemented

- **Contextual joint rarity** estimates how often historically comparable
  tenders had a budget at least this unusual and an observed portal interval
  at least this short. Small procurement-mode/classification groups borrow a
  fixed amount of evidence from broader groups. The model fits on the frozen
  training period, does not refit on the evaluation batch, and reports
  directional contributions and the training support it used. Unknown or
  invalid features can cause an abstention. The score is not a probability of
  misconduct. This is a project-specific method inspired by joint tail
  modeling and contextual anomaly detection, not an implementation of COPOD
  or the published conditional-anomaly algorithm.
- **Alternating review queue** selects unique tenders by alternating a
  budget-led lane and an observed-interval-led lane under one shared capacity.
  It has no combined anomaly score. The benchmark tests **reciprocal-rank
  fusion** separately as another way to combine the two orderings.
- **Cutoff audit** independently checks the sealed existing release. The
  mixed PeerTail queue has eight tied tenders for its last three slots. The
  timing-only queue has 42 tied tenders for its last nine slots. Holding
  the incumbent's queue fixed, mixed overlap can range from three to five;
  timing overlap is zero under every valid tie-break in this edition.
  Ties are selection ambiguity, not findings.

## Fixed-review-budget replay

All rankers use the same 516 historical evaluation tenders and 26 review
slots. The benchmark uses nine synthetic workloads, multiple injection rates,
and the same seeded substitutions across methods. Neither the repeated
draws nor the previously inspected historical evaluation period constitute
new independent validation. The replay measures retrieval of known injected
changes, not corruption, compliance, or actual reviewer usefulness.

At the 2% injection rate, rounded mean percentages:

| Method | Family-balanced recall | Recall on the weakest isolated family | Balanced mixed-workload recall |
|---|---:|---:|---:|
| Timing only | 58.4% | 7.2% | 53.8% |
| PeerTail | 55.0% | **20.9%** | 53.1% |
| Alternating lanes | 54.3% | 10.3% | 51.2% |
| Reciprocal-rank fusion | 52.4% | 11.9% | 49.4% |
| Contextual joint rarity | 43.4% | 13.4% | 46.9% |
| Isolation Forest | 4.7% | 2.2% | 4.4% |

At 10% injection, PeerTail led timing-only on isolated-family average recall
(34.3% versus 33.7%) and worst-family recall (16.6% versus 5.6%). Timing
still led on the balanced mixed workload (45.9% versus 38.5%). No one policy
won on all the objectives. Choose the workload before judging the outcome,
and keep the incumbent as a transparent rollback and study comparator.
See `tender_diversification_replay_v1.json` for full results.

## Try a local queue

From the repository root, in the project's validated Python environment:

```powershell
python -B tender_challenger_review.py --method contextual --rank-output "$env:TEMP\bantay-contextual.csv"
python -B tender_challenger_review.py --method diverse --rank-output "$env:TEMP\bantay-diverse.csv"
python -B tender_challenger_review.py --method contextual --explain-id "<exact reference from the CSV>"
```

Use a new output path each time. The CSV has public tender references and
method fields, not private review notes or supplier names. Keep working
queues local to the intended reviewers. Use the existing blind-review
sampler on a verified release for a human pilot; do not use its empty
worksheet or unknown outcomes as negative labels.

## Research references

- [Song et al., Conditional Anomaly Detection](https://doi.org/10.1109/TKDE.2007.1009)
- [Li et al., COPOD](https://arxiv.org/abs/2009.09463)
- [Cormack et al., Reciprocal Rank Fusion](https://doi.org/10.1145/1571941.1572114)
