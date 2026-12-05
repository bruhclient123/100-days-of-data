# Day 003: Arsenal's Title Races, Where Did Each One Slip Away?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-003/chart.html)**

![Day 3 chart](chart.png)

## The question
Arsenal went from 8th place to Premier League title challengers in a few seasons. In the years they came close, when exactly did the lead slip away? And in the season they won it, how comfortable was it really?

## Data
[openfootball/football.json](https://github.com/openfootball/football.json) has every Premier League result for seven seasons, 2019–20 to 2025–26 (`<season>/en.1.json`). That's 380 matches a season. `build.py` turns each match into two rows, one per team. Then it numbers each club's games 1–38 and computes running points, goal difference and league position after every game. The cleaned data is saved as `data.json` and embedded in the page.

## How it works
This is the first **JavaScript day**: an Observable-style page built with **D3** and **Observable Plot**, with no Altair.
- **Points race (D3):** one line per club, x = games played, y = running points. A `requestAnimationFrame` loop moves a fractional game counter forward, and points are interpolated between games, so lines glide instead of jumping. Arsenal is red, the three best other finishers are colored and the rest of the league is grey. Labels at the line heads are nudged apart so they don't overlap.
- **Controls:** season pills (an `Inputs.radio` stand-in), a Play/Pause button and a range slider that scrubs to any game. Switching seasons runs a D3 transition on the y-axis and then replays the race.
- **Hover:** `d3.pointer` finds the closest line at the hovered game and shows that match (result, opponent, date, points, position). The other lines fade out.
- **League table:** a keyed D3 join of 20 rows whose `top` changes with position, so clubs slide up and down as the race plays.
- **Linked margin chart (Plot):** `Plot.barY` of Arsenal's points minus the best other club's points after each game, with `Plot.tip` + `Plot.pointerX`. It redraws as the race moves. Clicking a bar jumps the whole page to that game.
- Positions and margins compare clubs after the same number of games, not on the same date, so games in hand don't skew the race.

## Takeaways
- **2022–23 is the one that got away.** Arsenal were ahead of every other club for 29 of 38 games and led by up to 8 points after game 18. Three straight draws (Liverpool, West Ham, Southampton, games 30–32) let Man City pass them, and a 4–1 loss at City in game 33 sealed it. City won 12 in a row, from their game 25 to game 36. Arsenal finished on 84 points, 5 behind.
- **2023–24 was lost by inches.** Arsenal led for only 5 games, but they took 25 points from their last 10 games and still finished 2nd on 89 points, 2 behind Man City's 91. That's Arsenal's best total of the seven seasons, and it didn't win the league.
- **2024–25** never had Arsenal ahead of the best rival at any point. They finished 2nd on 74, 10 points behind Liverpool.
- **2025–26 finally flipped it.** Arsenal were ahead of every other club after 31 of 38 games and finished champions on 85 points (26 W, 7 D, 5 L), 7 clear of Man City. The margin never dropped below zero after game 6.
- The climb in one line: 8th (56 pts) → 8th (61) → 5th (69) → 2nd (84) → 2nd (89) → 2nd (74) → 1st (85).

## Skills practiced
D3 joins and transitions · `requestAnimationFrame` animation · play/scrub controls · `d3.pointer` hover · keyed sliding table · Observable Plot (`barY`, `tip`, `pointerX`) · linked views
