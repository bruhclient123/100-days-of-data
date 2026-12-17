"""Day 006 — Leaving NYC: when is the worst time to fly out of JFK, LGA or Newark?

A month × departure-hour heatmap of every 2013 flight from New York's three
airports, colored by the share that left 15+ minutes late or never left.
Radio buttons switch the airport, and clicking a month row re-ranks the
airlines for just that month in the linked bar chart.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt
import pandas as pd

import theme  # noqa: F401  (enables the shared dark theme)
from publish import save_day

HERE = Path(__file__).resolve().parent
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MIN_FLIGHTS = 100  # carriers need at least this many flights in the selection


def load() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Clean nycflights13 into two small tables (saved next to this file)."""
    from nycflights13 import airlines, flights

    f = flights[flights.hour >= 5].copy()  # drops the single 1 a.m. departure
    # "Bad departure": left 15+ minutes late, or was cancelled (no dep_delay).
    f["bad"] = (f.dep_delay > 15) | f.dep_delay.isna()
    f["cancelled"] = f.dep_delay.isna()

    grid = (
        f.groupby(["origin", "month", "hour"])
        .agg(n=("bad", "size"), bad=("bad", "sum"), cancelled=("cancelled", "sum"),
             delay_sum=("dep_delay", "sum"), delay_n=("dep_delay", "count"))
        .reset_index()
    )
    names = airlines.set_index("carrier").name.str.replace(r" (Inc\.|Co\.|Corporation)$", "", regex=True)
    carriers = (
        f.groupby(["origin", "month", "carrier"])
        .agg(n=("bad", "size"), bad=("bad", "sum"))
        .reset_index()
    )
    carriers["airline"] = carriers.carrier.map(names)
    for d in (grid, carriers):
        d["mon"] = d.month.map(lambda m: MONTHS[m - 1])
    grid.to_csv(HERE / "data.csv", index=False)
    carriers.to_csv(HERE / "carriers.csv", index=False)
    return f, grid, carriers


flights, grid, carriers = load()

airport = alt.param(
    name="airport", value="All",
    bind=alt.binding_radio(options=["All", "EWR", "JFK", "LGA"],
                           labels=["All three", "Newark (EWR)", "JFK", "LaGuardia (LGA)"], name="Airport  "),
)
pick_month = alt.selection_point(fields=["mon"], on="click", clear="dblclick")
at_airport = (airport == "All") | (alt.datum.origin == airport)

heat = (
    alt.Chart(grid)
    .transform_filter(at_airport)
    .transform_aggregate(n="sum(n)", bad="sum(bad)", cancelled="sum(cancelled)",
                         delay_sum="sum(delay_sum)", delay_n="sum(delay_n)", groupby=["mon", "month", "hour"])
    .transform_calculate(rate="datum.bad / datum.n", avg_delay="datum.delay_sum / datum.delay_n",
                         hour_label="(datum.hour % 12 == 0 ? 12 : datum.hour % 12) + (datum.hour < 12 ? ' a.m.' : ' p.m.')")
    .mark_rect(cornerRadius=2, stroke=theme.BG, strokeWidth=1.5)
    .encode(
        x=alt.X("hour:O", title="Scheduled departure hour",
                axis=alt.Axis(labelAngle=0, labelExpr="datum.value % 12 == 0 ? (datum.value == 12 ? 'noon' : '12a') : (datum.value % 12) + (datum.value < 12 ? 'a' : 'p')")),
        y=alt.Y("mon:O", title=None, sort=MONTHS),
        color=alt.Color("rate:Q", title="Late (15+ min) or cancelled",
                        scale=alt.Scale(scheme="inferno", domain=[0, 0.6], clamp=True),
                        legend=alt.Legend(format=".0%", orient="bottom", direction="horizontal",
                                          gradientLength=260, titleLimit=300)),
        opacity=alt.condition(pick_month, alt.value(1), alt.value(0.25)),
        tooltip=[
            alt.Tooltip("mon:N", title="Month"),
            alt.Tooltip("hour_label:N", title="Departure hour"),
            alt.Tooltip("n:Q", title="Flights scheduled", format=","),
            alt.Tooltip("rate:Q", title="Late 15+ min or cancelled", format=".1%"),
            alt.Tooltip("cancelled:Q", title="Cancelled", format=","),
            alt.Tooltip("avg_delay:Q", title="Avg departure delay (min)", format=".1f"),
        ],
    )
    .add_params(pick_month)
    .properties(width=560, height=330)
)

