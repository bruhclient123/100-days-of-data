"""Day 021 as a Dash app: the retail performance and retention dashboard with global filters.

    pip install -r requirements.txt
    python days/day-021/app.py      # then open http://127.0.0.1:8050

The figures come from chart.py and the data from the small CSVs saved in this folder.
Dash adds what the static page can't do: one market filter for every view, and a
call list of customers for the chosen segment.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import plotly.graph_objects as go
from dash import Dash, Input, Output, callback, dcc, html

import chart  # noqa: E402  (nothing is downloaded or saved on import)
from theme import BG, GRID, MUTED, TEXT

D = chart.load_saved()
MONTHS = sorted(D["monthly"].month.unique())[1:]


def call_list(market: str, segment: str, n: int) -> go.Figure:
    """The n biggest customers in a segment: who to contact first."""
    c = chart.in_market(D["customers"], market)
    c = c[c.segment == segment].nlargest(n, "net_sales")
    fig = go.Figure(go.Bar(y=["#" + x for x in c.customer], x=c.net_sales, orientation="h",
                           marker_color=chart.SEG_COLORS[segment], customdata=c[["orders", "days_since_last"]],
                           hovertemplate="Customer %{y}<br>£%{x:,.0f} net sales<br>%{customdata[0]} orders, "
                                         "last one %{customdata[1]} days before 1 Dec 2011<extra></extra>"))
    fig.update_layout(title=f"Top {len(c)} {segment.lower()} customers by net sales ({market})", height=120 + 26 * max(len(c), 1),
                      yaxis=dict(autorange="reversed", type="category"), xaxis=dict(tickprefix="£", title="Net sales, Dec 2010 to Nov 2011"))
    return fig


app = Dash(__name__, title="Day 021 · Retail retention dashboard")
label = {"color": MUTED, "fontSize": "13px", "marginBottom": "4px"}
drop = {"color": "#0b0f17"}
app.layout = html.Div(style={"background": BG, "color": TEXT, "fontFamily": "Inter, system-ui, sans-serif", "padding": "24px",
                             "minHeight": "100vh"}, children=[
    html.H2(chart.meta["title"], style={"margin": "0 0 6px"}),
    html.P("The market filter applies to every view. The 'so what' lines describe all markets together.", style={"color": MUTED}),
    html.Div(style={"display": "flex", "gap": "24px", "flexWrap": "wrap"}, children=[
        html.Div([html.Div("Market", style=label), dcc.RadioItems(id="market", options=["All", "UK", "International"], value="All", inline=True)]),
        html.Div(style={"flex": "1 1 200px"}, children=[html.Div("Month", style=label), dcc.Dropdown(
            id="month", options=[{"label": f"{pd.Timestamp(m):%B %Y}", "value": f"{pd.Timestamp(m):%Y-%m-%d}"} for m in MONTHS],
            value="2011-11-01", clearable=False, style=drop)]),
        html.Div(style={"flex": "1 1 200px"}, children=[html.Div("Cohort measure", style=label), dcc.Dropdown(
            id="measure", options=[{"label": "Customers who came back", "value": "customers"}, {"label": "Sales kept", "value": "sales"}],
            value="customers", clearable=False, style=drop)]),
    ]),
    dcc.Graph(id="kpis"), dcc.Graph(id="cohorts"), dcc.Graph(id="segments"),
    html.Div(style={"display": "flex", "gap": "24px", "flexWrap": "wrap"}, children=[
        html.Div(style={"flex": "1 1 200px"}, children=[html.Div("Segment", style=label), dcc.Dropdown(
            id="segment", options=chart.SEGMENTS, value="Slipping", clearable=False, style=drop)]),
        html.Div(style={"flex": "2 1 300px"}, children=[html.Div("Customers to list", style=label), dcc.Slider(id="n", min=5, max=30, step=5, value=15)]),
    ]),
    dcc.Graph(id="calls"),
    html.P("Data: Online Retail (Chen, 2015, UCI Machine Learning Repository, CC BY 4.0). Day 021 of 100 Days of Data.",
           style={"color": MUTED, "fontSize": "12px", "borderTop": f"1px solid {GRID}", "paddingTop": "8px"}),
])


@callback(Output("kpis", "figure"), Input("market", "value"), Input("month", "value"))
def update_kpis(market, month):
    return chart.fig_kpis(D, market, month, menus=False)


@callback(Output("cohorts", "figure"), Input("market", "value"), Input("measure", "value"))
def update_cohorts(market, measure):
    fig = chart.fig_cohorts(D, menus=False)
    fig.update_traces(**chart.heat_args(D, market, measure))
    return fig


@callback(Output("segments", "figure"), Input("market", "value"))
def update_segments(market):
    return chart.fig_segments(D, market)


@callback(Output("calls", "figure"), Input("market", "value"), Input("segment", "value"), Input("n", "value"))
def update_calls(market, segment, n):
    return call_list(market, segment, n)


if __name__ == "__main__":
    app.run(debug=False)
