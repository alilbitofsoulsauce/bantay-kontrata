# Bantay Kontrata Tagum: defense and five-minute demo

**Opening line:** “Bantay Kontrata helps a reviewer decide what to read first, trace a claim to the original procurement notice, and state when the evidence runs out.”

This is a locally tested school-project prototype. Public procurement documents underpin the demonstrated facts; they do not establish school, city, BAC or COA participation, approval or use.

## Before the defense

- Pick one frozen verified edition. Record its release/snapshot ID and observation cutoff in the deck and export folder. Use a clean browser profile and the loopback **demo** mode, not a workstation's real review database. See the [operator runbook](OPERATOR_RUNBOOK.md).
- Open the dashboard, the [official notice for 11424537](https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=11424537), and the fallback `review/Bantay_Kontrata_Dashboard.html` before presenting. Rehearse saving both cases as PDFs to a scratch folder. If the network fails, show the embedded excerpts with their edition/check date and say the original link cannot be opened live; if the server fails, use the standalone HTML for the two evidence cases. Do not simulate a live model result.
- Keep printed briefs free of private notes. Use only the suggested fictional worksheet text below. Check labels against the exact edition you will show. Keep slides, PDFs and a local backup of the permitted build available without sign-in.

## Timed live demonstration

| Time | Do this | Say this / expected result |
|---|---|---|
| 0:00–0:30 | Open **Case Workspace → Prepared cases**. | “There are three separate things: the source facts, a reviewer's decision, and a model's ranking. None substitutes for another.” |
| 0:30–1:50 | Open **Pagsabangan evacuation site materials**. Point to **Key dates** and **Open official notice**; compare the posted closing field and the invitation schedule. | “The invitation gives **25 Nov 2024, 5:00 p.m.** for submissions and **26 Nov, 9:00 a.m.** for bid opening. The portal closing field also shows **26 Nov, 9:00 a.m.** All times are Philippine time. The labels differ; the source does not establish which deadline was applied in practice.” The card says **Source discrepancy documented**, not “violation.” |
| 1:50–2:30 | Show **Posted lot budgets**. For limitations, expand **Source notes and limits**. Then click **Print brief**. | “The two lot budgets are **₱323,791** and **₱702,876**; together they match the posted total of **₱1,026,667**. The notice alone does not pair an award to a lot.” In print, confirm distinct dates, both lot budgets, reference 11424537, a source URL, the next check, and **Scoring mode: evidence only. No model score was computed for this brief.** |
| 2:30–3:30 | Open **Training example: award budget cannot be verified**. Expand **Add a review note**, choose **Needs documents**, enter “Find the notice and award document for the same lot,” save to the demo worksheet, then use **Print brief**. | “This example is fictional, with no actual supplier or award. Equal copied amounts do not supply a verified denominator.” Expect **Unresolved · insufficient evidence**, no numerical margin or score, and no personal worksheet note in print. The demo worksheet disappears on reload and is not a shared case record. |
| 3:30–4:25 | If showing the model-enabled sealed edition, open **Tender queue → Rank by**. Point to **Isolation Forest (current)** and switch to **PeerTail: budget + posting interval** and **Observed portal interval only**. If the lenses are unavailable, show the labeled replay result in a prepared slide instead. | “A ranking changes what we open first, not what the source says. The default is unchanged. The alternative lenses compare at 26 slots on this edition; an observed portal interval is not necessarily a verified submission period.” |
| 4:25–5:00 | Return to the evidence card or open the decision slide. | “The strongest result is traceability and explicit abstention. The next study is a blinded timing/yield comparison on fresh notices, not another claim of fraud accuracy.” |

If the panel asks what document to request next: the signed invitation and any superseding bulletins for the operative deadline; a lot-level Notice of Award or Abstract of Bids for award linkage. Do not contact anyone during the demo.

## Defense questions

**What is your contribution if the source is already public?** The interface keeps source facts, a review decision, and model scores separate. It links the claim to the exact notice and section, distinguishes timestamps that look interchangeable, and prints a claim with its source and limitations. Missing evidence is an explicit outcome, not an invitation to guess.

**Why keep Isolation Forest when simpler methods did better?** In a fixed-budget stress test on 516 historical tenders with 26 review slots, at the 2% synthetic injection rate, mean family-balanced recall of planted changes was 58.4% timing-only, 55.0% PeerTail, and 4.7% Isolation Forest. These are results under specified edits, not performance on adjudicated live cases. The timing queue had 42 records tied for its final nine slots in the unaltered edition. Workload and tie choice matter. The incumbent stays in place until reviewers compare document-supported follow-up on a fresh cohort. See the [methodology and evaluation guide](METHODOLOGY_AND_EVALUATION.md) and [cutoff audit](../TENDER_QUEUE_AUDIT.md).

