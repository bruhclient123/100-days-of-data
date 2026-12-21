"""Day 020 — Halfway through a Premier League season, should you trust the table or the shots?

Every Premier League season from 2000-01 to 2024-25 (500 team-seasons). For each
team, the first 19 matches are the "first half". Can its numbers at that point
predict how many points it takes from the last 19? The baselines are the league
average and "the table" (assume the team keeps its pace). The models are linear
regressions on single features, a ridge regression on everything and gradient
boosting, trained on 2000-01 to 2016-17, tuned on 2017-18 to 2019-20 and tested
once on 2020-21 to 2024-25.
"""
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt
import numpy as np
import pandas as pd
import requests
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

import theme  # noqa: F401  (enables the shared dark theme)
from publish import save_day

HERE = Path(__file__).resolve().parent
BASE = "https://raw.githubusercontent.com/datasets/football-datasets/main/datasets/premier-league"
ARSENAL = "#EF0107"
FIRST_YEAR, LAST_YEAR = 2000, 2024
TRAIN_END, VAL_END = 2016, 2019  # season start years: train ≤2016-17, validate 2017-18..2019-20, test 2020-21..2024-25

FEATURES = {
    "pts": "First-half points",
    "gd": "Goal difference per game",
    "sot_share": "Shots-on-target share",
    "shot_share": "Shot share",
    "sot_for": "Shots on target for / game",
    "sot_against": "Shots on target against / game",
    "conv_for": "Goals per shot on target (for)",
    "conv_against": "Goals per shot on target (against)",
}
MODELS = [
    "League average",
    "The table (same pace)",
    "Regression: points only",
    "Regression: shots-on-target share only",
    "Ridge: all 8 features",
    "Gradient boosting: all 8 features",
]
MODEL_COLORS = ["#475569", "#94a3b8", "#60a5fa", "#34d399", "#8b7cff", "#fbbf24"]


def season_label(y: int) -> str:
    return f"{y}-{(y + 1) % 100:02d}"


def load_matches() -> pd.DataFrame:
    frames = []
    for y in range(FIRST_YEAR, LAST_YEAR + 1):
        code = f"{y % 100:02d}{(y + 1) % 100:02d}"
        d = pd.read_csv(io.StringIO(requests.get(f"{BASE}/season-{code}.csv", timeout=60).text))
        d["season"] = season_label(y)
        d["year"] = y
        frames.append(d)
    df = pd.concat(frames, ignore_index=True)
    df["Date"] = pd.to_datetime(df["Date"])
    return df


def team_seasons(df: pd.DataFrame) -> pd.DataFrame:
    """One row per team-season: first-19-match features and last-19-match points."""
    cols = ["season", "year", "Date"]
    home = df[cols].assign(team=df.HomeTeam, gf=df.FTHG, ga=df.FTAG, sf=df.HS, sa=df.AS, tf=df.HST, ta=df.AST)
    away = df[cols].assign(team=df.AwayTeam, gf=df.FTAG, ga=df.FTHG, sf=df.AS, sa=df.HS, tf=df.AST, ta=df.HST)
    m = pd.concat([home, away]).sort_values(["season", "team", "Date"], kind="stable")
    m["pts"] = np.select([m.gf > m.ga, m.gf == m.ga], [3, 1], 0)
    m["n"] = m.groupby(["season", "team"]).cumcount()
    first = m[m.n < 19].groupby(["season", "year", "team"])[["pts", "gf", "ga", "sf", "sa", "tf", "ta"]].sum()
    second = m[m.n >= 19].groupby(["season", "year", "team"]).agg(pts2=("pts", "sum"), games2=("pts", "size"))
    t = first.join(second).reset_index()
    assert (t.games2 == 19).all()
    t["gd"] = (t.gf - t.ga) / 19
    t["sot_share"] = t.tf / (t.tf + t.ta)
    t["shot_share"] = t.sf / (t.sf + t.sa)
    t["sot_for"] = t.tf / 19
    t["sot_against"] = t.ta / 19
    t["conv_for"] = t.gf / t.tf
    t["conv_against"] = t.ga / t.ta
    t["split"] = np.where(t.year <= TRAIN_END, "train", np.where(t.year <= VAL_END, "validation", "test"))
    return t


