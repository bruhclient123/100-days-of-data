# Day 008: Richer and Cleaner? Who Cut CO2 While Their Economy Grew

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-008/chart.html)**

![Day 8 chart](chart.png)

## The question
Does getting richer always mean burning more carbon? Between 1990 and 2022, which countries grew their GDP per person while cutting CO2 per person? And do those cuts still hold once you count the CO2 that went into the goods they imported?

## Data
The [Our World in Data CO2 and greenhouse gas dataset](https://github.com/owid/co2-data) (`owid-co2-data.csv`) has GDP, population, territorial CO2 per person (emitted inside the country) and consumption-based CO2 per person (territorial, minus CO2 in exports, plus CO2 in imports). `chart.py` keeps the 71 countries with at least 10 million people in 2022 and a complete 1990–2022 series for all three measures. In a few countries the source just repeats the territorial number where it has no separate consumption estimate (Belgium before 1999, South Africa before 2000, Ethiopia 1995–98). Those years are treated as missing, so those countries are left out. The cleaned table is saved as `data.csv`.

## How it works
- **Left, connected scatterplot:** each country is a line through GDP per person (x) and CO2 per person (y), both on log scales, drawn in year order with `order="year:O"`. Every country is a faint grey path. Selected countries are drawn in color with a hollow ring at 1990.
- **Year slider:** an `alt.param` bound to `binding_range` places a dot on every path for the chosen year, and the big watermark shows the year.
- **Radio buttons:** a `basis` parameter switches the y values with `transform_calculate` (territorial vs consumption-based), and the colors and the right-hand chart recalculate.
- **Right, change scatter:** one dot per country with GDP per person in 2022 ÷ 1990 on x and CO2 per person in 2022 ÷ 1990 on y. Both are log scales, and a `labelExpr` turns the ratios into % change. Dot size shows population. Green means richer with less CO2, coral means richer with more CO2, amber means poorer.
- **Click selection:** a `selection_point` on `country`, shared by both charts, starts with six countries. Clicking a dot in either chart adds or removes a country, and double-clicking clears the selection.

## Takeaways
- **Getting richer and cutting CO2 is common, but it isn't the usual path.** 67 of the 71 countries got richer per person. 22 of those cut territorial CO2 per person, and together they hold 19% of the 71 countries' 2022 population. The other 45 grew richer with more CO2 per person.
- **The UK made the biggest cut.** Territorial CO2 per person fell 57%, from 10.5 to 4.6 tonnes, while GDP per person rose 46%. Romania had the biggest growth among the countries that cut: GDP per person +372%, CO2 per person −54%.
- **Imports shrink the cuts.** Counting consumption instead, the UK's cut is 37% (11.6 → 7.3 tonnes) and the US's is 18% instead of 27%. Mexico (−5% → +12%) and Tajikistan (−55% → +29%) go from cutting to increasing. 20 countries still grew richer while cutting under both measures.
- **The big emerging economies grew richer and dirtier at the same time.** China's GDP per person rose 545% and its territorial CO2 per person rose 280%. India's figures were +263% and +193%. On consumption terms both rose a bit less (+256% and +141%), because part of their emissions go into exports.
- **Only four countries got poorer:** Mozambique, Ukraine, Venezuela and Zimbabwe. Ukraine's CO2 per person fell 74%, the biggest drop in the set, but that came with economic collapse, not decoupling. Venezuela's sharp dip in consumption CO2 in 2018 comes from the source estimate.

## Skills practiced
Connected scatterplot · log scales with `labelExpr` % labels · range slider parameter · radio parameter used inside `transform_calculate` · multi-select click selection (toggle, `empty=False`) · layered annotations · linked views
