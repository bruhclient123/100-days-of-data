"""Day 025 — A restaurant failed its inspection, then earned an A: does the fix last?

DuckDB SQL turns 300,000 violation rows from New York City's restaurant
inspection file into visits, visits into inspection cycles (first visit ->
re-inspection -> next cycle's first visit), and cycles into a performance report.
Plotly shows it, summary.xlsx holds the Excel version with live formulas, and
app.py is the Dash version with borough and cuisine filters.
"""
import shutil
import subprocess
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

import plotly_theme  # noqa: F401  (registers and enables the "midnight" Plotly template)
from publish import save_plotly_day
from theme import BG, MUTED, PALETTE, TEXT

HERE = Path(__file__).resolve().parent
URL = "https://raw.githubusercontent.com/rfordatascience/tidytuesday/main/data/2018/2018-12-11/nyc_restaurants.csv"

PATHS = ["Passed first time", "Failed, then fixed", "Failed twice", "Failed, no re-inspection on file"]
VIOLET, CYAN, GREEN, AMBER, CORAL, GREY = PALETTE[0], PALETTE[1], PALETTE[3], PALETTE[4], PALETTE[5], "#64748b"
PATH_COLORS = dict(zip(PATHS, [GREEN, AMBER, CORAL, GREY]))
BOROS = ["All boroughs", "Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island"]

# Short names for the violation codes, written from the violation_description column.
CODES = {
    "02B": "Hot food not kept hot", "02G": "Cold food not kept cold", "04A": "No food-safety certificate",
    "04H": "Contaminated food", "04L": "Mice", "04M": "Roaches", "04N": "Flies",
    "06A": "Poor worker hygiene", "06C": "Food left unprotected", "06D": "Food surfaces not sanitized",
    "06E": "Utensils stored badly", "06F": "Dirty wiping cloths", "08A": "Building not vermin-proof",
    "08C": "Pesticide misuse", "09C": "Worn food surfaces", "10B": "Plumbing faults",
    "10F": "Worn non-food surfaces", "10H": "Dish sanitizing not set up",
}

# ---------------------------------------------------------------- SQL
SQL_ROWS = """
CREATE TABLE rows_clean AS
SELECT DISTINCT camis, upper(boro) AS boro, cuisine_description AS cuisine, violation_code,
       strptime(inspection_date, '%m/%d/%Y')::DATE AS day,
       inspection_type AS type, action,
       CASE WHEN score::INT >= 0 THEN score::INT END AS score        -- -1 is not a real score
FROM raw
WHERE inspection_date <> '01/01/1900'                                -- permit issued, never inspected
"""

SQL_VISITS = """
CREATE TABLE visits AS                                               -- one row per visit, not per violation
SELECT camis, day,
       CASE type WHEN 'Cycle Inspection / Initial Inspection' THEN 'first'
                 WHEN 'Cycle Inspection / Re-inspection'      THEN 're' END AS stage,
       max(score) AS score, any_value(boro) AS boro, any_value(cuisine) AS cuisine,
       count(*) AS n_rows
FROM rows_clean
WHERE type IN ('Cycle Inspection / Initial Inspection', 'Cycle Inspection / Re-inspection')
GROUP BY camis, day, type
HAVING max(score) IS NOT NULL
"""

SQL_CYCLES = """
CREATE TABLE cycles AS
WITH firsts AS (
  SELECT *, lead(day)    OVER w AS next_day,
            lead(score)  OVER w AS next_score,
            lead(n_rows) OVER w AS next_rows
  FROM visits WHERE stage = 'first'
  WINDOW w AS (PARTITION BY camis ORDER BY day)
),
matched AS (                       -- the first re-inspection on or after each first visit
  SELECT f.*, r.day AS re_day, r.score AS re_score
  FROM firsts f
  ASOF LEFT JOIN (SELECT * FROM visits WHERE stage = 're') r
    ON r.camis = f.camis AND r.day >= f.day
),
checked AS (                       -- drop matches that belong to a later cycle
  SELECT * REPLACE (CASE WHEN ok THEN re_day END AS re_day, CASE WHEN ok THEN re_score END AS re_score)
  FROM (SELECT *, re_day - day <= 180 AND (next_day IS NULL OR re_day < next_day) AS ok FROM matched)
)
SELECT *, CASE WHEN score <= 13    THEN 'Passed first time'
               WHEN re_score <= 13 THEN 'Failed, then fixed'
               WHEN re_score >= 14 THEN 'Failed twice'
               ELSE 'Failed, no re-inspection on file' END AS path,
       next_day - day <= 548 AS followed          -- next first visit seen within 18 months
FROM checked
"""

SQL_COHORT = """
CREATE TABLE cohort AS
SELECT * FROM cycles WHERE day BETWEEN '2015-07-01' AND '2017-05-31'   -- 18 months of follow-up for all
"""

SQL_SCORES = """
SELECT stage, score, count(*) AS visits FROM visits GROUP BY ALL ORDER BY ALL
"""

# Is the gap just location, menu or season? Re-weight the "passed" group to the mix of the "fixed" group.
SQL_ADJUSTED = """
WITH s AS (
  SELECT boro, cuisine, quarter(next_day) AS q,
         count(*) FILTER (path = 'Failed, then fixed') AS n_fixed,
         avg((next_score >= 14)::INT) FILTER (path = 'Failed, then fixed') AS fixed,
         avg((next_score >= 14)::INT) FILTER (path = 'Passed first time')  AS passed
  FROM cohort WHERE followed GROUP BY ALL
)
SELECT sum(n_fixed) AS n, sum(n_fixed * fixed) / sum(n_fixed) * 100 AS fixed,
       sum(n_fixed * passed) / sum(n_fixed) * 100 AS passed_reweighted
FROM s WHERE n_fixed > 0 AND passed IS NOT NULL
"""

