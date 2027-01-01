# Day 032: One Search Group Clicks Almost Four Times as Often. Better Search, or a Broken Log?

**[Open the interactive dashboard ↗](https://bruhclient123.github.io/100-days-of-data/days/day-032/chart.html)**

![Day 32 dashboard](chart.png)

## The question
A product team logs searches for two groups of sessions. In group A, 67% of sessions include a click on a result. In group B, 17% do. A product manager asks: is A the better search, and should everyone get it? If not, what does the log say we should fix?

## Data
[Search event log from the Wikimedia Foundation's Discovery team](https://github.com/wikimedia-research/Discovery-Hiring-Analyst-2016), published as an open analysis exercise. These are real, anonymous events from a random sample of desktop sessions, March 1 to 8, 2016 (UTC). Each row is a search, a click on a result, or a "still here" check-in while a page is open. I found no license file in the repository, so only aggregated tables are saved in this folder.

The publisher doesn't say what differs between the two groups or how each was sampled. The explanations below are my reading of the log.

**Data-quality check** (400,165 rows, 68,028 sessions)

| Issue | Count | What I did |
|---|---|---|
| Timestamps saved in scientific notation (`2.0160303e+13`) | 4 | Converted through a number. Each one is exactly midnight, so nothing is lost |
| Duplicate event IDs | 0 | None found |
| Sessions in both groups | 0 | None found |
| Sessions that don't start with a search | 95 | Left out, which leaves 67,933 |
| Clicks with no result position | 6,028 | Kept. All but 3 happen by 20:23:03 on March 3 (see below) |
| Clicked positions above 100 | 131 | Kept: position isn't used in the main comparison |
| Sessions with 50 or more searches, possibly automated | 30 | Kept: each session counts once |
| Last day is cut off at 20:24 | March 8 | Kept, and noted |

## How it works
- **SQL first:** DuckDB turns raw events into one row per session: the number of steps (searches and clicks), the first and second step, whether anyone clicked, and how long the first clicked page stayed open. pandas recomputes the headline counts as a check.
- **The audit:** session lengths show who is missing from each group, and the daily chart shows when the log's own behavior changed.
- **Fairer yardsticks:** the same two groups compared four ways, with 95% intervals for the difference between two proportions.
- **The funnel:** built only from group B, since group A has no one-search sessions. It opens on March 4 to 8, after the log settled.
- **`app.py`:** the Dash version adds two sliders: how many missing sessions would erase A's lead, and what fixing empty searches could be worth. Run `python days/day-032/app.py`.

The core of the query that builds the sessions, and the check that exposes the problem:

```sql
WITH steps AS (
  SELECT *, row_number() OVER s AS step, lead(action) OVER s AS next_action
  FROM events
  WHERE action <> 'checkin'
  WINDOW s AS (PARTITION BY session_id ORDER BY ts, action = 'visitPage', uuid)
),
sessions AS (
  SELECT session_id, any_value(grp) AS grp, count(*) AS steps,
         arg_min(action, step)      AS first_action,
         arg_min(next_action, step) AS second_action,
         bool_or(action = 'visitPage') AS clicked
  FROM steps
  GROUP BY session_id
)
SELECT grp,
       avg(clicked::INT)                        AS clickthrough,       -- A 0.669, B 0.174
       count(*) FILTER (steps = 1)              AS one_search_only,    -- A 0,     B 27,606
       avg(clicked::INT) FILTER (steps > 1)     AS clickthrough_fair   -- A 0.669, B 0.612
FROM sessions
WHERE first_action = 'searchResultPage'
GROUP BY grp
```

## Takeaways
- **The headline gap isn't real evidence.** A's clickthrough is 66.9% against 17.4% for B, 3.9 times as high. But 72% of B's sessions are one search and nothing more, and A has none of those in 29,405 sessions. People who gave up, or found their answer on the results page, are missing from A.
- **On equal terms, the lead mostly disappears.** Among sessions with a second step, A is ahead by 5.7 points (95% CI 4.6 to 6.8) instead of 49.6.
- **Then it reverses.** A click is the second step in 55% of B's sessions and 41% of A's, so B leads by 14.6 points. The first clicked page is still open after 30 seconds for 68% of B's clickers and 59% of A's.
- **The gap is fragile.** If 74% of A's sessions are missing, its lead is gone. B's one-search share is 72%. At that share A's clickthrough would be 19.0%, and across B's daily range it would land between 16.9% and 20.8%, on both sides of B's 17.4%.
- **The groups also differ after the click.** 49% of A's clickers have a later search or click in the log, against 2% of B's. B seems to stop recording.
- **The log changed mid-week.** Until the evening of March 3, 30% to 36% of A's daily clicks had no result position. After that, almost none did. B's clickthrough then moved from 13.8% on the first Tuesday to 18.4% on the next, a 4.6-point rise (95% CI 3.2 to 6.1) that lines up with the log change, so I wouldn't credit it to the product.
- **What B can show:** from March 4 to 8, 18% of first searches returned nothing, and 83% of those sessions stop there. Clicks come more often as results grow: 12% of sessions click right after a first search with 1 to 4 results, and 25% with 20 or more.
- **Fixing empty searches helps, but it isn't the biggest leak.** If half of them clicked like searches with 1 to 4 results, clickthrough would rise from 19.3% to about 20.3%. Meanwhile 77% of sessions that saw results never clicked. This is a what-if, not a tested effect: people whose searches return nothing may be looking for things that don't exist.
- **What this can't show:** whether the search was useful. A session with no click may have been answered by the results page, and there are no user IDs, so one person can appear in several sessions.

**Recommendation:** Don't roll out group A on this evidence. First fix the logging so both groups record one-search sessions and keep recording after a click, then run an A/A test, where both groups get the same search and should score the same. After that, rerun the comparison with about 24,900 sessions per group, enough to find a 1-point lift with 80% power (five to six days at B's volume, so plan on a full week). Add an automatic check that alerts when one-search share or blank positions jump. While that runs, look into the 18% of first searches that return nothing, since that rate held steady through the log change.

## Skills practiced
DuckDB SQL (CTEs, `ROW_NUMBER`, `LEAD`, `QUALIFY`, `FILTER`, `arg_min`, `string_agg`) · turning event logs into sessions · funnel analysis · product metrics · survivorship bias · detecting a tracking change · confidence intervals for two proportions · break-even analysis · sample size and power · KPI tiles, `go.Funnel` and `updatemenus` in Plotly · Dash callbacks
