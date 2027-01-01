"""Day 032 — One search group clicks almost four times as often: better search, or a broken log?

400,165 raw search events from Wikimedia, two groups, one big gap. DuckDB SQL turns
the events into sessions, checks whether both groups were recorded the same way, puts
them on the same yardstick, and builds the funnel for the group that can be trusted.
Plotly shows the audit. Only aggregated tables are saved here. app.py is the Dash version.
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

import plotly_theme  # noqa: F401  (registers and enables the "midnight" Plotly template)
from publish import save_plotly_day
from theme import BG, MUTED, PALETTE, TEXT

HERE = Path(__file__).resolve().parent
URL = "https://raw.githubusercontent.com/wikimedia-research/Discovery-Hiring-Analyst-2016/master/events_log.csv.gz"

CYAN, GREEN, AMBER, CORAL, GREY = PALETTE[1], PALETTE[3], PALETTE[4], PALETTE[5], "#64748b"
COLOR = {"A": AMBER, "B": CYAN}
STAY = 30                                   # seconds on the page that count as "stayed"

# ---------------------------------------------------------------- SQL
# Four timestamps were saved as 2.0160303e+13, so cast through a number before parsing.
EVENTS_SQL = """
CREATE TABLE events AS
SELECT uuid, session_id, upper("group") AS grp, action, page_id,
       strptime(CAST(CAST(CAST(timestamp AS DOUBLE) AS BIGINT) AS VARCHAR), '%Y%m%d%H%M%S') AS ts,
       TRY_CAST(checkin AS INT)         AS checkin,
       TRY_CAST(n_results AS INT)       AS n_results,
       TRY_CAST(result_position AS INT) AS position
FROM read_csv(?, header = true, all_varchar = true)
"""

# One row per session. A "step" is a search or a click; check-ins are only heartbeats.
SESSIONS_SQL = """
CREATE TABLE sessions AS
WITH steps AS (
  SELECT *,
         row_number() OVER s                    AS step,
         lead(action) OVER s                    AS next_action
  FROM events
  WHERE action <> 'checkin'
  WINDOW s AS (PARTITION BY session_id ORDER BY ts, action = 'visitPage', uuid)
),
stay AS (
  SELECT page_id, max(checkin) AS seconds FROM events WHERE action = 'checkin' GROUP BY page_id
),
rolled AS (
  SELECT session_id,
         any_value(grp)                                             AS grp,
         min(ts)                                                    AS started,
         count(*)                                                   AS steps,
         arg_min(action, step)                                      AS first_action,
         arg_min(n_results, step)                                   AS first_results,
         max(n_results)                                             AS best_results,
         arg_min(next_action, step)                                 AS second_action,
         min(step)             FILTER (action = 'visitPage')        AS click_step,
         arg_min(page_id, step) FILTER (action = 'visitPage')       AS clicked_page,
         arg_min(position, step) FILTER (action = 'visitPage')      AS clicked_position,
         string_agg(CASE action WHEN 'visitPage' THEN 'click' ELSE 'search' END, ' > ' ORDER BY step)
           FILTER (step <= 3)                                       AS path
  FROM steps
  GROUP BY session_id
)
SELECT rolled.*,
       click_step IS NOT NULL                                       AS clicked,
       coalesce(stay.seconds, 0)                                    AS stay_seconds
FROM rolled
LEFT JOIN stay ON stay.page_id = rolled.clicked_page
WHERE first_action = 'searchResultPage'
"""

# Each line of the yardstick chart: numerator over denominator, per group.
YARD_SQL = """
SELECT grp,
       count(*)                                                     AS n_all,
       count(*) FILTER (clicked)                                    AS x_all,
       count(*) FILTER (steps > 1)                                  AS n_follow,
       count(*) FILTER (steps > 1 AND clicked)                      AS x_follow,
       count(*) FILTER (steps > 1)                                  AS n_first,
       count(*) FILTER (second_action = 'visitPage')                AS x_first,
       count(*) FILTER (clicked)                                    AS n_stay,
       count(*) FILTER (clicked AND stay_seconds >= 30)             AS x_stay,
       count(*) FILTER (clicked)                                    AS n_after,
       count(*) FILTER (steps > click_step)                         AS x_after,
       count(*)                                                     AS n_single,
       count(*) FILTER (steps = 1)                                  AS x_single