def mae(a, b) -> float:
    return float(np.mean(np.abs(np.asarray(a) - np.asarray(b))))


def fit_models(train: pd.DataFrame, ridge_alpha: float, gb_params: dict) -> dict:
    X = list(FEATURES)
    return {
        "League average": float(train.pts2.mean()),
        "Regression: points only": LinearRegression().fit(train[["pts"]], train.pts2),
        "Regression: shots-on-target share only": LinearRegression().fit(train[["sot_share"]], train.pts2),
        "Ridge: all 8 features": make_pipeline(StandardScaler(), Ridge(alpha=ridge_alpha)).fit(train[X], train.pts2),
        "Gradient boosting: all 8 features": HistGradientBoostingRegressor(random_state=0, **gb_params).fit(train[X], train.pts2),
    }


def predict(models: dict, d: pd.DataFrame) -> pd.DataFrame:
    X = list(FEATURES)
    out = pd.DataFrame(index=d.index)
    out["League average"] = models["League average"]
    out["The table (same pace)"] = d.pts  # 19 more games at the same points pace
    out["Regression: points only"] = models["Regression: points only"].predict(d[["pts"]])
    out["Regression: shots-on-target share only"] = models["Regression: shots-on-target share only"].predict(d[["sot_share"]])
    out["Ridge: all 8 features"] = models["Ridge: all 8 features"].predict(d[X])
    out["Gradient boosting: all 8 features"] = models["Gradient boosting: all 8 features"].predict(d[X])
    return out[MODELS]


# ---------------------------------------------------------------- data + model
matches = load_matches()
ts = team_seasons(matches)
train, val, test = (ts[ts.split == s] for s in ["train", "validation", "test"])

# 1. Tune ridge alpha and the gradient-boosting settings on the validation seasons.
X = list(FEATURES)
ridge_scores = {a: mae(make_pipeline(StandardScaler(), Ridge(alpha=a)).fit(train[X], train.pts2).predict(val[X]), val.pts2)
                for a in [0.1, 1, 3, 10, 30, 100, 300]}
best_alpha = min(ridge_scores, key=ridge_scores.get)
gb_grid = [dict(max_depth=d, learning_rate=lr, max_iter=it, min_samples_leaf=20)
           for d in [2, 3] for lr in [0.03, 0.1] for it in [100, 300]]
gb_scores = [mae(HistGradientBoostingRegressor(random_state=0, **p).fit(train[X], train.pts2).predict(val[X]), val.pts2)
             for p in gb_grid]
best_gb = gb_grid[int(np.argmin(gb_scores))]

val_pred = predict(fit_models(train, best_alpha, best_gb), val)
val_mae = {k: mae(val_pred[k], val.pts2) for k in MODELS}
chosen = min(val_mae, key=val_mae.get)  # the model I would have shipped, picked before seeing the test seasons

# 2. Refit on train + validation, score the untouched test seasons once.
final = fit_models(pd.concat([train, val]), best_alpha, best_gb)
test_pred = predict(final, test)
rng = np.random.default_rng(20)
boot_idx = rng.integers(0, len(test), size=(5000, len(test)))
rows = []
for k in MODELS:
    err = np.abs(test_pred[k].to_numpy() - test.pts2.to_numpy())
    boots = err[boot_idx].mean(axis=1)
    rows.append({
        "model": k,
        "val_mae": round(val_mae[k], 3),
        "test_mae": round(float(err.mean()), 3),
        "test_lo": round(float(np.percentile(boots, 2.5)), 3),
        "test_hi": round(float(np.percentile(boots, 97.5)), 3),
        "test_rmse": round(float(np.sqrt(np.mean(err ** 2))), 3),
        "test_r2": round(float(1 - np.sum(err ** 2) / np.sum((test.pts2 - test.pts2.mean()) ** 2)), 3),
        "chosen_on_validation": k == chosen,
    })
metrics = pd.DataFrame(rows)

# Paired bootstrap: shots-on-target regression vs the two "table" approaches.
def paired(a: str, b: str) -> dict:
    da = np.abs(test_pred[a].to_numpy() - test.pts2.to_numpy())
    db = np.abs(test_pred[b].to_numpy() - test.pts2.to_numpy())
    diff = (db - da)[boot_idx].mean(axis=1)
    return {"vs": b, "mae_gain": round(float((db - da).mean()), 3),
            "lo": round(float(np.percentile(diff, 2.5)), 3), "hi": round(float(np.percentile(diff, 97.5)), 3),
            "share_boot_better": round(float((diff > 0).mean()), 4)}
