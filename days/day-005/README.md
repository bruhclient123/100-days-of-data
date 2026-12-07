# Day 005: NBA Dynasties, Who Was the Best Team Week by Week?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-005/chart.html)**

![Day 5 chart](chart.png)

## The question
Every NBA fan argues about the greatest dynasty. If you rate every franchise after every game, which club actually spent the most time as the best team in basketball, and how often did the best team go on to win the title?

## Data
[FiveThirtyEight's NBA Elo file](https://github.com/fivethirtyeight/data/tree/master/nba-elo) (`nbaallelo.csv`) has every game from 1946–47 to 2014–15 with both teams' Elo ratings before and after the game. `build.py` keeps NBA games only (no ABA) and builds a **weekly snapshot**: for each season, starting on opening day and every 7 days until the last playoff game, each franchise's rating after its most recent game (or its preseason rating if it hasn't played yet). That's 2,134 in-season weeks across 69 seasons and 45 franchises. The champion is the winner of each season's last playoff game. The cleaned snapshots are saved as `data.json` and embedded in the page.

## How it works
The second **JavaScript day**: an Observable-style page built with **D3** and **Observable Plot**.
- **Bar chart race (D3):** the top 12 franchises by Elo. A `requestAnimationFrame` loop moves a fractional week counter, ratings are interpolated between weeks, and each bar's y-position eases toward its new rank, so teams slide past each other. A keyed join (`.data(…, d => d.ti)`) keeps every bar tied to its franchise. Bars start at 1300 (a new franchise's rating) and a dashed line marks 1500, the league average. **★ champ** tags the team that went on to win that season.
- **Controls:** Play/Pause, a speed select, a week slider and a "Jump to" select. Jumping (or clicking the timeline) runs an eased `d3.timer` tween, so the race fast-forwards or rewinds to the target week instead of cutting.
- **Weeks at No. 1 board:** a cumulative leaderboard that updates as the race plays, using prefix sums so any week is instant.
- **"Who was No. 1?" timeline (Plot):** `Plot.cell` with one square per week (rows) and season (columns), colored by that week's top team. Weeks you haven't reached yet are faded and the current week is outlined. Hover for details, click to jump there.
- **Linked history (Plot):** click any bar to plot that franchise's full Elo history with `Plot.lineY` (one segment per season), gold dots for title wins and a `Plot.tip` + `Plot.pointerX` tooltip. A cursor line, placed with the plot's own `scale("x")`, follows the race.

## Takeaways
- **The Celtics were No. 1 for 436 of the 2,134 weeks (20.4%), more than anyone.** They also have the most titles in the data (17). The Lakers are next on both: 338 weeks and 16 titles. No one else has more than 206 weeks at the top.
- **The longest unbroken reign was Boston's 85 weeks**, from February 1963 to January 1966. Next are two Chicago runs: 72 weeks (December 1995 to January 1998) and 51 weeks (April 1991 to January 1993).
- **The highest rating ever was the Bulls' 1853, on June 9, 1996.** The 2014–15 Warriors finish the dataset at 1822, a full 101 points ahead of the No. 2 Spurs.
- **Each decade has its own color.** By season start year, the top team most often was the Celtics in the 1950s, 1960s and 1980s, the Bucks in the 1970s (81 weeks), the Bulls in the 1990s (160 weeks), and the Spurs in both the 2000s and the 2010–14 stretch.
- **Being the best team doesn't guarantee a ring.** The team rated No. 1 at the end of the regular season won the title in 35 of 69 seasons, about half. The Sixers spent 194 weeks at No. 1 for 3 titles, while the Heat won 3 titles with only 37 weeks on top.
- 27 different franchises were rated No. 1 for at least one week.

## Skills practiced
Bar chart race · `requestAnimationFrame` interpolation · keyed D3 joins · eased `d3.timer` "fly to" · play/speed/scrub controls · Observable Plot (`cell`, `lineY`, `dot`, `tip`, `pointerX`) · linked views
