# Day 028: Who Pays the Health Bill? Household Costs in 184 Countries

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-028/chart.html)**

![Day 28 chart](chart.png)

## The question
A health-financing team wants to know if families are better protected from medical bills than they were in 2000. How much do households still pay out of pocket, what is pushing that bill up, and which countries could realistically get the household share down to a 20% target?

## Data
[WHO Global Health Expenditure Database](https://github.com/rfordatascience/tidytuesday/tree/main/data/2026/2026-04-21) (via TidyTuesday), 2000 to 2023, joined to population from [Our World in Data](https://github.com/owid/co2-data) and to region codes from [this ISO list](https://github.com/lukes/ISO-3166-Countries-with-Regional-Codes). It is real data, but these are national health accounts, so some figures are estimates. Dollars are constant 2023 US$ at market exchange rates, not adjusted for local prices.

**Data-quality check**
- No missing values and no duplicate country-year-indicator rows in the two WHO files used (64,138 rows).
- 11 of 195 countries lack some years and are left out so that totals compare like with like: Afghanistan, Cuba, Iraq, Liechtenstein, Montenegro, Somalia, South Sudan, Timor-Leste, Ukraine, Venezuela and Zimbabwe. In 2021, the last year with Ukraine, they held 2.7% of people and 0.4% of spending.
- Government, private and external money add up to the total for every country and year. In 126 rows, out-of-pocket spending is slightly above all private spending (by 0.2% of the total at most), so "private insurance & other" is set to zero there.
- 536 rows have no external-aid figure. Those are treated as zero, which fits the totals.
- 27 times, in 22 countries, the household share moves more than 15 points in one year. Some of these may be changes in reporting, so single-year moves in one country need care.

## How it works
`build.py` does the SQL, writes `summary.xlsx` and fills `chart.template.html`, which draws the page with D3 and Observable Plot.

**Key SQL (DuckDB):** split the change in the household bill into three drivers. The bill is people × spending per person × household share, and log-mean weights (the LMDI method) make the three parts add up exactly.

```sql
WITH pairs AS (
  SELECT a.iso, a.region, a.year AS base, b.year, a.oop AS oop0, b.oop AS oop1,
         CASE WHEN a.oop = b.oop THEN a.oop ELSE (b.oop - a.oop) / ln(b.oop / a.oop) END AS weight,
         ln(b.pop / a.pop)                                  AS d_people,
         ln((b.total / b.pop) / (a.total / a.pop))          AS d_per_person,
         ln((b.oop / b.total) / (a.oop / a.total))          AS d_share
  FROM spending a JOIN spending b USING (iso)
  WHERE a.complete AND a.year IN (2000, 2010, 2019) AND b.year >= a.year
)
SELECT coalesce(region, 'World') AS region, base, year, sum(oop0) AS bill_before,
       sum(weight * d_people) AS people, sum(weight * d_per_person) AS per_person,
       sum(weight * d_share) AS share, sum(oop1) AS bill_after
FROM pairs GROUP BY GROUPING SETS ((base, year), (region, base, year))
```

- **Global filters:** year (with Play), comparison year, region and target share. Every panel follows them.
- **KPI tiles:** six numbers with the change since the comparison year and a sparkline.
- **Waterfall:** the bill in the comparison year, the three drivers, and the bill in the selected year.
- **Then vs now:** each country's household share in both years. Above the diagonal means it rose, and above the dashed line means it misses the target.
- **Gap to target:** the dollars households pay above the target, ranked with a running total. Buttons switch to dollars per person or percent of government health spending.
- **Drill-down:** click a bubble or bar to see who has paid that country's bill since 2000.
- **`summary.xlsx`:** a KPI sheet with year pickers, a region pivot and a gap sheet with an editable target, all in working formulas. Recalculated in LibreOffice, they match the SQL results.

The 20% default is the upper end of the 15–20% limit that [news coverage](https://www.macleans.ca/general/one-billion-cant-afford-health-care/) attributes to WHO's 2010 World Health Report. Change it on the page to test other targets.

## Takeaways
- **The household share fell, but the bill nearly doubled.** Households paid 20.0% of health spending in 2000 and 17.3% in 2023. In dollars, that went from $0.93 trillion to $1.82 trillion, or from $157 to $233 per person.
- **Higher spending per person is the main driver.** It added $1.04 trillion, and population growth added $230 billion. The lower household share took $384 billion off.
- **The world figure hides most people's experience.** High-spending countries dominate it. The median country's share was 27.6% in 2023, and 121 of 184 countries, with 6.5 billion people, were above 20%.
- **Most of the 2020 improvement is gone.** The share dropped from 17.6% in 2019 to 16.2% in 2020, the lowest of all 24 years. By 2023, about three quarters of that drop had reversed.
- **Not everyone improved.** The share fell in 136 countries. In 39 countries with 1.1 billion people, it is above 20% and higher than in 2000. Bangladesh went from 62% to 79% and Nigeria from 60% to 72%, while China fell from 60% to 32% and India from 72% to 44%.
- **The gap is concentrated.** Reaching 20% everywhere would mean moving $343 billion a year away from households. China is 39% of that, and the top five countries are 62%.
- **Limits:** the drivers are an accounting split and don't show cause. A low share can also mean people go without care, which this data can't show.
- **Recommendation:** don't set one target for everyone. Sort countries by how the gap compares with what their government already spends on health. In 46 countries (2.6 billion people, including China, Brazil and Indonesia) closing it takes 25% or less, so a 20% target is a reasonable plan. In 33 countries (1.1 billion people, including Nigeria, Egypt and Bangladesh) it takes more than the whole government health budget, so set a step such as 40% first and look for outside funding. Track the dollars per person next to the share, because the share can improve while families pay more.

## Skills practiced
BI-style dashboard design · KPI tiles and sparklines · variance waterfall and driver decomposition · Pareto analysis · target tracking · drill-down and global filters · DuckDB SQL with CTEs, `GROUPING SETS`, self-joins, `FILTER` and window functions · data-quality checks · Excel formulas with openpyxl · D3 transitions · Observable Plot
