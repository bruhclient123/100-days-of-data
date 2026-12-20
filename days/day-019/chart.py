"""Day 019 — Can a model see NYC's next COVID hospital wave coming?

NYC Health publishes every COVID-19 hospitalization by date of admission since
February 2020. This day rolls them up into weekly totals and asks a forecasting
question: standing at the end of a week, how well can you predict hospital
admissions one to four weeks ahead?

Two models (ridge regression and gradient boosting on lagged, logged weekly
counts plus time-of-year terms) are trained on 2020–2022, tuned on 2023 and
scored on 2024 to October 2025. They are compared with two baselines that cost
nothing: "next week looks like this week" (naive) and "same week last year"
(seasonal naive). Everything is shown with Plotly; app.py is the Dash version.
"""
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
from plotly.subplots import make_subplots
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

import plotly_theme  # noqa: F401  (registers and enables the "midnight" Plotly template)
from publish import save_plotly_day
from theme import GRID, MUTED, PALETTE, TEXT

HERE = Path(__file__).resolve().parent
URL = "https://raw.githubusercontent.com/nychealth/coronavirus-data/master/trends/data-by-day.csv"

HORIZONS = [1, 2, 3, 4]
LAGS = 6
TRAIN_END = pd.Timestamp("2022-12-31")   # targets up to here are training data
VAL_END = pd.Timestamp("2023-12-30")     # 2023 = validation (model choice + interval widths)
BOROUGHS = {"NYC": "Citywide", "BX": "Bronx", "BK": "Brooklyn", "MN": "Manhattan", "QN": "Queens", "SI": "Staten Island"}

MODELS = ["Naive (this week)", "Seasonal naive (52 wks ago)", "Ridge regression", "Gradient boosting"]
COLORS = {MODELS[0]: MUTED, MODELS[1]: PALETTE[4], MODELS[2]: PALETTE[1], MODELS[3]: PALETTE[0]}
ACTUAL = TEXT
WAVE = PALETTE[2]


# ---------------------------------------------------------------- data
def load_weekly() -> pd.DataFrame:
    """Weekly (Sun–Sat) hospital admissions, citywide and by borough, complete weeks only."""
    raw = pd.read_csv(io.StringIO(requests.get(URL, timeout=60).text), parse_dates=["date_of_interest"])
    raw = raw[raw["INCOMPLETE"] == 0]            # the newest days are still being reported
    raw = raw.set_index("date_of_interest").sort_index()
    cols = {"NYC": "HOSPITALIZED_COUNT", **{b: f"{b}_HOSPITALIZED_COUNT" for b in BOROUGHS if b != "NYC"}}
    days = raw[list(cols.values())].rename(columns={v: k for k, v in cols.items()})
    weekly = days.resample("W-SAT").agg(["sum", "count"])
    full = weekly.xs("count", axis=1, level=1)["NYC"] == 7   # drop the partial first/last weeks
    weekly = weekly.xs("sum", axis=1, level=1)[full]
    weekly.index.name = "week_end"
    return weekly.astype(int)


def make_features(y: pd.Series) -> pd.DataFrame:
    """Features known at the end of week t (the forecast origin)."""
    ly = np.log1p(y)
    F = pd.DataFrame(index=y.index)
    for k in range(LAGS):
        F[f"lag{k}"] = ly.shift(k)
    F["d1"] = F["lag0"] - F["lag1"]                # 1-week growth (log)
    F["d4"] = F["lag0"] - ly.shift(4)              # 4-week growth (log)
    F["ma4"] = ly.rolling(4).mean()
    F["last_year"] = ly.shift(52)
    woy = y.index.isocalendar().week.astype(int).values
    F["sin"] = np.sin(2 * np.pi * woy / 52.18)
    F["cos"] = np.cos(2 * np.pi * woy / 52.18)
    return F


