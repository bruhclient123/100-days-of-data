"""Day 032 as a Dash app: is search group A really better, or was it recorded differently?

    pip install -r requirements.txt
    python days/day-032/app.py      # then open http://127.0.0.1:8050

The figures come from chart.py and the data from the small CSVs saved in this folder.
Dash adds two what-ifs the static page can't do: how many missing sessions would erase
group A's lead, and what fixing some of the empty searches could be worth.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dash import Dash, Input, Output, callback, dcc, html

import chart  # noqa: E402  (nothing is downloaded or saved on import)
from theme import BG, GRID, MUTED, TEXT

D = chart.load_saved()

app = Dash(__name__, title="Day 032 · Search log audit")
label = {"color": MUTED, "fontSize": "13px", "margin": "10px 0 4px"}
drop = {"color": "#0b0f17"}
cell = {"flex": "1 1 300px"}
percent = {v: f"{v}%" for v in (0, 25, 50, 75, 95)}
app.layout = html.Div(style={"background": BG, "color": TEXT, "fontFamily": "Inter, system-ui, sans-serif", "padding": "24px", "minHeight": "100vh"}, children=[
    html.H2(chart.meta["title"], style={"margin": "0 0 6px"}),
    html.P("Move the sliders to test how fragile the headline is.", style={"color": MUTED}),
    dcc.Graph(figure=chart.fig_kpis(D)),
    dcc.Graph(figure=chart.fig_lengths(D)),
    html.Div("Share of group A's sessions that the log left out", style=label),
    dcc.Slider(id="missing", min=0, max=95, step=1, value=72, marks=percent),
    dcc.Graph(id="whatif"),
    dcc.Graph(figure=chart.fig_yardsticks(D)),
    html.Div("Daily measure", style=label),
    dcc.Dropdown(id="metric", options=[{"label": v[0], "value": k} for k, v in chart.DAILY.items()], value="ctr", clearable=False, style=drop),
    dcc.Graph(id="daily"),
    html.Div(style={"display": "flex", "gap": "24px", "flexWrap": "wrap"}, children=[
        html.Div(style=cell, children=[html.Div("Period", style=label), dcc.RadioItems(id="period", options=[{"label": f" {p} ", "value": p} for p in chart.PERIODS], value=list(chart.PERIODS)[0])]),
        html.Div(style=cell, children=[html.Div("Share of empty searches fixed", style=label), dcc.Slider(id="fixed", min=0, max=100, step=5, value=50, marks={v: f"{v}%" for v in (0, 25, 50, 75, 100)})]),
    ]),
    dcc.Graph(id="funnel"),
    html.P("Data: anonymous search events published by the Wikimedia Foundation's Discovery team, March 1-8, 2016. Day 032 of 100 Days of Data.",
           style={"color": MUTED, "fontSize": "12px", "borderTop": f"1px solid {GRID}", "paddingTop": "8px"}),
])


@callback(Output("whatif", "figure"), Input("missing", "value"))
def update_whatif(missing):
    return chart.fig_whatif(D, missing / 100)


@callback(Output("daily", "figure"), Input("metric", "value"))
def update_daily(metric):
    return chart.fig_daily(D, metric, menus=False)


@callback(Output("funnel", "figure"), Input("period", "value"), Input("fixed", "value"))
def update_funnel(period, fixed):
    return chart.fig_funnel(D, period, menus=False, fixed=fixed / 100)


if __name__ == "__main__":
    app.run(debug=False)
