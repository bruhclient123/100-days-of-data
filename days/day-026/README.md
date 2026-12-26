# Day 026: New Releases or Old Favorites, What Do Netflix Viewers Actually Watch?

**[Open the interactive dashboard ↗](https://bruhclient123.github.io/100-days-of-data/days/day-026/chart.html)**

![Day 26 dashboard](chart.png)

## The question
A content manager at a streaming service has to split a promotion budget between new launches and the back catalog. How much viewing really comes from new titles, how fast do they fade, and does a new season bring people back to the old ones?

## Data
Netflix's half-yearly [engagement reports](https://about.netflix.com/en/news/what-we-watched-the-first-half-of-2025), July 2023 to June 2025, read from the [TidyTuesday copy of 29 July 2025](https://github.com/rfordatascience/tidytuesday/tree/main/data/2025/2025-07-29). This is real data published by the company: hours viewed for each film and each season of a show. Netflix says the latest report covers about 99% of viewing. It has no viewer-level data, countries or costs.

**Data-quality check** (63,924 rows in two files)

| Issue | Rows | What I did |
|---|---|---|
| Repeated header and blank rows left by the spreadsheet import | 24 | Removed, leaving 63,900 title rows |
| Exact duplicates among title rows | 0 | Nothing to do |
| No premiere date | 43,405 | Kept as their own group. Netflix describes the date as given for ["any Netflix TV series or film"](https://about.netflix.com/en/news/what-we-watched-a-netflix-engagement-report), so these look mostly licensed, but the file doesn't say so |
| Same title twice in one report | 8 | Different premiere dates, so kept apart |
| Premiere date present in some reports only | 13 titles | Left as published |
| No runtime | 702 | Kept; runtime isn't used here |
| Hours rounded to 100,000 | all | The new-season analysis needs at least 1 million hours beforehand |
| Title missing from the next report | n/a | Counted as 0 hours. It was either barely watched or removed |

As an outside check, titles from 2023 or earlier make up 46% of hours for dated titles in the latest report. Netflix's own article says "nearly half" for its originals.

## How it works
- **Tiles, bars and list:** pick a format and a report. Clicking a color in the bars lists that group's top 12 titles.
- **Title groups:** *new this half* premiered during the report. *Past 12 months* premiered in the two halves before it. *Older Netflix titles* premiered earlier than that.
- **Fade curve:** the same title is followed from one report to the next, by age. Launches late in a half have few weeks behind them, which makes them look like they last longer, so the diamonds show January and July launches only.
- **New-season comparison:** for 138 launches (129 shows), I added up the hours on seasons that were already out, before and after. They are compared with shows that had no new season, in the same pair of reports and with a latest season of the same age.
- **Intervals:** 95% bootstrap, resampling whole shows because a show can appear more than once.
- **`summary.xlsx`:** a KPI sheet with a format picker, a pivot-style sheet, and the list of 138 launches, all with working formulas. The script recalculates the workbook and checks it against pandas.

The core of the SQL (DuckDB), which follows the same old seasons into the next report. The full version also looks one report back and two ahead:

```sql
WITH shows AS (            -- shows whose latest season premiered before this report began
  SELECT series, half, max(season) AS last_season, min(age) AS age
  FROM seasons GROUP BY ALL HAVING min(age) >= 1
),
old AS (                   -- hours for those same seasons, now and in the next report
  SELECT s.series, s.half, sum(a.hours) AS h0, sum(coalesce(b.hours, 0)) AS h1
  FROM shows s
  JOIN seasons a ON a.series = s.series AND a.half = s.half
  LEFT JOIN seasons b ON b.title = a.title AND b.premiere = a.premiere AND b.half = a.half + 1
  GROUP BY ALL
),
launch AS (                -- did a new season premiere in a given report?
  SELECT series, half, max(season) AS season, sum(hours) AS hours
  FROM seasons WHERE age = 0 GROUP BY ALL
)
SELECT s.*, o.h0, o.h1, coalesce(n.season > s.last_season, false) AS new_season
FROM shows s JOIN old o USING (series, half)
LEFT JOIN launch n ON n.series = s.series AND n.half = s.half + 1
WHERE n.series IS NULL OR n.season > s.last_season   -- drop split seasons
```

## Takeaways
- **New titles are about a fifth of viewing.** Titles that premiered in the first half of 2025 took 20% of 95.2 billion hours. The share stayed between 18% and 20% in all four reports. Titles with no premiere date took 47%, and older Netflix titles 24%.
- **Viewing is concentrated, but not in a handful of hits.** The 100 most-watched titles made up 19% of hours in the latest report. The top 10% of titles made up 68%.
- **Launches fade fast, then level off.** January and July launches kept 18% of their hours in the next half for TV and 15% for film. TV titles two and a half years or older when a report began kept about 92% from one half to the next.
- **A new season revives the old ones.** Hours on earlier seasons rose to a median of 2.1 times the half before (95% CI 1.7 to 2.5). They went up in 84% of launches. Similar shows with no new season slipped to 0.7 times, and went up in 23% of cases. In the half before that, both groups had fallen by about the same amount.
- **That is a lot of viewing.** Compared with what similar shows did, earlier seasons gained an estimated 4.6 billion hours, about 49 for every 100 hours spent on the new seasons themselves (95% CI 42 to 56).
- **The lift is bigger after a longer wait, and short.** The median goes from 1.3 times when the last season was 6 to 12 months old to 2.9 times at 18 to 30 months. The "over 30 months" group reaches 4.0, but has only nine launches. In the half after the new season, the old ones are at 69% of where they started, against 49% for similar shows (81 launches could be followed that far).
- **What this can't show:** shows aren't renewed at random. They may have been gaining fans in ways the hours don't reveal, and new seasons come with their own advertising. Season numbers are read from titles, so shows with other naming are left out. The ones included cover 77% of TV hours with a premiere date.

**Recommendation:** Plan promotion around returning shows, not only around the launch itself. When a new season is due, feature the earlier seasons in the weeks around it, starting with shows whose last season is 18 months old or more. Count the extra back-catalog hours when judging whether a renewal paid off, since looking at the new season alone misses about a third of the viewing that came with it. Test the promotion first: feature earlier seasons for a random half of viewers and compare total hours, because this data can't separate the season's effect from the marketing around it.

## Skills practiced
DuckDB SQL (CTEs, self-joins, `QUALIFY`, `FILTER`, regular expressions) · data-quality checks · KPI tiles, dropdowns, a search box and click-to-drill-down in Altair · cohort decay · matched comparison · event study with a pre-trend check · cluster bootstrap · Excel formulas with openpyxl
