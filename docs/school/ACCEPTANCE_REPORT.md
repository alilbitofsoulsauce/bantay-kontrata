# Local acceptance record

**Date:** 6 December 2026

**Build:** Bantay Kontrata evidence branch, Windows, Python 3.12.10, Node and Edge.

**Scope:** Loopback-only checks with an isolated, disposable review database, plus the existing sealed dashboard. No operating records, accounts, production deployment or institutional users were involved.

| Acceptance check | Observed result |
|---|---|
| Automated regression suite | 136 tests passed in 131.834 seconds. Includes the source intake, reproducible dataset export, read-only launcher and existing model/review tests. |
| Launch and health | Read-only mode did not read or create the review database. Explicit local review mode opened its own database, while inherited team settings were ignored. |
| Evidence-first use | In Edge, keyboard access opened the verified official notice and displayed different submission and opening times. The printable view used the evidence-only brief and omitted the private worksheet. Edge's print pipeline did not produce a fresh PDF on this pass. |
| Review, export, restore | Edge found a public tender by exact reference, saved a disposable review, exposed the audit entry, exported JSON and CSV, and imported the JSON backup into a fresh database with one restored record. The audit source identified the restore. Restarting the original server preserved the same note and revision history. The separate SQLite backup/restore exercise passed integrity and overwrite protection. |
| Review guardrails | Demo returned no notes from the populated test database and did not allow changes. Stale or mismatched versions returned 409, cross-origin or demo writes 403, and missing final-review evidence 400. Private mode refused missing/incorrect dummy tokens and accepted the correct dummy token. |
| Edition and model loading | An invalid release pointer refused startup without creating a database. The verified edition answered the live model metadata request with its snapshot header; cold start was about 32 seconds in this run. |
| Dataset integrity | The minimized official-only ZIP verified against its manifest and rebuilt byte-for-byte. It includes 3,395 tenders and 3,193 awards, with provenance for 11 editions. The live dashboard and data fingerprints were unchanged. |

## Use this in a defense

These checks establish that a single local operator can follow the tested workflow. They are not an agency deployment sign-off and do not prove a model finds misconduct. The prototype has no independently adjudicated evaluation, institutional workflow validation, role-based staff identity assessment, or scale/load testing. The [fresh tender pilot](../FRESH_TENDER_PILOT.md) is the next study; use the [operator runbook](OPERATOR_RUNBOOK.md) for a repeatable demo and recovery.
