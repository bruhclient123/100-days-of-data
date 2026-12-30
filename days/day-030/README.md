# Day 030: Did Machine Injuries Really Jump by a Third, or Did the Codebook Change?

**[Open the interactive dashboard ↗](https://bruhclient123.github.io/100-days-of-data/days/day-030/chart.html)**

![Day 30 dashboard](chart.png)

## The question
A safety director at an industrial company opens the national injury data and sees running-machinery injuries up 33% in 2024. Is that a real problem that needs money for machine guarding, or did the way reports are labeled change?

## Data
OSHA's [Severe Injury Reports](https://www.osha.gov/severeinjury), January 2015 to November 2025. Employers must report every work-related amputation, in-patient hospitalization or loss of an eye. This is real government data, read from a [GitHub copy of the OSHA file](https://github.com/elliotherrera/osha-severe-injury-reports). I compared it with a [second copy](https://github.com/william-katelan/osha-severe-injury-sql-analysis): all 105,996 reports, dates and event codes match. I kept manufacturing, construction, transport and warehousing, and mining, oil, gas and utilities.

OSHA's own [2024 annual report](https://osha.prod.pace.dol.gov/sites/default/files/2024_Annual_Report_of_Fed_OSHA_SIRs.pdf) warns that the code update "will lead to discrepancies for some categories when comparing data before and after the transition". This project measures how big they are.

**Data-quality check**

| Issue | Reports | What I did |
|---|---|---|
| Reports in the file / in the four industrial sectors | 105,996 / 67,146 | Kept the industrial ones |
| Event codes change meaning on 1 January 2024 | all later reports | New “running powered equipment” codes go from 0% of reports in December 2023 to 31.5% in January 2024. Each codebook gets its own mapping to 11 hazard groups |
| Event code missing or “unspecified” | 1,812 | Left out of the hazard counts |
| Repeated narratives | 31 | Counted as reports, but used once in training and scoring |
| Repeated ID values | 5 | Used the UPA report number instead, which has no duplicates |
| Missing narratives | 0 | Nothing to do |
| Narratives under 25 letters | 5 | Kept |
| Missing industry code | 2 (whole file) | Dropped |

The file covers federal OSHA only, so states that run their own programs are missing. These are counts of reports, not injury rates.

## How it works
`model.py` does the data and modeling, `chart.py` draws the page. `python chart.py --chart-only` redraws from the saved CSV files.

**1. SQL puts two codebooks on one list of hazards.** The core of the DuckDB query:

```sql
SELECT id, day, sector, story,
  CASE
    WHEN d1 = '2' OR d3 = CASE WHEN new_book THEN '655' ELSE '621' END THEN 'Vehicles & mobile equipment'
    WHEN CASE WHEN new_book THEN d2 = '41' ELSE d2 IN ('43', '44', '45') END THEN 'Fall to a lower level'
    WHEN CASE WHEN new_book THEN d2 = '65' ELSE d3 = '641' OR ev LIKE '6311%' END THEN 'Running machinery'
    WHEN d1 = '6' THEN 'Struck or pinned by objects'
    ...
  END AS hazard
FROM split;

SELECT hazard, yr, n, n / lag(n) OVER (PARTITION BY hazard ORDER BY yr) - 1 AS change,
       rank() OVER (PARTITION BY yr ORDER BY n DESC) AS place
FROM yearly;
```

**2. Two text models learn the two rulebooks.** Both are TF-IDF (words and two-word phrases) with logistic regression. Digits are removed so dates can't give the year away.

| Reader | Train | Tune | Test |
|---|---|---|---|
| Old rules | 2015–2021 (43,512 reports) | 2022 | 2023 |
| New rules | 2024 (5,479 reports) | last quarter of 2024 | 2025 |

**3. Every report is re-read under one rulebook.** The old-rules reader labels 2024 as if the codebook had never changed. The new-rules reader goes the other way and labels 2015–2023. Each count is scaled by recorded ÷ predicted reports in years when the truth is known (2022–23 for old, 2025 for new). For machinery under the old rules that factor is 0.97.

**4. Checks.** The 95% ranges come from 1,000 bootstrap resamples of the reports. They don't include the uncertainty from training the model. The false-alarm chart covers that better: it repeats the method for 2018–2023, always training up to two years earlier, when no codebook changed.

**The page:** pick an industry and a hazard, or click a row in the first chart.

## Takeaways
- **Most of the jump is relabeling.** Recorded machinery reports went from 1,207 to 1,607 (+33%). Under the old rules the 2024 count is about 1,229, a change of **+2%** (95% range −5% to +9%). Working backward gives the same answer: against a 2023 re-read under the new rules, 2024 is up 1% (−5% to +7%). Neither change is statistically different from zero.
- **The method doesn't usually see jumps that aren't there.** In the six years from 2018 to 2023, recorded machinery reports were never more than 3.3% away from what it expected. In 2024 they were 32% above.
- **The outcome data agrees.** Amputations are recorded separately from the event code. In these industries they went from 1,836 to 1,798 (−2%).
- **The new label changed the ranking.** Machinery was second every year from 2015 to 2023 and first in 2024. Under the old rules, “struck or pinned by objects” would still lead in 2024, about 1,512 to 1,229. Its recorded 22% drop is also mostly relabeling (−4% under the old rules).
- **Construction would be misled the most.** Its recorded machinery reports doubled (93 to 194, +109%), but the old rules give −12% (−34% to +15%).
- **What moved:** the old rules would file 797 of the 3,028 machinery reports from 2024–25 somewhere else, 733 of them under struck or pinned. Only 24% of kickback injuries, such as a saw jumping back, would have counted as machinery.
- **The model beats both baselines overall, but not everywhere.** On fire and explosion, the keyword rule is slightly better (F1 0.89 against 0.88).

| Tested on | Reader | Accuracy | Macro F1 | Log loss |
|---|---|---|---|---|
| 2023, old codebook | **Text model, old rules** | **86.2%** | **0.879** | 0.403 |
| 2023, old codebook | Keyword rules | 62.4% | 0.622 | n/a |
| 2023, old codebook | Most common hazard | 28.4% | 0.040 | n/a |
| 2025, new codebook | Text model, old rules | 84.6% | 0.875 | 0.505 |
| 2025, new codebook | Text model, new rules (2024 only) | 82.9% | 0.797 | 0.487 |
| 2025, new codebook | Text model, all years mixed | 84.9% | 0.881 | 0.460 |
| 2025, new codebook | Keyword rules | 65.1% | 0.652 | n/a |

- **Overall accuracy hides the problem.** The old-rules reader loses only about two points after the switch, so a monitor that tracks accuracy alone would barely react. The class counts are what gave it away.

**Limits.** The mapping between codebooks is my own. If I leave “struck against moving machinery” (old code 6311) out of the old machinery group, the recorded jump grows from 33% to 50%. The recorded codes are also not perfect truth. Small hazards are noisy: for “people and animals” the false-alarm check misses by up to 26%, so only the large groups support a firm conclusion.

**Recommendation:** don't raise the machine-guarding budget because of the 2024 jump. Mark January 2024 as a break in every injury trend report, and compare 2024 onward only with the restated new-rules series in `quarterly.csv`. Before the next codebook change, have people label a few hundred reports under both versions so the restatement can be checked by hand.

## Skills practiced
Text classification with TF-IDF and logistic regression (scikit-learn) · time-based train / validation / test split · keyword-rule and majority baselines · accuracy, macro F1 and log loss · structural breaks and restated series · placebo test · bootstrap confidence intervals · model monitoring when labels change · DuckDB SQL (CTEs, `CASE` crosswalk, `LAG`, `RANK`) · linked Altair dashboard with dropdowns and click selection · data-quality checks
