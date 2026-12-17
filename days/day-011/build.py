"""Day 011 — Arsenal Women's passing network: who holds the team together?

JavaScript day (D3 + Observable Plot). This script downloads StatsBomb's open
event data for every Arsenal Women match in the FA Women's Super League that
StatsBomb has published (2018–19, 2019–20, 2020–21 and 2023–24; 79 matches),
keeps Arsenal's passes, builds a passing network for each season and each
match (average pass/receive positions + completed passes between every pair),
writes data.json, injects it into chart.template.html → chart.html,
screenshots the final frame to chart.png, writes meta.json and rebuilds the
project index.
"""
import concurrent.futures as cf
import json
import sys
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
BASE = "https://raw.githubusercontent.com/statsbomb/open-data/master/data"
CACHE = Path("/tmp/statsbomb-wsl")  # download cache, kept out of the repo
TEAM = "Arsenal WFC"
SEASONS = {4: "2018–19", 42: "2019–20", 90: "2020–21", 281: "2023–24"}
SEASON_MIN_MINUTES = 450  # a player needs 5 full games' worth of minutes to get a node in a season network
NAME_FIX = {  # long registered names → the names fans use (when StatsBomb has no nickname)
    "Lydia Grace Yilkari Williams": "Lydia Williams", "Teyah Doreen Bliss Goldie": "Teyah Goldie",
    "Kyra Lillee Cooney-Cross": "Kyra Cooney-Cross", "Pauline Peyraud Magnin": "Pauline Peyraud-Magnin",
}


def fetch(path: str):
    local = CACHE / path
    if not local.exists():
        local.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(f"{BASE}/{path}", local)
    return json.loads(local.read_text())


def short_team(t: str) -> str:
    for suf in (" WFC", " LFC", " FCW", " Women", " W"):
        if t.endswith(suf):
            t = t[: -len(suf)]
    return t.replace("Brighton & Hove Albion", "Brighton").replace("Tottenham Hotspur", "Tottenham") \
            .replace("West Ham United", "West Ham").replace("Manchester United", "Man United") \
            .replace("Manchester City", "Man City").replace("Birmingham City", "Birmingham") \
            .replace("Bristol City", "Bristol City").replace("Yeovil Town", "Yeovil")


def group_of(pos: str) -> str:
    if pos == "Goalkeeper":
        return "GK"
    if "Back" in pos:
        return "DEF"
    if "Midfield" in pos:
        return "MID"
    return "FWD"


def clock(s: str) -> float:
    mm, ss = s.split(":")
    return int(mm) + int(ss) / 60


def load():
    matches = []
    for sid, label in SEASONS.items():
        for m in fetch(f"matches/37/{sid}.json"):
            if TEAM in (m["home_team"]["home_team_name"], m["away_team"]["away_team_name"]):
                matches.append((label, m))
    matches.sort(key=lambda t: t[1]["match_date"])
    ids = [m["match_id"] for _, m in matches]
    with cf.ThreadPoolExecutor(12) as ex:
        events = dict(zip(ids, ex.map(lambda i: fetch(f"events/{i}.json"), ids)))
        lineups = dict(zip(ids, ex.map(lambda i: fetch(f"lineups/{i}.json"), ids)))

    nick = {}
    for lu in lineups.values():
        for t in lu:
            for p in t["lineup"]:
                if p["player_nickname"]:
                    nick[p["player_name"]] = p["player_nickname"]
    display = lambda n: nick.get(n, NAME_FIX.get(n, n))

    mrows, passes, mins = [], [], []
    for mi, (season, m) in enumerate(matches):
        home = m["home_team"]["home_team_name"] == TEAM
        opp = m["away_team"]["away_team_name"] if home else m["home_team"]["home_team_name"]
        gf, ga = (m["home_score"], m["away_score"]) if home else (m["away_score"], m["home_score"])
        ev = events[m["match_id"]]
        end = max(e["minute"] + e["second"] / 60 for e in ev)
        mrows.append({"i": mi, "season": season, "date": m["match_date"], "opp": short_team(opp), "home": home,
                      "gf": gf, "ga": ga, "res": "W" if gf > ga else "D" if gf == ga else "L"})
        for t in lineups[m["match_id"]]:
            if t["team_name"] != TEAM:
                continue
            for p in t["lineup"]:
                if not p["positions"]:
                    continue
                played = sum((clock(q["to"]) if q["to"] else end) - clock(q["from"]) for q in p["positions"])
                mins.append({"m": mi, "season": season, "player": display(p["player_name"]),
                             "minutes": max(played, 0), "group": group_of(p["positions"][0]["position"]),
                             "start": p["positions"][0]["start_reason"] == "Starting XI"})
        for e in ev:
            if e["type"]["name"] != "Pass" or e["team"]["name"] != TEAM:
                continue
            p = e["pass"]
            passes.append({"m": mi, "season": season, "passer": display(e["player"]["name"]),
                           "rec": display(p["recipient"]["name"]) if "recipient" in p else None,
                           "ok": "outcome" not in p, "x": e["location"][0], "y": e["location"][1],
                           "ex": p["end_location"][0], "ey": p["end_location"][1]})
    return pd.DataFrame(mrows), pd.DataFrame(passes), pd.DataFrame(mins)


