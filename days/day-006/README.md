# Day 006: Leaving NYC, When Is the Worst Time to Fly Out?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-006/chart.html)**

![Day 6 chart](chart.png)

## The question
If you're flying out of New York, how much does the hour and the month you pick change your odds of leaving on time? Does it matter whether you go from Newark, JFK or LaGuardia, and which airline you book?

## Data
[`nycflights13`](https://github.com/hadley/nycflights13) (installed with `pip install nycflights13`) has all 336,776 flights that left EWR, JFK and LGA in 2013, with scheduled and actual departure times, carrier and destination. `chart.py` drops the one 1 a.m. departure and marks a flight as a **bad departure** if it left 15+ minutes late or was cancelled (no departure time; 8,254 flights). It then aggregates to airport × month × hour (`data.csv`) and airport × month × airline (`carriers.csv`). Both are saved in this folder, so the chart doesn't need the full flight table.

## How it works
- **Heatmap:** `mark_rect` with scheduled departure hour on x and month on y, colored by the bad-departure rate (inferno scale, 0–60%). The chart filters by airport, re-sums flights with `transform_aggregate`, and computes the rate with `transform_calculate`, so the "All three" view is a true weighted rate, not an average of averages. A `labelExpr` turns hours into 5a … noon … 11p.
- **Airport radio buttons:** an `alt.param` bound to `binding_radio` drives the filter in both views.
- **Click a month:** a `selection_point` on the month field dims the other rows. The airline chart, which uses a different dataset, filters on the same field, so it re-ranks airlines for just that month (airlines with at least 100 flights). Double-click resets to the full year.
- **Tooltips** give flights scheduled, the bad-departure rate, cancellations and average delay for each cell.

## Takeaways
- **Fly early.** Flights scheduled 5–7 a.m. left late or were cancelled 9.1% of the time. For 5–9 p.m. it was 35.5%. The rate climbs almost every hour, from 6.4% at 5 a.m. to 39.5% at 9 p.m.
- **Summer evenings are the worst.** All 8 month × hour cells at 50% or worse are in June and July. July after 7 p.m. ran 55–60%. That means more flights left late than on time.
- **Fall is the calm season.** September to November had a 15.4% bad-departure rate. June (31.3%), July (31.8%) and December (30.3%) were roughly twice as bad.
- **Newark was the worst airport.** 26.6% of EWR departures were bad, versus 22.0% at JFK and 21.3% at LaGuardia.
- **The airline matters too.** Over the year, ExpressJet had 34.1% bad departures on 54,173 flights, and US Airways had 15.0% on 20,535. In July, Endeavor Air reached 43.2%.

## Skills practiced
`mark_rect` heatmap · radio-button parameter · click point selection · aggregate + calculate transforms · filtering a second dataset with the same selection · `labelExpr` axis labels · linked views
