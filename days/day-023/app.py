"""Day 023 as a Dash app: the collections dashboard with free choices of capacity and cost.

    pip install -r requirements.txt
    python days/day-023/app.py      # then open http://127.0.0.1:8050

The figures come from chart.py and the scores from the CSVs saved in this folder.
Dash adds what the static page can't do: any cost ratio, a call list, a check
that calls fall evenly by sex and age, and the network's training curve.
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


def fig_fairness(budget: int) -> go.Figure:
    f = chart.fairness(D, budget)
    fig = go.Figure()
    for col, name, color in (("defaults_caught", "Defaults caught", PALETTE[0]), ("called_but_paid", "Called but would have paid", PALETTE[4])):
        fig.add_trace(go.Bar(x=f.index, y=f[col] * 100, name=name, marker_color=color, text=[f"{v:.0f}%" for v in f[col] * 100], textposition="outside",
                             customdata=f.accounts, hovertemplate="<b>%{x}</b> (%{customdata:,} accounts)<br>%{y:.1f}%<extra>" + name + "</extra>"))
    fig.update_layout(height=420, barmode="group", title=f"Do calls fall evenly by group? Network, {budget}% of accounts called",
                      yaxis=dict(title="Share of group", ticksuffix="%", range=[0, 100]), legend=dict(orientation="h", y=-0.12, x=0))
    return fig


def fig_training() -> go.Figure:
    h = D["training_history"]
    fig = go.Figure()
    for col, name, color in (("train_loss", "Training accounts", MUTED), ("val_loss", "Validation accounts", PALETTE[0])):
        fig.add_trace(go.Scatter(x=h.epoch, y=h[col], name=name, line=dict(color=color, width=2.5), hovertemplate="%{y:.4f}"))
    fig.add_vline(x=D["info"]["epochs_kept"], line=dict(color=TEXT, dash="dash", width=1.5), annotation_text="weights kept")
    fig.update_layout(height=380, hovermode="x unified", title="How the network learned", xaxis_title="Epoch", yaxis_title="Log loss",
                      legend=dict(orientation="h", y=-0.22, x=0))
    return fig


app = Dash(__name__, title="Day 023 · Credit-risk dashboard")
label = {"color": MUTED, "fontSize": "13px", "marginBottom": "4px"}
drop = {"color": "#0b0f17"}
box = {"flex": "1 1 260px"}
app.layout = html.Div(style={"background": BG, "color": TEXT, "fontFamily": "Inter, system-ui, sans-serif", "padding": "24px", "minHeight": "100vh"}, children=[
    html.H2(chart.meta["title"], style={"margin": "0 0 6px"}),
    html.P("Call capacity drives the tiles, the call list and the fairness check. All results are for 5,993 test accounts.", style={"color": MUTED}),
    html.Div(style={"display": "flex", "gap": "28px", "flexWrap": "wrap"}, children=[
        html.Div([html.Div("Call capacity, % of accounts", style=label), dcc.RadioItems(id="budget", options=chart.BUDGETS, value=30, inline=True)], style=box),
        html.Div([html.Div("Test metric", style=label), dcc.Dropdown(id="metric", options=list(chart.METRIC_NOTES), value="ROC AUC", clearable=False, style=drop)], style=box),
        html.Div([html.Div("A missed default costs this many unneeded calls", style=label), dcc.Slider(id="ratio", min=1, max=20, step=1, value=5, marks={k: str(k) for k in (1, 5, 10, 20)})], style=box),
    ]),
    dcc.Graph(id="calls"),
    html.H4("Top of the call list (network)"),
    dash_table.DataTable(id="list", style_header={"backgroundColor": GRID, "color": TEXT, "border": "none"},
                         style_cell={"backgroundColor": BG, "color": TEXT, "border": f"1px solid {GRID}", "fontFamily": "inherit", "padding": "6px"}, page_size=10),
    dcc.Graph(id="quality"), dcc.Graph(id="decision"), dcc.Graph(id="fair"), dcc.Graph(figure=fig_training()),
    html.P("Data: Default of Credit Card Clients (Yeh, 2009, UCI Machine Learning Repository, CC BY 4.0). A study project, not a tool for real credit decisions.",
           style={"color": MUTED, "fontSize": "12px", "borderTop": f"1px solid {GRID}", "paddingTop": "8px"}),
])


@callback(Output("calls", "figure"), Output("list", "data"), Output("fair", "figure"), Input("budget", "value"))
def update_capacity(budget):
    t = D["test_scores"]
    top = t.iloc[chart.call_order(t, "nn")[:round(len(t) * budget / 100)]]
    rows = [{"Account": r.id, "Predicted risk": f"{r.nn:.0%}", "Months behind": max(r.status_now, 0), "Balance (NT$)": f"{r.balance_now:,}",
             "Credit limit (NT$)": f"{r.credit_limit:,.0f}"} for r in top.itertuples()]
    return chart.fig_calls(D, budget, menus=False), rows, fig_fairness(budget)


@callback(Output("quality", "figure"), Input("metric", "value"))
def update_metric(metric):
    return chart.fig_quality(D, metric, menus=False)


@callback(Output("decision", "figure"), Input("ratio", "value"))
def update_cost(ratio):
    return chart.fig_decision(D, ratio, menus=False)


if __name__ == "__main__":
    app.run(debug=False)
