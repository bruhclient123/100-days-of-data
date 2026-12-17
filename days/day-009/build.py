"""Day 009 — Home advantage in international football: where is it strongest?

JavaScript day (D3 + Observable Plot + TopoJSON). This script downloads every
men's international match since 1872 (martj42/international_results), keeps
the non-neutral games, and counts each national team's record at home and
away in five eras. It joins teams to the world-atlas 50m TopoJSON, writes
data.json + countries-50m.topo.json, injects both into chart.template.html →
chart.html, screenshots the final frame to chart.png, writes meta.json and
rebuilds the project index.
"""
import json
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import pandas as pd

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
URL = "https://raw.githubusercontent.com/martj42/international_results/master/results.csv"
CACHE = Path("/tmp/day009")
MIN_GAMES = 25  # a team needs at least this many home AND away games in an era

ERAS = [
    ("all", "All time", 1872, 2026),
    ("pre1970", "1872–1969", 1872, 1969),
    ("7089", "1970–89", 1970, 1989),
    ("9009", "1990–2009", 1990, 2009),
    ("1026", "2010–26", 2010, 2026),
]

# world-atlas country name → team name in results.csv (where they differ)
ATLAS_TO_TEAM = {
    "Antigua and Barb.": "Antigua and Barbuda", "Bosnia and Herz.": "Bosnia and Herzegovina",
    "British Virgin Is.": "British Virgin Islands", "Cabo Verde": "Cape Verde", "Cayman Is.": "Cayman Islands",
    "Central African Rep.": "Central African Republic", "Czechia": "Czech Republic", "Côte d'Ivoire": "Ivory Coast",
    "Dem. Rep. Congo": "DR Congo", "Dominican Rep.": "Dominican Republic", "Eq. Guinea": "Equatorial Guinea",
    "Faeroe Is.": "Faroe Islands", "Fr. Polynesia": "Tahiti", "Ireland": "Republic of Ireland", "Macao": "Macau",
    "Macedonia": "North Macedonia", "Marshall Is.": "Marshall Islands", "S. Sudan": "South Sudan",
    "Solomon Is.": "Solomon Islands", "St. Kitts and Nevis": "Saint Kitts and Nevis",
    "St. Pierre and Miquelon": "Saint Pierre and Miquelon", "St. Vin. and Gren.": "Saint Vincent and the Grenadines",
    "São Tomé and Principe": "São Tomé and Príncipe", "Turks and Caicos Is.": "Turks and Caicos Islands",
    "U.S. Virgin Is.": "United States Virgin Islands", "United States of America": "United States",
    "W. Sahara": "Western Sahara", "eSwatini": "Eswatini",
}
UK = ["England", "Scotland", "Wales", "Northern Ireland"]
CONT_NAMES = {"AF": "Africa", "AS": "Asia", "EU": "Europe", "NA": "N. & C. America", "SA": "South America",
              "OC": "Oceania"}


def load_results() -> pd.DataFrame:
    CACHE.mkdir(exist_ok=True)
    f = CACHE / "results.csv"
    if not f.exists():
        urllib.request.urlretrieve(URL, f)
    d = pd.read_csv(f).dropna(subset=["home_score", "away_score"])
    d["year"] = d.date.str[:4].astype(int)
    return d


def load_topo() -> dict:
    src = Path("/tmp/node_modules/world-atlas/countries-50m.json")
    if not src.exists():
        subprocess.run(["npm", "i", "-s", "world-atlas@2.0.2"], cwd="/tmp", check=True)
    topo = json.loads(src.read_text())
    geoms = [g for g in topo["objects"]["countries"]["geometries"] if g["properties"]["name"] != "Antarctica"]
    topo["objects"]["countries"]["geometries"] = geoms
    topo["objects"].pop("land", None)
    return topo


def records(d: pd.DataFrame) -> pd.DataFrame:
    """One row per team: home and away W/D/L counts in non-neutral games."""
    nn = d[~d.neutral]
    h = pd.DataFrame({"team": nn.home_team, "w": nn.home_score > nn.away_score, "dr": nn.home_score == nn.away_score})
    a = pd.DataFrame({"team": nn.away_team, "w": nn.away_score > nn.home_score, "dr": nn.home_score == nn.away_score})
    H = h.groupby("team").agg(hn=("w", "size"), hw=("w", "sum"), hd=("dr", "sum"))
    A = a.groupby("team").agg(an=("w", "size"), aw=("w", "sum"), ad=("dr", "sum"))
    T = H.join(A, how="inner").astype(int)
    T = T[(T.hn >= MIN_GAMES) & (T.an >= MIN_GAMES)].copy()
    T["home"] = T.hw / T.hn
    T["away"] = T.aw / T.an
    T["edge"] = T.home - T.away
    return T


def continent_of(numeric_id: str | None):
    if not numeric_id:
        return None
    import pycountry
    import pycountry_convert as pc
    c = pycountry.countries.get(numeric=numeric_id)
    if c is None:
        return None
    try:
        return CONT_NAMES[pc.country_alpha2_to_continent_code(c.alpha_2)]
    except KeyError:
        return None


