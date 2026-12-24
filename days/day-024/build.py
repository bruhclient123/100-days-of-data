"""Day 024 — Where should New York State put its next 10 fast-charging sites?

A GIS site-selection study. geopandas puts fast chargers, ZIP-code areas and
population on one projected map, buffers and nearest-neighbour searches measure
who lives near a charger, and a maximum-coverage model picks ten new sites from
places that already have slower public chargers. DuckDB SQL cleans the station
list and builds the county report; chart.template.html draws it with D3 and Plot.

    python days/day-024/build.py            # full build
    python days/day-024/build.py --stats    # print the numbers only
"""
import json
import sqlite3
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
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix, csr_matrix, hstack, identity
from scipy.spatial import cKDTree

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
RAW = "https://raw.githubusercontent.com"
SOURCES = {
    "stations.csv": f"{RAW}/rfordatascience/tidytuesday/main/data/2022/2022-03-01/stations.csv",
    "zcta.json": f"{RAW}/OpenDataDE/State-zip-code-GeoJSON/master/ny_new_york_zip_codes_geo.min.json",
    "zip.sqlite": "https://github.com/MacHu-GWU/uszipcode-project/releases/download/1.0.1.db/simple_db.sqlite",
}
UTM = "EPSG:32618"          # metres, UTM zone 18N: distances and areas are measured here, never in degrees
MILE = 1609.344
GRID = 1000                 # metres between population points
RADII = [5, 10, 20]         # miles
SUPPLY = ["any", "all"]     # any = plugs that fit most makes (CCS / CHAdeMO), all = Tesla-only sites too
NEW = 10

SQL_STATIONS = """
CREATE TABLE stations AS
WITH ev AS (
  SELECT ID AS id, trim(STATION_NAME) AS name, trim(CITY) AS city, STATE AS state, LATITUDE AS lat, LONGITUDE AS lon,
         coalesce(EV_DC_FAST_COUNT, 0) AS fast_ports, EV_LEVEL2_EVSE_NUM AS level2_ports, EV_NETWORK AS network,
         regexp_matches(coalesce(EV_CONNECTOR_TYPES, ''), 'J1772COMBO|CHADEMO') AS open_plug,
         row_number() OVER (PARTITION BY round(LATITUDE, 4), round(LONGITUDE, 4), coalesce(EV_DC_FAST_COUNT, 0) > 0,
                                         regexp_matches(coalesce(EV_CONNECTOR_TYPES, ''), 'J1772COMBO|CHADEMO')
                            ORDER BY EV_DC_FAST_COUNT DESC NULLS LAST, ID) AS copy_no,
         sum(coalesce(EV_DC_FAST_COUNT, 0)) OVER (PARTITION BY round(LATITUDE, 4), round(LONGITUDE, 4), coalesce(EV_DC_FAST_COUNT, 0) > 0,
                                         regexp_matches(coalesce(EV_CONNECTOR_TYPES, ''), 'J1772COMBO|CHADEMO')) AS site_ports
  FROM raw
  WHERE FUEL_TYPE_CODE = 'ELEC' AND ACCESS_CODE = 'public' AND STATUS_CODE = 'E'
    AND LONGITUDE BETWEEN -81 AND -70.5 AND LATITUDE BETWEEN 39 AND 46
)
SELECT * EXCLUDE (copy_no), CASE WHEN fast_ports > 0 THEN 'fast' ELSE 'level2' END AS kind
FROM ev WHERE copy_no = 1 ORDER BY id
"""

SQL_COUNTY = """
WITH reach AS (
  SELECT county, zip, pop, miles, income,
         CASE WHEN miles <= 5 THEN 1 ELSE 0 END AS w5, CASE WHEN miles <= 10 THEN 1 ELSE 0 END AS w10, CASE WHEN miles <= 20 THEN 1 ELSE 0 END AS w20
  FROM people JOIN zips USING (zip)
)
SELECT county, sum(pop) AS pop, sum(pop * w5) / sum(pop) AS s5, sum(pop * w10) / sum(pop) AS s10, sum(pop * w20) / sum(pop) AS s20,
       sum(pop * (1 - w10)) AS uncovered10, sum(pop * miles) / sum(pop) AS avg_miles,
       rank() OVER (ORDER BY sum(pop * (1 - w10)) DESC) AS gap_rank
FROM reach GROUP BY county ORDER BY gap_rank
"""


