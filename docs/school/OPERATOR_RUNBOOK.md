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

**Open the older bundled demo.** The quick command below binds only to loopback and ignores inherited Bantay settings. For a fresh read-only demo built from this checkout, use the paired `--dashboard` and `--data-dir` steps in [Run it locally](../../README.md#run-it-locally). Those flags are for the scratch demo only, not a sealed edition or a saved-review session.

```powershell
& $py -B tools/launch_local_review.py --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Stop the server with **Ctrl+C** in its own terminal. If port 8000 is busy, choose another port and use it consistently; do not stop the unknown process. The demo uses the bundled snapshot, does not write or read review notes from SQLite, and cannot import team notes. As a no-server fallback, open `review/Bantay_Kontrata_Dashboard.html` directly from the project checkout. No Python install is needed to open that HTML. It does not provide live scoring APIs, server reviews, or a worksheet that lasts after reload. `Bantay-Kontrata-Dataset.zip` is a separate, data-only classroom extract: opening it does not start the app. Do not bundle the repository dashboard with the dataset or forward it as a shareable file.

**Bundled dashboard.** If you give the local launcher neither `--release-root` nor the paired `--dashboard` and `--data-dir` flags, it serves the bundled historical dashboard. Its notice and `/api/health` value `release.verification=legacy_unverified` mean that the snapshot has no model-input descriptor. The configured live model inputs were not checked against that snapshot, even if scoring is available. This does not say whether review storage is enabled or the source data is valid. Use the sealed edition workflow below when you need the configured model inputs checked against the dashboard. Matching input hashes does not authenticate the sources or establish that they are current.

For a locally built sealed edition instead, create one under a **new** private scratch directory and start against that release root:

```powershell
$releaseRoot = Join-Path $env:TEMP ("bantay-editions-" + [guid]::NewGuid())
& $py -B publish_dashboard.py --data data --release-root $releaseRoot --activate
if ($LASTEXITCODE -ne 0) { throw 'Stop: release build failed.' }
& $py -B tools/launch_local_review.py --port 8000 --release-root $releaseRoot
```

Stop any earlier instance on the same port before starting the sealed edition. For a prebuilt approved edition use its known release root; never reuse an uncertain pointer. Verify the completed edition directory with the optional [Rust verifier](../../tools/evidence-cli/README.md), which checks byte inventory and manifest integrity, not the embedded dashboard's semantic review identities. Python publication, release verification and app loading additionally reject duplicate exact nonblank DPWH contract IDs within either project record list, before publishing or opening the review store. Modern project records are the authoritative DPWH identities; legacy scored records may overlap as a subset but must not introduce a separate review ID absent from the modern list. If modern projects are absent or empty, the legacy list supplies the same case index and app keys; newly built dashboards using the updated shell also display those exact review records. Previously sealed HTML remains immutable and is not retroactively rewritten. Literal IDs (including leading zeros or letter case) and separate Award/Tender roles are not merged. A mixed malformed historical edition with an orphan legacy ID is refused rather than silently importing or hiding its reviews; leave the original database untouched and use a trusted consistent edition. Do not delete, rename or choose between duplicate rows to bypass an error; investigate the exact source and rebuild a trusted edition, leaving the previous store and edition intact. Hash verification detects changed files, not an untrustworthy issuer or inaccurate source.

## 2. Review a case and keep evidence separate

1. In **Case Workspace → Prepared cases**, open **Pagsabangan evacuation site materials**. Open the [official PhilGEPS notice](https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=11424537). Compare **Closing Date / Time** with **Description → BAC Activities Schedule** and check amendments. The invitation lists submission on 25 November 2024 at 5:00 p.m. and opening on 26 November at 9:00 a.m. Philippine time; the portal closing field matches opening in this notice. Record the document edition, page or field, and access date. A difference in published fields is not proof of a missed deadline.
2. Check the **Line Items** before comparing money. The notice lists two lots with budgets of ₱323,791 and ₱702,876, which total ₱1,026,667. Do not compare a single-lot award with the total tender budget unless matching scope and amount are established. If a source is unavailable or contradictory, record what is missing and mark the relevant question not assessable.
3. Choose **Print brief** and check the source link, separate timing fields, lots and open questions. Repeat with **Training example: award budget cannot be verified**. It is fictional; its brief should leave the unsupported amount comparison not assessable. An anomaly score is a priority, not proof; an unscored item or a low score is not clearance.
4. Don't confuse **Add a review note** in the **Case Workspace** with **Saved reviews** for scored cases. The worksheet is browser-only and excluded from the brief; it is in-memory only in demo/direct-file use. **Saved reviews** in the served review mode uses SQLite and keeps server revision history. [Evidence walkthrough](../v2-evidence-workflow.md) · [Blind comparison protocol](../FRESH_TENDER_PILOT.md).

**Withheld prepared evidence.** If a snapshot shows **Evidence packet could not be verified**, do not treat the saved packet as a documented discrepancy. Case Workspace checks documented packets against their exact notice identity, required distinct deadline roles, actual timestamp difference (including time-zone offsets), source citations and packet structure before showing the comparison. The title, worksheet and evidence brief are withheld when these checks fail; regenerate from verified original inputs rather than editing an installed snapshot. A structurally valid packet still does not authenticate the source, establish which deadline governed, or demonstrate wrongdoing.

**Reconcile award totals.** In a fresh build, `award_aggregate_status` in the ranked Tender and Award exports describes the available linked extract, not all procurement activity. `incomplete_due_to_unresolved_awards` means the total and its ratio to ABC are unavailable, not zero. The count includes only identifiable linked award records, even if their amount is missing; it does not count an unidentifiable row as a separate award. A retained row showing both an awardee and a usable positive award amount without a usable award ID can withhold the linked tender's total. Check the original rows and signed award/lot/contract documents before reconciling the amount. `not_observed_in_extract` means no identifiable linked award was observed; it does not mean no award was made. `observed_in_extract` does not establish full coverage or compliance. An older export without this field has unknown aggregate status.

**Find repeated exact recorded Award fingerprints within one original extract.** Use the pinned validation Python and an explicit local staged root containing `official`. Supply the full stage option exactly once:

~~~powershell
& $py -B tools/audit_award_repeated_fingerprints.py --stage-dir $stageRoot
~~~

This read-only diagnostic compares distinct canonical typed Award references within the staged buyer's exact recorded Bid reference and numbered line, in the same original source-file SHA-256 digest. It requires complete, header-attested decoded rows with literal `Posted` Award Notice Status, supported positive recorded item quantity and centavo-precision ABC, Item Budget and Contract Amount, supported notice publication and closing date fields plus Award Date and Award publication date fields, and usable title, classification, solicitation, procurement mode, item, UOM and awardee context. It compares **the same present mapped decoded extract fields other than the Award reference**, preserving exact literal values and the attested field layout. Eligibility checks do not turn different raw monetary/date spellings, letter case, whitespace, Unicode variants or different lines into equal fingerprints. A genuinely absent optional heading is not a blank cell. A typed Tender with the same number is not an Award, and a recorded Bid/line is scope context, not proof of a matched Tender or contractual lot.

The full retained same-Award scope across the decoded archive must be coherent. Every decoded release alias of a file digest must declare the national record count; missing count proof leaves affected comparisons unassessed. Conflicting or incomplete required fields, unattested headings, incompatible Bid/line, multi-line scope or non-Posted evidence can withhold the comparison even when one row looks identical; competing same-file notice/line context also withholds affected comparisons. Never fill one row from another. Repeated rows, different leading-zero spellings of the same canonical Award, or release aliases of identical bytes are not extra members. Observations found only in different file digests are not a same-file repeated-fingerprint lead. The report's `fingerprint_fields` lists all compared present mapped field names, `raw_cells` contains only the selected common literal context, and each distinct member carries its exact Award identity and original-row citations. Keep `lead_groups` and `flagged_digest_awards` separate from distinct `flagged_awards` and from row/alias counts. Read ambiguous, unassessed and same-file scope-veto coverage separately; `assessed` means at least one digest–Award was assessable, not necessarily that a repeated group was found. An assessed singleton, unavailable report or no lead is not clearance. Legacy projections cannot supply decoded evidence; a valid legacy stage without its observation archive is unavailable with null coverage. Exit 0 supplies a valid JSON report; exit 1 returns a generic invalid/incomplete-stage error on standard error with no raw report; exit 2 indicates invalid command arguments.

The official PhilGEPS [Award Notice Abstract help](https://notices.philgeps.gov.ph/geps/helppages/public/help_AwardNoticeAbstractUI.htm) separates the Bid reference, Award notice number, line-item requirement, contract amount and other award-specific fields. The [Bidders List help](https://notices.philgeps.gov.ph/GEPS/helppages/buyercoord/ancs/help_BidderListAwardUI.htm) distinguishes grouped line items sharing a budget from separately budgeted items. The [Posted Award abstract](https://notices.philgeps.gov.ph/GEPS/helppages/buyercoord/my_notices/help_AwardNoticeAbstractUI%28Posted%29.htm) and [Re-Award help](https://notices.philgeps.gov.ph/GEPS/helppages/buyercoord/anlist/help_Cancel-ReAwardUI.htm) describe repeat-order and replacement workflows, including the original recorded Posted label that can persist during re-award preparation. These are field and workflow descriptions, not current legal rules or a universal one-line-to-one-award requirement. Even co-observed Posted entries in one extract do not establish actual concurrent obligations.

The retained `Quantity` is a recorded notice/item requirement, **not an awarded, executed, delivered or paid quantity**. The [pinned importer field map](https://github.com/alilbitofsoulsauce/bantay-kontrata/blob/f9d8019d6f9d6c630a55e51482dd73ed83e07815/refresh_official.py#L22-L60) does not carry the separate per-item Contract Number, Award Type or Reason for Award fields described in the official help. For example, two synthetic Posted Award rows with different Award references can share the same Bid/line, a recorded requirement of 100 and all other compared values. If no signed item schedules are available, the awarded quantities are unknown. If independently obtained signed schedules instead specify 40 and 60 for two separately scoped awards, the extract fingerprint comparison still describes the same recorded relation; it does not mean that 100 was awarded twice. Do not add recorded Contract Amounts or infer awarded quantities, actual commitments, payments or duplicate scope from matching values.

For each listed group, match its exact Award references, recorded Bid and line, all compared cells in the original, full original digest, source release, and logical CSV/TSV data-record number (header **excluded**, count before buyer filtering). Import timestamps are archive context, not publication, cancellation or effective-contract times. Inspect both actual award notices and decisions, signed contracts and approved item/lot or split schedules, per-item contract numbers, award type and reason, and applicable dated corrections, cancellations, re-issue/re-award or repeat-order documentation; check actual payment records separately. Staged evidence integrity checks do not independently authenticate the original or prove complete retention of its scope. This is a lead for source/scope verification, not a finding of duplicate contracts, duplicate awards or payments, current active status, overpricing, noncompliance, fraud or corruption. No score, ranked output, stage, notes or live data are changed. Keep the local JSON and all source evidence private. This report is not included in the default dashboard.

**Open repeated Award groups in a private Case Workspace.** Use the exact versioned local stage containing the official provenance and observation archive. Choose a new private output directory outside the checkout and the input stage; do not combine this option with other audit modes, release installation or activation:

~~~powershell
& $py -B publish_dashboard.py --data $stageRoot --output $privateOutput --include-award-repeated-fingerprint-audit
~~~

The publisher recomputes the report from an explicitly selected, verified copy of the complete stage, rather than accepting report JSON. The private build records the exact raw manifest and observation archive SHA-256 pins separately from the model-input normalized-text digests, plus bounded edition metadata for source aliases and retained/national row counts. These are stage identities and consistency checks, not an installed source release, verified original-file custody, or proof of source authenticity. A stage missing the versioned observation archive cannot supply this private view; use the standalone diagnostic to distinguish unavailable legacy evidence. A valid versioned stage with no assessable groups stays unavailable or has only the narrow assessed coverage, not clearance.

In the private Case Workspace, use the repeated Award source comparison to find the exact recorded Award reference, select the physical source-digest group and member, and inspect the shared literal fields and edition-specific logical row citations. An Award may occur under more than one physical digest, and this source evidence does not require a scored Award record. The same-number Tender is a different typed role. Group observations and distinct Award memberships are counts of source evidence, not corruption findings. Use the displayed member and citation navigation to inspect the selected scope; a private printed brief covers only the explicitly selected evidence and states when related anchors are not included. Choose **Save source locator** on the exact visible cited row of the currently selected group member for local original replay. The private printed comparison excludes the source-locator controls and JSON fallback. Check the signed schedules and separate payment records as described above. No report is embedded in default or public builds; keep the private HTML and any prints local. No scores, ranked exports, saved notes, or live data are changed by this option.

**Replay an exact repeated-Award source citation against its original.** This is a separate local verifier, not the generic PhilGEPS single-row or batch verifier. In the private repeated-field group, select the exact physical source-digest group, typed Award member and citation page. Choose **Save source locator** on the intended citation. The browser saves metadata-only UTF-8 JSON locally as `bantay-award-repeated-fingerprint-<release>-<sourceSha256>-row-<logicalRow>-stage-<first12OfRawObservationSha256>.json`. The short stage suffix helps distinguish filenames; the full raw stage digests are still required inside the locator. If the download is blocked or unsupported, use the current **Locator JSON (read-only)** text: it is the exact same JSON, not a partial report. Save it locally without changing its values. The control does not upload anything or copy to the clipboard automatically. Keep this private even though it contains no literal source cells or notes.

The control is available only for a current, exact, stage-validated lead citation, not in the default or demo view, for unassessed evidence, or for a stale selection. Changing the search, group, member, citation page, returning, collapsing, switching tabs or replacing the view clears any prior fallback and disables stale controls. Reselect the intended current citation to save a fresh locator; an already saved file remains a historical citation for its exact stage and original. A private selected-evidence print does not include the locator button or JSON. If the exact locator exceeds 16 KiB, it is not truncated or downloadable; do not shorten its identifiers to bypass the limit.

A metadata-only locator can also be prepared manually from the exact current citation. Prepare private UTF-8 JSON (at most 16 KiB, including any UTF-8 BOM) with exactly the eleven keys below. Use the selected member's canonical `philgeps:award:` case ID, the group's canonical positive Bid reference, numbered line and first Award reference, and that citation's release, full original-file SHA-256 and logical data-record number. The case ID, Bid reference, line, first Award reference and logical row number are strings, not JSON numbers; each numeric component uses canonical positive ASCII decimal digits. In particular, the logical row number is counted from 1 after the header in the national extract before buyer filtering, not a text line number. Copy the two **raw source-stage** SHA-256 pins displayed for the provenance manifest and observation archive, not the viewing snapshot ID or the model's normalized-text digests. Keep the ordered field names exactly as shown. This example uses fictional identities and hashes; replace them with the exact selected group's metadata.

~~~json
{
  "schema": "bantay-award-repeated-fingerprint-source-locator/v1",
  "case_id": "philgeps:award:900002",
  "bid_reference": "900010",
  "line_item_number": "1",
  "group_first_award_reference": "900001",
  "source_release": "2026Q4",
  "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "source_record_number": "2",
  "stage_provenance_sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "stage_observation_sha256": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
  "fields": [
    "award_reference", "buyer", "bid_reference", "solicitation_number", "notice_title",
    "classification", "procurement_mode", "published_date", "closing_date", "approved_budget_php",
    "line_item_number", "item_name", "quantity", "unit_of_measure", "item_budget_php",
    "award_title", "awardee", "award_date", "award_published_date", "contract_amount_php",
    "award_notice_status"
  ]
}
~~~

This locator identifies a particular reviewed Award, physical fingerprint group, source row and stage; it is not anonymous. Do not add raw values, review notes, paths, a Tender case ID, a viewing snapshot or extra keys. Supply each of the three explicit local paths exactly once, including the original physical CSV/TSV file no larger than 1 GiB with the exact cited bytes and the stage whose raw `official/provenance.json` and `official/source_observations.jsonl` match the locator:

~~~powershell
& $py -B tools/verify_award_repeated_fingerprint_source_row.py --stage-dir $stageRoot --source-file $originalFile --locator-file $locatorFile
~~~

The verifier reconstructs the strict repeated-field report from that stage, matches the exact group, member and citation, checks the physical original digest and recorded original metadata, and independently replays its decoding. Matching the selected row alone is insufficient. Within the staged buyer, the original's **union of every row with the same canonical Bid reference OR any Award reference in the selected group** must agree with that digest's staged observations and aliases, by exact logical data-row anchor and all 37 mapped decoded literal cells, with the original header/optional-column metadata checked separately. A conflicting or omitted row for a different numbered line within that Bid scope, or a group member's row on another Bid, cannot be ignored simply because the selected row still matches. A malformed record width cannot safely establish that scope. The supplied file is compared with the recorded whole-container byte digest, not a checksum of reserialized cells.

The importer supports UTF-8 with Windows-1252 fallback for invalid UTF-8 byte sequences in selected cells. A successful replay reproduces the literal **decoded** cell strings under that policy, not raw per-cell byte slices. The fallback count is a file-level import diagnostic, not proof that any particular displayed row or cell used fallback. A visually identical extract re-saved as UTF-8 (or otherwise changed) is a different byte container and does not match the original digest. Keep the exact original rather than editing or transcoding it to make the verification pass.

Exit 0 returns `schema_version: 1`, `status: "matched"` and `cells` containing only the 21 selected literal cells. Exit 1 returns `schema_version: 1` and status-only `mismatch` or `unavailable` without cells on standard output, or a sanitized `{"status":"error","error":"invalid_or_incomplete_input"}` on standard error. Invalid arguments return exit 2 with a sanitized `invalid_arguments` error. No unrelated row inventory, metadata echo, paths or partial raw evidence is returned. This is not an arbitrary row lookup, and a missing original, stale stage or refused row does not clear the Award. The replay independently checks the selected physical digest's scope, not other original digests, issuer authenticity, current obligations, actual awarded/ordered/delivered quantity, payment or wrongdoing. Check every relevant original and the actual notices, signed schedules, corrections and payment records separately. The command is read-only; keep the locator, source files, stage and matched result private.

**Compare recorded amounts across editions.** For a local staged root containing the official directory, run the read-only command below with the pinned validation Python. It reads only the manifest and decoded observation archive; it does not change the stage, score or queue.

~~~powershell
& $py -B tools/audit_source_amount_conflicts.py --stage-dir $stageRoot
~~~

The diagnostic compares a Tender's notice-level Approved Budget of the Contract (ABC) only against that exact Tender's ABC, and an Award's individual Contract Amount only against that exact Award's Contract Amount. The same numeric reference can identify two different cases. For example, two independently decoded source files may record Award 501 as PHP 100.00 and PHP 110.00, and Tender 501 as PHP 300.00 and PHP 330.00; these are two separate comparisons. Equal ordinary spellings such as 1,200 and 1200.00 do not differ. Repeated line items and aliases of the same file do not create independent comparisons; unsupported non-placeholder values, zero or contradictory values within one file withhold the entire case-field. Blank/recognized placeholders do not supply an amount. Coverage partitions bound case-fields into assessed (at least two comparable distinct digests, including agreement), ambiguous, and unassessed; legacy projections cannot supply decoded evidence. A status of unavailable is not zero or clearance.

Each lead lists positive exact centavo strings and its original reference and monetary cell, release, file SHA-256, logical row and recorded import stamp. The amount values are not ordered by amendment chronology; locate the supplied original files by digest, count logical CSV records after the header before filtering, and match the exact field and case reference. Compare the notice/award document and applicable dated amendments at the correct scope. Do not sum repeated amounts, substitute a lot budget, pick a governing price, infer the order of revisions, treat a contract amount as a payment, or conclude a breach or corruption. A difference in recorded source fields is a review lead, not a finding. The command remains usable on its own. To show these comparisons in a **private** dashboard, use one of these commands (choose a fresh scratch output or an already authorized private release root, not both):

~~~powershell
& $py -B publish_dashboard.py --data $stageRoot --output $scratchDashboard --include-source-amount-conflict-audit
& $py -B publish_dashboard.py --data $stageRoot --release-root $releaseRoot --include-source-amount-conflict-audit
~~~

In **Case Workspace**, open the different recorded amounts audit, or use the source audit case index to choose the exact Award or Tender and monetary field. The comparison can be available even when the record was excluded from scoring. Inspect the distinct values, original cells and file digests, then use that panel's **Print / Save source comparison**. Verify the typed case, field, snapshot identifier and exact source rows in the private PDF. Do not use the browser's ambient Print command as a substitute. Without the opt-in, the report is not included; malformed or unavailable reports are not assessed-zero. This option embeds source evidence in the HTML, so do not distribute it as a demo. It does not change scores or rankings or activate a release.

For a Tender's ABC, inspect the exact notice and dated addendum text or attachment that addresses the notice-level budget. A same-tender closing-time bulletin does not explain differing amounts. A revised annual procurement plan listing PHP 1,900.10 after scope increased is context, not resolution of synthetic Tender 501's PHP 1,850.10 and PHP 1,900.10 fields, absent an exact notice/addendum linking the scope and amounts. For synthetic Award 501, a posted award at PHP 1,000.02 can corroborate that observation, not explain the PHP 1,000.01 value or when a change took effect. Compare the exact award or signed contract and relevant same-scope correction or amendment. Even an exact dated Tender document explaining its budget difference cannot resolve Award 501. Preserve both recorded source observations and the limits of any explanation; never auto-dispose, infer the governing amount, or conclude legal compliance.

**Compare recorded awardee names across editions.** Use the local, read-only diagnostic on a staged root containing the official folder:

~~~powershell
& $py -B tools/audit_awardee_name_conflicts.py --stage-dir $stageRoot
~~~

It compares the Awardee Organization Name text on the exact same Award Reference No. between distinct decoded source-file digests. For example, synthetic Award 610 records North Mill Trading in one file and South Reed Works in another; both exact raw cells and their references, releases, digests, logical records and import stamps are retained. Multiple awardees on different awards under one tender are not this comparison. A Tender with the same numeric reference is not the Award.

The transparent text key uses Unicode NFC, case folding, NFC again, turns ASCII commas and periods into spaces, and collapses whitespace. Case and ordinary formatting changes alone do not create a lead when their keys agree. Other punctuation, diacritics, word order and legal suffixes are retained; these keys are not registered entity identifiers, aliases or fuzzy matching. Recognized whole-cell missing/placeholder values (including N/A, N.A., N / A, Unknown and T.B.D.) do not supply names; a name beginning with an abbreviation such as N.A. Supply is not a placeholder. Unsupported nonmissing text (such as numeric-only, punctuation-only except recognized missing values, or non-whitespace control/format characters) and conflicting comparison keys within one file withhold the award. Repeated rows or aliases of the same file do not establish two independent sources. A bound award is assessed only if at least two distinct digests supply coherent keys; coverage separates ambiguous, assessed and insufficient comparisons. The broader staged disagreement log can contain other raw variants and may exclude a record from scoring; this diagnostic does not change those decisions. Legacy projections are not decoded observations. Unavailable or no lead is not clearance.

Review the exact Award Reference No. and both original Awardee Organization Name cells, then the award notice, signed contract and dated correction or relevant documents and official entity identifiers at the same scope. Different text, legal suffixes and names might refer to the same organization or different organizations; the files alone do not resolve identity, a replacement award, controlling name, publication order, payment, wrongdoing or compliance. Keep raw wording even when a document explains the variation. For a private same-stage dashboard build, explicitly add `--include-awardee-name-conflict-audit` to the documented scratch publisher command. The default dashboard does not carry the report; never publish it publicly. In Case Workspace, select the exact Award in **Different recorded awardee names** or open it from the source-audit index. Review the raw cells, release, digest, logical record and import stamp, and use the selected source comparison print action for that Award only. Use the pinned Python 3.12 validation runtime for this option; the publisher rejects an incompatible Unicode database before fitting or writing. The browser checks the report's comparison keys using the producer's pinned Unicode 15.0.0 semantics, not its installed Unicode version. It displays the original raw text literally, including whitespace and entity-like spellings. Missing, malformed or unavailable reports are not assessed-zero results; print without a current exact selection does not reuse a previous case. The comparison is independent of the anomaly ranking and still works for an Award omitted from scoring. It does not alter the stage or rankings.

**Compare recorded Award Date and Notice to Proceed Date.** Run this local, read-only diagnostic against the staged root containing the official directory:

~~~powershell
& $py -B tools/audit_award_ntp_chronology.py --stage-dir $stageRoot
~~~

The report uses the exact decoded Award Reference No. and the **Award Date** and **Notice to Proceed Date** cells on the same logical source row, in the staged buyer's scope. Strict day/month/four-digit-year spellings, with or without a valid recorded local clock, supply calendar days only. Different days in the two roles are compared; equal days are not a reversal and do not establish the order of events within that day. Recognized missing cells cannot supply a date. A conflicting day or malformed explicit value in either role for the same award withholds the entire award, including a complete pair on a different row. The stage's publication date, contract effectivity/start date and import time never substitute for either role. Legacy projections are not decoded evidence. Row counts retain release aliases, but each bound Award is counted once and multiple aliases do not establish independent evidence. Coverage separates the assessed, ambiguous and insufficient/unassessed awards; unavailable is not assessed-zero or clearance.

For a synthetic Award 610, a row with Award Date 21/10/2026 and Notice to Proceed Date 20/10/2026 supplies a recorded reversal for review. If one file instead has only the Award Date and another only the Proceed Date, as in synthetic Award 612, a merged summary may show the same dates but does not supply a same-row comparison. Award Date 19/10/2026 with Proceed Date 20/10/2026, publication 21/10/2026 and contract start 22/10/2026 is not reversed; if the Award Date is missing, a later publication date must not be used in its place. Match each cited original file's full digest, exact Award Reference No., both raw date cells, release and logical row; check the exact award notice and signed Notice to Proceed for the same scope, together with any dated correction. If notice effectiveness is in question, check the corresponding receipt evidence separately. The recorded date labels do not certify signing, issuance, receipt, publication, contract effectiveness, actual commencement, a legal deadline or wrongdoing. A difference is a source review lead, never a conclusion; the report does not change scoring, rankings, stage or reviews. For a private same-stage dashboard, explicitly add `--include-award-ntp-chronology-audit` to the documented scratch publisher command. The report is not included by default; do not distribute an opted-in artifact publicly. In **Case Workspace**, choose the exact Award in **Recorded Notice to Proceed before Award Date** or open it from the source-audit case index. The panel preserves the two exact raw date cells and their same-row source identity, even when the Award was not scored. Use that selected panel's **Print / Save source comparison** for its private case brief. Missing, malformed, unavailable or unassessed comparisons are not assessed-zero; an ambient print without an exact current source selection must not show another case. The private option adds a source comparison, not a new score or proof of the date of actual issuance or commencement.

**Compare recorded Notice to Proceed Date and Contract End Date.** Run this local, read-only source diagnostic against the staged root containing `official`:

~~~powershell
& $py -B tools/audit_award_ntp_contract_end_chronology.py --stage-dir $stageRoot
~~~

The legacy PhilGEPS [Award Notice Abstract help](https://notices.philgeps.gov.ph/geps/helppages/public/help_AwardNoticeAbstractUI.htm), [printable Award help](https://notices.philgeps.gov.ph/geps/helppages/public/help_printableAwardNoticeAbstractUI.htm) and [Update Award Notice help](https://notices.philgeps.gov.ph/GEPSNONPILOT/helppages/buyercoord/anproceed/help_UpdateAwardNoticeUI.htm) describe separate recorded Proceed, Contract Start and Contract End date fields in the buyer's Award workflow. The diagnostic is deliberately narrower than the published interface: an exact buyer-scoped, typed Award and recorded Bid reference, literal `Posted` Award Notice Status, and two supported calendar dates must be present on the same decoded logical row. The Bid reference is a recorded scope identifier, not proof of an independently matched Tender or a contract/lot. Compare the exact Notice to Proceed Date and Contract End Date roles only; a recorded Proceed day strictly after the recorded End day is a review lead. Strict day/month/four-digit-year spellings with a valid optional local clock supply days only; equal days are not reversals. No Award Date, Contract Effectivity Date, publication/import date, model value or other Award may substitute for either role.

The exact full header attestation is required; missing or extra unsupported heading metadata withholds affected Awards even if a different row appears reversed. Contradictory edition metadata is an error. Legacy projections cannot provide decoded cells. Explicit malformed or competing date values or incompatible Bid scope on any same-Award row withhold comparison, including a partial row elsewhere; missing cells never fill another row. Unknown, missing, canceled or nonliteral-Posted status is not assessed as clear; changing status may reflect legitimate revision, not wrongdoing. One typed Award can supply at most one lead. Keep release aliases as citations without implying independent files, count distinct Awards separately from rows, and distinguish assessed, ambiguous, unassessed and unavailable coverage. Neither missing evidence nor no lead is clearance.

For a synthetic Posted Award with recorded Award Date 01/10/2026, Contract Effectivity Date 03/10/2026, Contract End Date 19/10/2026 and Notice to Proceed Date 20/10/2026, this diagnostic supplies one source discrepancy even though separate NTP-before-Award and End-before-Effectivity checks have no reversal. A split-row pair with the same merged dates is not a lead. Match the cited original file digest, release, logical row, literal Award/Bid references, status and both raw date cells. Inspect the signed Notice to Proceed and corresponding receipt if relevant, the signed contract's schedule and dated amendments, extensions or corrections for exactly that scope. The extract does not establish actual signing, issuance, receipt, work commencement/completion, current status, legally operative end, lateness, payment, compliance or wrongdoing. The report is a local source-only JSON diagnostic, not embedded in the default dashboard; do not publish raw source evidence. Staged header and archive integrity checks do not authenticate the original notice or independently establish that all original same-Award rows were retained. Verify the matching original and its full same-Award scope before relying on a selected citation. This check does not change scores, rankings, stage, notes or live records.

For private reviewer access, build a fresh local derivative of the same explicit staged data. For example, with an existing local parent outside both the checkout and staged data, where the named output directory does not yet exist:

~~~powershell
& $py -B publish_dashboard.py --data $stageRoot --output $newPrivateOutput --include-award-ntp-contract-end-chronology-audit
~~~

This new option is direct-only and must be used alone: specify exactly one `--data`, exactly one `--output` and the full option name once; do not combine it with other audit-report options or release/activation options. The publisher checks the exact selected staged input inventory and raw bytes before the source audit, confirms the copied inputs and recomputed report before model fitting, and verifies the copy again before publication. It must not overwrite an existing output, consume caller-supplied audit JSON, or publish a release. A private derivative contains literal source evidence; keep it local and do not distribute it publicly, including an artifact whose demo UI hides its source controls. The default dashboard does not contain this report; ranks and scored records are not changed by the diagnostic. The direct private derivative is a source-inspection artifact, not an activated review edition or a new writable reviewer-store case; do not pair it with a review database. Use the private dashboard in **Case Workspace**, select the exact Award in **Recorded Notice to Proceed after Contract End Date** or open it from the source-audit case index, even if the Award is absent from the scoring queue. The recorded Bid Reference is context, not proof of a matched Tender. The panel shows all five literal source cells, the release, full digest, logical data record and import context, with separate assessed, ambiguous, unassessed and header-unattested coverage. Unknown or malformed evidence is unavailable, not clearance. Use the selected case's **Print / Save source comparison** for a private case brief. An ambient or stale print must remain neutral. An exact original and its full same-Award scope must still be checked; a citation is not an authenticated notice or a finding of misconduct.

**Verify an Award NTP/end source citation against its original.** In the private source comparison for the exact selected Award, choose **Save source locator** on the specific cited row. If download is unavailable, use the current read-only locator text. Keep this local: the metadata identifies the reviewed Award and source row even though it omits literal source cells, titles and notes. A selected-case print does not include the locator controls or fallback. A stale selection or unavailable report cannot export a locator. The metadata-only v1 PhilGEPS locator for a currently cited row can also be prepared manually. Set `schema_version` to the integer 1, `source_system` to `philgeps_quarterly`, and `audit` to `award_ntp_contract_end_chronology_audit`. Both `selection_key` and `case_id` must be the exact typed case ID (`philgeps:award:` followed by the canonical positive Award reference). Copy `source_release`, full lowercase `source_sha256`, and the positive logical string `source_record_number` from that citation; keep leading-zero raw references in the source, not in the canonical case ID. The ordered `fields` array must be `["award_reference","bid_reference","award_notice_status","notice_to_proceed_date","contract_end_date"]`. An optional `dashboard_snapshot_id` is display context only. Do not include raw values, titles, notes, a Tender case target, or filesystem paths. Save the UTF-8 JSON locally (at most 16 KiB) and pass the matching explicit original CSV/TSV and staged root:

~~~powershell
& $py -B tools/verify_source_row.py --stage-dir $stageRoot --source-file $originalFile --locator-file $locatorFile
~~~

The verifier reconstructs the strict staged lead, validates the exact source-byte digest, original header mapping and source metadata, and independently replays the importer. For this route, matching the selected five fields is insufficient: it compares every retained buyer-scoped row with that same canonical Award in the supplied original, including all mapped literal fields and header-excluded logical row anchors, against the selected staged digest/release's same-Award rows. A stage that removed, reassigned or altered a partial, non-Posted or conflicting sibling is withheld even if its selected row still matches and regenerates a lead. A different Award sharing a Bid reference, a same-number Tender or another buyer is not that same-Award scope. Only a matched result returns the five selected literal cells; no sibling inventory is returned. A missing original or unavailable stage is not clearance, and a byte/scope mismatch is not a finding of wrongdoing. Identical source aliases may match separately but do not establish independent observations. Independently replay each relevant original; one matched original does not authenticate its issuer, verify other digests or establish complete retention of the archive as a whole. The single and batch commands remain read-only and produce no report for public distribution.

**Compare recorded Award Date and Published Date(Award).** Run this local, read-only source diagnostic against the staged root containing `official`:

~~~powershell
& $py -B tools/audit_award_publication_chronology.py --stage-dir $stageRoot
~~~

The diagnostic compares calendar days from the exact decoded Award Reference No., Award Date and Published Date(Award) cells on the same source row, in the staged buyer's scope. Strict supported day/month/four-digit-year spellings may include a valid recorded local clock; only the calendar day is compared. Equal days are not reversals and do not establish order within a day. Missing cells cannot supply a date; partial rows may veto a conflicting or malformed explicit date for the same Award but never fill a missing cell. Tender publication, Date Last Updated, contract effectivity, Notice to Proceed, import time and other Awards on the same Tender never substitute. A same-row Award Date of 20/10/2026 and Published Date(Award) of 19/10/2026 is one recorded reversal; an Award on the same Tender with an absent publication date remains unassessed, even when another Award has an earlier published date. Aliases retain row citations but do not increase the number of distinct Awards. This narrow check requires the edition metadata to establish that all original headings mapped one-to-one to supported columns: the recorded raw header count must equal the number of mapped columns after genuinely absent optional headings are excluded. Extra headings, even benign extras, or missing header metadata prevent that proof (for example, coexistence of an unsupported Publish Date(Award) heading could be ambiguous); every affected bound Award is unassessed even if a different row looks reversed. Do not assume the extra column's meaning or broaden the parser. Contradictory metadata is an error. The archived publication projection is checked for integrity against its original raw cells, not used as date evidence. Read assessed, ambiguous and unassessed coverage separately, including header-unattested Awards and rows; unavailable is not assessed-zero, and no lead is not clearance.

Match the exact Award Notice Number, original source file digest, release, logical row and both literal date cells. Seek the dated award decision or notice, the relevant contemporaneous channel-specific publication record and any dated correction for that exact Award and scope; a Tender header, other award entry, latest update or import time cannot establish the publication date. The recorded field labels do not establish actual public posting time, publication channel, issuance, approval, replacement, compliance, payment or wrongdoing. This source-only diagnostic does not change rankings, stage, review notes or live records. To include it in a private same-stage dashboard, explicitly add `--include-award-publication-chronology-audit` to the documented scratch publisher command. It is not included by default; do not distribute an opted-in dashboard publicly. In **Case Workspace**, choose the exact Award in **Recorded Award publication before Award Date** or select it from the source-audit case index, even when the model queue excluded it. The panel shows literal source-cell values and their release, full digest, logical row and import context, plus separate header-unattested coverage. Use **Print / Save source comparison** only for the current selected Award; an ambient print without an exact current selection must not show another case. Choose **Save source locator** for each exact cited row to request its metadata-only JSON, then verify with its matching explicit original file and staged evidence as described below.

**Find individual recorded Tender line budgets above the same-row notice ABC.** Use a local staged root containing the official directory:

~~~powershell
& $py -B tools/audit_tender_line_item_notice_budgets.py --stage-dir $stageRoot
~~~

The legacy [PhilGEPS notice abstract help](https://notices.philgeps.gov.ph/geps/helppages/public/help_SplashBidNoticeAbstractUI.htm) distinguishes the notice-level budget from a line-item allocation and describes the latter as an estimated budget in the MDB-funded context. It describes the item allocation as bounded by the notice budget. Use the field descriptions as source semantics, not as a current legal determination. This read-only diagnostic binds the exact typed Tender and canonical numbered line within the original-file digest. It requires the same decoded physical source row to contain both positive ordinary centavo-precision Item Budget and notice ABC cells; matching title, classification, solicitation identifier (known blank only with a proven heading), item name, literal supported UOM and positive requested quantity establish narrow recorded scope, not contractual lot identity. Compare exact centavo digit strings, without floating-point conversion or rounding. A missing or ambiguous header, unresolved item-bearing line, competing same-file context/amounts, or conflicting, missing or unsupported notice ABC in that Tender/file withholds affected comparisons. Never fill a missing amount from a different row or file. Separate Award and Tender references even if their numbers coincide.

Synthetic example: Tender 88001 line 1 in one original file records Item Budget of PHP 1,000.01 alongside notice ABC of PHP 1,000.00 on the same logical CSV row. The strictly greater amount is an observation-specific discrepancy. Equality or a lower recorded amount is not this lead; unknown, malformed or incomplete fields are not clearance. A release alias adds source anchors but not another independent file; coverage counts assessed, ambiguous and unassessed Tender-line-file comparisons and unique flagged Tender-line pairs separately. A different edition may record other values without erasing this older observed row or proving which is controlling. Do not add item budgets together, assume their sum must equal the notice budget, multiply by quantity, compare with an Award amount, estimate a unit price, or infer a budget transfer, an overpayment, a payment or wrongdoing.

Match the exact release, full SHA-256, logical source row, numbered line and all ten literal source cells against the original file. Inspect the applicable issued notice/item schedule, specifications, budget breakdown, procurement scope and dated supplements. A replacement schedule or missing attachment requires document review, not automatic clearance or a finding of noncompliance. The diagnostic does not modify the stage, ranking, scores, review notes or live records. For a private same-stage dashboard, explicitly add `--include-tender-line-item-notice-budget-audit` to the documented scratch publisher command using the pinned Unicode 15.0.0 runtime (validation Python 3.12). No report is included by default; do not distribute opted-in dashboards publicly. In **Case Workspace**, open **Recorded item budget above notice ABC** or choose the exact Tender and numbered line in the source-audit case index. Separate cross-edition quantity and budget questions may refer to that same line, but this question concerns each historical same-row comparison. Inspect both recorded amounts and all ten literal source cells for each cited edition/digest/logical row; aliases are not independent observations. Use **Print / Save source comparison** for the current selected line only. Clearing, returning, collapsing or leaving the tab must not print another or stale line. Unavailable or unassessed coverage is not evidence of agreement. Choose **Save source locator** on each exact historical source row to request its metadata-only JSON. If downloading is unavailable, use the keyboard-accessible JSON fallback for the current row only. Neither the file nor the original verification is automatically obtained. Verify each cited original file and logical row independently.

**Compare different recorded budgets for matching Tender line-item details.** Run the local, read-only diagnostic against the staged root containing `official`:

~~~powershell
& $py -B tools/audit_tender_line_item_budgets.py --stage-dir $stageRoot
~~~

The legacy [PhilGEPS notice abstract help](https://notices.philgeps.gov.ph/geps/helppages/public/help_SplashBidNoticeAbstractUI.htm) distinguishes the budget allocated to an item (estimated budget in the MDB-funded context), requested quantity and entered unit from the notice-level budget. Use that field description for source interpretation only, not as a current legal rule or proof of an applicable version. This diagnostic compares the exact `Item Budget` source cell for each canonical numbered line of the exact typed Tender and staged buyer. All compared rows must have the same literal usable notice title, classification, solicitation number (genuine blank only when the heading is proven), item name and supported literal unit; requested quantities must have equal positive exact decimal magnitudes (for example, 10 and 010.000). A missing, malformed, incompatible or unknown context, unknown header layout, unresolved item-bearing line or conflicting same-file values withholds affected comparisons. A line budget must be positive and use ordinary peso spelling with at most two decimal places; no sign, exponent, malformed grouping or inferred rounding. Compare exact centavo digit strings, not floats. Two distinct original file digests are necessary; release aliases add citations, not independent comparisons. The report preserves nine literal source cells, including requested quantity and item budget, and exact release, digest and logical row.

A synthetic example has unchanged notice budget of PHP 10,000 and Award contract amount of PHP 9,500, with unchanged quantities, names and units: line 1 records PHP 6,000.00 and PHP 6,000.01; line 2 records PHP 4,000.00 and PHP 3,999.99. These are two distinct item questions in one Tender review case, not two verified findings. The unchanged notice and Award totals are properties of this synthetic example, not eligibility requirements or validated totals from this line-item diagnostic. The report's assessed, ambiguous and unassessed denominators distinguish missing evidence from assessed-zero. Do not sum the lines, compute a unit rate, infer a budget transfer, net overpayment or choose a controlling version from file edition/import dates. Inspect the exact original files and logical rows, then the issued item schedule or bill of quantities, specifications, budget breakdown and dated supplements that address the exact scope. A line-budget difference does not establish an approved amendment, contractual lot identity, actual award price, payment, noncompliance or corruption. The diagnostic does not change the stage, rankings, review notes or live records. For a private same-stage dashboard explicitly add `--include-tender-line-item-budget-audit` to the documented scratch publisher command using pinned Unicode 15.0.0 (validation Python 3.12). The report is excluded by default; do not distribute an opted-in dashboard publicly. In **Case Workspace**, open **Different recorded line-item budgets** or choose the exact typed Tender and numbered line from the source-audit case index. A Tender may have several separate item questions; the budget comparison requires matching requested quantity, not a comparison of unit prices. Inspect all nine literal source cells and their release, digest and logical row. Use **Print / Save source comparison** for the current selected line only; clearing, returning, collapsing the panel or leaving the tab must clear stale print evidence. Unavailable or header-unattested evidence is not assessed-zero. Choose **Save source locator** on each physical cited row to request a metadata-only JSON download, not a document or verification. If downloading is unavailable, use the exact keyboard-accessible JSON fallback for the current row only. Verify each cited original file and logical source row independently.

**Compare different recorded requested quantities for matching Tender line-item details.** Run the local, read-only diagnostic against the staged root containing `official`:

~~~powershell
& $py -B tools/audit_tender_line_item_quantities.py --stage-dir $stageRoot
~~~

The [PhilGEPS line-item help](https://notices.philgeps.gov.ph/GEPSNONPILOT/helppages/buyer/my_notices/help_BidNoticeLineItemUI.htm) describes line numbers within the notice form, requested quantities and entered units; the [notice abstract help](https://notices.philgeps.gov.ph/geps/helppages/public/help_SplashBidNoticeAbstractUI.htm) distinguishes items and lots. This diagnostic compares only matching recorded details for the exact typed Tender and canonical positive ASCII line number within the staged buyer. It groups by that identity before checking literal non-placeholder item name, unit and notice context. A leading-zero, padded or otherwise noncanonical line number is not silently equated with another line. An unresolved item-bearing row can withhold the Tender's candidate pairs; an entirely empty item block is not zero quantity. Every cited row must come from a fully mapped source layout with coherent manifest and alias coverage and known presence of the Solicitation No. heading. The literal notice title, classification, item name and unit must be usable, and the solicitation number must match literally (a genuine blank is allowed when the header is present). For this diagnostic only, use a narrow allowlist of explicit count units (unit, piece, pc, each, ea and listed plurals) or common metric length, area, volume and mass spellings/abbreviations in the code. ASCII letter case and outer ASCII spaces are ignored only for checking allowlist membership; the original UOM must still match literally. No synonym equivalence or unit conversion. Unlisted units and generic lot, package, set or box units are unassessed; this is an analytical eligibility choice, not an official PhilGEPS token rule. Unknown or extra headings could obscure package context even if other fields look identical, so withhold affected evidence. No parser changes or assumption about the meaning of unmapped headings.

A synthetic Tender 701 line 1, PUMP-ALPHA, piece, records quantities 10 and 12 in two distinct original file digests. Compare only supported positive ASCII decimal tokens with exact numeric equality, not floats, unit conversion or guessed punctuation. For instance, 1 and 01.000 are numerically equal; zero, signs, exponents, grouping punctuation and malformed or missing values do not supply eligible quantities. A sibling line, same-number Award, incompatible item name, unit or context, conflicting rows within one digest, or split partial evidence cannot be used to create this lead. Repeated Award rows carrying the same tender-side line or release aliases may add source anchors, but never add distinct item comparisons or independent source files. Coverage separates decoded and legacy rows, unusable Tender references, empty/unresolved item rows, bound Tender–line pairs, and assessed, ambiguous and unassessed pairs. Header-unattested rows overlap the row categories; header-unattested Tenders count affected distinct Tenders, not necessarily wholly unassessed Tenders. An unproven header layout anywhere in a bound Tender vetoes all its item comparisons, even if the mapped item block looks empty: unmapped headings could conceal alternative line details. For a fully mapped layout with the Solicitation No. heading genuinely absent, a canonical line is withheld; an entirely empty item bundle does not itself veto a Tender with attested layout. Unresolved item identity on an item-bearing row vetoes the affected Tender's pairs. The report's line-item pair counts are separate from unique Tender counts: two different lines on one Tender are two comparison leads in one review case, not two verified findings. Unavailable or unassessed inputs are not evidence of agreement or clearance.

Check the exact bid reference, recorded line-item number, literal item name/unit/quantity and context against both original files using release, full digest and logical record numbers. Then consult the issued notice's item schedule or bill of quantities, specifications, pack/lot scope and any dated [supplement or clarification](https://notices.philgeps.gov.ph/GEPS/helppages/buyercoord/my_notices/help_CreateBidSupplementUI.htm) that addresses that exact line. The [award abstract guide](https://notices.philgeps.gov.ph/GEPSNONPILOT/helppages/public/help_printableAwardNoticeAbstractUI.htm) also describes a required quantity, not a received or delivered quantity. Even matching recorded names and units need not establish an identical contractual lot or technical specification. File edition/import time does not select a controlling version. No finding about actual award, ordered or delivered quantities, price, payment, compliance or corruption follows from this difference alone. This source-only diagnostic does not change rankings, stage, review notes or live records. For a private same-stage dashboard, explicitly add `--include-tender-line-item-quantity-audit` to the documented scratch publisher command using pinned Unicode 15.0.0 (validation Python 3.12). The report is not included by default; do not distribute an opted-in dashboard publicly. In **Case Workspace**, open **Different recorded line-item quantities** or select the exact typed Tender and numbered line from the source-audit case index. A Tender with several eligible comparisons is one review case with separate item questions. Choose **Print / Save source comparison** for the current selected item only; clearing, returning, collapsing the panel or leaving the tab must not print a different or stale item. Unavailable or header-unattested coverage remains separate from assessed-zero. Choose **Save source locator** on each cited row to request a metadata-only JSON download (not a source document or verification). If the browser blocks the download, use the exact JSON fallback while that same row remains selected. Verify each cited original file and exact logical source row independently.

**Compare narrowly defined recorded Tender procurement-mode labels.** Run the local, read-only source comparison on the staged root containing `official`:

~~~powershell
& $py -B tools/audit_tender_procurement_modes.py --stage-dir $stageRoot
~~~

The [legacy PhilGEPS notice creation guide](https://notices.philgeps.gov.ph/GEPSNONPILOT/HelpPages/buyercoord/my_notices/help_CreateNoticeStep1UI.htm) documents Public Bidding and Direct Contracting as distinct notice options and describes funding and rules as separate fields. This deliberately narrow diagnostic compares only those two literal whole-cell labels for the same typed Tender and staged buyer, in distinct decoded file digests. Each relevant row must record the same recognized rules and funding context: `Implementing Rules and Regulations`, `Government of the Philippines (GOP)`, and `Budget for the Contract Approved by the Sanggunian`. Required notice title and classification must be usable and identical; solicitation number, business category and procurement category must match literally (including actual empty cells). Every cited optional header must be confirmed present in the edition manifest; missing header-availability metadata or a missing cited header withholds assessment. Nonempty values attributed to absent headers invalidate the stage. Missing, unsupported or contradictory context is never borrowed from another row. These are comparable recorded strings, not an assertion that the whole procurement scope or governing law has been independently verified. File quarter and import date never determine eligibility or the applicable rules; the report does not assign a direction to the disagreement.

For a synthetic Tender 701, the two exact labels in otherwise matching supported context in files A and B produce one source-review lead with the original recorded cells, SHA-256, release, logical row and import context. The generic stage may already exclude that Tender from scoring; the comparison does not alter the exclusion or declare a new score. It does not pair the same-number Award, another Tender with the same title, or repeated copies of the same digest. A third incompatible row, same-file conflicting labels, missing rules, different context, unknown label, or a broader/scoped pair such as Negotiated Procurement and Small Value Procurement must not produce this lead. Read the assessed, ambiguous and unassessed bound-Tender coverage; unavailable is not assessed-zero, and even assessed agreement is not clearance. Legacy projected cells are not decoded evidence. For a private same-stage dashboard, explicitly add `--include-tender-procurement-mode-audit` to the documented scratch publisher command. The audit is not included by default. Do not distribute an opted-in artifact publicly. In **Case Workspace**, open **Recorded procurement-mode labels differ** or select the exact typed Tender from the source-audit case index, even when the historical queue excludes it. Each comparison shows its literal source reference, mode, recorded context and exact row anchors, independent of the saved scores and private worksheet. Use the selected panel's **Print / Save source comparison** for its private case brief; an ambient print without an exact current selection must not show another case. Choose **Save source locator** next to each exact cited row to request its metadata-only JSON; verify each original separately with the same staged evidence as described below.

Match the exact bid reference and cited raw context cells in the original national CSV/TSV with its file digest and logical record number, including quoted multiline records. Match the exact bid reference and look for a dated notice, supplement or procurement decision that explicitly addresses the mode for the same scope. A supplement that only extends a deadline does not resolve a difference in recorded mode. Presentation order, edition and import time are not an amendment history. A recorded label difference is not proof of a procurement-method switch, invalid choice, favoritism or wrongdoing. Do not derive a legal regime from these strings or from the extract date. If statutory context is needed, locate the governing contemporaneous documents; [GPPB Advisory 09-2026](https://www.gppb.gov.ph/public-advisory-no-09-2026/) expressly withdrew the March 2026 IRR compilation. The report does not change ranks, source data, review notes or live records.

**Preserve the original observation archive when refreshing.** A base with an `evidence_schema_version` manifest key or a non-legacy edition origin must have its observation archive. A missing archive stops refresh before it creates a new stage; a nonregular or linked archive is rejected rather than treated as absent. Keep a complete, trusted copy of the original staged archive, or rebuild from independently retained original extracts and verify their fingerprints. Do not recreate decoded source values from the spreadsheet-safe CSV projection or remove protective apostrophes. For example, the literal source titles `- Synthetic lot` and `'- Synthetic lot` can both export as `'- Synthetic lot`; the projected spelling cannot identify which was recorded. An intact archive preserves each original literal and source row. Only a genuinely older unversioned base with implicit or explicit `legacy_csv_projection` origin may bootstrap from projected CSV, and those historical cells remain projected, not decoded evidence. Archive loss is an evidence-availability problem, not a finding of wrongdoing.

Refresh also checks a present archive against its exact supported schema and edition manifest before creating a stage. Conflicting or missing per-row provenance, invalid logical anchors, duplicate JSON fields, and derived case identifiers or publication dates that disagree with their recorded cells are errors, not values to silently repair. Decoded release aliases of the same file must preserve the same logical rows and raw cells. If the original file with the same digest is supplied again, its decoded row set must agree with the existing decoded edition before replaying or adding another release; legacy projections are not used for this raw-cell comparison. Retain the trusted source and prior stage, diagnose the discrepancy, and rebuild from verified original inputs rather than promoting an inconsistent archive. These consistency checks do not establish authenticity of a source whose original is unavailable, or that its statements are true.

**Audit closing times across PhilGEPS extracts.** Run this read-only check on the local staging root produced by `refresh_official.py --output`. Set `$stageRoot` to the directory **containing** `official`, not the `official` directory or an installed dashboard. A versioned stage needs both `official/provenance.json` and `official/source_observations.jsonl`.

```powershell
& $py -B tools/audit_tender_closing_clocks.py --stage-dir $stageRoot
```

The JSON report lists at most one lead per tender and recorded closing date. For example, 09:00 and 15:00 in two distinct source files are comparable; 09:00 and 09:00:30 could agree because the first cell omits seconds. A repeated copy of the same file is not a second source. Read `coverage.comparable_tender_days` before interpreting `leads`: `assessed` applies only to those tender-days. `unavailable` means no comparison could be made, not that all notices agreed. A valid legacy stage without an observation archive has `coverage: null`. An invalid or incomplete versioned stage returns an error instead of a partial report.

For a lead, match the bid and closing cell in `official/source_observations.jsonl` by release, file SHA-256 and logical record number. Count records from 1 after the header in the original national CSV or TSV, before filtering for Tagum; a quoted field spanning several lines still belongs to one record. A staged match reproduces the displayed cell. To say you checked the original, verify the source file’s SHA-256 against the citation and read that record in the matching file. Then check the signed invitation and any bid bulletins for that tender to distinguish portal closing, bid submission and opening. The import timestamp is not the publication time. The report does not establish which deadline applied, that an amendment occurred, or that anyone acted improperly. It does not change the dashboard rankings or review notes.

**Show audit leads in a local dashboard.** Use the same stage as both the review data and the audit source. Choose a new output directory for a scratch build, or use a private release root for a verified edition:

```powershell
& $py -B publish_dashboard.py --data $stageRoot --output $scratchDashboard --include-tender-clock-audit
& $py -B publish_dashboard.py --data $stageRoot --release-root $releaseRoot --include-tender-clock-audit
```

Run only the command for the build you want. A release build does not activate the edition unless you ask it to. Open **Case Workspace → Tender closing-time audit** and select the exact tender and closing date. An unscored tender can appear here and can have more than one conflicting date. The report does not mark individual tenders as checked or cleared. The option adds source excerpts and row citations to the HTML itself. Use it only for the intended private audience, and do not share the output as a demo. It changes the snapshot identity but not rankings; keep the old build and notes together. Without the option, the report is not included.

**Audit a change in the recorded calendar date.** Add `--include-tender-closing-date-audit` to a private build. Use it instead of the closing-time option, or use both. In **Case Workspace → Tender closing-date audit**, select a bid to compare the dates recorded in distinct source files and see the original rows. If the matching scoring exclusion records an unresolved closing date, the card explains why the tender was not scored.

This comparison uses the staged disagreement report and its original observation archive, not the scored tender table. It does not choose a due date or infer an amendment. Verify the signed invitation and any bid bulletins. An unavailable report or an absent bid is not evidence that dates agreed. Like the closing-time option, this adds excerpts and citations to the HTML. Keep the build private. The date panel rechecks the recorded date prefix against each group heading and requires that each cited decoded file has one consistent calendar day for that tender. Conflicting digest aliases or malformed report cells are withheld from the date panel, case index and selected comparison print; valid sibling panels remain available. The date-prefix grammar permits the recorded suffixes accepted by the importer and does not by itself validate a clock or controlling deadline. These checks establish consistency of the displayed report, not authentication of the original file, independent proof of its complete rows, or validation of a staged scoring exclusion.

**Print either audit.** Select the bid (and the closing date for a closing-time audit), then choose **Print / Save source comparison** in that audit. Before printing or saving a private PDF, check the bid, dates, snapshot ID and source citations in the preview. The browser’s Print command alone shows instructions, not the selected audit. The closing-time panel also rechecks that each cited raw cell has an explicit local clock on the selected day, that all reported rows from each digest have overlapping precision ranges, and that at least two distinct coherent digests have no common clock. A contradictory, malformed or incomplete report is withheld from both the clock panel and the case index; other valid source audits remain reviewable. This is a consistency check of the supplied report, not independent proof that every original row was included or that the cited file or notice is authentic.

**Consolidate overlapping questions by exact case.** In an opt-in private dashboard containing source audits, open **Case Workspace → Source audit case index**. The index derives its choices from the existing validated source-audit panels in that snapshot; it is not a new detector, priority score, review assignment, or completeness statement. It is not shown in the ordinary dashboard without source audits or in demo mode. Missing, unavailable and malformed reports are not treated as clean assessments.

Select the exact **Award** or **Tender** case, then open the particular audit question. A case with multiple questions appears once, with separate actions for each existing selection, including the recorded closing day or amount field where applicable. The action opens and focuses that panel's original selector; use its existing **Print / Save source comparison** control and confirm the exact cited selection, not the index itself. The case index does not add a new print context.

When a source comparison was opened through the index, use **Back to source audit case** to focus the originating question. From the source picker, press Tab to reach the link and Enter to return; then move to the next question for the same exact case. This does not change the source comparison or print it. Changing the selection, leaving the workspace, closing the relevant disclosure or replacing the report invalidates the return. Directly opened comparisons do not have an index return.

For example, synthetic Award 601 has amount-spelling and contract-period leads, and synthetic Tender 601 has a notice-order lead: **two cases, three source leads**. Award and tender identifiers remain distinct even when their digits match. Candidate tender references cited inside an award-link conflict and release aliases do not add cases or leads. Recorded award-status context is not an anomaly lead and is not counted. The counts cover only the indexed validated reports; they do not measure independent corroborations, review attempts, supported findings, corruption or cases cleared. Do not rank by the number of questions.

For [blinded reviewer measurement](../FRESH_TENDER_PILOT.md), retain the predeclared criterion and assignment for each allocation; do not count repeated visits, printing, or multiple audit questions as additional attempts. In a synthetic example, one 8-minute attempt supporting only a different discrepancy is one attempted case with one supported discrepancy and zero primary-criterion matches, not two attempts or two findings. This illustrates the accounting rule, not measured reviewer performance. Do not show the source-audit index in a blinded condition intended to conceal the primary flag.

**Check whether a tender row records closing before publication.** Use the local staging root containing `official`:

```powershell
& $py -B tools/audit_tender_notice_order.py --stage-dir $stageRoot
```

This read-only JSON audit compares **Published Date** and **Closing Date** on the same decoded row for the same bid reference. An earlier closing day is enough to establish the recorded order. On the same day, both cells need explicit clocks whose precision ranges do not overlap. For example, publication at 15:00 and closing at 09:00 is a lead; publication at 09:00 and closing at 15:00 is not. For otherwise eligible rows the day-based scoring gate can give both examples `non_positive_notice_window`; that reason alone does not identify a reversal. This audit does not change the gate or the scores.

Equal or overlapping clocks (such as 09:00 and 09:00:05), or a date without a clock on the same day, leave the order unknown. Cells split across rows are never combined. Two usable values for the same field on different days or in disjoint clock ranges make a tender ambiguous, even if one row is partial. Legacy projections cannot supply a lead.

`coverage.bound_tenders` counts distinct valid tender IDs on decoded rows. Each is assessed, ambiguous, or unassessed. `coverage.comparable_rows` counts ordered same-row pairs before ambiguous tenders are set aside. Row counts and citations can include the same file under multiple release labels; leads count tenders, not copies. An empty list means no supported reversal among assessed tenders. `unavailable` means none could be assessed. A valid legacy stage without the observation archive has `coverage: null`; a broken versioned stage returns an error instead of a partial report.

Match **both literal cells** in the original national extract at the cited release, verified file SHA-256 and logical record number. Then check the original notice and dated bid supplements for that reference. Import time is not publication time. Reversed fields do not establish when the notice was posted, which deadline applied, an amendment, noncompliance or corruption.

**Review tender notice order in a private dashboard.** Choose a new private local output directory. Use the same private staging root for the dashboard and its source rows:

```powershell
& $py -B publish_dashboard.py --data $stageRoot --output $scratchDashboard --include-tender-notice-order-audit
```

For a private sealed edition, use `--release-root $releaseRoot` instead of `--output $scratchDashboard`. This builds the edition without activating it. Omitting the notice-order switch leaves the report out, even if another audit is enabled. Including it changes the snapshot, not the scores or rankings.

Open **Case Workspace → Tender notice-order audit**. Under **Tender to compare**, select the exact bid reference, even if the tender was not scored. Read **Published Date (raw cell)** and **Closing Date (raw cell)** together at each cited row, using the precision and coverage rules above. Choose **Print / Save source comparison** inside that panel. Before saving, check the tender, both literal cells, release, file digest, logical record number and snapshot ID in the preview. Use the signed original notice and dated supplements to check which deadline applied.

The HTML embeds the raw cells and citations. Closing the panel or switching to demo mode does not remove them. Do not put an opt-in build on a demo or public server. Keep the HTML and any PDF with the intended private reviewers.

**Check recorded award notice status in the context of linked award totals.** This optional read-only JSON command uses the local staging root containing `official`:

```powershell
& $py -B tools/audit_award_status_context.py --stage-dir $stageRoot
```

An extract's linked award total sums the identifiable projected awards with usable amounts when complete; it is not a current commitment or payment total. In a synthetic example, a recorded `Cancel` award of 80,000 and a separate `Posted` award of 90,000 for a tender with 100,000 ABC leave a linked total of 170,000 and ratio 1.70. This does not establish that one replaces the other, that either is in force, or that the difference is improper.

The report is **source context, not an anomaly lead**. It lists each award once when at least one decoded row jointly contains valid award and bid references, an ordinary nonnegative Contract Amount spelling, and the exact literal `Cancel` in **Award Notice Status** (not Bid Notice Status). It preserves every available decoded row for that award, including competing `Posted` labels, blank/unknown labels, partial rows and different amounts. It does not normalize status synonyms or use release or import order to select a current label. The selected ordinary amount spellings are conservative diagnostic eligibility, not an authoritative export grammar. Neither a split pair nor a legacy projection can supply a trigger. A conflicting usable bid or malformed non-placeholder bid makes the award ambiguous and withholds tender-associated context.

Read `coverage.bound_awards` as distinct valid decoded award references. It partitions into ambiguous, assessed and unassessed awards. An assessed award either has a jointly eligible `Cancel` row or has only jointly eligible literal `Posted` rows; an otherwise unknown or partial label without an eligible trigger is unassessed. `context_awards` is a subset of the assessed awards, not a finding count. Eligible-status and other-bound row counts include release aliases; distinct award counts do not. An assessed report with no contexts does not establish that all awards are active. `unavailable` means no award was assessable; a valid legacy stage without the observation archive has null coverage, while broken versioned stages error.

For each context, match all four raw cells (award reference, bid reference, Contract Amount and Award Notice Status), edition, exact file SHA-256 and logical record number against the original extract. Review the actual projected awards and lots separately to establish which amounts contribute to the total. The report does not verify inclusion in the aggregate, cancellation reason, current award/contract status, re-award, payment, active or net amount, noncompliance or corruption. Check the original award notice, bid notice, and dated cancellation or re-award documents using their respective identifiers. Do not subtract an amount or infer a replacement from the recorded label alone. The command does not change records, totals, scores, rankings, or reviews.

**Review recorded award notice status in a private dashboard.** Build from the same `$stageRoot` as the diagnostic and use a fresh private output directory:

```powershell
& $py -B publish_dashboard.py --data $stageRoot --output $scratchDashboard --include-award-status-context
```

For an inactive private sealed edition, replace `--output $scratchDashboard` with `--release-root $releaseRoot`; choose exactly one destination and do not activate. The report is not included by default, and including it changes the snapshot identity, not the aggregate, scores or ranking. Open **Case Workspace → Recorded award notice status**. Select the exact award reference and confirm its associated tender. From a matching Award or Tender source card, use **View recorded status for award …** to open the appropriate context; where several awards match a tender, choose the specific award instead of treating them as one. Unscored awards can also have source context.

Read each row's literal **Award Reference No.**, **Bid Reference No.**, **Contract Amount**, and **Award Notice Status**, including blank and competing labels. The screen and printed comparison preserve the decoded cell text, including entity-like spellings (for example, literal `&amp;#67;ancel` and literal `&#67;ancel` are distinct, neither is a recognized `Cancel`), whitespace and malformed amounts from non-triggering rows. Do not interpret those spellings as recognized status or validated amounts. Compare the original file's digest and logical CSV row number. The tender's own Bid Notice Status is a different field. Do not infer the status of a different award, which rows are included in the total, or what the current contract or payment amount is. The number of contexts is not a count of anomalies or findings.

Use the panel's source-only print control; verify exact selected award, tender, all cited source cells, release, file digest, logical record numbers, and dashboard snapshot. A panel that is absent or unavailable, or has no contexts among assessed awards, cannot establish all awards remain active. The opt-in HTML contains the report even if the panel is closed or demo mode is selected. Neither is access control. Keep the HTML and printed evidence with intended private reviewers; never publish or serve the opt-in copy on a public or demo target.

**Verify an exact original-extract row for a conflicting award-to-tender reference.** The v1 locator supports the conflicting-reference audit and the distinct recorded amount-conflict, awardee-name and Award/NTP chronology audits described below. Supply a versioned JSON locator, an explicit original national CSV/TSV file and the same local staging root. It does not search downloads or fetch files. This locator is a **synthetic illustration**; use exact values from your own selected source citation in a private JSON file `$locatorFile`:

```json
{
  "schema_version": 1,
  "source_system": "philgeps_quarterly",
  "audit": "award_bid_reference_audit",
  "selection_key": "philgeps:award:9",
  "case_id": "philgeps:award:9",
  "candidate_case_id": "philgeps:tender:20",
  "source_release": "2026Q4",
  "source_sha256": "78737601b060c105b4b892ff55774ec7f5c8ecedaef4b8c64ee189008651ccde",
  "source_record_number": "2",
  "fields": ["award_reference", "bid_reference"]
}
```

The row number is a canonical positive decimal **string**, not a text line number or filtered row index. The case and selection key identify the exact award; the separate candidate case identifies the cited tender. An optional `dashboard_snapshot_id` may contain the originating lowercase 64-hex snapshot ID for context only; it is not authenticated. Do not include raw cells, notes or paths in the locator. Only the explicitly supported audit types and their exact field lists are accepted.

```powershell
& $py -B tools/verify_source_row.py --stage-dir $stageRoot --source-file $originalFile --locator-file $locatorFile
```

The verifier matches the exact candidate and anchor against the regenerated staged audit, verifies the original file's SHA-256 and byte count, and replays the importer's decoding and logical-record numbering on a temporary verified copy. For the conflicting-reference locator a match returns only the two exact decoded reference cells. In this synthetic example, row `2` starts at physical line 4 because a preceding out-of-scope quoted record spans two lines; the literal award and bid are `0009` and `00020`. Renamed byte-identical files can match, but files with different bytes cannot.

`matched` returns exit 0; `mismatch` or `unavailable` returns exit 1 without cells. Invalid inputs return a sanitized error (invalid arguments exit 2). Use an explicit local source file no larger than 1 GiB, a valid stage, and a locator no larger than 16 KiB. The command does not change the supplied files, scores or reviews. Missing evidence is not clearance. A match verifies consistency of these two decoded cells with the cited staged observation and independently supplied source bytes, not the file's authenticity, all other cells, an official notice, an amendment, which candidate is correct, or noncompliance or corruption. Verify the original procurement documents and dated supplements separately. Keep the locator, stage, original extract and any receipt private.

**Verify an exact original-extract row for a recorded amount difference.** Use the same single-row command above and an explicit original file. Select the exact Award Contract Amount or Tender ABC in the private source comparison dashboard, copy the source release, complete SHA-256, and logical row from that citation into a private locator JSON. This example illustrates the required keys; the all-a digest is fictional and must be replaced by the exact cited file digest:

~~~json
{
  "schema_version": 1,
  "source_system": "philgeps_quarterly",
  "audit": "source_amount_conflict_audit",
  "selection_key": "philgeps:award:501|contract_amount_php",
  "case_id": "philgeps:award:501",
  "field": "contract_amount_php",
  "source_release": "2026Q4",
  "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "source_record_number": "2",
  "fields": ["award_reference", "contract_amount_php"]
}
~~~

For Tender 501 use the typed case `philgeps:tender:501`, selection key `philgeps:tender:501|approved_budget_php`, field `approved_budget_php`, and ordered fields `["bid_reference", "approved_budget_php"]`. Use the exact cited row, release and digest for that specific comparison. Do not add `candidate_case_id` to an amount locator; the locator variants remain distinct. An optional valid lowercase `dashboard_snapshot_id` is only display context. A match returns the two exact raw decoded reference and monetary cells in the chosen role, not a parsed or confirmed price. Other raw cells and private notes are not returned. An amount locator matches only a cited observation of a currently reproducible same-role conflict in the supplied stage, not arbitrary unscored records or amount cells; missing, unsupported and ambiguous evidence cannot be substituted. Keep locator and result paired, and verify the exact original file and amount role before checking dated notices, award documents or amendments. Match does not establish correctness, payment or wrongdoing. In the selected private amount comparison, choose **Save source locator** beside the particular cited row. This requests a local JSON download and exposes the identical read-only JSON for manual saving if the download is blocked. The locator contains the exact typed case, monetary field, release, full digest and logical row, not the raw amount, source file path, or review notes. Check its identity against the row and use the matching original file with the single or batch verifier. No download occurs on merely opening a comparison; the fallback is cleared when leaving that selection. If the locator exceeds the verifier's 16 KiB limit, it cannot be downloaded; do not truncate an identity. The existing award-bid-reference locator download is unchanged. Keep the private locator and its paired verifier result together; neither is a signed receipt.

**Verify an exact original-extract row for a recorded awardee-name difference.** In the selected private awardee-name comparison, choose **Save source locator** beside the exact cited source row. This requests a local metadata-only JSON download and exposes the identical selectable read-only JSON for saving manually if the download is blocked. Compare the typed Award case ID, release, full SHA-256 and logical row with the selected citation. The following schema is a synthetic illustration; never use its fictional digest instead of the actual cited one. The optional lowercase `dashboard_snapshot_id` is only display context. Keep the JSON locator private.

~~~json
{
  "schema_version": 1,
  "source_system": "philgeps_quarterly",
  "audit": "awardee_name_conflict_audit",
  "selection_key": "philgeps:award:610",
  "case_id": "philgeps:award:610",
  "field": "awardee",
  "source_release": "2026Q1",
  "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "source_record_number": "1",
  "fields": ["award_reference", "awardee"]
}
~~~

Use the same single-row or batch command with the pinned Python 3.12 runtime, the corresponding original CSV/TSV file and the same local staged root. The awardee route requires Unicode 15.0.0 and regenerates lead membership from the supplied stage; it does not verify an arbitrary row or accept a Tender with the same numeric reference. Do not add `candidate_case_id`, a raw name, or a file path to this locator. Each successful result returns only the two exact decoded cells: Award Reference No. and Awardee Organization Name. The original file's bytes and importer metadata must match, and the logical row, buyer and literal raw cells must agree. A spreadsheet save or line-ending conversion can change the original fingerprint even when the text looks identical; quoted multiline cells count as one logical CSV record, not several physical lines. A normalized comparison key agreeing while literal cell text differs is not a match. Withheld, absent or malformed inputs return no cells. The locator contains only identity metadata, never the raw awardee text, original file path or review notes. Merely choosing or printing a comparison does not download a locator; leaving the exact selection clears its fallback. If the locator exceeds 16 KiB, do not truncate its identity. The existing Award-bid and amount locator variants remain separate.

Verify each of the conflicting observations separately with its own matching original file and the staged evidence set used for that dashboard comparison. The verifier recomputes lead membership against the supplied stage; a nonmatch does not necessarily mean the original download is wrong. For example, a later stage with an internally contradictory third file may withhold the previous comparison even if the original file is unchanged. A later stage with a coherent third name may still match the original row without proving which historical comparison was displayed. A match confirms only that the cited row's selected cells and supplied original agree with the supplied stage, not all observations, publisher authenticity, the controlling supplier identity, a replacement, a correction, chronology, payment or corruption. Keep the locator and paired private result together, and check the exact award notice, registered entity identifier and signed contract or dated correction separately.

**Verify an exact original-extract row for recorded Award / Notice to Proceed chronology.** In the selected private chronology panel, choose **Save source locator** beside the exact cited source row. It requests a local metadata-only JSON download; if the download is blocked, save the identical selectable read-only JSON as UTF-8. Compare its typed Award case ID, release, full SHA-256 and logical record number with the intended citation. Opening the comparison alone downloads nothing; leaving the selection clears its fallback. Locators larger than the verifier's 16 KiB limit are withheld, not truncated. Keep the private locator paired with its verification result. The synthetic schema illustration below uses a fictional digest; use the actual cited source identity.

~~~json
{
  "schema_version": 1,
  "source_system": "philgeps_quarterly",
  "audit": "award_ntp_chronology_audit",
  "selection_key": "philgeps:award:610",
  "case_id": "philgeps:award:610",
  "source_release": "2026Q4",
  "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "source_record_number": "2",
  "fields": ["award_reference", "award_date", "notice_to_proceed_date"]
}
~~~

Use the same single or batch verifier with the matching explicit original file and staged evidence set used for the dashboard comparison. Do not add `field`, `candidate_case_id`, raw cells, notes or a source file path; an optional valid lowercase `dashboard_snapshot_id` is display context only. On a match, the verifier returns exactly three literal decoded cells: Award Reference No., Award Date and Notice to Proceed Date. It uses the original byte fingerprint, importer metadata, logical record number, buyer, currently reproducible same-row chronology lead membership and exact raw values. Different rows of the same award can have equal normalized days but different literal clocks or date spellings; each locator must replay its own row, not a different row with equivalent days. Logical records count quoted multiline cells as part of one row. An incorrect file, wrong row, missing or contradictory staged evidence, or modified literal source cells are withheld without cells, even if dates normalize equally. A nonmatch need not mean the original file is wrong; a different stage may change assessment eligibility. A match is not historical dashboard exposure, a signed notice, proof of actual issuance, receipt or commencement, or evidence of wrongdoing. Review the exact award notice and signed NTP for the same scope, and receipt evidence separately if effectiveness matters. Multiple matched rows for the same award are not multiple independent findings.

**Verify an exact original procurement-mode Tender source row.** In the selected private recorded-mode comparison, choose **Save source locator** beside the intended cited row. It requests a local metadata-only JSON download; if blocked, save the identical selectable read-only JSON as UTF-8. Compare the typed Tender case ID, release, full SHA-256 and logical record number with the intended citation. Opening the panel downloads nothing; leaving the selection clears the fallback. Locators larger than 16 KiB are withheld, not truncated. The synthetic reference and digest below are illustrative; use the actual cited values.

~~~json
{
  "schema_version": 1,
  "source_system": "philgeps_quarterly",
  "audit": "tender_procurement_mode_audit",
  "selection_key": "philgeps:tender:610",
  "case_id": "philgeps:tender:610",
  "source_release": "2026Q4",
  "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "source_record_number": "2",
  "fields": ["bid_reference", "procurement_mode", "applicable_procurement_rules", "funding_source", "funding_instrument", "notice_title", "classification", "solicitation_number", "business_category", "procurement_category"]
}
~~~

Use the pinned Python 3.12 environment and the same single or batch verifier with the explicit matching original file and staged evidence set. Do not add `field`, `candidate_case_id`, raw cell values, file path or review notes; optional lowercase `dashboard_snapshot_id` is display context only. A match returns exactly the ten literal decoded cells in the locator, including genuine empty cells where the source header exists. It verifies the file bytes and size, original importer metadata (including optional header availability), logical row, buyer, current reproducible typed Tender audit membership and exact raw values. It does not authenticate the original publisher or show that the same case was visible in an earlier dashboard. A different stage can withhold a match even if the original file is unchanged.

Repeated literal column headings are refused by the original decoder. For this procurement-mode verifier only, simultaneous canonical and legacy funding headers (Funding Source and Source of Funds) withhold that original row even if the values are equal; an unambiguous alias-only file can be verified. This is a conservative evidence check, not a change to parsing, scoring or existing staged reports. Keep each locator and verification result paired: a match of one cited original does not establish the unambiguous headings or cells of its counterpart file. Verify each cited original separately before claiming both were checked. Same-number Awards are not interchangeable with Tenders; logical rows and file aliases do not count as independent findings. No cells are returned on nonmatch or unavailable. A match is not a procurement-method switch, a chronology, an amendment, proof of the applicable rules, favoritism or wrongdoing.

**Verify an exact original Award publication chronology row.** In the selected private publication comparison, choose **Save source locator** alongside the intended cited row. It requests a local metadata-only JSON download; if blocked, save the identical selectable read-only JSON as UTF-8. Compare its typed Award reference, source release, full SHA-256 and logical record number with the intended citation. Opening a case downloads nothing; leaving the selection clears the fallback. Locators larger than the verifier's 16 KiB limit are withheld, not truncated. The fictional example illustrates only the schema; use actual cited metadata.

~~~json
{
  "schema_version": 1,
  "source_system": "philgeps_quarterly",
  "audit": "award_publication_chronology_audit",
  "selection_key": "philgeps:award:610",
  "case_id": "philgeps:award:610",
  "source_release": "2026Q4",
  "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "source_record_number": "2",
  "fields": ["award_reference", "award_date", "award_published_date"]
}
~~~

Run the same local single or batch verifier using each locator's explicit matching original file and the staged evidence set. The optional lowercase 64-character `dashboard_snapshot_id` remains display context only. Do not include raw cells, notes, paths, candidate ID or a separate field selector. A match returns exactly Award Reference No., Award Date and Published Date(Award) raw decoded cells from the cited logical row. The stage must reproduce the exact source-only lead, with fully accounted-for original header width and verified metadata, current Award case identity and consistent publication projections. The original file must match the digest, size, header layout and importer metadata; wrong files or rows, extra or undocumented headings, aliases with missing attestation, or contradictory source cells cannot provide a match. A different staged evidence set can also withhold a previously valid original. Check each cited original independently; a matched row does not authenticate the publisher, establish actual public posting time/channel, decision timing, approval, compliance or wrongdoing. Match the exact Award Notice Number to contemporaneous award and publication evidence and dated corrections.

**Verify an exact original row for a recorded Tender item budget above notice ABC.** Choose **Save source locator** on the exact selected historical source row. Its metadata-only JSON identifies the typed Tender, canonical numbered line, source release, full SHA-256 and logical CSV record number. Changing or clearing selection invalidates the copy fallback. Fictional example:

~~~json
{
  "schema_version": 1,
  "source_system": "philgeps_quarterly",
  "audit": "tender_line_item_notice_budget_audit",
  "case_id": "philgeps:tender:88001",
  "selection_key": "philgeps:tender:88001|1",
  "line_item_number": "1",
  "source_release": "2026Q4",
  "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "source_record_number": "1",
  "fields": ["bid_reference", "line_item_number", "notice_title", "classification", "solicitation_number", "item_name", "unit_of_measure", "quantity", "item_budget_php", "approved_budget_php"]
}
~~~

Run the same single or batch verifier with pinned Python 3.12 (Unicode 15.0.0), the metadata-only locator (up to 16 KiB), the exact staged evidence set and the explicitly supplied original local file. A valid optional dashboard snapshot ID is display context only. No raw cells, source paths, candidate IDs, additional field selectors or private notes belong in the locator. On a match the verifier reproduces the ten literal source cells, including both monetary roles, for the precise typed Tender/line/file/logical record in the current stage's historical same-row comparison. One eligible original digest suffices; an alias remains a separate citation, not a separate independent file. A later clean distinct file does not invalidate the earlier recorded observation or establish which version governs. For this same-row audit, verification additionally compares the selected Tender's entire original-file scope against the corresponding staged decoded rows, including sibling lines and empty item rows. Missing, altered or rebound sibling evidence in that file withholds the selected row even if its own ten cells have not changed; output still contains only the ten requested cells. A mismatched row, sibling, Award, different source digest, missing or ambiguous original heading, split partials or changed same-file scope cannot supply those ten cells. Verify every cited original independently: the exact row match is not authenticity, applicable approval, actual price, lot, payment, overpayment, compliance or wrongdoing. Seek the applicable issued item schedule, specifications, budget breakdown and dated supplements for the exact scope.

**Verify an exact original Tender line-item budget row.** Choose **Save source locator** for the exact physical source row in the private selected-line comparison. Its metadata-only JSON identifies the exact typed Tender, canonical numbered line, source release, full SHA-256 and logical record number. Changing or clearing selection invalidates the copy fallback. Fictional example:

~~~json
{
  "schema_version": 1,
  "source_system": "philgeps_quarterly",
  "audit": "tender_line_item_budget_audit",
  "case_id": "philgeps:tender:610",
  "selection_key": "philgeps:tender:610|1",
  "line_item_number": "1",
  "source_release": "2026Q4",
  "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "source_record_number": "2",
  "fields": ["bid_reference", "line_item_number", "notice_title", "classification", "solicitation_number", "item_name", "unit_of_measure", "quantity", "item_budget_php"]
}
~~~

Run the same single or batch verifier with pinned Python 3.12 (Unicode 15.0.0), the locator, exact staged evidence set and explicitly supplied original local file. The locator is limited to 16 KiB; the optional lowercase 64-character dashboard snapshot ID is display context only. Do not include raw cells, private notes, candidate IDs, field selectors or file paths. A match reproduces only the nine literal source cells for the selected budget-line and physical CSV logical row. The typed Tender and canonical line must match the current stage's budget comparison, not a quantity-only sibling, Award, line-item number mistaken for the CSV row, different alias/edition, unknown or contradictory original header, or changed original bytes. It requires the known original buyer, exact importer/header mapping, and all literal values including requested quantity and Item Budget. A match does not establish the controlling version, lot identity, unit rate, actual price or payment, a budget transfer, an approved amendment, or wrongdoing. Verify every cited original separately, then compare the exact issued item schedule, specifications, budget breakdown and applicable dated supplements.

**Verify an exact original Tender line-item quantity row.** Use **Save source locator** on the exact physical source row in the private selected-line comparison. The metadata-only JSON identifies the typed Tender, canonical numbered line, source release, full SHA-256 and logical record number. A rejected or unsupported save can expose a keyboard-accessible copy fallback; changing or clearing selection invalidates it. Locators over 16 KiB are withheld. Fictional example:

~~~json
{
  "schema_version": 1,
  "source_system": "philgeps_quarterly",
  "audit": "tender_line_item_quantity_audit",
  "case_id": "philgeps:tender:610",
  "selection_key": "philgeps:tender:610|1",
  "line_item_number": "1",
  "source_release": "2026Q4",
  "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "source_record_number": "2",
  "fields": ["bid_reference", "line_item_number", "notice_title", "classification", "solicitation_number", "item_name", "unit_of_measure", "quantity"]
}
~~~

Run the same single or batch verifier with pinned Python 3.12 (Unicode 15.0.0), this locator, the exact staged evidence set and the original local file. Compare the explicit line-item number as a literal positive ASCII ordinal string, not a source record number, Award ID, lot number or a numeric amount. The selection key must bind it to the exact typed Tender. The optional lowercase 64-character `dashboard_snapshot_id` is display context only; no raw cells, private notes, file paths, candidate or separate field selector belong in the locator. A match reproduces only the eight exact source cells for the chosen item and logical row. It requires exact current stage membership for that typed Tender and line, verified file bytes, importer and original header consistency, buyer and all eight raw values. A sibling line in the same Tender, same-number Award, different row or file, unknown/contradictory header layout or mismatched stage must not supply those cells. Extra headings withhold affected Tenders even when the selected mapped line appears valid. A match does not establish the applicable version, lot identity, quantity ordered/delivered, price, authenticity or wrongdoing. Verify each cited original separately, then compare with the issued item schedule, specifications and dated supplement for that exact scope.

**Verify several cited rows in one local command.** When several private source locators are ready, supply each with its own explicit matching original file (1–16 pairs):

```powershell
& $py -B tools/verify_source_rows.py --stage-dir $stageRoot --pair $locatorA $originalA --pair $locatorB $originalB
```

The JSON envelope lists one result per pair in command-line order (`index` starts at 1). A validated locator stays with its status; malformed locators return only a sanitized `error` entry. Only `matched` entries return the selected decoded cells (two for the reference, amount or awardee-name variants; three for Award/NTP or Award publication chronology; five for Award NTP/Contract End chronology; eight for Tender line-item quantity; nine for Tender line-item budget; ten for same-row Tender item budget versus notice ABC or procurement-mode comparison). `mismatch`, `unavailable` and `error` are distinct and do not contain cells; exit 0 means all matched, exit 1 means at least one did not match or errored, and invalid arguments exit 2. Keep the result private. The command saves repeated interpreter startup, **not** the stage or original-file checks: every pair independently validates its stage and explicitly supplied original, even when the path/digest repeats. There is no shared or historical snapshot receipt or cache; a stage change between pairs is not a single atomic observation. Keep exact locators and the corresponding outcomes together. The optional dashboard snapshot ID remains context only, not proof of the HTML shown or when a reviewer saw it. For an as-seen evaluation retain the exact private artifact and frozen queue receipt; if unavailable, leave the historical exposure unresolved. The single-row command remains unchanged.

**Check competing recorded bid references for the same award.** Set `$stageRoot` to the local staging root containing `official` and run:

```powershell
& $py -B tools/audit_award_bid_references.py --stage-dir $stageRoot
```

A lead means the same canonical award reference has different canonical bid references in at least two distinct decoded source-file digests. For example, award `00501` linked to bid `00901` in one file and award `501` linked to bid `902` in another is a cross-file discrepancy. Leading zeros do not create a different identifier; aliases of the same digest are not independent files. Multiple different awards for one bid can be legitimate. Blank or placeholder references cannot corroborate a link; a malformed non-placeholder bid reference or conflicting bids within a single digest withholds the award from this cross-file assessment. Legacy projections do not supply decoded evidence.

Read `coverage.bound_awards` as the number of distinct valid decoded award references, including those without a usable bid. It partitions into ambiguous, assessed (usable coherent links from at least two distinct digests) and unassessed. The counts for invalid bid awards and within-digest conflicts can overlap; their union is the ambiguous count. An empty lead list among assessed awards is not clearance; `unavailable` means none could be assessed. Valid legacy stages without an observation archive have null coverage; broken versioned or unreadable stage inputs return an error.

For each lead, inspect each candidate tender separately and match both literal reference cells, release, file SHA-256 and logical record number against the original extract. A `withholding_receipt: "matched"` is only a matching staged scoring-exclusions declaration for this exact award and candidate set, not independent authentication. `"not_verified"` means a matching receipt was not established, including an award outside the scoring projection; it does not establish that the link was not withheld. The source discrepancy is separate from the pipeline declaration. Use the actual award notice by award reference and original bid notices for the cited tender references, including dated corrections. Do not open a tender notice by its award number or choose a preferred link from import order.

The report is read-only and does not resolve the link, fill or change a total, change scores, verify an amendment, establish which bid applies, or establish noncompliance or corruption. The default dashboard does not include this report.

For a private reviewer copy, opt in during the build; the report and dashboard use the same staged inputs. Choose **one** output: a fresh private HTML path, or a sealed inactive release built with `--release-root $releaseRoot` **instead of** `--output $scratchDashboard`. Do not activate the release.

```powershell
& $py -B publish_dashboard.py --data $stageRoot --output $scratchDashboard --include-award-bid-reference-audit
```

In **Case Workspace → Conflicting award-to-tender references**, choose the canonical award under **Award to compare**. Under each **Candidate tender M**, check the separate tender case ID and the raw **Award Reference No.** and **Bid Reference No.** cells. Record the dashboard snapshot, source edition, file digest and logical row for each competing reference. An award and a tender with the same digits are not the same case. **Matching staged withholding receipt** means the stage contains the exact expected declaration for that award; the panel does not authenticate it. **Staged withholding receipt not verified** is not evidence that no receipt or withholding exists. Neither status selects a winning tender. Check the official award record, candidate tender documents and any dated correction by their respective references; do not construct a notice URL from the award number or infer an actual amendment, intent or legal finding.

For each cited row, choose **Save source locator**. This explicitly requests a local JSON download containing only the v1 verifier locator (typed award and candidate tender, source release, file digest, logical row, field names, and optional snapshot context). If the browser blocks the download, save the identical selectable read-only JSON below that row as a UTF-8 `.json` file. Supply that file as `$locatorFile` to the exact-row verifier above; you still need the matching original extract and stage. Verify the digest, release and row in the locator against the intended row. Keep the locator and its corresponding verifier result together in a private case folder (for instance, the locator basename plus `.result.json`). The result alone is not a unique source citation: in a synthetic rehearsal, two distinct file digests with rows 2 and 1 both yielded literal `0009` / `00020`, yet exchanging the original files or row numbers failed verification. Match means that exact cited row and supplied source were consistent, not that this candidate is correct. A download is not a signed receipt, and does not include raw cells or review notes.

Use **Print / Save source comparison** in that panel, then confirm the selected award, candidate references and source rows in the printout. The private HTML embeds the report: collapsing the panel or opening demo mode is not access control. Keep the HTML and its printouts with the intended private reviewers. Never publish the opt-in build or serve it through a public or demo server.

**Check whether an award date precedes recorded tender closing.** Set `$stageRoot` to the local staging root containing `official`, then run this read-only JSON command:

```powershell
& $py -B tools/audit_award_tender_chronology.py --stage-dir $stageRoot
```

This audit compares the literal **Award Date** (not Published Date(Award)) and **Closing Date** for the exact award reference and bid reference **on one decoded source row**. For example, an award recorded on October 15 and closing recorded on October 19 is a lead. The inverse is assessed but not a lead. On the same day, only a pair of non-overlapping recorded clock ranges establishes precedence; equal or overlapping clocks and date-only same-day pairs remain unknown. Never combine partial rows to create a pair.

Competing usable recorded award dates for that award, competing closing dates for that bid (including tender-only rows and other awards), or conflicting/malformed non-placeholder bid relationships make the award ambiguous. Multiple awards may share a bid legitimately. A blank link cannot supply evidence. Legacy projections are never evidence for this comparison. `coverage.bound_awards` counts every distinct valid award reference on decoded rows, including those without a known bid. It partitions into assessed, ambiguous and unassessed awards; row counts include release aliases, while lead counts do not. An assessed report with no leads means none among the assessed awards, not clearance of the others. `unavailable` means no award could be assessed; a valid legacy stage without an observation archive has null coverage, and a broken versioned stage errors.

For every lead, match both raw references and both date cells to the exact release, verified file SHA-256 and logical record number in the original extract. Check the award documents and the original linked tender notice with its dated supplements; do not treat the recorded closing field as the controlling deadline. Import time is not publication time. A reversed recorded order is a review lead, not evidence of a particular procurement method, actual award decision time, disregard of a deadline, noncompliance or corruption. This command does not change scores, rankings, staged records or reviews and is separate from the dashboard.

**Review award-before-closing leads in a private dashboard.** Use the same local staging root as the command above. Choose a new private output directory:

```powershell
& $py -B publish_dashboard.py --data $stageRoot --output $scratchDashboard --include-award-tender-chronology-audit
```

For a private sealed edition, replace `--output $scratchDashboard` with `--release-root $releaseRoot`; do not supply both. This builds the edition without activating it. Without the award-tender chronology switch the report is absent, even if another audit is included. Adding the report changes the snapshot ID, not the scores or rankings.

Open **Case Workspace → Award-before-closing audit**. Under **Award to compare**, select the exact award and check its associated tender, including for unscored cases. The award reference and bid reference identify different records: never substitute one for the other, even when the numbers match. Read **Award Reference No. (raw cell)**, **Bid Reference No. (raw cell)**, **Award Date (raw cell)** and **Closing Date (raw cell)** together on each cited row. Verify the original extract’s file SHA-256, release and logical record number. Then check the award documents for the exact award and lot against the original notice for the exact tender and its dated supplements. The extract alone does not establish the controlling deadline, actual decision time, noncompliance or corruption.

**Check the notice and submission step before interpreting timing.** Match the system notice reference and the documented submission step (for example, eligibility/shortlisting versus submission of bids), not just an agency solicitation label. The [legacy PhilGEPS bid notice help](https://notices.philgeps.gov.ph/GEPS/helppages/public/help_SplashBidNoticeAbstractUI.htm) describes separate associated notices for different steps and a nonunique agency solicitation number. This describes the portal fields, not current procurement law or a presumption about a case.

Synthetic walkthrough: Award `501` links to Bid `901`; the extract records October 15 as the award date and October 19 as the closing date. Suppose a related Bid `902` has the same solicitation label but is for another submission step with its own deadline. Use `902` only as context; it cannot confirm or replace the closing date for `901`. The raw extract comparison stays as recorded and the relevant historical deadline remains unresolved. If a dated, separately identified addendum explicitly linked to `901` and the relevant step records an updated closing date, cite the addendum and its date, document the old and new recorded times, and keep the extract cells unchanged. The [legacy supplement help](https://notices.philgeps.gov.ph/GEPS/helppages/buyercoord/ancs/help_CreateBidSupplementUI.htm) describes how a postponement can update a notice. This is evidence of the stated change only; confirm the applicable version, step and lot from the dated official documents before claiming the controlling deadline or any discrepancy. Never infer the step or amendment from title, status, identical solicitation label, or the latest abstract alone. If the linkage or historical evidence is incomplete, record it as unresolved. These are synthetic reviewer controls, not findings about actual notices. For a measurement pilot, predeclare the exact notice, step and documentary criterion. A related notice alone is unassessed for that criterion; a properly cited but unrelated discrepancy is not a match. The measurement tool checks record and citation structure, not the meaning of a document, so the coordinator must verify the criterion against the cited text before attesting a match.

To save just that comparison, use **Print / Save source comparison** inside the panel. Check both references, both literal date cells, their row citations and the snapshot ID in the preview. The HTML embeds the entire audit report, not just the selected lead. Closing the panel or switching to demo mode is not access control. Never serve this opt-in build on a public or demo target; keep the HTML and any PDFs with authorized private reviewers.

**Check award contract periods.** This optional, read-only command prints JSON. Set `$stageRoot` to the local staging directory **containing** `official`:

```powershell
& $py -B tools/audit_award_contract_periods.py --stage-dir $stageRoot
```

A lead means one decoded row records a contract end day **before** the effectivity day for that award. Dates split across rows or editions never make a pair, and legacy projections do not supply either date. A conflicting recorded day, even on a partially filled row, leaves the award unassessed.

The report counts each assessed or ambiguous award once and lists at most one lead per award. Row counts and citations may include the same file under different release labels; they are not counts of independent sources. Read `coverage.assessed_awards` alongside `leads`: an empty list means no supported reversal among those assessed. Awards without a readable pair are not negative results. `unavailable` means no comparison was possible. A valid legacy stage without an observation archive has `coverage: null`; a broken versioned stage returns an error.

For each lead, match the award reference and **both raw cells** to the cited release, source SHA-256 and logical record number (count from 1 after the national file header, before filtering). Verify the original file digest before calling it an original-source check. Then compare the signed contract and any dated amendments. The extract alone cannot establish the applicable period, a changed deadline, actual work dates, noncompliance or wrongdoing. The command does not change the dashboard, scores, reviews or staged files.

**Review award contract periods in a private dashboard.** Build from the same staging root used for the audit. For a new local output directory, run:

```powershell
& $py -B publish_dashboard.py --data $stageRoot --output $scratchDashboard --include-award-contract-period-audit
```

For a private sealed edition, replace `--output $scratchDashboard` with `--release-root $releaseRoot`. This does not activate the edition. The award option works alone or alongside either or both tender audit options. Omitting it leaves the award-period report out of the build; that is not a negative result.

Open **Case Workspace → Award contract-period audit**, select the award by its reference, then choose **Print / Save source comparison** in that panel. Check the award ID, both recorded dates, full snapshot ID and row citations in the preview. For a manual check, use the exact award reference to identify the signed contract and its dated amendments. An award reference is not a tender reference; do not paste it into a tender notice URL.

A lead can appear even if the award was not scored. Including the report creates a different snapshot, not a new score, ranking or review decision. Its raw date cells and citations are embedded in the HTML, even when the panel is closed. Keep both the dashboard and any PDF with the intended private reviewers; do not share them as a demo.

**Check an individual award amount against its recorded notice-level budget.** Set `$stageRoot` to the local staging root containing `official` and run:

```powershell
& $py -B tools/audit_award_notice_budget.py --stage-dir $stageRoot
```

A lead means one decoded row with both valid references records **Contract Amount** for that award numerically greater than **Approved Budget** for the linked tender notice. For example, `1,000.01` against `1,000.00` differs by one centavo. The command uses exact positive ordinary monetary spellings with at most two decimal places, not rounded parser output. The three centavo fields are decimal strings to preserve precision. It never substitutes Item Budget, a contract payment, a merged or total awarded amount, or an amount from another row. Equal and lower values are assessed without a lead, not clearance. A missing/unusable cell cannot supply a comparison.

Competing usable values, non-placeholder unsupported monetary cells (including zero), or conflicting or malformed non-placeholder bid relationships withhold the affected award from assessment. Compare other rows by their own roles: a tender's ABC must be consistent even on tender-only rows or rows for a different award; an award's amount must be consistent even without a bid on another row. Multiple legitimate awards can share a bid. Legacy projections do not supply evidence.

`coverage.bound_awards` counts distinct valid award references on decoded rows, including awards with no usable bid. It partitions into assessed, ambiguous and unassessed. `coverage.comparable_rows` counts complete positive ordinary same-row pairs before conflicts are excluded. Release aliases may repeat rows and citations but not awards. A present report with no assessed awards is unavailable, not evidence of absence; a valid legacy stage without the observation archive has null coverage. Broken versioned stages error.

Verify both literal references and both amount cells at the cited release, exact source-file SHA-256 and logical CSV record number. Compare the original award document, notice, applicable lot scope and dated corrections or amendments. The two roles may represent different scopes even on one row; the numerical comparison is not a verified budget ceiling, legal excess, spending or payment, overpayment, noncompliance or corruption. The existing scope-unverified statutory abstention remains unchanged. This command is a separate read-only review lead, not a score or new dashboard ranking.

**Review an award and its notice budget in a private dashboard.** Use the same `$stageRoot` you checked with the command above. Choose a new private local output directory:

```powershell
& $py -B publish_dashboard.py --data $stageRoot --output $scratchDashboard --include-award-notice-budget-audit
```

For a sealed private edition, replace `--output $scratchDashboard` with `--release-root $releaseRoot`. Supply exactly one destination; this command does not activate the edition. The report is absent unless you include the switch. Inclusion changes the snapshot, not the scores or rankings.

Open **Case Workspace → Award versus notice budget audit**. Under **Award to compare**, select the award reference, not the linked bid reference. An unscored award can appear. Match **Award Reference No.**, **Bid Reference No.**, **Contract Amount**, and **Approved Budget of the Contract** to the four raw cells on the same cited record. The peso amounts and their numerical difference preserve the exact centavos without floating-point rounding. The comparison uses the notice-level ABC, not an item budget, a sum of awards or an amount paid.

Choose **Print / Save source comparison** inside that panel. In the preview, check the selected award and tender IDs, four raw cells, numerical difference, release, file SHA-256, logical CSV record number and full snapshot ID. Verify the award document, original notice, lot and dated supplements before interpreting the difference: the two figures need not cover the same scope. It does not establish a legal ceiling, overpayment, noncompliance or corruption.

The HTML contains the entire included report, even with the panel closed or in demo mode. Neither is access control. Never serve this opt-in build on a public or demo target. Keep the HTML and any PDF with their intended private reviewers.

**Check apparent agreement between recorded amounts.** Use the local staging root **containing** `official`. This read-only command prints a JSON report; it does not change scoring, rankings or review notes.

```powershell
& $py -B tools/audit_source_amount_syntax.py --stage-dir $stageRoot
```

For the same tender, the check compares its approved budget (`approved_budget_php`); for the same award, it compares its contract amount (`contract_amount_php`). It never compares the two roles, even when the references look identical. For example, an award showing `1,25` in one file and `125` in another produces an `apparent_normalization_agreement` lead: the existing parser returns `125.00` for both. That is parser output, not the intended price. Ordinary spellings such as `₱1,250.00` and `1250.00` alone do not produce a lead. This check covers selected comma and peso-sign placements, not every spelling; it does not define the quarterly export format.

Read `coverage.assessed_case_fields` before interpreting `leads`. Assessment requires eligible decoded cells from at least two different source-file digests, at least one ordinary spelling and no conflicting parser-accepted amount for that case and field. Repeated release labels for the same file do not count as a second file. When the status is `assessed`, `leads: []` means only that this pattern was not found among assessed case-fields. `unavailable` means none could be assessed; a valid legacy stage without an observation archive has `coverage: null`. A broken versioned stage returns an error.

For a lead, match each exact raw cell to its release, file SHA-256 and logical record number (count from 1 after the national file header, before filtering). Verify each original file's digest, then compare the same field with the relevant notice, award document or dated amendment. The import time does not establish amendment order. Neither a budget nor an award amount establishes payment; a lead is not a finding of corruption, and no lead is not clearance.

**Review source amount syntax in a private dashboard.** Build from the same stage you checked above, with a new private output directory:

```powershell
& $py -B publish_dashboard.py --data $stageRoot --output $scratchDashboard --include-source-amount-syntax-audit
```

For a private sealed edition, replace `--output $scratchDashboard` with `--release-root $releaseRoot`; do not supply both. This builds the edition without activating it. The switch works alone or alongside any combination of the tender closing-time, tender closing-date and award contract-period audit switches. Omit it and the report is absent, not assessed as clear. Including it changes the snapshot, not the scores or rankings.

In **Case Workspace → Source amount syntax audit**, select the exact case **and field**. A tender and an award can share a number; the tender’s approved budget is not the award’s contract amount. Unscored cases can appear. Compare each literal entry under its release, full file digest and logical record number. The normalized number only shows what the parser returned. Do not use it to infer a price, payment or budget-to-award ratio. To check the amount, use the matching original document; do not construct a notice link from a bare number.

Choose **Print / Save source comparison** inside the panel. Before saving, check the case type, reference, field, snapshot ID and source citations in the preview. The HTML embeds the raw cells even with this panel closed; the PDF also contains source excerpts. Keep both with the intended private reviewers, not in a shared demo.

**Reviewing a DPWH contract.** Match the contract ID in the snapshot to the source documents before recording a finding.

- **Flood-map match:** A project ID identifies a map match, not flood exposure. If the component ID is missing, the project match still stands; the component is unknown. If the project ID is missing, use the recorded type of work. Flood-control work can have no map link in this snapshot.
- **Cost and approved budget:** The cost filter includes a contract only when its recorded cost is strictly more than 100.05% of its recorded approved budget for the contract (ABC). At a ₱10,000.00 ABC, ₱10,005.00 does not qualify; ₱10,005.01 does. This is a screening cutoff, not a legal limit. No flag is not evidence of compliance. Compare the signed contract, approved budget and any approved variations for the same work. To establish what was paid, check payment records; the recorded contract cost is not a payment total.
- **Completion dates:** The variance is recorded actual completion minus recorded target completion. For example, May 15 minus May 10 is **+5 days**. If a dated approval moved the deadline to May 20, that same +5 does not establish late performance. Check the applicable completion date, approved extensions and completion certificate for the exact contract.

**Find recorded DPWH actual end dates before recorded starts in an explicitly supplied file.** This read-only diagnostic accepts a local DPWH CSV or GZip-compressed CSV, not a URL, and does not fetch any records. Supply the exact file you intend to inspect:

~~~powershell
& $py -B tools/audit_dpwh_completion_chronology.py --original $originalDpwhFile
~~~

Optionally supply the expected lowercase full SHA-256 as the exact byte-identity check:

~~~powershell
& $py -B tools/audit_dpwh_completion_chronology.py --original $originalDpwhFile --expected-sha256 $originalSha256
~~~

Without an explicit release pair, this report is **supplied-file only**, not a sealed edition, official source-authenticity receipt, or assertion that the record belongs in the Tagum dashboard. The normal sealed release contains the curated, sorted projection and provenance, not necessarily the original countrywide mirror CSV/GZip. A digest of the actual supplied file bytes (compressed bytes for GZip) is different from a digest of decompressed or normalized text. The optional expected digest checks equality only; it does not verify the origin. A logical CSV record number counts the header as record 1 and a quoted multiline record as one record; it is not a row number in the curated projection or a physical text-line number.

The diagnostic compares exact, usable contract identities, an explicit recorded Completed status, and strict valid recorded start and actual end dates from the same unique raw row. A synthetic record SYN-REV at logical record 2 is labeled Completed, start 2026-06-10, actual end 2026-06-09. This is a recorded chronology discrepancy, not a conclusion about actual completion. Equality or a later date is not this lead; missing, invalid, incomplete, ongoing or conflicting evidence must not become assessed-zero. Unclear header layout, duplicate contract identities and ambiguous component/row scope withhold affected comparisons; do not combine two rows or infer dates from a different file. A planned target date, model input, imputed duration or delay status never substitutes for the recorded actual end or recorded start.

Check the exact supplied file digest, logical record and literal source cells, then the applicable signed notice to proceed or start record, completion or acceptance evidence and dated corrections for the same contract and scope. A mirror row and its digest do not authenticate a document, establish false completion, contractual lateness, breach, payment, noncompliance or corruption. This diagnostic does not change scores, rankings, the review store, or live records and is not embedded in the dashboard.

**Limit the same chronology check to an exact installed release.** Supply both the local release root (the directory containing `editions`) and the exact full lowercase release ID, together with the caller's original mirror file:

~~~powershell
& $py -B tools/audit_dpwh_completion_chronology.py --original $originalDpwhFile --release-root $releaseRoot --release-id $releaseId
~~~

The command verifies the explicitly selected edition, its sealed curated DPWH projection and recorded provenance. The original's actual container SHA-256 must equal the recorded DPWH source digest; if an optional `--expected-sha256` is also given it must agree. It checks exact literal contract ID, title, status, recorded start and actual end date against the curated row, plus the listed preserved scope fields where available. It never chooses the active release or downloads a missing original. A record outside the projection is excluded even if its dates are reversed. An absent or mismatched projected identity is counted as unbound; a duplicated original ID with any matching tuple is ambiguous, even when only one raw row matches. Neither is assessed or cited as a lead. The report includes the selected release and snapshot IDs, the sealed provenance and projection digests, the original container digest, compared field names, coverage and exact original logical record citations. Invalid seal, conflicting digest, unsafe input or malformed projection returns an error without a partial report or fallback to supplied-file scope.

The verified release and matching cells establish consistency with that edition, not the source's authenticity, correct geography, complete extraction, actual work or corruption. Compare independently obtained signed and dated records. This is a local read-only CLI, not a new dashboard flag or a change to scores, ranked exports or reviewer data.

**Compare the recorded DPWH target completion date with the recorded start date.** This separate local read-only diagnostic requires the original file and an explicit verified installed source edition:

~~~powershell
& $py -B tools/audit_dpwh_release_target_chronology.py --original $originalDpwhFile --release-root $releaseRoot --release-id $releaseId
~~~

The optional exact lowercase `--expected-sha256` must agree with the source container digest pinned in the selected release. The command checks the same original compressed or plain container bytes, verified sealed provenance, curated DPWH projection and model-input descriptor. It requires an exact unique literal ID, title, status, recorded start and `target_end_date` tuple in both the header-attested original and the sealed projection, with the same optional preserved context fields where available. No active or latest release, no supplied-file fallback, and no substitutions from actual completion, another project, or model estimates. A logical original CSV record counts the header as 1 and one quoted multiline record once; the curated row order does not supply the locator.

Compare two strictly valid recorded Gregorian calendar days. A lead means **the recorded target completion date is earlier than the recorded start date**. Equal or later dates do not yield a reversal. Literal status is context, not eligibility; a blank recorded status remains blank, and other noncompleted or unfamiliar labels are not interpreted as wrong. A missing, malformed or different actual end date does not veto the independent target/date pair, and an actual-end-only reversal is not a target-date lead. Missing or invalid required dates, unsupported context, ambiguous duplicated ID, mismatched tuple and absent projected ID are withheld or unassessed; outside-projection rows are excluded. Missing, contradictory or ambiguous headers, malformed original/projection or seal, unsafe path or inconsistent digests cause a sanitized refusal rather than an assessed-zero result. Read the mutually exclusive coverage categories and the selected release/snapshot, provenance/projection hashes, original full container digest and source logical row. Only the exact five literal source cells for eligible leads are returned.

The DPWH [signage example](https://www.dpwh.gov.ph/dpwh/sites/default/files/webform/civil_works/advertisement/25pg0018_-_pdf_plan.pdf#page=36) distinguishes Started, Target Date of Completion and Date Completed, and the [project profile form](https://www.dpwh.gov.ph/dpwh/sites/default/files/issuances/DO_50_s2020.pdf#page=4) separately records original and revised schedules. These are document-finding aids, not definitions of the current contractual obligations or of every historical extract. An early planning target and a later reported start can both be accurate. Verify the signed NTP or start record, contract schedule, applicable approved revisions or dated corrections for the exact same contract and scope. A target-date lead is not proof of an impossible actual chronology, delay days, incorrect status, governing deadline, breach, payment, compliance or wrongdoing; a no-reversal record is not clearance. The comparison verifies consistency of specified fields with the selected edition, not source authentication or complete extraction. It does not alter scores, ranked outputs, review notes or live data; this command returns a local JSON report, and the separate private dashboard option is described below. Keep raw source evidence private.

**Open verified target chronology leads in a private reviewer dashboard.** Use the same explicit sealed source release and matching original, with a separate private direct-only publisher option and a new local output directory outside the repository, scoring inputs and source release root:

~~~powershell
& $py -B publish_dashboard.py --data $explicitDataDir --output $newPrivateOutput --include-dpwh-release-target-chronology-audit --dpwh-original $originalDpwhFile --dpwh-source-release-root $releaseRoot --dpwh-source-release-id $releaseId
~~~

Supply each argument exactly once. Do not combine the new option with other audit flags, release installation or activation. The publisher verifies the source report and the exact raw DPWH projection and provenance in the copied scoring inputs before fitting, after assembly and before publication; it does not establish that unrelated Award and Tender inputs are from the selected DPWH source release. It binds the report to the modern project identity set and the matching scoring-input hashes without rewriting model-derived project fields or changing scores. Model display values may be normalized (for example an empty recorded status can be null, or a number-like title can be numeric); the source card preserves the verified literal raw cells separately. The private report and its source binding are not part of the default dashboard and cannot be injected as user-supplied report JSON. The private output is sensitive source evidence, a direct inspection derivative rather than an activated review edition; keep it local, not paired with a review database or shared publicly.

In **Infrastructure**, select the separate recorded-target-before-start filter and open the exact DPWH contract to read its source target chronology comparison, including projects outside the evaluation queue. The report shows literal recorded source status, start and target dates (not estimated model planned duration or actual completion), the selected source release and snapshot identities, full digests, and original logical CSV row. The private viewer has a separate snapshot identity. Missing or invalid evidence does not establish clearance; a case without a listed lead is not necessarily assessed. Use only the selected case's print action for the private comparison and do not treat an ambient or stale print as a selected source record. Check the applicable signed schedule and approved dated revisions before relying on these roles; neither an exact source comparison nor an imputed model duration establishes a governing deadline, actual late days, noncompliance or wrongdoing.

**Open verified actual-completion chronology leads in a private reviewer dashboard.** The separate publisher opt-in uses the same explicitly selected source release and original file. Set `$explicitDataDir` to curated scoring inputs whose DPWH projection and provenance bytes match that source release, and `$newPrivateOutput` to a new directory outside the repository, input data and source release root (its parent must exist).

~~~powershell
& $py -B publish_dashboard.py --data $explicitDataDir --output $newPrivateOutput --include-dpwh-release-completion-chronology-audit --dpwh-original $originalDpwhFile --dpwh-source-release-root $releaseRoot --dpwh-source-release-id $releaseId
~~~

Open the generated dashboard locally and use the Infrastructure chronology evidence control to inspect exact in-scope source leads, including records outside the scored evaluation queue. The case evidence shows the literal date cells, original logical row, source container digest and the source release identity. The private derivative dashboard has its own snapshot ID; it is not the selected sealed source edition. The publisher checks exact raw digests of both curated DPWH and provenance inputs before fitting and again on the scoring copy; other Award and Tender inputs are not necessarily from the selected source release. A missing or inconsistent original or input must fail, not silently produce a clean report. No evidence outside the verified curated scope is included. A selected project with no lead is not necessarily assessed or compliant.

This opt-in is direct-output only, not an installation or activation. It does not change model inputs, scores or ranked CSVs. Keep the entire generated directory private: the embedded report remains in the HTML file even if a presentation mode hides it. Do not share the private file, publish it, or treat a recorded date reversal as proof of actual completion, payment or wrongdoing. Refer back to the signed notice/start record, completion/acceptance record and dated corrections.

**Check whether the exact historical original is available before review.** The source release records the SHA-256 of the original container, but the sealed edition need not contain that national CSV/GZip. The unversioned mirror URL or the filename alone cannot identify the historical bytes. Use this read-only preflight with one explicitly selected installed DPWH source release and one to sixteen local candidate files, in order:

~~~powershell
& $py -B tools/check_dpwh_original_availability.py --release-root $releaseRoot --release-id $releaseId --candidate $firstOriginal --candidate $secondOriginal
~~~

The preflight verifies the selected release, including the sealed DPWH projection and provenance byte digests and their model-input descriptor. It does not parse the projection. The output identifies the selected source release and expected original-container digest, then reports only each supplied candidate's ordinal and status (`byte_match`, `byte_mismatch`, or `unavailable`). A renamed byte-identical candidate can match; an independently recompressed GZip or line-ending-resaved CSV can differ even if decoded content looks the same. Candidates are not decoded, searched for, copied, downloaded or retained. An absent, empty, oversized, unsafe or changing local file is unavailable; no result is inferred about other locations. Repeated candidates are counted as supplied positions, not independent originals. Exit 0 means at least one supplied file matches the recorded raw digest; exit 1 means no match or the check could not be performed; exit 2 indicates invalid command arguments.

Retain the exact original container privately in a known operator-controlled location, indexed by its raw digest, not in the generated dashboard or public repository. Do not replace an older original with a newer mirror copy. A byte match is a prerequisite for exact source replay, not proof that the file decodes, is authentic, supports a particular lead, or establishes actual work, payment, compliance or corruption. Use the exact row verifier separately.

**Replay only the selected DPWH actual-completion chronology citation.** A reviewer can hand off a small metadata-only JSON locator instead of the full private dashboard or multi-case report. On an exact selected chronology lead in the private Infrastructure inspector, choose **Save source locator** to download only its metadata. If the browser prevents the download, use the local copy fallback and save the JSON yourself. Reselect the case if the inspector or source release changed; stale controls must not reproduce a former selection. The locator is not included in a printed brief, and it contains only metadata (including the exact contract ID), not the title, dates, status, or review notes. The locator has schema `bantay-dpwh-chronology-source-locator/v1` and exactly these keys:

- `schema`, `dpwh_contract_id` (literal string, including any leading zero), `source_csv_row` (original logical record number, header is record 1).
- `source_sha256` and `source_format` (`csv` or `gzip`), identifying the original container, not decompressed text.
- `source_release_id`, `source_snapshot_id`, `source_provenance_sha256`, `source_projection_sha256` from the source card, **not** the private derivative viewer snapshot.
- `fields`: ordered JSON array `["dpwh_contract_id","title","status","start_date","actual_end_date"]`.

Do not put raw cells, private notes, filesystem paths or additional keys in the locator. Save the UTF-8 JSON (maximum 16 KiB). The receiving reviewer explicitly provides the original container and installed release root; nothing is downloaded or selected from the active pointer.

~~~powershell
& $py -B tools/verify_dpwh_chronology_source_row.py --locator $locatorFile --original $originalDpwhFile --release-root $releaseRoot
~~~

Exit 0 (`matched`) returns only that exact citation's five literal cells and the validated locator. The verifier repeats the full release-bound source check; it will not select an arbitrary row, accept a re-gzipped file with different bytes, or reuse a different edition with similar values. Exit 1 (`mismatch`, `unavailable`, or invalid input) returns no raw cells; exit 2 indicates invalid command arguments. Neither a negative verification result nor missing evidence is a negative finding. A match verifies reproduction of the recorded discrepancy against the selected sealed source, not authenticity or actual project dates, completion, payment, compliance or wrongdoing. Keep the locator, source, and receipt private.

**Replay one selected DPWH target-date chronology citation.** Open the exact verified target lead in the private **Infrastructure** inspector. In its **Recorded target end precedes recorded start** card, choose **Save source locator**. This requests a local metadata-only JSON download named `bantay-dpwh-target-chronology-<sourceReleaseId>-<sourceSha256>-row-<logicalRow>.json`. If the download is unavailable or blocked, save the identical selectable read-only locator JSON yourself as a UTF-8 `.json` file; nothing is uploaded or copied to the clipboard automatically.

The control is available only for the current selected verified target lead, not an ordinary or demo view, an invalid report, or an unlisted case. Switching selection, leaving the inspector or changing the displayed source evidence invalidates the earlier on-screen control and copy fallback; reselect the exact citation before saving again. An already saved file still identifies its original historical citation, not another case. The selected case's printed brief can include the recorded target comparison but never the locator controls or JSON. Hand off only the intended locator privately. The same-named control in the actual-completion card uses its distinct actual-completion schema; do not relabel actual-end evidence as a target lead. If preparing a locator manually from the verified target report instead, use the same metadata-only contract below.

Use the schema `bantay-dpwh-target-chronology-source-locator/v1` and exactly these ten keys. Copy the values without trimming, converting IDs, or shortening hashes:

- `schema`: the literal target schema above.
- `dpwh_contract_id`: the selected lead's exact string ID, preserving case and leading zeros; `source_csv_row`: that lead's original logical CSV row as an integer (the header is row 1, so the first data row is 2).
- `source_sha256`: the report's `source.sha256`, which must also match the selected lead's `source_sha256`; `source_format`: the report's `source.format` (`csv` or `gzip`). The digest is of the original container bytes, even for GZip.
- `source_release_id`, `source_snapshot_id`, `source_provenance_sha256`, `source_projection_sha256`: respectively the report's `release.release_id`, `release.snapshot_id`, `release.provenance_sha256`, and `release.projection_sha256`. Use those exact source-edition values, **not** the private viewing dashboard's snapshot ID.
- `fields`: the ordered JSON array `["dpwh_contract_id","title","status","start_date","target_end_date"]`, not the actual-end fields from the other verifier.

All five digest values are full lowercase SHA-256 strings. Save the locator as UTF-8 JSON (maximum 16 KiB, no duplicate or extra keys) in a private local location. Do not include raw title, status or date cells, review notes, paths, or the full report. The identifier and digest metadata can identify the reviewed source, so this is not an anonymous handoff.

Supply that locator, the exact original container, and its installed source release root (the directory containing `editions`), each once. The locator selects the source release; the verifier does not use the active pointer or the viewing dashboard.

~~~powershell
& $py -B tools/verify_dpwh_target_chronology_source_row.py --locator $targetLocatorFile --original $originalDpwhFile --release-root $releaseRoot
~~~

Exit 0 (`matched`) returns the validated locator and only the five literal cells of that selected target lead. A blank recorded status is returned as the empty string, not as a model estimate or an inferred project state. The verifier repeats the full release-bound target audit and requires the exact surviving ID, original logical row, container and source-edition metadata; it cannot return an arbitrary row or substitute the actual completion date. Recompressed/resaved containers and another edition with similar values are not substitutes.

Exit 1 with `mismatch` or `unavailable` returns status-only JSON without a locator or raw cells. Invalid locator metadata or unsupported local input also exits 1 with a generic error on standard error and no raw output. Exit 2 means invalid command arguments. Do not read a refusal or no match as a finding or clearance. A match reproduces a recorded target-before-start discrepancy against the selected sealed source; it does not authenticate the source, establish a current governing deadline, actual start or completion, days late, payment, noncompliance or wrongdoing. Keep the locator, source and exact-cell receipt private.

**Optional DPWH edition check.** Set `$olderEdition` and `$newerEdition` to two exact installed edition directories, not release roots or active pointers. Set `$contractId` to the exact DPWH contract ID.

```powershell
& $py -B tools/compare_dpwh_editions.py --left $olderEdition --right $newerEdition --contract $contractId
```

The tool verifies both sealed editions before comparing six stored fields: title, status, start date, target completion date, actual completion date, and schedule variance derived from recorded dates. A missing or duplicate contract ID is an error, not evidence the project was removed. A usable difference gives `recorded_difference`; all six matching gives `same_selected_recorded_fields`; otherwise it gives `comparison_unknown`. Absent or unusable fields stay unknown. `same_snapshot` does not imply independent evidence. Differences prompt a source check, not a finding; matching fields do not verify what the portal originally showed or carry a review forward. No edition, active pointer, or review database is changed.

**Find DPWH contracts whose recorded amounts differ between editions.** This read-only check scans all contracts in two exact installed edition directories. Set `$leftEdition` and `$rightEdition` to those directories, not to a release root or an active pointer. The tool verifies each seal and its embedded snapshot before printing JSON. Left and right are the sides you supplied, not a claim about which record came first. If `same_snapshot` is true, both sides have the same snapshot ID; they are not independent observations.

```powershell
& $py -B tools/audit_dpwh_edition_amounts.py --left $leftEdition --right $rightEdition
```

Read `leads` by exact contract ID and field. Only a unique ID present in both editions is matched. The tool compares recorded contract cost (`contract_cost_php`) with recorded contract cost, and approved budget (`abc_php`) with approved budget. It uses saved project fields, not a model input, a cost-to-budget ratio or a budget substituted for missing cost. For example, ₱80,000.00 on the left and ₱95,000.00 on the right against the same ₱100,000.00 ABC give one **cost** lead, even though neither cost triggers the dashboard’s above-100.05% filter.

Check `coverage` before interpreting an empty list. Invalid IDs and IDs found on one side only are not compared. A sealed dashboard with duplicate exact usable DPWH IDs in either record list now fails Python semantic release verification; no partial comparison report is produced from that malformed edition. For **each** amount field, `same + changed + unknown` equals the number of matched IDs. Both sides must contain a positive JSON number representing an exact whole number of centavos. The DPWH extract withholds nonpositive values in both fields: a zero, negative, missing, quoted or fractional-cent amount is unknown, not a comparable price. The tool also reports unknown if the exact number written in the dashboard differs from the numeric value verified for the snapshot because of precision loss. It does not round the amount to force a comparison. An empty list means no comparable amount differed, not that every contract was checked.

For each lead, retain both release and snapshot IDs, then check the same contract, field and scope against the original budget, signed contract and dated variation orders. The seal identifies the saved edition; it does not authenticate the underlying document. A difference does not establish when or why a value changed, an approved amendment, a final payment or wrongdoing. Verify payment separately against payment records. No scores, review notes or release pointers change.

**Open a private comparison in a browser.** Use the same two exact edition directories as above. The renderer verifies the pair and prints a standalone HTML report to standard output; it does not open the active edition or a review database. Keep the report outside both sealed editions, the checkout, any served folder and any synced or shared folder. It contains the entire comparison, not just the contract you select.

```powershell
$html = & $py -B tools/render_dpwh_edition_amounts.py --left $leftEdition --right $rightEdition
if ($LASTEXITCODE -ne 0 -or -not $html) { throw 'Comparison failed; no report saved.' }
# Use a private local folder, outside either release root.
$folder = Join-Path $env:LOCALAPPDATA 'BantayKontrata\private-reports'
[IO.Directory]::CreateDirectory($folder) | Out-Null
$out = Join-Path $folder ('DPWH-amounts-' + [guid]::NewGuid().ToString('N') + '.html')
$bytes = [Text.Encoding]::UTF8.GetBytes(($html -join [Environment]::NewLine))
$stream = [IO.File]::Open($out, 'CreateNew', 'Write', 'None')
try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
Write-Output "Open locally: $out"
```

Open the saved file directly in your browser. No web server is needed; the ordinary dashboard and demo do not contain the comparison. Read the per-field coverage, then select the exact contract ID **and** amount field. The signed difference is right minus left, not a time sequence. Use the report’s print button for the selected comparison; confirm the contract ID, field and both release/snapshot IDs in the preview before saving a private PDF. Do not distribute the HTML as a single-case brief. Use the signed documents listed above to establish what changed; the saved amounts alone do not establish payment or wrongdoing.

## 3. Keep confidential reviews and backups local

**Single-user review.** Use a directory on your local drive that you control, outside OneDrive/shared folders, the checkout and the release root. Create it before starting. Stop the demo process. For the same fresh sealed dashboard as in §1, reuse its exact `$releaseRoot` and pass an explicit `--review-db` path:

```powershell
$private = Join-Path $env:LOCALAPPDATA 'BantayKontrata'
New-Item -ItemType Directory -Force -Path $private | Out-Null
$db = Join-Path $private 'reviews.sqlite3'
& $py -B tools/launch_local_review.py --port 8000 --review-db $db --release-root $releaseRoot
```

Omit `--release-root` only if you intend to review against the older bundled dashboard. Do not point a school demo at a working database. The launcher never opens a database without `--review-db`. If bypassing it with direct `app.py`, the review database default is `instance/bantay-kontrata.sqlite3`. Keep internal review notes, exports and backups out of Git, release folders, screenshots and shared drives. Local mode is **not** a secure multi-user deployment.

**Open an exact saved case.** The Saved-review **Open** action resolves the literal typed Award, Tender or DPWH identity in the current dashboard. The normal search/status filter reset still applies; the active Tender ranking lens and applicable DPWH evidence filters that admit the selected contract are preserved, while an enabled DPWH actual-completion, target-date or recorded-cost filter that hides that contract is cleared. The exact case is paged into view, not replaced by the first visible result. If the requested identity is absent, stale or ambiguous, or its review form cannot be established as the exact current case, the action does not open or focus a different note. Existing saved notes and unsaved case-keyed drafts are not transferred or modified by navigation. Check the selected case ID before saving, especially when similar or same-number Award, Tender and DPWH references are present.

**Review CSV.** **Saved reviews → Export CSV** keeps the first 17 headers and adds `dpwh_contract_id`, `snapshot_source_url`, `snapshot_source_kind`, `record_date_role`, and `amount_role`. DPWH IDs no longer occupy `official_award_reference`. `official_notice_url` is only for exact stored tender notice links, including a linked tender notice on an award row. Snapshot links are navigation, not frozen documents; `evidence_url` and `evidence_ref` are separate reviewer-entered citations. The date role identifies year-only infrastructure records; neither the case date nor the review update time establishes when evidence was observed. Read `amount_or_budget_php` with `amount_role`: `award_amount` is the recorded award amount, never the linked tender budget or extract-only subtotal; `tender_approved_budget` is the tender’s recorded budget; `dpwh_contract_cost` is the recorded project cost; and `dpwh_approved_budget` is the budget shown when DPWH cost is unavailable. `unavailable` leaves the amount blank, not zero. These recorded amounts do not show what was paid. Keep the export private. It is for reference, not for restoring reviews or establishing a finding.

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

**Rehearse source-evidence recovery separately from reviewer notes.** A healthy restored review store and its matching viewing snapshot do not establish that the source evidence can be reproduced. Use throwaway fictional notes and a synthetic locator in a new private recovery location. Retain three additional items together: the saved metadata-only DPWH locator, its exact sealed **source** edition, and the original CSV/GZip container whose raw digest is cited. These may be separate from the sealed **viewing** edition used for server notes.

1. Copy the exact prior viewing edition into a new private viewing release root and verify it. Activate only that viewing edition in the new root, not the source release merely because the locator names it. Use the validated SQLite backup working copy outside the release roots, one loopback instance, and confirm exact viewing release and snapshot, the expected saved entry and revision history as above. Use the recorded pre-backup states for comparison; a healthy server or newly initialized revision 0 is not proof of restoration. If new scoring code does not match an older sealed viewing edition, do not enable live scoring until compatible. A direct private chronology dashboard is a separate local derivative, not a sealed writable review session; do not pair its `--dashboard`/ `--data-dir` demo launch with `--review-db`.
2. In a separate new private source root, copy the exact source edition under `editions/<sourceReleaseId>` and retain the byte-identical original. No source activation or active pointer is necessary. For an old locator, its source release ID and source snapshot identify the selected source, **not** the restored viewing snapshot.
3. Run the availability check with the selected source release and explicit candidate, then the exact locator verifier:

~~~powershell
& $py -B tools/check_dpwh_original_availability.py --release-root $recoveredSourceRoot --release-id $sourceReleaseId --candidate $recoveredOriginal
& $py -B tools/verify_dpwh_chronology_source_row.py --locator $savedLocator --original $recoveredOriginal --release-root $recoveredSourceRoot
~~~

Record two independent recovery outcomes: **review notes and revision history restored on the matching viewing snapshot** (or not verified); **exact selected source citation reproduced** (or unavailable/mismatch). A healthy restored review can coexist with unavailable source evidence, and exact source replay can succeed without restored notes. Rehearse a missing original, missing selected source edition, and a wrong locator on disposable copies; each must withhold cells, without changing restored reviews. Do not treat a byte match, a restored note, an unavailable source or a mismatch as a finding or clearance. Keep the source files, locators, backup and receipts private, and never overwrite the normal store or source edition during the drill.

## 4. Deploy only for an approved audience

| Audience | Mode | What can be exposed |
| --- | --- | --- |
| Classroom or portfolio | `demo` | Approved, curated dashboard only; no review DB, notes, exports or private input files. A static copy must be prepared with the same care. |
| One reviewer on the workstation | `local` | Bind to `127.0.0.1`; no forwarding or proxy; protect the local database and exports. |
| Authorized review team | `private` | Only after access, privacy, and backup review. Use a managed HTTPS front door with authenticated staff access, restrict networks, and keep the app origin private. Set a strong shared `BANTAY_REVIEW_TOKEN` from a secret manager. |

Never expose this app directly on an untrusted network, forward port 8000, or use a public tunnel for review notes. Configure `BANTAY_TRUSTED_HOSTS` for the actual approved hostnames, not `*`. Use `BANTAY_TRUSTED_PROXY=1` only behind the controlled proxy that strips/replaces forwarded headers and cannot be bypassed. For direct `app.py` operation in a controlled environment, use `BANTAY_REVIEW_MODE=demo` or `private` explicitly as appropriate; the local launcher is not a network deployment entry point. Host checks are not authentication. A shared review token gates the review APIs in private mode; it is not per-user identity, authorization, access logging, or protection for the dashboard itself. The deployment operator must supply those controls. A local test does not establish production readiness.

## 5. Before a demo, review session, or rollback

- [ ] Open `/api/health` on the chosen loopback port. Confirm the intended `review_mode` and `snapshot_id`, and for a sealed edition check `release.release_id` and `release.verification`.
  - **Effective `demo` mode:** HTTP 200 with `status=ok` and `db_ready=false` is expected. Review storage is not checked.
  - **`local` or `private` mode:** Require HTTP 200 and `db_ready=true` before relying on saved reviews. HTTP 503 with `status=degraded` and `db_ready=false` means the probe could not confirm the review tables and active snapshot revision, even if the dashboard loads. Pause saving and check the expected store locally. Do not replace or restore the store on this signal alone; it does not show that notes were lost.
  - The read-only probe does not create or repair the database, test writes, or run a full integrity check. Live scoring is separate; do not use it after a model-input mismatch.
  - If review storage becomes unavailable while saving, leave the tab open with the unsaved draft and use **Retry connection** to check the current saved review before trying to save again; a successful retry reloads saved reviews but does not save the draft.
- [ ] Walk through both evidence cases and inspect the printed brief. In demo, confirm no team notes, a disabled import, and no new review database. In local rehearsal, using only fictional notes in a throwaway database, save one review, restart, confirm it and its revision, export JSON, and test importing into a fresh database on the same edition.
- [ ] Check offline behavior before leaving reliable internet: generated HTML can display bundled references, but original notices and attachments may be unavailable. Record the gap rather than assuming an outcome.
- [ ] For rollback, record the current edition ID and save a separate database backup first. Stop the app. Verify the previous edition and reactivate it with `& $py -B publish_dashboard.py --release-root $releaseRoot --activate-existing PREVIOUS_RELEASE_ID`. Replace the placeholder with the previously recorded verified ID. On any verification failure, stop and investigate rather than editing the pointer by hand. Restart in the same intended mode, recheck health and printed evidence, and open the prior notes without importing a mismatched JSON backup.
- [ ] For code changes, `& $py -B tools/validate_project.py all` runs the suite and a scratch snapshot rebuild without pointing at working review notes. Review the actual test output; a passed checklist here is not a deployment or real-case adjudication.