def build_dataset(y: pd.Series) -> pd.DataFrame:
    """One row per (origin week, horizon) with features at the origin and the target h weeks later."""
    F = make_features(y)
    ly = np.log1p(y)
    rows = []
    for h in HORIZONS:
        D = F.copy()
        D["h"] = h
        D["target_week"] = y.index.to_series().shift(-h).values
        D["y_true"] = y.shift(-h)
        D["ly_true"] = ly.shift(-h)
        D["y_origin"] = y
        D["y_seasonal"] = y.shift(52 - h)          # same calendar week one year before the target
        rows.append(D)
    D = pd.concat(rows).dropna(subset=["lag5", "d4", "ly_true", "target_week"])
    D["origin"] = D.index
    return D.reset_index(drop=True)


FEATS_RIDGE = [f"lag{k}" for k in range(LAGS)] + ["d1", "d4", "ma4", "sin", "cos"]
FEATS_GB = FEATS_RIDGE  # last_year is missing for 2020–21, so both models skip it


def fit_models(train: pd.DataFrame, alpha: float, gb_params: dict) -> dict:
    """Direct multi-horizon strategy: one model per horizon, predicting log change vs the origin."""
    out = {}
    for h in HORIZONS:
        T = train[train.h == h]
        tgt = T["ly_true"] - T["lag0"]
        ridge = make_pipeline(StandardScaler(), Ridge(alpha=alpha)).fit(T[FEATS_RIDGE], tgt)
        gb = HistGradientBoostingRegressor(random_state=19, **gb_params).fit(T[FEATS_GB], tgt)
        out[h] = {MODELS[2]: ridge, MODELS[3]: gb}
    return out


def predict(models: dict, D: pd.DataFrame) -> pd.DataFrame:
    P = D[["origin", "target_week", "h", "y_true", "y_origin", "y_seasonal"]].copy()
    P[MODELS[0]] = D["y_origin"]
    P[MODELS[1]] = D["y_seasonal"]
    for m in MODELS[2:]:
        P[m] = np.nan
    for h in HORIZONS:
        idx = D.h == h
        for m in MODELS[2:]:
            feats = FEATS_RIDGE if m == MODELS[2] else FEATS_GB
            P.loc[idx, m] = np.expm1(D.loc[idx, "lag0"] + models[h][m].predict(D.loc[idx, feats])).clip(lower=0)
    return P


def scores(P: pd.DataFrame, scale: float) -> pd.DataFrame:
    rows = []
    for h in HORIZONS:
        S = P[P.h == h]
        for m in MODELS:
            e = S[m] - S["y_true"]
            # direction calls on big moves: weeks where admissions really changed by 20%+ over the horizon
            true_ch = np.log(S["y_true"] / S["y_origin"])
            big = true_ch.abs() > np.log(1.2)
            pred_ch = np.sign(S.loc[big, m] - S.loc[big, "y_origin"])
            rows.append({"h": h, "model": m, "MAE": e.abs().mean(), "RMSE": float(np.sqrt((e ** 2).mean())),
                         "MASE": e.abs().mean() / scale,
                         "MAPE": (e.abs() / S["y_true"]).mean() * 100,
                         "DIR": float((pred_ch == np.sign(true_ch[big])).mean() * 100), "n_big": int(big.sum()),
                         "n": len(S)})
    return pd.DataFrame(rows)


