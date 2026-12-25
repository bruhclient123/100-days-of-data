"""Day 025 as a Dash app: the re-inspection report with borough and cuisine filters.

    pip install -r requirements.txt
    python days/day-025/app.py      # then open http://127.0.0.1:8050

The figures come from chart.py and the data from the small CSVs saved in this folder.
Dash adds what the static page can't do: a cuisine filter on the flow, and a
cuisine comparison for the chosen borough with a minimum group size.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import plotly.graph_objects as go
from dash import Dash, Input, Output, callback, dcc, html

import chart  # noqa: E402  (nothing is downloaded or saved on import)
from theme import BG, GRID, MUTED, PALETTE, TEXT

D = chart.load_saved()
size = D["cycles"].cuisine.value_counts()
CUISINES = ["All cuisines", *sorted(size[size >= 300].index)]


def cuisine_scatter(boro: str, min_fixed: int) -> go.Figure:
    """Cuisines by how often they fail a first visit and how often a fix fails to last."""
    c = chart.pick(D["cycles"], boro)
    fixed = c[(c.path == chart.PATHS[1]) & (c.followed == 1)]
    t = c.groupby("cuisine").agg(cycles=("score", "size"), first_fail=("score", lambda s: 100 * (s >= 14).mean()))
    t["fixed"] = fixed.groupby("cuisine").size()
    t["again"] = fixed.groupby("cuisine").next_score.agg(lambda s: 100 * (s >= 14).mean())
    t = t[t.fixed >= min_fixed].reset_index()
    fig = go.Figure(go.Scatter(
        x=t.first_fail, y=t.again, mode="markers+text", text=t.cuisine, textposition="top center", textfont=dict(size=11, color=MUTED),
        marker=dict(size=t.fixed, sizemode="area", sizeref=max(t.fixed.max() if len(t) else 1, 1) / 900, sizemin=5, color=PALETTE[0], opacity=0.75),
        customdata=t[["cycles", "fixed"]],
        hovertemplate="<b>%{text}</b><br>%{x:.0f}% fail a first visit (%{customdata[0]:,.0f} cycles)<br>"
                      "%{y:.0f}% of fixes fail next time (%{customdata[1]:,.0f} followed)<extra></extra>"))
    fig.update_layout(title=f"Cuisines with at least {min_fixed} fixes followed ({boro})", height=520,
                      xaxis=dict(title="% failing a first visit", ticksuffix="%"), yaxis=dict(title="% of fixes that fail next time", ticksuffix="%"))
    return fig


app = Dash(__name__, title="Day 025 · Restaurant re-inspections")
label = {"color": MUTED, "fontSize": "13px", "marginBottom": "4px"}
drop = {"color": "#0b0f17"}
app.layout = html.Div(style={"background": BG, "color": TEXT, "fontFamily": "Inter, system-ui, sans-serif", "padding": "24px", "minHeight": "100vh"}, children=[
    html.H2(chart.meta["title"], style={"margin": "0 0 6px"}),
    html.P("Borough and cuisine filter the tiles and the flow. The 'so what' lines describe the whole city.", style={"color": MUTED}),
    html.Div(style={"display": "flex", "gap": "24px", "flexWrap": "wrap"}, children=[
        html.Div(style={"flex": "1 1 200px"}, children=[html.Div("Borough", style=label), dcc.Dropdown(id="boro", options=chart.BOROS, value=chart.BOROS[0], clearable=False, style=drop)]),
        html.Div(style={"flex": "1 1 200px"}, children=[html.Div("Cuisine", style=label), dcc.Dropdown(id="cuisine", options=CUISINES, value=CUISINES[0], clearable=False, style=drop)]),
    ]),
    dcc.Graph(id="flow"),
    html.Div("Fewest fixes a cuisine needs to be shown", style=label), dcc.Slider(id="min_fixed", min=20, max=200, step=20, value=60),
    dcc.Graph(id="cuisines"),
    dcc.RadioItems(id="stage", options=[{"label": " First visits", "value": "first"}, {"label": " Re-inspections", "value": "re"}], value="first", inline=True),
    dcc.Graph(id="scores"),
    dcc.RadioItems(id="view", options=[{"label": " " + k, "value": v} for k, v in chart.VIEWS.items()], value="next", inline=True),
    dcc.Graph(id="problems"), dcc.Graph(figure=chart.fig_tiers(D)),
    html.P("Data: NYC DOHMH restaurant inspection results, a random sample of 300,000 violation rows via TidyTuesday. Day 025 of 100 Days of Data.",
           style={"color": MUTED, "fontSize": "12px", "borderTop": f"1px solid {GRID}", "paddingTop": "8px"}),
])


@callback(Output("flow", "figure"), Input("boro", "value"), Input("cuisine", "value"))
def update_flow(boro, cuisine):
    return chart.fig_flow(D, boro, cuisine, menus=False)


@callback(Output("cuisines", "figure"), Input("boro", "value"), Input("min_fixed", "value"))
def update_cuisines(boro, min_fixed):
    return cuisine_scatter(boro, min_fixed)


@callback(Output("scores", "figure"), Input("stage", "value"))
def update_scores(stage):
    return chart.fig_scores(D, stage, menus=False)


@callback(Output("problems", "figure"), Input("view", "value"))
def update_problems(view):
    return chart.fig_problems(D, view, menus=False)


if __name__ == "__main__":
    app.run(debug=False)