bars = (
    alt.Chart(carriers)
    .transform_filter(at_airport)
    .transform_filter(pick_month)
    .transform_aggregate(n="sum(n)", bad="sum(bad)", groupby=["airline"])
    .transform_filter(f"datum.n >= {MIN_FLIGHTS}")
    .transform_calculate(rate="datum.bad / datum.n")
    .mark_bar(height=13)
    .encode(
        x=alt.X("rate:Q", title="Late or cancelled", axis=alt.Axis(format=".0%"),
                scale=alt.Scale(domain=[0, 0.6], clamp=True)),
        y=alt.Y("airline:N", title=None, sort="-x"),
        color=alt.Color("rate:Q", scale=alt.Scale(scheme="inferno", domain=[0, 0.6], clamp=True), legend=None),
        tooltip=[
            alt.Tooltip("airline:N", title="Airline"),
            alt.Tooltip("n:Q", title="Flights", format=","),
            alt.Tooltip("rate:Q", title="Late 15+ min or cancelled", format=".1%"),
        ],
    )
    .properties(width=260, height=330, title=alt.Title(
        f"Airlines (≥{MIN_FLIGHTS} flights) in the selection", fontSize=13, color=theme.MUTED, fontWeight=500))
)

chart = (
    alt.hconcat(heat, bars, spacing=36)
    .add_params(airport)
    .resolve_scale(color="shared")
    .properties(title=alt.Title(
        "Leaving NYC: When Is the Worst Time to Fly Out?",
        subtitle=[
            "Every 2013 departure from Newark, JFK and LaGuardia. Pick an airport with the buttons below. Click a month row to",
            "re-rank the airlines for that month (double-click to reset). Hover any cell for flights, cancellations and average delay.",
        ],
    ))
    .configure_view(stroke=None)
)

# Facts for the README / summary (all computed from the cleaned flights).
if __name__ == "__main__":
    f = flights
    print("flights", len(f), "bad", f.bad.mean(), "cancelled", f.cancelled.sum())
    print(f.groupby("origin").bad.mean().round(4))
    for lo, hi in [(5, 7), (17, 21)]:
        print(lo, hi, round(f[f.hour.between(lo, hi)].bad.mean(), 4))
    by_hour = f.groupby("hour").bad.mean()
    print("best hour", by_hour.idxmin(), by_hour.min(), "worst", by_hour.idxmax(), by_hour.max())
    print(f.groupby("month").bad.mean().round(4))
    cell = f.groupby(["origin", "month", "hour"]).bad.agg(["mean", "size"])
    print(cell[cell["size"] >= 100].sort_values("mean").tail(5))
    all_cell = f.groupby(["month", "hour"]).bad.agg(["mean", "size"])
    print(all_cell[all_cell["size"] >= 100].sort_values("mean").tail(3))
    c = carriers.groupby("airline")[["n", "bad"]].sum()
    c["rate"] = c.bad / c.n
    print(c[c.n >= MIN_FLIGHTS].sort_values("rate").round(4))
    feb = f[f.month == 2].groupby("day").cancelled.sum().sort_values().tail(3)
    print("feb cancellations by day", feb.to_dict())
    print("cancel by month", f.groupby("month").cancelled.sum().to_dict())

meta = {
    "day": 6,
    "date": "2026-12-08",
    "title": "Leaving NYC: When Is the Worst Time to Fly Out?",
    "summary": "Every 2013 departure from Newark, JFK and LaGuardia as a month × hour heatmap. Flights scheduled 5–7 a.m. left late or were cancelled 9.1% of the time, versus 35.5% for 5–9 p.m., and July evenings were the worst stretch of the year.",
    "dataset": "nycflights13: all 336,776 flights from EWR, JFK and LGA in 2013",
    "chart_type": "Month × hour heatmap + linked airline ranking",
    "tracks": ["bi", "sql"],
    "skills": ["mark_rect heatmap", "radio-button parameter", "click point selection", "aggregate + calculate transforms",
               "cross-dataset filter", "labelExpr", "linked views"],
}

if __name__ == "__main__":
    save_day(chart, __file__, meta)
    print("Saved day 006")
