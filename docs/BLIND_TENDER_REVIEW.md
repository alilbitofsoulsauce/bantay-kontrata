# Blinded evaluation of two tender-review queues

This optional command-line workflow compares source-supported follow-up at the **same number of reviewer slots**, not “fraud probability.” It never trains a model, adds review outcomes to the dashboard, or writes to the live review store. Review material stays local, outside the repository and release folder.

## Freeze and draw

After a dashboard with a tender-model comparison is generated and verified, point the sampler at that immutable local dashboard HTML, or its extracted canonical JSON. Choose one challenger and pre-register the budget and sample size before reviewing, for example:

~~~shell
python blind_tender_review.py snapshot --dashboard PATH_TO_RELEASE/Bantay_Kontrata_Dashboard.html --as-of YYYY-MM-DD --challenger timing --output PRIVATE_FOLDER/tender-snapshot.json
python blind_tender_review.py draw --snapshot PRIVATE_FOLDER/tender-snapshot.json --budget 26 --sample-size 40 --key PRIVATE_FOLDER/tender-key.json --worksheet BLINDED_FOLDER/tender-review.csv
~~~

Use the actual frozen edition's evidence date, not an arbitrary older date. The adapter checks the dashboard checksum and unique coverage of the holdout, reads the existing incumbent rank, and excludes challenger-abstained tenders from challenger picks, not from the cohort. It rejects budgets the two queues cannot both fill. The checksum verifies consistency, not who produced the dashboard. Archive the verified release and relevant source copies privately: the sampler cannot recreate evidence no longer hosted by a source. Never substitute evidence from a newer edition without recording the incompatibility.

For a trusted independent local ranking exporter, the optional explicit JSON format contains only: integer **schema_version** (1), **stage** (“tender”), **as_of** (YYYY-MM-DD), **dataset_sha256** (64 lowercase hex characters of the frozen data evidence), arrays of unique decimal-string **eligible_ids**, and ordered **incumbent_ids** and **challenger_ids** drawn from those IDs. Each queue must include at least K entries. These inputs are trusted curator assertions, not independent source verification. Don’t build them from the synthetic benchmark.

Set the sample size at least as large as the number of nonempty strata and no greater than the cohort. The strata are both queues, incumbent only, challenger only, and neither. Assignment round-robins across nonempty strata and redistributes slots as smaller groups are exhausted. Each group is sampled without replacement using a fresh private random seed; the key records the population and draw sizes, so the inclusion chance for each record is **n/N**. Keep the generated seed and key privately for reproducibility. Never reroll based on case identities or outcomes.

## Review and compare

1. Keep the snapshot, key, dashboard scores/ranks, and cohort breakdown away from reviewers. Supply only the worksheet and equivalent frozen source material. The worksheet has opaque review IDs and PhilGEPS references so the underlying records can be checked, but it does not reveal queues, scores, or strata. Avoid looking up cases in the ranked dashboard.
2. Use a shared review rubric. Prefer two independent blinded reviews with disagreements adjudicated before preparing a single completed worksheet. Set the outcome to **follow_up_supported** only for a source-cited, specific question worth investigating; cite the document and page, paragraph, or record field in **evidence_reference**. Use **no_follow_up_supported** only when the available record allows a meaningful review and no question meets the rubric. Use **insufficient_evidence** for missing, ambiguous or conflicting evidence. Leave unfinished rows blank. None of these outcomes is a finding of legality or illegality. Preserve reference and ID columns as text.
3. Summarize privately:

   ~~~shell
   python blind_tender_review.py summarize --snapshot PRIVATE_FOLDER/tender-snapshot.json --key PRIVATE_FOLDER/tender-key.json --worksheet BLINDED_FOLDER/tender-review.csv
   ~~~

The summary reports pending and insufficient separately. Sample-weighted endpoints resolve unknown outcomes pessimistically/optimistically within each stratum and estimate the corresponding yields at K; **they are not confidence intervals**. Whole-cohort logical bounds additionally take every unsampled case as unknown. Overlap cancels in the paired challenger-minus-incumbent difference. A completed sample is not a deployment verdict: require enough independent reviews, pre-specified precision and a reproducible later-period result before promoting a challenger. No human reviews or verified case outcomes are supplied by this tool.

This protocol addresses the [selective-label problem](https://www.kdd.org/kdd2017/papers/view/the-selective-labels-problem-evaluating-algorithmic-predictions-in-the-pres) and separates [label acquisition for evaluation from label acquisition for training](https://proceedings.mlr.press/v139/kossen21a.html).
