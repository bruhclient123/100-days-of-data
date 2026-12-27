"""Day 027 as a Dash app: the occupancy forecast with free choices of hotel, look-ahead and promotion threshold.

    pip install -r requirements.txt
    python days/day-027/app.py      # then open http://127.0.0.1:8050

The figures come from chart.py and the forecasts from the CSVs saved in this folder.
Dash adds what the static page can't do: any promotion threshold, a planning
list for a chosen month, and a view of which inputs the model relies on.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import plotly.graph_objects as go
from dash import Dash, Input, Output, callback, dash_table, dcc, html

import chart  # noqa: E402  (nothing is downloaded or trained on import)
from theme import BG, GRID, MUTED, PALETTE, TEXT

D = chart.load_saved()
MONTHS = [str(p) for p in sorted(D["bt"].stay_date.dt.to_period("M").unique())]


def plan(hotel: str, h: int, month: str, threshold: int):
    """Nights in a month forecast below the threshold, with the 80% range and what happened."""
    g = D["bt"].query("hotel == @hotel and h == @h")
    g = g[(g.stay_date.dt.to_period("M").astype(str) == month) & (g.gbm < g.peak_so_far * threshold / 100)]
    return [{"Night": f"{r.stay_date:%a %b %-d}", "On the books": r.on_books, "Forecast": round(r.gbm), "80% range": f"{r.lo:.0f} to {r.hi:.0f}",
             "Forecast, % of busiest": f"{r.gbm / r.peak_so_far:.0%}", "What happened": r.occupied} for r in g.itertuples()]


def fig_importance(h: int) -> go.Figure:
    i = D["importance"].query("h == @h").sort_values("mae_rise")
    fig = go.Figure(go.Bar(x=i.mae_rise, y=i.group, orientation="h", marker_color=PALETTE[0], text=[f"{v:+.1f}" for v in i.mae_rise], textposition="outside",
                           cliponaxis=False, hovertemplate="%{y}: average miss changes by %{x:+.2f} rooms<extra></extra>"))
    fig.update_layout(height=340, title=f"What the model relies on, {h} days ahead", margin=dict(l=190), xaxis_title="Rise in average miss when shuffled, rooms")
    return fig


app = Dash(__name__, title="Day 027 · Hotel occupancy forecast")
label = {"color": MUTED, "fontSize": "13px", "marginBottom": "4px"}
box = {"flex": "1 1 240px"}
app.layout = html.Div(style={"background": BG, "color": TEXT, "fontFamily": "Inter, system-ui, sans-serif", "padding": "24px", "minHeight": "100vh"}, children=[
    html.H2(chart.meta["title"], style={"margin": "0 0 6px"}),
    html.P("Rolling backtest on nights from January to August 2017.", style={"color": MUTED}),
    html.Div(style={"display": "flex", "gap": "28px", "flexWrap": "wrap"}, children=[
        html.Div([html.Div("Hotel", style=label), dcc.RadioItems(id="hotel", options=chart.HOTELS, value="City Hotel", inline=True)], style=box),
        html.Div([html.Div("Days ahead", style=label), dcc.RadioItems(id="h", options=chart.HORIZONS, value=28, inline=True)], style=box),
        html.Div([html.Div("Month to plan", style=label), dcc.Dropdown(id="month", options=MONTHS, value=MONTHS[1], clearable=False, style={"color": BG})], style=box),
        html.Div([html.Div("Promote nights forecast below, % of busiest night", style=label), dcc.Slider(id="threshold", min=50, max=95, step=5, value=80)], style=box),
    ]),
    dcc.Graph(id="nights"),
    html.H4("Nights to promote"),
    dash_table.DataTable(id="plan", style_header={"backgroundColor": GRID, "color": TEXT, "border": "none"},
                         style_cell={"backgroundColor": BG, "color": TEXT, "border": f"1px solid {GRID}", "fontFamily": "inherit", "padding": "6px"}, page_size=12),
    dcc.Graph(id="gap"), dcc.Graph(id="soft"), dcc.Graph(id="importance"),
    html.P("Data: hotel booking demand (Antonio, Almeida and Nunes, 2019, via TidyTuesday). Real, anonymized bookings.",
           style={"color": MUTED, "fontSize": "12px", "borderTop": f"1px solid {GRID}", "paddingTop": "8px"}),
])


@callback(Output("nights", "figure"), Output("gap", "figure"), Input("hotel", "value"), Input("h", "value"))
def update_hotel(hotel, h):
    return chart.fig_nights(D, hotel, h, menus=False), chart.fig_gap(D, hotel, h, menus=False)


@callback(Output("soft", "figure"), Output("importance", "figure"), Input("h", "value"))
def update_horizon(h):
    return chart.fig_soft(D, h, menus=False), fig_importance(h)


@callback(Output("plan", "data"), Input("hotel", "value"), Input("h", "value"), Input("month", "value"), Input("threshold", "value"))
def update_plan(hotel, h, month, threshold):
    return plan(hotel, h, month, threshold)


if __name__ == "__main__":
    app.run(debug=False)