SQL_PROBLEMS = """
WITH cited AS (SELECT DISTINCT camis, day, type LIKE '%/ Re-inspection' AS is_re, violation_code AS code
               FROM rows_clean WHERE type LIKE 'Cycle Inspection / %nitial%' OR type = 'Cycle Inspection / Re-inspection'),
grid AS (                          -- every cycle x every common code
  SELECT c.camis, c.re_day, c.score, c.followed, k.code,
         a.code IS NOT NULL AS now, r.code IS NOT NULL AS at_re, n.code IS NOT NULL AS at_next
  FROM cohort c CROSS JOIN codes k
  LEFT JOIN cited a ON a.camis = c.camis AND a.day = c.day      AND NOT a.is_re AND a.code = k.code
  LEFT JOIN cited r ON r.camis = c.camis AND r.day = c.re_day   AND r.is_re     AND r.code = k.code
  LEFT JOIN cited n ON n.camis = c.camis AND n.day = c.next_day AND NOT n.is_re AND n.code = k.code
)
SELECT code, 'next' AS view, count(*) FILTER (now) AS cited,
       100 * avg(at_next::INT) FILTER (now) AS repeat_rate, 100 * avg(at_next::INT) FILTER (NOT now) AS base_rate
FROM grid WHERE followed GROUP BY code
UNION ALL
SELECT code, 're', count(*) FILTER (now), 100 * avg(at_re::INT) FILTER (now), 100 * avg(at_re::INT) FILTER (NOT now)
FROM grid WHERE score >= 14 AND re_day IS NOT NULL GROUP BY code
ORDER BY 2, 4 DESC
"""

# Backtest: use only visits before 2018 to rank restaurants, then look at the first visit of 2018.
SQL_BACKTEST = """
WITH past AS (
  SELECT camis, list(score ORDER BY day DESC) AS h FROM visits
  WHERE stage = 'first' AND day < '2018-01-01' GROUP BY camis
),
y2018 AS (
  SELECT camis, arg_min(score, day) AS score_2018 FROM visits
  WHERE stage = 'first' AND day >= '2018-01-01' GROUP BY camis
)
SELECT h[1] AS last_score, h[2] AS prior_score, score_2018,
       CASE WHEN h[1] <= 13 AND h[2] <= 13 THEN 'Passed both'
            WHEN h[1] <= 13                THEN 'Failed, then passed'
            WHEN h[2] <= 13                THEN 'Passed, then failed'
            ELSE 'Failed both' END AS history
FROM past JOIN y2018 USING (camis) WHERE len(h) >= 2
ORDER BY ALL
"""

SQL_QUALITY = """
SELECT (SELECT count(*) FROM raw) AS raw_rows,
       (SELECT count(*) FROM raw) - (SELECT count(*) FROM (SELECT DISTINCT * FROM raw)) AS duplicate_rows,
       (SELECT count(DISTINCT camis) FROM raw) AS restaurants,
       (SELECT count(*) FROM raw WHERE inspection_date = '01/01/1900') AS never_inspected,
       (SELECT count(*) FROM raw WHERE score IS NULL) AS no_score,
       (SELECT count(*) FROM raw WHERE score::INT < 0) AS negative_score,
       (SELECT count(*) FROM raw WHERE upper(boro) = 'MISSING') AS no_borough,
       (SELECT count(*) FROM visits WHERE stage = 'first') AS first_visits,
       (SELECT count(*) FROM visits WHERE stage = 're') AS re_visits,
       (SELECT count(*) FROM cohort) AS cohort_cycles,
       (SELECT count(DISTINCT camis) FROM cohort) AS cohort_restaurants,
       (SELECT avg(followed::INT) * 100 FROM cohort) AS followed_pct,
       (SELECT count(*) FROM cohort WHERE path = 'Passed first time' AND re_day IS NOT NULL) AS passed_but_revisited
"""


def fix_text(s: str) -> str:
    """The file stores UTF-8 names that were decoded as Latin-1 ('CafÃ©')."""
    try:
        return s.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def dropped_share(counts: pd.Series, f: float) -> float:
    """Visits that vanish when only a share f of rows is kept, estimated from visits seen with 1, 2, 3... rows.

    With independent row sampling, sum_j n_j * (-(1-f)/f)^j over j >= 0 has expectation 0, which gives n_0.
    """
    return -sum(n * (-(1 - f) / f) ** j for j, n in counts.items())


def sampling_check(con) -> pd.DataFrame:
    """TidyTuesday published a random sample of rows. How far could the lost rows move the rates?"""
    v = con.sql("SELECT score >= 14 AS fail, n_rows, count(*) AS n FROM visits WHERE stage = 'first' GROUP BY ALL").df()
    c = con.sql("SELECT path, next_score >= 14 AS fail, next_rows AS n_rows, count(*) AS n FROM cohort WHERE followed GROUP BY ALL").df()
    out = []
    for f in (1.0, 0.9, 0.8, 0.7):
        row = {"share_of_rows_kept": f}
        for name, d in [("first_visit_fail", v), *[(p, c[c.path == p]) for p in PATHS[:3]]]:
            tot = {}
            for fail, g in d.groupby("fail"):
                k = g.set_index("n_rows").n
                tot[bool(fail)] = k.sum() + dropped_share(k, f)
            row[name] = 100 * tot[True] / (tot[True] + tot[False])
        out.append(row)
    return pd.DataFrame(out)


