# 100 Days of Data

One new interactive data visualization every day for 100 days, built with **Python**, **pandas** and **[Vega-Altair](https://altair-viz.github.io/)**.

**[Browse the gallery →](https://bruhclient123.github.io/100-days-of-data/)** · **[Portfolio →](https://bruhclient123.github.io/)**

Each day explores a different dataset and practices a different chart technique: layered and faceted charts, linked brushing, density transforms, small multiples, and more. Every chart is interactive, so you can hover for details or click and drag to filter.

## Progress

<!-- PROGRESS:START -->
**15 / 100 days complete**

| Day | Date | Project | Chart type | Live |
|---|---|---|---|---|
| 015 | 2026-12-17 | [Arsenal's Bogey Teams: Who Has Arsenal Struggled Against in the Premier League?](days/day-015) | Animated force-directed beeswarm + linked head-to-head results strip + rolling-window lines (D3 + Plot) | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-015/chart.html) |
| 014 | 2026-12-16 | [Uber in New York, 2014: Was It Just a Manhattan Thing?](days/day-014) | Gridded pickup map (lon/lat squares on TopoJSON) + linked hourly share lines + indexed growth lines | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-014/chart.html) |
| 013 | 2026-12-15 | [NFL Scorigami: Are Brand-New Final Scores Running Out?](days/day-013) | Animated score grid (Scorigami) + linked new-scores-per-season bars + score history strip (D3 + Plot) | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-013/chart.html) |
| 012 | 2026-12-14 | [Life Expectancy Since 1950: The Gap Closed at Birth, but Widened at 65](days/day-012) | Ridgeline (faceted density) + linked strip plot + country history | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-012/chart.html) |
| 011 | 2026-12-13 | [Arsenal Women's Passing Network: Who Holds the Team Together?](days/day-011) | Animated passing network with flowing passes + linked involvement bars + match strip (D3 + Plot) | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-011/chart.html) |
| 010 | 2026-12-12 | [NYC's Air Got Cleaner Everywhere. Did the Dirtiest Neighborhoods Catch Up?](days/day-010) | Dumbbell chart + linked NYC choropleth + trend lines | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-010/chart.html) |
| 009 | 2026-12-11 | [Home Advantage: Where Is It Hardest to Win Away in International Football?](days/day-009) | Animated world choropleth + spinning globe + linked home-vs-away scatter (D3 + Plot) | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-009/chart.html) |
| 008 | 2026-12-10 | [Richer and Cleaner? Who Cut CO2 While Their Economy Grew](days/day-008) | Connected scatter (log–log paths) + linked change scatter | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-008/chart.html) |
| 007 | 2026-12-09 | [The Invincibles' Shot Map: Where Did Arsenal's Goals Come From?](days/day-007) | Animated pitch shot map + linked xG scatter + match strip (D3 + Plot) | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-007/chart.html) |
| 006 | 2026-12-08 | [Leaving NYC: When Is the Worst Time to Fly Out?](days/day-006) | Month × hour heatmap + linked airline ranking | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-006/chart.html) |
| 005 | 2026-12-07 | [NBA Dynasties: Who Was the Best Team, Week by Week?](days/day-005) | Animated Elo bar chart race + No. 1 timeline + linked history (D3 + Plot) | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-005/chart.html) |
| 004 | 2026-12-06 | [Who Greened Their Grid? Renewable Electricity, 2000–2024](days/day-004) | World choropleth + linked movers bar + trend lines | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-004/chart.html) |
| 003 | 2026-12-05 | [Arsenal's Title Races: Where Did Each One Slip Away?](days/day-003) | Animated points race + linked gap chart (D3 + Plot) | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-003/chart.html) |
| 002 | 2026-12-04 | [Minnesota Barley: Did Morris Get Its Years Backwards?](days/day-002) | Faceted slopegraphs (small multiples) | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-002/chart.html) |
| 001 | 2026-12-03 | [Seattle Weather: Is It Really Always Raining?](days/day-001) | Linked scatter + bar (brushing) | [open ↗](https://bruhclient123.github.io/100-days-of-data/days/day-001/chart.html) |
<!-- PROGRESS:END -->

## How each day is organized

```
days/day-001/
├── chart.py     # the full code: load → transform → encode
├── chart.html   # interactive chart (open in a browser)
├── chart.png    # static preview
├── meta.json    # title, dataset, chart type, skills practiced
└── README.md    # what the chart shows and what I took away from it
```

All charts share one dark theme (`theme.py`). `publish.py` saves each day and rebuilds `days.json`, which feeds the gallery on my portfolio.

## Run it yourself

```bash
pip install -r requirements.txt
python days/day-001/chart.py
```

## About

I'm **Elhadji Keita**, a Computer Science student at CUNY Hunter College (class of 2027) and a CUNY Tech Prep Data Science Fellow. This series is a daily practice log for data visualization.

> Daily entries are generated with AI assistance and committed automatically. I review each one to study the techniques it uses.
