# Day 019: Can a Model See NYC's Next COVID Hospital Wave Coming?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-019/chart.html)**

![Day 19 chart](chart.png)

## The question
COVID hospital admissions in New York City still come in waves. Standing at the end of a week, can a model forecast next week's admissions, or the week four weeks out, better than just assuming nothing changes?

## Data
[NYC Department of Health and Mental Hygiene, coronavirus-data](https://github.com/nychealth/coronavirus-data), file `trends/data-by-day.csv`: COVID-19 hospitalizations in NYC by date of admission, citywide and by borough, from February 29, 2020. The most recent days are flagged `INCOMPLETE` because reports are still arriving, so they are dropped. `chart.py` rolls the daily counts into Sunday–Saturday weeks and keeps only full weeks: 292 weeks from March 7, 2020 to October 4, 2025 and 227,697 admissions in total. The cleaned weekly series (citywide and per borough) is saved as `weekly.csv`; every test-period forecast is in `test_forecasts.csv`, the scores in `test_scores.csv`, and the chosen settings and interval widths in `model.json`.

## How it works
This is a **time series & forecasting** day, with machine learning from scikit-learn and the charts in **Plotly**.

- **Target:** weekly citywide admissions 1, 2, 3 and 4 weeks after the forecast origin. I used a *direct* strategy, which means one model per horizon, each predicting the log change from the origin week.
- **Features (all known at the origin):** the last six weeks of log admissions, the 1-week and 4-week log growth, a 4-week moving average and sine/cosine terms for the week of the year.
- **Time-based split, no leakage:** training covers forecasts whose target week falls in 2020–2022 (142 origins per horizon). Validation is 2023 (52 origins), used to choose the ridge penalty (α = 300 from 1 to 3,000), the gradient-boosting depth and learning rate, the best model, and the width of the 80% prediction interval. Then the models are refit on train + validation and scored on **forecast origins from January 6, 2024 to September 27, 2025** (88–91 forecasts per horizon), which they never saw.
- **Models:** ridge regression (standardized features) and `HistGradientBoostingRegressor`.
- **Baselines:** *naive* (every future week equals this week) and *seasonal naive* (the same week one year earlier).
- **Metrics:** MAE, RMSE, MASE (scaled by the in-sample error of a 1-week naive forecast), MAPE, and a direction score: of the weeks where admissions really moved 20% or more over the horizon, how often did the forecast go the right way? The flat naive forecast always scores 0% on that one.
- **The page (Plotly):**
  - **Forecast replay:** an animated chart with one frame per forecast origin (`go.Frame`, a ▶ Play button and a slider). Each frame shows the history known at that point, the ridge forecast with its 80% band, the flat naive line, and what actually happened.
  - **Scorecard:** grouped bars by horizon, with `updatemenus` buttons to switch between the five metrics.
  - **Every forecast vs reality:** a `make_subplots` chart of actual vs forecasts, with residuals underneath, a horizon dropdown and a range slider.
- **Dash app:** `app.py` builds the same dashboard in Dash, with an origin slider, a model dropdown, a metric radio and a horizon dropdown wired to `@callback` functions. Run `python days/day-019/app.py` and open http://127.0.0.1:8050.

| Test, 2024–Oct 2025 | 1 wk | 2 wk | 3 wk | 4 wk |
|---|---|---|---|---|
| **MAE**: naive | **29.6** | **51.5** | **70.8** | **90.4** |
| MAE: seasonal naive | 204.3 | 205.3 | 205.5 | 206.4 |
| MAE: ridge regression | **29.6** | 54.3 | 79.1 | 105.8 |
| MAE: gradient boosting | 31.1 | 56.1 | 94.0 | 146.2 |
| **RMSE**: naive | 46.2 | 79.3 | 108.0 | 134.2 |
| RMSE: ridge regression | **43.8** | **75.8** | **104.1** | **131.8** |
| **Big moves called right**: ridge | 62% | 67% | 61% | 58% |
| Big moves called right: gradient boosting | 67% | 74% | 72% | 75% |

## Takeaways
- **The models did not beat the naive baseline on MAE.** Ridge regression won on the 2023 validation year (MAE 101.8 vs 127.4 for naive, pooled over the four horizons), so it was the model I picked. On 2024–25 it only tied naive one week ahead (MAE 29.62 vs 29.64 admissions a week) and lost at two to four weeks: 105.8 vs 90.4 at four weeks. Gradient boosting did worse still (146.2 at four weeks).
- **Ridge did have the smaller big misses.** Its RMSE was lower than naive at every horizon (43.8 vs 46.2 at one week, 131.8 vs 134.2 at four), so it made fewer very large errors even though its typical error was bigger. Which model counts as "better" depends on the metric you care about.
- **The models do pick up the direction of a wave.** In the test period there were 46 two-week windows where admissions rose or fell 20% or more. Gradient boosting called the direction right in 74% of them, ridge in 67% and seasonal naive in 54%. The flat naive forecast can't call a direction at all. Where the models go wrong is the size of the move. They forecast too high on average: ridge's four-week forecasts were 96.5 admissions a week above what happened, against 34.2 for naive. They learned from the huge 2020–22 waves, and the waves since then have been much smaller.
- **"Same week last year" was by far the worst.** Seasonal naive had an MAE of about 205 at every horizon, because each year was quieter than the year before: 20,620 admissions in 2023, 15,942 in 2024, and 6,813 in 2025 up to October 4. The winter peak it copied from 2023–24 (1,069 in the week ending January 6, 2024) never came back in the winter of 2024–25.
- **The 80% intervals were a bit too wide.** They were built from 2023 errors, and they covered 82–89% of test weeks depending on the horizon. Because 2023 had larger swings than 2024–25, the bands are slightly conservative.
- **In context:** the summer 2024 wave peaked at 530 admissions in the week ending July 20, 2024. The all-time weekly peak in the data is 11,807 in the week ending April 4, 2020.

## Skills practiced
Time-series forecasting with a direct multi-horizon strategy · lag and growth features · time-based train / validation / test split · naive and seasonal-naive baselines · ridge regression and gradient boosting (scikit-learn) · MAE, RMSE, MASE, MAPE and a direction-hit metric · prediction intervals from validation residuals, with coverage checks · Plotly animation frames with a Play button and slider · `updatemenus` buttons and dropdowns · `make_subplots` with a range slider · a Dash app with callbacks
