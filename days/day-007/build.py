"""Day 007 — The Invincibles' shot map: where did Arsenal's 2003–04 goals come from?

JavaScript day (D3 + Observable Plot). This script downloads StatsBomb's open
event data for all 38 of Arsenal's 2003–04 Premier League matches (the
unbeaten "Invincibles" season), keeps every shot by both sides with its
location, end location, xG and outcome, writes data.json, injects it into
chart.template.html → chart.html, screenshots the final frame to chart.png,
writes meta.json and rebuilds the project index.
"""
import concurrent.futures as cf
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
BASE = "https://raw.githubusercontent.com/statsbomb/open-data/master/data"
CACHE = Path("/tmp/statsbomb-invincibles")  # download cache, kept out of the repo
OUTCOMES = ["Goal", "Saved", "Saved to Post", "Saved Off Target", "Post", "Off T", "Wayward", "Blocked"]
ON_TARGET = {"Goal", "Saved", "Saved to Post"}
SHORT_TEAMS = {
    "Manchester United": "Man United", "Manchester City": "Man City", "Newcastle United": "Newcastle",
    "Tottenham Hotspur": "Tottenham", "Wolverhampton Wanderers": "Wolves", "Blackburn Rovers": "Blackburn",
    "Bolton Wanderers": "Bolton", "Charlton Athletic": "Charlton", "Leeds United": "Leeds",
    "Leicester City": "Leicester", "Birmingham City": "Birmingham",
}


def fetch(path: str):
    local = CACHE / path
    if not local.exists():
        local.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(f"{BASE}/{path}", local)
    return json.loads(local.read_text())


def load():
    matches = sorted(fetch("matches/2/44.json"), key=lambda m: (m["match_date"], m["kick_off"] or ""))
    ids = [m["match_id"] for m in matches]
    with cf.ThreadPoolExecutor(8) as ex:
        events = dict(zip(ids, ex.map(lambda i: fetch(f"events/{i}.json"), ids)))
        lineups = dict(zip(ids, ex.map(lambda i: fetch(f"lineups/{i}.json"), ids)))

    nick = {}
    for lu in lineups.values():
        for team in lu:
            for p in team["lineup"]:
                nick[p["player_name"]] = p["player_nickname"] or p["player_name"]

    mrows, shots, own = [], [], []
    for mi, m in enumerate(matches):
        home = m["home_team"]["home_team_name"] == "Arsenal"
        opp = m["away_team"]["away_team_name"] if home else m["home_team"]["home_team_name"]
        gf, ga = (m["home_score"], m["away_score"]) if home else (m["away_score"], m["home_score"])
        mrows.append({"i": mi, "date": m["match_date"], "opp": SHORT_TEAMS.get(opp, opp), "home": home,
                      "gf": gf, "ga": ga})
        for e in events[m["match_id"]]:
            t = e["type"]["name"]
            if t == "Own Goal For":
                own.append({"m": mi, "side": 0 if e["team"]["name"] == "Arsenal" else 1})
            if t != "Shot":
                continue
            s = e["shot"]
            end = s.get("end_location", e["location"])
            shots.append({
                "m": mi, "side": 0 if e["team"]["name"] == "Arsenal" else 1,
                "player": nick.get(e["player"]["name"], e["player"]["name"]),
                "team": SHORT_TEAMS.get(e["team"]["name"], e["team"]["name"]),
                "min": e["minute"], "x": e["location"][0], "y": e["location"][1],
                "ex": end[0], "ey": end[1], "xg": s["statsbomb_xg"],
                "outcome": s["outcome"]["name"], "body": s["body_part"]["name"], "type": s["type"]["name"],
            })
    return pd.DataFrame(mrows), pd.DataFrame(shots), pd.DataFrame(own)


