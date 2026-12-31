"""Day 031 — Which New York neighborhoods have a subway stop but no elevator?

A GIS access study. geopandas puts every subway station and census tract on one
projected map, residents with a disability are spread over a 150 m grid, and
nearest-neighbour distances show who has a station nearby but no step-free one.
A shuffle test asks whether the pattern is worse than chance, Getis-Ord Gi*
finds where need clusters, and a p-median model ranks stations for elevators.
DuckDB SQL builds the station and borough tables; chart.template.html draws it.

    python days/day-031/build.py            # full build
    python days/day-031/build.py --stats    # print the numbers only
"""
import json
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
from PIL import Image
from scipy.sparse import csr_matrix
from scipy.spatial import cKDTree

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
RAW = "https://raw.githubusercontent.com"
TRACTS = f"{RAW}/lostmusician/nyc-jazz-visualiser/0c3b2b94bbece7c26ee2ca6f26456820fe870045/src/data/nyct2020_26c/nyct2020"
SOURCES = {     # public copies of official files, because the shell this runs in can't reach the agencies' own sites
    "now.csv": f"{RAW}/gi-os/BrightNYCSubwayLite/dc6f9c0ba63ee226b7ec06014675dcb8fdc7ec0c/tool/scripts/Stations.csv",
    "then.csv": f"{RAW}/gregfeliu/NYC-Subway-Frequencies/ff02f0b205bc31ffcbe5969638217ec7ef87dfdd/data/MTA_Subway_Stations_20240325.csv",
    "svi.csv": "https://media.githubusercontent.com/media/PEDSnet/chen_sdoh/c760b1f79ceedb61b37255e34540e1e65036c9d6/specs/SVI_2022_US.csv",
    **{f"tracts.{e}": f"{TRACTS}.{e}" for e in ("shp", "shx", "dbf", "prj")},
}
UTM = "EPSG:32618"          # metres, UTM zone 18N: every distance and area is measured here
MILE = 1609.344
GRID = 150                  # metres between population points
RADII = [0.25, 0.5, 0.75]   # miles
WALK = 1.0                  # the ranking only counts people within a mile of some station
PLAN = 10
SHUFFLES = 4999
RNG = np.random.default_rng(31)
BORO = {"M": "Manhattan", "Bk": "Brooklyn", "Q": "Queens", "Bx": "Bronx", "SI": "Staten Island"}

SQL_STATIONS = """
WITH records AS (
  SELECT 'now' AS snap, "Complex ID" AS id, "Stop Name" AS name, Borough AS boro, "Daytime Routes" AS routes, ADA AS ada,
         "GTFS Latitude" AS lat, "GTFS Longitude" AS lon FROM now_raw
  UNION ALL
  SELECT 'then', "Complex ID", "Stop Name", Borough, "Daytime Routes", ADA, "GTFS Latitude", "GTFS Longitude" FROM then_raw
), complexes AS (
  SELECT snap, id, first(name ORDER BY name) AS name, first(boro) AS boro, string_agg(DISTINCT routes, ' ') AS routes,
         avg(lat) AS lat, avg(lon) AS lon, count(*) AS records,
         CASE WHEN count(*) FILTER (ada = 1) > 0 THEN 2       -- step-free in both directions on at least one line
              WHEN count(*) FILTER (ada = 2) > 0 THEN 1       -- one direction only
              ELSE 0 END AS access
  FROM records GROUP BY snap, id
)
SELECT n.*, t.access AS access_then
FROM complexes n LEFT JOIN complexes t ON t.snap = 'then' AND t.id = n.id
WHERE n.snap = 'now' ORDER BY n.id
"""