def load(tmp: Path):
    for name, url in SOURCES.items():
        urllib.request.urlretrieve(url, tmp / name)
    con = duckdb.connect()
    con.execute("CREATE TABLE raw AS SELECT * FROM read_csv(?, header = true, sample_size = -1)", [str(tmp / "stations.csv")])
    con.execute(SQL_STATIONS)
    zips = pd.read_sql("SELECT zipcode AS zip, major_city AS city, county, population AS pop, median_household_income AS income, "
                       "land_area_in_sqmi AS sqmi FROM simple_zipcode WHERE state = 'NY'", sqlite3.connect(tmp / "zip.sqlite"))
    areas = gpd.read_file(tmp / "zcta.json")[["ZCTA5CE10", "geometry"]].rename(columns={"ZCTA5CE10": "zip"}).merge(zips, on="zip", how="left")
    areas["no_population_record"] = areas["pop"].isna()
    areas["pop"] = areas["pop"].fillna(0)
    areas["county"] = areas.county.str.replace(" County", "", regex=False)
    st = con.sql("SELECT * FROM stations").df()
    st = gpd.GeoDataFrame(st, geometry=gpd.points_from_xy(st.lon, st.lat), crs="EPSG:4326").to_crs(UTM)
    return con, areas.to_crs(UTM), st


def population_points(areas: gpd.GeoDataFrame) -> pd.DataFrame:
    """Spread each ZIP code's residents evenly over a 1 km grid inside its boundary (areal interpolation)."""
    x0, y0, x1, y1 = areas.total_bounds
    X, Y = np.meshgrid(np.arange(x0 + GRID / 2, x1, GRID), np.arange(y0 + GRID / 2, y1, GRID))
    grid = gpd.GeoDataFrame(geometry=gpd.points_from_xy(X.ravel(), Y.ravel()), crs=UTM)
    live = areas[areas["pop"] > 0]
    pts = gpd.sjoin(grid, live[["zip", "geometry"]], predicate="within")[["zip", "geometry"]]
    pts = pts[~pts.index.duplicated()]
    small = live[~live.zip.isin(pts.zip)]          # areas smaller than the grid get one point inside them
    pts = pd.concat([pts, gpd.GeoDataFrame({"zip": small.zip}, geometry=small.representative_point(), crs=UTM)], ignore_index=True)
    n = pts.groupby("zip").zip.transform("size")
    pts["pop"] = pts.zip.map(live.set_index("zip")["pop"]) / n
    return pd.DataFrame({"zip": pts.zip, "x": pts.geometry.x, "y": pts.geometry.y, "pop": pts["pop"]})


def greedy(A: csr_matrix, w: np.ndarray, k: int) -> list[int]:
    """Pick the site that newly reaches the most people, mark them reached, repeat."""
    left, picks = w.copy(), []
    for _ in range(k):
        j = int((A.T @ left).argmax())
        picks.append(j)
        left[A[:, [j]].nonzero()[0]] = 0
    return picks