def build():
    d = load_results()
    topo = load_topo()
    atlas = {g["properties"]["name"]: g.get("id") for g in topo["objects"]["countries"]["geometries"]}
    team_id = {ATLAS_TO_TEAM.get(n, n): i for n, i in atlas.items()}

    per_era = {}
    for key, _, y0, y1 in ERAS:
        per_era[key] = records(d[(d.year >= y0) & (d.year <= y1)])
    teams = sorted(set().union(*[set(t.index) for t in per_era.values()]))
    tix = {t: i for i, t in enumerate(teams)}
    tmeta = []
    for t in teams:
        gid = team_id.get(t)
        cont = continent_of(gid) or ("Europe" if t in UK else None)
        tmeta.append({"t": t, "id": gid, "c": cont})
    data = {
        "eras": [{"key": k, "label": lab} for k, lab, *_ in ERAS],
        "min": MIN_GAMES,
        "teams": tmeta,
        "stats": {k: [[tix[t], r.hn, r.hw, r.hd, r.an, r.aw, r.ad] for t, r in T.iterrows()]
                  for k, T in per_era.items()},
    }
    return d, topo, per_era, tmeta, data


def stats(d, per_era, tmeta):
    nn = d[~d.neutral]
    ne = d[d.neutral]
    T = per_era["all"].copy()
    cont = {m["t"]: m["c"] for m in tmeta}
    T["cont"] = T.index.map(cont)
    by_cont = T.groupby("cont").edge.agg(["median", "size"]).sort_values("median", ascending=False)
    eras = {}
    for key, lab, *_ in ERAS:
        sub = d[(d.year >= _[0]) & (d.year <= _[1])]
        s = sub[~sub.neutral]
        E = per_era[key]
        eras[lab] = {
            "games": len(s), "home_win": (s.home_score > s.away_score).mean(),
            "away_win": (s.home_score < s.away_score).mean(), "teams": len(E), "median_edge": E.edge.median(),
        }
    mapped = sum(1 for m in tmeta if m["id"])
    return {
        "games_total": len(d), "nonneutral": len(nn), "neutral": len(ne),
        "first": d.date.min(), "last": d.date.max(),
        "home_win": (nn.home_score > nn.away_score).mean(), "draw": (nn.home_score == nn.away_score).mean(),
        "away_win": (nn.home_score < nn.away_score).mean(),
        "teams_all": len(T), "teams_mapped_all": int(sum(1 for m in tmeta if m["id"] and m["t"] in T.index)),
        "median_edge": T.edge.median(), "r_home_away": np.corrcoef(T.home, T.away)[0, 1],
        "top": T.sort_values("edge", ascending=False).head(10)[["hn", "home", "an", "away", "edge", "cont"]],
        "bottom": T.sort_values("edge").head(10)[["hn", "home", "an", "away", "edge", "cont"]],
        "big": T.loc[[t for t in ["Brazil", "Argentina", "Germany", "England", "France", "Spain", "Italy",
                                 "Netherlands", "Bolivia", "Ecuador", "Mexico", "United States", "Japan"] if t in T.index],
                     ["hn", "home", "an", "away", "edge"]],
        "by_cont": by_cont, "eras": pd.DataFrame(eras).T, "teams_mapped_any": mapped, "teams_any": len(tmeta),
        "neg_edge": list(T[T.edge < 0].index),
    }


def inject(data: dict, topo: dict, nonneutral: int) -> None:
    html = (HERE / "chart.template.html").read_text()
    html = html.replace("__NN__", f"{nonneutral:,}").replace("__MIN__", str(MIN_GAMES))
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    tblob = json.dumps(topo, separators=(",", ":"), ensure_ascii=False)
    (HERE / "data.json").write_text(blob)
    (HERE / "countries-50m.topo.json").write_text(tblob)
    html = html.replace("/*__DATA__*/", blob).replace("/*__TOPO__*/", tblob)
    (HERE / "chart.html").write_text(html)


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
        page.wait_for_timeout(1600)
        page.locator("#wrap").screenshot(path=str(HERE / "chart.png"))
        browser.close()
        if errors:
            raise RuntimeError(f"console errors: {errors}")


META = {
    "day": 9,
    "date": "2026-12-11",
    "title": "Home Advantage: Where Is It Hardest to Win Away in International Football?",
    "summary": "",
    "dataset": "Every men's international football match since 1872 (martj42/international_results) + world-atlas 50m TopoJSON",
    "chart_type": "Animated world choropleth + spinning globe + linked home-vs-away scatter (D3 + Plot)",
    "tracks": ["js", "geo", "stats", "sports"],
    "skills": ["JavaScript", "D3", "Observable Plot", "TopoJSON", "choropleth", "color transitions",
               "quantize vs quantile classification", "orthographic globe", "requestAnimationFrame",
               "d3.zoom fly-to", "linked views", "regression + correlation", "Plot.geo small multiples"],
}


def main():
    d, topo, per_era, tmeta, data = build()
    st = stats(d, per_era, tmeta)
    top = st["top"]
    META["summary"] = (
        f"Home and away records for {st['teams_all']} national teams across {st['nonneutral']:,} non-neutral "
        f"internationals since 1872. Hosts won {st['home_win']:.1%} of games and visitors {st['away_win']:.1%}; "
        f"the typical team wins {st['median_edge'] * 100:.0f} points more often at home, and "
        f"{top.index[0]} (+{top.edge.iloc[0] * 100:.0f}) has the biggest edge."
    )
    inject(data, topo, st["nonneutral"])
    if "--no-shot" not in sys.argv:
        screenshot()
    (HERE / "meta.json").write_text(json.dumps(META, indent=2, ensure_ascii=False) + "\n")
    rebuild_index()
    pd.set_option("display.width", 160)
    for k, v in st.items():
        print(f"{k}:", ("\n" + v.round(3).to_string()) if isinstance(v, pd.DataFrame) else v)
    print("summary:", META["summary"])


if __name__ == "__main__":
    main()
