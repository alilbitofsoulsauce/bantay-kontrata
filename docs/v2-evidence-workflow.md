# Reviewing evidence in Bantay Kontrata Tagum

Bantay Kontrata is a procurement review aid, not a verdict. A model can help decide what to read first. A citable claim must come from a document, and a reviewer still determines what the evidence supports.

## Start with two cases

1. In the Case Workspace’s Evidence queue, open **Pagsabangan evacuation site materials**. Read the three timeline entries in Philippine time. The invitation lists **25 November 2024, 5:00 p.m.** for bid submission and **26 November, 9:00 a.m.** for bid opening. The portal's closing field shows the latter date and time. Open the [PhilGEPS notice](https://notices.philgeps.gov.ph/GEPSNONPILOT/Tender/PrintableBidNoticeAbstractUI.aspx?refid=11424537) and compare its *Closing Date / Time* field with *Description › BAC Activities Schedule*.
2. In that notice, *Line Items* lists two lot budgets: **₱323,791** and **₱702,876**. They add up to the stated tender budget of **₱1,026,667**. The notice alone does not say which award belongs to which lot. Do not divide an award by the whole tender budget to infer a lot price margin.
3. Print the Evidence Brief. Check that the submission and opening times are separately labeled, both lot budgets and source references appear, and the question of which deadline applied in practice remains open.
4. Open and print **Training example: award budget cannot be verified**. This is fictional, with no named supplier or actual award. There is no verified budget denominator. Printing the brief must leave it **not assessable**, not convert it to a numerical finding.

The official case is manually transcribed. The portal's displayed update time and the date we checked the source are separate. A changing official page may contain a newer version; note the difference rather than silently replacing older observations. Locally stored packets can be read offline, but opening the original source needs an internet connection.

## Read the three layers separately

- **Source facts and evidence outcome** say what this packet can and cannot establish. “Documented discrepancy” means two fields on a notice differ; it does not mean the procuring entity missed a legal deadline.
- **Reviewer disposition** is a personal worksheet choice: **Explained by records**, **Needs documents**, or **Refer for human review**. Give a reason or a question. To select **Explained by records**, check at least one source observation; the fictional example has none. A worksheet choice cannot change what the source establishes. Worksheet notes do not appear in the Evidence Brief and are not sent to the server.
- **Model output** is separate from both layers. A high anomaly score means “worth reviewing,” not “probably fraud.” A low score does not clear a case. If no score was computed, it stays absent.

In the regular served workspace, the worksheet can be saved only in the same browser for the same case and snapshot. It stays in tab memory in the read-only demo, in a directly opened HTML file, or if browser storage is unavailable. Closing or reloading the tab then discards the worksheet.

## For maintainers

`data/official/evidence_cases.json` is the manually reviewed, source-only input. `evidence_cases.load_evidence_cases` validates packet shape before publication; it does not authenticate the official document. The current packet format expects one source edition per official case and supports three distinct deadline roles with explicit timezone offsets. The fictional example has no official ID, source URL, observed deadlines or budgets. To update a real packet, reopen the exact notice, record the version and check date, then run:

```sh
python -m unittest discover -s tests -p test_v2_evidence.py -v
```

Rebuild the snapshot, open its generated HTML, and repeat both cases (including print) in served and offline modes. For a public demo use the curated packets and fictional review notes only, not a working reviews database.
