# Day 025: Failed the Health Inspection, Then Earned an A, Does the Fix Last?

**[Open the interactive dashboard ↗](https://bruhclient123.github.io/100-days-of-data/days/day-025/chart.html)**

![Day 25 dashboard](chart.png)

## The question
A restaurant in New York City that scores 14 or more points at its first health inspection gets a second visit, and that second score can still earn it an A. A manager at the inspection agency wants to know whether those fixes hold until the next inspection cycle, which problems come back, and which restaurants to visit first.

## Data
[NYC restaurant inspection results](https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j) from the city's health department (DOHMH). These are real records, read from the [TidyTuesday copy of 11 December 2018](https://github.com/rfordatascience/tidytuesday/tree/main/data/2018/2018-12-11). That copy is a **random sample of 300,000 violation rows**, not the full file, so some visits are missing and counts are lower than the city's totals.

**Data-quality check** (300,000 rows, 26,541 restaurants)

| Issue | Rows | What I did |
|---|---|---|
| One row per violation, not per visit | all | Grouped into 70,262 first visits and 34,071 re-inspections |
| Exact duplicate rows | 75 | Dropped the extra copies |
| Date of 1/1/1900 (never inspected) | 796 | Removed |
| No score (mostly other programs, such as smoking or calorie rules) | 14,987 | Not used; only regular "cycle" inspections are scored here |
| Score of −1 | 65 | Treated as missing |
| Missing borough | 25 | Kept in city totals, left out of borough filters |
| Garbled names ("CafÃ©") | n/a | Re-decoded to UTF-8 |
| Rows lost to the sampling | unknown | Visits with few violations are more likely to vanish, which overstates failure. See the check below |

## How it works
- **SQL first:** DuckDB turns violations into visits, and visits into cycles: first visit → re-inspection → the next cycle's first visit.
- **Fair follow-up:** only cycles that started between July 2015 and May 2017 are used, so each one has 18 months in which the next visit can appear. 97% have one.
- **Flow chart:** the Sankey follows 31,446 cycles. Picking a borough updates the tiles, which then show the gap to the city.
- **Score charts:** the top panel counts visits at each score. The bottom one shows how often restaurants with that score failed next time, with 95% Wilson intervals.
- **Repeat problems:** for each violation, the share cited for it again is compared with restaurants that were not cited for it before.
- **Backtest:** restaurants are ranked using visits before 2018 only, then checked against their first visit of 2018.
- **`app.py`:** the Dash version adds a cuisine filter and a cuisine comparison. Run `python days/day-025/app.py`.
- **`summary.xlsx`:** a KPI sheet with a borough picker and a pivot-style sheet, built with `SUMIFS` formulas. The script recalculates the workbook and checks it against pandas.

The query that builds the cycles (`checked` then removes matches that belong to a later cycle):

```sql
WITH firsts AS (
  SELECT *, lead(day)   OVER w AS next_day,
            lead(score) OVER w AS next_score
  FROM visits WHERE stage = 'first'
  WINDOW w AS (PARTITION BY camis ORDER BY day)      -- camis = restaurant ID
),
matched AS (                       -- the first re-inspection on or after each first visit
  SELECT f.*, r.day AS re_day, r.score AS re_score
  FROM firsts f
  ASOF LEFT JOIN (SELECT * FROM visits WHERE stage = 're') r
    ON r.camis = f.camis AND r.day >= f.day
)
SELECT *, CASE WHEN score <= 13    THEN 'Passed first time'
               WHEN re_score <= 13 THEN 'Failed, then fixed'
               WHEN re_score >= 14 THEN 'Failed twice'
               ELSE 'Failed, no re-inspection on file' END AS path,
       next_day - day <= 548 AS followed
FROM checked
```

**Does the row sampling change the answer?** The file doesn't say what share of rows was kept. I estimated how many visits would have vanished if it was 90%, 80% or 70%, from the number of visits seen with one, two, three or more rows. At 70%, the two headline rates fall from 50% and 31% to 49% and 30%, so the gap between them stays the same.

## Takeaways
- **Most fixes work at first, then half don't last.** 77% of re-inspected restaurants passed, a median of 29 days after failing. At their next first visit, 50% of those failed again, against 31% of restaurants that had passed first time. The gap is 19 percentage points (95% CI 18 to 20).
- **Location, menu and season don't explain it.** When the first-time passers are re-weighted to the same boroughs, cuisines and times of year, 35% fail, still about 15 points lower. The fixed restaurants also had less time to slip: their next visit came after a median of 246 days, against 397.
- **The same score range can hide two histories.** 32% of cycles that ended in the A range (0–13 points) got there only after a failed first visit.
- **Scores pile up just below the line.** 5,421 first visits ended on 13 points and only 997 on 14. The data can't say why. Inspector discretion and later score changes are both possible. Risk climbs steadily across the line: 23% of restaurants scoring 0–7 failed next time, 38% at 12–13, and 45% at 14–15.
- **Pests and paperwork stick.** Restaurants cited for a missing food-safety certificate were 4.6 times as likely to be cited for it next time as those that weren't. Roaches were 3.5 times as likely and mice 2.1 times. Mice came back in 33% of cases.
- **A simple rule works, but it isn't better than an even simpler one.** Restaurants that failed their last two first visits failed again in 2018 56% of the time, against 38% on average. They were 18% of restaurants and 27% of failures. Picking the same number by highest last score alone gives 54%. That difference is not statistically significant (95% CI −0.1 to +3.4 points).
- **What this can't show:** this is observational, so it doesn't show that re-inspections cause or prevent anything. Restaurants that fail are riskier to begin with. "Fail" means 14 or more points, not a closure. The number of visits on file grows each year, which would fit a file that leaves out restaurants that have closed.

**Recommendation:** Don't treat an A earned on re-inspection like a first-visit A. Schedule restaurants by their last score, which needs no new system and does as well as tracking two cycles. For the ones that failed on mice, roaches or a missing certificate, ask for proof of a lasting fix, such as a pest-control contract or the certificate itself. Test it before rolling it out: assign the follow-up at random to about 1,560 restaurants and compare them with 1,560 others, which is enough to detect a drop in repeat failures from 50% to 45% with 80% power.

## Skills practiced
DuckDB SQL (CTEs, `LEAD`, `ASOF JOIN`, `FILTER`, `CASE`) · data-quality checks · sampling-bias check · cohort follow-up · direct standardization · cluster bootstrap and Wilson intervals · backtesting a targeting rule · sample size and power · KPI tiles, Sankey, dumbbell chart and `updatemenus` in Plotly · Dash callbacks · Excel formulas with openpyxl