SQL_BOROUGH = """
WITH reach AS (
  SELECT t.boro, t.nta, p.disabled,
         CASE WHEN p.any_mi  <= 0.5 THEN 1 ELSE 0 END AS near_any,
         CASE WHEN p.free_mi <= 0.5 THEN 1 ELSE 0 END AS near_free,
         p.free_mi - p.any_mi AS extra_mi
  FROM points p JOIN tracts t USING (tract)
)
SELECT coalesce(boro, 'New York City') AS boro,
       sum(disabled) AS disabled,
       sum(disabled * near_any)  / sum(disabled) AS share_any,
       sum(disabled * near_free) / sum(disabled) AS share_free,
       sum(disabled * (near_any - near_free)) AS gap,
       sum(disabled * (near_any - near_free)) / nullif(sum(disabled * near_any), 0) AS gap_rate,
       sum(disabled * extra_mi * near_any) / nullif(sum(disabled * near_any), 0) AS extra_mi
FROM reach GROUP BY GROUPING SETS ((boro), ()) ORDER BY grouping(boro) DESC, gap DESC
"""


def load(tmp: Path):
    for name, url in SOURCES.items():
        if not (tmp / name).exists():
            urllib.request.urlretrieve(url, tmp / name)
    con = duckdb.connect()
    for t in ("now", "then"):
        con.execute(f"CREATE TABLE {t}_raw AS SELECT * FROM read_csv(?, header = true, sample_size = -1)", [str(tmp / f"{t}.csv")])
    st = con.sql(SQL_STATIONS).df()
    st["boro"] = st.boro.map(BORO)
    st["routes"] = [" ".join(sorted(set(str(r).split()))) for r in st.routes]
    st = gpd.GeoDataFrame(st, geometry=gpd.points_from_xy(st.lon, st.lat), crs="EPSG:4326").to_crs(UTM)
    svi = con.execute("""SELECT lpad(CAST(FIPS AS VARCHAR), 11, '0') AS tract, E_TOTPOP AS pop, E_DISABL AS disabled, M_DISABL AS moe, E_AGE65 AS age65, E_POV150 AS pov150
                         FROM read_csv(?, header = true, sample_size = -1) WHERE STCNTY IN (36005, 36047, 36061, 36081, 36085)""", [str(tmp / "svi.csv")]).df()
    shp = gpd.read_file(tmp / "tracts.shp")[["GEOID", "BoroName", "NTA2020", "NTAName", "geometry"]]
    shp.columns = ["tract", "boro", "nta", "nta_name", "geometry"]
    Q = {"tract_shapes": len(shp), "svi_rows": len(svi), "shapes_without_svi": int((~shp.tract.isin(svi.tract)).sum()), "svi_without_shape": int((~svi.tract.isin(shp.tract)).sum()),
         "negative_values": int((svi[["pop", "disabled"]] < 0).sum().sum()), "invalid_shapes": int((~shp.is_valid).sum()), "empty_tracts": int((svi["pop"] == 0).sum()),
         "duplicate_tracts": int(shp.tract.duplicated().sum() + svi.tract.duplicated().sum()), "median_moe_share": float((svi.moe / svi.disabled)[svi.disabled > 0].median())}
    tr = shp.merge(svi, on="tract", how="left").fillna({"pop": 0, "disabled": 0, "age65": 0, "pov150": 0}).to_crs(UTM)
    raw = con.sql("SELECT * FROM now_raw").df()
    Q |= {"records": len(raw), "duplicate_records": int(raw["GTFS Stop ID"].duplicated().sum()), "missing_coords": int(raw[["GTFS Latitude", "GTFS Longitude"]].isna().any(axis=1).sum()),
          "repeated_station_ids": int(raw["Station ID"].duplicated().sum()), "complexes": len(st), "ids_not_in_2024": int(st.access_then.isna().sum()),
          "mixed_complexes": int((raw.groupby("Complex ID").ADA.nunique() > 1).sum()), "one_way": int((st.access == 1).sum()),
          "stations_outside_city": int((~st.within(tr.union_all().buffer(200))).sum())}
    return con, st, tr, Q