paired_tests = [paired("Regression: shots-on-target share only", b)
                for b in ["The table (same pace)", "Regression: points only", "Ridge: all 8 features"]]

# 3. Single-feature fits on the training seasons (how much of the second half does each explain?).
single = pd.DataFrame([{"feature": FEATURES[c], "train_r2": round(LinearRegression().fit(train[[c]], train.pts2)
                                                                  .score(train[[c]], train.pts2), 3)} for c in FEATURES])

# 4. "Luck": first-half points above/below what the shots-on-target share alone would give, all 500 team-seasons.
luck_fit = LinearRegression().fit(ts[["sot_share"]], ts.pts)
ts["shots_expected_pts"] = luck_fit.predict(ts[["sot_share"]])
ts["luck"] = ts.pts - ts.shots_expected_pts
ts["change"] = ts.pts2 - ts.pts
luck_corr = float(np.corrcoef(ts.luck, ts.change)[0, 1])
luck_slope = float(np.polyfit(ts.luck, ts.change, 1)[0])

# ---------------------------------------------------------------- save data
ts_out = ts[["season", "year", "team", "split", "pts", "pts2", "gf", "ga", "sf", "sa", "tf", "ta", "gd", "sot_share",
             "shot_share", "conv_for", "conv_against", "shots_expected_pts", "luck", "change"]].round(4)
ts_out.to_csv(HERE / "team_seasons.csv", index=False)
long = (test_pred.assign(season=test.season, team=test.team, pts=test.pts, pts2=test.pts2, sot_share=test.sot_share)
        .melt(id_vars=["season", "team", "pts", "pts2", "sot_share"], var_name="model", value_name="pred"))
long["pred"] = long.pred.round(2)
long["error"] = (long.pred - long.pts2).round(2)
long.to_csv(HERE / "test_predictions.csv", index=False)
metrics.to_csv(HERE / "metrics.csv", index=False)
(HERE / "model.json").write_text(json.dumps({
    "split": {"train": "2000-01 to 2016-17", "validation": "2017-18 to 2019-20", "test": "2020-21 to 2024-25"},
    "n": {"train": len(train), "validation": len(val), "test": len(test)},
    "ridge_alpha": best_alpha, "ridge_val_mae": ridge_scores, "gb_params": best_gb,
    "gb_val_mae": [{**p, "val_mae": round(s, 3)} for p, s in zip(gb_grid, gb_scores)],
    "chosen_on_validation": chosen,
    "single_feature_train_r2": single.to_dict("records"),
    "paired_bootstrap": paired_tests,
    "luck_vs_change": {"r": round(luck_corr, 3), "slope": round(luck_slope, 3)},
    "coefficients": {
        "points_only": {"intercept": float(final["Regression: points only"].intercept_),
                        "slope": float(final["Regression: points only"].coef_[0])},
        "sot_share_only": {"intercept": float(final["Regression: shots-on-target share only"].intercept_),
                           "slope": float(final["Regression: shots-on-target share only"].coef_[0])},
    },
}, indent=2, default=float) + "\n")

# ---------------------------------------------------------------- chart
teams = sorted(ts.team.unique())
model_param = alt.param("model", value="Regression: shots-on-target share only",
                        bind=alt.binding_select(options=MODELS, name="Model  "))
team_param = alt.param("team", value="Arsenal", bind=alt.binding_select(options=teams, name="Highlight team  "))
is_team = alt.datum.team == team_param

tt_pred = [
    alt.Tooltip("team:N", title="Team"), alt.Tooltip("season:N", title="Season"),
    alt.Tooltip("pts:Q", title="First-half points"), alt.Tooltip("sot_share:Q", title="SOT share", format=".1%"),
    alt.Tooltip("pred:Q", title="Predicted 2nd-half pts", format=".1f"), alt.Tooltip("pts2:Q", title="Actual 2nd-half pts"),
    alt.Tooltip("error:Q", title="Error (pred − actual)", format="+.1f"),
]
base = alt.Chart(long).transform_filter(alt.datum.model == model_param).transform_calculate(hl="datum.team == team ? 1 : 0")
diag = alt.Chart(pd.DataFrame({"x": [0, 57], "y": [0, 57]})).mark_line(color="#334155", strokeDash=[4, 4]).encode(
    x="x:Q", y="y:Q")
