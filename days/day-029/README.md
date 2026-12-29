# Day 029: A Cheaper Rate or a Better Letter? What 58,168 Loan Offers Say

**[Open the interactive dashboard ↗](https://bruhclient123.github.io/100-days-of-data/days/day-029/chart.html)**

![Day 29 dashboard](chart.png)

## The question
A lender mails loan offers to past customers and wants more of them answered. The marketing team can cut the interest rate, or it can change the letter: the photo, the wording, a prize draw. Which one brings in more applications, and does a cheaper rate pay for itself?

## Data
[Consumer credit marketing field experiment](https://doi.org/10.7910/DVN/II4HDS) by Bertrand, Karlan, Mullainathan, Shafir and Zinman ("What's Advertising Content Worth?", 2010), Harvard Dataverse, CC0. These are real, anonymized records from a lender in South Africa, read from a [copy on GitHub](https://github.com/qc2321/causal-factorial). Each row is one letter. The monthly rate was random within a customer's risk tier and mailing round, and in rounds 2 and 3 the wording and photo were random too. Only aggregated results are saved in this folder.

**Data-quality check** (58,168 rows, 37 columns)

| Issue | Rows | What I did |
|---|---|---|
| Round 1 letters have no message features | 4,974 | Used for the rate, left out of the message tests (53,194 letters) |
| Exact duplicate rows | 134 | Kept: there is no customer ID, and two customers can share the same few values |
| Missing number of past loans | 257 | Left out of the randomization check only |
| Race not recorded | 298 | Kept as its own group in the control variables |
| Loan without an amount or an application | 0 | None found |
| Rates outside 3.25% to 14.75% | 0 | None found |
| "No photo" was not fully random | round 2 | Every customer recorded as "coloured" got no photo that round. The check below caught it, so message tests compare customers within the same race and round |

**Was it really random?** I tried to predict each assignment from what was known before mailing (sex, education, race, past loans, months since the last loan). The rate passes (p = 0.90), and so do seven of the eight message features (p from 0.12 to 0.67). "No photo" fails clearly. Comparing within race and round fixes most of it (p = 0.047, borderline, and one of ten checks).

## How it works
- **SQL first:** DuckDB builds the rate-response tables (`CASE` buckets, `GROUPING SETS` for tier and total) and measures the price effect. A regression gives the same number.
- **Price:** the effect of one more point of monthly rate, comparing only customers in the same risk tier and round, with robust standard errors. I also re-dealt the rates at random 5,000 times to check the p-value.
- **Message:** eight features tested together in one linear probability model, controlling for rate, risk tier, round, race, language and deadline. Holm's method corrects for testing eight at once. The menu shows each round on its own, to see if a winner wins twice.
- **Money:** "Interest minus losses" is my scenario, not the lender's accounts: 2.5 months of interest on the full balance (four equal monthly repayments), nothing earned on a loan in collections, and its whole balance lost.
- **Next test:** the last chart shows how many letters each version needs to find a given lift.
- **`app.py`:** the Dash version lets you change the months of interest, the loss on bad loans, and the size of the next test. Run `python days/day-029/app.py`.

The query that shows why the comparison has to stay inside each risk tier:

```sql
WITH centered AS (
  SELECT tier, rate, applied,
         rate    - avg(rate)    OVER g AS rate_c,
         applied - avg(applied) OVER g AS applied_c
  FROM mail
  WINDOW g AS (PARTITION BY tier, round)
)
SELECT regr_slope(applied, rate)     AS raw_slope,          -- -0.92
       regr_slope(applied_c, rate_c) AS randomized_slope    -- -0.28
FROM centered
```

**What I left out on purpose.** The experiment also varied the photo's race, matched photos to a customer's race or gender, and offered service in the customer's language. I don't report those: choosing credit marketing by race or gender raises fair-lending problems, whatever the response rate. I also don't rank the response deadlines, because "applied" is counted up to each letter's own deadline, so a longer deadline gets more time to score.

## Takeaways
- **Price matters, but not much.** Each extra point of monthly interest cut applications by 0.28 percentage points (95% CI 0.19 to 0.37) from a base of 8.7%, about 3% fewer applicants. None of the 5,000 random re-deals gave an effect that large. The average rate was 7.9% a month, so a point is a big change in price.
- **The simple chart gets it wrong.** Ignoring risk tiers makes the effect look 3.3 times as large (−0.92), because lower-risk customers were offered lower rates and also apply more often.
- **A cheaper rate didn't pay for itself.** Each extra point raised first-month interest by 468 rand per 1,000 letters, or 6% (95% CI 369 to 568).
- **That mostly holds after losses.** With 2.5 months of interest and every bad loan written off in full, a point is still worth 861 rand per 1,000 letters (95% CI 322 to 1,400). With only one month of interest the gain is no longer significant (307, 95% CI −186 to 800).
- **There is a cost.** 11.8% of borrowers ended up in collections, and that share rose 0.7 points for each point of rate. Different people borrow at different rates, so this mixes who borrows with how hard the loan is to repay.
- **No single message change is proven.** One example loan instead of four (+0.64 points), no suggested use (+0.62) and a photo of a woman instead of a man (+0.58) each pass an ordinary 5% test. None passes after correcting for eight tests (corrected p = 0.15, 0.25 and 0.21).
- **The winners don't repeat.** The woman's photo passes the ordinary test only in round 2, and the other two only in round 3. Tested together the eight features do matter (p = 0.03), so the letter probably does something, but this test can't say which part.
- **The size was the limit.** Even split in half, 53,194 letters can only find lifts of about 0.68 points with 80% power.
- **What this can't show:** one lender, past customers only, in South Africa. It measures the response to one letter, not loyalty over years or harm to borrowers.

**Recommendation:** Don't use an across-the-board rate cut to win volume: it brings few extra applicants and earns less from each mailing. Keep risk-based pricing, and treat any increase as a separate decision that needs affordability and legal review, since more borrowers end up in collections at higher rates. Use the one-example letter that names no specific use as the default, since it costs nothing extra to print, but don't count on a lift. Test it against the current letter with about 48,800 customers in each group, enough to find a 0.5-point lift with 80% power.

## Skills practiced
A/B testing with several factors · randomization check · hypothesis testing and permutation test · Holm correction · replication across rounds · sample size and power · price elasticity and unit economics · DuckDB SQL (CTEs, `AVG OVER`, `regr_slope`, `GROUPING SETS`, `CASE`) · KPI tiles, interval plots and `updatemenus` in Plotly · Dash callbacks
