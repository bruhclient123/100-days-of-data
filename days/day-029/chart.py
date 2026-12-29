"""Day 029 — A cheaper rate or a better letter: what gets a loan offer answered?

A South African lender randomized the interest rate and the wording of 58,168
loan letters to past customers. DuckDB SQL builds the rate-response tables,
regressions with robust errors measure each effect, and Plotly shows the report.
Only aggregated results are saved here. app.py is the Dash version, where the
months of interest, the loss on bad loans and the next test's size can be changed.
"""
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import duckdb
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from scipy import stats

import plotly_theme  # noqa: F401  (registers and enables the "midnight" Plotly template)
from publish import save_plotly_day
from theme import BG, MUTED, PALETTE, TEXT

HERE = Path(__file__).resolve().parent
# The Dataverse site needs a browser form, so the script reads a public GitHub copy of the same file.
URL = "https://raw.githubusercontent.com/qc2321/causal-factorial/HEAD/lasso_factorial_selection/data/adcontentworth_qje.dta"

CYAN, PINK, GREEN, AMBER, CORAL, GREY = PALETTE[1], PALETTE[2], PALETTE[3], PALETTE[4], PALETTE[5], "#64748b"
TIERS = ["Low risk", "Medium risk", "High risk"]
TIER_COLORS = dict(zip(TIERS, [CYAN, AMBER, CORAL]))
ALL = "All customers"
MULT = 2.5   # months of interest on the full balance = four equal monthly repayments (an assumption)

# The eight message features the researchers randomized and showed to everyone alike.
FEATURES = {
    "oneln_trt": "One example loan (vs. four)",
    "intshown": "Interest rate printed",
    "comp_n": "Compared with a competitor's rate",
    "comploss_n": "Comparison framed as a loss",
    "use_any": "No specific use suggested",
    "prize": "Cell phone prize draw",
    "dphoto_none": "No photo (vs. photo of a man)",
    "dphoto_female": "Photo of a woman (vs. a man)",
}
CONTROLS = ["offer4", "stripany", "speak_trt", "nspeakeligible", "deadlinemed", "deadlinelong", "deadshort_elig", "deadlong_elig"]
ROUNDS = {"Rounds 2 and 3 together": 0, "Round 2 only": 2, "Round 3 only": 3}

# key: (menu label, axis title, decimals, unit suffix)
METRICS = {
    "applied": ("Applications", "% of letters answered with an application", 1, "%"),
    "bad": ("Loans in collections", "Loans in collections per 1,000 letters", 1, ""),
    "interest": ("First-month interest", "First-month interest per 1,000 letters (rand)", 0, ""),
    "net": ("Interest minus losses", "Interest minus losses per 1,000 letters (rand)", 0, ""),
}

BUCKET_SQL = """
WITH letters AS (
  SELECT *,
         CASE WHEN rate < 5   THEN 1 WHEN rate < 6.5 THEN 2 WHEN rate < 8 THEN 3
              WHEN rate < 9.5 THEN 4 WHEN rate < 11  THEN 5 ELSE 6 END AS bucket
  FROM mail
)
SELECT CASE WHEN GROUPING(tier) = 1 THEN 'All customers' ELSE tier END AS tier, bucket,
       count(*) AS letters, avg(rate) AS rate, sum(applied)/100 AS applications,
       avg(applied)  AS applied,  stddev_samp(applied)  AS sd_applied,
       avg(bad)      AS bad,      stddev_samp(bad)      AS sd_bad,
       avg(interest) AS interest, stddev_samp(interest) AS sd_interest,
       avg(earned)   AS earned,   avg(lost) AS lost,
       var_samp(earned) AS v_earned, var_samp(lost) AS v_lost, covar_samp(earned, lost) AS c_el
FROM letters
GROUP BY GROUPING SETS ((tier, bucket), (bucket))
HAVING count(*) >= 200
ORDER BY tier, bucket
"""

# The rate was drawn at random *within* a risk tier and mailing round, so compare inside those groups.
SLOPE_SQL = """
WITH centered AS (
  SELECT tier, rate, applied,
         rate    - avg(rate)    OVER g AS rate_c,
         applied - avg(applied) OVER g AS applied_c
  FROM mail
  WINDOW g AS (PARTITION BY tier, round)
)
SELECT regr_slope(applied, rate)     AS raw_slope,
       regr_slope(applied_c, rate_c) AS randomized_slope
FROM centered
"""


# ---------------------------------------------------------------- statistics

