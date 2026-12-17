"""Day 013 — NFL Scorigami: are brand-new final scores running out?

JavaScript day (D3 + Observable Plot). This script downloads every NFL game's
final score — FiveThirtyEight's NFL Elo file for 1920–1998 (it includes the
AFL's 1960–69 games) and nflverse's games file for 1999 to the latest week —
groups the games by final score (winner's points × loser's points), writes
data.json, injects it into chart.template.html → chart.html, screenshots the
final frame to chart.png, writes meta.json and rebuilds the project index.
"""
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
CACHE = Path("/tmp/nfl-scorigami")
ELO_URL = "https://raw.githubusercontent.com/fivethirtyeight/nfl-elo-game/master/data/nfl_games.csv"
NFLVERSE_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
SPLIT = 1999  # FiveThirtyEight before this season, nflverse from it on (the two agree on every 1999–2020 score)


def fetch(url: str, name: str) -> pd.DataFrame:
    CACHE.mkdir(parents=True, exist_ok=True)
    local = CACHE / name
    if not local.exists():
        urllib.request.urlretrieve(url, local)
    return pd.read_csv(local)


def load() -> pd.DataFrame:
    e = fetch(ELO_URL, "nfl_games.csv")
    e = e[e.season < SPLIT]
    old = pd.DataFrame({
        "season": e.season, "date": e.date, "playoff": e.playoff.astype(bool),
        "a": e.team1, "b": e.team2, "sa": e.score1.astype(int), "sb": e.score2.astype(int),
        "home": e.neutral == 0,
    })
    g = fetch(NFLVERSE_URL, "games.csv")
    g = g[(g.season >= SPLIT) & g.home_score.notna() & g.away_score.notna()]
    new = pd.DataFrame({
        "season": g.season, "date": g.gameday, "playoff": g.game_type != "REG",
        "a": g.home_team, "b": g.away_team, "sa": g.home_score.astype(int), "sb": g.away_score.astype(int),
        "home": g.location == "Home",
    })
    G = pd.concat([old, new], ignore_index=True).sort_values(["date"], kind="stable").reset_index(drop=True)
    G["w"] = G[["sa", "sb"]].max(axis=1)
    G["l"] = G[["sa", "sb"]].min(axis=1)
    G["key"] = G.w.astype(str) + "-" + G.l.astype(str)
    G["first"] = ~G.duplicated("key")
    return G


def label(r) -> str:
    """'1920-09-26 · DAY 48–0 MUN' with the winner first (ties: listed home side first)."""
    if r.sa >= r.sb:
        win, lose, ws, ls = r.a, r.b, r.sa, r.sb
    else:
        win, lose, ws, ls = r.b, r.a, r.sb, r.sa
    tag = " (playoffs)" if r.playoff else ""
    return f"{r.date} · {win} {ws}–{ls} {lose}{tag}"


def build(G: pd.DataFrame) -> dict:
    cells = []
    for key, grp in G.groupby("key", sort=False):
        w, l = map(int, key.split("-"))
        cells.append({"w": w, "l": l, "s": grp.season.tolist(),
                      "first": label(grp.iloc[0]), "last": label(grp.iloc[-1])})
    seasons = sorted(G.season.unique().tolist())
    per = G.groupby("season").agg(games=("key", "size"), new=("first", "sum")).reindex(seasons)
    per_season = [{"season": int(s), "games": int(r.games), "new": int(r.new)} for s, r in per.iterrows()]
    latest = G.iloc[-1]
    return {"seasons": seasons, "cells": cells, "perSeason": per_season,
            "latestDate": latest.date, "nGames": len(G)}