def run() -> dict:
    weekly = load_weekly()
    y = weekly["NYC"]
    D = build_dataset(y)
    train = D[D.target_week <= TRAIN_END]
    val = D[(D.target_week > TRAIN_END) & (D.target_week <= VAL_END)]
    test = D[D.origin > VAL_END]   # origins in 2024+; all features and targets after the validation year

    # --- tune on 2023 (validation)
    tuning = []
    for alpha in [1, 10, 30, 100, 300, 1000, 3000]:
        for depth in [2, 3]:
            for lr in [0.03, 0.1]:
                gbp = dict(max_depth=depth, learning_rate=lr, max_iter=300, min_samples_leaf=10)
                Pv = predict(fit_models(train, alpha, gbp), val)
                mae = {m: (Pv[m] - Pv.y_true).abs().mean() for m in MODELS[2:]}
                tuning.append({"alpha": alpha, "depth": depth, "lr": lr, **mae})
    tuning = pd.DataFrame(tuning)
    alpha = float(tuning.groupby("alpha")[MODELS[2]].mean().idxmin())
    g = tuning.groupby(["depth", "lr"])[MODELS[3]].mean().idxmin()
    gbp = dict(max_depth=int(g[0]), learning_rate=float(g[1]), max_iter=300, min_samples_leaf=10)
    Pv = predict(fit_models(train, alpha, gbp), val)
    val_mae = {m: float((Pv[m] - Pv.y_true).abs().mean()) for m in MODELS}
    best = min(MODELS[2:], key=lambda m: val_mae[m])

    # --- 80% interval widths from validation residuals (log scale), per horizon, for the chosen model
    q = {}
    for h in HORIZONS:
        r = np.log1p(Pv.loc[Pv.h == h, "y_true"]) - np.log1p(Pv.loc[Pv.h == h, best])
        q[h] = (float(r.quantile(0.10)), float(r.quantile(0.90)))

    # --- refit on train + validation, score the untouched test period
    models = fit_models(pd.concat([train, val]), alpha, gbp)
    Pt = predict(models, test)
    Pt["lo"] = [np.expm1(np.log1p(v) + q[h][0]) for v, h in zip(Pt[best], Pt.h)]
    Pt["hi"] = [np.expm1(np.log1p(v) + q[h][1]) for v, h in zip(Pt[best], Pt.h)]
    # MASE scale: in-sample MAE of the 1-week naive forecast on train + validation targets
    yt = y[y.index <= VAL_END]
    scale = float(yt.diff().abs().mean())
    S = scores(Pt, scale)
    coverage = {h: float(((Pt.h == h) & (Pt.y_true >= Pt.lo) & (Pt.y_true <= Pt.hi)).sum() / (Pt.h == h).sum())
                for h in HORIZONS}

    out = {"weekly": weekly, "y": y, "test_pred": Pt, "scores": S, "val_mae": val_mae, "best": best,
           "alpha": alpha, "gb_params": gbp, "coverage": coverage, "interval_q": q, "tuning": tuning,
           "n_train": int((train.h == 1).sum()), "n_val": int((val.h == 1).sum()), "n_test": int((test.h == 1).sum())}
    return out


