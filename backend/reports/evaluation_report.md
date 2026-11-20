# Crime Count Prediction — Evaluation Report

Generated: 2026-10-09 18:26 UTC

Model: LightGBM (`gbm_v1`), one model per granularity, Poisson objective.
Baseline: naive lag-7 forecast ("this weekday looks like it did last week").
This is the reference point for comparing future models (e.g. TimesFM) against.

## Summary

| Granularity | MAE | Naive MAE | MAE improvement | RMSE | Naive RMSE | Train rows | Holdout rows |
|---|---|---|---|---|---|---|---|
| district | 2.31 | 3.10 | +25.6% | 3.24 | 4.43 | 726,002 | 4,680 |
| ward | 2.96 | 4.06 | +27.1% | 3.99 | 5.55 | 475,014 | 3,060 |
| police_district | 4.24 | 5.59 | +24.1% | 5.78 | 7.77 | 231,531 | 1,500 |

## Per-granularity detail

### district

- Training window: 2001-01-29 to 2026-07-30 (726,002 rows)
- Holdout window: 2026-07-31 to 2026-09-28 (4,680 rows)
- MAE: **2.31** vs. naive lag-7 baseline 3.10 (+25.6% better)
- RMSE: **3.24** vs. naive lag-7 baseline 4.43 (+26.8% better)
- MLflow run: `c4b8da6ef742469d9be927f695807747`, registered as `crime_count_district` version 3, alias `champion`

### ward

- Training window: 2001-01-29 to 2026-07-30 (475,014 rows)
- Holdout window: 2026-07-31 to 2026-09-28 (3,060 rows)
- MAE: **2.96** vs. naive lag-7 baseline 4.06 (+27.1% better)
- RMSE: **3.99** vs. naive lag-7 baseline 5.55 (+28.1% better)
- MLflow run: `042f51ef810c44d2a19109d0aeb1f84f`, registered as `crime_count_ward` version 2, alias `champion`

### police_district

- Training window: 2001-01-29 to 2026-07-30 (231,531 rows)
- Holdout window: 2026-07-31 to 2026-09-28 (1,500 rows)
- MAE: **4.24** vs. naive lag-7 baseline 5.59 (+24.1% better)
- RMSE: **5.78** vs. naive lag-7 baseline 7.77 (+25.6% better)
- MLflow run: `74305820c1ea4d21abee93fc37409eaa`, registered as `crime_count_police_district` version 2, alias `champion`

## Notes

- Holdout is the last 60 days by date, not a random split — see `ml/train.py::time_based_split` for why a random split would leak and overstate accuracy for this kind of lag/rolling-feature model.
- Predictions are clipped at 0 (counts can't be negative); the Poisson objective already biases toward this but doesn't guarantee it at the individual-prediction level.
- `naive_lag7` — "this weekday looks like it did last week" — is deliberately simple. Beating it is the bar for the model being worth its complexity; it's also a fair, cheap baseline for TimesFM or any future model to be compared against on the same holdout.
