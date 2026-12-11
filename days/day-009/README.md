# Day 009: Home Advantage, Where Is It Hardest to Win Away in International Football?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-009/chart.html)**

![Day 9 chart](chart.png)

## The question
Everyone knows playing at home helps. But how much, and for whom? Across every international match since 1872, which national teams win much more often at home than away, which barely notice the difference, and has home advantage shrunk over time?

## Data
[martj42/international_results](https://github.com/martj42/international_results) (`results.csv`) lists 50,093 men's full internationals from November 1872 to November 2026, with the score, the tournament, the host city and country, and a `neutral` flag. `build.py` drops the 13,245 neutral-venue games and keeps the other 36,848. In each of five eras (all time, 1872–1969, 1970–89, 1990–2009, 2010–26) it counts every team's wins, draws and losses at home and away. A team needs at least 25 home and 25 away games in an era to be included, which leaves 207 teams all time. Teams are joined to the [world-atlas](https://github.com/topojson/world-atlas) 50m TopoJSON by country name (190 of them have a shape on the map) and to continents with `pycountry-convert`. The cleaned records are saved as `data.json` and the map as `countries-50m.topo.json`, and both are embedded in the page.

## How it works
The fourth **JavaScript day**, built in the style of Lecture 19 with **D3**, **Observable Plot** and **topojson-client**.
- **World choropleth (D3):** `topojson.feature` turns the TopoJSON into GeoJSON and `d3.geoPath` draws it with `d3.geoEqualEarth`. Three measures: **home edge** (home win % − away win %, in points), home win % and away win %. Switching the measure or the era runs a `transition` on every country's fill, so the colors fade from one state to the next.
- **Play eras:** steps through the four eras every 2.2 seconds and ends on All time. The era name sits as a watermark in the empty South Pacific.
- **Color classification:** Continuous (`d3.scaleSequential` with plasma), **Quantize** (5 equal-width classes over a fixed range) or **Quantile** (5 classes with the same number of teams in each). The legend is a `Plot.legend` that redraws for each scheme (a ramp, or threshold classes).
- **Spinning globe:** the Globe button swaps in `d3.geoOrthographic`. A `requestAnimationFrame` loop turns it, and dragging rotates it by hand with `d3.drag`.
- **Fly to:** clicking a country, a dot or a team in the list flies there. On the flat map it's a `d3.zoom` transform transition to the country's bounds. On the globe it's a tween of `projection.rotate()` that goes the short way round. Scroll or pinch to zoom the flat map yourself.
- **Linked scatter (D3):** one dot per team, with away win % on x and home win % on y. The dashed diagonal means no home edge. A least-squares line and the correlation **r** are recomputed for each era, and the dots glide to their new positions. Hovering a country lights up its dot and hovering a dot outlines its country.
- **Continent bars (Observable Plot):** `Plot.barX` with the median of the current measure by continent, plus `Plot.tip` with `Plot.pointerY`.
- **Small multiples (`Plot.geo`):** the four eras side by side on Equal Earth maps. Click one to select that era.

## Takeaways
- **Hosts win about half the time and visitors about a quarter.** In the 36,848 non-neutral games, the home side won 50.8%, drew 22.8% and lost 26.5%. **206 of 207 teams** win more often at home than away. The one exception is Alderney (0 home wins in 38 games, 1 away win in 64).
- **The typical team wins 23 points more often at home** (median home edge, all time). Home and away records are strongly related (r = 0.76): good teams are good everywhere, but nearly every dot sits well above the diagonal.
- **The biggest home edges are mostly African.** Guinea leads at +51 (69.4% at home, 18.0% away), followed by Sierra Leone (+45), Senegal (+42), Libya (+41), North Korea (+41) and Morocco (+41). Africa has the highest continental median at +31 points, ahead of South America (+29). Europe has the lowest at +18.
- **Some big teams are almost as good away as at home.** Germany's edge is only +8 (62.6% home, 54.2% away) and England's is +10 (64.4%, 54.7%). Brazil wins 73.4% at home and still 51.6% away (+22). Bolivia goes the other way: 47.0% at home but only 8.7% away (+38). Mexico (+34) and the United States (+30) also have large edges.
- **The smallest edges also come from teams that rarely win anywhere.** San Marino (+1), Luxembourg (+4) and Liechtenstein (+5) are near zero mostly because their win rates are low in both places, so a small gap in points doesn't mean home ground didn't help.
- **Home advantage hasn't faded much.** The home win rate stays between 50.2% and 51.4% in every era. The median edge was +22 before 1970, peaked at +27 in 1970–89, and was +24 in 1990–2009 and +22 in 2010–26.

## Skills practiced
TopoJSON → GeoJSON with `topojson.feature` · `d3.geoPath` with Equal Earth and orthographic projections · choropleth fill transitions · continuous vs quantize vs quantile classes with `Plot.legend` · `requestAnimationFrame` spinning globe + `d3.drag` · `d3.zoom` fly-to and rotation tweens · linked map ↔ scatter hover · least-squares line and correlation r · `Plot.barX` + `Plot.tip` · `Plot.geo` small multiples
