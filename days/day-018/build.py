"""Day 018 — Strikeouts outnumber hits: how MLB's game changed, 1901–2025.

JavaScript day (D3 + Observable Plot), built as a BI-style dashboard.
This script downloads the Lahman Baseball Database Teams table (one row per
team-season, 1871–2025), keeps the American and National League seasons from
1901 on, and does the main transformation in SQL with DuckDB: per-game rates
for every team-season, league totals for MLB / AL / NL (GROUPING SETS), a
10-season change with LAG() and each team's rank within its season with
RANK(). The result is written to data.json, injected into
chart.template.html → chart.html, screenshotted to chart.png, and meta.json
plus the project index are rebuilt.
"""
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import duckdb
import pandas as pd

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
CACHE = Path("/tmp/lahman-2025")
TEAMS_URL = "https://raw.githubusercontent.com/b-0303/lahman-2025-data/main/Teams.csv"

MEASURES = [
    {"key": "r", "label": "Runs per game", "short": "Runs / G", "fmt": ".2f"},
    {"key": "h", "label": "Hits per game", "short": "Hits / G", "fmt": ".2f"},
    {"key": "hr", "label": "Home runs per game", "short": "HR / G", "fmt": ".2f"},
    {"key": "so", "label": "Strikeouts per game (batters)", "short": "Strikeouts / G", "fmt": ".2f"},
    {"key": "bb", "label": "Walks per game", "short": "Walks / G", "fmt": ".2f"},
    {"key": "sb", "label": "Stolen bases per game", "short": "Steals / G", "fmt": ".2f"},
    {"key": "avg", "label": "Batting average", "short": "Batting avg", "fmt": ".3f"},
    {"key": "kh", "label": "Strikeouts per hit", "short": "K per hit", "fmt": ".2f"},
    {"key": "att", "label": "Attendance per home game", "short": "Fans / game", "fmt": ",.0f"},
]
KEYS = [m["key"] for m in MEASURES]

# Per-game rates are computed from totals, so a league rate = sum(stat) / sum(games),
# not an average of team rates. G counts each game once per team.
SQL = """
WITH base AS (
    SELECT yearID AS y, lgID AS lg, teamIDBR AS team, franchID AS fr, name,
           G, COALESCE(Ghome, G / 2.0) AS ghome, R, H, HR, SO, BB, SB, AB,
           CASE WHEN yearID = 2020 THEN NULL ELSE attendance END AS attendance  -- 2020: no fans
    FROM teams
    WHERE yearID >= 1901 AND lgID IN ('AL', 'NL')
),
team_rates AS (
    SELECT y, lg, team, fr, name, G,
           R / G AS r, H / G AS h, HR / G AS hr, SO / G AS so, BB / G AS bb, SB / G AS sb,
           H / AB AS avg, SO / H AS kh, attendance / ghome AS att
    FROM base
),
league AS (
    SELECT y, COALESCE(lg, 'MLB') AS lg, COUNT(*) AS teams,
           SUM(R) / SUM(G) AS r, SUM(H) / SUM(G) AS h, SUM(HR) / SUM(G) AS hr,
           SUM(SO) / SUM(G) AS so, SUM(BB) / SUM(G) AS bb, SUM(SB) / SUM(G) AS sb,
           SUM(H) / SUM(AB) AS avg, SUM(SO) / SUM(H) AS kh,
           SUM(attendance) / SUM(ghome) AS att
    FROM base
    GROUP BY GROUPING SETS ((y), (y, lg))
)
SELECT 'league' AS kind, y, lg, NULL AS team, NULL AS fr, NULL AS name, teams AS n,
       r, h, hr, so, bb, sb, avg, kh, att,
       -- change versus 10 seasons earlier, for the KPI tiles
       so - LAG(so, 10) OVER (PARTITION BY lg ORDER BY y) AS so_d10,
       NULL::BIGINT AS so_rank
FROM league
UNION ALL
SELECT 'team', y, lg, team, fr, name, G,
       r, h, hr, so, bb, sb, avg, kh, att,
       NULL,
       RANK() OVER (PARTITION BY y ORDER BY so DESC) AS so_rank   -- 1 = struck out most that season
FROM team_rates
ORDER BY kind, lg, y, team
"""


def fetch() -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    local = CACHE / "Teams.csv"
    if not local.exists():
        urllib.request.urlretrieve(TEAMS_URL, local)
    return local


def query() -> pd.DataFrame:
    con = duckdb.connect()
    con.sql(f"CREATE TABLE teams AS SELECT * FROM read_csv_auto('{fetch()}')")
    return con.sql(SQL).df()


def rnd(v, k):
    if v is None or pd.isna(v):
        return None
    return round(float(v), 0 if k == "att" else 4)


def build(df: pd.DataFrame) -> dict:
    lg = df[df.kind == "league"]
    league = {}
    for code, g in lg.groupby("lg"):
        league[code] = [{"y": int(r.y), "n": int(r.n), **{k: rnd(getattr(r, k), k) for k in KEYS}}
                        for r in g.sort_values("y").itertuples()]
    tm = df[df.kind == "team"].sort_values(["y", "team"])
    teams = [[int(r.y), r.lg, r.team, r.fr, r.name] + [rnd(getattr(r, k), k) for k in KEYS]
             for r in tm.itertuples()]
    # each franchise's most recent name, for the drill-down title
    last = tm.sort_values("y").groupby("fr").tail(1)
    franchises = {r.fr: {"name": r.name, "team": r.team, "last": int(r.y), "first": int(tm[tm.fr == r.fr].y.min())}
                  for r in last.itertuples()}
    return {"measures": MEASURES, "league": league, "teams": teams,
            "teamCols": ["y", "lg", "team", "fr", "name"] + KEYS, "franchises": franchises,
            "years": [int(tm.y.min()), int(tm.y.max())]}