FROM sessions
GROUP BY grp ORDER BY grp
"""

LENGTH_SQL = """
SELECT grp, least(steps, 10) AS steps, count(*) AS sessions,
       count(*) / sum(count(*)) OVER (PARTITION BY grp) AS share
FROM sessions GROUP BY grp, least(steps, 10) ORDER BY 1, 2
"""

DAILY_SQL = """
WITH blanks AS (
  SELECT grp, ts::DATE AS day, avg((position IS NULL)::INT) AS blank_position
  FROM events WHERE action = 'visitPage' GROUP BY ALL
),
days AS (
  SELECT grp, started::DATE AS day, count(*) AS sessions,
         count(*) FILTER (clicked)                                       AS clickers,
         avg(clicked::INT)                                               AS ctr,
         avg((steps = 1)::INT)                                           AS single_search,
         avg((first_results = 0)::INT)                                   AS zero_results,
         avg((steps > click_step)::INT) FILTER (clicked)                 AS after_click
  FROM sessions GROUP BY ALL
)
SELECT * FROM days JOIN blanks USING (grp, day) ORDER BY grp, day
"""

PERIODS = {"After the change, Mar 4-8": "started >= DATE '2016-03-04'",
           "Before the change, Mar 1-3": "started < DATE '2016-03-04'",
           "All eight days": "true"}

FUNNEL_SQL = """
SELECT count(*)                                                AS searched,
       count(*) FILTER (best_results > 0)                      AS saw_results,
       count(*) FILTER (best_results > 0 AND clicked)          AS clicked,
       count(*) FILTER (best_results > 0 AND clicked AND stay_seconds >= 30) AS stayed
FROM sessions WHERE grp = 'B' AND {where}
"""

NEXT_SQL = """
SELECT CASE WHEN first_results = 0 THEN 'None'
            WHEN first_results < 5 THEN '1-4'
            WHEN first_results < 20 THEN '5-19'
            ELSE '20 or more' END                              AS results,
       count(*)                                                AS sessions,
       count(*) FILTER (second_action = 'visitPage')           AS click_next,
       count(*) FILTER (second_action = 'searchResultPage')    AS search_next,
       count(*) FILTER (steps = 1)                             AS nothing_next,
       count(*) FILTER (clicked)                               AS ever_clicked
