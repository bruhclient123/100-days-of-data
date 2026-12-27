# Day 027: How Full Will the Hotel Be? Forecasting Rooms from Bookings in Hand

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-027/chart.html)**

![Day 27 chart](chart.png)

## The question
A hotel manager sets staffing, prices and promotions weeks before guests arrive. Some rooms are already booked, some of those bookings will be canceled, and more will come in late. Given only what is on the books 7, 14, 28 or 56 days ahead, how many rooms will be occupied, and which nights need a promotion?

## Data
[Hotel booking demand](https://github.com/rfordatascience/tidytuesday/tree/main/data/2020/2020-02-11) (Antonio, Almeida and Nunes, 2019, via TidyTuesday). It holds 119,390 real, anonymized bookings for one city hotel and one resort hotel, with arrivals from July 2015 to August 2017.

**Data-quality check**
- The fields used to rebuild the books (arrival date, lead time, status date) have no missing values.
- 31,994 rows are exact copies of another row. The file has no booking ID, so they could be real group bookings or true duplicates. I kept them, then reran the backtest without them. The model still won: average miss 8.7 rooms, against 12.7 for the simple pickup rule.
- 715 bookings have zero nights and never occupy a room overnight, so they are dropped.
- In 27 of the completed stays, the checkout date doesn't match the nights booked. They are left as they are.
- 180 bookings list no guests and 2 have odd prices (below 0 or above 1,000). Neither field is used here.
- The file has no room count. "Busiest night so far" (up to 226 rooms in the city hotel, 187 in the resort) stands in for capacity.

## How it works
`model.py` rebuilds the history and runs the backtest, `chart.py` draws the page, and `app.py` is a Dash version with any promotion threshold and a monthly planning list. Run `python days/day-027/app.py` and open http://127.0.0.1:8050.

**Key SQL (DuckDB):** turn bookings into room-nights, then ask what was on the books *h* days before each night.

```sql
WITH room_nights AS (              -- one row per booking per night
  SELECT b.*, d.stay_date::DATE AS stay_date
  FROM bookings b, generate_series(b.arrival, b.arrival + (b.nights - 1)::INT, INTERVAL 1 DAY) d(stay_date)
), snapshots AS (                  -- the same night seen from h days out
  SELECT *, booked_on <= stay_date - h
            AND (off_books_on IS NULL OR off_books_on > stay_date - h) AS on_books
  FROM room_nights CROSS JOIN (SELECT unnest([7, 14, 21, 28, 35, 56, 63]) AS h)
)
SELECT hotel, stay_date, h,
       COUNT(*) FILTER (on_books)                              AS on_books,
       COUNT(*) FILTER (on_books AND status = 'Canceled')      AS later_canceled,
       COUNT(*) FILTER (NOT on_books AND status = 'Check-Out') AS booked_later,
       COUNT(*) FILTER (status = 'Check-Out')                  AS occupied
FROM snapshots GROUP BY ALL
```

- **Target:** rooms occupied each night. The models learn the net pickup (final rooms minus rooms on the books) and add it back.
- **Inputs:** rooms on the books (total, prepaid, group), bookings gained in the last 7 days, recent pickup and occupancy, the same weekday last year, day of week and season.
- **Rolling backtest:** models are refit every month. For an *h*-day forecast, training stops *h* days before the month starts, so every training night was already over when the first forecast was made.
- **Split:** July to December 2016 is validation and picked the model. January to August 2017 is the test: 243 nights × 2 hotels × 4 look-aheads.
- **Baselines:** latest known same weekday, same weekday last year, the books as they stand, and books plus the average pickup of the last 8 same weekdays.
- **80% range:** 10% and 90% quantile models, widened or narrowed using earlier out-of-sample misses (conformalized quantile regression).
- **Limit:** the file keeps only the final version of each booking, so changes to dates or length of stay after booking are invisible.

| Test, average miss in rooms (MAE) | 7 days | 14 days | 28 days | 56 days |
|---|---|---|---|---|
| Same weekday, latest known | 19.2 | 19.7 | 24.9 | 32.3 |
| Same weekday last year | 21.6 | 21.6 | 21.6 | 21.6 |
| Bookings on the books | 11.7 | 17.3 | 26.3 | 45.1 |
| Books + average pickup | 6.7 | 9.9 | 13.8 | 16.4 |
| Ridge regression | 5.9 | 8.4 | 11.3 | 14.5 |
| **Gradient boosting** | **5.0** | **6.9** | **9.8** | **11.8** |
| Gradient boosting, RMSE | 7.4 | 10.8 | 14.2 | 17.9 |
| Books + average pickup, RMSE | 9.0 | 14.0 | 19.1 | 23.7 |
| Gradient boosting, MAPE | 3.2% | 4.5% | 6.3% | 7.4% |
| Nights inside the 80% range | 88% | 87% | 81% | 81% |

## Takeaways
- **The model beat every baseline, at both hotels and at every look-ahead.** Against the best simple rule (books plus average pickup), it cut the average miss by 4.0 rooms a night at 28 days (95% interval 2.8 to 5.3, resampling whole weeks).
- **Bookings in hand usually look too low.** At 28 days, the books were below the final count on 90% of test nights. For the city hotel, the average night had 173 rooms booked. It then lost 21 to cancellations and 2 to no-shows, and gained 49 late bookings, ending at 198.
- **What is already booked matters most.** Shuffling those inputs raises the 28-day miss by 4.5 rooms. Every other group of inputs adds 0.2 rooms or less at that look-ahead.
- **For spotting soft nights, the simple rule is nearly as good.** 109 test nights ended below 80% of the busiest night so far, and 89 of them were in January or February. At 28 days the model caught 93 with 17 false alarms. The pickup rule caught 95 with 30 false alarms. Going by the books alone caught all 109, with 103 false alarms.
- **The model is weaker on quiet nights.** The 28-day range held the true count on 69% of soft nights, against 84% of the others. It also runs a little low (3.3 rooms at 28 days). The largest 28-day miss was 64 rooms, at the resort on January 28, 2017.
- **Limits:** two hotels, two years, and only one January to August to test on.
- **Recommendation:** stop planning from the raw booking count. Start with books plus average pickup, which fits in a spreadsheet and is enough to choose promotion nights four weeks out. Use the model where the room count itself drives cost, such as housekeeping shifts, and staff to its 80% range. In January and February, have someone review the forecast by hand, because that is where the range is least reliable.

## Skills practiced
Demand forecasting · point-in-time snapshots in SQL · rolling-origin backtest · naive, seasonal-naive and pickup baselines · ridge regression and gradient boosting (scikit-learn) · conformal prediction intervals and coverage · MAE, RMSE, MAPE and bias · block bootstrap · permutation importance · DuckDB SQL with CTEs and conditional aggregation · data-quality checks · Plotly KPI tiles, waterfall chart, dropdowns and range slider · a Dash app with callbacks
