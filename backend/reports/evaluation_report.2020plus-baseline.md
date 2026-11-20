# Crime Count Prediction — Evaluation Report

Generated: 2026-09-22 04:05 UTC

Model: LightGBM (`gbm_v1`), one model per granularity, Poisson objective.
Baseline: naive lag-7 forecast ("this weekday looks like it did last week").
This is the reference point for comparing future models (e.g. TimesFM) against.

## Summary

| Granularity | MAE | Naive MAE | MAE improvement | RMSE | Naive RMSE | Train rows | Holdout rows |
|---|---|---|---|---|---|---|---|
| district | 2.37 | 3.14 | +24.6% | 3.28 | 4.46 | 172,793 | 4,363 |
| ward | 3.04 | 4.12 | +26.1% | 4.05 | 5.55 | 117,638 | 2,995 |
| police_district | 4.85 | 6.37 | +23.9% | 6.26 | 8.34 | 51,876 | 1,321 |

## Per-granularity detail

### district

- Training window: 2020-01-29 to 2026-07-13 (172,793 rows)
- Holdout window: 2026-07-14 to 2026-09-11 (4,363 rows)
- MAE: **2.37** vs. naive lag-7 baseline 3.14 (+24.6% better)
- RMSE: **3.28** vs. naive lag-7 baseline 4.46 (+26.5% better)
- MLflow run: `47adcf298a7e4bdab2654c416ecc4d61`, registered as `crime_count_district` version 2, alias `champion`

### ward

- Training window: 2020-01-29 to 2026-07-13 (117,638 rows)
- Holdout window: 2026-07-14 to 2026-09-11 (2,995 rows)
- MAE: **3.04** vs. naive lag-7 baseline 4.12 (+26.1% better)
- RMSE: **4.05** vs. naive lag-7 baseline 5.55 (+27.0% better)
- MLflow run: `3d26b9515992439bb62922627a203827`, registered as `crime_count_ward` version 1, alias `champion`

### police_district

- Training window: 2020-01-29 to 2026-07-13 (51,876 rows)
- Holdout window: 2026-07-14 to 2026-09-11 (1,321 rows)
- MAE: **4.85** vs. naive lag-7 baseline 6.37 (+23.9% better)
- RMSE: **6.26** vs. naive lag-7 baseline 8.34 (+24.9% better)
- MLflow run: `c7a5d0e5765f486f80f757b1877ec997`, registered as `crime_count_police_district` version 1, alias `champion`

## Notes

- Holdout is the last 60 days by date, not a random split — see `ml/train.py::time_based_split` for why a random split would leak and overstate accuracy for this kind of lag/rolling-feature model.
- Predictions are clipped at 0 (counts can't be negative); the Poisson objective already biases toward this but doesn't guarantee it at the individual-prediction level.
- `naive_lag7` — "this weekday looks like it did last week" — is deliberately simple. Beating it is the bar for the model being worth its complexity; it's also a fair, cheap baseline for TimesFM or any future model to be compared against on the same holdout.