**How do you avoid look-ahead bias or conflating the two PhilGEPS streams?** Separate source system and record identity. Freeze cutoff, fields and parameters before reviewing outcomes; preserve source and amendment versions, and exclude later award/status information from earlier scoring decisions. A modern bulletin result is a retrieved view, not proof of what the model could see on the publication date. The [data card](DATASET_CARD.md) and [fresh pilot](../FRESH_TENDER_PILOT.md) specify which records can support which claims.

**Does explainability prove why a tender is unusual or illegal?** It explains the model's behavior, for example which inputs pushed a record up the queue. A cited document can support a concrete observation, but we do not turn either into a legal or causal finding. A low score does not clear a record.

**Have people in the field validated it? What is real-world readiness here?** The source facts, local case workflow, build checks and technical safeguards can be tested now. Independent reviewer agreement, task-time improvement, false positives/missed leads, institutional rollout and adoption remain unverified. The [fresh pilot](../FRESH_TENDER_PILOT.md) defines supported leads per fixed capacity, unresolved cases, reviewer time and promotion criteria before switching a default.

**What happens if a file changes?** A sealed edition pins artifact bytes to a manifest. The verifier can detect differences relative to the expected edition; it does not authenticate a document's issuer or guarantee that its contents are true. Say which edition you actually used. See the [verifier guide](../../tools/evidence-cli/README.md).

## Acceptance and evidence matrix

Record the rehearsal date, edition ID, operator and pass/fail beside each local product check in a copy. An inspection or test result is not evidence of an external deployment.

| Requirement | Acceptance check | Evidence status |
|---|---|---|
| A reviewer can trace a real case to primary evidence. | Open 11424537 from the dashboard. Confirm three separately labeled events and both posted lot amounts. | Implemented; [official source](https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=11424537) and [workflow evidence](../v2-evidence-workflow.md) agree. |
| Insufficient evidence is visible, even in a handoff. | Open the fictional case; verify no real supplier/award, no fabricated score/ratio, and an actionable next check on screen and in print. | Implemented; both evidence paths and print can be rehearsed locally. Attach only sanitized demo briefs. |
| A reviewer's note does not become a published fact. | Record **Needs documents** in the local demo, verify the brief omits the note, and reload to verify tab-only worksheet behavior. | Implemented for the Case Workspace worksheet. Private server review history is a distinct feature and must not be included in a demo archive. |
| Rankings are transparent and reproducible. | On the sealed model-enabled demo, check default/lens names, fixed ranks under filtering, and distinguish an abstention or tie from a finding. | Implemented; [replay and limitations](../OVERNIGHT_TENDER_CHALLENGERS.md) document the experimental comparison. Reviewer benefit remains untested. |
| Another operator can reproduce and check an edition. | Follow the runbook with a clean local environment, run the documented checks, and record the actual build/test and release identifiers. Test any modified copy only in scratch. | Reproducible local procedure; re-run on the presentation machine rather than claiming an unrecorded test count. |
| Mixed-source procurement refresh preserves source identity. | Check system and edition provenance in scratch; do not assume all posted tenders are present or that two references are the same case. | Intake and bounded public workflow evidence are separate from a production refresh. See the [data card](DATASET_CARD.md) for verified coverage and limits. |
| A better queue saves professional reviewer time and finds more supported leads. | Independent, blinded review of a later frozen cohort, with comparison of leads, time and unresolved outcomes at equal capacity. | **Pending real reviewer evidence.** Do not claim measured impact or name an institutional partner. |

## Wording to keep out of slides

- “The tool detected/confirmed corruption, fraud or a violation” or “cleared that supplier.” Say “prioritized a record” or “documented a field discrepancy.”
- “The exact legal deadline was the portal close,” “the two lots map to particular awards,” or “the lot was overpriced.” Say which timestamp and budget the source actually documents.
- “58.4% accuracy on real fraud,” “our model outperforms auditors,” “all current Tagum tenders are included,” or “the city uses it.” Give the synthetic replay’s denominator and scope, and name pending evidence.
- “The verified edition proves the official source is authentic,” “every dataset row is scored independently,” or “the fictional case happened.” State what was verified, what abstained, and what was invented for training.

## Handoff checklist

- [ ] Open [Start here](START_HERE.md) and confirm the operator can launch and verify the pinned edition without changing live data.
- [ ] Include a README/quick start, [dataset card](DATASET_CARD.md), [methodology](METHODOLOGY_AND_EVALUATION.md), [operator runbook](OPERATOR_RUNBOOK.md), this guide, and the validation report for the exact build. Record the evaluation period, split, release ID and any accepted limitations in the presentation.
- [ ] Include two sanitized demo PDF briefs and a clear fictional label; leave out tokens, environment files, reviewer notes, live SQLite, license-restricted materials, contact lists and unrelated scratch output.
- [ ] Record team contributions and match any instructor-required submission template when actually supplied. Separate tested behavior from research claims and deployment plans.
- [ ] Before sharing, open the package from a fresh folder, smoke-test standalone HTML/print, and check the official link from an online device. Record any failed or skipped checks honestly.
