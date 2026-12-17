"""Day 003 — Arsenal's title races: where did each one slip away?

JavaScript day (D3 + Observable Plot). This script downloads seven Premier
League seasons from openfootball, turns every match into one row per team
per game, writes data.json, injects it into chart.template.html → chart.html,
screenshots the final frame to chart.png, writes meta.json and rebuilds the
project index.
"""
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
SEASONS = ["2019-20", "2020-21", "2021-22", "2022-23", "2023-24", "2024-25", "2025-26"]
URL = "https://raw.githubusercontent.com/openfootball/football.json/master/{}/en.1.json"

SHORT = {
    "Arsenal FC": "Arsenal", "Manchester City FC": "Man City", "Liverpool FC": "Liverpool",
    "Manchester United FC": "Man United", "Chelsea FC": "Chelsea", "Tottenham Hotspur FC": "Tottenham",
    "Newcastle United FC": "Newcastle", "Aston Villa FC": "Aston Villa", "Leicester City FC": "Leicester",
    "West Ham United FC": "West Ham", "Brighton & Hove Albion FC": "Brighton",
    "Wolverhampton Wanderers FC": "Wolves", "Nottingham Forest FC": "Nott'm Forest",
    "Crystal Palace FC": "Crystal Palace", "AFC Bournemouth": "Bournemouth", "Brentford FC": "Brentford",
    "Everton FC": "Everton", "Fulham FC": "Fulham", "Leeds United FC": "Leeds", "Burnley FC": "Burnley",
    "Southampton FC": "Southampton", "Watford FC": "Watford", "Norwich City FC": "Norwich",
    "Sheffield United FC": "Sheffield Utd", "West Bromwich Albion FC": "West Brom",
    "Luton Town FC": "Luton", "Ipswich Town FC": "Ipswich", "Sunderland AFC": "Sunderland",
}


def short(name: str) -> str:
    # Some seasons drop the " FC" suffix ("Manchester City"), so normalise first.
    base = name.strip()
    for key, val in SHORT.items():
        if base in (key, key.replace(" FC", "").replace(" AFC", ""), key.replace("AFC ", "")):
            return val
    return base.replace(" FC", "").replace("AFC ", "")


def ft(score):
    """openfootball stores the score either as {"ft": [a, b]} or as a bare [a, b]."""
    if isinstance(score, dict):
        return score.get("ft")
    if isinstance(score, list) and len(score) == 2:
        return score
    return None


def load_season(season: str) -> pd.DataFrame:
    raw = json.load(urllib.request.urlopen(URL.format(season)))
    rows = []
    for m in raw["matches"]:
        s = ft(m.get("score"))
        if not s:
            continue
        a, b = s
        for team, opp, gf, ga, venue in [
            (m["team1"], m["team2"], a, b, "H"),
            (m["team2"], m["team1"], b, a, "A"),
        ]:
            res = "W" if gf > ga else ("D" if gf == ga else "L")
            rows.append({
                "season": season, "date": m["date"], "team": short(team), "opp": short(opp),
                "venue": venue, "gf": gf, "ga": ga, "res": res,
                "pts": {"W": 3, "D": 1, "L": 0}[res],
            })
    df = pd.DataFrame(rows).sort_values(["team", "date"]).reset_index(drop=True)
    df["g"] = df.groupby("team").cumcount() + 1
    df["cum"] = df.groupby("team")["pts"].cumsum()
    df["gd"] = (df["gf"] - df["ga"]).groupby(df["team"]).cumsum()
    df["cgf"] = df.groupby("team")["gf"].cumsum()
    # League position after each team has played g games (points, then GD, then goals scored).
    df = df.sort_values(["g", "cum", "gd", "cgf"], ascending=[True, False, False, False])
    df["rank"] = df.groupby("g").cumcount() + 1
    return df.sort_values(["team", "g"])


def build_data() -> tuple[pd.DataFrame, dict]:
    df = pd.concat([load_season(s) for s in SEASONS], ignore_index=True)
    assert (df.groupby("season").size() == 760).all(), "every season should have 380 matches"
    out = {}
    for season, sdf in df.groupby("season"):
        final = sdf[sdf.g == 38].sort_values("rank")
        teams = []
        for team in final.team:
            t = sdf[sdf.team == team].sort_values("g")
            teams.append({
                "team": team,
                "final_rank": int(final.loc[final.team == team, "rank"].iloc[0]),
                # compact per-game arrays: [date, opp, venue, gf, ga, cum, rank]
                "games": [[r.date, r.opp, r.venue, int(r.gf), int(r.ga), int(r.cum), int(r["rank"])]
                          for _, r in t.iterrows()],
            })
        out[season] = teams
    return df, out


def inject(data: dict) -> None:
    html = (HERE / "chart.template.html").read_text()
    blob = json.dumps(data, separators=(",", ":"))
    html = html.replace("/*__DATA__*/", blob)
    (HERE / "chart.html").write_text(html)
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
        page.wait_for_timeout(400)
        page.locator("#wrap").screenshot(path=str(HERE / "chart.png"))
        browser.close()
        if errors:
            raise RuntimeError(f"console errors: {errors}")


META = {
    "day": 3,
    "date": "2026-12-05",
    "title": "Arsenal's Title Races: Where Did Each One Slip Away?",
    "summary": "",  # filled in main() from the data
    "dataset": "Premier League results 2019–20 to 2025–26 (openfootball/football.json)",
    "chart_type": "Animated points race + linked gap chart (D3 + Plot)",
    "tracks": ["js", "sports", "forecast"],
    "skills": ["JavaScript", "D3", "Observable Plot", "transitions", "requestAnimationFrame",
               "play/scrub controls", "linked views", "line race"],
}


def main():
    df, data = build_data()
    ars = df[df.team == "Arsenal"]
    fin = ars[ars.g == 38].set_index("season")
    leader = df[(df.g == 38) & (df["rank"] == 1)].set_index("season")
    best = fin["cum"].idxmax()
    champs = fin[fin["rank"] == 1].index.tolist()
    if champs:
        c = champs[-1]
        summary = (f"Seven Premier League seasons as an animated points race. Arsenal climbed from "
                   f"{int(fin.loc['2019-20','rank'])}th in 2019–20 to champions in {c.replace('-', '–')} "
                   f"with {int(fin.loc[c,'cum'])} points; a linked chart tracks Arsenal's margin over the best rival after every game.")
    else:
        summary = (f"Seven Premier League seasons as an animated points race. Arsenal's best was "
                   f"{int(fin.loc[best,'cum'])} points in {best.replace('-', '–')}, "
                   f"{int(leader.loc[best,'cum'] - fin.loc[best,'cum'])} behind the champions.")
    META["summary"] = summary
    inject(data)
    screenshot()
    (HERE / "meta.json").write_text(json.dumps(META, indent=2) + "\n")
    rebuild_index()
    print("Saved day 003:", summary)


if __name__ == "__main__":
    main()