def population_points(tr):
    """Spread each tract's residents evenly over a 150 m grid inside its shoreline-clipped shape."""
    x0, y0, x1, y1 = tr.total_bounds
    X, Y = np.meshgrid(np.arange(x0 + GRID / 2, x1, GRID), np.arange(y0 + GRID / 2, y1, GRID))
    live = tr[tr["pop"] > 0]
    pts = gpd.sjoin(gpd.GeoDataFrame(geometry=gpd.points_from_xy(X.ravel(), Y.ravel()), crs=UTM), live[["tract", "geometry"]], predicate="within")[["tract", "geometry"]]
    pts = pts[~pts.index.duplicated()]
    small = live[~live.tract.isin(pts.tract)]
    pts = pd.concat([pts, gpd.GeoDataFrame({"tract": small.tract}, geometry=small.representative_point(), crs=UTM)], ignore_index=True)
    n, t = pts.groupby("tract").tract.transform("size"), live.set_index("tract")
    # coordinates are rounded to 10 m so the page can redo the same sums with the same numbers
    return pd.DataFrame({"tract": pts.tract, "x": pts.geometry.x.round(-1), "y": pts.geometry.y.round(-1),
                         "disabled": pts.tract.map(t.disabled) / n, "pop": pts.tract.map(t["pop"]) / n})


def hot_spots(tr):
    """Getis-Ord Gi* on the share of residents with a disability, 1 km neighbourhoods, 999 conditional shuffles, FDR 5%."""
    t = tr[tr["pop"] >= 200].copy()
    v = (t.disabled / t["pop"]).values
    c = t.geometry.representative_point()
    nb = cKDTree(np.c_[c.x, c.y]).query_ball_point(np.c_[c.x, c.y], 1000)
    z = (v - v.mean()) / v.std()
    obs = np.array([z[i].mean() for i in nb])
    p = np.ones(len(v))
    for i, js in enumerate(nb):
        others, m = np.delete(z, i), len(js) - 1
        if m:
            sim = (z[i] + others[RNG.integers(0, len(others), (999, m))].sum(1)) / (m + 1)
            p[i] = (1 + (sim >= obs[i]).sum()) / 1000
    t["hot"] = bh(p) <= 0.05
    # global Moran's I on the same neighbours
    W = [[j for j in js if j != i] for i, js in enumerate(nb)]
    lag = lambda q: np.array([q[w].mean() if w else 0 for w in W])  # noqa: E731
    I = float((z * lag(z)).mean())
    sims = [float((q * lag(q)).mean()) for q in (RNG.permutation(z) for _ in range(199))]
    return set(t.tract[t.hot]), I, (1 + sum(s >= I for s in sims)) / 200


def bh(p):
    """Benjamini-Hochberg adjusted p-values."""
    o = np.argsort(p)
    q = np.minimum.accumulate((p[o] * len(p) / np.arange(1, len(p) + 1))[::-1])[::-1]
    out = np.empty(len(p))
    out[o] = np.minimum(q, 1)
    return out


