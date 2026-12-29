"""Day 029 as a Dash app: price against message in a randomized loan mailing.

    pip install -r requirements.txt
    python days/day-029/app.py      # then open http://127.0.0.1:8050

The figures come from chart.py and the data from the small CSVs saved in this folder.
Dash adds what the static page can't do: change the months of interest and the loss
on bad loans behind "Interest minus losses", and size the next test.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dash import Dash, Input, Output, callback, dcc, html

import chart  # noqa: E402  (nothing is downloaded or saved on import)
from theme import BG, GRID, MUTED, TEXT

D = chart.load_saved()

app = Dash(__name__, title="Day 029 · Loan-offer experiment")
label = {"color": MUTED, "fontSize": "13px", "margin": "10px 0 4px"}
drop = {"color": "#0b0f17"}
cell = {"flex": "1 1 240px"}
app.layout = html.Div(style={"background": BG, "color": TEXT, "fontFamily": "Inter, system-ui, sans-serif", "padding": "24px", "minHeight": "100vh"}, children=[
    html.H2(chart.meta["title"], style={"margin": "0 0 6px"}),
    html.P("Pick an outcome for the price test. The two sliders change only 'Interest minus losses'.", style={"color": MUTED}),
    dcc.Graph(figure=chart.fig_kpis(D)),
    html.Div(style={"display": "flex", "gap": "24px", "flexWrap": "wrap"}, children=[
        html.Div(style=cell, children=[html.Div("Outcome", style=label), dcc.Dropdown(
            id="metric", options=[{"label": v[0], "value": k} for k, v in chart.METRICS.items()], value="net", clearable=False, style=drop)]),
        html.Div(style=cell, children=[html.Div("Months of interest earned on the full balance", style=label), dcc.Slider(id="months", min=1, max=6, step=0.5, value=chart.MULT)]),
        html.Div(style=cell, children=[html.Div("Share of the balance lost when a loan is in collections", style=label), dcc.Slider(
            id="loss", min=0, max=1, step=0.25, value=1, marks={v: f"{v:.0%}" for v in (0, 0.25, 0.5, 0.75, 1)})]),
    ]),
    dcc.Graph(id="price"),
    dcc.RadioItems(id="rounds", options=[{"label": " " + k, "value": k} for k in chart.ROUNDS], value="Rounds 2 and 3 together", inline=True),
    dcc.Graph(id="messages"),
    html.Div(style={"display": "flex", "gap": "24px", "flexWrap": "wrap"}, children=[
        html.Div(style=cell, children=[html.Div("Applications without the change (%)", style=label), dcc.Slider(id="base", min=2, max=20, step=0.5, value=8.5, marks={v: str(v) for v in (2, 5, 10, 15, 20)})]),
        html.Div(style=cell, children=[html.Div("Lift worth finding (points)", style=label), dcc.Slider(id="lift", min=0.2, max=2, step=0.1, value=0.5, marks={v: str(v) for v in (0.2, 0.5, 1, 1.5, 2)})]),
        html.Div(style=cell, children=[html.Div("Power", style=label), dcc.RadioItems(id="power", options=[{"label": f" {p:.0%} ", "value": p} for p in (0.8, 0.9)], value=0.8, inline=True)]),
    ]),
    dcc.Graph(id="sizing"),
    html.P("Data: Bertrand, Karlan, Mullainathan, Shafir and Zinman (2010), Harvard Dataverse, CC0. 'Interest minus losses' is a scenario, not the lender's accounts. Day 029 of 100 Days of Data.",
           style={"color": MUTED, "fontSize": "12px", "borderTop": f"1px solid {GRID}", "paddingTop": "8px"}),
])


@callback(Output("price", "figure"), Input("metric", "value"), Input("months", "value"), Input("loss", "value"))
def update_price(metric, months, loss):
    return chart.fig_price(D, metric, months, loss, menus=False)


@callback(Output("messages", "figure"), Input("rounds", "value"))
def update_messages(rounds):
    return chart.fig_messages(D, rounds, menus=False)


@callback(Output("sizing", "figure"), Input("base", "value"), Input("lift", "value"), Input("power", "value"))
def update_sizing(base, lift, power):
    return chart.fig_power(D, base, lift, power)


if __name__ == "__main__":
    app.run(debug=False)
