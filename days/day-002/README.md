# Day 002: Minnesota Barley, Did Morris Get Its Years Backwards?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-002/chart.html)**

![Day 2 chart](chart.png)

## The question
Barley yields across Minnesota dropped from 1931 to 1932. Did every farm follow that pattern, or does one site go the other way? This is the famous Morris anomaly that William Cleveland pointed out in the classic barley data.

## Data
`barley` from `vega_datasets` has 120 rows: yields in bushels per acre for 10 barley varieties grown at 6 Minnesota experiment stations, in 1931 and 1932.

## How it works
- **Slopegraphs:** each panel draws one line per variety from its 1931 yield to its 1932 yield. Color shows whether the yield rose or fell, which is computed with a pandas pivot and merged back onto the long data.
- **Small multiples:** `.facet(column="site")` puts one panel per farm on a shared y-axis, sorted by 1931 average yield.
- **Dropdown parameter:** `alt.param` bound to `alt.binding_select` highlights one variety in every panel and labels its 1932 yield. Everything else fades.
- **Hover selection:** a `selection_point` on `pointerover` thickens the line under the cursor, and the tooltip shows site, variety, yield and the year-over-year change.

## Takeaways
- Across all 60 site–variety pairs, the average yield fell from 37.1 to 31.8 bushels per acre. 48 of the 60 pairs went down.
- Morris is the exception. All 10 of its varieties rose in 1932, by 12.2 bushels per acre on average, and No. 475 gained the most, at +21.6.
- At the other five farms, 48 of 50 pairs fell. The only two that rose were Velvet at Grand Rapids (+9.2) and No. 475 at University Farm (+5.3).
- Morris's average gain (+12.2) almost exactly mirrors the drops at Waseca and Crookston (−12.5 each). That symmetry is why Cleveland suspected the two Morris years were swapped when the data was recorded.

## Skills practiced
Slopegraphs · faceting / small multiples · dropdown parameters (`alt.param` + `binding_select`) · hover selections · pandas pivot and merge
