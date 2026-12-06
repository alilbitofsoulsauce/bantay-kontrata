# Bantay Kontrata operator runbook

Start with the loopback demo. It is enough for a class presentation or for learning the evidence workflow. Use a local review database only when you need to keep notes. No part of this runbook authorizes an agency deployment or a finding of wrongdoing.

## 1. Start on Windows

Open a fresh PowerShell from the repository root. A pre-provisioned portable **64-bit Python 3.12** with the project dependencies works: set `$py` to its actual `python.exe` path. Do not rely on a `python` command that only opens Microsoft Store. The CPython embeddable ZIP alone is not a ready-to-use development environment.

On a new Windows machine with a standard [Python 3.12 installation](https://docs.python.org/3.12/using/windows.html), prepare an isolated environment instead:

```powershell
py -3.12 -m venv .venv
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -m pip install --require-hashes --only-binary=:all: -r requirements-validation.lock
& $py --version
```

On an offline machine, use a trusted prepared runtime or a matching Python 3.12 x64 wheelhouse made from the same lock. For a wheelhouse, add `--no-index --find-links C:\path\to\wheelhouse` to the install command. Node on the shell's PATH is for JavaScript checks in the full test suite, not for opening the dashboard.

**Open the demo.** The local launcher ignores inherited Bantay overrides, binds only to loopback, and defaults to read-only:

```powershell
& $py -B tools/launch_local_review.py --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Stop the server with **Ctrl+C** in its own terminal. If port 8000 is busy, choose another port and use it consistently; do not stop the unknown process. The demo uses the bundled snapshot, does not write or read review notes from SQLite, and cannot import team notes. As a no-server fallback, open `review/Bantay_Kontrata_Dashboard.html` directly from the project checkout. No Python install is needed to open that HTML. It does not provide live scoring APIs, server reviews, or a worksheet that lasts after reload. `Bantay-Kontrata-Dataset.zip` is a separate, data-only classroom extract: opening it does not start the app. Do not bundle the repository dashboard with the dataset or forward it as a shareable file.

For a locally built sealed edition instead, create one under a **new** private scratch directory and start against that release root:

```powershell
$releaseRoot = Join-Path $env:TEMP ("bantay-editions-" + [guid]::NewGuid())
& $py -B publish_dashboard.py --data data --release-root $releaseRoot --activate
if ($LASTEXITCODE -ne 0) { throw 'Stop: release build failed.' }
& $py -B tools/launch_local_review.py --port 8000 --release-root $releaseRoot
```

Stop any earlier instance on the same port before starting the sealed edition. For a prebuilt approved edition use its known release root; never reuse an uncertain pointer. Verify the completed edition directory with the optional [Rust verifier](../../tools/evidence-cli/README.md). Hash verification detects changed files, not an untrustworthy issuer or inaccurate source.

## 2. Review a case and keep evidence separate

1. In **Case Workspace → Prepared cases**, open **Pagsabangan evacuation site materials**. Open the [official PhilGEPS notice](https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=11424537). Compare **Closing Date / Time** with **Description → BAC Activities Schedule** and check amendments. The invitation lists submission on 25 November 2024 at 5:00 p.m. and opening on 26 November at 9:00 a.m. Philippine time; the portal closing field matches opening in this notice. Record the document edition, page or field, and access date. A difference in published fields is not proof of a missed deadline.
2. Check the **Line Items** before comparing money. The notice lists two lots with budgets of ₱323,791 and ₱702,876, which total ₱1,026,667. Do not compare a single-lot award with the total tender budget unless matching scope and amount are established. If a source is unavailable or contradictory, record what is missing and mark the relevant question not assessable.
3. Choose **Print brief** and check the source link, separate timing fields, lots and open questions. Repeat with **Training example: award budget cannot be verified**. It is fictional; its brief should leave the unsupported amount comparison not assessable. An anomaly score is a priority, not proof; an unscored item or a low score is not clearance.
4. Don't confuse **Add a review note** in the **Case Workspace** with **Saved reviews** for scored cases. The worksheet is browser-only and excluded from the brief; it is in-memory only in demo/direct-file use. **Saved reviews** in the served review mode uses SQLite and keeps server revision history. [Evidence walkthrough](../v2-evidence-workflow.md) · [Blind comparison protocol](../FRESH_TENDER_PILOT.md).

## 3. Keep confidential reviews and backups local

**Single-user review.** Use a directory on your local drive that you control, outside OneDrive/shared folders, the checkout and the release root. Create it before starting. Stop the demo process and pass an explicit `--review-db` path to the launcher, plus `--release-root` when using a sealed edition.

```powershell
$private = Join-Path $env:LOCALAPPDATA 'BantayKontrata'
New-Item -ItemType Directory -Force -Path $private | Out-Null
$db = Join-Path $private 'reviews.sqlite3'
& $py -B tools/launch_local_review.py --port 8000 --review-db $db
```

Do not point a school demo at a working database. The launcher never opens a database without `--review-db`. If bypassing it with direct `app.py`, the review database default is `instance/bantay-kontrata.sqlite3`. Keep internal review notes, exports and backups out of Git, release folders, screenshots and shared drives. Local mode is **not** a secure multi-user deployment.

**Portable JSON.** Open **Saved reviews → Download backup** before changes or an edition switch. Record the backup's snapshot ID alongside the verified release ID, and protect the resulting file. **Import backup** requires the exact matching snapshot. It is a review-entry import, not a full database restore. Check the side-by-side comparisons before replacing any conflicting notes; review history and browser-only worksheets are not included. If the save reports a stale revision, reload and compare the newest entry before retrying; preserve any unsaved text privately.

**Full database backup.** Keep an edition copy plus an SQLite backup for recovery of server notes and their revision history. Pause editing and stop the app for the recovery drill. Use SQLite's [backup API](https://docs.python.org/3.12/library/sqlite3.html#sqlite3.Connection.backup) rather than copying a database that another process might still be writing. This creates a unique directory and never replaces an existing backup.

```powershell
$backupDir = Join-Path $private ("backup-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $backupDir -ErrorAction Stop | Out-Null
$backup = Join-Path $backupDir 'reviews.sqlite3'
@'
from contextlib import closing
from pathlib import Path
import sqlite3, sys
src = Path(sys.argv[1]).resolve(strict=True)
out = Path(sys.argv[2]).resolve()
with out.open("xb"):
    pass
with closing(sqlite3.connect(src.as_uri() + "?mode=ro", uri=True)) as source:
    with closing(sqlite3.connect(out)) as dest:
        source.backup(dest)
        if dest.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise SystemExit("Integrity check failed. Do not use this copy.")
print("Backup integrity check passed.")
'@ | & $py -B - $db $backup
if ($LASTEXITCODE -ne 0) { throw 'Backup did not complete; do not use this output.' }
```

**Recovery.** Never overwrite the original store in place. Keep it closed and untouched. Copy the validated backup into a **new** private recovery directory and start one loopback instance with `--review-db` pointing to that working copy and the matching sealed release. Confirm the snapshot ID, representative saved entries and **Server Revision History**. If those checks fail, stop that instance; retain both the original and backup for investigation. Only change the normal startup path after the copy passes. Changing the active edition does not restore or delete SQLite notes.

## 4. Deploy only for an approved audience

| Audience | Mode | What can be exposed |
| --- | --- | --- |
| Classroom or portfolio | `demo` | Approved, curated dashboard only; no review DB, notes, exports or private input files. A static copy must be prepared with the same care. |
| One reviewer on the workstation | `local` | Bind to `127.0.0.1`; no forwarding or proxy; protect the local database and exports. |
| Authorized review team | `private` | Only after access, privacy, and backup review. Use a managed HTTPS front door with authenticated staff access, restrict networks, and keep the app origin private. Set a strong shared `BANTAY_REVIEW_TOKEN` from a secret manager. |

Never expose this app directly on an untrusted network, forward port 8000, or use a public tunnel for review notes. Configure `BANTAY_TRUSTED_HOSTS` for the actual approved hostnames, not `*`. Use `BANTAY_TRUSTED_PROXY=1` only behind the controlled proxy that strips/replaces forwarded headers and cannot be bypassed. For direct `app.py` operation in a controlled environment, use `BANTAY_REVIEW_MODE=demo` or `private` explicitly as appropriate; the local launcher is not a network deployment entry point. Host checks are not authentication. A shared review token gates the review APIs in private mode; it is not per-user identity, authorization, access logging, or protection for the dashboard itself. The deployment operator must supply those controls. A local test does not establish production readiness.

## 5. Before a demo, review session, or rollback

- [ ] Open `/api/health` on the chosen loopback port. Expect `status=ok`, the intended `review_mode`, and the correct `snapshot_id`. Demo has `db_ready=false`; local/private storage should be ready. If serving a sealed edition, check `release.release_id` and `release.verification`. A model-input mismatch means do not use live scoring.
- [ ] Walk through both evidence cases and inspect the printed brief. In demo, confirm no team notes, a disabled import, and no new review database. In local rehearsal, using only fictional notes in a throwaway database, save one review, restart, confirm it and its revision, export JSON, and test importing into a fresh database on the same edition.
- [ ] Check offline behavior before leaving reliable internet: generated HTML can display bundled references, but original notices and attachments may be unavailable. Record the gap rather than assuming an outcome.
- [ ] For rollback, record the current edition ID and save a separate database backup first. Stop the app. Verify the previous edition and reactivate it with `& $py -B publish_dashboard.py --release-root $releaseRoot --activate-existing PREVIOUS_RELEASE_ID`. Replace the placeholder with the previously recorded verified ID. On any verification failure, stop and investigate rather than editing the pointer by hand. Restart in the same intended mode, recheck health and printed evidence, and open the prior notes without importing a mismatched JSON backup.
- [ ] For code changes, `& $py -B tools/validate_project.py all` runs the suite and a scratch snapshot rebuild without pointing at working review notes. Review the actual test output; a passed checklist here is not a deployment or real-case adjudication.
