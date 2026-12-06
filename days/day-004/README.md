# Day 004: Who Greened Their Grid? Renewable Electricity, 2000–2024

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-004/chart.html)**

![Day 4 chart](chart.png)

## The question
Since 2000, which countries have moved their electricity to renewables the fastest, and did any go the other way?

## Data
The [Our World in Data energy dataset](https://github.com/owid/energy-data) (`owid-energy-data.csv`) has a yearly `renewables_share_elec` for every country: the percent of electricity generated from hydro, wind, solar, bioenergy and other renewables. `chart.py` keeps 2000–2024 (2024 is the last year with near-complete coverage, 195 countries plus the world total). It computes each country's change since 2000 and flags countries that generated at least 10 TWh in 2024, so tiny grids don't top the rankings. Then it maps ISO3 codes to ISO numeric ids with `pycountry` so they join to the [world-atlas](https://github.com/topojson/world-atlas) 110m TopoJSON. Both files are saved in this folder (`data.csv`, `countries-110m.topo.json`).

## How it works
- **World choropleth:** `mark_geoshape` with an Equal Earth projection. The chart starts from the tabular data, filters to the slider's year, and uses `transform_lookup` to pull each country's geometry out of the TopoJSON by id. A grey base layer draws countries with no data.
- **Year slider:** an `alt.param` bound to a range input drives every view: the map recolors, the movers chart re-ranks, and a rule moves across the trend chart.
- **Biggest movers:** two `transform_window` ranks (ascending and descending by change) keep the top 8 gainers and top 6 decliners for the selected year among ≥10 TWh producers.
- **Linked selection:** one `selection_point` on `country` is attached to both the map and the bars. Clicking either outlines the country and plots its full 2000–2024 line against the dashed world average. Shift-click to compare several countries.
- One dataset is shared by all views, so the page embeds the data only once.

## Takeaways
- **The world barely moved for a decade, then sped up.** Renewables were 18.7% of global electricity in 2000 and 19.7% in 2010, only +1.0 point. By 2024 they reached 31.9%, another +12.2 points.
- **Denmark gained the most:** from 15.5% to 89.2% (+73.7 pts), with total generation about flat at roughly 35 TWh. Next came Portugal (29.8% → 85.2%, +55.4), Germany (6.2% → 58.6%, +52.4) and Kenya (40.4% → 91.5%, +51.1).
- **The UK went from 2.6% to 50.6% (+48.0 pts).** It first beat the world average in 2015.
- **Some countries went backwards.** Of the 108 big producers, 78 gained and 24 lost share. Ghana fell from 91.4% to 36.2% (−55.1 pts), the Philippines from 42.9% to 20.5% and Peru from 82.0% to 60.1%. In all three, total generation roughly tripled over the period (e.g. Ghana 7.2 → 24.3 TWh), so renewables didn't keep up with demand growth.
- Hydro-heavy grids such as Norway (99.7% → 98.6%) and Brazil (89.5% → 87.3%) were already green in 2000, so they barely show up as movers.

## Skills practiced
Geoshape choropleth · TopoJSON lookup join · Equal Earth projection · range-slider parameter · window rank transform · one point selection shared across views · layered linked trend chart
