# Day 014: Uber in New York, 2014: Was It Just a Manhattan Thing?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-014/chart.html)**

![Day 14 chart](chart.png)

## The question
In 2014 Uber was still new in New York. Was it only a Manhattan service, or were people already using it in Brooklyn, Queens and the Bronx? Did that change with the time of day, and was it changing as the year went on?

## Data
[Uber pickups in New York City, April–September 2014](https://github.com/fivethirtyeight/uber-tlc-foil-response), which FiveThirtyEight got from the NYC Taxi & Limousine Commission with a Freedom of Information Law request. It has 4,534,327 pickups, each with a time, latitude and longitude (no drop-offs or fares). Boroughs come from the [NYC community district boundaries](https://github.com/nycehs/NYC_geography) (`CD.topo.json`), the same file as Day 010.

`chart.py` downloads the six monthly CSVs, decodes the TopoJSON into shapely polygons and assigns every distinct pickup location to a borough with a point-in-polygon test (`STRtree.query(..., predicate="within")`). Pickups in boxes drawn around JFK and LaGuardia count as "Airports" instead of Queens, and pickups outside every district count as "Outside NYC". It then saves four small tables: `data.csv` (average pickups per day for each ~840 m grid cell, hour, and weekday/weekend), `cells.csv` (each cell's center and main borough), `hourly.csv` and `monthly.csv`.

## How it works
- **Map (left):** a dark `mark_geoshape` basemap of the 71 community districts from inline TopoJSON, with a `mark_square` layer on top using `longitude`/`latitude` encodings, so both share the same Mercator projection. Each square is a grid cell of 0.01° longitude × 0.0076° latitude, which is roughly square at New York's latitude. Color is average pickups per day in the selected hour on a log scale, because Midtown has thousands of times more pickups than the outer edges.
- **Line chart (top right):** the share of NYC pickups outside Manhattan for each hour, one line for weekdays and one for weekends. Clicking a point sets a `selection_point` on `hour`, and the map filters to that hour with `transform_filter(hour)`. A dashed rule marks the selected hour.
- **Radio buttons:** a `days` parameter (Weekdays/Weekends) is used inside filter expressions for the map and the readout, and it fades the other line.
- **Readout (above the map):** a `mark_text` row driven by the same selection and parameter, e.g. "5 AM on weekends: 244 NYC pickups a day, 40% of them outside Manhattan".
- **Growth chart (bottom right):** monthly pickups for each area indexed to April = 100. Its legend is bound to a `selection_point` on `area`, and the map uses the same selection to fade every other borough's cells.
- **Keeping it small:** the 23,470 hourly map rows only carry a cell id. Coordinates and borough are joined in the browser with `transform_lookup`.

## Takeaways
- **Mostly Manhattan.** Of the 4,411,229 pickups inside the city, 78.0% were in Manhattan. Brooklyn was next, with 11.5% of weekday pickups and 19.4% of weekend pickups.
- **Weekends reached further.** 19.5% of weekday NYC pickups were outside Manhattan, compared with 29.5% on weekends. Weekend midnights were busy too: 1,118 pickups a day in the 12 AM hour on weekends, against 315 on weekdays.
- **The evening rush was the most Manhattan-heavy time.** On weekdays the busiest hour was 5 PM (1,961 pickups a day), and that was also when the outer-borough share was lowest (14.0%). The share was highest in the early morning: 32.7% at 4 AM on weekdays and 39.5% at 5 AM on weekends, when the map shows activity spreading out and the airports lighting up.
- **The outer boroughs were growing faster.** NYC pickups grew 1.81× from April to September. Manhattan grew 1.68×, Brooklyn 2.37×, the Bronx 2.87× and Queens (outside the airports) 3.50×. Manhattan actually dipped from July (601,851) to August (594,135) while every other area kept rising. The share of NYC pickups outside Manhattan went from 17.7% in April to 23.9% in September.
- **Caveats.** 123,098 pickups fell outside every district (New Jersey, Long Island, Westchester, or piers and shorelines just past the boundary lines) and are left out of the NYC shares. Staten Island had only 1,034 pickups, so it is left off the growth chart. The airport boxes are approximate.

## What it means
In 2014 Uber in New York was mostly a Manhattan service, especially at the evening rush. But it was spreading. Weekend and early-morning riders were already using it across the river, and Brooklyn, Queens and the Bronx were growing faster than Manhattan every month. My guess, which this data can't test (it has no taxi trips to compare with), is that Uber was filling a gap in the neighborhoods where it was hardest to hail a cab on the street.

## Skills practiced
`longitude`/`latitude` encoding on a geoshape basemap · binned point map · log color scale · point-in-polygon with shapely · click selection driving a map filter · radio parameter in filter expressions · legend-bound selection across views · `transform_lookup` · indexed growth lines · text readout from a selection
