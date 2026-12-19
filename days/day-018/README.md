# Day 018: Strikeouts Outnumber Hits, How MLB's Game Changed (1901–2025)

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-018/chart.html)**

![Day 18 chart](chart.png)

## The question
Baseball fans say the modern game is all strikeouts and home runs. When did MLB batters start striking out more often than they got a hit, and which teams pushed it furthest?

## Data
The **Teams** table of the [Lahman Baseball Database](https://sabr.org/lahman-database/) (1871–2025, © SABR, CC BY-SA 3.0), downloaded from the unmodified CSV copy at [b-0303/lahman-2025-data](https://github.com/b-0303/lahman-2025-data). Each row is one team-season with games, runs, hits, home runs, strikeouts, walks, stolen bases, at-bats and attendance. `build.py` keeps the American and National League seasons from 1901 on: 2,706 team-seasons. The cleaned per-game rates are saved as `data.json` (329 KB) and embedded in the page.

## How it works
This is a **Dashboards & BI** day: a Tableau / Power BI-style page built with D3 and Observable Plot, with the data work done in **SQL (DuckDB)** inside `build.py`.

The key query builds team rates, league totals and the window-function columns in one pass:

```sql
WITH base AS (
    SELECT yearID AS y, lgID AS lg, teamIDBR AS team, franchID AS fr, name,
           G, COALESCE(Ghome, G / 2.0) AS ghome, R, H, HR, SO, BB, SB, AB,
           CASE WHEN yearID = 2020 THEN NULL ELSE attendance END AS attendance  -- 2020: no fans
    FROM teams
    WHERE yearID >= 1901 AND lgID IN ('AL', 'NL')
),
team_rates AS (
    SELECT y, lg, team, fr, name, G,
           R / G AS r, H / G AS h, HR / G AS hr, SO / G AS so, BB / G AS bb, SB / G AS sb,
           H / AB AS avg, SO / H AS kh, attendance / ghome AS att
    FROM base
),
league AS (                       -- MLB, AL and NL totals in one GROUP BY
    SELECT y, COALESCE(lg, 'MLB') AS lg, COUNT(*) AS teams,
           SUM(R) / SUM(G) AS r, SUM(H) / SUM(G) AS h, SUM(HR) / SUM(G) AS hr,
           SUM(SO) / SUM(G) AS so, SUM(BB) / SUM(G) AS bb, SUM(SB) / SUM(G) AS sb,
           SUM(H) / SUM(AB) AS avg, SUM(SO) / SUM(H) AS kh,
           SUM(attendance) / SUM(ghome) AS att
    FROM base
    GROUP BY GROUPING SETS ((y), (y, lg))
)
SELECT 'league' AS kind, y, lg, NULL AS team, NULL AS fr, NULL AS name, teams AS n,
       r, h, hr, so, bb, sb, avg, kh, att,
       so - LAG(so, 10) OVER (PARTITION BY lg ORDER BY y) AS so_d10,
       NULL::BIGINT AS so_rank
FROM league
UNION ALL
SELECT 'team', y, lg, team, fr, name, G, r, h, hr, so, bb, sb, avg, kh, att, NULL,
       RANK() OVER (PARTITION BY y ORDER BY so DESC) AS so_rank
FROM team_rates
ORDER BY kind, lg, y, team
```

League rates are `sum(stat) / sum(games)`, not an average of team rates, so a team with more games counts more. All rates are per team per game.

The page:
- **Global filters:** a season slider with a **Play** button (steps 1901 → 2025), an MLB / AL / NL toggle and a measure dropdown. Every panel listens to all three.
- **KPI tiles:** six headline numbers for the selected season and league, each with a change vs 10 seasons earlier and a D3 sparkline with a cursor. Values count up with a tween. Clicking a tile switches the measure for the whole dashboard. The pink tile is **strikeouts per hit**.
- **League trend (D3):** the selected measure from 1901 to 2025 for MLB, the AL and the NL (the filtered league is drawn bold). The axis and lines transition when the measure changes. Hover for all three values, click to jump to that season.
- **Strikeouts vs hits (Plot):** both lines with `Plot.areaY` shading where strikeouts are above hits, an annotation at the first crossing, and a `Plot.pointerX` tip.
- **Team ranking (D3):** every team's value for the season, sorted, with keyed enter/update/exit transitions so bars slide into their new rank during playback, plus a league-rate rule.
- **Drill-down (Plot):** click a team bar to open its franchise history against the MLB rate, with the team's rank that season and its franchise high.

## Takeaways
- **2018 was the crossover.** That season MLB teams averaged 8.48 strikeouts and 8.44 hits per game, the first season since 1901 with more strikeouts than hits. It has stayed that way in every season through 2025 (8.36 strikeouts vs 8.26 hits). The ratio peaked at 1.08 strikeouts per hit in 2020.
- **Strikeouts rose for a century; hits didn't.** In 1901 teams struck out 3.15 times a game and got 9.45 hits. Strikeouts set a new MLB record every season from 2008 to 2019, peaking at 8.81 per game in 2019, the same season home runs peaked (1.39 per game). Hits per game in 2025 (8.26) are lower than in 1901.
- **It spread team by team.** The first team since 1901 to strike out more often than it got a hit was the 2001 Milwaukee Brewers (8.64 vs 8.51). In 2009 no team did; in 2018 it was 15 of 30, in 2021 a record 25, and in 2025 it was 18.
- **2025's extremes:** the Los Angeles Angels struck out 10.04 times a game, the most in 2025 and third in the data behind the 2023 Minnesota Twins (10.21) and 2020 Tampa Bay Rays (10.13), against 7.46 hits (1.35 strikeouts per hit). The Kansas City Royals (6.77) and Toronto Blue Jays (6.78) struck out least, and Toronto got 9.02 hits a game.
- **Running came back.** Stolen bases jumped from 0.51 per game in 2022 to 0.72 in 2023, the highest rate since 1997, and stayed above 0.70 in 2024 and 2025.
- **Batting average is near its low.** The all-time low was .237 in 1968; 2025 finished at .245.

## Skills practiced
DuckDB SQL (CTEs, `GROUPING SETS`, `RANK()` and `LAG()` window functions) · BI dashboard layout with KPI tiles, sparklines and global filters · drill-down from league to season to franchise · keyed D3 bar transitions and a play/scrub control · tweened KPI values · linked views between D3 and Observable Plot (`areaY`, `line`, `pointerX`, `tip`)