def build(csv: str) -> dict:
    con = duckdb.connect()
    con.execute("CREATE TABLE raw AS SELECT * FROM read_csv(?, all_varchar = true, nullstr = ['NA', ''])", [csv])
    for q in (SQL_ROWS, SQL_VISITS, SQL_CYCLES, SQL_COHORT):
        con.execute(q)
    codes = pd.DataFrame({"code": list(CODES)})  # noqa: F841  (read by DuckDB)
    con.execute("CREATE TABLE codes AS SELECT * FROM codes")
    cycles = con.sql("""SELECT dense_rank() OVER (ORDER BY camis) AS restaurant, boro, cuisine, day, score, re_score,
                               re_day - day AS re_days, path, followed::INT AS followed,
                               CASE WHEN followed THEN next_score END AS next_score,
                               CASE WHEN followed THEN next_day - day END AS next_days
                        FROM cohort ORDER BY restaurant, day""").df()
    cycles["boro"], cycles["cuisine"] = cycles.boro.str.title(), cycles.cuisine.map(fix_text).str.replace(r" \(.*", "", regex=True)
    for col in ("re_score", "re_days", "next_score", "next_days"):
        cycles[col] = cycles[col].astype("Int64")
    cycles["followed"] = cycles.followed.fillna(0).astype(int)
    return {"cycles": cycles, "scores": con.sql(SQL_SCORES).df(), "problems": con.sql(SQL_PROBLEMS).df(),
            "backtest": con.sql(SQL_BACKTEST).df(), "adjusted": con.sql(SQL_ADJUSTED).df(),
            "sampling": sampling_check(con), "quality": con.sql(SQL_QUALITY).df()}


def save_data(D: dict) -> None:
    for name, df in D.items():
        df = df.drop(columns="path", errors="ignore")          # follows from the scores, so it is rebuilt on load
        df.round({c: 3 for c in df.select_dtypes("float").columns}).to_csv(HERE / f"{name}.csv", index=False)


def load_saved() -> dict:
    """Read the small cleaned tables saved next to this file (what app.py and the figures use)."""
    D = {n: pd.read_csv(HERE / f"{n}.csv", parse_dates=["day"] if n == "cycles" else None)
         for n in ("cycles", "scores", "problems", "backtest", "adjusted", "sampling", "quality")}
    c = D["cycles"]
    c["path"] = np.select([c.score <= 13, c.re_score <= 13, c.re_score >= 14], PATHS[:3], PATHS[3])
    return D


# ---------------------------------------------------------------- numbers
def pick(cycles: pd.DataFrame, boro: str = BOROS[0], cuisine: str = "All cuisines") -> pd.DataFrame:
    if boro != BOROS[0]:
        cycles = cycles[cycles.boro == boro]
    return cycles if cuisine == "All cuisines" else cycles[cycles.cuisine == cuisine]


def wilson(k, n, z=1.96):
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return 100 * (mid - half), 100 * (mid + half)


def kpis(c: pd.DataFrame) -> dict:
    fu = c[c.followed == 1]
    again = (fu.next_score >= 14).groupby(fu.path).mean().mul(100)
    re = c[c.path.isin(PATHS[1:3])]
    return {"first_pass": 100 * (c.score <= 13).mean(), "re_pass": 100 * (re.path == PATHS[1]).mean() if len(re) else np.nan,
            "re_days": float(re.re_days.median()) if len(re) else np.nan,
            "fail_after_pass": again.get(PATHS[0], np.nan), "fail_after_fix": again.get(PATHS[1], np.nan)}


def flow(c: pd.DataFrame) -> pd.DataFrame:
    """Cycles by path x what happened at the next first visit."""
    nxt = np.where(c.followed == 0, "none", np.where(c.next_score.fillna(0) >= 14, "fail", "pass"))
    return pd.crosstab(c.path, nxt).reindex(index=PATHS, columns=["pass", "fail", "none"], fill_value=0)


def gap_ci(c: pd.DataFrame, reps: int = 2000) -> tuple:
    """Bootstrap whole restaurants (some have two cycles) for 'fixed' minus 'passed first time'."""
    fu = c[(c.followed == 1) & c.path.isin(PATHS[:2])].assign(f=lambda d: (d.next_score >= 14).astype(int))
    fx = fu.path.eq(PATHS[1])
    g = pd.DataFrame({"r": fu.restaurant, "kf": fu.f * fx, "nf": fx.astype(int), "kp": fu.f * ~fx, "np": (~fx).astype(int)}).groupby("r").sum().to_numpy()
    rng, out = np.random.default_rng(25), []
    for _ in range(reps):
        s = g[rng.integers(0, len(g), len(g))].sum(0)
        out.append(100 * (s[0] / s[1] - s[2] / s[3]))
    return tuple(np.percentile(out, [2.5, 97.5]))


def top_rate(score: pd.Series, y: pd.Series, n: int) -> float:
    """Failure rate among the n highest-scored restaurants; ties at the cut-off count at their average."""
    g = pd.DataFrame({"s": score, "y": y}).groupby("s").y.agg(["sum", "size"]).sort_index(ascending=False)
    hits = left = 0.0
    left = n
    for k, m in g.itertuples(index=False):
        take = min(m, left)
        hits, left = hits + k * take / m, left - take
        if left <= 0:
            break
    return 100 * hits / n


