# Day 023: Which Cardholders Should a Bank Call First? A Neural Network vs. a One-Line Rule

**[Open the interactive dashboard ↗](https://bruhclient123.github.io/100-days-of-data/days/day-023/chart.html)**

![Day 23 dashboard](chart.png)

## The question
A collections manager at a card issuer can only call some of the customers who might default next month. Today the team could simply call whoever is furthest behind on payments. Would a machine-learning model find more of the coming defaults, and how many accounts should the team call?

## Data
[Default of Credit Card Clients](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients) (Yeh, I., 2009, UCI Machine Learning Repository, CC BY 4.0) holds 30,000 real credit-card accounts in Taiwan. Each has six months of bills, payments and repayment status (April to September 2005) and whether the customer defaulted the next month. Amounts are in New Taiwan dollars. The script reads a [copy on GitHub](https://github.com/thomasXwang/UCI-Credit-card-defaults).

**Data-quality check** (30,000 raw rows, 29,965 used)

| Issue | Count | What I did |
|---|---|---|
| Missing values, repeated IDs | 0 | Nothing needed |
| Rows identical except for the ID | 35 | Dropped the extra copies, so the same record can't be in both training and test |
| Repayment status 0 or -2, which UCI doesn't explain | 67% of account-months | Kept each as its own category and treated both as "no delay recorded" |
| Status 1 ("one month late") | 3,667 accounts in September, 34 account-months in the five months before | Kept. It looks like a recording difference, so September's status isn't fully comparable with earlier months |
| Negative bills | 1,930 accounts | Kept as credit balances |
| Balance above the credit limit in September | 2,115 accounts | Kept, since it is a risk signal |
| Unexplained education or marital-status codes | 399 accounts | No effect, because the models don't use those columns |

## How it works
- **SQL first:** DuckDB turns the wide file into one row per account per month, then builds features such as credit used, share of the last bill paid, months late and missed payments (`model.py`).
- **Split:** 60% training, 20% validation, 20% test, with the same 22.1% default rate in each. The file is a single snapshot, so a split by date isn't possible.
- **Baselines:** a status lookup (the past default rate for each current repayment status), a logistic regression and gradient boosting.
- **Neural network:** a PyTorch GRU with 6,273 weights that reads the six months in order. I compared three GRU sizes and three plain networks on validation loss only, and the 32-unit GRU won. Training stopped early and kept epoch 53.
- **Personal attributes:** no model sees sex, age, education or marital status.
- **Dashboard (`chart.py`):** the first dropdown sets how many accounts the team calls, the second switches the test metric, and the third changes the cost of a missed default. Run `python days/day-023/chart.py --train` to retrain everything (about 4 minutes on CPU).
- **`app.py`:** the Dash version adds any cost ratio from 1 to 20, a call list, the fairness check and the training curve. Run `python days/day-023/app.py`.

The monthly table, where a window function matches each payment to the bill it settles:

```sql
SELECT *,
       bill / credit_limit AS utilization,
       lag(bill) OVER w AS last_bill,
       -- a payment settles the statement from the month before
       CASE WHEN lag(bill) OVER w > 0 THEN least(paid / lag(bill) OVER w, 1.5) END AS share_paid
FROM long
WINDOW w AS (PARTITION BY id ORDER BY month)
```

And the call list, which ranks accounts for each approach and counts what the first N calls reach:

```sql
WITH ranked AS (
  SELECT *, row_number() OVER (PARTITION BY model ORDER BY score DESC, balance_now DESC, id) AS call_no,
            count(*)     OVER (PARTITION BY model) AS accounts
  FROM scores
)
SELECT budget, model, count(*) AS calls, sum(defaulted) AS caught, avg(defaulted) AS hit_rate
FROM ranked JOIN budgets ON call_no <= round(accounts * budget / 100)
GROUP BY ALL
```

## Takeaways
All results are for 5,993 test accounts, of which 1,326 defaulted.

| Model | ROC AUC | PR AUC | Log loss | Brier score |
|---|---|---|---|---|
| Status lookup (baseline) | 0.717 | 0.459 | 0.449 | 0.140 |
| Logistic regression | 0.778 | 0.541 | 0.432 | 0.135 |
| Gradient boosting | 0.789 | 0.567 | 0.423 | 0.132 |
| Neural network (GRU) | 0.788 | 0.568 | 0.423 | 0.132 |

- **The network beat the simple baselines but not gradient boosting.** Its ROC AUC is 0.072 above the status lookup (95% interval 0.058 to 0.084) and 0.011 above logistic regression (0.006 to 0.016). Against gradient boosting the gap is -0.001 (-0.006 to 0.004), which is a tie. Five more training runs with different seeds scored 0.786 to 0.789.
- **For a small team, the rule is enough.** With calls for 10% of accounts, the network catches 428 defaults and the rule 427.
- **The model pays off when the team can call more people.** At 30% of accounts it catches 853 defaults against 762, or 91 more (95% interval 63 to 118). Only 23% of accounts are behind at all, so after that the rule has little left to sort by.
- **Nearly half of defaults come from accounts with no current delay.** They are 615 of the 1,326 (46%). The network does better than guessing on these accounts, but not by a lot (ROC AUC 0.68).
- **The rule reaches more money.** It breaks ties by balance, so at 30% it reaches defaulters owing NT$47.3m, against NT$37.5m for the network. Ranking by predicted risk times balance reaches NT$54.1m, but only 609 defaults.
- **Repayment status matters most.** Shuffling it costs the network 0.178 of ROC AUC. The next input, amount paid, costs 0.030.
- **Fairness check:** calling 20% of accounts, the network catches a similar share of defaults for men (51%) and women (53%), but 60% for under-30s against 45% for people in their 30s. It also calls 12.7% of men who would have paid, against 9.7% of women. Leaving out the personal attributes cost almost nothing: adding them moved gradient boosting from 0.789 to 0.790.
- **What this can't show:** the data is from one market in 2005, with no later month to test on. It also can't say whether a call prevents a default.

**Recommendation:** If the team can only call about 10% of accounts, keep the simple rule. If it can reach 20% or more, use gradient boosting, which matches the network and is easier to run and explain. As an example, if a missed default costs as much as five unneeded calls, the network's best stopping point is about 44% of accounts, and it costs 14% less than the rule. Replace that ratio with the bank's own figures. If the goal is money rather than number of defaults, rank by risk times balance. Before a full rollout, hold back a random group to measure whether calls work, and review the gaps by age and sex.

## Skills practiced
PyTorch (GRU, early stopping) · gradient boosting · logistic regression · rule-based baseline · ROC AUC, PR AUC, log loss, Brier score · calibration · cumulative gains · bootstrap confidence intervals · permutation importance · cost-based threshold · fairness check · DuckDB SQL (CTEs, `LAG`, `ROW_NUMBER`, `UNPIVOT`) · data-quality checks · Plotly (`go.Indicator`, `updatemenus`, `make_subplots`) · Dash callbacks