def ols(y: np.ndarray, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Least squares with heteroskedasticity-robust (HC1) errors; redundant columns are handled by pinv."""
    XtX = np.linalg.pinv(X.T @ X)
    b = XtX @ X.T @ y
    e = y - X @ b
    k = np.linalg.matrix_rank(X)
    meat = (X * (e ** 2)[:, None]).T @ X
    return b, XtX @ meat @ XtX * len(y) / (len(y) - k)


def dummies(*cols) -> np.ndarray:
    """One column per combination of the given labels."""
    key = pd.Series("", index=cols[0].index)
    for c in cols:
        key = key + "|" + c.astype(str)
    return pd.get_dummies(key).to_numpy(float)


def holm(p: np.ndarray) -> np.ndarray:
    order = np.argsort(p)
    adj = np.empty(len(p))
    adj[order] = np.minimum(1, np.maximum.accumulate(p[order] * (len(p) - np.arange(len(p)))))
    return adj


def rate_effects(m: pd.DataFrame) -> pd.DataFrame:
    """Effect of one more point of monthly interest on each outcome, overall and by risk tier."""
    rows = []
    for tier in [ALL, *TIERS]:
        g = m if tier == ALL else m[m.tier == tier]
        X = np.column_stack([g.rate, dummies(g.tier, g["round"])])
        r = {"tier": tier, "letters": len(g)}
        res = {}
        for k in ["applied", "bad", "interest", "earned", "lost", "loan"]:
            b, V = ols(g[k].to_numpy(float), X)
            r[k], r["se_" + k], r["mean_" + k] = b[0], V[0, 0] ** .5, g[k].mean()
            res[k] = V[0, 0]
        _, V = ols((g.earned + g.lost).to_numpy(float), X)      # cov(a,b) from var(a+b)
        r["cov_el"] = (V[0, 0] - res["earned"] - res["lost"]) / 2
        rows.append(r)
    return pd.DataFrame(rows)


def message_effects(w: pd.DataFrame) -> pd.DataFrame:
    """Joint regression of applications on the eight message features, for both rounds and each one."""
    out = []
    names = list(FEATURES)
    for label, rnd in ROUNDS.items():
        g = w if rnd == 0 else w[w["round"] == rnd]
        X = np.column_stack([g[names + CONTROLS].to_numpy(float), dummies(g.tier, g["round"]), dummies(g.race, g["round"])])
        b, V = ols(g.applied.to_numpy(float), X)
        k = len(names)
        se = np.sqrt(np.diag(V))[:k]
        p = 2 * stats.norm.sf(abs(b[:k] / se))
        joint = stats.chi2.sf(b[:k] @ np.linalg.inv(V[:k, :k]) @ b[:k], k)
        out.append(pd.DataFrame({"rounds": label, "feature": list(FEATURES.values()), "effect": b[:k], "se": se, "p": p,
                                 "p_holm": holm(p), "p_joint": joint, "letters": len(g), "base": g.applied.mean(),
                                 "share_with": g[names].mean().to_numpy()}))
    return pd.concat(out, ignore_index=True)


def balance(m: pd.DataFrame, w: pd.DataFrame) -> pd.DataFrame:
    """Were letters really assigned at random? Predict each feature from what was known before mailing."""
    def test(name, g, col, covs, strata):
        Z = np.column_stack([g[covs].to_numpy(float), dummies(*strata)])
        b, V = ols(g[col].to_numpy(float), Z)
        k = len(covs)
        return {"assignment": name, "p_value": stats.chi2.sf(b[:k] @ np.linalg.inv(V[:k, :k]) @ b[:k], k), "letters": len(g)}
    covs = ["female", "edhi", "dormancy", "trcount"]
    rows = [test("Interest rate", m.dropna(subset=["trcount"]), "rate", covs + ["race_black"], [m.dropna(subset=["trcount"]).tier, m.dropna(subset=["trcount"])["round"]])]
    for c, label in FEATURES.items():
        g = w[w.comp_n == 1] if c == "comploss_n" else w[w.dphoto_none == 0] if c == "dphoto_female" else w
        rows.append(test(label, g, c, covs + ["race_black"], [g.tier, g["round"]]))
    g = w.assign(cell=w.race.astype(str) + w["round"].astype(str))
    g = g[g.groupby("cell").dphoto_none.transform("nunique") > 1]
    rows.append(test("No photo, compared within race and round", g, "dphoto_none", covs, [g.tier, g["round"], g.race]))
    return pd.DataFrame(rows)


def mde(n_per_arm, base=8.5, power=0.8, alpha=0.05):
    """Smallest true lift (percentage points) a two-arm test of this size finds with the given power."""
    z = stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(power)
    p = base / 100
    return 100 * z * np.sqrt(2 * p * (1 - p) / np.asarray(n_per_arm, float))


def letters_needed(lift, base=8.5, power=0.8, alpha=0.05) -> int:
    z = stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(power)
    p = base / 100
    return int(np.ceil(2 * z ** 2 * p * (1 - p) / (lift / 100) ** 2))


# ---------------------------------------------------------------- data

def build(path: str) -> dict:
    raw = pd.read_stata(path, convert_categoricals=False)
    assert raw.shape == (58168, 37) and (raw.wave > 1).sum() == 53194 and raw.applied[raw.wave > 1].sum() == 4522
    m = raw.rename(columns={"offer4": "rate", "wave": "round", "amountbrw_unc": "amount"})
    m["offer4"] = m.rate
    m["tier"] = m.risk.str.capitalize() + " risk"
    m["race"] = m.race.replace("", "not recorded")
    m["race_black"] = (m.race == "black").astype(int)
    b = m.badacct_last.fillna(0)
    m["applied"] = m.applied * 100.0                              # percent
    m["loan"] = m.tookup * 100.0
    m["bad"] = b * 1000.0                                         # per 1,000 letters
    m["interest"] = m.amount * m.rate / 100 * 1000                # rand per 1,000 letters, first month
    m["earned"] = m.interest * (1 - b)                            # one month's interest from loans not in collections
    m["lost"] = m.amount * b * 1000.0                             # balance of loans in collections
    w = m[m["round"] > 1].copy()

    con = duckdb.connect()
    con.register("mail", m[["tier", "round", "rate", "applied", "bad", "interest", "earned", "lost"]])
    buckets = con.sql(BUCKET_SQL).df()
    slopes = con.sql(SLOPE_SQL).df()
    effects = rate_effects(m)
    assert abs(slopes.randomized_slope[0] - effects.applied[0]) < 1e-6          # SQL and regression agree

    # Randomization test: re-deal the rates inside each tier and round 5,000 times.
    rng = np.random.default_rng(29)
    code = m.groupby(["tier", "round"]).ngroup().to_numpy()
    order = np.argsort(code, kind="stable")
    code = code[order]
    rc = (m.rate - m.groupby(["tier", "round"]).rate.transform("mean")).to_numpy()[order]
    yc = (m.applied - m.groupby(["tier", "round"]).applied.transform("mean")).to_numpy()[order]
    ss = rc @ rc
    hits = sum(abs(rc[np.lexsort((rng.random(len(rc)), code))] @ yc / ss) >= abs(rc @ yc / ss) for _ in range(5000))
    X = np.column_stack([m.rate, m.rate ** 2, dummies(m.tier, m["round"])])
    curve = {}
    for k, y in {"applied": m.applied, "net": MULT * m.earned - m.lost}.items():
        c, V = ols(y.to_numpy(float), X)
        curve[k] = 2 * stats.norm.sf(abs(c[1]) / V[1, 1] ** .5)
    e = effects.set_index("tier")
    wt = 1 / e.loc[TIERS, "se_applied"] ** 2
    het = (wt * (e.loc[TIERS, "applied"] - (wt * e.loc[TIERS, "applied"]).sum() / wt.sum()) ** 2).sum()
    t = m[m.tookup == 1]
    c, V = ols(t.badacct_last.to_numpy(float) * 100, np.column_stack([t.rate, dummies(t.tier, t["round"])]))
    checks = pd.DataFrame([{
        "raw_slope": slopes.raw_slope[0], "randomized_slope": slopes.randomized_slope[0],
        "permutation_p": (hits + 1) / 5001, "tier_difference_p": stats.chi2.sf(het, 2),
        "curvature_p_applied": curve["applied"], "curvature_p_net": curve["net"],
        "bad_share_of_loans": 100 * t.badacct_last.mean(), "bad_share_slope": c[0], "bad_share_se": V[0, 0] ** .5,
        "loans": len(t), "applications": m.applied.sum() / 100, "letters": len(m), "mean_rate": m.rate.mean(),
        "median_loan": t.amount.median(), "first_month_interest_total": m.interest.sum() / 1000}])
    quality = pd.DataFrame([
        ("Rows with no message features (round 1)", int(raw.prize.isna().sum())),
        ("Exact duplicate rows", int(raw.duplicated().sum())),
        ("Missing number of past loans", int(raw.trcount.isna().sum())),
        ("Race not recorded", int((raw.race == "").sum())),
        ("Rates outside 3.25-14.75", int((~raw.offer4.between(3.25, 14.75)).sum())),
        ("Loans with no amount, or amounts with no loan", int(((raw.tookup == 1) != (raw.amountbrw_unc > 0)).sum())),
        ("Loans without an application", int(((raw.tookup == 1) & (raw.applied == 0)).sum())),
        ("Round 2 'coloured' customers sent a photo", int(((raw.wave == 2) & (raw.race == "coloured") & (raw.dphoto_none == 0)).sum())),
    ], columns=["check", "rows"])
    return {"buckets": buckets, "rate_effects": effects, "message_effects": message_effects(w),
            "balance": balance(m, w), "checks": checks, "quality": quality}


TABLES = ["buckets", "rate_effects", "message_effects", "balance", "checks", "quality"]


def save_data(D: dict) -> None:
    for t in TABLES:
        D[t].to_csv(HERE / f"{t}.csv", index=False, float_format="%.8g")


def load_saved() -> dict:
    return {t: pd.read_csv(HERE / f"{t}.csv") for t in TABLES}


def net_bucket(b: pd.DataFrame, months=MULT, loss=1.0) -> tuple[pd.Series, pd.Series]:
    """Interest minus losses for each rate bucket, with its standard error."""
    v = months ** 2 * b.v_earned + loss ** 2 * b.v_lost - 2 * months * loss * b.c_el
    return months * b.earned - loss * b.lost, np.sqrt(v / b.letters)


def effect_of(e: pd.DataFrame, metric: str, months=MULT, loss=1.0) -> tuple[pd.Series, pd.Series]:
    if metric != "net":
        return e[metric], e["se_" + metric]
    v = months ** 2 * e.se_earned ** 2 + loss ** 2 * e.se_lost ** 2 - 2 * months * loss * e.cov_el
    return months * e.earned - loss * e.lost, np.sqrt(v)


# ---------------------------------------------------------------- figures

def rgba(color: str, a: float) -> str:
    return f"rgba({int(color[1:3], 16)},{int(color[3:5], 16)},{int(color[5:7], 16)},{a})"


def fig_kpis(D: dict) -> go.Figure:
    c, e = D["checks"].iloc[0], D["rate_effects"].set_index("tier").loc[ALL]
    m = D["message_effects"].query("rounds == 'Rounds 2 and 3 together'")
    tiles = [
        ("Letters mailed", c.letters, ",.0f", "", TEXT),
        ("Applied", e.mean_applied, ".1f", "%", TEXT),
        ("Borrowers, in collections", c.bad_share_of_loans, ".1f", "%", TEXT),
        ("Applications, per +1 point of rate", 100 * e.applied / e.mean_applied, "+.1f", "%", CORAL),
        ("First-month interest, per +1 point", 100 * e.interest / e.mean_interest, "+.1f", "%", GREEN),
        ("Messages with, a proven effect", int((m.p_holm < 0.05).sum()), ".0f", " of 8", AMBER),
    ]
    fig = make_subplots(rows=2, cols=3, specs=[[{"type": "indicator"}] * 3] * 2, vertical_spacing=0.3)
    for i, (name, v, f, suf, col) in enumerate(tiles):
        fig.add_trace(go.Indicator(mode="number", value=v, number=dict(valueformat=f, suffix=suf, font=dict(size=32, color=col)),
                                   title=dict(text=name.replace(", ", "<br>"), font=dict(size=12, color=MUTED))), row=i // 3 + 1, col=i % 3 + 1)
    fig.update_layout(height=290, margin=dict(l=10, r=10, t=46, b=10))
    return fig


def price_traces(D: dict, metric: str, months=MULT, loss=1.0, visible=True) -> list[tuple]:
    _, axis, dec, suf = METRICS[metric]
    b, e = D["buckets"], D["rate_effects"]
    out = []
    for tier in [*TIERS, ALL]:
        g = b[b.tier == tier].reset_index(drop=True)
        y, se = net_bucket(g, months, loss) if metric == "net" else (g[metric], g["sd_" + metric] / np.sqrt(g.letters))
        pooled = tier == ALL
        out.append((go.Scatter(
            x=g.rate, y=y, name="Everyone mixed together (misleading)" if pooled else tier, legendgroup=tier, visible=visible,
            mode="lines+markers", line=dict(color=GREY if pooled else TIER_COLORS[tier], width=2, dash="dot" if pooled else "solid"),
            marker=dict(size=6 if pooled else 9), error_y=None if pooled else dict(array=1.96 * se, thickness=1.2, width=3),
            customdata=np.column_stack([g.letters, y - 1.96 * se, y + 1.96 * se]),
            hovertemplate=f"<b>{tier}</b>, offered about %{{x:.1f}}% a month<br>{axis}: <b>%{{y:,.{dec}f}}</b><br>"
                          f"95% interval %{{customdata[1]:,.{dec}f}} to %{{customdata[2]:,.{dec}f}}<br>%{{customdata[0]:,}} letters<extra></extra>"), 1))
    est, se = effect_of(e, metric, months, loss)
    dec2 = 2 if metric in ("applied", "bad") else 0
    unit = {"applied": " points", "bad": " loans", "interest": " rand", "net": " rand"}[metric]
    out.append((go.Scatter(
        x=est, y=e.tier, mode="markers+text", showlegend=False, visible=visible, cliponaxis=False,
        text=[f"{v:+,.{dec2}f}" for v in est], textposition="top center", textfont=dict(color=TEXT, size=12),
        marker=dict(size=12, color=[PALETTE[0], *TIER_COLORS.values()], symbol="diamond"),
        error_x=dict(array=1.96 * se, thickness=2.5, width=5, color=MUTED),
        customdata=np.column_stack([est - 1.96 * se, est + 1.96 * se, e.letters]),
        hovertemplate=f"<b>%{{y}}</b><br>One more point of rate: <b>%{{x:+,.{dec2}f}}{unit}</b><br>"
                      f"95% interval %{{customdata[0]:+,.{dec2}f}} to %{{customdata[1]:+,.{dec2}f}}<br>%{{customdata[2]:,}} letters<extra></extra>"), 2))
    return out


def price_note(D: dict, metric: str, months=MULT, loss=1.0) -> str:
    c, e = D["checks"].iloc[0], D["rate_effects"]
    est, se = effect_of(e, metric, months, loss)
    r, lo, hi, a = est[0], est[0] - 1.96 * se[0], est[0] + 1.96 * se[0], e.iloc[0]
    if metric == "applied":
        return f"So what: a rate one point lower brings only {-r:.2f} more applications per 100 letters.<br>The mixed line makes price look {c.raw_slope / c.randomized_slope:.1f} times as powerful, because safer customers got lower rates."
    if metric == "bad":
        return ("So what: no clear change in bad loans per letter. Fewer people borrow at a higher rate,<br>"
                f"but each extra point adds {c.bad_share_slope:.1f} points to the share of borrowers in collections.")
    if metric == "interest":
        return f"So what: each extra point adds {r:,.0f} rand of first-month interest per 1,000 letters ({100 * r / a.mean_interest:.0f}%).<br>The few lost customers cost less than the higher rate earns."
    if lo > 0:
        verdict = "still pays more than a lower one"
    elif hi < 0:
        verdict = "pays less than a lower one"
    else:
        verdict = "can't be told apart from a lower one"
    return (f"So what: with {months:g} months of interest and {loss:.0%} of bad loans' balance lost, a higher rate {verdict}:<br>"
            f"{r:+,.0f} rand per 1,000 letters for each point (95% interval {lo:+,.0f} to {hi:+,.0f}).")


PRICE_TITLE = "Price: what the randomized interest rate changed"


def fig_price(D: dict, metric="applied", months=MULT, loss=1.0, menus=True) -> go.Figure:
    fig = make_subplots(rows=2, cols=1, row_heights=[0.62, 0.38], vertical_spacing=0.17)
    keys = list(METRICS) if menus else [metric]
    for k in keys:
        for tr, row in price_traces(D, k, months, loss, visible=(k == metric)):
            fig.add_trace(tr, row=row, col=1)
    per = len(fig.data) // len(keys)

    def layout(k):
        return {"title.text": f"{PRICE_TITLE}<br><span style='font-size:13px;color:{MUTED}'>{price_note(D, k, months, loss)}</span>",
                "yaxis.title.text": METRICS[k][1], "yaxis.ticksuffix": METRICS[k][3],
                "xaxis2.title.text": "Effect of one more point of monthly rate, by risk tier (95% interval)"}
    if menus:
        fig.update_layout(updatemenus=[dict(
            type="dropdown", x=0, xanchor="left", y=1.12, yanchor="bottom", active=keys.index(metric),
            bgcolor="#111827", bordercolor="#334155", font=dict(color=TEXT),
            buttons=[dict(label=METRICS[k][0], method="update",
                          args=[{"visible": [i // per == j for i in range(len(fig.data))]}, layout(k)]) for j, k in enumerate(keys)])])
    lay = layout(metric)
    fig.update_layout(height=780, title=dict(text=lay["title.text"], y=0.98, yanchor="top"), margin=dict(l=70, r=30, t=190, b=60),
                      legend=dict(orientation="h", x=0, y=1.0, yanchor="bottom"))
    fig.update_xaxes(title="Monthly interest rate offered", ticksuffix="%", row=1, col=1)
    fig.update_yaxes(title=lay["yaxis.title.text"], ticksuffix=lay["yaxis.ticksuffix"], rangemode="tozero", row=1, col=1)
    fig.update_xaxes(title=lay["xaxis2.title.text"], zeroline=True, zerolinecolor=MUTED, zerolinewidth=1.5, row=2, col=1)
    fig.update_yaxes(categoryorder="array", categoryarray=[ALL, *TIERS][::-1], range=[-0.5, 3.7], row=2, col=1)
    return fig


def message_note(m: pd.DataFrame, D: dict) -> str:
    raw, ok, best = int((m.p < 0.05).sum()), int((m.p_holm < 0.05).sum()), m.sort_values("p").iloc[0]
    return (f"So what: {raw} of 8 look significant one at a time, {ok or 'none'} after correcting for testing eight at once.<br>"
            f"Strongest: “{best.feature}”, {best.effect:+.2f} points (p = {best.p:.3f}, corrected p = {best.p_holm:.2f}). "
            f"All 8 tested together: p = {best.p_joint:.2f}.")


MESSAGE_TITLE = "Message: what the wording and the photo changed"


def fig_messages(D: dict, rounds="Rounds 2 and 3 together", menus=True) -> go.Figure:
    M = D["message_effects"]
    order = M[M.rounds == "Rounds 2 and 3 together"].sort_values("effect").feature.tolist()
    crit = stats.norm.ppf(1 - 0.05 / 16)
    fig = go.Figure()
    keys = list(ROUNDS) if menus else [rounds]
    for k in keys:
        m = M[M.rounds == k].set_index("feature").loc[order].reset_index()
        cols = [GREEN if h < 0.05 else AMBER if p < 0.05 else GREY for p, h in zip(m.p, m.p_holm)]
        for mult, width, a, name in [(crit, 3, 0.4, "Interval corrected for 8 tests"), (1.96, 8, 0.85, "Ordinary 95% interval")]:
            xs, ys = [], []
            for f, b, s in zip(m.feature, m.effect, m.se):
                xs += [b - mult * s, b + mult * s, None]
                ys += [f, f, None]
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(width=width, color=rgba("#94a3b8", a if width < 5 else 0.45)), name=name,
                                     hoverinfo="skip", visible=k == rounds))
        fig.add_trace(go.Scatter(
            x=m.effect, y=m.feature, mode="markers", showlegend=False, visible=k == rounds, marker=dict(size=13, color=cols, line=dict(color=BG, width=1.5)),
            customdata=np.column_stack([m.p, m.p_holm, m.effect - 1.96 * m.se, m.effect + 1.96 * m.se, 100 * m.share_with]),
            hovertemplate="<b>%{y}</b><br>Applications: <b>%{x:+.2f} points</b><br>95% interval %{customdata[2]:+.2f} to %{customdata[3]:+.2f}<br>"
                          "p = %{customdata[0]:.3f}, corrected p = %{customdata[1]:.2f}<br>On %{customdata[4]:.0f}% of letters<extra></extra>"))
    per = len(fig.data) // len(keys)

    def title(k):
        return f"{MESSAGE_TITLE}<br><span style='font-size:13px;color:{MUTED}'>{message_note(M[M.rounds == k], D)}</span>"
    cut = -D["rate_effects"].applied[0]
    if menus:
        fig.update_layout(updatemenus=[dict(
            type="dropdown", x=0, xanchor="left", y=1.12, yanchor="bottom", active=keys.index(rounds),
            bgcolor="#111827", bordercolor="#334155", font=dict(color=TEXT),
            buttons=[dict(label=k, method="update", args=[{"visible": [i // per == j for i in range(len(fig.data))]}, {"title.text": title(k)}])
                     for j, k in enumerate(keys)])])
    fig.add_vline(x=0, line=dict(color=MUTED, width=1.5))
    fig.add_vline(x=cut, line=dict(color=CYAN, width=1.5, dash="dash"))
    fig.add_annotation(x=cut, y=1, yref="paper", yanchor="bottom", xanchor="left", text="Same lift as a rate one point lower", showarrow=False, font=dict(color=CYAN, size=11))
    fig.update_layout(height=600, title=dict(text=title(rounds), y=0.98, yanchor="top"), margin=dict(l=10, r=30, t=180, b=90),
                      legend=dict(orientation="h", x=0, y=-0.16, yanchor="top"),
                      xaxis=dict(title="Change in applications, percentage points", range=[-2.2, 2.5], zeroline=False),
                      yaxis=dict(categoryorder="array", categoryarray=order, automargin=True))
    return fig


def fig_power(D: dict, base=8.5, lift=0.5, power=0.8) -> go.Figure:
    n = np.geomspace(2000, 500000, 160)
    need = letters_needed(lift, base, power)
    fig = go.Figure(go.Scatter(x=n, y=mde(n, base, power), mode="lines", line=dict(color=PALETTE[0], width=3), showlegend=False,
                               hovertemplate="%{x:,.0f} letters in each version<br>can find a lift of <b>%{y:.2f} points</b><extra></extra>"))
    pts = [(need, lift, f"To find +{lift:g} points:<br>{need:,} per version", GREEN, "bottom left")]
    here = 53194 / 2
    pts.append((here, float(mde(here, base, power)), "This experiment,<br>split in half", AMBER, "top right"))
    for x, y, t, c, pos in pts:
        fig.add_trace(go.Scatter(x=[x], y=[y], mode="markers+text", text=[t], textposition=pos, textfont=dict(color=c, size=12), showlegend=False,
                                 marker=dict(size=13, color=c), hovertemplate="%{x:,.0f} letters per version, %{y:.2f} points<extra></extra>"))
    note = f"So what: small lifts need big mailings. Settling a +{lift:g} point idea takes about {2 * need:,} letters in total<br>(two versions, {base:g}% base rate, {power:.0%} power, 5% significance)."
    fig.update_layout(height=430, title=f"Next test: how many letters would settle it?<br><span style='font-size:13px;color:{MUTED}'>{note}</span>",
                      margin=dict(l=70, r=30, t=110, b=60),
                      xaxis=dict(type="log", title="Letters mailed per version (log scale)", tickvals=[2000, 5000, 10000, 20000, 50000, 100000, 200000, 500000],
                                 ticktext=["2k", "5k", "10k", "20k", "50k", "100k", "200k", "500k"]),
                      yaxis=dict(title="Smallest lift it can find (points)", rangemode="tozero"))
    return fig


meta = {
    "day": 29,
    "date": "2026-12-29",
    "title": "A Cheaper Rate or a Better Letter? What 58,168 Loan Offers Say",
    "summary": "",
    "dataset": "Consumer credit marketing field experiment (Bertrand, Karlan, Mullainathan, Shafir & Zinman 2010, Harvard Dataverse): 58,168 randomized loan letters from a South African lender",
    "chart_type": "Experiment report: KPI tiles + price-response curves with metric switch + effect intervals corrected for multiple tests + sample-size curve (Plotly)",
    "tracks": ["stats", "sql"],
    "skills": ["Plotly", "KPI tiles (go.Indicator)", "updatemenus", "make_subplots", "Dash callbacks", "A/B testing (multi-factor experiment)",
               "hypothesis testing", "price elasticity", "randomization (balance) check", "permutation test", "linear probability model with robust errors",
               "multiple-comparison correction (Holm)", "replication across rounds", "sample size and power", "unit economics under loss scenarios",
               "DuckDB SQL", "CTEs", "window functions (AVG OVER)", "regr_slope", "GROUPING SETS", "CASE bucketing", "data-quality checks"],
}

SUBTITLE = ("A lender in South Africa mailed loan offers to past customers and drew two things at random: the <b>monthly interest rate</b> and the <b>wording and photo</b> on the letter. "
            "That makes it a real A/B test of price against message. <b>Use the first menu</b> to switch from applications to collections, interest or profit, "
            "and <b>the second</b> to see whether a winning message wins again in the next mailing. Hover for intervals.")
FOOTER = ('Data: real, anonymized records from <a href="https://doi.org/10.7910/DVN/II4HDS">Bertrand, Karlan, Mullainathan, Shafir and Zinman (2010), Harvard Dataverse</a> (CC0), read from a '
          '<a href="https://github.com/qc2321/causal-factorial">copy on GitHub</a>. Rates are per month. "Interest minus losses" is a scenario, not the lender\'s accounts: 2.5 months of interest on the full balance '
          '(four equal monthly repayments), nothing earned on loans in collections and their whole balance lost. Effects compare customers within the same risk tier and mailing round. '
          'Day 029 of <a href="https://github.com/bruhclient123/100-days-of-data">100 Days of Data</a>.')

# Plotly doesn't wrap titles, so on narrow screens this re-wraps them and makes room above the plots.
PHONE = """<script>
(() => {
  if (window.innerWidth >= 640) return;
  const strip = t => t.replace(/<(?!br)[^>]+>/g, "");
  const wrap = (t, n) => t.split(" ").reduce((a, w) => {
    const last = a[a.length - 1];
    if ((last + " " + w).trim().length > n) a.push(w); else a[a.length - 1] = (last + " " + w).trim();
    return a; }, [""]).join("<br>");
  const title = gd => {
    const [head, ...rest] = strip(gd.layout.title.text).split("<br>");
    return wrap(head, 40) + "<br><span style='font-size:11px;color:#94a3b8'>" + wrap(rest.join(" "), 56) + "</span>";
  };
  const plans = { fig1: [300, 890, 1.22], fig2: [240, 680, 1.12], fig3: [150, 480, null] };
  Plotly.restyle("fig0", { "title.font.size": 10, "number.font.size": 24 });
  for (const [id, [t, h, menu]] of Object.entries(plans)) {
    const gd = document.getElementById(id);
    gd.style.height = h + "px"; gd.closest(".fig").style.height = h + "px";
    const up = { "title.text": title(gd), "title.font.size": 15, "title.xref": "container", "title.x": 0.02, "margin.t": t, height: h };
    for (const ax of ["xaxis", "yaxis", "xaxis2"]) if (gd.layout[ax]) up[ax + ".title.font.size"] = 10;
    if (menu) up["updatemenus[0].y"] = menu;
    if (id === "fig2") { up["yaxis.tickfont.size"] = 9; up["updatemenus[0].x"] = -0.6; up["annotations[0].text"] = "1 point off the rate"; }
    if (id === "fig3") up["margin.l"] = 50;
    Plotly.relayout(gd, up);
    gd.on("plotly_buttonclicked", () => setTimeout(() => Plotly.relayout(gd, { "title.text": title(gd) }), 60));
  }
})();
</script>"""


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "mailers.dta")
        urllib.request.urlretrieve(URL, path)
        save_data(build(path))
    D = load_saved()
    a = D["rate_effects"].iloc[0]
    msg = D["message_effects"].query("rounds == 'Rounds 2 and 3 together'")
    meta["summary"] = (
        f"A lender randomized the rate and the wording on 58,168 loan letters. Each extra point of monthly interest cut applications by {-100 * a.applied / a.mean_applied:.0f}% but raised "
        f"first-month interest by {100 * a.interest / a.mean_interest:.0f}%, and {['none', 'one', 'two', 'three'][int((msg.p_holm < 0.05).sum())]} of eight message changes had an effect that survives a multiple-testing correction.")
    save_plotly_day([fig_kpis(D), fig_price(D), fig_messages(D), fig_power(D)], __file__, meta, subtitle=SUBTITLE, footer=FOOTER + PHONE,
                    heights=[290, 780, 600, 430])
    pd.set_option("display.width", 220, "display.max_columns", 40, "display.max_colwidth", 60)
    print(meta["summary"])
    print(D["checks"].T, D["quality"], D["balance"], D["message_effects"].round(4), D["rate_effects"].T, D["buckets"].iloc[:, :8].round(2), sep="\n\n")
    for mo in (1, 2.5, 4):
        for lo in (0, .5, 1):
            v, s = effect_of(D["rate_effects"], "net", mo, lo)
            print(mo, lo, [f"{x:+.0f} [{x - 1.96 * y:.0f},{x + 1.96 * y:.0f}]" for x, y in zip(v, s)])
    print({x: letters_needed(x) for x in (0.3, 0.5, 0.6, 1)}, mde(53194 / 2))