FROM sessions WHERE grp = 'B' AND {where}
GROUP BY 1 ORDER BY min(first_results)
"""

QUALITY_SQL = """
SELECT 'Rows' AS "check", count(*) AS value FROM events
UNION ALL SELECT 'Sessions', count(DISTINCT session_id) FROM events
UNION ALL SELECT 'Duplicate event IDs', count(*) - count(DISTINCT uuid) FROM events
UNION ALL SELECT 'Sessions that appear in both groups', count(*) FROM (SELECT 1 FROM events GROUP BY session_id HAVING count(DISTINCT grp) > 1)
UNION ALL SELECT 'Sessions that do not start with a search', (SELECT count(DISTINCT session_id) FROM events) - (SELECT count(*) FROM sessions)
UNION ALL SELECT 'Clicks with no result position', count(*) FILTER (action = 'visitPage' AND position IS NULL) FROM events
UNION ALL SELECT 'Of those, after 20:23:03 UTC on March 3', count(*) FILTER (action = 'visitPage' AND position IS NULL AND ts > TIMESTAMP '2016-03-03 20:23:03') FROM events
UNION ALL SELECT 'Clicked positions above 100', count(*) FILTER (action = 'visitPage' AND position > 100) FROM events
UNION ALL SELECT 'Sessions with 50 or more searches', count(*) FROM (SELECT 1 FROM events WHERE action = 'searchResultPage' GROUP BY session_id HAVING count(*) >= 50)
"""


def build(path: str) -> dict:
    """Raw log -> the small tables the charts use."""
    con = duckdb.connect()
    con.execute(EVENTS_SQL, [path])
    con.execute(SESSIONS_SQL)
    wide = con.sql(YARD_SQL).df().set_index("grp")
    yard = pd.DataFrame([(k, g, int(wide.loc[g, f"x_{k}"]), int(wide.loc[g, f"n_{k}"]))
                         for k in ["all", "follow", "first", "stay", "after", "single"] for g in "AB"],
                        columns=["measure", "grp", "x", "n"])
    funnel = pd.concat([con.sql(FUNNEL_SQL.format(where=w)).df().assign(period=p) for p, w in PERIODS.items()])
    nxt = pd.concat([con.sql(NEXT_SQL.format(where=w)).df().assign(period=p) for p, w in PERIODS.items()])
    quality = con.sql(QUALITY_SQL).df()
    extra = con.sql("""
        SELECT 'Scientific-notation timestamps' AS "check", count(*) AS value FROM read_csv(?, header = true, all_varchar = true) WHERE timestamp LIKE '%e+%'
        """, params=[path]).df()
    clicks = con.sql("""SELECT grp, count(*) AS clickers, avg((clicked_position = 1)::INT) AS first_result,
                        avg((clicked_position <= 3)::INT) AS top_three FROM sessions WHERE clicked GROUP BY grp ORDER BY grp""").df()
    paths = con.sql("""SELECT grp, path, count(*) AS sessions, count(*) / sum(count(*)) OVER (PARTITION BY grp) AS share
                       FROM sessions GROUP BY grp, path QUALIFY row_number() OVER (PARTITION BY grp ORDER BY count(*) DESC) <= 6 ORDER BY grp, sessions DESC""").df()
    # Independent pandas check of the headline numbers.
    raw = pd.read_csv(path)
    s = raw[raw.action != "checkin"].groupby("session_id").agg(g=("group", "first"), steps=("uuid", "size"), v=("action", lambda a: (a == "visitPage").any()))
    firsts = con.sql("SELECT session_id FROM sessions").df().session_id
    s = s.loc[firsts]
    for g in "AB":
        d = s[s.g == g.lower()]
        assert int(d.v.sum()) == wide.loc[g, "x_all"] and int((d.steps == 1).sum()) == wide.loc[g, "x_single"]
    return {"yardsticks": yard, "lengths": con.sql(LENGTH_SQL).df(), "daily": con.sql(DAILY_SQL).df(), "funnel": funnel,
            "next_step": nxt, "quality": pd.concat([quality, extra]), "clicks": clicks, "paths": paths}


TABLES = ["yardsticks", "lengths", "daily", "funnel", "next_step", "quality", "clicks", "paths"]


def save_data(D: dict) -> None:
    for t in TABLES:
        D[t].to_csv(HERE / f"{t}.csv", index=False, float_format="%.8g")


def load_saved() -> dict:
    D = {t: pd.read_csv(HERE / f"{t}.csv", keep_default_na=False, na_values=[""]) for t in TABLES}
    D["daily"]["day"] = pd.to_datetime(D["daily"].day)
    return D


# ---------------------------------------------------------------- statistics
def rate(D: dict, measure: str, g: str) -> tuple[float, int]:
    r = D["yardsticks"].query("measure == @measure and grp == @g").iloc[0]
    return r.x / r.n, int(r.n)


def gap(D: dict, measure: str) -> tuple[float, float]:
    """A minus B in percentage points, and its 95% margin (two-proportion interval)."""
    (a, na), (b, nb) = rate(D, measure, "A"), rate(D, measure, "B")
    return 100 * (a - b), 196 * np.sqrt(a * (1 - a) / na + b * (1 - b) / nb)


def a_if_missing(D: dict, share) -> float:
    """Group A's clickthrough if `share` of its sessions were one-search sessions the log left out."""
    return rate(D, "all", "A")[0] * (1 - np.asarray(share))


def break_even(D: dict) -> float:
    return 1 - rate(D, "all", "B")[0] / rate(D, "all", "A")[0]


def sessions_needed(base: float, lift: float, power_z: float = 0.8416) -> int:
    """Sessions per group to find a lift (share, not points) at 80% power and 5% significance."""
    p2 = base + lift
    return int(np.ceil((1.95996 + power_z) ** 2 * (base * (1 - base) + p2 * (1 - p2)) / lift ** 2))


def zero_fix(D: dict, period: str, share_fixed: float = 1.0, other="1-4") -> tuple[float, float]:
    """(clickthrough now, clickthrough if that share of empty first searches clicked like searches with 1-4 results)."""
    n = D["next_step"].query("period == @period").set_index("results")
    now = n.ever_clicked.sum() / n.sessions.sum()
    z, o = n.loc["None"], n.loc[other]
    return now, now + share_fixed * z.sessions * (o.ever_clicked / o.sessions - z.ever_clicked / z.sessions) / n.sessions.sum()