def facts(D: dict) -> dict:
    c, b = D["cycles"], D["backtest"]
    y = b.score_2018 >= 14
    two = b.history == "Failed both"
    s = D["scores"].pivot(index="score", columns="stage", values="visits").fillna(0)
    fu = c[c.followed == 1]
    a_grades = c[c.path.isin(PATHS[:2])]
    return {**kpis(c), "fail_after_two": 100 * (fu[fu.path == PATHS[2]].next_score >= 14).mean(),
            "gap_ci": gap_ci(c), "a_via_fix": 100 * (a_grades.path == PATHS[1]).mean(),
            "at13": int(s["first"][13]), "at14": int(s["first"][14]), "re13": int(s["re"][13]), "re14": int(s["re"][14]),
            "tiers": y.groupby(b.history).agg(["size", "mean"]), "base_2018": 100 * y.mean(), "n_2018": len(b),
            "two_share": 100 * two.mean(), "two_caught": 100 * y[two].sum() / y.sum(), "two_n": int(two.sum()),
            "rule_two": 100 * y[two].mean(), "rule_last": top_rate(b.last_score, y, int(two.sum())),
            "rule_sum": top_rate(b.last_score + b.prior_score, y, int(two.sum())),
            "next_days": fu.groupby("path").next_days.median(),
            "mean_scores": fu[fu.path == PATHS[1]][["score", "re_score", "next_score"]].mean(),
            "pass_low": 100 * (fu[fu.score <= 7].next_score >= 14).mean(),
            "pass_edge": 100 * (fu[fu.score.between(12, 13)].next_score >= 14).mean(),
            "just_failed": 100 * (fu[fu.score.between(14, 15)].next_score >= 14).mean()}


# ---------------------------------------------------------------- figures
def heading(title: str, *lines: str) -> dict:
    sub = "<br>".join(f"<span style='font-size:12px;color:{MUTED}'>{t}</span>" for t in lines)
    return dict(text=f"<b>{title}</b><br>{sub}", x=0, xref="container", xanchor="left", y=1, yanchor="top", pad=dict(t=22),
                yref="container", font=dict(size=17))


TILES = [("first_pass", "Pass the first visit", "%", False), ("re_pass", "Pass the re-inspection", "%", False),
         ("re_days", "Median wait for it", " days", True), ("fail_after_pass", "Fail next time, after a pass", "%", True),
         ("fail_after_fix", "Fail next time, after a fix", "%", True)]


def rgba(hex_: str, a: float) -> str:
    return f"rgba({int(hex_[1:3], 16)},{int(hex_[3:5], 16)},{int(hex_[5:7], 16)},{a})"


def sankey_args(c: pd.DataFrame) -> dict:
    f = flow(c)
    row = f.sum(axis=1)
    failed = row.iloc[1:].sum()
    n = max(row.sum(), 1)
    ends = f.sum()

    def lab(name, k):
        return f"{name}<br>{k:,.0f}"
    labels = [lab("Passed first visit", row.iloc[0]), lab("Failed first visit", failed), lab("Passed re-inspection", row.iloc[1]),
              lab("Failed re-inspection", row.iloc[2]), lab("No re-inspection on file", row.iloc[3]),
              lab("Passed next time", ends["pass"]), lab("Failed next time", ends["fail"]), lab("No later visit on file", ends["none"])]
    values = [*row.iloc[1:].tolist(), *f.iloc[0].tolist(), *f.iloc[1].tolist(), *f.iloc[2].tolist(), *f.iloc[3].tolist()]
    hover = [f"{v / n * 100:.1f}% of all cycles" for v in values[:3]]
    for p in PATHS:
        seen = max(f.loc[p, ["pass", "fail"]].sum(), 1)
        hover += [f"{f.loc[p, 'pass'] / seen * 100:.0f}% of those with a next visit", f"{f.loc[p, 'fail'] / seen * 100:.0f}% of those with a next visit",
                  f"{f.loc[p, 'none'] / max(row[p], 1) * 100:.0f}% of this group"]
    return {"values": values, "labels": labels, "hover": hover}