def shuffle_test(A, st, w, groups):
    """Hand the same number of step-free stations to random complexes. Is each area's gap larger than that would give?"""
    G = pd.get_dummies(groups)
    M = csr_matrix(G.values.astype(float).T * w)
    near = np.asarray(A.sum(1)).ravel() > 0
    free = (st.access == 2).values.astype(float)
    gap = lambda F: M @ (near[:, None] & ~((A @ F) > 0))  # noqa: E731
    obs = gap(free[:, None])[:, 0]
    sims = np.hstack([gap(np.stack([RNG.permutation(free) for _ in range(500)], 1).astype(np.float32)) for _ in range(SHUFFLES // 500 + 1)])[:, :SHUFFLES]
    near_w = np.asarray(M @ near.astype(float)).ravel()
    return pd.DataFrame({"near": near_w, "gap": obs, "mean": sims.mean(1), "lo": np.quantile(sims, .025, axis=1), "hi": np.quantile(sims, .975, axis=1),
                         "p_high": (1 + (sims >= obs[:, None] - 1e-9).sum(1)) / (SHUFFLES + 1), "p_low": (1 + (sims <= obs[:, None] + 1e-9).sum(1)) / (SHUFFLES + 1)}, index=G.columns)


def rank_upgrades(D, base, w, cand):
    """p-median: pick the station that cuts the total distance to a step-free station the most, repeat, then try every swap."""
    def best(d):
        return int(np.argmax([(w * np.maximum(d - D[:, j], 0)).sum() for j in cand]))
    d, picks = base.copy(), []
    for _ in range(PLAN):
        j = cand[best(d)]
        picks.append(j)
        d = np.minimum(d, D[:, j])
    chosen, swapped = list(picks), 0
    improved = True
    while improved:                         # Teitz-Bart exchange, to check the step-by-step answer
        improved = False
        for a in range(PLAN):
            rest = np.minimum(base, D[:, [c for i, c in enumerate(chosen) if i != a]].min(1))
            j = cand[best(rest)]
            if (w * np.minimum(rest, D[:, j])).sum() < (w * np.minimum(rest, D[:, chosen[a]])).sum() - 1e-6:
                chosen[a], improved, swapped = j, True, swapped + 1
    return picks, chosen, swapped


def analyse(con, st, tr):
    pts = population_points(tr)
    P, w = pts[["x", "y"]].values, pts.disabled.values
    XY = np.c_[st.geometry.x, st.geometry.y].round(-1)
    D = np.sqrt(((P[:, None, :] - XY[None]) ** 2).sum(2)).astype(np.float32) / MILE
    free, free0 = (st.access == 2).values, (st.access_then == 2).values
    any_, d1, d0, d2 = D.min(1), D[:, free].min(1), D[:, free0].min(1), D[:, (st.access >= 1).values].min(1)
    T = tr.set_index("tract")
    boro, nta = pts.tract.map(T.boro).values, pts.tract.map(T.nta_name).values

    con.register("points", pd.DataFrame({"tract": pts.tract, "disabled": w, "any_mi": any_, "free_mi": d1}))
    con.register("tracts", pd.DataFrame(tr[["tract", "boro", "nta"]]))
    R = {"borough": con.sql(SQL_BOROUGH).df(), "pts": pts, "XY": XY, "total": w.sum()}
    R["kpi"] = {r: {k: float(w[m].sum()) for k, m in (("any", any_ <= r), ("free", d1 <= r), ("free_then", d0 <= r), ("oneway_ok", d2 <= r))} for r in RADII}
    R["shuffle"] = {}
    for r in RADII:
        A = csr_matrix((D <= r).astype(np.float32))
        city, b, n = (shuffle_test(A, st, w, g) for g in (np.full(len(w), "New York City"), boro, nta))
        n = n[n.near >= 500]                # neighborhoods where a rate means something
        n["q"] = bh(n.p_high.values)
        R["shuffle"][r] = (pd.concat([city, b]), n)
    hot, R["moran"], R["moran_p"] = hot_spots(tr)
    tr["hot"] = tr.tract.isin(hot)
    tr["pov"] = (tr.pov150 / tr["pop"].where(tr["pop"] > 0))
    order = tr[tr["pop"] > 0].sort_values("pov")
    tr["povq"] = np.minimum(order.disabled.cumsum() / order.disabled.sum() * 4, 3.999).astype(int).reindex(tr.index)
    T = tr.set_index("tract")
    H, PQ = pts.tract.map(T.hot).values.astype(bool), pts.tract.map(T.povq).values
    grp = lambda m, r: {"n": float(w[m].sum()), "any": float(w[m & (any_ <= r)].sum() / w[m].sum()), "free": float(w[m & (d1 <= r)].sum() / w[m].sum())}  # noqa: E731
    R["groups"] = {str(r): {"need": [grp(H, r), grp(~H, r)], "poverty": [grp(PQ == q, r) for q in range(4)]} for r in RADII}
    R["povcut"] = tr.groupby("povq").pov.agg(["min", "max"]).values.tolist()

    walk = any_ <= WALK
    cand = np.flatnonzero(st.access != 2).tolist()
    picks, swapped, n_swaps = rank_upgrades(D[walk], d1[walk], w[walk], cand)
    half = np.array([(w * (D[:, j] <= 0.5)).sum() for j in range(len(st))])
    st["near_half"] = half
    simple = sorted(cand, key=lambda j: -half[j])[:PLAN]

    def path(js):
        d, out = d1.copy(), []
        for j in [None, *js]:
            d = d if j is None else np.minimum(d, D[:, j])
            out.append({"miles": float((w * d)[walk].sum() / w[walk].sum()), "saved": float((w * (d1 - d))[walk].sum()), **{f"in{r}": float(w[d <= r].sum()) for r in RADII}})
        return out
    R["plan"] = {"picks": picks, "path": path(picks), "swapped": swapped, "n_swaps": n_swaps, "swap_path": path(swapped)[-1], "simple": simple, "simple_path": path(simple), "n_cand": len(cand)}
    st["solo_saved"] = [float((w * np.maximum(d1 - D[:, j], 0))[walk].sum()) if j in set(cand) else 0 for j in range(len(st))]
    # exact polygon check of the 150 m grid
    buf = gpd.GeoSeries(gpd.points_from_xy(*XY[free].T), crs=UTM).buffer(0.5 * MILE, quad_segs=32).union_all()
    live = tr[tr["pop"] > 0]
    R["exact"] = float((live.intersection(buf).area / live.area * live.disabled).sum() / live.disabled.sum())
    R["extra"] = float((w * (d1 - any_))[any_ <= 0.5].sum() / w[any_ <= 0.5].sum())
    tr["extra"] = tr.tract.map(pd.Series(w * 0 + (d1 - any_)).groupby(pts.tract.values).mean())
    return R


def report(R, Q, st, tr):
    pd.set_option("display.width", 200)
    print(json.dumps(Q, indent=1))
    print("access now", st.access.value_counts().to_dict(), "then", st.access_then.value_counts().to_dict(), "gained", st[(st.access == 2) & (st.access_then != 2)].name.tolist(), "lost", st[(st.access != 2) & (st.access_then == 2)].name.tolist())
    print("disabled", R["total"], "pop", tr["pop"].sum(), "points", len(R["pts"]), "exact share", R["exact"], "extra", R["extra"])
    for r, k in R["kpi"].items():
        print(r, {a: (round(b), round(b / R["total"], 4)) for a, b in k.items()}, "gap", round(k["any"] - k["free"]), round(1 - k["free"] / k["any"], 4))
        b, n = R["shuffle"][r]
        print(b.round(4).to_string())
        print("sig NTAs", (n.q <= .05).sum(), "of", len(n), "raw", (n.p_high <= .05).sum())
        print(n.assign(rate=n.gap / n.near).sort_values("gap", ascending=False).head(14).round(4).to_string())
    print(R["borough"].round(4).to_string())
    print("moran", R["moran"], R["moran_p"], "hot tracts", tr.hot.sum(), tr[tr.hot].boro.value_counts().to_dict())
    print(json.dumps(R["groups"], indent=0), R["povcut"])
    pl = R["plan"]
    for key in ("picks", "simple", "swapped"):
        print(key, [(st.name[j], st.boro[j], st.routes[j], round(st.near_half[j])) for j in pl[key]])
    for key in ("path", "simple_path"):
        print(key, pd.DataFrame(pl[key]).round(3).to_string())
    print("swap", pl["n_swaps"], pl["swap_path"], "cands", pl["n_cand"])


def make_map(tr, tmp: Path):
    """Simplify the tract shapes with mapshaper, so shared borders stay shared."""
    subprocess.run(["npm", "i", "--silent", "--prefix", str(tmp), "mapshaper@0.6"], check=True, capture_output=True)
    g = tr.reset_index(drop=True)[["boro", "geometry"]].copy()
    g["i"] = g.index
    g.to_crs("EPSG:4326").to_file(tmp / "tracts.geojson", driver="GeoJSON")
    subprocess.run([str(tmp / "node_modules/.bin/mapshaper"), str(tmp / "tracts.geojson"), "-simplify", "10%", "keep-shapes", "-rename-layers", "tracts",
                    "-o", "format=topojson", "quantization=12000", str(HERE / "tracts.topo.json")], check=True, capture_output=True)


def publish(R, Q, st, tr, tmp):
    make_map(tr, tmp)
    tr = tr.reset_index(drop=True)
    pts, x0, y0 = R["pts"], R["XY"][:, 0].min() - 20000, R["XY"][:, 1].min() - 20000
    q = lambda a, o: ((a - o) / 10).round().astype(int)  # noqa: E731
    by = {t: np.c_[q(g.x.values, x0), q(g.y.values, y0)].ravel().tolist() for t, g in pts.groupby("tract")}
    names = sorted(tr.nta_name.unique())
    pos = {n: i for i, n in enumerate(names)}
    shuffles = {}
    for r, (b, n) in R["shuffle"].items():
        shuffles[str(r)] = {"area": {k: [round(v.gap / v.near, 4), round(v["mean"] / v.near, 4), round(v.lo / v.near, 4), round(v.hi / v.near, 4), round(v.p_high, 4), round(v.p_low, 4)] for k, v in b.iterrows()},
                            "nta": {pos[k]: [round(v.p_high, 4), round(v.q, 3)] for k, v in n.iterrows()}, "tested": len(n), "worse": int((n.q <= 0.05).sum())}
    pl = R["plan"]
    data = {"origin": [x0, y0], "ntas": names,
            # one row per census tract: id, neighborhood, borough, residents, residents with a disability, hot spot, poverty quarter, grid points
            "tracts": [[t.tract, pos[t.nta_name], t.boro, int(t.pop), int(t.disabled), int(t.hot), None if pd.isna(t.povq) else int(t.povq), by.get(t.tract, [])]
                       for t in tr.rename(columns={"pop": "pop"}).drop(columns="geometry").itertuples(index=False)],
            "stations": [[s.name, s.boro, s.routes, round(s.lon, 5), round(s.lat, 5), int(a), int(b), int(s.access), int(s.access_then)]
                         for s, a, b in zip(st.drop(columns="geometry").itertuples(index=False), q(R["XY"][:, 0], x0), q(R["XY"][:, 1], y0))],
            "plan": [int(j) for j in pl["picks"]], "simple": [int(j) for j in pl["simple"]], "saved": [round(p["saved"]) for p in pl["path"]], "savedSimple": round(pl["simple_path"][-1]["saved"]),
            "shuffle": shuffles, "povcut": R["povcut"]}
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    (HERE / "data.json").write_text(blob)
    out = pd.DataFrame(st.drop(columns=["geometry", "records", "snap"]))
    out["access"], out["access_then"] = (out[c].map({0: "stairs only", 1: "one direction", 2: "step-free"}) for c in ("access", "access_then"))
    out["plan_order"] = out.index.map({j: i + 1 for i, j in enumerate(pl["picks"])}).astype("Int64")
    out = out.rename(columns={"near_half": "disabled_residents_within_half_mile", "solo_saved": "person_miles_saved_if_upgraded_alone", "access_then": "access_march_2024"}).round(5)
    out.sort_values("person_miles_saved_if_upgraded_alone", ascending=False).round({"disabled_residents_within_half_mile": 0, "person_miles_saved_if_upgraded_alone": 0}).to_csv(HERE / "station_report.csv", index=False)
    n = R["shuffle"][0.5][1].reset_index(names="neighborhood")
    n["gap_rate"] = n.gap / n.near
    n.sort_values("gap", ascending=False)[["neighborhood", "near", "gap", "gap_rate", "mean", "lo", "hi", "p_high", "q"]].round(4).to_csv(HERE / "neighborhood_report.csv", index=False)
    html = (HERE / "chart.template.html").read_text()
    (HERE / "chart.html").write_text(html.replace("/*__DATA__*/", blob.replace("</", "<\\/")).replace("/*__TOPO__*/", (HERE / "tracts.topo.json").read_text()))
    k, T = R["kpi"][0.5], R["total"]
    gain, sg = (pl[p][-1]["in0.5"] - pl[p][0]["in0.5"] for p in ("path", "simple_path"))
    META["summary"] = (f"{100 * k['any'] / T:.0f}% of New Yorkers with a disability live within half a mile of a subway station, but only {100 * k['free'] / T:.0f}% live that close to a step-free one, "
                       f"a gap of about {(k['any'] - k['free']) / 1000:.0f},000 people. A shuffle test finds the city is short of elevators more than it has put them in the wrong places, and a location model "
                       f"picks ten stations that would bring about {gain / 1000:.0f},000 more people within reach, against {sg / 1000:.0f},000 for upgrading the ten with the most residents nearby.")
    screenshot()
    (HERE / "meta.json").write_text(json.dumps(META, indent=2, ensure_ascii=False) + "\n")
    rebuild_index()
    print(META["summary"])


def screenshot():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1100, "height": 900}, device_scale_factor=2)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((HERE / "chart.html").as_uri())
        page.wait_for_function("window.__ready === true")
        page.evaluate("window.__finalFrame()")
        page.wait_for_timeout(1800)
        page.locator("#wrap").screenshot(path=str(HERE / "chart.png"))
        Image.open(HERE / "chart.png").convert("RGB").quantize(256, dither=Image.Dither.NONE).save(HERE / "chart.png", optimize=True)     # keeps the folder small
        browser.close()
        if errors:
            raise RuntimeError(f"page errors: {errors}")


META = {
    "day": 31,
    "date": "2026-12-31",
    "title": "The Station Is Close, but There's No Elevator: Where Should New York's Subway Fix That First?",
    "summary": "",
    "dataset": "MTA subway stations with accessibility status, March 2024 and November 2026 + disability counts by census tract (CDC/ATSDR SVI 2022) + NYC 2020 census tracts",
    "chart_type": "GIS access-gap map: tract choropleth + service areas + need hot spots + click-to-upgrade scenario, linked shuffle-test intervals and neighborhood bars (D3 + Plot)",
    "tracks": ["geo", "sql", "stats", "public", "js"],
    "skills": ["JavaScript", "D3", "Observable Plot", "GIS", "geopandas", "map projections (UTM zone 18N)", "spatial joins", "buffers and polygon overlay", "areal interpolation",
               "nearest-facility distance", "service-area gap analysis", "Getis-Ord Gi* hot spots", "Moran's I", "permutation test of facility locations", "false discovery rate (Benjamini-Hochberg)",
               "p-median location model", "Teitz-Bart exchange", "TopoJSON", "map layers", "d3.zoom fly-to", "transitions", "what-if scenario in the browser", "linked views",
               "DuckDB SQL", "CTEs", "GROUPING SETS", "conditional aggregation (FILTER)", "data-quality checks"],
}


def main():
    cache = next((Path(a[8:]) for a in sys.argv if a.startswith("--cache=")), None)
    with tempfile.TemporaryDirectory() as tmp:
        con, st, tr, Q = load(cache or Path(tmp))
        R = analyse(con, st, tr)
        report(R, Q, st, tr)
        if "--stats" not in sys.argv:
            publish(R, Q, st, tr, Path(tmp))


if __name__ == "__main__":
    main()
