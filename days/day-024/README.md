# Day 024: Where Should New York State Put Its Next 10 Fast-Charging Sites?

**[Open the interactive map ↗](https://bruhclient123.github.io/100-days-of-data/days/day-024/chart.html)**

![Day 24 map](chart.png)

## The question
A state energy planner has money for ten new public fast-charging sites. Where should they go so that the most New Yorkers end up living near one, and is a location model worth the effort over just picking big towns that don't have a charger?

## Data
All of it is real, but the chargers are a snapshot from the start of 2022, so many more have probably opened since.
- **Chargers:** [US alternative fuel stations](https://github.com/rfordatascience/tidytuesday/tree/main/data/2022/2022-03-01) from the US Department of Energy, last updated 2 January 2022 (via TidyTuesday).
- **Boundaries:** [2010 ZIP-code areas for New York](https://github.com/OpenDataDE/State-zip-code-GeoJSON), 1,794 shapes, plus county lines from [us-atlas](https://github.com/topojson/us-atlas).
- **Population and income:** the [uszipcode database](https://github.com/MacHu-GWU/uszipcode-project), 19.3 million residents by ZIP code. The file doesn't give a year for these figures.

**Data-quality check**

| Issue | Count | What I did |
|---|---|---|
| New York electric stations in the raw file | 2,969 | Starting point |
| Private, planned or temporarily closed | 202 | Removed |
| Coordinates in the wrong place (longitude 0) | 1 | Removed |
| Several listings at one spot with the same kind of plug | 225 | Merged into one site and added up the ports |
| Sites outside the state boundary | 2 | Not used as New York sites |
| ZIP-code areas with no population record | 100 | Drawn on the map, counted as zero residents |
| Invalid shapes, repeated station IDs | 0 | Nothing needed |

## How it works
- **Projection:** everything is converted from latitude and longitude to UTM zone 18N, so distances are in metres and not degrees.
- **Who lives where:** each ZIP code's residents are spread evenly over a 1 km grid inside its boundary, which gives 123,550 population points. As a check, I cut the ZIP-code shapes with exact 10-mile buffers. Both methods put 86.9% of residents within 10 miles.
- **Which chargers count:** the main view uses sites with CCS or CHAdeMO plugs, which fit most makes. A switch adds Tesla-only sites. Chargers within 35 miles of the state line count too, so border towns aren't called gaps by mistake.
- **Possible sites:** 1,130 public chargers with slower Level 2 plugs and no fast charger within half a mile. They already have parking and a power supply.
- **Site selection:** this is a maximum coverage problem. The model picks the site that newly reaches the most people, marks them as reached, and repeats. I also solved it exactly as an integer program to see how good that shortcut is.
- **Baseline:** the ten most populated ZIP codes that have a possible site and no fast charger nearby.
- **Page:** D3 draws the map layers, zoom and rollout, and Observable Plot draws the smaller charts. `python days/day-024/build.py` rebuilds everything (it needs Node for the map shapes).

The county report, from the population points:

```sql
WITH reach AS (
  SELECT county, zip, pop, miles, income,
         CASE WHEN miles <= 5 THEN 1 ELSE 0 END AS w5, CASE WHEN miles <= 10 THEN 1 ELSE 0 END AS w10, CASE WHEN miles <= 20 THEN 1 ELSE 0 END AS w20
  FROM people JOIN zips USING (zip)
)
SELECT county, sum(pop) AS pop, sum(pop * w5) / sum(pop) AS s5, sum(pop * w10) / sum(pop) AS s10, sum(pop * w20) / sum(pop) AS s20,
       sum(pop * (1 - w10)) AS uncovered10, sum(pop * miles) / sum(pop) AS avg_miles,
       rank() OVER (ORDER BY sum(pop * (1 - w10)) DESC) AS gap_rank
FROM reach GROUP BY county ORDER BY gap_rank
```

## Takeaways
- **Most people were already close.** 86.9% of residents lived within 10 miles of a fast charger that fits most cars. The other 13.1% is 2.52 million people.
- **The gap is rural.** In the quarter of the population living in the most spread-out ZIP codes, 50% were within 10 miles. In the other three quarters it was 98% or more.
- **Ten counties hold 44% of the gap.** Oneida County is first, with 228,862 people beyond 10 miles, 97% of its residents. Allegany County residents were the farthest away on average, at about 50 miles.
- **Ten sites would reach about 686,000 more people,** taking coverage from 86.9% to 90.5%. The first two, Yorkville near Utica and Middletown, account for 256,000 of them.
- **The model beat the simple plan by 12%.** Picking the most populated ZIP codes reaches about 611,000. The two plans overlap a lot, because big towns without a charger are good sites either way.
- **The shortcut was almost perfect.** The best possible ten sites would reach only 65 more people than the step-by-step picks.
- **The answer depends on what "near" means.** At 5 miles the first pick moves to Manhattan and most sites are in or near cities. At 20 miles they are all upstate or in the Catskills.
- **What this can't show:** distances are straight lines, not drive times. The model counts residents, not electric-car owners or highway trips, and doesn't know whether a site's power supply can handle fast charging.

**Recommendation:** Start with the Utica area (Yorkville) and Middletown, which bring in 37% of the ten-site gain. Then follow the rollout order through Lockport, Orchard Park and Minetto. Before spending anything, update the charger list, since this one is from 2022, and check power capacity at each site. If the goal is reaching the most remote residents, not the most residents, set a separate target for places such as Allegany County, because none of these ten sites is there.

## Skills practiced
GIS with geopandas · map projections (UTM) · spatial joins · buffers and polygon overlay · areal interpolation · nearest-neighbor search · maximum coverage site selection · integer programming · DuckDB SQL (CTEs, `ROW_NUMBER`, `RANK`) · data-quality checks · D3 (map layers, `d3.zoom`, transitions) · Observable Plot · TopoJSON