pts = base.mark_circle(stroke="#0b0f17", strokeWidth=0.6).encode(
    x=alt.X("pred:Q", title="Predicted second-half points", scale=alt.Scale(domain=[0, 57])),
    y=alt.Y("pts2:Q", title="Actual second-half points", scale=alt.Scale(domain=[0, 57])),
    color=alt.condition(is_team, alt.value(ARSENAL), alt.value("#60a5fa")),
    size=alt.condition(is_team, alt.value(150), alt.value(55)),
    opacity=alt.condition(is_team, alt.value(1), alt.value(0.55)),
    order=alt.Order("hl:Q"),
    tooltip=tt_pred,
)
labels = base.transform_filter(is_team).mark_text(align="left", dx=8, fontSize=10, color="#e5e7eb").encode(
    x="pred:Q", y="pts2:Q", text="season:N")
mae_text = base.transform_calculate(abs_err="abs(datum.error)").transform_aggregate(m="mean(abs_err)").transform_calculate(
    label="'Test MAE: ' + format(datum.m, '.2f') + ' points'").mark_text(
    align="left", x=8, y=10, fontSize=12, fontWeight=600, color="#e5e7eb").encode(text="label:N")
scatter = (diag + pts + mae_text).add_params(model_param, team_param).properties(
    width=400, height=340,
    title=alt.Title("Predicted vs actual, test seasons 2020-21 to 2024-25",
                    subtitle="Each dot is one team-season. On the dashed line = perfect.", fontSize=14))

m_chart = metrics.assign(order=range(len(metrics)))
bars_base = alt.Chart(m_chart).encode(
    y=alt.Y("model:N", sort=MODELS, title=None, axis=alt.Axis(labelLimit=240)))
bars = bars_base.mark_bar(height=18).encode(
    x=alt.X("test_mae:Q", title="Test MAE, second-half points (lower is better)", scale=alt.Scale(domain=[0, 9])),
    color=alt.Color("model:N", scale=alt.Scale(domain=MODELS, range=MODEL_COLORS), legend=None),
    opacity=alt.condition(alt.datum.model == model_param, alt.value(1), alt.value(0.45)),
    tooltip=[alt.Tooltip("model:N", title="Model"), alt.Tooltip("val_mae:Q", title="Validation MAE", format=".2f"),
             alt.Tooltip("test_mae:Q", title="Test MAE", format=".2f"),
             alt.Tooltip("test_lo:Q", title="95% CI low", format=".2f"), alt.Tooltip("test_hi:Q", title="95% CI high", format=".2f"),
             alt.Tooltip("test_rmse:Q", title="Test RMSE", format=".2f"), alt.Tooltip("test_r2:Q", title="Test R²", format=".2f")],
)
ci = bars_base.mark_rule(color="#e5e7eb", strokeWidth=1.5).encode(x="test_lo:Q", x2="test_hi:Q")
val_tick = bars_base.mark_tick(color="#fbbf24", thickness=2, size=22).encode(x="val_mae:Q")
mae_lab = bars_base.mark_text(align="left", dx=6, fontSize=11, color="#e5e7eb").encode(
    x="test_hi:Q", text=alt.Text("test_mae:Q", format=".2f"))
mae_bars = (bars + ci + val_tick + mae_lab).properties(
    width=300, height=260,
    title=alt.Title("Test error by model", subtitle=["White whisker = 95% bootstrap CI. Amber tick = validation MAE.",
                              "Gradient boosting won on validation, then lost on test."],
                    fontSize=14))

luck_tt = [alt.Tooltip("team:N", title="Team"), alt.Tooltip("season:N", title="Season"),
           alt.Tooltip("pts:Q", title="First-half points"), alt.Tooltip("shots_expected_pts:Q", title="Shots-expected points", format=".1f"),
           alt.Tooltip("luck:Q", title="Over/under shots (pts)", format="+.1f"),
           alt.Tooltip("pts2:Q", title="Second-half points"), alt.Tooltip("change:Q", title="Change, 2nd − 1st half", format="+d")]
