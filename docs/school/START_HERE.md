# Bantay Kontrata: school and field handoff

**Project:** Bantay Kontrata Tagum

**Purpose:** Help a reviewer choose which public procurement records to verify, then document what the official sources actually support. This is a school research prototype for local use, not an official city or COA tool.

## Start here

| What you want to do | Open |
|---|---|
| Launch the app safely, review a case, or recover saved notes | [Operator runbook](OPERATOR_RUNBOOK.md) |
| Cite, inspect, or reproduce the compiled school dataset | [Dataset card](DATASET_CARD.md) |
| Explain the models, evaluation design and results | [Methodology and evaluation](METHODOLOGY_AND_EVALUATION.md) |
| Prepare a short presentation or answer panel questions | [Defense and demo guide](DEFENSE_AND_DEMO.md) |
| Show what passed and what hasn't been tested | [Local acceptance record](ACCEPTANCE_REPORT.md) and [Deep QA round](DEEP_QA_ROUND.md) |
| Rehearse technical and methodology questions | [Panel Q&A](PANEL_Q_AND_A.md) |

In the repository, the [fresh tender pilot](../FRESH_TENDER_PILOT.md) documents the next evaluation with real documents. The [project README](../../README.md) links to the rest of the source and workspaces.

## Fastest demo

From the repository root with the project's Python environment ready:

```powershell
.\.venv\Scripts\python.exe tools\launch_local_review.py
```

Open **http://127.0.0.1:8000**. This demo starts on your computer only and does not open or create the review database. If Python cannot be installed before class, opening `review/Bantay_Kontrata_Dashboard.html` directly is a static fallback; features that need the running server will not be available. Use the operator runbook for setup, a private writable review session, and recovery.

## What to submit and what to keep private

- **Submit with your school requirements:** project summary and limitations, methodology and results, dataset card and separately compiled dataset, and a reproducible demo procedure. Add your required names, adviser, course, institution and submission format yourself. These guides do not claim to satisfy an institution-specific template.
- **Keep private:** live SQLite files, reviews and older revisions, environment or access tokens, national raw downloads, and browser/email records. The compiled teaching extract is separate from the dashboard's app data and is not a new model-training release. Follow upstream data terms; there is no new license for public redistribution.
- **Interpret responsibly:** an anomaly is a reason to inspect the evidence. Injected-case recall is not real-world fraud recall. Historical files do not cover every Tagum procurement. Modern bulletin workflow examples are not training data, held-out labels, or independent reviewer outcomes.

## What would make it ready for a field pilot

Confirm buyer and data coverage for the intended dates, freeze the pilot cohort and evidence dates, assign independent reviewers, and agree on access, consent, retention, backup and escalation. Track document-supported follow-up leads, unresolved records and reviewer time, without changing the app's default ranking on synthetic results alone. A shared review token is not staff identity management. Do not expose the local review server directly to the internet.
