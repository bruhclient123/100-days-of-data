# Day 001: Seattle Weather, Is It Really Always Raining?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-001/chart.html)**

![Day 1 chart](chart.png)

## The question
Seattle has a reputation for rain. How often does it actually rain, and does that change over the year?

## Data
`seattle_weather` from `vega_datasets` has 1,461 days (2012–2015) with daily high and low temperatures, precipitation, wind, and a weather label (sun, fog, drizzle, rain, snow).

## How it works
- **Top chart:** every day plotted by day of the year against its high temperature. Point size shows precipitation and color shows the weather type.
- **Interval brush:** dragging across the x-axis selects part of the year with `alt.selection_interval(encodings=["x"])`.
- **Bottom chart:** a bar chart of weather counts with `transform_filter(brush)`, so it recounts only the selected days.
- **Legend binding:** clicking a weather type in the legend fades out everything else.

## Takeaways
- "Sun" is the most common label overall, with 714 of 1,461 days. Only 259 days are labeled "rain", but some precipitation fell on about 43% of days. Many wet days are labeled fog or drizzle, so the label alone undercounts how wet Seattle is.
- The seasons are what stand out. If you brush July and August, roughly 3 in 4 days are sunny. If you brush December through February, sun drops to about a third of days, and rain and fog take over.
- The biggest precipitation days, shown as the largest points, fall between September and April. None of the top 10 is in summer.

## Skills practiced
Interval selections · linked views · legend-bound selections · `vconcat` · size encoding