# ---------------------------------------------------------------- figures
def sub(text: str) -> str:
    return f"<br><span style='font-size:13px;color:{MUTED}'>{text}</span>"


def fig_kpis(D: dict) -> go.Figure:
    f = D["funnel"].set_index("period").loc["After the change, Mar 4-8"]
    n = D["next_step"].query("period == 'After the change, Mar 4-8'").set_index("results")
    tiles = [
        ("Group A, sessions with a click", 100 * rate(D, "all", "A")[0], ".1f", "%", AMBER),
        ("Group B, sessions with a click", 100 * rate(D, "all", "B")[0], ".1f", "%", CYAN),
        ("Second step is a click, A minus B", gap(D, "first")[0], "+.1f", " pts", CORAL),
        ("One-search sessions, in group A", rate(D, "single", "A")[0] * rate(D, "single", "A")[1], ",.0f", "", AMBER),
        ("One-search sessions, in group B", 100 * rate(D, "single", "B")[0], ".1f", "%", CYAN),
        ("Empty first searches<br>(group B, Mar 4-8)", 100 * n.sessions["None"] / f.searched, ".1f", "%", TEXT),
    ]
    fig = make_subplots(rows=2, cols=3, specs=[[{"type": "indicator"}] * 3] * 2, vertical_spacing=0.3)
    for i, (name, v, fmt, suf, col) in enumerate(tiles):
        fig.add_trace(go.Indicator(mode="number", value=v, number=dict(valueformat=fmt, suffix=suf, font=dict(size=32, color=col)),
                                   title=dict(text=name.replace(", ", "<br>", 1) if "<br>" not in name else name, font=dict(size=12, color=MUTED))),
                      row=i // 3 + 1, col=i % 3 + 1)
    fig.update_layout(height=290, margin=dict(l=10, r=10, t=46, b=10))
    return fig


LENGTH_TITLE = "The missing bar: group A has no one-search sessions"


def fig_lengths(D: dict) -> go.Figure:
    L = D["lengths"]
    fig = go.Figure()
    for g in "AB":
        d = L[L.grp == g].set_index("steps").reindex(range(1, 11)).fillna({"share": 0, "sessions": 0}).reset_index()
        fig.add_trace(go.Bar(x=[str(s) if s < 10 else "10+" for s in d.steps], y=100 * d.share, name=f"Group {g}", marker_color=COLOR[g],
                             customdata=d.sessions, hovertemplate=f"<b>Group {g}</b>, %{{x}} searches and clicks<br><b>%{{y:.1f}}%</b> of sessions (%{{customdata:,.0f}})<extra></extra>"))
    fig.add_annotation(x=0, y=1.5, xshift=-17, text="0", showarrow=False, font=dict(color=AMBER, size=15), yanchor="bottom")
    b = rate(D, "single", "B")[0]
    fig.update_layout(height=430, barmode="group", bargap=0.25, margin=dict(l=60, r=20, t=130, b=60),
                      title=LENGTH_TITLE + sub(f"So what: {100 * b:.0f}% of group B searches once and does nothing else that the log records.<br>"
                                               f"None of group A's {rate(D, 'single', 'A')[1]:,} sessions do, so A's clickthrough counts only people who kept going."),
                      legend=dict(orientation="h", x=1, xanchor="right", y=1.0, yanchor="bottom"),
                      xaxis=dict(title="Searches and clicks in the session", type="category"), yaxis=dict(title="Share of the group's sessions", ticksuffix="%"))
    return fig


YARDS = [("all", "Clickthrough as reported<br>(any click, every session)"), ("follow", "Clickthrough among sessions<br>with a second step"),
         ("first", "Second step is a click,<br>not another search"), ("stay", f"First page clicked is still<br>open after {STAY} seconds")]
YARD_TITLE = "Same log, fairer yardsticks: A's lead shrinks, then reverses"


def fig_yardsticks(D: dict) -> go.Figure:
    fig = go.Figure()
    names = [n for _, n in YARDS]
    for k, n in YARDS:
        fig.add_trace(go.Scatter(x=[100 * rate(D, k, g)[0] for g in "AB"], y=[n, n], mode="lines", line=dict(color="#334155", width=5), hoverinfo="skip", showlegend=False))
    for g in "AB":
        r = [rate(D, k, g) for k, _ in YARDS]
        gaps = [gap(D, k) for k, _ in YARDS]
        fig.add_trace(go.Scatter(x=[100 * p for p, _ in r], y=names, mode="markers", name=f"Group {g}", marker=dict(size=16, color=COLOR[g], line=dict(color=BG, width=1.5)),
                                 customdata=[(n, d, d - m, d + m) for (_, n), (d, m) in zip(r, gaps)],
                                 hovertemplate=f"<b>Group {g}</b>: <b>%{{x:.1f}}%</b> of %{{customdata[0]:,}} sessions<br>A minus B: %{{customdata[1]:+.1f}} points<br>95% interval %{{customdata[2]:+.1f}} to %{{customdata[3]:+.1f}}<extra></extra>"))
    for k, n in YARDS:
        d, _ = gap(D, k)
        fig.add_annotation(x=(50 * rate(D, k, "A")[0] + 50 * rate(D, k, "B")[0]), y=n, yshift=20, text=f"A {d:+.1f} points", showarrow=False, font=dict(color=AMBER if d > 0 else CYAN, size=13))
    fig.update_layout(height=450, margin=dict(l=10, r=30, t=130, b=60),
                      title=YARD_TITLE + sub(f"So what: counting only sessions both groups could record cuts the gap from {gap(D, 'all')[0]:.0f} points to {gap(D, 'follow')[0]:.0f}.<br>"
                                             f"On the last two measures B is ahead, so the winner depends on what you count."),
                      legend=dict(orientation="h", x=1, xanchor="right", y=1.0, yanchor="bottom"),
                      xaxis=dict(title="Share of sessions", ticksuffix="%", range=[0, 80]), yaxis=dict(categoryorder="array", categoryarray=names[::-1], automargin=True, range=[-0.5, 3.6]))
    return fig


DAILY = {
    "ctr": ("Sessions with a click", lambda D, d: f"So what: group B's clickthrough was {100 * tuesday(D, 0):.1f}% on the first Tuesday and {100 * tuesday(D, 1):.1f}% on the next one.<br>The step comes right after the log changed, so don't credit it to the product."),
    "blank_position": ("Clicks with no result position", lambda D, d: "So what: about a third of group A's clicks had no position until 20:23 UTC on March 3.<br>After that, almost none did. That looks like a tracking release, not a change in readers."),
    "after_click": ("Clickers with any later step", lambda D, d: f"So what: group B almost never records anything after the first click ({100 * rate(D, 'after', 'B')[0]:.0f}% of clickers, against {100 * rate(D, 'after', 'A')[0]:.0f}% in A).<br>A's share also drops after March 3."),
    "single_search": ("Sessions with one search and nothing else", lambda D, d: "So what: the most common session in group B never shows up in group A, on any day."),
    "zero_results": ("First searches with no results", lambda D, d: "So what: this one doesn't jump when the log changes. In group B it stays between "
                     f"{100 * d[d.grp == 'B'].zero_results.min():.0f}% and {100 * d[d.grp == 'B'].zero_results.max():.0f}%, so it's a safer number to track."),
}


def tuesday(D: dict, i: int) -> float:
    d = D["daily"]
    return d[(d.grp == "B") & (d.day == ["2016-03-01", "2016-03-08"][i])].ctr.iloc[0]


DAILY_TITLE = "The log itself changed on the evening of March 3"


def fig_daily(D: dict, metric="ctr", menus=True) -> go.Figure:
    d = D["daily"]
    fig = go.Figure()
    keys = list(DAILY) if menus else [metric]
    for k in keys:
        for g in "AB":
            e = d[d.grp == g]
            fig.add_trace(go.Scatter(x=e.day + pd.Timedelta(hours=12), y=100 * e[k], name=f"Group {g}", mode="lines+markers", visible=k == metric,
                                     line=dict(color=COLOR[g], width=3), marker=dict(size=9), customdata=np.column_stack([e.sessions, e.day.dt.strftime("%a, %b %-d")]),
                                     hovertemplate=f"<b>Group {g}</b>, %{{customdata[1]}}<br>{DAILY[k][0]}: <b>%{{y:.1f}}%</b><br>%{{customdata[0]:,}} sessions that day<extra></extra>"))

    def title(k):
        return DAILY_TITLE + sub(DAILY[k][1](D, d))

    if menus:
        fig.update_layout(updatemenus=[dict(type="dropdown", x=0, xanchor="left", y=1.05, yanchor="bottom", bgcolor="#111827", bordercolor="#334155", font=dict(color=TEXT), active=keys.index(metric),
                                            buttons=[dict(label=DAILY[k][0], method="update", args=[{"visible": [i // 2 == j for i in range(2 * len(keys))]},
                                                          {"title.text": title(k), "yaxis.title.text": DAILY[k][0]}]) for j, k in enumerate(keys)])])
    fig.add_vline(x=pd.Timestamp("2016-03-03 20:23").timestamp() * 1000, line=dict(color=CORAL, width=2, dash="dash"))
    fig.add_annotation(x=pd.Timestamp("2016-03-03 20:23"), y=0.5, yref="paper", xanchor="left", xshift=6, text="Blank positions stop<br>Mar 3, 20:23 UTC", align="left", showarrow=False, font=dict(color=CORAL, size=12))
    fig.update_layout(height=470, title=dict(text=title(metric), y=0.97, yanchor="top"), margin=dict(l=60, r=30, t=150, b=50),
                      legend=dict(orientation="h", x=1, xanchor="right", y=1.03, yanchor="bottom"), xaxis=dict(tickformat="%a<br>%b %-d", tickvals=[x + pd.Timedelta(hours=12) for x in sorted(d.day.unique())]),
                      yaxis=dict(title=DAILY[metric][0], ticksuffix="%", rangemode="tozero"))
    return fig


STAGES = ["Searched", "Saw at least one result", "Clicked a result", f"Still there after {STAY} s"]
FUNNEL_TITLE = "What group B can tell us: where searches stall"


def fig_funnel(D: dict, period="After the change, Mar 4-8", menus=True, fixed: float = 0.5) -> go.Figure:
    fig = make_subplots(rows=2, cols=1, row_heights=[0.5, 0.5], vertical_spacing=0.2)
    keys = list(PERIODS) if menus else [period]
    for p in keys:
        f = D["funnel"].set_index("period").loc[p]
        v = [f.searched, f.saw_results, f.clicked, f.stayed]
        fig.add_trace(go.Funnel(y=STAGES, x=v, visible=p == period, showlegend=False, marker=dict(color=[CYAN, CYAN, GREEN, GREEN]), connector=dict(fillcolor="#111827", line=dict(width=0)),
                                texttemplate="%{value:,} (%{percentInitial:.1%})", textposition="auto", insidetextfont=dict(size=13, color=BG), outsidetextfont=dict(size=13, color=TEXT), textangle=0, constraintext="none",
                                hovertemplate="<b>%{y}</b><br>%{x:,} sessions<br>%{percentInitial:.1%} of searchers, %{percentPrevious:.1%} of the step before<extra></extra>"), row=1, col=1)
        n = D["next_step"][D["next_step"].period == p]
        for col, name, c in [("click_next", "Clicks a result", GREEN), ("search_next", "Searches again", AMBER), ("nothing_next", "Nothing more logged", "#475569")]:
            s = 100 * n[col] / n.sessions
            fig.add_trace(go.Bar(y=n.results, x=s, name=name, orientation="h", marker_color=c, visible=p == period, text=[f"{x:.0f}%" if x > 4 else "" for x in s], textposition="inside", insidetextanchor="middle", textangle=0,
                                 textfont=dict(color=TEXT if c == "#475569" else BG), customdata=np.column_stack([n[col], n.sessions]),
                                 hovertemplate=f"First search returned %{{y}} results<br>{name}: <b>%{{x:.1f}}%</b><br>%{{customdata[0]:,}} of %{{customdata[1]:,}} sessions<extra></extra>"), row=2, col=1)

    def title(p):
        now, then = zero_fix(D, p, fixed)
        f = D["funnel"].set_index("period").loc[p]
        return FUNNEL_TITLE + sub(f"So what: {100 * (1 - f.clicked / f.saw_results):.0f}% of sessions that saw results never click. Fixing {fixed:.0%} of empty searches would lift<br>"
                                  f"clickthrough from {100 * now:.1f}% to about {100 * then:.1f}%, if they then clicked like searches with 1-4 results.")

    if menus:
        fig.update_layout(updatemenus=[dict(type="dropdown", x=0, xanchor="left", y=1.03, yanchor="bottom", bgcolor="#111827", bordercolor="#334155", font=dict(color=TEXT), active=keys.index(period),
                                            buttons=[dict(label=p, method="update", args=[{"visible": [i // 4 == j for i in range(4 * len(keys))]}, {"title.text": title(p)}]) for j, p in enumerate(keys)])])
    fig.update_layout(height=720, barmode="stack", title=dict(text=title(period), y=0.98, yanchor="top"), margin=dict(l=10, r=20, t=150, b=60),
                      legend=dict(orientation="h", x=0, y=0.415, yanchor="bottom", traceorder="normal"))
    fig.update_xaxes(visible=False, row=1, col=1)
    fig.update_xaxes(title="What happens right after the first search", ticksuffix="%", range=[0, 100], row=2, col=1)
    fig.update_yaxes(visible=True, showticklabels=True, type="category", autorange="reversed", automargin=True, row=1, col=1)
    fig.update_yaxes(title="Results on first search", categoryorder="array", categoryarray=["20 or more", "5-19", "1-4", "None"], automargin=True, type="category", row=2, col=1)
    return fig


def fig_whatif(D: dict, share=None) -> go.Figure:
    """Dash only: group A's clickthrough if the log left out this share of its sessions."""
    share = rate(D, "single", "B")[0] if share is None else share
    x, b, be = np.linspace(0, 0.95, 96), 100 * rate(D, "all", "B")[0], break_even(D)
    y = 100 * float(a_if_missing(D, share))
    fig = go.Figure(go.Scatter(x=100 * x, y=100 * a_if_missing(D, x), mode="lines", line=dict(color=AMBER, width=3), name="Group A, adjusted",
                               hovertemplate="If %{x:.0f}% of A's sessions are missing,<br>its clickthrough is <b>%{y:.1f}%</b><extra></extra>"))
    fig.add_hline(y=b, line=dict(color=CYAN, width=2), annotation_text=f"Group B {b:.1f}%", annotation_position="bottom left", annotation_font_color=CYAN)
    fig.add_trace(go.Scatter(x=[100 * share], y=[y], mode="markers+text", text=[f"{y:.1f}%"], textposition="top right", textfont=dict(color=TEXT, size=14), marker=dict(size=14, color=AMBER), showlegend=False, hoverinfo="skip"))
    fig.update_layout(height=420, margin=dict(l=60, r=30, t=110, b=60), showlegend=False,
                      title="How many missing sessions would erase A's lead?" + sub(f"A's lead is gone once {100 * be:.0f}% of its sessions are missing. In group B, {100 * rate(D, 'single', 'B')[0]:.0f}% are one-search sessions."),
                      xaxis=dict(title="Share of group A's sessions that the log left out", ticksuffix="%"), yaxis=dict(title="Clickthrough", ticksuffix="%", rangemode="tozero"))
    return fig


meta = {
    "day": 32,
    "date": "2027-01-01",
    "title": "One Search Group Clicks Almost Four Times as Often. Better Search, or a Broken Log?",
    "summary": "",
    "dataset": "Wikimedia search event log, March 1-8, 2016 (Wikimedia Foundation Discovery team): 400,165 anonymous search, click and check-in events from 68,028 desktop sessions",
    "chart_type": "Event-log audit: KPI tiles + session-length bars + yardstick dumbbell + daily trend with metric switch + search funnel with next-step breakdown (Plotly)",
    "tracks": ["sql", "stats"],
    "skills": ["Plotly", "KPI tiles (go.Indicator)", "funnel chart (go.Funnel)", "dumbbell chart", "updatemenus", "make_subplots", "Dash callbacks",
               "DuckDB SQL", "CTEs", "sessionization of event logs", "window functions (ROW_NUMBER, LEAD, QUALIFY)", "conditional aggregation (FILTER)", "arg_min",
               "string_agg session paths", "funnel analysis", "product metrics (clickthrough, zero-results rate)", "selection (survivorship) bias", "instrumentation-change detection",
               "two-proportion confidence intervals", "break-even sensitivity analysis", "sample size and power", "data-quality checks"],
}

SUBTITLE = ("Wikimedia logged searches on its sites for eight days in March 2016, with every session labeled group A or group B. In group A, far more sessions include a click. "
            "Before anyone calls A the winner, this page checks whether the two groups were <b>recorded the same way</b>. They weren't. <b>Use the first menu</b> to see what changed in the log mid-week, "
            "and <b>the second</b> to compare the search funnel before and after. Hover for counts and intervals.")
FOOTER = ('Data: real, anonymous events <a href="https://github.com/wikimedia-research/Discovery-Hiring-Analyst-2016">published by the Wikimedia Foundation\'s Discovery team</a> as an open analysis exercise; times are UTC. '
          'The publisher doesn\'t say what differs between the groups or how sessions were sampled, so the reasons for the recording gaps are my reading of the log. "Nothing more logged" doesn\'t always mean a failed search: some people get their answer from the results page. '
          'March 8 ends at 20:24. Day 032 of <a href="https://github.com/bruhclient123/100-days-of-data">100 Days of Data</a>.')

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
  const plans = { fig1: [180, 470, null], fig2: [180, 500, null], fig3: [235, 560, 1.15], fig4: [220, 800, 1.04] };
  Plotly.restyle("fig0", { "title.font.size": 10, "number.font.size": 22 });
  for (const [id, [t, h, menu]] of Object.entries(plans)) {
    const gd = document.getElementById(id);
    gd.style.height = h + "px"; gd.closest(".fig").style.height = h + "px";
    const up = { "title.text": title(gd), "title.font.size": 15, "title.xref": "container", "title.x": 0.02, "title.y": 0.98, "title.yanchor": "top", "title.pad.t": 12, "margin.t": t, height: h };
    for (const ax of ["xaxis", "yaxis", "xaxis2", "yaxis2"]) if (gd.layout[ax]) { up[ax + ".title.font.size"] = 10; up[ax + ".tickfont.size"] = 10; }
    if (menu) up["updatemenus[0].y"] = menu;
    if (id === "fig4") { up["yaxis2.title.text"] = "Results"; up["legend.font.size"] = 10; }
    Plotly.relayout(gd, up);
    if (id === "fig4") Plotly.restyle(gd, { "textfont.size": 10 });
    gd.on("plotly_buttonclicked", () => setTimeout(() => Plotly.relayout(gd, { "title.text": title(gd) }), 60));
  }
})();
</script>"""

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "events_log.csv.gz")
        urllib.request.urlretrieve(URL, path)
        save_data(build(path))
    D = load_saved()
    meta["summary"] = (
        f"In a Wikimedia search log, {100 * rate(D, 'all', 'A')[0]:.0f}% of group A sessions include a click against {100 * rate(D, 'all', 'B')[0]:.0f}% in group B, but A's log holds no session that stopped after one search, "
        f"the outcome of {100 * rate(D, 'single', 'B')[0]:.0f}% of B's. Counted the same way, the lead shrinks to {gap(D, 'follow')[0]:.0f} points or reverses, so there is no winner to call.")
    figs = [fig_kpis(D), fig_lengths(D), fig_yardsticks(D), fig_daily(D), fig_funnel(D)]
    save_plotly_day(figs, __file__, meta, subtitle=SUBTITLE, footer=FOOTER + PHONE, heights=[int(f.layout.height) for f in figs])

    # Every number quoted in the README.
    pd.set_option("display.width", 220, "display.max_columns", 40)
    print(meta["summary"])
    for t in TABLES:
        print(f"\n{t}\n", D[t])
    for k in D["yardsticks"].measure.unique():
        print(k, [round(100 * rate(D, k, g)[0], 2) for g in "AB"], "gap %.2f ± %.2f" % gap(D, k))
    b = D["daily"].query("grp == 'B'")
    print("ratio", rate(D, "all", "A")[0] / rate(D, "all", "B")[0], "break-even", break_even(D), "A at B's share", a_if_missing(D, rate(D, "single", "B")[0]),
          "at B's daily range", a_if_missing(D, b.single_search.max()), a_if_missing(D, b.single_search.min()))
    t0, t1 = b.iloc[0], b.iloc[-1]
    print("Tue to Tue", t0.ctr, t1.ctr, 100 * (t1.ctr - t0.ctr), "±", 196 * np.sqrt(t0.ctr * (1 - t0.ctr) / t0.sessions + t1.ctr * (1 - t1.ctr) / t1.sessions))
    for p in PERIODS:
        print(p, "zero fix 50/100%", zero_fix(D, p, 0.5), zero_fix(D, p, 1.0))
    base = zero_fix(D, "After the change, Mar 4-8")[0]
    print("needed for +1 point", sessions_needed(base, 0.01), "B sessions a day, Mar 4-7", b.sessions.iloc[3:7].mean())