def network(P: pd.DataFrame, Mi: pd.DataFrame, keep: set | None):
    """Nodes (avg position, involvement) and undirected edges for one set of passes.

    Shares are measured against *all* completed passes between teammates in the
    view; `keep` only decides which players get a node (and which links show).
    """
    C = P[P.ok & P.rec.notna()]
    total = len(C)
    pos = pd.concat([C[["passer", "x", "y"]].rename(columns={"passer": "p"}),
                     C[["rec", "ex", "ey"]].rename(columns={"rec": "p", "ex": "x", "ey": "y"})])
    xy = pos.groupby("p")[["x", "y"]].mean()
    if keep is not None:
        xy = xy[xy.index.isin(keep)]
    made = C.passer.value_counts()
    rec = C.rec.value_counts()
    att = P.passer.value_counts()
    okc = P[P.ok].passer.value_counts()
    nodes = []
    for p, r in xy.iterrows():
        mrow = Mi[Mi.player == p]
        nodes.append({"p": p, "x": round(r.x, 1), "y": round(r.y, 1), "made": int(made.get(p, 0)),
                      "rec": int(rec.get(p, 0)), "share": round((made.get(p, 0) + rec.get(p, 0)) / total, 4),
                      "comp": round(okc.get(p, 0) / att.get(p, 1), 3), "att": int(att.get(p, 0)),
                      "min": int(round(mrow.minutes.sum())), "apps": int(len(mrow)),
                      "st": bool(mrow.start.any()) if len(mrow) else False,
                      "g": mrow.group.mode().iat[0] if len(mrow) else "MID"})
    names = set(xy.index)
    Ck = C[C.passer.isin(names) & C.rec.isin(names)]
    pair = Ck.groupby(["passer", "rec"]).size()
    edges = {}
    for (a, b), n in pair.items():
        k = tuple(sorted((a, b)))
        e = edges.setdefault(k, [k[0], k[1], 0, 0])
        e[2 if a == k[0] else 3] += int(n)  # [a, b, a→b, b→a]
    return {"total": total, "nodes": sorted(nodes, key=lambda d: -d["share"]),
            "edges": sorted(edges.values(), key=lambda e: -(e[2] + e[3]))}


def build(M, P, N):
    views = {}
    for s in SEASONS.values():
        Ns = N[N.season == s]
        mins = Ns.groupby("player").minutes.sum()
        keep = set(mins[mins >= SEASON_MIN_MINUTES].index)
        views[f"s:{s}"] = network(P[P.season == s], Ns, keep)
    for r in M.itertuples():
        net = network(P[P.m == r.i], N[N.m == r.i], None)
        net["edges"] = [e for e in net["edges"] if e[2] + e[3] >= 2]
        views[f"m:{r.i}"] = net
        M.loc[r.i, "passes"] = int((P.m == r.i).sum())
        M.loc[r.i, "completed"] = int(((P.m == r.i) & P.ok).sum())
        M.loc[r.i, "hub"] = net["nodes"][0]["p"]
        M.loc[r.i, "hubShare"] = net["nodes"][0]["share"]
    M["passes"] = M.passes.astype(int)
    M["completed"] = M.completed.astype(int)
    return {"seasons": list(SEASONS.values()), "matches": M.to_dict("records"), "views": views}


