# Day 021: Record Autumn Sales, Are We Keeping Customers or Just Finding New Ones?

**[Open the interactive dashboard ↗](https://bruhclient123.github.io/100-days-of-data/days/day-021/chart.html)**

![Day 21 dashboard](chart.png)

## The question
A head of retail sees the three best sales months of the year arrive in a row: September, October and November 2011. Before setting the marketing budget, they want to know who the growth came from. Are existing customers buying more, or is the business relying on new ones? And which customers should a win-back campaign contact first?

## Data
[Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail) (Chen, D., 2015, UCI Machine Learning Repository, CC BY 4.0) holds real transactions from a UK online gift retailer, 1 December 2010 to 9 December 2011. UCI notes that many of its customers are wholesalers. The script reads a [copy on GitHub](https://github.com/databricks/Spark-The-Definitive-Guide/tree/master/data/retail-data/all).

**Data-quality check** (541,909 raw lines, 504,542 used)

| Issue | Lines | What I did |
|---|---|---|
| Exact duplicate lines | 5,268 | Dropped the extra copies |
| No customer ID | 135,080 (25%) | Kept in sales totals as their own group; left out of cohorts and segments |
| Zero or negative price | 2,517 | Removed, since they are not sales |
| Postage, fees, manual entries, samples, vouchers | n/a | Removed, so every figure is product sales |
| Orders entered and reversed the same day | 1,596 | Removed both sides. They held £342,229 of sales that never happened, including one order for 74,215 jars |
| 1–9 December 2011 | n/a | Not a full month, so left out of the dashboard and used only to check the segments |

## How it works
- **SQL first:** DuckDB does the cleaning, joins and aggregation in `chart.py`. The raw file becomes three small tables: `monthly.csv`, `cohorts.csv` and `customers.csv`.
- **Matching reversals:** `ROW_NUMBER()` numbers identical lines so that each cancellation offsets exactly one order line. A second step catches whole orders reversed through a manual adjustment.
- **Scorecard:** six KPI tiles compare the chosen month with the month before. The bars split sales into returning customers, new customers and sales with no ID.
- **Cohort heatmap:** customers are grouped by the month of their first order. The dropdown switches between customers and sales, or between UK and international.
- **Segment treemap:** click from segment to market to individual customers. The bars below compare each segment's share of customers, share of sales and reorder rate.
- **`app.py`:** the Dash version adds one market filter for all views and a call list for any segment. Run `python days/day-021/app.py`.
- **`summary.xlsx`:** a KPI sheet with a market picker, a pivot-style summary and a segment sheet, built with `SUMIFS` formulas. The script recalculates the workbook and checks it against pandas.

The segment query, using how recently and how often each customer ordered (measured at 1 December 2011):

```sql
WITH c AS (
  SELECT customer,
         count(DISTINCT invoice) FILTER (qty > 0) AS orders,
         sum(value) AS net_sales,
         date_diff('day', max(ts) FILTER (qty > 0), TIMESTAMP '2011-12-01') AS days_since_last,
         date_diff('day', min(ts) FILTER (qty > 0), TIMESTAMP '2011-12-01') AS days_since_first
  FROM lines WHERE customer IS NOT NULL
  GROUP BY customer HAVING orders > 0
)
SELECT c.*,
       CASE WHEN days_since_last <= 30 AND orders >= 5 THEN 'Champions'
            WHEN days_since_last <= 90 AND orders >= 3 THEN 'Loyal'
            WHEN orders >= 3                           THEN 'Slipping'
            WHEN days_since_first <= 90                THEN 'New'
            WHEN days_since_last <= 90                 THEN 'Occasional'
            ELSE 'Lapsed' END AS segment
FROM c
```

## Takeaways
- **Returning customers drove the autumn.** Net sales rose from £2.06m in June–August to £3.50m in September–November, up 70%. Returning customers brought 70% of the increase, new customers 14%, and sales with no customer ID 16%.
- **Most new customers don't come back quickly.** Only 20% of customers who first ordered in January–October 2011 ordered again the next month. New customers per month fell from 452 in March to 169 in August, then recovered to 299–356 in September–November.
- **Sales are concentrated.** The top 10% of customers account for 60% of net sales from identified customers. Champions are 17% of customers and 63% of sales.
- **272 regulars have gone quiet.** These "Slipping" customers ordered at least three times, then not at all for more than 90 days. They spent £361k over the year, about £1,326 each, against £410 for a Lapsed customer.
- **The segments held up on later data.** In 1–9 December, which was not used to build them, 36% of Champions ordered again, 16% of Loyal, 10% of Slipping and 5% of Lapsed.
- **What this can't show:** the data covers one year, so the autumn rise may simply be seasonal. "New" means no order since 1 December 2010, so some early "new" customers were probably existing ones. That also pushes the returning share up over time.

**Recommendation:** Start the win-back campaign with the 272 Slipping customers. The 50 biggest hold 49% of the group's sales, so call those and email the rest. Keep a random half as a control group, because 10% of them ordered in early December without any campaign. With 136 customers per half, a nine-day test would only reliably detect a jump of about 10 percentage points, so run it for longer. Separately, test a second-order offer for new customers, since four in five don't return the next month.

## Skills practiced
DuckDB SQL (CTEs, window functions, self-joins, `CASE`) · data-quality checks · KPI scorecard · cohort retention · recency-frequency segmentation · out-of-sample segment check · Plotly (`go.Indicator`, `updatemenus`, `make_subplots`, treemap drill-down) · Dash callbacks · Excel formulas with openpyxl