def fig_flow(D: dict, boro: str = BOROS[0], cuisine: str = "All cuisines", menus: bool = True) -> go.Figure:
    city, c = kpis(D["cycles"]), pick(D["cycles"], boro, cuisine)
    k = kpis(c)
    fig = make_subplots(rows=3, cols=6, row_heights=[0.15, 0.15, 0.7], vertical_spacing=0.07,
                        specs=[[{"type": "indicator", "colspan": 2}, None] * 3,
                               [{"type": "indicator", "colspan": 3}, None, None] * 2,
                               [{"type": "domain", "colspan": 6}, *[None] * 5]])
    whole = boro == BOROS[0] and cuisine == "All cuisines"
    for i, (col, label, suf, low) in enumerate(TILES):
        up, down = (CORAL, GREEN) if low else (GREEN, CORAL)
        fig.add_trace(go.Indicator(
            mode="number" if whole else "number+delta", value=k[col], number=dict(suffix=suf, valueformat=".0f", font=dict(size=28, color=TEXT)),
            delta=dict(reference=city[col], valueformat="+.1f", suffix=" vs city", font=dict(size=12),
                       increasing=dict(color=up, symbol=""), decreasing=dict(color=down, symbol="")),
            title=dict(text=label, font=dict(size=12, color=MUTED))), row=1 if i < 3 else 2, col=[1, 3, 5, 1, 4][i])
    s = sankey_args(c)
    end = [GREEN, CORAL, GREY]
    link_colors = [rgba(AMBER, .35), rgba(CORAL, .35), rgba(GREY, .35)] + [rgba(x, .35 if x != GREY else .2) for x in end] * 4
    fig.add_trace(go.Sankey(
        arrangement="fixed", textfont=dict(color=TEXT, size=12, shadow="none"),
        node=dict(label=s["labels"], pad=16, thickness=12, line=dict(width=0), color=[GREEN, CORAL, AMBER, CORAL, GREY, GREEN, CORAL, GREY],
                  x=[.001, .001, .4, .4, .4, .999, .999, .999], y=[.3, .82, .72, .9, .99, .25, .68, .95],
                  hovertemplate="%{label}<extra></extra>"),
        link=dict(source=[1, 1, 1, 0, 0, 0, 2, 2, 2, 3, 3, 3, 4, 4, 4], target=[2, 3, 4, 5, 6, 7, 5, 6, 7, 5, 6, 7, 5, 6, 7],
                  value=s["values"], color=link_colors, customdata=s["hover"],
                  hovertemplate="%{source.label} → %{target.label}<br><b>%{value:,.0f}</b> inspection cycles<br>%{customdata}<extra></extra>")),
        row=3, col=1)
    fig.update_layout(height=800, margin=dict(l=8, r=8, t=175, b=34), title=heading(
        "From one inspection cycle to the next",
        f"So what: {city['re_pass']:.0f}% of failing restaurants pass the re-inspection,",
        f"but {city['fail_after_fix']:.0f}% of those fail again at their next first visit,",
        f"against {city['fail_after_pass']:.0f}% of restaurants that passed first time."))
    if menus:
        buttons = []
        for b in BOROS:
            cb = pick(D["cycles"], b)
            kb, sb = kpis(cb), sankey_args(cb)
            buttons.append(dict(label=b, method="restyle", args=[{
                "value": [kb[t[0]] for t in TILES] + [None], "mode": ["number" if b == BOROS[0] else "number+delta"] * 5 + [None],
                "node.label": [None] * 5 + [sb["labels"]], "link.value": [None] * 5 + [sb["values"]],
                "link.customdata": [None] * 5 + [sb["hover"]]}, list(range(6))]))
        fig.update_layout(updatemenus=[dict(type="dropdown", x=0, xanchor="left", y=1.03, yanchor="bottom", buttons=buttons, active=BOROS.index(boro))])
    return fig


def fig_scores(D: dict, stage: str = "first", menus: bool = True) -> go.Figure:
    s = D["scores"].pivot(index="score", columns="stage", values="visits").reindex(range(41)).fillna(0)
    fu = D["cycles"][(D["cycles"].followed == 1) & (D["cycles"].score <= 40)]
    g = (fu.next_score >= 14).groupby(fu.score).agg(["sum", "size"])
    g = g[g["size"] >= 80]
    lo, hi = wilson(g["sum"], g["size"])
    p = 100 * g["sum"] / g["size"]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.12, row_heights=[0.5, 0.5],
                        subplot_titles=["Visits at each score, first visits" if stage == "first" else "Visits at each score, re-inspections", "% failing their next first visit"])
    colors = [GREEN if x <= 13 else CORAL for x in s.index]
    fig.add_trace(go.Bar(x=s.index, y=s[stage], marker_color=colors, showlegend=False,
                         hovertemplate="Score %{x}<br><b>%{y:,.0f}</b> visits<extra></extra>"), row=1, col=1)
    fig.add_trace(go.Scatter(x=g.index, y=p, mode="markers", marker=dict(size=8, color=[GREEN if x <= 13 else CORAL for x in g.index]),
                             error_y=dict(type="data", symmetric=False, array=hi - p, arrayminus=p - lo, color=GREY, thickness=1.2, width=0),
                             customdata=np.stack([g["size"], lo, hi], 1), showlegend=False,
                             hovertemplate="Score %{x} at the first visit<br><b>%{y:.0f}%</b> failed next time<br>95% CI %{customdata[1]:.0f}–%{customdata[2]:.0f}%"
                                           "<br>%{customdata[0]:,.0f} cycles<extra></extra>"), row=2, col=1)
    F = facts(D)
    for r in (1, 2):
        fig.add_vline(x=13.5, line=dict(color=MUTED, width=1, dash="dot"), row=r, col=1)
    fig.add_annotation(x=13.5, y=0.97, yref="y domain", xref="x", text="pass (0–13) ", showarrow=False, xanchor="right", font=dict(color=GREEN, size=12), bgcolor=BG)
    fig.add_annotation(x=13.8, y=0.97, yref="y domain", xref="x", text=" fail (14+)", showarrow=False, xanchor="left", font=dict(color=CORAL, size=12), bgcolor=BG)
    fig.update_annotations(selector=dict(xref="paper"), font=dict(size=13, color=TEXT), x=0, xanchor="left")
    fig.update_layout(height=700, margin=dict(l=55, r=15, t=180, b=55), bargap=0.15, title=heading(
        "How much does a passing score tell you?",
        f"So what: {F['at13'] / F['at14']:.1f} times as many visits end on 13 as on 14,",
        "but risk climbs steadily. A narrow pass (12–13) still fails",
        f"next time in {F['pass_edge']:.0f}% of cases, a clean one (0–7) in {F['pass_low']:.0f}%."),
        xaxis2=dict(title="Inspection score (points)", dtick=5, range=[-0.8, 40.8]),
        yaxis=dict(title="Visits", tickformat=",", rangemode="tozero"), yaxis2=dict(title="% failing", ticksuffix="%", range=[0, 80]))
    if menus:
        fig.update_layout(updatemenus=[dict(type="buttons", direction="left", x=0, xanchor="left", y=1.08, yanchor="bottom", showactive=False, buttons=[
            dict(label=n, method="update", args=[{"y": [s[k].tolist()]}, {"annotations[0].text": f"Visits at each score, {n.lower()}"}, [0]]) for n, k in (("First visits", "first"), ("Re-inspections", "re"))])])
    return fig