def stats(df: pd.DataFrame) -> dict:
    lg = df[(df.kind == "league") & (df.lg == "MLB")].set_index("y")
    tm = df[df.kind == "team"]
    out = {}
    over = lg[lg.so > lg.h].index.tolist()
    out["k_over_h_seasons"] = over
    first = over[0]
    out["first_cross"] = first
    out["stayed_since"] = over == list(range(first, int(lg.index.max()) + 1))
    for y in [1901, 1968, 2000, 2008, 2015, 2017, 2018, 2019, 2023, 2024, 2025]:
        out[f"mlb_{y}"] = {k: round(float(lg.loc[y, k]), 4) for k in ["r", "h", "hr", "so", "bb", "sb", "avg", "kh", "att"]
                           if pd.notna(lg.loc[y, k])}
    out["peak_so"] = (int(lg.so.idxmax()), round(float(lg.so.max()), 2))
    out["peak_hr"] = (int(lg.hr.idxmax()), round(float(lg.hr.max()), 2))
    out["peak_kh"] = (int(lg.kh.idxmax()), round(float(lg.kh.max()), 3))
    out["low_h"] = (int(lg.h.idxmin()), round(float(lg.h.min()), 2))
    out["low_avg"] = (int(lg.avg.idxmin()), round(float(lg.avg.min()), 3))
    out["peak_att"] = (int(lg.att.idxmax()), round(float(lg.att.max())))
    # consecutive seasons with a new strikeout record
    rec = lg.so.cummax()
    out["so_records_since_1990"] = [int(y) for y in lg.index if y >= 1990 and lg.loc[y, "so"] == rec.loc[y]
                                    and (y == lg.index.min() or lg.loc[y, "so"] > rec.shift(1).loc[y])]
    # SB jump
    out["sb_2022_2023"] = (round(float(lg.loc[2022, "sb"]), 2), round(float(lg.loc[2023, "sb"]), 2))
    out["sb_best_since"] = int(max(y for y in lg.index if y < 2023 and lg.loc[y, "sb"] >= lg.loc[2023, "sb"]))
    # team-level: how many teams struck out more than they hit
    tm = tm.assign(over=tm.so > tm.h)
    by = tm.groupby("y").over.sum()
    out["teams_over_by_year"] = {int(y): int(v) for y, v in by.items() if y >= 2005}
    out["first_team_over"] = tm[tm.over].sort_values("y").head(5)[["y", "name", "so", "h"]].round(2).values.tolist()
    t25 = tm[tm.y == 2025].sort_values("so", ascending=False)
    out["2025_most_k"] = t25.head(3)[["name", "so", "h", "kh"]].round(2).values.tolist()
    out["2025_least_k"] = t25.tail(3)[["name", "so", "h", "kh"]].round(2).values.tolist()
    out["teams_over_2025"] = int(t25.over.sum())
    out["n_team_seasons"] = len(tm)
    out["n_teams_2025"] = len(t25)
    return out


def inject(data: dict) -> None:
    html = (HERE / "chart.template.html").read_text()
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    (HERE / "chart.html").write_text(html.replace("/*__DATA__*/", blob))
    (HERE / "data.json").write_text(blob)


def screenshot() -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1100, "height": 900}, device_scale_factor=2)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errors.append(m.text))
        page.goto((HERE / "chart.html").as_uri())
        page.wait_for_function("window.__ready === true")
        page.evaluate("window.__finalFrame()")
        page.wait_for_timeout(1800)
        page.locator("#wrap").screenshot(path=str(HERE / "chart.png"))
        browser.close()
        if errors:
            raise RuntimeError(f"console errors: {errors}")


META = {
    "day": 18,
    "date": "2026-12-19",
    "title": "Strikeouts Outnumber Hits: How MLB's Game Changed, 1901–2025",
    "summary": "",
    "dataset": "Lahman Baseball Database (SABR, 1871–2025), Teams table: every American and National League team-season from 1901 to 2025 (via b-0303/lahman-2025-data on GitHub)",
    "chart_type": "BI dashboard: KPI tiles with sparklines + league trend + animated team-ranking bars + franchise drill-down (D3 + Plot)",
    "tracks": ["bi", "sql", "sports", "js"],
    "skills": ["JavaScript", "D3", "Observable Plot", "DuckDB SQL", "GROUPING SETS", "window functions (RANK, LAG)",
               "KPI tiles", "sparklines", "drill-down", "global filters", "keyed bar transitions",
               "play/scrub controls", "linked views", "Plot.areaY", "Plot.line", "Plot.pointerX"],
}


def main():
    df = query()
    st = stats(df)
    if "--stats" in sys.argv:
        for k, v in st.items():
            print(f"{k}:", v)
        return
    m = st
    a, b = m["mlb_2018"], m["mlb_2025"]
    META["summary"] = (
        f"A Tableau-style dashboard of {m['n_team_seasons']:,} MLB team-seasons, built with DuckDB SQL and D3. "
        f"In {m['first_cross']}, batters struck out more often than they got a hit for the first time "
        f"({a['so']:.2f} strikeouts vs {a['h']:.2f} hits per team per game), and it has stayed that way every season through 2025."
    )
    data = build(df)
    inject(data)
    if "--no-shot" not in sys.argv:
        screenshot()
    (HERE / "meta.json").write_text(json.dumps(META, indent=2, ensure_ascii=False) + "\n")
    rebuild_index()
    for k, v in st.items():
        print(f"{k}:", v)
    print("summary:", META["summary"])
    print("data.json KB:", round((HERE / "data.json").stat().st_size / 1024))


if __name__ == "__main__":
    main()