# ---------------------------------------------------------------- figures
def fig_replay(R: dict) -> go.Figure:
    """Animated forecast replay: step through every forecast origin in the test period."""
    y, P, best = R["y"], R["test_pred"], R["best"]
    hist = y[y.index >= "2023-06-01"]
    origins = sorted(P.origin.unique())
    ymax = float(max(hist.max(), P[[best, "hi"]].max().max())) * 1.08

    def traces(o):
        S = P[P.origin == o].sort_values("h")
        x = [o] + list(S.target_week)
        y0 = float(y.loc[o])
        seen = hist[hist.index <= o]
        return [
            go.Scatter(x=x + x[::-1], y=[y0] + list(S.hi) + (list(S.lo) + [y0])[::-1], fill="toself", mode="lines",
                       fillcolor="rgba(34,211,238,0.16)" if best == MODELS[2] else "rgba(139,124,255,0.18)", line=dict(width=0), hoverinfo="skip",
                       name="80% interval", showlegend=True),
            go.Scatter(x=seen.index, y=seen.values, mode="lines", line=dict(color=ACTUAL, width=2.5),
                       name="Known at the origin", hovertemplate="Week ending %{x|%b %d, %Y}<br>%{y:,} admissions<extra></extra>"),
            go.Scatter(x=x, y=[y0] + list(S[best]), mode="lines+markers", line=dict(color=COLORS[best], width=3),
                       marker=dict(size=7), name=f"{best} forecast",
                       customdata=[[0]] + [[h] for h in S.h],
                       hovertemplate="%{customdata[0]}-week-ahead forecast<br>Week ending %{x|%b %d, %Y}<br>%{y:,.0f} admissions<extra></extra>"),
            go.Scatter(x=x, y=[y0] * len(x), mode="lines", line=dict(color=COLORS[MODELS[0]], width=2, dash="dot"),
                       name="Naive forecast (flat)", hoverinfo="skip"),
            go.Scatter(x=list(S.target_week), y=list(S.y_true), mode="markers",
                       marker=dict(color=WAVE, size=9, symbol="circle-open", line=dict(width=2)),
                       name="What actually happened",
                       hovertemplate="Actual, week ending %{x|%b %d, %Y}<br>%{y:,} admissions<extra></extra>"),
        ]

    # open on the week the summer-2024 wave was building (4 horizons, a real turn to call)
    start = pd.Timestamp("2024-07-06")
    start = start if start in origins else origins[-1]
    fig = go.Figure(data=traces(start))
    # faint full history underneath (static, trace index 5)
    fig.add_trace(go.Scatter(x=hist.index, y=hist.values, mode="lines", line=dict(color="#334155", width=1.5),
                             name="Full history", hoverinfo="skip", showlegend=False))
    fig.data = (fig.data[-1],) + fig.data[:-1]
    frames = []
    for o in origins:
        frames.append(go.Frame(name=o.strftime("%Y-%m-%d"), data=traces(o), traces=[1, 2, 3, 4, 5]))
    fig.frames = frames
    steps = [dict(method="animate", label=o.strftime("%b %d, %Y"),
                  args=[[o.strftime("%Y-%m-%d")], dict(mode="immediate", frame=dict(duration=0, redraw=False),
                                                       transition=dict(duration=0))]) for o in origins]
    fig.update_layout(
        title=dict(text=f"<b>Forecast replay</b><br><span style='font-size:12px;color:#94a3b8'>What the {best.lower()} model predicted from each week of 2024–25</span>"),
        height=560, margin=dict(l=60, r=20, t=80, b=150),
        xaxis=dict(range=[hist.index.min(), P.target_week.max() + pd.Timedelta(days=7)], title=None),
        yaxis=dict(range=[0, ymax], title="Weekly COVID hospital admissions (NYC)"),
        legend=dict(orientation="h", y=-0.1, x=0, yanchor="top"),
        updatemenus=[dict(type="buttons", direction="left", x=0, y=-0.34, xanchor="left", yanchor="top",
                          pad=dict(r=10, t=0), showactive=False,
                          buttons=[dict(label="▶ Play", method="animate",
                                        args=[None, dict(frame=dict(duration=140, redraw=False), fromcurrent=True,
                                                         transition=dict(duration=0), mode="immediate")]),
                                   dict(label="❚❚ Pause", method="animate",
                                        args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate")])])],
        sliders=[dict(active=origins.index(start), steps=steps, x=0.2, len=0.8, y=-0.3, yanchor="top",
                      currentvalue=dict(prefix="Forecast origin: week ending ", font=dict(size=13)),
                      pad=dict(t=0, b=0), tickcolor=GRID, font=dict(size=9, color=MUTED))],
    )
    fig.add_vline(x=VAL_END, line=dict(color=GRID, width=1, dash="dash"))
    fig.add_annotation(x=VAL_END, y=1, yref="paper", text="test period →", showarrow=False, xanchor="left",
                       font=dict(color=MUTED, size=11), xshift=4)
    return fig


def fig_errors(R: dict) -> go.Figure:
    """Test error by horizon, with buttons to switch the metric."""
    S = R["scores"]
    metrics = [("MAE", "Mean absolute error (admissions per week)", ",.0f"),
               ("RMSE", "Root mean squared error (admissions per week)", ",.0f"),
               ("MASE", "MASE (1 = in-sample error of a 1-week naive forecast)", ".2f"),
               ("MAPE", "Mean absolute percentage error (%)", ".1f"),
               ("DIR", "Big moves called in the right direction (%, higher is better)", ".0f")]
    fig = go.Figure()
    for m in MODELS:
        T = S[S.model == m]
        for i, (k, _, fmt) in enumerate(metrics):
            fig.add_trace(go.Bar(x=[f"{h} wk" for h in T.h], y=T[k], name=m, marker_color=COLORS[m],
                                 visible=(i == 0), legendgroup=m, showlegend=(i == 0) or None,
                                 text=[f"{v:{fmt}}" for v in T[k]], textposition="outside",
                                 textfont=dict(size=10, color=MUTED), cliponaxis=False,
                                 hovertemplate=f"<b>{m}</b><br>%{{x}} ahead<br>{k}: %{{y:{fmt}}}<extra></extra>"))
    n = len(metrics)
    buttons = []
    for i, (k, label, _) in enumerate(metrics):
        vis = [(j % n) == i for j in range(len(MODELS) * n)]
        buttons.append(dict(label="Direction" if k == "DIR" else k, method="update",
                            args=[{"visible": vis, "showlegend": vis},
                                  {"yaxis.title.text": label,
                                   "title.text": f"<b>Test-period scorecard</b><br><span style='font-size:12px;color:#94a3b8'>{label.split(' (')[0]} by horizon, 2024–Oct 2025</span>"}]))
    fig.update_layout(
        title=dict(text=f"<b>Test-period scorecard</b><br><span style='font-size:12px;color:#94a3b8'>{metrics[0][1].split(' (')[0]} by horizon, 2024–Oct 2025</span>"),
        barmode="group", height=470, margin=dict(l=70, r=20, t=110, b=60),
        xaxis=dict(title="How far ahead the forecast is"),
        yaxis=dict(title=metrics[0][1], rangemode="tozero"),
        legend=dict(orientation="h", y=1.02, x=0, yanchor="bottom"),
        updatemenus=[dict(type="buttons", direction="left", x=1, xanchor="right", y=1.17, yanchor="bottom",
                          buttons=buttons, active=0, showactive=False, pad=dict(r=4))],
    )
    return fig


def fig_track(R: dict) -> go.Figure:
    """Actual vs forecast through the test period for a chosen horizon, with residuals below."""
    P, best = R["test_pred"], R["best"]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.68, 0.32], vertical_spacing=0.06)
    show = [MODELS[0], MODELS[1], best]
    per_h = 1 + len(show) + len(show)
    for i, h in enumerate(HORIZONS):
        S = P[P.h == h].sort_values("target_week")
        vis = h == 2
        fig.add_trace(go.Scatter(x=S.target_week, y=S.y_true, mode="lines", line=dict(color=ACTUAL, width=2.5),
                                 name="Actual", visible=vis, legendgroup="a",
                                 hovertemplate="Week ending %{x|%b %d, %Y}<br>Actual: %{y:,}<extra></extra>"), 1, 1)
        for m in show:
            fig.add_trace(go.Scatter(x=S.target_week, y=S[m], mode="lines",
                                     line=dict(color=COLORS[m], width=2 if m == best else 1.5,
                                               dash=None if m == best else "dot"),
                                     name=m, visible=vis, legendgroup=m,
                                     hovertemplate=f"{m}<br>%{{x|%b %d, %Y}}: %{{y:,.0f}}<extra></extra>"), 1, 1)
        for m in show:
            fig.add_trace(go.Scatter(x=S.target_week, y=S[m] - S.y_true, mode="lines",
                                     line=dict(color=COLORS[m], width=1.5 if m == best else 1),
                                     name=m, visible=vis, legendgroup=m, showlegend=False,
                                     hovertemplate=f"{m} error<br>%{{x|%b %d, %Y}}: %{{y:+,.0f}}<extra></extra>"), 2, 1)
    buttons = []
    for i, h in enumerate(HORIZONS):
        vis = [i * per_h <= j < (i + 1) * per_h for j in range(per_h * len(HORIZONS))]
        buttons.append(dict(label=f"{h} week{'s' if h > 1 else ''} ahead", method="update", args=[{"visible": vis}]))
    fig.add_hline(y=0, line=dict(color=MUTED, width=1), row=2, col=1)
    fig.update_layout(
        title=dict(text="<b>Every forecast vs reality</b><br><span style='font-size:12px;color:#94a3b8'>Pick a horizon; drag the range slider to zoom</span>"),
        height=600, margin=dict(l=70, r=20, t=110, b=40),
        legend=dict(orientation="h", y=1.02, x=0, yanchor="bottom"),
        updatemenus=[dict(type="dropdown", x=1, xanchor="right", y=1.17, yanchor="bottom", buttons=buttons, active=1)],
        yaxis=dict(title="Weekly admissions", rangemode="tozero"),
        yaxis2=dict(title="Error (forecast − actual)"),
        xaxis2=dict(rangeslider=dict(visible=True, thickness=0.06, bgcolor="#111827", bordercolor=GRID), type="date"),
    )
    return fig


def save_data(R: dict) -> None:
    R["weekly"].reset_index().assign(week_end=lambda d: d.week_end.dt.strftime("%Y-%m-%d")).to_csv(HERE / "weekly.csv", index=False)
    P = R["test_pred"].copy()
    for c in ["origin", "target_week"]:
        P[c] = P[c].dt.strftime("%Y-%m-%d")
    P.round(1).to_csv(HERE / "test_forecasts.csv", index=False)
    R["scores"].round(4).to_csv(HERE / "test_scores.csv", index=False)
    (HERE / "model.json").write_text(json.dumps({
        "best_model_on_validation": R["best"], "ridge_alpha": R["alpha"], "gb_params": R["gb_params"],
        "validation_mae": {k: round(v, 2) for k, v in R["val_mae"].items()},
        "interval_80_log_quantiles": {str(k): [round(a, 4), round(b, 4)] for k, (a, b) in R["interval_q"].items()},
        "test_interval_coverage": {str(k): round(v, 3) for k, v in R["coverage"].items()},
        "weeks": {"train_origins": R["n_train"], "validation_origins": R["n_val"], "test_origins": R["n_test"]},
    }, indent=2) + "\n")


meta = {
    "day": 19,
    "date": "2026-12-20",
    "title": "Can a Model See NYC's Next COVID Hospital Wave Coming?",
    "summary": ("Ridge regression beat a naive 'next week = this week' forecast of NYC's weekly COVID hospital admissions "
                "when tuned on 2023, but on unseen 2024–25 data it only tied the naive forecast one week ahead and lost "
                "at two to four weeks (MAE 106 vs 90 at four weeks). The models did call most big swings in the right "
                "direction, which a flat forecast never can."),
    "dataset": "NYC Health COVID-19 hospitalizations by day, Feb 2020 to Oct 2025 (nychealth/coronavirus-data), rolled up to weekly citywide totals",
    "chart_type": "Animated forecast replay + metric-switching error bars + horizon dropdown with residuals (Plotly)",
    "tracks": ["forecast", "ml", "public"],
    "skills": ["Plotly", "plotly.graph_objects", "animation frames", "updatemenus", "make_subplots", "range slider",
               "Dash callbacks", "time-series forecasting", "direct multi-horizon forecasting", "lag features",
               "time-based train/validation/test split", "naive and seasonal-naive baselines", "ridge regression",
               "gradient boosting (HistGradientBoosting)", "MAE / RMSE / MASE / MAPE", "prediction intervals + coverage",
               "scikit-learn"],
}

SUBTITLE = ("Weekly COVID-19 hospital admissions in New York City, forecast 1–4 weeks ahead. Models were trained on 2020–22, "
            "tuned on 2023 and scored on 2024–Oct 2025, data they never saw. <b>Press ▶ Play</b> or drag the slider to "
            "replay each week's forecast; switch the error metric with the buttons; pick a horizon in the last chart's dropdown. "
            "Hover anywhere for exact numbers.")
FOOTER = ("Data: <a href='https://github.com/nychealth/coronavirus-data'>NYC Department of Health and Mental Hygiene, "
          "coronavirus-data</a> (trends/data-by-day.csv), hospitalizations by date of admission; the newest incomplete days are dropped. "
          "Weeks run Sunday–Saturday. Day 019 of <a href='https://github.com/bruhclient123/100-days-of-data'>100 Days of Data</a>.")

if __name__ == "__main__":
    R = run()
    save_data(R)
    save_plotly_day([fig_replay(R), fig_errors(R), fig_track(R)], __file__, meta, subtitle=SUBTITLE, footer=FOOTER,
                    heights=[560, 470, 600])
    print("Best on validation:", R["best"], R["val_mae"])
    print(R["scores"].pivot(index="model", columns="h", values="MAE").round(1))
    print("coverage", R["coverage"])