VIEWS = {"At the next first visit": "next", "At the re-inspection": "re"}


def problem_table(D: dict, view: str = "next") -> pd.DataFrame:
    p = D["problems"]
    p = p[(p["view"] == view) & (p.cited >= 1000)].assign(name=lambda d: d.code.map(CODES), lift=lambda d: d.repeat_rate / d.base_rate)
    return p.sort_values("repeat_rate").reset_index(drop=True)


def problem_args(D: dict, view: str) -> tuple[dict, dict, dict]:
    p = problem_table(D, view)
    lx, ly = [], []
    for r in p.itertuples():
        lx += [r.base_rate, r.repeat_rate, None]
        ly += [r.name, r.name, None]
    cd = np.stack([p.lift, p.cited], 1).tolist()
    return (dict(x=lx, y=ly), dict(x=p.base_rate.tolist(), y=p.name.tolist(), customdata=cd),
            dict(x=p.repeat_rate.tolist(), y=p.name.tolist(), customdata=cd, text=[f" {v:.1f}x" for v in p.lift]))


def fig_problems(D: dict, view: str = "next", menus: bool = True) -> go.Figure:
    a, b, c = problem_args(D, view)
    fig = go.Figure([
        go.Scatter(**a, mode="lines", line=dict(color="#334155", width=3), hoverinfo="skip", showlegend=False),
        go.Scatter(**b, mode="markers", name="Not cited before", marker=dict(size=10, color=GREY),
                   hovertemplate="<b>%{y}</b><br>%{x:.0f}% of restaurants not cited for it before<extra></extra>"),
        go.Scatter(**c, mode="markers+text", name="Cited before", marker=dict(size=12, color=VIOLET), textposition="middle right", textfont=dict(color=TEXT, size=11),
                   hovertemplate="<b>%{y}</b><br>%{x:.0f}% cited for it again<br>%{customdata[0]:.1f}x the rate of restaurants not cited before<br>"
                                 "%{customdata[1]:,.0f} citations followed<extra></extra>")])
    q = problem_table(D, "next").set_index("name")
    fig.update_layout(height=680, margin=dict(l=175, r=30, t=215, b=55), title=heading(
        "Which problems come back?",
        f"So what: pests stick. Mice return in {q.repeat_rate['Mice']:.0f}% of cases,",
        f"{q.lift['Mice']:.1f}x the rate elsewhere, and roaches at {q.lift['Roaches']:.1f}x.",
        f"Worn non-food surfaces are common either way ({q.lift['Worn non-food surfaces']:.1f}x)."),
        legend=dict(orientation="h", x=0, y=1.0, yanchor="bottom", xanchor="left"), hovermode="closest",
        xaxis=dict(title="% cited for the problem", ticksuffix="%", range=[0, 48]), yaxis=dict(showgrid=False))
    if menus:
        buttons = []
        for name, v in VIEWS.items():
            t = problem_args(D, v)
            buttons.append(dict(label=name, method="update", args=[{
                "x": [z["x"] for z in t], "y": [z["y"] for z in t], "customdata": [None, t[1]["customdata"], t[2]["customdata"]], "text": [None, None, t[2]["text"]]},
                {"yaxis.categoryorder": "array", "yaxis.categoryarray": t[1]["y"]}]))
        fig.update_layout(updatemenus=[dict(type="dropdown", x=0, xanchor="left", y=1.115, yanchor="bottom", buttons=buttons, active=list(VIEWS.values()).index(view))])
    return fig


TIERS = ["Passed both", "Failed, then passed", "Passed, then failed", "Failed both"]


