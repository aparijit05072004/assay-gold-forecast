# Modelling

[Back to the project](../README.md)

## Target and inputs

The target is the log return of gold from today's close to the close 1, 7 or 30 calendar days later. For each
horizon, three LightGBM models estimate the 10th, 50th and 90th percentiles.

The 44 inputs cover returns, trend, momentum, volatility, silver, the dollar, equities, oil, yields, inflation and
the calendar, including Indian festive and wedding seasons. Two rules prevent the model from seeing the future:

- Macro figures enter on the date they were **published**, not the month they describe.
- Daily bars keep their exchange's calendar date and are used only once the session has closed.

Year-over-year inflation is matched by calendar month, so a month that was never published leaves a gap instead
of shifting the comparison.

## Validation

The backtest walks forward: train on the past, forecast the next block, move on. A gap the length of the horizon
separates training from testing. The first 500 out-of-sample days only calibrate; the 260 days after them
produce the reported metrics.

## Blend and band

- **Baseline.** Half the average recent return, with a band from the spread of past returns. No ML.
- **Blend.** The model and the baseline are weighted by the inverse of their past error. If the model hasn't
  beaten the baseline, its weight is zero.
- **Band.** Conformalized quantile regression widens or narrows the band to aim at 80% coverage. Overlapping
  outcomes are counted as fewer independent ones, which makes long-horizon bands more cautious.

In the backtest, each day's weight and band use only outcomes already known on that day.

Driver bars are SHAP values, scaled by the model's share of the blend.

## Results

These come from simulated markets. The generator contains a planted signal, so the results test the method,
**not** its skill on real gold. That has not been measured.

The method was chosen on three simulated markets and then run on six others. Averages over those six:

| Horizon | Error vs no change | Error vs baseline | Direction | Band hit rate (target 80%) | Range of band hit rate | Markets where the model had weight at the end |
|---|---:|---:|---:|---:|---:|---:|
| 1 day | −0.4% | −0.3% | 53% | 79% | 75–82% | 4 of 6 |
| 7 days | −0.3% | 0.0% | 53% | 76% | 66–80% | 0 of 6 |
| 30 days | −1.0% | −0.4% | 50% | 82% | 76–97% | 1 of 6 |

How to read this:

- The error differences are small enough to be noise with only six markets.
- The 80% band is right on average, but any single year can land well away from it, above all at 30 days, where
  260 days contain only about 12 independent outcomes.
- The live demo is a seventh market. Its own numbers are on its Forecast page.

## Drift and retraining

Each horizon's 30-day error is compared with its own backtest error. Models are retrained when it is more than
1.5 times as high (`DRIFT_RATIO`) with at least 10 scored forecasts, but not within 7 days of the last training.
They are also retrained after 30 days.

## Ideas worth trying

- Measure all of this on real gold over several years.
- Model USD/INR alongside gold, so rupee bands include currency risk.
- Use an exchange holiday calendar. Target dates skip weekends but not holidays.
