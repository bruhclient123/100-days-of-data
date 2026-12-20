"""Day 019 as a Dash app: the NYC COVID hospital-admissions forecast dashboard.

    pip install -r requirements.txt -r requirements-ml.txt
    python days/day-019/app.py      # then open http://127.0.0.1:8050

The model training and figure code live in chart.py; this file adds Dash controls
(a forecast-origin slider, a model picker, a metric radio and a horizon dropdown)
whose callbacks rebuild the figures.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import plotly.graph_objects as go
from dash import Dash, Input, Output, callback, dcc, html

import chart  # noqa: E402  (trains the models; nothing is saved on import)
from theme import BG, GRID, MUTED, TEXT

R = chart.run()
P = R["test_pred"]
ORIGINS = sorted(P.origin.unique())
METRICS = {"MAE": "Mean absolute error", "RMSE": "Root mean squared error", "MASE": "MASE",
           "MAPE": "Mean absolute % error", "DIR": "Big moves called in the right direction (%)"}


def replay_figure(origin_idx: int, model: str) -> go.Figure:
    """One forecast origin: history known at the time, the chosen model's 1–4 week path, and what happened."""
    o = ORIGINS[origin_idx]
    y = R["y"]
    hist = y[y.index >= "2023-06-01"]
    S = P[P.origin == o].sort_values("h")
    x = [o] + list(S.target_week)
    y0 = float(y.loc[o])
    fig = go.Figure([
        go.Scatter(x=hist.index, y=hist.values, mode="lines", line=dict(color="#334155", width=1.5), name="Full history"),
        go.Scatter(x=hist[hist.index <= o].index, y=hist[hist.index <= o].values, mode="lines",
                   line=dict(color=TEXT, width=2.5), name="Known at the origin"),
        go.Scatter(x=x, y=[y0] + list(S[model]), mode="lines+markers", line=dict(color=chart.COLORS[model], width=3),
                   name=f"{model} forecast"),
        go.Scatter(x=list(S.target_week), y=list(S.y_true), mode="markers", name="What actually happened",
                   marker=dict(color=chart.WAVE, size=9, symbol="circle-open", line=dict(width=2))),
    ])
    fig.update_layout(title=f"Forecast from the week ending {pd.Timestamp(o):%b %d, %Y}", height=460,
                      yaxis=dict(title="Weekly admissions", rangemode="tozero"),
                      legend=dict(orientation="h", y=-0.15))
    return fig


def scorecard_figure(metric: str) -> go.Figure:
    S = R["scores"]
    fig = go.Figure([go.Bar(x=[f"{h} wk" for h in S[S.model == m].h], y=S[S.model == m][metric], name=m,
                            marker_color=chart.COLORS[m]) for m in chart.MODELS])
    fig.update_layout(title=f"Test period: {METRICS[metric]} by horizon", barmode="group", height=420,
                      legend=dict(orientation="h", y=1.08))
    return fig


def track_figure(h: int) -> go.Figure:
    fig = chart.fig_track(R)
    per_h = len(fig.data) // len(chart.HORIZONS)
    i = chart.HORIZONS.index(h)
    for j, tr in enumerate(fig.data):
        tr.visible = i * per_h <= j < (i + 1) * per_h
    fig.update_layout(updatemenus=[])
    return fig


app = Dash(__name__, title="Day 019 · NYC COVID hospital forecasts")
label = {"color": MUTED, "fontSize": "13px", "marginBottom": "4px"}
app.layout = html.Div(style={"background": BG, "color": TEXT, "fontFamily": "Inter, system-ui, sans-serif",
                             "padding": "24px", "minHeight": "100vh"}, children=[
    html.H2(chart.meta["title"], style={"margin": "0 0 6px"}),
    html.P("Pick a forecast origin and a model to see what it predicted; switch the metric and the horizon below.",
           style={"color": MUTED}),
    html.Div(style={"display": "flex", "gap": "24px", "flexWrap": "wrap"}, children=[
        html.Div(style={"flex": "1 1 220px"}, children=[html.Div("Model", style=label), dcc.Dropdown(
            id="model", options=chart.MODELS, value=R["best"], clearable=False, style={"color": "#0b0f17"})]),
        html.Div(style={"flex": "3 1 400px"}, children=[html.Div("Forecast origin", style=label), dcc.Slider(
            id="origin", min=0, max=len(ORIGINS) - 1, step=1, value=ORIGINS.index(pd.Timestamp("2024-07-06")),
            marks={i: f"{pd.Timestamp(o):%b %Y}" for i, o in enumerate(ORIGINS) if i % 13 == 0})]),
    ]),
    dcc.Graph(id="replay"),
    html.Div("Metric", style=label),
    dcc.RadioItems(id="metric", options=[{"label": v, "value": k} for k, v in METRICS.items()], value="MAE",
                   inline=True, inputStyle={"marginRight": "4px", "marginLeft": "12px"}),
    dcc.Graph(id="scorecard"),
    html.Div("Horizon", style=label),
    dcc.Dropdown(id="horizon", options=[{"label": f"{h} week{'s' if h > 1 else ''} ahead", "value": h}
                                        for h in chart.HORIZONS], value=2, clearable=False,
                 style={"color": "#0b0f17", "maxWidth": "240px"}),
    dcc.Graph(id="track"),
    html.P(style={"color": MUTED, "fontSize": "12px", "borderTop": f"1px solid {GRID}", "paddingTop": "8px"},
           children="Data: NYC DOHMH coronavirus-data (trends/data-by-day.csv). Day 019 of 100 Days of Data."),
])


@callback(Output("replay", "figure"), Input("origin", "value"), Input("model", "value"))
def update_replay(origin_idx, model):
    return replay_figure(origin_idx, model)


@callback(Output("scorecard", "figure"), Input("metric", "value"))
def update_scorecard(metric):
    return scorecard_figure(metric)


@callback(Output("track", "figure"), Input("horizon", "value"))
def update_track(h):
    return track_figure(h)


if __name__ == "__main__":
    app.run(debug=False)
