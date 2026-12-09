# Day 007: The Invincibles' Shot Map, Where Did Arsenal's Goals Come From?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-007/chart.html)**

![Day 7 chart](chart.png)

## The question
Arsenal went the whole 2003–04 Premier League season unbeaten (26 wins, 12 draws). Was that built on creating better chances than everyone else, or on finishing them better than expected? Where on the pitch did the goals actually come from?

## Data
[StatsBomb open data](https://github.com/statsbomb/open-data) has full event data for all 38 Arsenal league matches of 2003–04 (competition 2, season 44). `build.py` downloads the match list, the events and the lineups for every game, keeps every **shot** by both sides (location, end location, minute, body part, shot type, outcome and StatsBomb's **xG**), and uses lineup nicknames for player names ("Gilberto Silva" instead of "Gilberto Aparecido da Silva"). That gives 544 Arsenal shots and 385 opponent shots. Own goals aren't shots, so they're counted separately (4 for Arsenal, 1 against). The cleaned data is saved as `data.json` and embedded in the page.

## How it works
The third **JavaScript day**: an Observable-style page built with **D3** and **Observable Plot**.
- **Pitch shot map (D3):** a half pitch drawn from StatsBomb's 120 × 80 coordinates, attacking upward. Every shot is a circle sized by xG (`d3.scaleSqrt`). Goals are filled red, saved shots cyan, misses grey and blocks slate.
- **Season replay:** Play steps through the 38 matches in date order. For each new match, a line draws from where the shot was taken to where it ended up, then the circle pops in with an `easeBackOut` transition. Goal lines stay on the pitch as faint red streaks. A slider scrubs to any matchweek.
- **d3.zoom fly-to:** scroll or pinch to zoom and drag to pan, or press **Penalty box** for an animated `zoom.transform` transition into the box. Circle radii and stroke widths are counter-scaled so they stay readable when zoomed.
- **Controls:** switch between Arsenal's shots and the shots Arsenal *faced*, filter to one player (or one opponent), and show all shots, shots on target or goals only.
- **Linked scatter (D3):** goals against xG for each player (or each opponent in "faced" mode), with a dashed goals = xG line. Dots glide to new positions as the season plays. Hovering a dot highlights that player's shots on the pitch, hovering a shot highlights its player, and clicking a dot filters everything to him.
- **Match strip (Observable Plot):** `Plot.barY` with xG created (red, up) and conceded (grey, down) for every match, dots for actual goals, and a `Plot.tip` + `Plot.pointerX` tooltip. Clicking a match jumps the replay there. It follows the player filter too.

## Takeaways
- **Arsenal created twice as much as they allowed.** Their 544 shots were worth 60.9 xG (1.60 a game). Opponents took 385 shots worth 30.9 xG (0.81 a game). Arsenal had the lower xG in only 7 of 38 matches, all but one of them away from home (0–0 at Manchester United: 0.21 vs 1.06).
- **They also finished better than expected.** 69 goals came from shots against 60.9 xG, +8.1. Arsenal converted 12.7% of their shots, and opponents converted 6.5% (25 goals from 385 shots).
- **Thierry Henry scored 30 from 23.9 xG**, on 194 shots. Without penalties it was 23 goals from 18.4 xG. **Robert Pirès beat his xG by the most:** 14 goals from 7.0 xG.
- **Almost all of the goals came from inside the box.** 59 of the 69 goals (86%) were scored inside the penalty area, and 10 inside the six-yard box. Shots from outside the box made up 260 of the 544 shots but produced only 10 goals (8.97 xG).
- All 7 penalties were scored. 4 goals were headers and 4 came straight from free kicks.
- **The best attacking game was the 5–0 against Leeds in April**, at 3.59 xG. The draws were mixed: Arsenal out-created Fulham 2.18 to 0.33 and Newcastle 1.37 to 0.45 but drew 0–0 both times, while at Charlton (0.32 vs 1.09) and Manchester United they were lucky to take a point.

## Skills practiced
Shot map on a D3-drawn pitch · expected goals (xG) · enter transitions with drawn trajectories · `d3.zoom` fly-to with counter-scaled marks · play/scrub controls · linked hover and click across views · Observable Plot (`barY`, `dot`, `tip`, `pointerX`, `plot.value`)
