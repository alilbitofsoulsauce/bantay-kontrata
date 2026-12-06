# Deep QA round: Bantay Kontrata

**Scope:** Local Jervis checkout, disposable reviews, actual Edge sessions and temporary fault fixtures. This is technical QA and school defense preparation, not a field study or legal finding.

| Area | Problem reproduced or checked | Fix and verification |
|---|---|---|
| Correct record | From bid 12954819 in the timing lens with the review-budget filter on, opening related bid 12891091 showed the wrong record. | The exact related bid now opens, incompatible filters clear only when necessary, and the selected ranking lens stays. Reproduced before and verified after in Edge. |
| Review permissions | An enabled review button did nothing in the read-only demo. | Removed the unavailable action, kept source and printing, and retained the explanation that team reviews are disabled. Edge and isolated mode checks passed. |
| Keyboard and queue | Sticky mobile navigation could cover the returned row; a refreshed result could lose focus. | Back restores visible row focus and scroll; rerender preserves a present row or moves focus to search. Regression tests cover the normal journey, search recovery and filter state. |
| Missing model results | A missing DPWH model or row-level score could produce a browser-estimated substitute under forest, flag or explanation labels. | Unscored records now state **Not scored** while descriptive rows and the map remain. Browser checks covered the intact edition, missing model metadata with orphaned score fields, and a partial missing row. |
| Dataset verification | A self-reported row count could disagree with the actual CSV but still pass checksums on the files. | The verifier now checks CSV headers and recomputes counts and coverage from rows. It also accepts an independently trusted SHA-256. The existing school ZIP still verifies with unchanged bytes. |
| Busy port | The launcher announced a browser address before Waitress bound the port, then printed a traceback on a collision. | Binding now happens first. A held loopback port returns a concise error and no ready URL. |
| HTTP page size | The local server sent the whole HTML uncompressed. | With gzip negotiation, the same HTML is **942,800 bytes instead of 6,229,283** (84.87% less transfer in this check). The HTML is byte-identical after decoding; review and scoring API responses did not change. This is not a measured speedup. |
| Offline demo | A dataset ZIP is not an executable demo. | A clean, isolated Edge profile opened the standalone HTML without network access and printed both prepared briefs. The fictional packet had no official link or score; neither brief contained worksheet notes. |

See [29 panel questions and answers](PANEL_Q_AND_A.md), the [operator runbook](OPERATOR_RUNBOOK.md), and [earlier local acceptance checks](ACCEPTANCE_REPORT.md). The same data snapshot and default ranking are preserved. No real review database was changed; no public release or deployment was performed.

Full Windows regression: **148 tests passed**. The final portal/draft interval wording was also checked with targeted dashboard tests.

## What remains untested

- A blind reviewer study on a fresh, frozen, time-versioned cohort. Current model comparisons measure retrieval of deliberately planted changes, not real-review accuracy.
- Agency identity and access workflows, institutional approval, and production load. The local demo is not an agency rollout.
- Later source coverage beyond the current published exports. An absent record in this extract is not evidence that a tender or award did not exist.
