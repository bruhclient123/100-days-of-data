"""Day 015 — Arsenal's bogey teams: who has Arsenal struggled against in the Premier League?

JavaScript day (D3 + Observable Plot). This script downloads every Premier League
result since 1992–93 (footballcsv/england for 1992–93 to 2009–10, openfootball/
football.json from 2010–11 on), keeps Arsenal's matches, writes data.json, injects
it into chart.template.html → chart.html, screenshots the final frame to chart.png,
writes meta.json and rebuilds the project index.
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
CACHE = Path("/tmp/arsenal-h2h")
FC = "https://raw.githubusercontent.com/footballcsv/england/master/{dec}/{s}/eng.1.csv"
OF = "https://raw.githubusercontent.com/openfootball/football.json/master/{s}/en.1.json"
FIRST, LAST_FC, LAST = 1992, 2009, 2026
ARS = "Arsenal"


def season_name(y: int) -> str:
    return f"{y}-{(y + 1) % 100:02d}"


def fetch(url: str, name: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    local = CACHE / name
    if not local.exists():
        urllib.request.urlretrieve(url, local)
    return local


def clean(team: str) -> str:
    t = re.sub(r"\s+A?FC$", "", team.strip())
    t = re.sub(r"^AFC\s+", "", t)
    return t


def load() -> pd.DataFrame:
    rows = []
    for y in range(FIRST, LAST + 1):
        s = season_name(y)
        if y <= LAST_FC:
            d = pd.read_csv(fetch(FC.format(dec=f"{y // 10 * 10}s", s=s), f"fc_{s}.csv"))
            for r in d.itertuples(index=False):
                if not isinstance(r.FT, str) or "-" not in r.FT:
                    continue
                g1, g2 = map(int, r.FT.split("-"))
                rows.append((y, pd.to_datetime(r.Date, format="%a %b %d %Y"), clean(r[2]), clean(r[4]), g1, g2))
        else:
            d = json.loads(fetch(OF.format(s=s), f"of_{s}.json").read_text())
            for m in d["matches"]:
                sc = m.get("score")
                ft = sc if isinstance(sc, list) else (sc or {}).get("ft")
                if not ft:
                    continue
                rows.append((y, pd.to_datetime(m["date"]), clean(m["team1"]), clean(m["team2"]), ft[0], ft[1]))
    A = pd.DataFrame(rows, columns=["y", "date", "t1", "t2", "g1", "g2"])
    A = A[(A.t1 == ARS) | (A.t2 == ARS)].copy()
    A["home"] = A.t1 == ARS
    A["opp"] = A.t2.where(A.home, A.t1)
    A["gf"] = A.g1.where(A.home, A.g2)
    A["ga"] = A.g2.where(A.home, A.g1)
    A["res"] = (A.gf > A.ga).map({True: "W", False: "L"}).where(A.gf != A.ga, "D")
    A["pts"] = A.res.map({"W": 3, "D": 1, "L": 0})
    return A.sort_values("date").reset_index(drop=True)


SHORT = {
    "Aston Villa": ("AVL", "Aston Villa"), "Barnsley": ("BAR", "Barnsley"), "Birmingham City": ("BIR", "Birmingham"),
    "Blackburn Rovers": ("BLB", "Blackburn"), "Blackpool": ("BLP", "Blackpool"), "Bolton Wanderers": ("BOL", "Bolton"),
    "Bournemouth": ("BOU", "Bournemouth"), "Bradford City": ("BRA", "Bradford"), "Brentford": ("BRE", "Brentford"),
    "Brighton & Hove Albion": ("BHA", "Brighton"), "Burnley": ("BUR", "Burnley"), "Cardiff City": ("CAR", "Cardiff"),
    "Charlton Athletic": ("CHA", "Charlton"), "Chelsea": ("CHE", "Chelsea"), "Coventry City": ("COV", "Coventry"),
    "Crystal Palace": ("CRY", "Crystal Palace"), "Derby County": ("DER", "Derby"), "Everton": ("EVE", "Everton"),
    "Fulham": ("FUL", "Fulham"), "Huddersfield Town": ("HUD", "Huddersfield"), "Hull City": ("HUL", "Hull"),
    "Ipswich Town": ("IPS", "Ipswich"), "Leeds United": ("LEE", "Leeds"), "Leicester City": ("LEI", "Leicester"),
    "Liverpool": ("LIV", "Liverpool"), "Luton Town": ("LUT", "Luton"), "Manchester City": ("MCI", "Man City"),
    "Manchester United": ("MUN", "Man United"), "Middlesbrough": ("MID", "Middlesbrough"),
    "Newcastle United": ("NEW", "Newcastle"), "Norwich City": ("NOR", "Norwich"), "Nottingham Forest": ("NFO", "Nott'm Forest"),
    "Oldham Athletic": ("OLD", "Oldham"), "Portsmouth": ("POR", "Portsmouth"), "Queens Park Rangers": ("QPR", "QPR"),
    "Reading": ("REA", "Reading"), "Sheffield United": ("SHU", "Sheffield Utd"), "Sheffield Wednesday": ("SHW", "Sheffield Wed"),
    "Southampton": ("SOU", "Southampton"), "Stoke City": ("STK", "Stoke"), "Sunderland": ("SUN", "Sunderland"),
    "Swansea City": ("SWA", "Swansea"), "Swindon Town": ("SWI", "Swindon"), "Tottenham Hotspur": ("TOT", "Tottenham"),
    "Watford": ("WAT", "Watford"), "West Bromwich Albion": ("WBA", "West Brom"), "West Ham United": ("WHU", "West Ham"),
    "Wigan Athletic": ("WIG", "Wigan"), "Wimbledon": ("WIM", "Wimbledon"), "Wolverhampton Wanderers": ("WOL", "Wolves"),
}


def build(A: pd.DataFrame) -> dict:
    teams = sorted(A.opp.unique())
    missing = [t for t in teams if t not in SHORT]
    if missing:
        raise ValueError(f"no short name for {missing}")
    idx = {t: i for i, t in enumerate(teams)}
    matches = [[int(r.y), r.date.strftime("%Y-%m-%d"), idx[r.opp], int(r.home), int(r.gf), int(r.ga)]
               for r in A.itertuples()]
    return {
        "teams": [{"name": t, "code": SHORT[t][0], "short": SHORT[t][1]} for t in teams],
        "fields": ["season", "date", "opp", "home", "gf", "ga"],
        "matches": matches,
        "first": FIRST, "last": int(A.y.max()), "latestDate": A.date.max().strftime("%Y-%m-%d"),
        "lastSeasonGames": int((A.y == A.y.max()).sum()),
    }


def table(A: pd.DataFrame) -> pd.DataFrame:
    return A.groupby("opp").agg(
        n=("pts", "size"), w=("res", lambda s: (s == "W").sum()), d=("res", lambda s: (s == "D").sum()),
        l=("res", lambda s: (s == "L").sum()), ppg=("pts", "mean"), gf=("gf", "sum"), ga=("ga", "sum"))


def stats(A: pd.DataFrame) -> dict:
    out = {"matches": len(A), "opponents": A.opp.nunique(), "overall_ppg": round(A.pts.mean(), 3),
           "record": A.res.value_counts().to_dict(), "latest": A.date.max().date().isoformat()}
    T = table(A)
    T20 = T[T.n >= 20].sort_values("ppg")
    out["toughest_all"] = T20.head(6).round(3).to_dict("index")
    out["easiest_all"] = T20.tail(4).round(3).to_dict("index")
    # rolling 5-season windows: toughest opponent with >= 6 matches
    last = int(A.y.max())
    out["window_toughest"] = {}
    for s in range(FIRST + 4, last + 1):
        W = table(A[(A.y > s - 5) & (A.y <= s)])
        W = W[W.n >= 6].sort_values(["ppg", "n"], ascending=[True, False])
        out["window_toughest"][season_name(s)] = f"{W.index[0]} {W.ppg.iloc[0]:.2f} ({W.n.iloc[0]})"
    for a, b in [(1992, 1996), (1997, 2006), (2007, 2016), (2017, 2021), (2022, last)]:
        W = table(A[(A.y >= a) & (A.y <= b)])
        out[f"big_{a}_{b}"] = W.loc[["Liverpool", "Manchester United", "Manchester City", "Chelsea", "Tottenham Hotspur"]].round(2)[["n", "w", "d", "l", "ppg"]].to_dict("index")
        out[f"all_ppg_{a}_{b}"] = round(A[(A.y >= a) & (A.y <= b)].pts.mean(), 3)
    L = A[A.opp == "Liverpool"]
    out["liv_home_away"] = L.groupby("home").res.value_counts().unstack().to_dict("index")
    out["liv_ppg_home_away"] = L.groupby("home").pts.mean().round(3).to_dict()
    out["liv_biggest_loss"] = L.assign(m=L.gf - L.ga).sort_values(["m", "date"]).head(2)[["date", "home", "gf", "ga"]].astype(str).values.tolist()
    out["never_lost_to_n20"] = T[(T.l == 0)].sort_values("n", ascending=False).head(5)[["n", "w", "d"]].to_dict("index")
    out["tot"] = T.loc["Tottenham Hotspur"].round(3).to_dict()
    out["last5_tough"] = table(A[A.y > last - 5]).query("n >= 6").sort_values("ppg").head(6).round(2)[["n", "w", "d", "l", "ppg"]].to_dict("index")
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
    "day": 15,
    "date": "2026-12-17",
    "title": "Arsenal's Bogey Teams: Who Has Arsenal Struggled Against in the Premier League?",
    "summary": "",
    "dataset": "Every Arsenal Premier League match, 1992–93 to September 2026: footballcsv/england (1992–93 to 2009–10) and openfootball/football.json (2010–11 on)",
    "chart_type": "Animated force-directed beeswarm + linked head-to-head results strip + rolling-window lines (D3 + Plot)",
    "tracks": ["js", "sports", "stats"],
    "skills": ["JavaScript", "D3", "Observable Plot", "beeswarm", "d3.forceSimulation", "forceCollide",
               "keyed enter/update/exit", "transitions", "play/scrub controls", "rolling windows",
               "linked views", "Plot.cell", "Plot.line", "Plot.pointer", "Plot.legend"],
}


def main():
    A = load()
    st = stats(A)
    if "--stats" in sys.argv:
        for k, v in st.items():
            print(f"{k}:", v)
        return
    data = build(A)
    T = st["toughest_all"]
    liv, mun = T["Liverpool"], T["Manchester United"]
    META["summary"] = (
        f"Across {st['matches']:,} Premier League matches since 1992–93, Arsenal have taken {st['overall_ppg']:.2f} points per game "
        f"overall but only {liv['ppg']:.2f} against Liverpool ({liv['w']} W, {liv['d']} D, {liv['l']} L) and {mun['ppg']:.2f} against Manchester United. "
        f"Over rolling 5-season windows the bogey team kept changing, from Liverpool and Manchester United to Chelsea and, since 2019–20, Manchester City."
    )
    inject(data)
    if "--no-shot" not in sys.argv:
        screenshot()
    (HERE / "meta.json").write_text(json.dumps(META, indent=2, ensure_ascii=False) + "\n")
    rebuild_index()
    print("summary:", META["summary"])
    print("data.json KB:", round((HERE / "data.json").stat().st_size / 1024))


if __name__ == "__main__":
    main()