def stats(G: pd.DataFrame, data: dict) -> dict:
    vc = G.key.value_counts()
    out = {
        "games": len(G), "distinct": int(G.key.nunique()), "once": int((vc == 1).sum()),
        "top5": vc.head(5).to_dict(), "top_share": round(vc.iloc[0] / len(G), 4),
        "max_w": int(G.w.max()), "max_l": int(G.l.max()), "latest_date": data["latestDate"],
    }
    G = G.assign(decade=(G.season // 10) * 10)
    dec = G.groupby("decade").agg(games=("key", "size"), new=("first", "sum"))
    dec["pct"] = (dec.new / dec.games * 100).round(1)
    out["decades"] = dec.to_dict("index")
    F = G[G["first"]]
    out["last5_scorigami"] = [label(r) for r in F.tail(5).itertuples()]
    cur = G.season.max()
    out["current_season"] = int(cur)
    out["current_new"] = [label(r) for r in F[F.season == cur].itertuples()]
    out["current_games"] = int((G.season == cur).sum())
    since = G[G.season >= 2000]
    out["since2000"] = {"games": len(since), "new": int(since["first"].sum())}
    out["by_season_top"] = (G.groupby("season")["first"].sum().sort_values(ascending=False).head(5).to_dict())
    out["ties"] = int((G.w == G.l).sum())
    out["ties_since_1974"] = int(((G.w == G.l) & (G.season >= 1974)).sum())
    # how many cells reached for the first time in the last 10 seasons
    out["last10"] = int(F[F.season > cur - 10].shape[0])
    out["last10_games"] = int((G.season > cur - 10).sum())
    # 20-17 history
    for k in vc.head(3).index:
        out[f"first_{k}"] = label(G[G.key == k].iloc[0])
    # scores with points 0..max and l<=w that are still empty, within the max scorigami frame up to 40
    seen = set(G.key)
    empty_low = [f"{w}-{l}" for w in range(0, 41) for l in range(0, w + 1)
                 if f"{w}-{l}" not in seen and w != 1 and l != 1]
    out["empty_under_41"] = len(empty_low)
    out["lowest_empty"] = sorted(empty_low, key=lambda k: (int(k.split("-")[0]), int(k.split("-")[1])))[:8]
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
        page.wait_for_timeout(1500)
        page.locator("#wrap").screenshot(path=str(HERE / "chart.png"))
        browser.close()
        if errors:
            raise RuntimeError(f"console errors: {errors}")


META = {
    "day": 13,
    "date": "2026-12-15",
    "title": "NFL Scorigami: Are Brand-New Final Scores Running Out?",
    "summary": "",
    "dataset": "Every NFL game's final score, 1920 to December 2026: FiveThirtyEight NFL Elo games (fivethirtyeight/nfl-elo-game) for 1920–1998, incl. the 1960–69 AFL, and nflverse games (nflverse/nfldata) from 1999",
    "chart_type": "Animated score grid (Scorigami) + linked new-scores-per-season bars + score history strip (D3 + Plot)",
    "tracks": ["js", "sports", "sql"],
    "skills": ["JavaScript", "D3", "Observable Plot", "Scorigami grid", "heatmap", "log color scale",
               "color transitions", "play/scrub controls", "d3.zoom fly-to", "linked views",
               "Plot.barY", "Plot.pointerX", "Plot.tickX"],
}


def main():
    G = load()
    data = build(G)
    st = stats(G, data)
    if "--stats" in sys.argv:
        for k, v in st.items():
            print(f"{k}:", v)
        return
    d = st["decades"]
    META["summary"] = (
        f"All {st['games']:,} NFL final scores from 1920 to {st['latest_date']} on one animated Scorigami board. "
        f"In the 1920s, {d[1920]['pct']}% of games ended in a never-before-seen score; in every decade since the "
        f"1980s it has stayed between {min(d[k]['pct'] for k in d if k >= 1980)}% and {max(d[k]['pct'] for k in d if k >= 1980)}%, "
        f"so new scores keep coming, and the {st['current_season']} season has already added {len(st['current_new'])} "
        f"in {st['current_games']} games."
    )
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
