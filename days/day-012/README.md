# Day 012: Life Expectancy Since 1950, The Gap Closed at Birth but Widened at 65

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-012/chart.html)**

![Day 12 chart](chart.png)

## The question
Almost every country lives longer than it did in 1950. But did the countries get closer together, or did the leaders pull further ahead? And is the answer the same for a newborn as for someone who has already reached 65?

## Data
[Life expectancy at different ages](https://github.com/rfordatascience/tidytuesday/tree/main/data/2023/2023-12-05) from TidyTuesday (2023-12-05), which repackages the UN World Population Prospects estimates published by Our World in Data. It covers 235 countries and territories every year from 1950 to 2021. For each one it gives the expected age at death for a newborn, and for someone who has already reached 10, 25, 45, 65 or 80. `chart.py` downloads the CSV, drops the regional aggregates (keeping the World row for reference), adds a continent with `pycountry_convert`, and saves the yearly values as `data.csv` (ages 0, 25, 45, 65 and 80) with names and continents in `countries.csv`.

## How it works
- **Radio buttons:** an `age` parameter picks which column to plot. A single `transform_calculate(v="datum['e' + age]")` feeds every panel, so the whole chart switches together.
- **Left, ridgelines:** one ridge per year (1950, 1960 … 2010, 2019, 2021). Each ridge is a `transform_density` grouped by year, drawn as an area and faceted by row with zero spacing. A white bar marks the middle 50% of countries (q1 to q3 via `transform_aggregate`), a dark tick marks the median, and a text layer prints the width of that middle 50%. A white triangle marks the selected country on every ridge.
- **Right top, strip plot:** every country in the slider year, grouped by continent, with a fixed random `yOffset` jitter so dots don't hop around when the year changes. The year comes from a range-slider parameter, and the panel title is an expression, so it reads e.g. "Every country in 1960, at age 65".
- **Right bottom, history:** the selected country (white) against the World estimate (dashed) and a grey band for the middle 50% of countries, with a dotted rule at the slider year.
- **Click selection:** a `selection_point` on the country code, defined on the strip plot, filters the triangles on the ridgelines and the line in the history panel. Double-click clears it. South Korea is selected to start.
- **Keeping it small:** the 17,000 yearly rows carry only a country code. Names, continents and jitter are joined in the browser with `transform_lookup`.

## Takeaways
- **At birth, countries converged.** The middle half of countries spanned 19.25 years in 1950 (40.0 to 59.25) and 10.7 years in 2019 (68.4 to 79.1). The median rose from 49.5 to 74.9, and the gap between the lowest and highest country shrank from 57.8 years (13.8 in North Korea to 71.6) to 33.6 years (52.9 in Nigeria to 86.5 in Monaco).
- **After 65, they spread out.** For people who had reached 65, the middle half of countries spanned just 1.6 years in 1950 (75.6 to 77.2) and 4.35 years in 2019 (79.0 to 83.35). Toggle to age 80 and it's the same story: 0.6 years in 1950, 2.6 in 2019. Where a 65-year-old lives makes more difference to how long they can expect to live than it did in 1950.
- **The reason is who gained.** The median country added 22.7 years of life expectancy at birth from 1950 to 2019, but only 4.9 years at 65. Gains at 65 were smallest in Africa (median +2.8 years) and largest in Europe (+6.1). Uganda gained 0.3 years and Zambia 0.9, while Singapore and South Korea each gained 13.7.
- **South Korea is the extreme case.** Its life expectancy at birth was 21.3 in 1950 and 83.7 in 2019, a 62.4-year rise, the largest of any country (North Korea is second at 59.4).
- **2021 broke the trend.** Life expectancy at birth was lower in 2021 than in 2019 in 183 of the 235 countries, and the middle-50% spread at 65 grew again to 4.8 years.

## What it means
"Everyone lives longer now" is true, but inequality between countries didn't disappear. It moved from whether you survive childhood to how long you live once you're old. The median country gained 22.7 years at birth from 1950 to 2019 but only 4.9 years at 65, so most of the progress came from more people surviving childhood and early adulthood, where countries that started far behind caught up. My interpretation, which this dataset can't test directly, is that surviving childhood depends on basics that spread around the world (vaccines, clean water, better nutrition), while living longer after 65 depends on expensive, ongoing care for chronic disease that richer health systems provide more of. One caveat: every country or territory counts once, so Monaco weighs the same as India in the percentiles.

The interactive page has the full written summary under the chart.

## Skills practiced
Ridgeline plot · `transform_density` · faceted layers · radio parameter inside `calculate` · range-slider parameter · jitter with `yOffset` · quantile aggregates (q1/q3) · click selection across views · expression titles · `transform_lookup`