def fig_tiers(D: dict) -> go.Figure:
    F, b = facts(D), D["backtest"]
    y = (b.score_2018 >= 14).groupby(b.history).agg(["sum", "size"]).loc[TIERS]
    p = 100 * y["sum"] / y["size"]
    lo, hi = wilson(y["sum"], y["size"])
    fig = go.Figure(go.Bar(
        y=[f"{t}<br><span style='color:{MUTED};font-size:11px'>{n:,} restaurants</span>" for t, n in zip(TIERS, y["size"])], x=p, orientation="h",
        marker_color=[GREEN, AMBER, AMBER, CORAL], width=0.6, text=[f"<b>{v:.0f}%</b>" for v in p], textposition="inside", insidetextanchor="start",
        textfont=dict(color=BG, size=14), customdata=np.stack([y["size"], lo, hi], 1),
        error_x=dict(type="data", symmetric=False, array=hi - p, arrayminus=p - lo, color=TEXT, thickness=1.4, width=4),
        hovertemplate="<b>%{x:.1f}%</b> failed their first visit of 2018<br>95% CI %{customdata[1]:.1f}–%{customdata[2]:.1f}%<br>%{customdata[0]:,.0f} restaurants<extra></extra>"))
    fig.add_vline(x=F["base_2018"], line=dict(color=MUTED, width=1, dash="dot"),
                  annotation=dict(text=f"average {F['base_2018']:.0f}%", font=dict(color=MUTED, size=12), yanchor="bottom", y=1, xanchor="center"))
    fig.update_layout(height=470, margin=dict(l=150, r=20, t=165, b=55), title=heading(
        "Who should be visited first?",
        "Last two first visits before 2018, and the first result in 2018.",
        f"So what: two failures in a row flag {F['two_share']:.0f}% of restaurants",
        f"and {F['two_caught']:.0f}% of the failures that followed."),
        xaxis=dict(title="% failing their first visit of 2018", ticksuffix="%", range=[0, 65]), yaxis=dict(showgrid=False))
    return fig


# ---------------------------------------------------------------- Excel
def save_excel(D: dict) -> None:
    """summary.xlsx: KPI sheet with a borough picker and a pivot-style sheet, all formulas over the Data sheet."""
    from openpyxl import Workbook, load_workbook
    from openpyxl.formatting.rule import DataBarRule
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    c = D["cycles"].assign(failed_next=lambda d: ((d.followed == 1) & (d.next_score >= 14)).astype(int))
    data = c.groupby(["boro", "cuisine", "path"], as_index=False).agg(cycles=("score", "size"), followed=("followed", "sum"), failed_next=("failed_next", "sum"))
    wb = Workbook()
    kpi, piv, dat = wb.active, wb.create_sheet("Pivot"), wb.create_sheet("Data")
    kpi.title = "KPI"
    bold, big = Font(bold=True), Font(bold=True, size=14)
    head, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="4C3FBF")

    def header(ws, row, names, width=18):
        for j, n in enumerate(names, 1):
            x = ws.cell(row, j, n)
            x.font, x.fill, x.alignment = head, fill, Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[get_column_letter(j)].width = width
        ws.row_dimensions[row].height = 34
        ws.freeze_panes = ws.cell(row + 1, 2)

    header(dat, 1, ["Borough", "Cuisine", "Path", "Cycles", "With a next visit", "Failed next visit"], 24)
    for r in data.itertuples(index=False):
        dat.append(list(r))
    n = dat.max_row
    dat.auto_filter.ref = f"A1:F{n}"

    def total(col, path, boro):
        q = f'Data!$C$2:$C${n},"{path}"' if path else f'Data!$C$2:$C${n},"*"'
        return f"SUMIFS(Data!${col}$2:${col}${n},{q},Data!$A$2:$A${n},{boro})"

    kpi["A1"], kpi["A1"].font = "Restaurant re-inspection scorecard", big
    kpi["A2"], kpi["B2"] = "Borough (pick from the list):", BOROS[0]
    kpi["B2"].font, kpi["B2"].fill = bold, PatternFill("solid", fgColor="FFF2CC")
    dv = DataValidation(type="list", formula1='"' + ",".join(BOROS) + '"')
    kpi.add_data_validation(dv)
    dv.add("B2")
    header(kpi, 4, ["Measure", "Selected", "Citywide", "Difference (points)"])
    sel, every = f'IF($B$2="{BOROS[0]}","*",$B$2)', '"*"'
    P, X, T, N = PATHS

    def rate(a, b):
        return lambda w: f"=({'+'.join(total(c_, p, w) for c_, p in a)})/({'+'.join(total(c_, p, w) for c_, p in b)})"
    rows = [("Pass the first visit", rate([("D", P)], [("D", None)])), ("Pass the re-inspection", rate([("D", X)], [("D", X), ("D", T)])),
            ("Fail next time, after a first-visit pass", rate([("F", P)], [("E", P)])), ("Fail next time, after a fix", rate([("F", X)], [("E", X)])),
            ("Fail next time, after failing twice", rate([("F", T)], [("E", T)]))]
    for i, (name, f) in enumerate(rows, 5):
        kpi.cell(i, 1, name)
        kpi.cell(i, 2, f(sel)).number_format = kpi.cell(i, 3, f(every)).number_format = "0.0%"
        kpi.cell(i, 4, f"=(B{i}-C{i})*100").number_format = "+0.0;-0.0;0.0"
    kpi["A11"], kpi["B11"], kpi["C11"] = "Inspection cycles", f"={total('D', None, sel)}", f"={total('D', None, every)}"
    kpi["B11"].number_format = kpi["C11"].number_format = "#,##0"
    kpi["A13"] = "Cycles starting July 2015 to May 2017. Built from a random sample of the city's violation rows, so counts are lower than the city's totals."
    kpi.column_dimensions["A"].width = 40

    piv["A1"], piv["A1"].font = "Cycles by borough and path, with the rate of failing the next first visit", big
    header(piv, 3, ["Borough", *PATHS, "Total", *[f"Fail next: {p.lower()}" for p in PATHS[:3]]])
    for i, b in enumerate(BOROS[1:], 4):
        piv.cell(i, 1, b)
        for j, p in enumerate(PATHS, 2):
            piv.cell(i, j, f"={total('D', p, f'$A{i}')}").number_format = "#,##0"
        piv.cell(i, 6, f"=SUM(B{i}:E{i})").number_format = "#,##0"
        for j, p in enumerate(PATHS[:3], 7):
            piv.cell(i, j, f"={total('F', p, f'$A{i}')}/{total('E', p, f'$A{i}')}").number_format = "0.0%"
    e = 3 + len(BOROS)
    piv.cell(e, 1, "Five boroughs").font = bold
    for j in range(2, 7):
        L = get_column_letter(j)
        piv.cell(e, j, f"=SUM({L}4:{L}{e - 1})").number_format = "#,##0"
        piv.cell(e, j).font = bold
    piv.conditional_formatting.add(f"H4:H{e - 1}", DataBarRule("num", 0, "num", 1, color="FBBF24"))
    path = HERE / "summary.xlsx"
    wb.save(path)

    # recalculate with LibreOffice so values show in any previewer, then check them against pandas
    office = shutil.which("soffice")
    if not office:
        print("LibreOffice not found: formulas saved but not checked")
        return
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([office, "--headless", "--convert-to", "xlsx", "--outdir", tmp, str(path)], check=True, capture_output=True)
        v = load_workbook(Path(tmp) / "summary.xlsx", data_only=True)
        shutil.copy(Path(tmp) / "summary.xlsx", path)
    k = kpis(c)
    for r, col in [(5, "first_pass"), (6, "re_pass"), (7, "fail_after_pass"), (8, "fail_after_fix")]:
        assert abs(v["KPI"].cell(r, 2).value * 100 - k[col]) < 1e-6 and abs(v["KPI"].cell(r, 3).value * 100 - k[col]) < 1e-6, col
    assert v["KPI"]["C11"].value == len(c)
    for i, b in enumerate(BOROS[1:], 4):
        cb = pick(c, b)
        assert v["Pivot"].cell(i, 6).value == len(cb) and abs(v["Pivot"].cell(i, 8).value * 100 - kpis(cb)["fail_after_fix"]) < 1e-6
    print("summary.xlsx: formulas match pandas")


