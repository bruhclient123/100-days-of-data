# Day 020: Halfway Through a Premier League Season, Trust the Table or the Shots?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-020/chart.html)**

![Day 20 chart](chart.png)

## The question
At the halfway point of a Premier League season, everyone looks at the table. But is a team's points total the best guide to how its last 19 games will go, or do its shot numbers tell you more? And can a machine-learning model beat both?

## Data
[datasets/football-datasets](https://github.com/datasets/football-datasets), `datasets/premier-league/season-YYZZ.csv`: every Premier League match from 2000-01 to 2024-25 (25 seasons × 380 = 9,500 matches) with the result, shots and shots on target for both teams. `chart.py` splits each team's season into its first 19 and last 19 matches by date, giving 500 team-seasons. The cleaned table is `team_seasons.csv`, every test prediction is in `test_predictions.csv`, the scores are in `metrics.csv` and the tuning results, coefficients and bootstrap tests are in `model.json`.

## How it works
This is a **machine learning** day (regression with scikit-learn), with an Altair chart.

- **Target:** points in a team's last 19 matches.
- **Features (all from the first 19 matches):** points, goal difference per game, share of shots, share of shots on target (a team's shots on target ÷ shots on target in its games), shots on target for and against per game, and goals per shot on target for and against (finishing and goalkeeping, which is mostly luck over 19 games).
- **Time-based split, no leakage:** train on 2000-01 to 2016-17 (340 team-seasons), tune on 2017-18 to 2019-20 (60), test once on 2020-21 to 2024-25 (100), after refitting on train + validation.
- **Baselines:** the *league average* (26.2 points for every team) and *the table* (the team keeps its first-half points pace, so it takes the same number of points again).
- **Models:** linear regression on first-half points only, linear regression on shots-on-target share only, ridge regression on all 8 features (α = 30, picked on validation) and `HistGradientBoostingRegressor` (depth, learning rate and trees picked on validation).
- **Metrics:** MAE, RMSE and R² on the test seasons, with 95% bootstrap confidence intervals (5,000 resamples of the 100 test team-seasons) and a paired bootstrap for the gaps between models.
- **The chart:** a *Model* dropdown switches the predicted-vs-actual scatter (with its MAE readout) and highlights that model's bar. A *Highlight team* dropdown (Arsenal by default) lights up that club in the scatter and in the "luck" chart below, which plots all 500 team-seasons: how far first-half points ran ahead of or behind the shots-on-target share (x) against how much the team's points changed in the second half (y), with a `transform_regression` fit line.

| Test, 2020-21 to 2024-25 | MAE (95% CI) | RMSE | R² | Validation MAE |
|---|---|---|---|---|
| League average | 7.95 (6.83–9.14) | 9.87 | 0.00 | 7.46 |
| The table (same pace) | 5.79 (4.92–6.70) | 7.38 | 0.44 | 6.30 |
| Regression: points only | 5.54 (4.76–6.37) | 6.88 | 0.51 | 5.45 |
| **Regression: shots-on-target share only** | **4.87** (4.08–5.70) | 6.38 | 0.58 | 4.87 |
| Ridge: all 8 features | 4.94 (4.21–5.73) | **6.27** | **0.60** | 4.65 |
| Gradient boosting: all 8 features | 5.41 (4.61–6.27) | 6.90 | 0.51 | **4.63** |

## Takeaways
- **The shots beat the table.** A one-variable regression on shots-on-target share missed teams' second-half points by 4.87 on average, against 5.79 for "keep the same pace" and 5.54 for a regression on first-half points. Its gain over the table (0.92 points per team) held up in 97% of bootstrap resamples, though the 95% interval (−0.01 to 1.86) just touches zero, so with 100 test team-seasons the evidence is strong but not airtight.
- **The fancier models did not beat the simple one.** Ridge on all 8 features had about the same error (MAE 4.94, best RMSE 6.27). Gradient boosting had the best validation score (4.63), so it is the model I would have picked before seeing the test seasons, but on 2020-21 to 2024-25 it was worse than ridge and the shots-only regression (5.41). Every model beat both baselines on MAE.
- **On the training seasons, shots-on-target share explained more of the second half than points did** (R² 0.52 vs 0.45). Finishing and saves explained almost nothing on their own (R² 0.05 for goals per shot on target, 0.01 against), which is why points built on them don't last.
- **Luck runs out.** Across all 500 team-seasons, the more first-half points a team took beyond what its shots-on-target share suggests, the more it dropped after the break (r = −0.55; about 0.7 points lost per point of over-performance). Of the 98 team-seasons more than 5 points above their shots, 84% took fewer points in the second half, by 6.2 on average.
- **Arsenal 2022-23 is the clearest example.** Arsenal took 50 points from their first 19 games, 12.6 more than their shots-on-target share (65%) suggests, the biggest gap of any team that season and tied with 2007-08 as Arsenal's biggest since 2000-01. They took 34 points from the last 19. The table predicted 50, the points-only regression 42.7, and the shots-only regression 36.7.
- **And the other way round:** in 2023-24 Arsenal had a 69% shots-on-target share but only 40 first-half points. The shots-only model predicted 39.3; they took 49 points in the second half, their most in any second half since 51 in 2001-02.

## Skills practiced
Feature engineering from match data · time-based train / validation / test split · league-average and persistence baselines · linear regression, ridge regression and gradient boosting (scikit-learn) · hyperparameter tuning on a validation set · MAE, RMSE, R² · bootstrap confidence intervals and paired bootstrap · regression to the mean · Altair dropdown parameters driving filters and highlights · `transform_regression` · layered annotations