lbase = alt.Chart(ts_out).transform_calculate(hl="datum.team == team ? 1 : 0")
zero_x = alt.Chart(pd.DataFrame({"v": [0]})).mark_rule(color="#334155").encode(x="v:Q")
zero_y = alt.Chart(pd.DataFrame({"v": [0]})).mark_rule(color="#334155").encode(y="v:Q")
ldots = lbase.mark_circle(stroke="#0b0f17", strokeWidth=0.5).encode(
    x=alt.X("luck:Q", title="First-half points above (+) or below (−) what the shots-on-target share predicts"),
    y=alt.Y("change:Q", title="Second-half points minus first-half points"),
    color=alt.condition(is_team, alt.value(ARSENAL), alt.value("#8b7cff")),
    size=alt.condition(is_team, alt.value(130), alt.value(30)),
    opacity=alt.condition(is_team, alt.value(1), alt.value(0.4)),
    order=alt.Order("hl:Q"),
    tooltip=luck_tt,
)
lline = lbase.transform_regression("luck", "change").mark_line(color="#fbbf24", strokeWidth=2).encode(x="luck:Q", y="change:Q")
llab = lbase.transform_filter(is_team).transform_calculate(short="substring(datum.season, 2, 7)").mark_text(align="left", dx=7, fontSize=9, color="#e5e7eb").encode(
    x="luck:Q", y="change:Q", text="short:N")
luck = (zero_x + zero_y + ldots + lline + llab).properties(
    width=780, height=300,
    title=alt.Title(f"Luck runs out: teams that out-scored their shots fell back (all 500 team-seasons, r = {luck_corr:.2f})",
                    subtitle="Right of zero = more first-half points than their share of shots on target suggests. Amber = linear fit.",
                    fontSize=14))

chart = alt.vconcat(alt.hconcat(scatter, mae_bars, spacing=40), luck, spacing=30).properties(
    title=alt.Title(
        "Halfway Through a Premier League Season: Trust the Table or the Shots?",
        subtitle=["Models predict each team's points in its last 19 matches from its first 19. Trained 2000-01 to 2016-17, tuned 2017-18 to 2019-20, tested 2020-21 to 2024-25.",
                  "Pick a model and a team in the dropdowns below. Hover any dot or bar for details."],
    )
)

meta = {
    "day": 20,
    "date": "2026-12-21",
    "title": "Halfway Through a Premier League Season: Trust the Table or the Shots?",
    "summary": "",  # filled below from the computed numbers
    "dataset": "Premier League match stats 2000-01 to 2024-25 (datasets/football-datasets: results, shots, shots on target), 500 team-seasons",
    "chart_type": "Predicted-vs-actual scatter + model error bars with bootstrap CIs + linked 'luck' regression scatter",
    "tracks": ["ml", "stats", "sports", "forecast"],
    "skills": ["linear regression", "ridge regression", "gradient boosting (HistGradientBoosting)", "feature engineering",
               "time-based train/validation/test split", "league-average and persistence baselines", "MAE / RMSE / R²",
               "bootstrap confidence intervals", "paired bootstrap", "regression to the mean", "scikit-learn",
               "dropdown parameters", "param-driven filter and highlight", "transform_regression", "layered annotations"],
}
mt = metrics.set_index("model")
meta["summary"] = (
    f"Predicting a team's last 19 Premier League games from its first 19: on 2020-21 to 2024-25, one number, its share of "
    f"shots on target, missed by {mt.loc['Regression: shots-on-target share only', 'test_mae']:.1f} points on average, against "
    f"{mt.loc['The table (same pace)', 'test_mae']:.1f} for assuming it keeps its points pace and "
    f"{mt.loc['League average', 'test_mae']:.1f} for the league average."
)

if __name__ == "__main__":
    print(metrics.to_string())
    print("chosen:", chosen, "alpha", best_alpha, "gb", best_gb)
    print(single.to_string())
    print(json.dumps(paired_tests, indent=1))
    print("luck r", luck_corr, "slope", luck_slope)
    save_day(chart, __file__, meta)
    print("Saved day 020")
