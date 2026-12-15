# Day 013: NFL Scorigami, Are Brand-New Final Scores Running Out?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-013/chart.html)**

![Day 13 chart](chart.png)

## The question
"Scorigami" is a final score that has never happened before in NFL history. After more than a century of games, has the league run out of new scores, or do they still turn up?

## Data
`build.py` joins two public game files:
- [FiveThirtyEight's NFL Elo games](https://github.com/fivethirtyeight/nfl-elo-game) for 1920–1998. It includes the AFL's 1960–69 games.
- [nflverse games](https://github.com/nflverse/nfldata) from 1999 to the latest finished game (December 14, 2026). The two sources overlap for 1999–2020, and every one of those final scores matches.

That's 18,442 regular-season and playoff games. Each one is reduced to a final score (winner's points, loser's points; ties count too), and each score keeps the list of seasons it happened in plus its first and most recent game. The result, 1,103 distinct scores, is saved as `data.json` (202 KB) and embedded in the page. Teams are shown with the franchise codes the sources use, so 1940s Rams games appear as LAR.

## How it works
The sixth **JavaScript day**: an Observable-style page built with **D3** and **Observable Plot**.
- **Scorigami board (D3):** one square per possible score, winner's points across (0–73) and loser's points down (0–51). Squares light up once a score has happened, colored on a log scale by how many times it has happened. A toggle re-colors the board by the season each score first appeared, with a color transition.
- **Play / scrub:** Play steps through every season from 1920 to 2026 and the board fills in. Scores that are brand new in the current season get an amber ring that drops in and shrinks onto the square.
- **d3.zoom fly-to:** scroll or pinch to zoom, drag to pan. "Fly to the crowded corner" glides into the common low scores, clicking a square flies in on it, and double-click or Reset flies back out.
- **Selected score (Plot):** clicking a square shows its first and most recent game and a `Plot.rectY` timeline of how many games ended that way each season, with a tick at its first season.
- **Linked bars (Plot):** the bottom chart shows the share of each season's games that ended in a new score, with a 10-season average line. Hovering a bar (`Plot.pointerX`) dims every square except the scores that season added. Clicking a bar jumps the board to that season.

## Takeaways
- **New scores got rare, but they never stopped.** In the 1920s, 21.9% of games ended in a never-before-seen score. By the 1970s it was 4.3%. In every decade since the 1980s it has stayed between 2.6% and 3.4%, about one game in 35.
- **The 2026 season is running a little hot.** Through December 14 it has produced 8 new scores in 208 games (3.8%), most recently LAC 41–18 LV on December 13. Over the last 10 seasons there were 72 new scores in 2,702 games.
- **20–17 is the NFL's most common final score.** It has happened 306 times, 1.7% of all games, ahead of 27–24 (249), 23–20 (218), 17–14 (202) and 24–17 (182). It first happened on October 15, 1944.
- **The board has a long tail.** 263 of the 1,103 scores have happened exactly once. Even below 41 points there are still 134 empty squares (not counting impossible 1-point scores), including low ones like 4–0 and 5–2.
- **The late 1990s had a burst.** The highest post-1980 rates were 1995 and 1998 (15 new scores each, 6.0% of games), then 1996 (5.6%). The lowest was 1992, with a single new score in 235 games.

## Skills practiced
Scorigami grid drawn with D3 · log and sequential color scales with `Plot.legend` · color transitions on a toggle · play/scrub through 107 seasons · entering ring animations · `d3.zoom` fly-to · linked hover between Observable Plot (`rectY`, `line`, `pointerX`, `tip`, `plot.value`) and the D3 board
