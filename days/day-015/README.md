# Day 015: Arsenal's Bogey Teams, Who Has Arsenal Struggled Against in the Premier League?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-015/chart.html)**

![Day 15 chart](chart.png)

## The question
Every club has a "bogey team", the opponent it just can't beat. Across the whole Premier League era, which club has Arsenal found hardest to get points from, and has that bogey team stayed the same, or does it change from one era to the next?

## Data
`build.py` downloads every Premier League result since the league began in 1992–93:
- [footballcsv/england](https://github.com/footballcsv/england) for 1992–93 to 2009–10
- [openfootball/football.json](https://github.com/openfootball/football.json) from 2010–11 on. The 2026–27 file currently runs to September 19, 2026, which covers Arsenal's first 5 matches of this season.

Club names are cleaned so both sources agree ("Arsenal FC" → "Arsenal"). That leaves 1,309 Arsenal league matches against 50 different clubs. Each match keeps its season, date, opponent, venue and score. The result is saved as `data.json` (40 KB) and embedded in the page. Points use the Premier League system: 3 for a win, 1 for a draw.

## How it works
The seventh **JavaScript day**: an Observable-style page built with **D3** and **Observable Plot**.
- **Force-directed beeswarm (D3):** one bubble per opponent, placed at Arsenal's points per game against that club and sized by the number of meetings. A `d3.forceSimulation` with `forceX`, `forceY` and `forceCollide` keeps the bubbles packed without overlapping, so when the window changes they glide to their new spots, grow, shrink, or fade out. Colors run from coral (bad for Arsenal) through grey (Arsenal's average in those seasons) to green, with a `Plot.legend`.
- **Play / scrub and window toggle:** Play steps through 35 seasons, one per second. "Every season so far" builds up the record cumulatively. "Last 5 seasons" uses a rolling window, so you can see who the bogey team was *at the time*.
- **Selected club (Plot):** clicking a bubble shows the W/D/L record in the window and overall, an animated record bar, and a strip of every meeting (home on top, away below) colored by result, with the current window shaded and a `Plot.pointer` tooltip for each score.
- **Linked rolling lines (Plot):** the bottom chart tracks Arsenal's points per game over rolling 5-season windows against the five toughest opponents overall, plus whichever club you select. A strip along the top names the toughest opponent in each window. The red rule follows the slider, hovering a line point dims every other bubble, and clicking a line or a name selects that club.

## Takeaways
- **Liverpool are Arsenal's Premier League bogey team.** Across 68 meetings Arsenal have 18 wins, 24 draws and 26 losses, for 1.15 points per game. Against everyone, Arsenal average 1.90. Manchester United come next at 1.25 (22 W, 19 D, 27 L), then Manchester City (1.52), Chelsea (1.55) and Tottenham (1.63).
- **Anfield is the hard part.** Away at Liverpool, Arsenal have won 6 of 34 league games (0.85 points per game). At home against Liverpool it's 12 wins in 34 (1.44).
- **The bogey team keeps changing.** Using rolling 5-season windows, the toughest opponent (at least 6 meetings) was Liverpool for the windows ending 1997–98 to 2002–03, Manchester United for most windows from 2003–04 to 2015–16, Chelsea in 2016–17 and 2017–18, and Manchester City for every window since 2019–20.
- **Manchester City's low point was extreme.** Arsenal lost 12 league games in a row to City, from November 5, 2017 to April 26, 2023. In the window from 2017–18 to 2021–22, that was 0 points from 10 matches. Since then it's 2 wins, 3 draws and 3 losses in 8 meetings.
- **The old rivals got easier.** Since 2022–23, Arsenal are unbeaten against Tottenham (7 W, 1 D, goals 21–8) and Chelsea (6 W, 3 D, goals 18–7).

## Skills practiced
Beeswarm built with `d3.forceSimulation` (`forceX`, `forceY`, `forceCollide`) · keyed enter/update/exit with transitions · play/scrub through 35 seasons · cumulative vs rolling windows · piecewise color scale with `Plot.legend` · linked views between the D3 swarm and Observable Plot (`rect`, `line`, `pointer`, `tip`, `plot.value`)
