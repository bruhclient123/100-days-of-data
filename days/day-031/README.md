# Day 031: The Station Is Close, but There's No Elevator. Where Should New York's Subway Fix That First?

**[Open the interactive map ↗](https://bruhclient123.github.io/100-days-of-data/days/day-031/chart.html)**

![Day 31 map](chart.png)

## The question
A transit planner has to choose which subway stations get elevators next. Which neighborhoods have a station nearby that some residents can't use, is that because elevators were put in the wrong places or because there are too few, and which ten stations would help the most?

## Data
All of it is real. The official sites can't be reached from where this project is built, so I used public copies of the files on GitHub, pinned to exact versions.
- **Stations:** the MTA subway stations file, which lists each station's accessibility status. One copy is from [March 2024](https://github.com/gregfeliu/NYC-Subway-Frequencies) and one from [November 2026](https://github.com/gi-os/BrightNYCSubwayLite). It covers the subway and the Staten Island Railway.
- **Residents with a disability:** the [CDC/ATSDR Social Vulnerability Index 2022](https://github.com/PEDSnet/chen_sdoh), census survey estimates for every tract. This counts any disability, so not everyone in it needs an elevator, and people who do (such as parents with strollers) are left out.
- **Shapes:** [NYC 2020 census tracts](https://github.com/lostmusician/nyc-jazz-visualiser), cut at the shoreline.

**Data-quality check**

| Issue | Count | What I did |
|---|---|---|
| Station records in the November 2026 file | 496 | Grouped into 445 station complexes, since connected platforms share an ID |
| Station IDs used twice | 3 | Real stations listed once per line. Grouping handles them |
| Complexes where lines have different access | 7 | Counted as step-free if at least one line is accessible both ways |
| Accessible in one direction only | 7 complexes | Not counted as step-free. Counting them moves the half-mile share from 44.8% to 45.3% |
| Step-free in 2024 but not in 2026 | 1 (Grand St, Manhattan) | Kept the newer status, but worth checking with the source |
| Tract shapes with no population row | 1 of 2,325 | Counted as zero residents |
| Tracts with no residents | 82 | Drawn on the map, not counted |
| Missing coordinates, invalid shapes, repeated tracts, stations outside the city | 0 | Nothing needed |
| Margin of error on tract disability counts | 42% of the estimate at the median tract | Results are reported for groups of tracts, not single ones |

## How it works
- **Projection:** everything is converted to UTM zone 18N (EPSG:32618), so distances are in metres and not degrees.
- **Who lives where:** each tract's residents are spread evenly over a 150 m grid inside its shape, which gives 29,728 points (spatial join and areal interpolation). As a check, I cut the tract shapes with exact half-mile buffers around step-free stations. That gives 44.9% of residents, against 44.8% from the grid.
- **The gap:** for each point I measure the distance to the nearest station and to the nearest step-free one. Someone is in the gap if the first is within half a mile and the second isn't.
- **Placement test:** I hand the same 133 step-free stations to random complexes 4,999 times and see how big the gap would be. Neighborhood results are corrected for testing 158 places at once (Benjamini-Hochberg).
- **High-need clusters:** Getis-Ord Gi* on the share of residents with a disability, using tracts within 1 km, 999 shuffles and a 5% false discovery rate. Moran's I is 0.30 (p = 0.005), so need does cluster.
- **Ranking:** a p-median model picks the station that most cuts the total distance to a step-free station, updates the map and repeats. It counts people with a disability within a mile of any station. I then tried swapping every pick for every other candidate, and no swap improved it.
- **Baseline:** the ten stations without full access that have the most residents with a disability within half a mile.
- **Page:** the browser redoes the same distance sums, so you can click any stairs-only station and see what elevators there would change. `python days/day-031/build.py` rebuilds everything (it needs Node for the map shapes). [station_report.csv](station_report.csv) ranks every station.

The borough report:

```sql
WITH reach AS (
  SELECT t.boro, t.nta, p.disabled,
         CASE WHEN p.any_mi  <= 0.5 THEN 1 ELSE 0 END AS near_any,
         CASE WHEN p.free_mi <= 0.5 THEN 1 ELSE 0 END AS near_free,
         p.free_mi - p.any_mi AS extra_mi
  FROM points p JOIN tracts t USING (tract)
)
SELECT coalesce(boro, 'New York City') AS boro,
       sum(disabled) AS disabled,
       sum(disabled * near_any)  / sum(disabled) AS share_any,
       sum(disabled * near_free) / sum(disabled) AS share_free,
       sum(disabled * (near_any - near_free)) AS gap,
       sum(disabled * (near_any - near_free)) / nullif(sum(disabled * near_any), 0) AS gap_rate,
       sum(disabled * extra_mi * near_any) / nullif(sum(disabled * near_any), 0) AS extra_mi
FROM reach GROUP BY GROUPING SETS ((boro), ()) ORDER BY grouping(boro) DESC, gap DESC
```

## Takeaways
- **About 252,000 people are near a station with no full step-free access.** 71.0% of residents with a disability live within half a mile of a station, but only 44.8% live that close to a step-free one.
- **It's getting better slowly.** The half-mile share was 41.0% in March 2024. Since then 18 more complexes are listed as step-free and one no longer is, for a total of 133 of 445.
- **Brooklyn has the biggest gap in people, Staten Island the highest rate.** About 103,000 Brooklyn residents are in the gap. Among people near a station, 67% on Staten Island have no step-free one, against 47% in Queens and Brooklyn, 33% in the Bronx and 20% in Manhattan.
- **The problem is the number of elevators, not where they were put.** At half a mile, 37% of people near a station lack a step-free one. Random placement would usually give 36% to 45%, so the real network is no worse than chance. At three quarters of a mile it does better than chance (16% against an average of 23%). No neighborhood is significantly worse than chance after the correction.
- **High-need clusters have a slightly bigger gap.** In the 181 clustered tracts, 132 of them in the Bronx, 40% of people near a station lack a step-free one, against 36% elsewhere.
- **The model beat the simple plan at half a mile.** Its ten stations bring 48,504 more people near a step-free station, against 22,721, and cut total distance three times as much. The simple plan bunches up in Upper Manhattan and the Bronx, where one new elevator already covers the next station's residents.
- **It doesn't win on everything.** At a quarter of a mile the simple plan reaches more people (23,097 against 15,711). The model also picks two Staten Island stations, Huguenot and Clifton, that save long trips but serve only 573 and 1,060 people within half a mile.
- **What this can't show:** distances are straight lines to the middle of a station, not walking routes, so real trips are longer. Residents are assumed to be spread evenly inside each tract. Buses, paratransit, broken elevators, ridership and building costs aren't included, and neighborhood totals would shift with different boundaries.

**Recommendation:** Start with 63 Dr-Rego Park, which ranks first on distance saved and brings 7,388 more people within half a mile. Follow with 110 St, Delancey St-Essex St, Brighton Beach, 174 St, Saratoga Av and Rockaway Av, which each add more than 5,000. Decide on Huguenot and Clifton separately, as a question of fairness to people with very long trips and not of numbers reached. Because the shortage is citywide, set a yearly target for the number of stations upgraded as well. Before committing, check the list against projects already funded and the cost at each site.

## Skills practiced
GIS with geopandas · map projections (UTM) · spatial joins · buffers and polygon overlay · areal interpolation · nearest-facility distance · Getis-Ord Gi* and Moran's I · permutation testing with false discovery correction · p-median location model · DuckDB SQL (CTEs, `GROUPING SETS`, `FILTER`) · data-quality checks · D3 (map layers, `d3.zoom`, transitions, what-if scenario) · Observable Plot · TopoJSON
