"""Day 005 — NBA dynasties: who was the best team in basketball, week by week?

JavaScript day (D3 + Observable Plot). This script downloads FiveThirtyEight's
NBA Elo file (every game since 1946–47), keeps NBA games only, and takes a
weekly in-season snapshot of every franchise's Elo rating. It writes data.json,
injects it into chart.template.html → chart.html, screenshots the final frame to
chart.png, writes meta.json and rebuilds the project index.
"""
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
URL = "https://raw.githubusercontent.com/fivethirtyeight/data/master/nba-elo/nbaallelo.csv"
STEP_DAYS = 7

# Natural-ish colors for the franchises that spend real time at No. 1 (theme.PALETTE).
COLORS = {
    "Celtics": "#34d399", "Lakers": "#8b7cff", "Bulls": "#fb7185", "Warriors": "#60a5fa",
    "Spurs": "#22d3ee", "Sixers": "#f472b6", "Pistons": "#fbbf24", "Heat": "#a3e635",
}
OTHER = "#475569"


def load() -> pd.DataFrame:
    raw = Path("/tmp/nbaallelo.csv")  # download cache, kept out of the repo
    if not raw.exists():
        urllib.request.urlretrieve(URL, raw)
    df = pd.read_csv(raw, parse_dates=["date_game"])
    df = df[df.lg_id == "NBA"].sort_values(["gameorder", "_iscopy"])
    return df


def champions(df: pd.DataFrame) -> dict:
    po = df[df.is_playoffs == 1].sort_values("gameorder")
    last = po.groupby("year_id").tail(2)
    return last[last.game_result == "W"].set_index("year_id")["fran_id"].to_dict()


def snapshots(df: pd.DataFrame) -> list[dict]:
    frames = []
    for season, s in df.groupby("year_id"):
        start, end = s.date_game.min(), s.date_game.max()
        dates = list(pd.date_range(start, end, freq=f"{STEP_DAYS}D"))
        if dates[-1] < end:
            dates.append(end)
        # each team's rating history this season: preseason elo_i, then elo_n after every game
        hist = {}
        for fran, t in s.groupby("fran_id"):
            t = t.sort_values("gameorder")
            first = t.iloc[0]
            pts = [(first.date_game - pd.Timedelta(days=1), first.elo_i)]
            pts += list(zip(t.date_game, t.elo_n))
            hist[fran] = pd.Series([p[1] for p in pts], index=[p[0] for p in pts])
            hist[fran] = hist[fran][~hist[fran].index.duplicated(keep="last")]
        for d in dates:
            vals = {}
            for fran, h in hist.items():
                past = h[h.index <= d]
                vals[fran] = float(past.iloc[-1]) if len(past) else float(h.iloc[0])
            frames.append({"date": d, "season": int(season), "vals": vals})
    return frames


def build():
    df = load()
    champ = champions(df)
    frames = snapshots(df)
    teams = sorted({f for fr in frames for f in fr["vals"]})
    tix = {t: i for i, t in enumerate(teams)}

    rows = []
    for i, fr in enumerate(frames):
        top = max(fr["vals"], key=fr["vals"].get)
        rows.append({"i": i, "date": fr["date"], "season": fr["season"], "top": top,
                     "top_elo": fr["vals"][top]})
    tops = pd.DataFrame(rows)

    # longest unbroken run at No. 1
    tops["run"] = (tops.top != tops.top.shift()).cumsum()
    runs = tops.groupby("run").agg(team=("top", "first"), weeks=("i", "size"),
                                   start=("date", "min"), end=("date", "max"))
    peak = df.loc[df.elo_n.idxmax()]

    data = {
        "step": STEP_DAYS,
        "teams": [{"name": t, "color": COLORS.get(t, OTHER)} for t in teams],
        "champs": {str(k): tix[v] for k, v in champ.items()},
        "frames": [{"d": fr["date"].strftime("%Y-%m-%d"), "s": fr["season"],
                    "v": [[tix[t], round(e, 1)] for t, e in sorted(fr["vals"].items(), key=lambda kv: -kv[1])]}
                   for fr in frames],
    }
    stats = {
        "frames": len(frames),
        "weeks_at_1": tops.top.value_counts(),
        "champs": pd.Series(champ).value_counts(),
        "top_was_champ": None,
        "runs": runs.sort_values("weeks", ascending=False).head(8),
        "peak": (peak.fran_id, peak.elo_n, peak.date_game.date(), peak.year_id),
        "final_top": tops.iloc[-1].to_dict(),
    }
    # how often did the team that ended the regular season at No. 1 win the title?
    reg = df[df.is_playoffs == 0]
    end_reg = reg.sort_values("gameorder").groupby(["year_id", "fran_id"]).tail(1)
    best_reg = end_reg.loc[end_reg.groupby("year_id").elo_n.idxmax()].set_index("year_id").fran_id
    hit = sum(best_reg.get(y) == c for y, c in champ.items())
    stats["top_was_champ"] = (hit, len(champ))
    return data, stats


def inject(data: dict) -> None:
    html = (HERE / "chart.template.html").read_text()
    blob = json.dumps(data, separators=(",", ":"))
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
        page.wait_for_timeout(900)
        page.locator("#wrap").screenshot(path=str(HERE / "chart.png"))
        browser.close()
        if errors:
            raise RuntimeError(f"console errors: {errors}")


META = {
    "day": 5,
    "date": "2026-12-07",
    "title": "NBA Dynasties: Who Was the Best Team, Week by Week?",
    "summary": "",
    "dataset": "FiveThirtyEight NBA Elo ratings, every game 1946–47 to 2014–15 (fivethirtyeight/data)",
    "chart_type": "Animated Elo bar chart race + No. 1 timeline + linked history (D3 + Plot)",
    "tracks": ["js", "sports", "forecast"],
    "skills": ["JavaScript", "D3", "Observable Plot", "bar chart race", "requestAnimationFrame",
               "keyed joins", "play/scrub controls", "linked views", "Plot.cell timeline"],
}


def main():
    data, st = build()
    w = st["weeks_at_1"]
    hit, n = st["top_was_champ"]
    META["summary"] = (
        f"Weekly Elo snapshots for every NBA franchise, 1947–2015, as a bar chart race. "
        f"The Celtics were the league's top-rated team for {w['Celtics']} of {st['frames']} in-season weeks, "
        f"more than any other club, and the No. 1 team at the end of the regular season won the title {hit} times in {n} seasons."
    )
    inject(data)
    if "--no-shot" not in sys.argv:
        screenshot()
    (HERE / "meta.json").write_text(json.dumps(META, indent=2, ensure_ascii=False) + "\n")
    rebuild_index()
    print("weeks at #1:\n", w.head(12))
    print("titles:\n", st["champs"].head(10))
    print("longest runs:\n", st["runs"])
    print("peak:", st["peak"], "final top:", st["final_top"])
    print("summary:", META["summary"])


if __name__ == "__main__":
    main()
