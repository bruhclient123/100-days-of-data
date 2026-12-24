"""Day 023 — Who should the bank call first? A neural network against a one-line rule.

30,000 real credit-card accounts, six months of bills and payments each, and
whether the holder defaulted the month after. model.py builds the features in
DuckDB SQL and trains a status lookup, a logistic regression, gradient boosting
and a PyTorch GRU. This file turns the held-out scores into a collections
dashboard: how many defaults each approach catches for a given call capacity,
how good the probabilities are, and where to stop calling.

    python days/day-023/chart.py            # redraw from the saved scores
    python days/day-023/chart.py --train    # download, train, test, then draw
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import duckdb
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

import plotly_theme  # noqa: F401  (registers and enables the "midnight" Plotly template)
from publish import save_plotly_day
from theme import MUTED, PALETTE, TEXT

HERE = Path(__file__).resolve().parent
NAMES = {"nn": "Neural network", "gb": "Gradient boosting", "lr": "Logistic regression", "rule": "Rule: most months behind"}
COLORS = {"nn": PALETTE[0], "gb": PALETTE[1], "lr": PALETTE[3], "rule": PALETTE[4]}
BUDGETS = [5, 10, 20, 30, 40]
COST_RATIOS = [3, 5, 10]

# Rank the test accounts for each approach and count what the first N calls would reach.
# The rule sorts by months behind, then by the largest balance.
# nn_x_balance ranks by money at risk: the network's probability times the balance owed.
SQL_CALLS = """
WITH scores AS (
  UNPIVOT (SELECT id, defaulted, balance_now, status_now, status_now::DOUBLE AS rule, lr, gb, nn,
                  nn * greatest(balance_now, 0) AS nn_x_balance FROM test)
  ON rule, lr, gb, nn, nn_x_balance INTO NAME model VALUE score
), ranked AS (
  SELECT *, row_number() OVER (PARTITION BY model ORDER BY score DESC, balance_now DESC, id) AS call_no,
            count(*)     OVER (PARTITION BY model) AS accounts
  FROM scores
), budgets AS (SELECT unnest([5, 10, 20, 30, 40]) AS budget)
SELECT budget, model,
       count(*)                                                       AS calls,
       sum(defaulted)                                                 AS caught,
       avg(defaulted)                                                 AS hit_rate,
       sum(defaulted) / (SELECT sum(defaulted) FROM test)             AS share_caught,
       sum(CASE WHEN defaulted = 1 THEN balance_now ELSE 0 END) / 1e6 AS balance_reached,
       sum(CASE WHEN defaulted = 1 AND status_now <= 0 THEN 1 ELSE 0 END) AS caught_not_behind
