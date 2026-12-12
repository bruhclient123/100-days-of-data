# Day 010: NYC's Air Got Cleaner Everywhere. Did the Dirtiest Neighborhoods Catch Up?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-010/chart.html)**

![Day 10 chart](chart.png)

## The question
New York's air has improved a lot since 2009, but street-level pollution was never spread evenly. Did every neighborhood get cleaner, and did the most polluted districts close the gap with the cleanest ones, or did they just improve at the same rate?

## Data
The [NYC Community Air Survey](https://github.com/nychealth/EHDP-data), published through the NYC Environment & Health Data Portal (`nychealth/EHDP-data`). It models street-level pollution from a network of neighborhood monitors and averages it over each of the 59 community districts. `chart.py` pulls the annual means for four pollutants, 2009–2025: fine particles (PM2.5, indicator 2023 / measure 1425), nitrogen dioxide (2025 / 1431), black carbon (2024 / 1428) and nitric oxide (2028 / 1436), plus the citywide values. District shapes come from the [NYC community district TopoJSON](https://github.com/nycehs/NYC_geography) (`CD.topo.json`), joined on `GEOCODE`. The cleaned table is saved as `data.csv` and the shapes as `CD.topo.json`.

## How it works
- **Dropdown and slider:** a `pol` parameter (`binding_select`) picks the pollutant, and a `yr` parameter (`binding_range`) picks the year to compare with 2009. Every panel filters on both.
- **Left, dumbbell chart:** each district is a row with a hollow 2009 dot, a solid dot for the slider year (colored by borough) and a line between them. The data are reshaped with `transform_pivot` into `start` and `end` columns, and rows are sorted by the 2009 level.
- **Top right, map:** the same pivoted rows look up their geometry from the inline TopoJSON (`transform_lookup` with `as_="shape"`, drawn with `shape="shape:G"`), colored by % change since 2009. Parks and airports are drawn underneath in dark grey.
- **Bottom right, trend lines:** every district's yearly line in faint grey, the citywide line dashed, the clicked district in its borough color, and a dotted rule at the slider year.
- **Click selection:** a `selection_point` on the district code is shared by all three panels. Clicking a dumbbell or a district on the map highlights it everywhere; double-clicking clears it.

## Takeaways
- **Every district got cleaner on every pollutant.** All 59 districts had lower annual means in 2025 than in 2009 for PM2.5, NO2, black carbon and nitric oxide. Citywide, PM2.5 fell 40% (10.43 → 6.29 µg/m³), NO2 37%, black carbon 61% and nitric oxide 60%.
- **The dirtiest districts had the biggest drops, so the gap shrank.** Across districts, the 2009 level and the absolute drop are tightly linked (r = 0.89 for PM2.5, 0.99 for NO2). Midtown had the highest PM2.5 in 2009 and the biggest drop (16.09 → 9.71). The spread between the dirtiest and cleanest district fell from 7.3 to 4.0 µg/m³ for PM2.5 and from 32.2 to 14.8 ppb for NO2.
- **But the ranking barely changed.** Midtown is still the most polluted district for PM2.5, NO2 and black carbon in 2025. The NO2 rankings for 2009 and 2025 have a rank correlation of 0.98, and 8 of the 10 worst NO2 districts in 2009 were still in the worst 10 in 2025. Manhattan still averages the highest PM2.5 of the five boroughs (7.44 µg/m³ vs 5.82 on Staten Island).
- **Percentage cuts were more even than absolute ones.** Every district cut PM2.5 by between 32% (Greenwich Village and Soho) and 47% (Upper East Side), so the dirtiest district is still 1.7 times the cleanest (1.84 times in 2009).
- **Nitric oxide is the exception to the pattern.** Midtown's NO collapsed from 57.7 to 14.1 ppb, while Hunts Point and Longwood in the South Bronx only fell 26% (26.1 → 19.3 ppb). Hunts Point went from 27th of 59 in 2009 to the most NO-polluted district in 2025.

## Skills practiced
Dumbbell chart · dropdown parameter · range slider parameter · `transform_pivot` · geoshape lookup from inline TopoJSON · click selection shared across three views · sorting by a computed field · linked views
