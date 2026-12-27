"""Day 027: How full will the hotel be? Forecasting occupied rooms from the bookings already on the books.

model.py rebuilds, in DuckDB SQL, what two real hotels could see 7, 14, 28 and
56 days before each night, and backtests six ways of turning that into a
forecast. This file draws the dashboard from the saved results.

    python days/day-027/chart.py            # redraw from the saved results
    python days/day-027/chart.py --train    # download, train, test, then draw
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

import plotly_theme  # noqa: F401  (registers and enables the "midnight" Plotly template)
from publish import save_plotly_day
from theme import GRID, MUTED, PALETTE, TEXT

HERE = Path(__file__).resolve().parent
HOTELS = ["City Hotel", "Resort Hotel"]
HORIZONS = [7, 14, 28, 56]
SOFT = 0.80
NAMES = {"gbm": "Gradient boosting", "ridge": "Ridge regression", "pickup": "Books + average pickup", "books_only": "Bookings on the books",
         "last_year": "Same weekday last year", "last_weekday": "Same weekday, latest known"}
COLORS = {"gbm": PALETTE[0], "ridge": PALETTE[1], "pickup": PALETTE[4], "books_only": PALETTE[5], "last_year": "#64748b", "last_weekday": "#94a3b8"}


def load_saved():
    D = {f: pd.read_csv(HERE / f"{f}.csv") for f in ["scores", "walk", "decision", "importance", "gain_vs_pickup", "quality"]}
    D["bt"] = pd.read_csv(HERE / "backtest.csv", parse_dates=["stay_date"])
    D["bt"]["books_only"] = D["bt"].on_books
    D["info"] = json.loads((HERE / "model_info.json").read_text())
    D["test"] = D["scores"].query("split == 'test'").set_index(["hotel", "h", "method"])
    return D


def heading(title, *lines):
    return dict(text=f"<b>{title}</b>" + "".join(f"<br><span style='font-size:12.5px;color:{MUTED}'>{s}</span>" for s in lines), y=1, yref="container", yanchor="top", pad=dict(t=26))


# ---- 1. Forecast against what happened -------------------------------------------------
def night_parts(D, hotel, h):
    g = D["bt"].query("hotel == @hotel and h == @h").sort_values("stay_date")
    s = D["test"].loc[(hotel, h)]
    inside = ((g.occupied >= g.lo.round()) & (g.occupied <= g.hi.round())).mean() * 100
    dec = D["decision"].query("hotel == @hotel and h == @h").set_index("method").loc["gbm"]
    return g, [(s.mae["gbm"], s.mae["pickup"]), (s.mape["gbm"], s.mape["pickup"]), (inside, 80), (dec.caught / dec.soft * 100, None)], dec


def fig_nights(D, hotel="City Hotel", h=28, menus=True):
    g, k, dec = night_parts(D, hotel, h)
    fig = go.Figure()
    top, mid = [0.86, 0.93], [0.70, 0.77]
    spec = [("Average miss, rooms", "", ".1f", [0, .48], top), ("Average miss, %", "%", ".1f", [.52, 1], top),
            ("Nights inside the 80% range", "%", ".0f", [0, .48], mid), ("Soft nights spotted", "%", ".0f", [.52, 1], mid)]
    for i, ((val, ref), (name, suf, fmt, x, y)) in enumerate(zip(k, spec)):
        ind = go.Indicator(mode="number" + ("+delta" if ref is not None else ""), value=val, domain=dict(x=x, y=y),
                           number=dict(suffix=suf, valueformat=fmt, font=dict(size=30, color=TEXT)), title=dict(text=name, font=dict(size=12.5, color=MUTED)))
        if ref is not None:
            up, down = (PALETTE[3], PALETTE[4]) if i == 2 else (PALETTE[5], PALETTE[3])
            ind.delta = dict(reference=ref, valueformat=".1f" if i < 2 else ".0f", suffix=" vs simple" if i < 2 else " vs target", font=dict(size=13),
                             increasing=dict(color=up), decreasing=dict(color=down))
        fig.add_trace(ind)
    tip = "<b>%{x|%a %b %-d, %Y}</b><br>"
    fig.add_trace(go.Scatter(x=g.stay_date, y=g.hi, line=dict(width=0), hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=g.stay_date, y=g.lo, line=dict(width=0), fill="tonexty", fillcolor="rgba(139,124,255,0.28)", name="80% range",
                             customdata=g[["lo", "hi"]], hovertemplate="%{customdata[0]:.0f} to %{customdata[1]:.0f}"))
    for col, name, line, vis in (("on_books", "Already on the books", dict(color=PALETTE[4], width=1.6, dash="dot"), True),
                                 ("pickup", "Books + average pickup", dict(color=PALETTE[1], width=1.4), "legendonly"),
                                 ("gbm", "Forecast", dict(color=PALETTE[0], width=2.4), True),
                                 ("occupied", "What happened", dict(color=TEXT, width=1.5), True)):
        fig.add_trace(go.Scatter(x=g.stay_date, y=g[col], name=name, line=line, visible=vis, hovertemplate="%{y:.0f} rooms"))
    fig.update_xaxes(anchor="y", range=["2017-01-01", "2017-08-31"], rangeslider=dict(visible=True, thickness=0.07, bgcolor="#111827"), hoverformat="%a %b %-d, %Y")
    fig.update_yaxes(domain=[0.0, 0.62], title="Rooms occupied", range=[0, 240])
    fig.update_layout(height=930, hovermode="x unified", margin=dict(l=60, r=15, t=165, b=150), legend=dict(orientation="h", x=0, y=-0.17, yanchor="top"),
                      title=heading("How full will each night be?", "So what: bookings in hand usually look too low.", "Plan from the forecast, and staff to the range.",
                                    "Test nights, January to August 2017."))
    if menus:
        buttons = []
        for ho in HOTELS:
            for hh in HORIZONS:
                f = fig_nights(D, ho, hh, menus=False)
                buttons.append(dict(label=f"{ho}, {hh} days ahead", method="restyle", args=[{
                    "value": [t.value for t in f.data[:4]] + [None] * 6,
                    "delta.reference": [t.delta.reference for t in f.data[:4]] + [None] * 6,
                    "x": [None] * 4 + [t.x for t in f.data[4:]], "y": [None] * 4 + [t.y for t in f.data[4:]],
                    "customdata": [None] * 5 + [f.data[5].customdata] + [None] * 4}]))
        fig.update_layout(updatemenus=[dict(type="dropdown", x=0, xanchor="left", y=1.0, yanchor="bottom", buttons=buttons,
                                            active=HOTELS.index(hotel) * 4 + HORIZONS.index(h))])
    return fig


# ---- 2. Why the books are not the answer, and which method closes the gap ---------------
def walk_values(D, hotel, h):
    w = D["walk"].set_index(["hotel", "h"]).loc[(hotel, h)]
    return [w.on_books, -w.later_canceled, -w.no_shows, w.booked_later, w.occupied]


def fig_gap(D, hotel="City Hotel", h=28, menus=True):
    fig = make_subplots(rows=2, cols=1, vertical_spacing=0.16, row_heights=[0.46, 0.54],
                        subplot_titles=("The average night, from the books to the bed", "Average miss by days ahead (lower is better)"))
    v = walk_values(D, hotel, h)
    fig.add_trace(go.Waterfall(x=["On the<br>books", "Later<br>canceled", "No-<br>shows", "Booked<br>later", "Rooms<br>occupied"], y=v,
                               measure=["absolute", "relative", "relative", "relative", "total"], text=[f"{x:+.0f}" if 0 < i < 4 else f"{x:.0f}" for i, x in enumerate(v)],
                               textposition="outside", cliponaxis=False, connector=dict(line=dict(color="#475569", width=1)), increasing=dict(marker=dict(color=PALETTE[3])),
                               decreasing=dict(marker=dict(color=PALETTE[5])), totals=dict(marker=dict(color=PALETTE[0])), showlegend=False,
                               hovertemplate="%{x}: %{y:.1f} rooms a night<extra></extra>"), row=1, col=1)
    for m in NAMES:
        y = [D["test"].mae[(hotel, hh, m)] for hh in HORIZONS]
        fig.add_trace(go.Scatter(x=[str(x) for x in HORIZONS], y=y, name=NAMES[m], mode="lines+markers", marker=dict(size=8),
                                 line=dict(color=COLORS[m], width=3.5 if m == "gbm" else 2, dash="dot" if m.startswith("last") else "solid"),
                                 hovertemplate="%{y:.1f} rooms"), row=2, col=1)
    fig.update_yaxes(title="Rooms per night", range=[0, 260], row=1, col=1)
    fig.update_yaxes(title="Average miss, rooms", range=[0, 55], row=2, col=1)
    fig.update_xaxes(showgrid=False, row=1, col=1)
    fig.update_xaxes(title="Days before the night", type="category", row=2, col=1)
    for a in fig.layout.annotations:
        a.update(x=0, xanchor="left", font=dict(size=13, color=TEXT), yshift=8)
    fig.update_layout(height=920, hovermode="x unified", margin=dict(l=60, r=15, t=185, b=120), legend=dict(orientation="h", x=0, y=-0.12, yanchor="top"),
                      title=heading("How do bookings change?", "So what: late bookings outweigh cancellations.",
                                    "Counting only rooms sold so far runs low on", "about 9 nights in 10, at every look-ahead."))
    if menus:
        buttons = []
        for ho in HOTELS:
            for hh in HORIZONS:
                f = fig_gap(D, ho, hh, menus=False)
                buttons.append(dict(label=f"{ho}, {hh} days ahead", method="restyle", args=[{"y": [t.y for t in f.data], "text": [f.data[0].text] + [None] * 6}]))
        fig.update_layout(updatemenus=[dict(type="dropdown", x=0, xanchor="left", y=1.06, yanchor="bottom", buttons=buttons,
                                            active=HOTELS.index(hotel) * 4 + HORIZONS.index(h))])
    return fig


# ---- 3. The decision: which nights need a promotion? -------------------------------------
KINDS = [("Soft night, flagged", PALETTE[3], "circle"), ("Soft night, missed", PALETTE[5], "x"), ("False alarm", PALETTE[4], "diamond"), ("Busy night, left alone", "#64748b", "circle")]


def soft_parts(D, h, method):
    g = D["bt"].query("h == @h").copy()
    g["f"], g["a"] = g[method] / g.peak_so_far * 100, g.occupied / g.peak_so_far * 100
    flag, soft = g.f < SOFT * 100, g.a < SOFT * 100
    masks = [flag & soft, ~flag & soft, flag & ~soft, ~flag & ~soft]
    return [g[m] for m in masks]


def fig_soft(D, h=28, method="gbm", menus=True):
    fig = go.Figure()
    for (name, color, sym), g in zip(KINDS, soft_parts(D, h, method)):
        fig.add_trace(go.Scatter(x=g.f, y=g.a, mode="markers", name=f"{name} ({len(g)})", marker=dict(color=color, symbol=sym, size=8, opacity=0.8),
                                 customdata=list(zip(g.hotel, g.stay_date.dt.strftime("%a %b %-d, %Y"), g[method].round(), g.occupied)),
                                 hovertemplate="<b>%{customdata[0]}</b>, %{customdata[1]}<br>Forecast %{customdata[2]:.0f} rooms, actual %{customdata[3]:.0f}<extra></extra>"))
    for kw in (dict(x0=80, x1=80, y0=0, y1=104), dict(x0=0, x1=104, y0=80, y1=80)):
        fig.add_shape(type="line", line=dict(color=TEXT, dash="dash", width=1.2), **kw)
    fig.add_shape(type="line", x0=10, y0=10, x1=100, y1=100, line=dict(color=GRID, width=1.5), layer="below")
    fig.update_xaxes(title="Forecast, % of busiest night so far", range=[8, 104], ticksuffix="%")
    fig.update_yaxes(title="Actual, % of busiest night so far", range=[8, 104], ticksuffix="%")
    fig.update_layout(height=700, margin=dict(l=65, r=15, t=165, b=110), legend=dict(orientation="h", x=0, y=-0.13, yanchor="top"),
                      title=heading("Which nights need a promotion?", "So what: flag nights forecast below 80% full.",
                                    "The model raises fewer false alarms, but the", "simple pickup rule finds about as many."))
    if menus:
        buttons = []
        for hh in (28, 56, 14):
            for m in ("gbm", "pickup", "books_only"):
                f = fig_soft(D, hh, m, menus=False)
                buttons.append(dict(label=f"{NAMES[m]}, {hh} days", method="restyle",
                                    args=[{"x": [t.x for t in f.data], "y": [t.y for t in f.data], "customdata": [t.customdata for t in f.data], "name": [t.name for t in f.data]}]))
        fig.update_layout(updatemenus=[dict(type="dropdown", x=0, xanchor="left", y=1.02, yanchor="bottom", buttons=buttons, active=0)])
    return fig


SUBTITLE = ("A hotel manager has to set staffing, prices and promotions weeks before guests arrive. How well can the bookings already in hand say how full a night will be? "
            "<b>Pick a hotel and how far ahead to look</b> in the first two dropdowns, drag the slider under the first chart to zoom, and <b>compare methods</b> in the third. "
            "In the tiles, 'vs simple' compares with adding the average recent pickup to the books, and a 'soft night' is one that ended below 80% of the hotel's busiest night so far.")
FOOTER = ('Data: <a href="https://github.com/rfordatascience/tidytuesday/tree/main/data/2020/2020-02-11">hotel booking demand</a> (Antonio, Almeida and Nunes, 2019, via TidyTuesday): '
          "real, anonymized bookings for one city hotel and one resort hotel, arrivals July 2015 to August 2017. The file has no room count, so 'full' means the busiest night seen so far. "
          "Forecasts are a rolling backtest: models were refit each month using only nights already over. "
          'Day 027 of <a href="https://bruhclient123.github.io/100-days-of-data/">100 Days of Data</a>.')

meta = {
    "day": 27,
    "date": "2026-12-27",
    "title": "How Full Will the Hotel Be? Forecasting Rooms from Bookings in Hand",
    "summary": "",
    "dataset": "Hotel booking demand (Antonio et al. 2019, via TidyTuesday 2020-02-11): 119,390 bookings at a city hotel and a resort hotel, arrivals July 2015 to August 2017",
    "chart_type": "Forecast dashboard: KPI tiles + forecast with 80% range + booking waterfall + error by horizon + soft-night scatter (Plotly)",
    "tracks": ["forecast", "sql", "ml"],
    "skills": ["Plotly", "KPI tiles (go.Indicator)", "waterfall chart", "updatemenus", "make_subplots", "range slider", "Dash callbacks", "demand forecasting", "booking pickup model",
               "rolling-origin backtest", "naive and seasonal-naive baselines", "ridge regression", "gradient boosting (HistGradientBoosting)", "quantile regression",
               "conformal prediction intervals + coverage", "MAE / RMSE / MAPE / bias", "block bootstrap", "permutation importance", "DuckDB SQL", "CTEs", "point-in-time snapshots",
               "conditional aggregation (FILTER)", "correlated subqueries", "self-joins", "data-quality checks"],
}


if __name__ == "__main__":
    if "--train" in sys.argv or not (HERE / "model_info.json").exists():
        import model

        model.main()
    D = load_saved()
    m = D["info"]["test_mae"]
    at28 = D["test"].mae.xs(28, level="h").groupby("method").mean()
    meta["summary"] = (f"Rebuilds what two real hotels could see 7 to 56 days before each night, then forecasts rooms occupied. Four weeks out, gradient boosting misses by "
                       f"{at28['gbm']:.1f} rooms a night on average, against {at28['pickup']:.1f} for a simple pickup rule and {at28['books_only']:.1f} for counting bookings in hand.")
    print(meta["summary"], m)
    save_plotly_day([fig_nights(D), fig_gap(D), fig_soft(D)], __file__, meta, subtitle=SUBTITLE, footer=FOOTER)