def stats(M, P, N, data):
    out = {}
    C = P[P.ok & P.rec.notna()]
    for s in SEASONS.values():
        v = data["views"][f"s:{s}"]
        Ms = M[M.season == s]
        Cs = C[C.season == s]
        inv = pd.concat([Cs.passer, Cs.rec]).value_counts() / len(Cs)
        top_edge = v["edges"][0]
        out[s] = {
            "matches": len(Ms), "W": int((Ms.res == "W").sum()), "D": int((Ms.res == "D").sum()),
            "L": int((Ms.res == "L").sum()), "passes": int((P.season == s).sum()),
            "comp": round(P[P.season == s].ok.mean(), 4), "completed_to_teammate": len(Cs),
            "passes_per_match": round((P.season == s).sum() / len(Ms), 1),
            "hub_all": inv.head(3).round(4).to_dict(),
            "hub_net": [(n["p"], n["share"], n["min"], n["apps"]) for n in v["nodes"][:4]],
            "top_edge": top_edge, "n_nodes": len(v["nodes"]),
            "match_hub_counts": Counter(Ms.hub).most_common(4),
        }
    W = M[M.season != "2023–24"]
    played = set(N[(N.player == "Leah Williamson") & (N.season != "2023–24")].m)
    out["williamson_match_hub"] = int((W.hub == "Leah Williamson").sum()), len(played), len(W)
    played24 = set(N[(N.player == "Leah Williamson") & (N.season == "2023–24")].m)
    out["williamson_2324_hub"] = int((M[M.season == "2023–24"].hub == "Leah Williamson").sum()), len(played24)
    out["williamson_apps"] = N[N.player == "Leah Williamson"].groupby("season").minutes.agg(["size", "sum"]).round(0).to_dict()
    byres = M.groupby("res").agg(passes=("passes", "mean"), completed=("completed", "mean"), n=("i", "size")).round(1)
    out["by_result"] = byres.to_dict()
    out["most_passes_match"] = M.sort_values("completed", ascending=False).head(3)[["season", "date", "opp", "gf", "ga", "completed"]].to_dict("records")
    out["fewest_passes_match"] = M.sort_values("completed").head(3)[["season", "date", "opp", "gf", "ga", "completed"]].to_dict("records")
    hub_shares = M.sort_values("hubShare", ascending=False).head(3)[["season", "date", "opp", "hub", "hubShare"]]
    out["top_match_hubshare"] = hub_shares.to_dict("records")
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
    "day": 11,
    "date": "2026-12-13",
    "title": "Arsenal Women's Passing Network: Who Holds the Team Together?",
    "summary": "",
    "dataset": "StatsBomb open event data: 79 Arsenal Women matches in the FA Women's Super League, 2018–19, 2019–20, 2020–21 and 2023–24 (statsbomb/open-data)",
    "chart_type": "Animated passing network with flowing passes + linked involvement bars + match strip (D3 + Plot)",
    "tracks": ["js", "sports"],
    "skills": ["JavaScript", "D3", "Observable Plot", "passing network", "network graph", "keyed transitions",
               "requestAnimationFrame particles", "d3.zoom fly-to", "play/scrub controls", "linked views",
               "Plot.barX", "Plot.pointerX"],
}


def main():
    M, P, N = load()
    data = build(M, P, N)
    st = stats(M, P, N, data)
    s = {k: st[k]["hub_net"][0] for k in SEASONS.values()}
    w24 = next(n for n in data["views"]["s:2023–24"]["nodes"] if n["p"] == "Leah Williamson")
    META["summary"] = (
        f"Arsenal Women's passes from {len(M)} Women's Super League matches, drawn as a passing network that flows "
        f"and re-forms by season and by match. Leah Williamson was the hub in 2018–19, 2019–20 and 2020–21 "
        f"(in {s['2018–19'][1]:.0%}, {s['2019–20'][1]:.0%} and {s['2020–21'][1]:.0%} of completed passes); in 2023–24 "
        f"Lotte Wubben-Moy took over at {s['2023–24'][1]:.0%}, while Williamson, with {w24['apps']} appearances, "
        f"fell to {w24['share']:.0%}."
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