meta = {
    "day": 25,
    "date": "2026-12-25",
    "title": "Failed the Health Inspection, Then Earned an A: Does the Fix Last?",
    "summary": "",
    "dataset": "NYC restaurant inspection results (DOHMH via TidyTuesday 2018-12-11): random sample of 300,000 violation rows, mostly 2015 to December 2018",
    "chart_type": "KPI tiles + inspection-outcome Sankey + score histogram with risk curve + repeat-problem dumbbell (Plotly)",
    "tracks": ["sql", "bi", "public", "stats"],
    "skills": ["Plotly", "KPI tiles (go.Indicator)", "Sankey diagram", "updatemenus", "make_subplots", "dumbbell chart", "Dash callbacks",
               "DuckDB SQL", "CTEs", "window functions (LEAD, DENSE_RANK)", "ASOF JOIN", "conditional aggregation (FILTER)", "cohort follow-up",
               "direct standardization", "cluster bootstrap", "Wilson confidence intervals", "backtesting a targeting rule",
               "sampling-bias check", "data-quality checks", "Excel formulas (openpyxl)"],
}

SUBTITLE = ("In New York City a restaurant that scores 14 or more points at its first visit gets a second inspection, and that second score can still earn it an A. "
            "This report follows restaurants to their <i>next</i> cycle to see whether the fix held. <b>Pick a borough</b> to update the tiles and the flow, "
            "<b>switch</b> between first visits and re-inspections, and <b>choose when</b> to look for repeat problems. Hover for exact numbers.")
FOOTER = ('Data: real records from <a href="https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j">NYC DOHMH restaurant '
          'inspection results</a>, read from a <a href="https://github.com/rfordatascience/tidytuesday/tree/main/data/2018/2018-12-11">TidyTuesday copy</a> that keeps a random '
          'sample of 300,000 violation rows, so some visits are missing and counts are lower than the city\'s totals. Cycles start July 2015 to May 2017; the last visits are from '
          'December 2018. "Fail" here means a score of 14 or more, not a closure. Day 025 of <a href="https://github.com/bruhclient123/100-days-of-data">100 Days of Data</a>.')


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        raw = str(Path(tmp) / "inspections.csv")
        urllib.request.urlretrieve(URL, raw)
        save_data(build(raw))
    D = load_saved()
    save_excel(D)
    F = facts(D)
    meta["summary"] = (
        f"{F['re_pass']:.0f}% of New York City restaurants that fail a first health inspection pass the re-inspection weeks later, but {F['fail_after_fix']:.0f}% of those "
        f"fail again at the next cycle's first visit, against {F['fail_after_pass']:.0f}% of restaurants that passed first time. Built in SQL from 300,000 violation rows, with a "
        "backtested rule for which restaurants to visit first.")
    save_plotly_day([fig_flow(D), fig_scores(D), fig_problems(D), fig_tiers(D)], __file__, meta, subtitle=SUBTITLE, footer=FOOTER,
                    heights=[800, 700, 680, 470])
    pd.set_option("display.width", 220, "display.max_columns", 30)
    print({k: v for k, v in F.items() if not hasattr(v, "index")})
    for t in ("tiers", "next_days", "mean_scores"):
        print(F[t], "\n")
    print(D["quality"].T, D["adjusted"], D["sampling"], problem_table(D), problem_table(D, "re"), flow(D["cycles"]), sep="\n\n")
    print(pd.DataFrame({b: kpis(pick(D["cycles"], b)) for b in BOROS}).T)
