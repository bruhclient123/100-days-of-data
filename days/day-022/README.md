# Day 022: Does a Blood-Sugar Test in Hospital Mean Fewer Readmissions?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-022/chart.html)**

![Day 22 chart](chart.png)

## The question
A hospital quality director notices that diabetes patients who get an HbA1c test (average blood sugar over recent months) during their stay come back within 30 days less often than patients who don't. Should the hospital pay for routine testing as a way to cut readmissions? Or were the tested patients less likely to come back anyway?

## Data
[Diabetes 130-US Hospitals, 1999–2008](https://archive.ics.uci.edu/dataset/296/diabetes+130-us-hospitals+for-years+1999-2008) (Clore, Cios, DeShazo & Strack, 2014, UCI Machine Learning Repository, CC BY 4.0) holds real, de-identified records of 1–14 day hospital stays by patients with diabetes. The script reads a [copy on GitHub](https://github.com/andrewwlong/diabetes_readmission). Only aggregated results are saved in this folder.

**Data-quality check** (101,766 stays by 71,518 patients; 69,973 patients used)

| Issue | Rows | What I did |
|---|---|---|
| Duplicate stay IDs | 0 | Nothing needed |
| Several stays by the same patient | 30,248 extra stays | Kept each patient's first recorded stay, so every row is independent |
| Died or discharged to hospice | 1,545 first stays | Removed, since they can't be readmitted in the usual sense |
| Doctor's specialty missing | 49,949 stays (49%) | Kept as its own "Missing" category |
| Weight and payer missing | 98,569 (97%) and 40,256 (40%) | Not used |
| Main diagnosis missing | 21 | Grouped with "Other" |

## How it works
- **Hypothesis:** the null is that 30-day readmission is the same for tested and untested patients. The raw comparison is a two-proportion z-test. Its assumptions hold: patients are independent, and the smallest expected count is 1,152.
- **Making it fair:** a logistic model estimates each patient's chance of being tested. Weighting by the inverse of that chance (IPW) makes the two groups look alike. Each step adds more information: age, main diagnosis, past-year visits, then admission type, source and specialty.
- **Main result vs sensitivity check:** the main result uses what was known around admission. The last step adds length of stay, number of diagnoses and discharge destination, which are settled later and could be affected by the test.
- **Checks:** a trait counts as balanced when its standardised difference is within ±0.1. Estimated chances of testing run from 2% to 74%, so both kinds of patient exist throughout. Intervals come from 1,000 bootstrap resamples that refit the weights each time.
- **Nine diagnosis groups:** p-values get a Holm correction, because testing nine groups makes a false alarm more likely.
- **The page:** Play moves the gap, the balance plot and the diagnosis groups together. The last panel works out trial sizes from the readmission rate, the smallest drop worth finding and the power.

As a cross-check that needs no model, this SQL compares tested and untested patients inside 52 groups of similar patients, then averages over everyone. It gives a gap of −0.15 points.

```sql
WITH strata AS (             -- one row per type of patient
  SELECT diagnosis, age_mid >= 60 AS older, LEAST(prior_inpatient, 2) AS prior,
         COUNT(*) AS n,
         AVG(readmit30) FILTER (tested = 1) AS rate_tested,
         AVG(readmit30) FILTER (tested = 0) AS rate_untested
  FROM cohort WHERE stay_no = 1
  GROUP BY ALL
)
SELECT SUM(n * (rate_tested - rate_untested)) / SUM(n) AS std_gap
FROM strata
WHERE rate_tested IS NOT NULL AND rate_untested IS NOT NULL
```

Run `python days/day-022/build.py` to rebuild it (about five minutes, mostly the bootstrap).

## Takeaways

| | Tested | Not tested | Gap (95% interval) | p |
|---|---|---|---|---|
| Raw comparison | 8.39% | 9.10% | −0.71 points (−1.23 to −0.19) | 0.011 |
| **Main result, balanced at admission** | 8.74% | 9.00% | −0.26 points (−0.85 to +0.35) | 0.39 |
| Sensitivity check, also balanced on the stay | 8.64% | 9.05% | −0.41 points (−1.03 to +0.24) | 0.19 |

- **The raw gap looks real, but most of it goes away.** Once the groups are balanced, the result is not significant. A logistic regression agrees: the odds ratio moves from 0.92 (p = 0.011) to 0.97 (p = 0.46).
- **Tested patients were different to begin with.** They were about five years younger (61 vs 66), had fewer hospital stays in the past year, and were more likely to be in hospital for diabetes itself (16% vs 6%). Balancing on age alone cuts the gap to −0.25 points.
- **This does not prove the test has no effect.** The interval still allows a drop of up to 0.85 points, which is also about the smallest gap this data could reliably detect.
- **One diagnosis group stands out.** Tested injury patients came back 4.1 points less often (−6.6 to −1.6, corrected p = 0.011). I have no clear explanation, and it is one group out of nine, so it is a lead to test. The diabetes group's raw 2.9-point gap shrinks to 0.8 and is not significant.
- **Past hospital stays are a much stronger signal.** Readmission is 8.1% for patients with no stays in the past year and 26.5% for those with three or more.
- **What this can't show:** the data is observational and from 1999–2008. Weighting only fixes differences that were recorded, and half the specialty values are missing. Adding race and sex to the weights barely changed the gap (−0.24 points); neither is used to suggest who gets care.

**Recommendation:** Don't fund routine HbA1c testing on the promise of fewer readmissions. Doctors may still want it for managing diabetes, which this analysis doesn't assess. Put readmission money into follow-up for patients with at least one hospital stay in the past year: they are 12% of patients here and 20% of 30-day readmissions. If leaders still want to test the HbA1c idea, run a randomized trial. Finding a 1-point drop from 9.0% takes about 12,200 patients per group at 80% power, and more if some of the comparison group gets tested anyway.

## Skills practiced
Hypothesis testing · confounding adjustment · propensity scores (inverse probability weighting) · covariate balance · bootstrap confidence intervals · Holm correction · sample size and power · logistic regression · DuckDB SQL (CTEs, `ROW_NUMBER`, `FILTER`, `CASE`) · data-quality checks · D3 transitions and linked views · Observable Plot