def best_possible(A: csr_matrix, w: np.ndarray, k: int) -> tuple[float, float]:
    """The same problem solved as an integer program: the most people any k sites can reach, and the solver's upper bound."""
    n = np.asarray(A.sum(1)).ravel() > 0
    B, v = A[n], w[n]
    key = np.array([hash(tuple(B.indices[B.indptr[i]:B.indptr[i + 1]])) for i in range(B.shape[0])])
    _, first, inv = np.unique(key, return_index=True, return_inverse=True)    # people reached by the same sites are one row
    v, B = np.bincount(inv, v), B[first]
    m, s = B.shape
    # maximise sum(v*y), y_i <= sum of chosen sites that reach i, at most k sites
    M = hstack([B, -identity(m)]).tocsr()
    c = -np.r_[np.zeros(s), v / v.sum()]
    cons = [LinearConstraint(M, 0, np.inf), LinearConstraint(csr_matrix(np.r_[np.ones(s), np.zeros(m)]), 0, k)]
    r = milp(c, constraints=cons, bounds=Bounds(0, 1), integrality=np.r_[np.ones(s), np.zeros(m)], options={"time_limit": 240, "mip_rel_gap": 1e-4})
    return -r.fun * v.sum(), -r.mip_dual_bound * v.sum()


def analyse(con, areas, st, exact=True):
    counties = areas.dissolve("county")
    state = areas.union_all()
    pts = population_points(areas)
    P, w, total = pts[["x", "y"]].values, pts["pop"].values, pts["pop"].sum()
    XY = np.c_[st.geometry.x, st.geometry.y]
    # chargers across the state line count too, so towns near the border aren't called gaps by mistake
    st["in_ny"] = st.state.eq("NY") & st.within(state.buffer(2000))
    near = st.distance(state) <= 35 * MILE
    fast = {"all": (st.kind.eq("fast") & near).values, "any": (st.kind.eq("fast") & st.open_plug & near).values}
    any_fast = cKDTree(XY[fast["all"]])
    # candidates: public Level 2 sites in New York that aren't within half a mile of a fast charger, thinned to one per ~1 km
    cand = st[st.kind.eq("level2") & st.in_ny].copy()
    cand = cand[any_fast.query(np.c_[cand.geometry.x, cand.geometry.y])[0] > 0.5 * MILE]
    cand = cand.sort_values(["level2_ports", "id"], ascending=[False, True])
    cand = cand[~pd.Series(list(zip((cand.geometry.x // 1000), (cand.geometry.y // 1000))), index=cand.index).duplicated()].reset_index(drop=True)
    C = np.c_[cand.geometry.x, cand.geometry.y]
    cz = gpd.sjoin(cand[["id", "geometry"]], areas[["zip", "geometry"]], predicate="within").drop_duplicates("id").set_index("id").zip
    cand["zip"] = cand.id.map(cz)
    cand["county"] = cand.zip.map(areas.set_index("zip").county)

    out, dist = {}, {}
    ptree, ctree = cKDTree(P), cKDTree(C)
    county_of = pts.zip.map(areas.set_index("zip").county).values
    for s in SUPPLY:
        d0 = cKDTree(XY[fast[s]]).query(P)[0] / MILE
        dist[s] = d0
        for r in RADII:
            left = np.where(d0 <= r, 0, w)
            hits = ctree.query_ball_tree(ptree, r * MILE)
            rows = np.concatenate([np.array(h, int) for h in hits])
            cols = np.repeat(np.arange(len(C)), [len(h) for h in hits])
            A = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(len(P), len(C))).tocsr()
            picks = greedy(A, left, NEW)
            # simple plan to beat: the 10 most populated ZIP codes with a candidate and no fast charger within r of its site
            c = cand.assign(j=np.arange(len(cand)), pop=cand.zip.map(areas.set_index("zip")["pop"]),
                            gap=cKDTree(XY[fast[s]]).query(C)[0] / MILE)
            simple = c.dropna(subset=["zip"]).query("gap > @r").sort_values(["pop", "level2_ports", "id"], ascending=[False, False, True]).drop_duplicates("zip").j.head(NEW).tolist()

            def path(js):
                lv, seq = left.copy(), [float(w.sum() - left.sum())]
                cty = [pd.Series(lv).groupby(county_of).sum()]
                for j in js:
                    lv[A[:, [j]].nonzero()[0]] = 0
                    seq.append(float(w.sum() - lv.sum()))
                    cty.append(pd.Series(lv).groupby(county_of).sum())
                return seq, cty

            g, gc = path(picks)
            b, _ = path(simple)
            res = {"picks": picks, "simple": simple, "reach": g, "reach_simple": b, "county": gc}
            if exact:
                sub = np.flatnonzero(left > 0)
                res["best"], res["bound"] = best_possible(A[sub], left[sub], NEW)
            out[s, r] = res
    # check the 1 km grid against an exact polygon overlay
    near10 = gpd.GeoSeries(st.geometry[fast["any"]]).buffer(10 * MILE, quad_segs=32).union_all()
    live = areas[areas["pop"] > 0]
    exact_share = float((live.intersection(near10).area / live.area * live["pop"]).sum() / total)

    people = pts.assign(miles=dist["any"], miles_all=dist["all"])[["zip", "pop", "miles", "miles_all"]]
    zips = pd.DataFrame(areas.drop(columns="geometry"))
    con.register("people", people)
    con.register("zips", zips[["zip", "county", "income"]])
    county = con.sql(SQL_COUNTY).df()
    z = people.assign(wm=people["pop"] * people.miles, wa=people["pop"] * people.miles_all, c10=people["pop"] * (people.miles <= 10)).groupby("zip")[["pop", "wm", "wa", "c10"]].sum()
    zips["miles"], zips["miles_all"], zips["c10"] = zips.zip.map(z.wm / z["pop"]), zips.zip.map(z.wa / z["pop"]), zips.zip.map(z.c10 / z["pop"])
    zips["density"] = zips["pop"] / zips.sqmi
    return dict(pts=pts, total=total, fast=fast, cand=cand, out=out, county=county, zips=zips, exact_share=exact_share, people=people, counties=counties)


def quality(con, areas, st):
    q = lambda s: con.execute(s).fetchone()[0]  # noqa: E731
    ny = "FUEL_TYPE_CODE = 'ELEC' AND STATE = 'NY'"
    return {"raw": q("SELECT count(*) FROM raw"), "ny_ev": q(f"SELECT count(*) FROM raw WHERE {ny}"),
            "ny_private_or_closed": q(f"SELECT count(*) FROM raw WHERE {ny} AND NOT (ACCESS_CODE = 'public' AND STATUS_CODE = 'E')"),
            "ny_bad_coords": q(f"SELECT count(*) FROM raw WHERE {ny} AND NOT (LONGITUDE BETWEEN -81 AND -70.5 AND LATITUDE BETWEEN 39 AND 46)"),
            "duplicate_ids": q("SELECT count(*) - count(DISTINCT ID) FROM raw"),
            "ny_sites": int((st.state == "NY").sum()), "ny_outside_boundary": int(((st.state == "NY") & ~st.in_ny).sum()),
            "last_update": str(q("SELECT max(DATE_LAST_CONFIRMED) FROM raw")),
            "zcta": len(areas), "zcta_no_pop": int(areas.no_population_record.sum()), "invalid_shapes": int((~areas.is_valid).sum()), "population": float(areas["pop"].sum())}


def main():
    with tempfile.TemporaryDirectory() as tmp:
        con, areas, st = load(Path(tmp))
        R = analyse(con, areas, st)
        Q = quality(con, areas, st)
        report(R, Q, st)
        if "--stats" not in sys.argv:
            publish(R, Q, st, areas, Path(tmp))


def report(R, Q, st):
    print(json.dumps(Q, indent=1))
    ny = st[st.in_ny & st.kind.eq("fast")]
    print("NY fast sites", len(ny), "ports", ny.site_ports.sum(), "| open plug", ny.open_plug.sum(), ny.site_ports[ny.open_plug].sum(), "| supply any/all incl. border", R["fast"]["any"].sum(), R["fast"]["all"].sum())
    print("candidates", len(R["cand"]), "points", len(R["pts"]), "exact 10-mile share", R["exact_share"])
    for (s, r), o in R["out"].items():
        T = R["total"]
        print(s, r, "now %.4f" % (o["reach"][0] / T), "greedy %.4f" % (o["reach"][-1] / T), "simple %.4f" % (o["reach_simple"][-1] / T), "gain", round(o["reach"][-1] - o["reach"][0]), round(o["reach_simple"][-1] - o["reach_simple"][0]),
              "best", round(o.get("best", 0)), "bound", round(o.get("bound", 0)))
        c = R["cand"].loc[o["picks"]]
        print("   ", [f"{a} ({b}) +{round(o['reach'][i + 1] - o['reach'][i]):,}" for i, (a, b) in enumerate(zip(c.city, c.county))])
        print("    simple", list(R["cand"].loc[o["simple"]].city))
    print(R["county"].head(12).to_string())
    z = R["zips"].query("pop > 0").copy()
    for col, lab in (("density", "density"), ("income", "income")):
        d = z.dropna(subset=[col]).sort_values(col)
        d["q"] = np.minimum((d["pop"].cumsum() / d["pop"].sum() * 4).astype(int), 3)
        print(lab, d.groupby("q").apply(lambda g: pd.Series({"min": g[col].min(), "max": g[col].max(), "pop": g["pop"].sum(), "within10": (g.c10 * g["pop"]).sum() / g["pop"].sum(), "miles": (g.miles * g["pop"]).sum() / g["pop"].sum()}), include_groups=False))


def groups(R):
    """Share of residents within reach today, by quarter of the population ordered by density and by income."""
    pts, z, out = R["people"], R["zips"].query("pop > 0"), {}
    for col in ("density", "income"):
        d = z.dropna(subset=[col]).sort_values(col)
        d["q"] = np.minimum((d["pop"].cumsum() / d["pop"].sum() * 4).astype(int), 3)
        p = pts.merge(d[["zip", "q"]], on="zip")
        out[col] = {"range": d.groupby("q")[col].agg(["min", "max"]).values.tolist(), "share": {
            f"{s}{r}": [float(g["pop"][g[m] <= r].sum() / g["pop"].sum()) for _, g in p.groupby("q")]
            for s, m in (("any", "miles"), ("all", "miles_all")) for r in RADII}}
    return out


def make_map(areas, zips, tmp: Path):
    """Simplify the ZIP-code shapes with mapshaper (shared borders stay shared) and add county lines."""
    subprocess.run(["npm", "i", "--silent", "--prefix", str(tmp), "mapshaper@0.6", "us-atlas@3", "topojson-client@3"], check=True, capture_output=True)
    ms = str(tmp / "node_modules/.bin/mapshaper")
    a = areas[["zip", "geometry"]].merge(zips[["zip", "city", "county", "pop", "miles", "miles_all"]], on="zip").to_crs("EPSG:4326")
    a[["miles", "miles_all"]] = a[["miles", "miles_all"]].round(1)
    a["pop"] = a["pop"].astype(int)
    a.rename(columns={"miles": "m_any", "miles_all": "m_all"}).to_file(tmp / "zips.geojson", driver="GeoJSON")
    subprocess.run([str(tmp / "node_modules/.bin/topo2geo"), f"counties={tmp / 'c.geojson'}"], stdin=open(tmp / "node_modules/us-atlas/counties-10m.json"), check=True)
    us = json.loads((tmp / "c.geojson").read_text())
    us["features"] = [f for f in us["features"] if str(f["id"]).startswith("36") and len(str(f["id"])) == 5]     # New York is FIPS state 36
    assert len(us["features"]) == 62
    (tmp / "counties.geojson").write_text(json.dumps(us))
    subprocess.run([ms, str(tmp / "zips.geojson"), "-simplify", "3%", "keep-shapes", "-o", str(tmp / "zips_s.geojson")], check=True, capture_output=True)
    subprocess.run([ms, "-i", str(tmp / "zips_s.geojson"), str(tmp / "counties.geojson"), "combine-files", "-rename-layers", "zips,counties", "-o", "format=topojson", "quantization=20000", str(HERE / "ny.topo.json")],
                   check=True, capture_output=True)


def publish(R, Q, st, areas, tmp):
    make_map(areas, R["zips"], tmp)
    show = st[R["fast"]["all"]]
    names = sorted(R["out"]["any", 10]["county"][0].index)
    sc = {}
    for (s, r), o in R["out"].items():
        sc[f"{s}{r}"] = {"picks": o["picks"], "simple": o["simple"], "reach": [round(v) for v in o["reach"]], "reachSimple": [round(v) for v in o["reach_simple"]],
                         "best": round(o["reach"][0] + o["best"]), "county": [[round(float(c.get(n, 0))) for n in names] for c in o["county"]]}
    cpop = R["zips"].groupby("county")["pop"].sum()
    ny = show[show.in_ny]
    data = {"total": round(R["total"]), "counties": names, "countyPop": [round(float(cpop[n])) for n in names], "scenarios": sc, "groups": groups(R),
            "stations": [[round(a.lon, 4), round(a.lat, 4), a.name, a.city, a.state, int(a.site_ports), int(a.open_plug), a.network, int(a.in_ny)]
                         for a in show.drop(columns="geometry").itertuples(index=False)],
            "cand": [[round(a.lon, 4), round(a.lat, 4), a.city, a.county, a.name, a.zip] for a in R["cand"].drop(columns="geometry").itertuples(index=False)],
            "ny": {"sites": len(ny), "open": int(ny.open_plug.sum())}}
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    (HERE / "data.json").write_text(blob)
    R["county"].round(4).to_csv(HERE / "county_report.csv", index=False)
    o = R["out"]["any", 10]
    c = R["cand"].loc[o["picks"], ["city", "county", "zip", "name", "lat", "lon", "level2_ports"]].copy()
    c.insert(0, "order", range(1, NEW + 1))
    c["people_newly_within_10_miles"] = np.diff(o["reach"]).round().astype(int)
    c.to_csv(HERE / "recommended_sites.csv", index=False)
    html = (HERE / "chart.template.html").read_text()
    (HERE / "chart.html").write_text(html.replace("/*__DATA__*/", blob.replace("</", "<\\/")).replace("/*__TOPO__*/", (HERE / "ny.topo.json").read_text()))
    screenshot()
    T, gain, sg = R["total"], o["reach"][-1] - o["reach"][0], o["reach_simple"][-1] - o["reach_simple"][0]
    META["summary"] = (f"{100 * o['reach'][0] / T:.0f}% of New Yorkers lived within 10 miles of a public fast charger that fits most cars in January 2022, which leaves "
                       f"{(T - o['reach'][0]) / 1e6:.1f} million people outside. A site-selection model picks ten new locations that would bring in about {gain / 1000:.0f},000 more, "
                       f"{100 * (gain / sg - 1):.0f}% more than simply choosing the most populated ZIP codes without one.")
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
        browser.close()
        if errors:
            raise RuntimeError(f"page errors: {errors}")


META = {
    "day": 24,
    "date": "2026-12-24",
    "title": "Where Should New York State Put Its Next 10 Fast-Charging Sites?",
    "summary": "",
    "dataset": "US alternative fuel stations, January 2022 (US DOE via TidyTuesday) + New York ZIP-code boundaries and population",
    "chart_type": "GIS site-selection map: distance choropleth + buffers + animated site rollout, linked coverage curve and county bars (D3 + Plot)",
    "tracks": ["geo", "sql", "public", "js"],
    "skills": ["JavaScript", "D3", "Observable Plot", "GIS", "geopandas", "map projections (UTM zone 18N)", "spatial joins", "buffers and polygon overlay", "areal interpolation",
               "nearest-neighbor search (k-d tree)", "maximum coverage location problem", "integer programming (HiGHS)", "greedy optimization", "TopoJSON", "choropleth",
               "map layers", "d3.zoom fly-to", "transitions", "play/scrub controls", "linked views", "DuckDB SQL", "CTEs", "window functions (ROW_NUMBER, RANK)", "data-quality checks"],
}


if __name__ == "__main__":
    main()
