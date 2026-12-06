# Contextual two-dimensional tender challenger

This experimental scorer prioritizes unusual combinations of approved budget and the reported portal interval. It cannot determine misconduct, validate a bid deadline, or determine legal compliance. It is not the app default.

`contextual_tender_ranker.fit_contextual_tender(training_frame, calibration_frame)` takes the chronological partitions of the existing point-in-time tender features. Each frame requires `budget_log_ratio`, `window_log_ratio`, `mode_group`, and `classification`. The model uses no supplier identity, outcome labels, or evaluation rows. Provided publication dates are checked for nonoverlapping training/calibration days. The common comparison should still use a later untouched held-out time range.

Define b as budget log ratio and t as negative window log ratio. A training row contributes to an upper tail when its value exceeds the query (half weight at equality). The joint upper tail uses the product of both indicators for the **same** row; it does not assume the two features are independent. A rare combination with familiar individual values can therefore rank high.

Compute each mass within the citywide training set, with 0.5 pseudocount in n+1. Mix that reference with the selected procurement mode (fixed backoff weight 40), then observed mode and classification (weight 24). The references overlap, so this is deterministic empirical smoothing, not a Bayesian posterior. A previously unseen combination of two known labels uses the mode mixture without the innermost group. Missing or unseen labels and nonfinite inputs abstain; the score method emits NaN, and the explanation emits null with a reason rather than treating abstention as low rarity. The fit refuses fewer than 30 complete training rows. The 95th calibration percentile is diagnostic only, not used in fitting or fixed-budget ranking; it is omitted if fewer than 30 calibration rows score.

Rank by negative log10 of the smoothed joint mass. At fixed context, increasing budget or shortening window cannot lower the score. The explanation assigns the average of the two exact chain decompositions (budget then conditional window, and vice versa); these terms sum to the score and are not causal effects. Values outside the citywide training support are explicitly marked; empirical masses saturate without extrapolation.

Validate the local module with:

```powershell
python -m unittest discover -s tests -p test_contextual_tender_ranker.py -v
```
