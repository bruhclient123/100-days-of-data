# Day 011: Arsenal Women's Passing Network, Who Holds the Team Together?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-011/chart.html)**

![Day 11 chart](chart.png)

## The question
Every team has a player the ball keeps going through. For Arsenal Women, who was that player, did it change from season to season, and which pairs of players linked up the most?

## Data
[StatsBomb open data](https://github.com/statsbomb/open-data) has full event data for the FA Women's Super League (competition 37). `build.py` downloads every Arsenal match StatsBomb has published: 20 from 2018–19, 15 from 2019–20, 22 from 2020–21 and 22 from 2023–24, so 79 in total (the first two seasons are partial). It keeps all 48,708 Arsenal passes with passer, recipient, start and end location and whether the pass was completed, and uses the lineups for minutes played, starting position and nicknames ("Lotte Wubben-Moy", "Steph Catley"). For each season and each match it builds a network:
- **Node position:** the average spot where the player passed or received a completed pass. StatsBomb coordinates always have the team attacking left to right.
- **Involvement:** completed passes she played plus completed passes she received, divided by all of Arsenal's completed passes between teammates in that season or match.
- **Links:** completed passes between two players, counted in both directions.

A season network only includes players with at least 450 minutes that season. The cleaned networks are saved as `data.json` and embedded in the page.

## How it works
The fifth **JavaScript day**: an Observable-style page built with **D3** and **Observable Plot**.
- **Passing network (D3):** a full pitch drawn from StatsBomb's 120 × 80 coordinates. Circles are sized by involvement and colored by position (goalkeeper, defender, midfielder, forward). Red links get wider and brighter with more passes. A `d3.forceCollide` pass nudges overlapping circles apart so the names stay readable.
- **Flowing passes:** a `requestAnimationFrame` loop moves white dots along every link, from passer to receiver. Busier links carry more dots, and each direction runs on its own side of the link, so you can see who mostly feeds whom.
- **Keyed transitions:** switching season or match glides every player to her new average position, links and players that are no longer there fade out, and newcomers grow in. Play steps through the season one match at a time, and the slider scrubs to any match.
- **d3.zoom fly-to:** clicking a player flies the camera in on her and her passing partners. Scroll or pinch to zoom, drag to pan, and double-click (or Reset zoom) to fly back out.
- **Linked views:** hovering a player, a link or a bar in the **involvement chart** (`Plot.barX`) lights up her connections on the pitch and her line in **The hub, season by season** (`Plot.line`). The **match strip** (`Plot.barY` + `Plot.tip` + `Plot.pointerX`) shows completed passes in all 79 matches colored by result; clicking a bar loads that match's network.

## Takeaways
- **Leah Williamson was the hub for three seasons in a row.** She was involved in 22.5% of Arsenal's completed passes in 2018–19, 23.9% in 2019–20 and 25.0% in 2020–21, more than anyone else each time. Across those three seasons she was the most involved player in 22 of the 54 matches she played.
- **In 2023–24 the hub moved to Lotte Wubben-Moy.** She was involved in 22.7% of completed passes and was the most involved player in 11 of the 22 matches. Williamson played 9 matches (690 minutes) that season and her share fell to 11.9%. Wubben-Moy was already growing into the role in 2020–21, at 14.9%, and her 41.2% share in the 1–2 home loss to Manchester City in February 2021 is the highest for any player in a single match.
- **The busiest partnership changed every season:** Williamson ↔ Louise Quinn (436 passes) in 2018–19, Jennifer Beattie ↔ Katie McCabe (324) in 2019–20, McCabe ↔ Lia Wälti (307) in 2020–21 and Wubben-Moy ↔ Steph Catley (310) in 2023–24. Each of those links includes at least one defender.
- **Arsenal passed more in wins.** They won 61 of the 79 matches, drew 5 and lost 13. In wins they averaged 529 completed passes, against 441 in draws and 431 in losses.
- **Passing a lot isn't the only way to win.** The most completed passes in one match was 847 in a 5–0 home win over Bristol City in April 2024. The fewest was 243, in a 2–0 home win over Manchester United in March 2021.

## Skills practiced
Passing network on a D3-drawn pitch · `requestAnimationFrame` particles along links · keyed enter/update/exit transitions · `d3.forceCollide` label de-overlap · `d3.zoom` fly-to · play/scrub controls · linked hover across D3 and Observable Plot (`barX`, `barY`, `line`, `tip`, `pointerX`, `plot.value`)
