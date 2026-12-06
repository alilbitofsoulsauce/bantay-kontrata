# Tender queue cutoff audit

This read-only audit measures how much a fixed review queue depends on breaking exact score ties. It is not another model or a reason to change the default. It uses **the sealed dashboard's unaltered held-out tenders**, not synthetic edits or review outcomes.

## Run locally

```powershell
python -B tender_queue_audit.py --release-root PATH_TO_LOCAL_RELEASE_ROOT
```

The release root contains `active.json` and `editions/`, not a standalone HTML export. Pass `--expected-release-id` to pin the edition before comparing results across runs. The tool checks the release manifest and files, the embedded snapshot checksum, unique identities and ranks, chronology, lens version, and that the published scores and frozen tie-break produce the published assignments. A seal detects changes relative to the release ID; it does not authenticate the original operator. Use an edition from a trusted local source.

Output is JSON on stdout. It contains edition identifiers and aggregate counts, not tender references, supplier names, case scores, or reviewer notes. No data is uploaded and the active pointer, release files, and review records are not modified. To run the synthetic tests:

```powershell
python -B -m unittest discover -s tests -p test_tender_queue_audit.py -v
```

## Read the result

- The incumbent is held fixed at the same **nominal capacity K**, using its existing published Isolation Forest ranking. This is not its separately calibrated alert threshold.
- Each challenger selects at most K **active** records. Inactive records have a valid score but no active directional signal; not-scored records are outside the challenger's eligible set. These are separate counts. If there are fewer than K active records, it does not fill those spare slots with inactive cases.
- The cutoff block contains all active records with the same score as the last selected record. A unique final score is a one-record block; an empty queue has no cutoff block. Every record above the block is selected. If the entire block fits, its records are also required. Otherwise the remaining seats are **tie-break dependent**: equally scored cases compete for those seats. The reproducible tie-break does not supply evidence that one of them should take priority.
- For the exact overlap range, let **S** be records strictly above the cutoff, **T** be the cutoff block, **I** be the fixed incumbent queue, and **r** be challenger slots in the block. The smallest possible intersection is `|S ∩ I| + max(0, r − |T \\ I|)`; the largest is `|S ∩ I| + min(r, |T ∩ I|)`. These are attainable logical bounds under alternative choices inside the same cutoff block, not statistical confidence intervals. They do not vary the incumbent queue, time period, feature definitions, or capacity.

## Measured in the local Tagum edition

Sealed release `75a1a968113a6f883198f1ea096fdfb41055f2b004c1c77a32893c8ed6957cf2`, with 516 held-out tenders from 2026-01-06 to 2026-09-26. All 516 were scored; both alternative queues filled the 26-seat capacity.

| Lens | Active / inactive | Strictly above cutoff | Cutoff block | Tie-dependent seats | Incumbent overlap, as published | Possible overlap |
|---|---:|---:|---:|---:|---:|---:|
| PeerTail: budget + observed interval | 448 / 68 | 23 | 8 | 3 | 5 | 3–5 |
| Observed portal interval only | 161 / 355 | 17 | 42 | 9 | 0 | 0–0 |

The timing-only queue disagrees entirely with this fixed incumbent queue regardless of the order used for its 42 tied cases. That tells us the lenses surface different records, not which queue a reviewer will find more useful. The timing field is **posting to portal close**, not a verified bid submission deadline. Compare reviewer usefulness with the [blinded review protocol](BLIND_TENDER_REVIEW.md), not by counting overlap.
