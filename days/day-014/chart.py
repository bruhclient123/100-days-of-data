"""Day 014 — Uber in 2014: was it just a Manhattan thing?

4.5 million Uber pickups in New York City, April–September 2014, from the
TLC records FiveThirtyEight obtained with a FOIL request. Every pickup is
binned to a small grid cell and assigned to a borough with the NYC community
district boundaries. The map shows where pickups happen at the hour you pick,
the line chart shows how far from Manhattan Uber reached at each hour of the
day, and the growth chart shows which boroughs took off over the summer.
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt
import numpy as np
import pandas as pd
import requests
from shapely import STRtree, points
from shapely.geometry import shape

import theme  # noqa: F401  (enables the shared dark theme)
from publish import save_day

HERE = Path(__file__).resolve().parent
UBER = "https://raw.githubusercontent.com/fivethirtyeight/uber-tlc-foil-response/master/uber-trip-data/uber-raw-data-{m}14.csv"
MONTHS = ["apr", "may", "jun", "jul", "aug", "sep"]
TOPO = "https://raw.githubusercontent.com/nycehs/NYC_geography/master/CD.topo.json"
CACHE = Path(tempfile.gettempdir()) / "uber2014"

# Grid cells: 0.01° of longitude by 0.0076° of latitude, which is roughly
# square (about 840 m a side) at New York's latitude.
GLON, GLAT = 0.01, 0.0076
BBOX = dict(lat=(40.49, 40.92), lon=(-74.27, -73.69))
# Boxes drawn around the two airports. Pickups inside them are counted as
# "Airports" instead of Queens.
AIRPORTS = [((40.620, 40.665), (-73.830, -73.750)),   # JFK
            ((40.763, 40.786), (-73.888, -73.855))]   # LaGuardia

AREAS = ["Manhattan", "Brooklyn", "Queens", "Bronx", "Airports (JFK, LGA)", "Outside NYC"]
AREA_COLORS = ["#8b7cff", "#22d3ee", "#fbbf24", "#fb7185", "#34d399", "#94a3b8"]
HIGHLIGHT = "#f472b6"


def topo_to_shapes(topo: dict) -> tuple[list, list]:
    """Decode a quantized TopoJSON into shapely polygons (one per district)."""
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)

    def ring(ids):
        out = []
        for i in ids:
            p = arcs[i] if i >= 0 else arcs[~i][::-1]
            out += p if not out else p[1:]
        return out

    shapes, boros = [], []
    for g in topo["objects"]["collection"]["geometries"]:
        if g["type"] == "Polygon":
            gj = {"type": "Polygon", "coordinates": [ring(r) for r in g["arcs"]]}
        else:
            gj = {"type": "MultiPolygon", "coordinates": [[ring(r) for r in poly] for poly in g["arcs"]]}
        shapes.append(shape(gj).buffer(0))
        boros.append(g["properties"]["BOROUGH"])
    return shapes, boros


def download() -> pd.DataFrame:
    CACHE.mkdir(exist_ok=True)
    frames = []
    for m in MONTHS:
        f = CACHE / f"uber-{m}.csv"
        if not f.exists():
            r = requests.get(UBER.format(m=m), timeout=300)
            r.raise_for_status()
            f.write_bytes(r.content)
        d = pd.read_csv(f, usecols=[0, 1, 2])
        d.columns = ["dt", "lat", "lon"]
        frames.append(d)
    d = pd.concat(frames, ignore_index=True)
    d["dt"] = pd.to_datetime(d.dt, format="%m/%d/%Y %H:%M:%S")
    return d


def load():
    topo = requests.get(TOPO, timeout=60).json()
    shapes, boros = topo_to_shapes(topo)
    d = download()

    # Borough of every distinct pickup location (point in district polygon).
    u = d[["lat", "lon"]].drop_duplicates().reset_index(drop=True)
    pi, gi = STRtree(shapes).query(points(u.lon.values, u.lat.values), predicate="within")
    area = np.full(len(u), "Outside NYC", dtype=object)
    area[pi] = np.array(boros)[gi]
    u["area"] = area
    d = d.merge(u, on=["lat", "lon"], how="left")
    for (la, lo) in AIRPORTS:
        d.loc[d.lat.between(*la) & d.lon.between(*lo), "area"] = "Airports (JFK, LGA)"

    d["hour"] = d.dt.dt.hour
    d["daytype"] = np.where(d.dt.dt.dayofweek >= 5, "Weekends", "Weekdays")
    d["month"] = d.dt.dt.month
    d["date"] = d.dt.dt.date
    ndays = d.groupby("daytype").date.nunique()
    return topo, d, ndays


def hour_label(h: int) -> str:
    return {0: "12 AM", 12: "12 PM"}.get(h, f"{h % 12} {'AM' if h < 12 else 'PM'}")


def build_tables(d: pd.DataFrame, ndays: pd.Series):
    # 1) Share of NYC pickups outside Manhattan, by hour and day type.
    nyc = d[d.area != "Outside NYC"]
    hourly = (
        nyc.assign(outer=nyc.area != "Manhattan")
        .groupby(["daytype", "hour"])
        .agg(total=("outer", "size"), outer=("outer", "sum"))
        .reset_index()
    )
    hourly["share"] = hourly.outer / hourly.total
    hourly["per_day"] = (hourly.total / hourly.daytype.map(ndays)).round(0)
    hourly["outer_day"] = (hourly.outer / hourly.daytype.map(ndays)).round(0)
    hourly["label"] = hourly.hour.map(hour_label)

    # 2) Monthly pickups by area, indexed to April = 100.
    monthly = d.groupby(["month", "area"]).size().rename("n").reset_index()
    monthly = monthly[monthly.area.isin(AREAS)]
    base = monthly[monthly.month == 4].set_index("area").n
    monthly["index"] = (monthly.n / monthly.area.map(base) * 100).round(1)
    monthly["date"] = pd.to_datetime(dict(year=2014, month=monthly.month, day=1)).dt.strftime("%Y-%m-%d")

    # 3) Grid cells for the map: average pickups per day, per hour and day type.
    g = d[d.lat.between(*BBOX["lat"]) & d.lon.between(*BBOX["lon"])].copy()
    g["glat"] = ((np.floor(g.lat / GLAT) + 0.5) * GLAT).round(4)
    g["glon"] = ((np.floor(g.lon / GLON) + 0.5) * GLON).round(3)
    totals = g.groupby(["glat", "glon"]).size()
    keep = totals[totals >= 50].index          # drop near-empty cells
    g = g.set_index(["glat", "glon"]).loc[keep].reset_index()
    cells = (
        g.groupby(["glat", "glon"]).area.agg(lambda s: s.value_counts().index[0]).reset_index()
    )
    cells["id"] = np.arange(len(cells))
    grid = g.groupby(["glat", "glon", "daytype", "hour"]).size().rename("n").reset_index()
    grid = grid.merge(cells[["glat", "glon", "id"]], on=["glat", "glon"])
    grid["v"] = (grid.n / grid.daytype.map(ndays)).round(2)
    grid = grid[grid.v >= 0.05]
    grid["d"] = np.where(grid.daytype == "Weekends", 1, 0)   # 0 = weekday, 1 = weekend
    grid = grid[["id", "d", "hour", "v"]]
    return hourly, monthly, cells, grid


def make_chart(topo, hourly, monthly, cells, grid, start_hour=18):
    days = alt.param(name="days", value="Weekdays",
                     bind=alt.binding_radio(options=["Weekdays", "Weekends"], name="Show: "))
    hour = alt.selection_point(name="hr", fields=["hour"], value=[{"hour": start_hour}],
                               on="click", nearest=True, clear=False)
    hover = alt.selection_point(name="hov", fields=["hour", "daytype"], on="pointerover", nearest=True, clear="pointerout")
    area_sel = alt.selection_point(name="area_pick", fields=["area"], bind="legend")
    area_color = alt.Color("area:N", title="Pickup area (click to highlight)",
                           scale=alt.Scale(domain=AREAS, range=AREA_COLORS),
                           legend=alt.Legend(orient="bottom", columns=3, symbolType="stroke", symbolStrokeWidth=3))

    # ---- left: the map ---------------------------------------------------------
    base_map = alt.Chart(
        alt.Data(values=topo, format=alt.DataFormat(feature="collection", type="topojson"))
    ).mark_geoshape(fill="#111827", stroke="#334155", strokeWidth=0.6)

    cell_tips = [
        alt.Tooltip("area:N", title="Area"),
        alt.Tooltip("v:Q", title="Pickups per day this hour", format=",.1f"),
        alt.Tooltip("lat:Q", title="Lat", format=".3f"),
        alt.Tooltip("lon:Q", title="Lon", format=".3f"),
    ]
    squares = (
        alt.Chart(grid)
        .transform_filter("datum.d == (days == 'Weekends' ? 1 : 0)")
        .transform_filter(hour)
        .transform_lookup(lookup="id", from_=alt.LookupData(cells, "id", ["lat", "lon", "area"]))
        .mark_square(size=140, strokeWidth=0)
        .encode(
            longitude="lon:Q",
            latitude="lat:Q",
            color=alt.Color("v:Q", title="Avg. pickups per day in this hour",
                            scale=alt.Scale(type="log", domain=[0.1, 400], clamp=True,
                                            range=["#1e1b4b", "#8b7cff", "#f472b6", "#fbbf24", "#fef3c7"]),
                            legend=alt.Legend(orient="top-left", direction="vertical", gradientLength=140,
                                              format=",~r", values=[0.1, 1, 10, 100, 400], titleLimit=220,
                                              fillColor="#0b0f17cc", padding=6)),
            opacity=alt.condition(area_sel, alt.value(0.95), alt.value(0.12)),
            order="v:Q",
            tooltip=cell_tips,
        )
    )
    nyc_map = (
        alt.layer(base_map, squares)
        .project(type="mercator")
        .properties(width=500, height=560)
    )

    readout = (
        alt.Chart(hourly)
        .transform_filter(hour)
        .transform_filter("datum.daytype == days")
        .transform_calculate(
            txt="datum.label + ' on ' + lower(datum.daytype) + ': ' + format(datum.per_day, ',') + "
                "' NYC pickups a day, ' + format(datum.share, '.0%') + ' of them outside Manhattan'"
        )
        .mark_text(align="left", baseline="middle", fontSize=14, fontWeight=600, color="#e5e7eb")
        .encode(x=alt.value(0), y=alt.value(10), text="txt:N")
        .properties(width=500, height=20)
    )

    # ---- right top: share outside Manhattan by hour ----------------------------
    x_hour = alt.X("hour:Q", title="Hour of pickup", scale=alt.Scale(domain=[0, 23], nice=False),
                   axis=alt.Axis(values=list(range(0, 24, 3)),
                                 labelExpr="datum.value == 0 ? '12 AM' : datum.value == 12 ? '12 PM' : "
                                           "(datum.value % 12) + (datum.value < 12 ? ' AM' : ' PM')"))
    y_share = alt.Y("share:Q", title="Share of NYC pickups outside Manhattan",
                    axis=alt.Axis(format=".0%"), scale=alt.Scale(domain=[0, 0.42]))
    day_color = alt.Color("daytype:N", title=None, scale=alt.Scale(domain=["Weekdays", "Weekends"],
                                                                    range=["#22d3ee", HIGHLIGHT]),
                          legend=alt.Legend(orient="top-left", direction="horizontal", fillColor="#0b0f17"))
    share_tips = [
        alt.Tooltip("daytype:N", title="Days"),
        alt.Tooltip("label:N", title="Hour"),
        alt.Tooltip("share:Q", title="Outside Manhattan", format=".1%"),
        alt.Tooltip("outer_day:Q", title="Outer-borough pickups / day", format=","),
        alt.Tooltip("per_day:Q", title="All NYC pickups / day", format=","),
    ]
    sel_rule = (
        alt.Chart(hourly).transform_filter(hour).transform_filter("datum.daytype == 'Weekdays'")
        .mark_rule(color="#e5e7eb", strokeDash=[3, 3], opacity=0.7).encode(x=x_hour)
    )
    lines = alt.Chart(hourly).mark_line(strokeWidth=2.5, interpolate="monotone").encode(
        x=x_hour, y=y_share, color=day_color,
        opacity=alt.condition("datum.daytype == days", alt.value(1), alt.value(0.4)),
    )
    dots = alt.Chart(hourly).mark_circle(stroke="#0b0f17", strokeWidth=1).encode(
        x=x_hour, y=y_share, color=day_color,
        size=alt.when(hour).then(alt.value(130)).when(hover).then(alt.value(90)).otherwise(alt.value(28)),
        opacity=alt.condition("datum.daytype == days", alt.value(1), alt.value(0.45)),
        tooltip=share_tips,
    ).add_params(hour, hover)
    share = alt.layer(sel_rule, lines, dots).properties(
        width=430, height=235,
        title=alt.Title("How far from Manhattan did Uber reach? Click an hour to map it.",
                        fontSize=13, color=theme.MUTED, fontWeight=500),
    )

    # ---- right bottom: growth by area, April = 100 ------------------------------
    x_month = alt.X("date:T", title=None, axis=alt.Axis(format="%b", tickCount="month"),
                    scale=alt.Scale(padding=6))
    y_idx = alt.Y("index:Q", title="Pickups per month (April 2014 = 100)", scale=alt.Scale(zero=False))
    growth_tips = [
        alt.Tooltip("area:N", title="Area"),
        alt.Tooltip("date:T", title="Month", format="%B %Y"),
        alt.Tooltip("n:Q", title="Pickups", format=","),
        alt.Tooltip("index:Q", title="Index (Apr = 100)", format=".0f"),
    ]
    g_base = alt.Chart(monthly).encode(
        x=x_month, y=y_idx, color=area_color,
        opacity=alt.condition(area_sel, alt.value(1), alt.value(0.15)),
    )
    growth = (
        g_base.mark_line(strokeWidth=2.5, point=alt.OverlayMarkDef(size=36, filled=True)).encode(tooltip=growth_tips)
    ).add_params(area_sel).properties(
        width=430, height=235,
        title=alt.Title("Which areas grew fastest, April to September 2014?",
                        fontSize=13, color=theme.MUTED, fontWeight=500),
    )

    left = alt.vconcat(readout, nyc_map, spacing=6)
    right = alt.vconcat(share, growth, spacing=34).resolve_scale(color="independent")
    chart = (
        alt.hconcat(left, right, spacing=48)
        .add_params(days)
        .resolve_scale(color="independent")
        .properties(
            title=alt.Title(
                "Uber in New York, 2014: Was It Just a Manhattan Thing?",
                subtitle=[
                    "Click an hour on the line chart to redraw the map. Switch weekdays/weekends with the buttons below the chart. "
                    "Click an area in the bottom legend to light it up on the map.",
                    "Data: 4.5 million Uber pickups, April–September 2014 (NYC TLC via FiveThirtyEight's FOIL request). "
                    "Squares are ~840 m grid cells.",
                ],
            )
        )
    )
    return chart


FINDINGS_CSS = """
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
  <style>
    body { background: #0b0f17; color: #e5e7eb; font-family: Inter, ui-sans-serif, system-ui, sans-serif; margin: 0; padding: 16px; }
    #vis { overflow-x: auto; }
    .vega-bindings { color: #e5e7eb; font-size: 14px; padding: 4px 16px 0; }
    .vega-bindings label { margin-right: 6px; }
    .findings { max-width: 860px; padding: 8px 16px 40px; line-height: 1.6; }
    .findings h2 { font-size: 20px; font-weight: 600; margin: 28px 0 6px; }
    .findings p, .findings li { color: #cbd5e1; font-size: 15px; }
    .findings strong { color: #e5e7eb; }
    .findings .note { color: #94a3b8; font-size: 13px; border-top: 1px solid #1e293b; padding-top: 12px; margin-top: 26px; }
  </style>
"""


def add_findings(html_path: Path, findings: str) -> None:
    html = html_path.read_text()
    html = html.replace("</head>", FINDINGS_CSS + "</head>", 1)
    html = html.replace("</body>", findings + "\n</body>", 1)
    html_path.write_text(html)


def facts(d, ndays, hourly, monthly):
    """Every number used in the summary, the page text and the README."""
    nyc = d[d.area != "Outside NYC"]
    f = {"total": len(d), "nyc": len(nyc)}
    f["man_share"] = (nyc.area == "Manhattan").mean()
    by_day = nyc.groupby("daytype").area.apply(lambda a: (a != "Manhattan").mean())
    f["outer_wd"], f["outer_we"] = by_day["Weekdays"], by_day["Weekends"]
    bk = nyc.groupby("daytype").area.apply(lambda a: (a == "Brooklyn").mean())
    f["bk_wd"], f["bk_we"] = bk["Weekdays"], bk["Weekends"]
    h = hourly.set_index(["daytype", "hour"])
    wd, we = h.loc["Weekdays"], h.loc["Weekends"]
    f["wd_min_hour"], f["wd_min"] = wd.share.idxmin(), wd.share.min()
    f["wd_max_hour"], f["wd_max"] = wd.share.idxmax(), wd.share.max()
    f["we_max_hour"], f["we_max"] = we.share.idxmax(), we.share.max()
    f["we_min_hour"], f["we_min"] = we.share.idxmin(), we.share.min()
    f["wd_peak_hour"], f["wd_peak"] = wd.per_day.idxmax(), wd.per_day.max()
    m = monthly.set_index(["month", "area"]).n.unstack()
    f["growth"] = (m.loc[9] / m.loc[4]).sort_values(ascending=False)
    nyc_m = nyc.groupby("month").size()
    f["nyc_growth"] = nyc_m[9] / nyc_m[4]
    f["apr"], f["sep"] = len(d[d.month == 4]), len(d[d.month == 9])
    out_m = nyc.groupby("month").area.apply(lambda a: (a != "Manhattan").mean())
    f["out_apr"], f["out_sep"] = out_m[4], out_m[9]
    f["air_share"] = (nyc.area == "Airports (JFK, LGA)").mean()
    f["si"] = int((d.area == "Staten Island").sum())
    f["outside"] = int((d.area == "Outside NYC").sum())
    f["ndays"] = ndays.to_dict()
    return f


def pct(x):
    return f"{x * 100:.1f}%"


def findings_html(f) -> str:
    g = f["growth"]
    hl = hour_label
    return f"""
<section class="findings">
  <h2>What I found</h2>
  <p>Yes, mostly. Of the {f['nyc']:,} pickups inside New York City from April to September 2014, <strong>{pct(f['man_share'])}</strong> were in Manhattan.
  But how Manhattan-heavy Uber was depended a lot on when you looked.</p>
  <p><strong>Weekends and the small hours reached further.</strong> On weekdays {pct(f['outer_wd'])} of NYC pickups were outside Manhattan, against {pct(f['outer_we'])} on weekends.
  Brooklyn alone went from {pct(f['bk_wd'])} to {pct(f['bk_we'])}. The weekday low was at {hl(f['wd_min_hour'])} ({pct(f['wd_min'])}), in the evening rush,
  which was also the busiest weekday hour ({f['wd_peak']:,.0f} pickups a day at {hl(f['wd_peak_hour'])}). The weekday high was {pct(f['wd_max'])} at {hl(f['wd_max_hour'])}.
  On weekends it peaked at {pct(f['we_max'])} at {hl(f['we_max_hour'])}.</p>
  <p><strong>The outer boroughs were growing faster.</strong> NYC pickups grew {f['nyc_growth']:.2f}× from April to September. Manhattan grew {g['Manhattan']:.2f}×,
  Brooklyn {g['Brooklyn']:.2f}×, the Bronx {g['Bronx']:.2f}× and Queens (outside the airports) {g['Queens']:.2f}×.
  The share of NYC pickups outside Manhattan went from {pct(f['out_apr'])} in April to {pct(f['out_sep'])} in September.</p>
  <p class="note">Pickups are assigned to a borough with the NYC community district boundaries. Pickups in boxes drawn around JFK and LaGuardia are counted as "Airports"
  ({pct(f['air_share'])} of NYC pickups). {f['outside']:,} pickups fell outside every district (New Jersey, Long Island, Westchester, or on piers and shorelines just
  outside the boundary lines) and are left out of the NYC shares. Staten Island had only {f['si']:,}, so it is left off the growth chart.
  The data has pickup times and locations only, not drop-offs or fares.</p>
</section>"""


meta = {
    "day": 14,
    "date": "2026-12-16",
    "title": "Uber in New York, 2014: Was It Just a Manhattan Thing?",
    "summary": "",
    "dataset": "4.5 million Uber pickups in NYC, April–September 2014 (NYC TLC via FiveThirtyEight, fivethirtyeight/uber-tlc-foil-response) + NYC community district TopoJSON (nycehs/NYC_geography)",
    "chart_type": "Gridded pickup map (lon/lat squares on TopoJSON) + linked hourly share lines + indexed growth lines",
    "tracks": ["public", "geo", "sql"],
    "skills": [
        "longitude/latitude encoding",
        "binned point map on geoshape basemap",
        "log color scale",
        "point-in-polygon (shapely)",
        "click selection drives a map filter",
        "radio parameter in filter expressions",
        "legend-bound selection across views",
        "transform_lookup",
        "indexed growth lines",
        "text readout from a selection",
    ],
}


if __name__ == "__main__":
    topo, d, ndays = load()
    hourly, monthly, cells, grid = build_tables(d, ndays)
    cells = cells.rename(columns={"glat": "lat", "glon": "lon"})
    (HERE / "CD.topo.json").write_text(json.dumps(topo))
    grid.to_csv(HERE / "data.csv", index=False)
    cells.to_csv(HERE / "cells.csv", index=False)
    hourly.to_csv(HERE / "hourly.csv", index=False)
    monthly.to_csv(HERE / "monthly.csv", index=False)

    f = facts(d, ndays, hourly, monthly)
    meta["summary"] = (
        f"{f['total'] / 1e6:.1f} million Uber pickups from 2014 on a map of NYC. {pct(f['man_share'])} of NYC pickups were in Manhattan, "
        f"but the outer-borough share rose from {pct(f['outer_wd'])} on weekdays to {pct(f['outer_we'])} on weekends, and from April to September "
        f"Brooklyn grew {f['growth']['Brooklyn']:.2f}× and Queens {f['growth']['Queens']:.2f}× while Manhattan grew {f['growth']['Manhattan']:.2f}×."
    )
    chart = make_chart(topo, hourly, monthly, cells, grid)
    save_day(chart, __file__, meta)
    from PIL import Image
    png = HERE / "chart.png"
    Image.open(png).convert("RGB").quantize(256, method=Image.Quantize.MEDIANCUT).save(png, optimize=True)
    add_findings(HERE / "chart.html", findings_html(f))
    import pprint
    pprint.pprint({k: v for k, v in f.items()})
    print(meta["summary"])
    print(len(grid), "grid rows,", len(cells), "cells")
    print("Saved day 014")
