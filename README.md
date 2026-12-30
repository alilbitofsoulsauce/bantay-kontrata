# Bantay Kontrata Tagum

Bantay Kontrata helps you decide which Tagum City procurement records to read first and check them against the original notices. It is a school research project, not an official city or audit system. A score can move a record up the queue; it does not establish a violation.

## Run it locally

Use **64-bit Python 3.12**. Open PowerShell in the repository root. The dashboard already in `review/` is an older build and may not match the code in this branch. The commands below build a fresh copy in your temporary directory, leaving the tracked dashboard untouched.

```powershell
$work = Join-Path ([System.IO.Path]::GetTempPath()) ("bantay-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $work -ErrorAction Stop | Out-Null
$venv = Join-Path $work "venv"
$out = Join-Path $work "dashboard"
py -3.12 -m venv $venv
if ($LASTEXITCODE -ne 0) { throw "Python environment setup failed." }
$py = Join-Path $venv "Scripts\python.exe"
& $py -m pip install --require-hashes --only-binary=:all: -r requirements-validation.lock
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }
& $py -B publish_dashboard.py --data .\data --output $out
if ($LASTEXITCODE -ne 0) { throw "Dashboard build failed." }
$dashboard = Join-Path $out "Bantay_Kontrata_Dashboard.html"
if (-not (Test-Path -LiteralPath $dashboard -PathType Leaf)) { throw "Dashboard file missing." }

# Open the fresh build as a loopback-only, read-only demo.
& $py -B tools/launch_local_review.py --port 8000 --dashboard $dashboard --data-dir .\data
```

Wait for this launcher’s `Open … in your browser` line, then open that address on the same computer while the launcher is running. If it exits with a nonzero status during startup, stop and don't open a previous localhost tab. For a busy port, choose another `--port` and use the new address printed by the launcher. This demo does not open or create a review database. Press **Ctrl+C** in its terminal to stop it. You can also open the retained `Bantay_Kontrata_Dashboard.html` directly from `$out` to view and print prepared cases, without a server or deployment. Live scoring and server-saved reviews are not available in the direct file; original source links still need internet access.

## What to try first

1. Open **Case Workspace → Pagsabangan evacuation site materials**. In the [original notice](https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=11424537), the deadline listed for bid submission is different from the portal closing time shown at the top. The portal time matches the scheduled opening. Check the dates and both lot budgets, then choose **Print brief**.
2. Open **Training example: award budget cannot be verified**. It is fictional. Compare how the brief reports a missing fact without inventing a price ratio.
3. In **Tender queue → Rank by**, compare Isolation Forest with **PeerTail: budget + posting interval** and **Observed portal interval only**. The choice changes what you read first, not what the documents say.

## Data and evaluation

- The [PhilGEPS source data](data/official/README.md) includes **3,395** legacy tender references with observed publication dates through **26 September 2026**. Historical awards and the DPWH records come from separate sources. These extracts are not a complete Tagum procurement ledger. The [dataset card](docs/school/DATASET_CARD.md) explains how records are linked and what is missing. The separate modern PhilGEPS intake is not part of the scored legacy data.
- In one [synthetic replay](docs/OVERNIGHT_TENDER_CHALLENGERS.md), each method got **26 slots for 516 tenders**. With **10 deliberately edited records** per trial, average recall of those edits was **58.4%** for timing, **55.0%** for PeerTail, and **4.7%** for Isolation Forest, balanced over the tested edit families. These figures do not measure fraud detection or actual reviewer benefit. Isolation Forest is still the default. A [blind review on fresh notices](docs/FRESH_TENDER_PILOT.md) is the next test for reviewer benefit.

## Tests and documentation

Read the [XAI readiness assessment](docs/XAI_READINESS.md) before using these queues. Both forests flagged every Civil Works and General Support Services tender in the bundled evaluation period. Use the explanations for supervised historical review only.

With the same Python environment, run the full suite and a temporary rebuild, or replay a dashboard you already built.

```powershell
& $py -B tools/validate_project.py all
# To check a retained build separately
& $py -B tools/verify_xai.py $dashboard --data .\data
```

The rebuild runs the same XAI replay and removes its temporary output afterward. Replay refits the forests, compares the exported scores and explanations, checks what-if results and prints flag counts by group. Use the steps above to keep a dashboard you can open. Put Node.js on your PATH for the browser-side JavaScript checks in the suite.

- [Operator runbook](docs/school/OPERATOR_RUNBOOK.md): local notes, backup, recovery and verified editions.
- [Methodology and evaluation](docs/school/METHODOLOGY_AND_EVALUATION.md): model inputs, time splits and what the results support.
- [School handoff](docs/school/START_HERE.md): dataset guide, demonstration, panel questions and local acceptance checks.

Keep new dashboard builds, classroom exports, private notes and SQLite databases out of commits. The source here is for running and reviewing the project locally, not instructions to expose the app on a public network.