def stats(M, S, O):
    a, o = S[S.side == 0], S[S.side == 1]
    goals = a[a.outcome == "Goal"]
    inbox = lambda d: (d.x >= 102) & (d.y >= 18) & (d.y <= 62)
    six = lambda d: (d.x >= 114) & (d.y >= 30) & (d.y <= 50)
    per = a.groupby("player").agg(shots=("xg", "size"), goals=("outcome", lambda s: (s == "Goal").sum()),
                                  xg=("xg", "sum"))
    per["diff"] = per.goals - per.xg
    pen = a[a.type == "Penalty"]
    nonpen_h = a[(a.player == "Thierry Henry") & (a.type != "Penalty")]
    return {
        "matches": len(M), "W": int((M.gf > M.ga).sum()), "D": int((M.gf == M.ga).sum()),
        "L": int((M.gf < M.ga).sum()), "GF": int(M.gf.sum()), "GA": int(M.ga.sum()),
        "shots": len(a), "shot_goals": len(goals), "own_for": int((O.side == 0).sum()) if len(O) else 0,
        "xg": a.xg.sum(), "opp_shots": len(o), "opp_goals": int((o.outcome == "Goal").sum()), "opp_xg": o.xg.sum(),
        "goals_in_box": int(inbox(goals).sum()), "goals_six": int(six(goals).sum()),
        "shots_out_box": int((~inbox(a)).sum()), "goals_out_box": int((~inbox(goals)).sum()),
        "xg_out_box": a[~inbox(a)].xg.sum(),
        "headers": int((goals.body == "Head").sum()), "fk_goals": int((goals.type == "Free Kick").sum()),
        "pens": len(pen), "pen_goals": int((pen.outcome == "Goal").sum()),
        "per": per.sort_values("goals", ascending=False),
        "henry_np": (len(nonpen_h), int((nonpen_h.outcome == "Goal").sum()), nonpen_h.xg.sum()),
        "on_target": a.outcome.isin(ON_TARGET).mean(), "opp_on_target": o.outcome.isin(ON_TARGET).mean(),
        "conv": len(goals) / len(a), "opp_conv": (o.outcome == "Goal").sum() / len(o),
        "xg_per_match_for": a.xg.sum() / len(M), "xg_per_match_against": o.xg.sum() / len(M),
        "matches_xg_lost": int(sum(a[a.m == i].xg.sum() < o[o.m == i].xg.sum() for i in M.i)),
        "opp_by_team": o.groupby("team").agg(shots=("xg", "size"), xg=("xg", "sum"),
                                             goals=("outcome", lambda s: (s == "Goal").sum())).sort_values("xg", ascending=False),
    }


def to_data(M, S, O):
    players = sorted(S.player.unique())
    pix = {p: i for i, p in enumerate(players)}
    oix = {o: i for i, o in enumerate(OUTCOMES)}
    bodies = sorted(S.body.unique()); bix = {b: i for i, b in enumerate(bodies)}
    types = sorted(S.type.unique()); tix = {t: i for i, t in enumerate(types)}
    return {
        "players": players, "outcomes": OUTCOMES, "bodies": bodies, "types": types,
        "matches": M.to_dict("records"),
        "own": O.to_dict("records") if len(O) else [],
        # one compact row per shot: m, side, player, team-of-shooter is implied by side + match
        "shots": [[r.m, r.side, pix[r.player], r.min, round(r.x, 1), round(r.y, 1), round(r.ex, 1),
                   round(r.ey, 1), round(r.xg, 4), oix[r.outcome], bix[r.body], tix[r.type]]
                  for r in S.sort_values(["m", "min"]).itertuples()],
    }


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
    "day": 7,
    "date": "2026-12-09",
    "title": "The Invincibles' Shot Map: Where Did Arsenal's Goals Come From?",
    "summary": "",
    "dataset": "StatsBomb open event data: all 38 Arsenal Premier League matches of 2003–04 (statsbomb/open-data)",
    "chart_type": "Animated pitch shot map + linked xG scatter + match strip (D3 + Plot)",
    "tracks": ["js", "sports", "stats"],
    "skills": ["JavaScript", "D3", "Observable Plot", "shot map", "expected goals (xG)", "transitions",
               "d3.zoom fly-to", "play/scrub controls", "linked views", "Plot.pointerX"],
}


def main():
    M, S, O = load()
    st = stats(M, S, O)
    h = st["per"].loc["Thierry Henry"]
    META["summary"] = (
        f"Every shot from Arsenal's unbeaten 2003–04 league season, drawn on the pitch match by match. "
        f"Arsenal turned {st['xg']:.1f} expected goals into {st['shot_goals']} goals from shots, "
        f"Thierry Henry scored {int(h.goals)} from {h.xg:.1f} xG, and opponents managed "
        f"{st['opp_xg'] / st['matches']:.2f} xG per game against them."
    )
    inject(to_data(M, S, O))
    if "--no-shot" not in sys.argv:
        screenshot()
    (HERE / "meta.json").write_text(json.dumps(META, indent=2, ensure_ascii=False) + "\n")
    rebuild_index()
    for k, v in st.items():
        print(f"{k}:", v if not isinstance(v, pd.DataFrame) else "\n" + v.head(12).round(2).to_string())
    print("summary:", META["summary"])


if __name__ == "__main__":
    main()