FROM ranked JOIN budgets ON call_no <= round(accounts * budget / 100)
GROUP BY ALL ORDER BY budget, model
"""


def load_saved() -> dict:
    D = {n: pd.read_csv(HERE / f"{n}.csv") for n in ("test_scores", "validation_scores", "metrics", "importance", "training_history")}
    D["info"] = json.loads((HERE / "model_info.json").read_text())
    con = duckdb.connect()
    con.register("test", D["test_scores"])
    D["calls"] = con.sql(SQL_CALLS).df()
    return D


# ---------------------------------------------------------------- measures
def call_order(d: pd.DataFrame, model: str) -> np.ndarray:
    score = d.status_now if model == "rule" else d[model]
    return np.lexsort([d.id.values, -d.balance_now.values, -score.values])


def gains(d: pd.DataFrame, model: str) -> np.ndarray:
    """Defaults reached after 0, 1, 2 ... N calls."""
    return np.r_[0, d.defaulted.values[call_order(d, model)].cumsum()]


def cost_curve(d: pd.DataFrame, model: str, ratio: float) -> np.ndarray:
    """Total cost after each number of calls. An unneeded call costs 1, a missed default costs `ratio`."""
    got = gains(d, model)
    calls = np.arange(len(got))
    return (calls - got) + ratio * (got[-1] - got)


def cutoffs(D: dict, ratio: float) -> pd.DataFrame:
    """Pick the share to call on validation accounts, then price it on the test accounts."""
    v, t, rows = D["validation_scores"], D["test_scores"], []
    for m in NAMES:
        share = cost_curve(v, m, ratio).argmin() / len(v)
        c = cost_curve(t, m, ratio)
        rows.append({"model": m, "share": share, "cost": c[round(share * len(t))] / len(t) * 1000})
    return pd.DataFrame(rows).set_index("model")


def calibration(d: pd.DataFrame, model: str) -> pd.DataFrame:
    groups = d[model] if model == "rule" else pd.qcut(d[model], 10, duplicates="drop")
    return d.groupby(groups, observed=True).agg(predicted=(model, "mean"), actual=("defaulted", "mean"), n=("id", "size")).reset_index(drop=True)


def bootstrap_calls(D: dict, reps: int = 1000) -> pd.DataFrame:
    """Network minus rule: extra defaults caught at each capacity, with a paired 95% interval."""
    t, rng = D["test_scores"], np.random.default_rng(23)
    out = {b: [] for b in BUDGETS}
    for _ in range(reps):
        s = t.iloc[rng.integers(0, len(t), len(t))]
        a, r = gains(s, "nn"), gains(s, "rule")
        for b in BUDGETS:
            n = round(len(t) * b / 100)
            out[b].append(a[n] - r[n])
    c = D["calls"].pivot(index="budget", columns="model", values="caught")
    return pd.DataFrame([{"budget": b, "extra": c.loc[b, "nn"] - c.loc[b, "rule"], "lo": np.quantile(out[b], .025), "hi": np.quantile(out[b], .975)} for b in BUDGETS])


def fairness(D: dict, budget: int = 20) -> pd.DataFrame:
    """The model never sees sex or age. Do the calls still fall evenly at the chosen capacity?"""
    t = D["test_scores"].copy()
    called = np.zeros(len(t), bool)
    called[call_order(t, "nn")[:round(len(t) * budget / 100)]] = True
    t["called"] = called
    t["Sex"] = t.sex.map({1: "Men", 2: "Women"})
    t["Age"] = pd.cut(t.age, [0, 29, 39, 49, 120], labels=["Under 30", "30-39", "40-49", "50 and over"]).astype(str)
    rows = []
    for g in ("Sex", "Age"):
        for k, d in t.groupby(g):
            rows.append({"group": k, "accounts": len(d), "default_rate": d.defaulted.mean(), "predicted_rate": d.nn.mean(), "called": d.called.mean(),
                         "defaults_caught": d.called[d.defaulted == 1].mean(), "called_but_paid": d.called[d.defaulted == 0].mean(),
                         "hit_rate": d.defaulted[d.called].mean()})
    r = pd.DataFrame(rows).set_index("group")
    return r.loc[["Men", "Women", "Under 30", "30-39", "40-49", "50 and over"]]


# ---------------------------------------------------------------- figures
def heading(title: str, *lines: str) -> dict:
    sub = "<br>".join(f"<span style='font-size:12px;color:{MUTED}'>{t}</span>" for t in lines)
    return dict(text=f"<b>{title}</b><br>{sub}", x=0, xref="container", xanchor="left", y=1, yanchor="top", pad=dict(t=22),
                yref="container", font=dict(size=17))


TILES = [  # column, label, prefix, suffix, format, scale, lower is better
    ("caught", "Defaults caught", "", "", ",.0f", 1, False),
    ("share_caught", "% of all defaults", "", "%", ".1f", 100, False),
    ("hit_rate", "Calls that hit", "", "%", ".1f", 100, False),
    ("unneeded", "Unneeded calls", "", "", ",.0f", 1, True),
    ("caught_not_behind", "Not yet behind", "", "", ",.0f", 1, False),
    ("balance_reached", "Balances reached", "NT$", "M", ".1f", 1, False),
]


def tile_values(D: dict, budget: int, model: str) -> list[float]:
    r = D["calls"].assign(unneeded=lambda c: c.calls - c.caught).query("budget == @budget and model == @model").iloc[0]
    return [float(r[c]) * s for c, *_, s, _ in TILES]


def fig_calls(D: dict, budget: int = 30, menus: bool = True) -> go.Figure:
    t = D["test_scores"]
    fig = make_subplots(rows=4, cols=2, row_heights=[0.13, 0.13, 0.13, 0.61], vertical_spacing=0.07,
                        specs=[[{"type": "indicator"}] * 2] * 3 + [[{"type": "xy", "colspan": 2}, None]])
    now, ref = tile_values(D, budget, "nn"), tile_values(D, budget, "rule")
    for i, (_, label, pre, suf, fmt, _, low) in enumerate(TILES):
        up, down = (PALETTE[5], PALETTE[3]) if low else (PALETTE[3], PALETTE[5])
        fig.add_trace(go.Indicator(
            mode="number+delta", value=now[i],
            number=dict(prefix=pre, suffix=suf, valueformat=fmt, font=dict(size=26, color=TEXT)),
            delta=dict(reference=ref[i], valueformat=fmt, suffix=" pts" if suf == "%" else suf, font=dict(size=13),
                       increasing=dict(color=up), decreasing=dict(color=down)),
            title=dict(text=label, font=dict(size=12, color=MUTED))), row=i // 2 + 1, col=i % 2 + 1)
    n, total = len(t), t.defaulted.sum()
    x = np.unique(np.linspace(0, n, 201).round().astype(int))
    for m in ("rule", "lr", "gb", "nn"):
        g = gains(t, m)[x]
        fig.add_trace(go.Scatter(x=x / n * 100, y=g / total * 100, name=NAMES[m], line=dict(color=COLORS[m], width=3 if m in ("nn", "rule") else 1.5),
                                 customdata=np.c_[x, g],
                                 hovertemplate="%{y:.1f}% of defaults (%{customdata[1]:,} of " + f"{total:,}) in %{{customdata[0]:,}} calls"), row=4, col=1)
    fig.add_trace(go.Scatter(x=[0, 100], y=[0, 100], name="Random order", line=dict(color="#64748b", dash="dot", width=1.5), hoverinfo="skip"), row=4, col=1)

    def line(b):
        return [dict(type="line", x0=b, x1=b, y0=0, y1=1, yref="y domain", xref="x", line=dict(color=TEXT, width=1.5, dash="dash"))]

    a, b = (D["calls"].query("budget == @q and model == 'nn'").share_caught.iloc[0] * 100 - D["calls"].query("budget == @q and model == 'rule'").share_caught.iloc[0] * 100
            for q in (10, 30))
    fig.update_layout(
        height=880, margin=dict(l=55, r=15, t=165, b=95), hovermode="x unified", shapes=line(budget),
        title=heading("How many defaults can calls reach?",
                      f"So what: at 10% of accounts, the rule ties ({a:+.1f} pts).",
                      f"Calling 30%, the network catches {b:.1f} pts more.",
                      "Tiles: neural network, and its gap to the rule."),
        legend=dict(orientation="h", y=-0.13, x=0, yanchor="top"),
        xaxis=dict(title="Accounts called, % (riskiest first)", range=[0, 100], ticksuffix="%", unifiedhovertitle=dict(text="%{x:.1f}% of accounts called")),
        yaxis=dict(title="Defaults caught", range=[0, 101], ticksuffix="%"))
    if menus:
        buttons = [dict(label=f"Call {q}% ({round(n * q / 100):,} accounts)", method="update", args=[
            {"value": tile_values(D, q, "nn"), "delta.reference": tile_values(D, q, "rule")}, {"shapes": line(q)}, list(range(6))]) for q in BUDGETS]
        fig.update_layout(updatemenus=[dict(type="dropdown", x=0, xanchor="left", y=1.05, yanchor="bottom", buttons=buttons, active=BUDGETS.index(budget))])
    return fig


METRIC_NOTES = {"ROC AUC": "higher is better", "PR AUC": "higher is better",
                "Log loss": "lower is better", "Brier score": "lower is better"}


def metric_args(D: dict, metric: str) -> dict:
    m = D["metrics"].query("metric == @metric").set_index("model").loc[list(NAMES)]
    return dict(x=m.value.values, error=(m.hi - m.value).values, errorminus=(m.value - m.lo).values, text=[f"{v:.3f}" for v in m.value],
                range=[float(m.lo.min() - 0.25 * (m.hi.max() - m.lo.min())), float(m.hi.max() + 0.12 * (m.hi.max() - m.lo.min()))])


def fig_quality(D: dict, metric: str = "ROC AUC", menus: bool = True) -> go.Figure:
    fig = make_subplots(rows=2, cols=1, row_heights=[0.36, 0.64], vertical_spacing=0.17)
    a = metric_args(D, metric)
    fig.add_trace(go.Scatter(x=a["x"], y=[NAMES[m].replace("Rule: most months behind", "Status lookup") for m in NAMES], mode="markers+text", text=a["text"], textposition="top center",
                             marker=dict(size=13, color=[COLORS[m] for m in NAMES]), showlegend=False, textfont=dict(color=TEXT, size=12),
                             error_x=dict(type="data", array=a["error"], arrayminus=a["errorminus"], color="#94a3b8", thickness=1.5, width=5),
                             hovertemplate="<b>%{y}</b><br>%{x:.4f} (95% interval +%{error_x.array:.4f} / -%{error_x.arrayminus:.4f})<extra></extra>"), row=1, col=1)
    fig.add_trace(go.Scatter(x=[0, 100], y=[0, 100], mode="lines", line=dict(color="#64748b", dash="dot"), name="Perfect", hoverinfo="skip"), row=2, col=1)
    for m in NAMES:
        c = calibration(D["test_scores"], m)
        fig.add_trace(go.Scatter(x=c.predicted * 100, y=c.actual * 100, mode="lines+markers", name=NAMES[m].replace("Rule: most months behind", "Status lookup"),
                                 line=dict(color=COLORS[m], width=2.5 if m == "nn" else 1.5), marker=dict(size=7), customdata=c.n,
                                 hovertemplate="Predicted %{x:.0f}%, actual %{y:.0f}%<br>%{customdata:,} accounts"), row=2, col=1)
    d = D["info"]["diffs"]
    fig.update_xaxes(range=a["range"], title=f"{metric} ({METRIC_NOTES[metric]})", row=1, col=1)
    fig.update_yaxes(range=[3.6, -0.75], showgrid=False, row=1, col=1)
    fig.update_xaxes(title="Predicted chance of default", ticksuffix="%", range=[0, 85], row=2, col=1)
    fig.update_yaxes(title="Actually defaulted", ticksuffix="%", range=[0, 85], row=2, col=1)
    fig.update_layout(height=800, margin=dict(l=125, r=15, t=165, b=95), legend=dict(orientation="h", y=-0.11, x=0, yanchor="top"),
                      title=heading("Is the neural network the best model?",
                                    "So what: it beats the lookup and the logistic regression,",
                                    f"but ties with gradient boosting (ROC AUC gap {d['nn-gb ROC AUC'][0]:+.3f}).",
                                    "Bars: 95% intervals. Below: predicted vs actual."))
    if menus:
        buttons = []
        for k in METRIC_NOTES:
            q = metric_args(D, k)
            buttons.append(dict(label=k, method="update", args=[{"x": [q["x"]], "text": [q["text"]], "error_x.array": [q["error"]], "error_x.arrayminus": [q["errorminus"]]},
                                                                {"xaxis.range": q["range"], "xaxis.title.text": f"{k} ({METRIC_NOTES[k]})"}, [0]]))
        fig.update_layout(updatemenus=[dict(type="dropdown", x=0, xanchor="left", y=1.02, yanchor="bottom", buttons=buttons, active=list(METRIC_NOTES).index(metric))])
    return fig


def cost_traces(D: dict, ratio: float) -> dict:
    t = D["test_scores"]
    n = len(t)
    x = np.unique(np.linspace(0, n, 201).round().astype(int))
    c = cutoffs(D, ratio)
    ys = [cost_curve(t, m, ratio)[x] / n * 1000 for m in ("rule", "nn")]
    return {"x": [x / n * 100] * 2 + [[c.share[m] * 100] for m in ("rule", "nn")], "y": ys + [[c.cost[m]] for m in ("rule", "nn")]}


def fig_decision(D: dict, ratio: float = 5, menus: bool = True) -> go.Figure:
    fig = make_subplots(rows=2, cols=1, row_heights=[0.62, 0.38], vertical_spacing=0.2, subplot_titles=["", "ROC AUC lost when shuffled"])
    a = cost_traces(D, ratio)
    for i, m in enumerate(("rule", "nn")):
        fig.add_trace(go.Scatter(x=a["x"][i], y=a["y"][i], name=NAMES[m], line=dict(color=COLORS[m], width=3), hovertemplate="Call %{x:.0f}%: cost %{y:,.0f}"), row=1, col=1)
    for i, m in enumerate(("rule", "nn")):
        fig.add_trace(go.Scatter(x=a["x"][i + 2], y=a["y"][i + 2], showlegend=False, name="Chosen stop", mode="markers",
                                 marker=dict(size=14, color=COLORS[m], line=dict(color=TEXT, width=2)),
                                 hovertemplate="Stop picked on validation accounts:<br>call %{x:.0f}%, cost %{y:,.0f} on test accounts"), row=1, col=1)
    imp = D["importance"].sort_values("auc_drop")
    fig.add_trace(go.Bar(x=imp.auc_drop, y=imp.group.str.replace("Credit used (% of limit)", "Credit used, % of limit"), orientation="h", marker_color=PALETTE[0], showlegend=False, text=[f"{v:.3f}" for v in imp.auc_drop],
                         textposition="outside", cliponaxis=False, hovertemplate="%{y}: ROC AUC falls by %{x:.3f}<extra></extra>"), row=2, col=1)
    c = cutoffs(D, 5)
    fig.update_xaxes(title="Accounts called, %", ticksuffix="%", range=[0, 100], row=1, col=1)
    fig.update_yaxes(title="Cost per 1,000 accounts, in calls", rangemode="tozero", row=1, col=1)
    fig.update_xaxes(range=[0, imp.auc_drop.max() * 1.18], showticklabels=False, showgrid=False, row=2, col=1)
    fig.update_yaxes(showgrid=False, row=2, col=1)
    fig.layout.annotations[0].update(x=0.5, font=dict(size=12, color=MUTED), yshift=6)
    fig.update_layout(height=840, margin=dict(l=145, r=15, t=205, b=30), legend=dict(y=0.51, x=0.02, yanchor="bottom", bgcolor="rgba(0,0,0,0)"),
                      title=heading("Where should the team stop calling?",
                                    "So what: if a missed default costs 5 unneeded calls,",
                                    f"stop at {c.share['nn'] * 100:.0f}%. That costs {(1 - c.cost['nn'] / c.cost['rule']) * 100:.0f}% less than the rule.",
                                    "Dots: stops picked on validation data.",
                                    "The cost ratios are examples, not bank figures.",
                                    "Bottom: which inputs the network relies on."))
    if menus:
        buttons = []
        for r in COST_RATIOS:
            q = cost_traces(D, r)
            buttons.append(dict(label=f"Missed default = {r}x a call", method="restyle", args=[{"x": q["x"], "y": q["y"]}, [0, 1, 2, 3]]))
        fig.update_layout(updatemenus=[dict(type="dropdown", x=0, xanchor="left", y=1.02, yanchor="bottom", buttons=buttons, active=COST_RATIOS.index(ratio))])
    return fig


SUBTITLE = ("A card issuer can only call some of the customers who might default next month. Is a neural network better than simply calling whoever is furthest behind? "
            "<b>Pick a call capacity</b> in the first dropdown, <b>switch the test metric</b> in the second and <b>change the cost of a missed default</b> in the third. "
            "In the tiles, 'Calls that hit' is the share of called accounts that did default, 'Not yet behind' counts defaults caught among accounts with no late payment on record this month, "
            "and 'Balances reached' is what the caught defaulters owed. Hover for exact numbers.")
FOOTER = ('Data: <a href="https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients">Default of Credit Card Clients</a> (Yeh, 2009, UCI Machine Learning Repository, CC BY 4.0), '
          "read from a GitHub copy: real credit-card accounts in Taiwan, April to September 2005, amounts in New Taiwan dollars (NT$). All results are for 5,993 test accounts the models never saw. "
          "The models don't use sex, age, education or marital status. A study project, not a tool for real credit decisions. "
          'Day 023 of <a href="https://bruhclient123.github.io/100-days-of-data/">100 Days of Data</a>.')

meta = {
    "day": 23,
    "date": "2026-12-24",
    "title": "Which Cardholders Should a Bank Call First? A Neural Network vs. a One-Line Rule",
    "summary": "",
    "dataset": "Default of Credit Card Clients (UCI, Yeh 2009): 30,000 credit-card accounts in Taiwan, April–September 2005",
    "chart_type": "Credit-risk dashboard: KPI tiles + cumulative gains curve + model comparison with calibration + cost curve (Plotly)",
    "tracks": ["ml", "sql", "stats"],
    "skills": ["Plotly", "KPI tiles (go.Indicator)", "updatemenus", "make_subplots", "Dash callbacks", "PyTorch", "neural network (GRU)", "gradient boosting (HistGradientBoosting)",
               "logistic regression", "rule-based baseline", "train/validation/test split", "early stopping", "ROC AUC / PR AUC / log loss / Brier score", "calibration curve",
               "cumulative gains curve", "bootstrap confidence intervals", "permutation importance", "cost-based threshold", "fairness check", "DuckDB SQL", "CTEs",
               "window functions (LAG, ROW_NUMBER)", "UNPIVOT", "data-quality checks"],
}


if __name__ == "__main__":
    if "--train" in sys.argv or not (HERE / "model_info.json").exists():
        import model

        model.main()
    D = load_saved()
    boot = bootstrap_calls(D)
    fair = fairness(D)
    D["calls"].round(4).to_csv(HERE / "calls.csv", index=False)
    boot.to_csv(HERE / "calls_vs_rule.csv", index=False)
    fair.round(4).to_csv(HERE / "fairness.csv")
    b = boot.set_index("budget")
    meta["summary"] = (f"A PyTorch neural network, gradient boosting and logistic regression against a simple rule on real card accounts. When a team can call 10% of accounts, "
                       f"calling whoever is furthest behind catches as many defaults as the network ({D['calls'].query('budget==10').set_index('model').caught['rule']:.0f} vs "
                       f"{D['calls'].query('budget==10').set_index('model').caught['nn']:.0f}). At 30%, the network catches {b.extra[30]:.0f} more.")
    print(boot, fair.round(3).to_string(), D["calls"].to_string(), *[cutoffs(D, r) for r in COST_RATIOS], meta["summary"], sep="\n")
    t = D["test_scores"]
    from sklearn.metrics import roc_auc_score
    ok = t[t.status_now <= 0]
    print("not behind now:", len(ok), ok.defaulted.sum(), ok.defaulted.sum() / t.defaulted.sum(), {m: round(roc_auc_score(ok.defaulted, ok[m]), 3) for m in NAMES},
          "2+ behind:", (t.status_now >= 2).sum(), t.defaulted[t.status_now >= 2].mean())
    save_plotly_day([fig_calls(D), fig_quality(D), fig_decision(D)], __file__, meta, subtitle=SUBTITLE, footer=FOOTER)
