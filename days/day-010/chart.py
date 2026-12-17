"""Day 010 — NYC's air got cleaner everywhere. Did the dirtiest neighborhoods catch up?

Street-level air pollution modelled by the NYC Community Air Survey for all 59
community districts, 2009–2025. A dumbbell chart compares each district's 2009
level with the year on the slider, a map shows the % drop, and a trend panel
draws every district's line. Pick a pollutant from the dropdown, drag the year
slider, and click a district (in any panel) to follow it everywhere.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt
import pandas as pd
import requests

import theme  # noqa: F401  (enables the shared dark theme)
from publish import save_day

HERE = Path(__file__).resolve().parent
EHDP = "https://raw.githubusercontent.com/nychealth/EHDP-data/production/indicators"
TOPO = "https://raw.githubusercontent.com/nycehs/NYC_geography/master/CD.topo.json"
START, END = 2009, 2025

# (indicator id, annual-mean measure id, short name, label for the dropdown, unit)
POLLUTANTS = [
    (2023, 1425, "PM2.5", "Fine particles (PM2.5, µg/m³)", "µg/m³"),
    (2025, 1431, "NO2", "Nitrogen dioxide (NO2, ppb)", "ppb"),
    (2024, 1428, "Black carbon", "Black carbon (soot, absorbance units)", "abs. units"),
    (2028, 1436, "NO", "Nitric oxide (NO, ppb)", "ppb"),
]
BOROUGHS = ["Manhattan", "Bronx", "Brooklyn", "Queens", "Staten Island"]
BORO_COLORS = [theme.PALETTE[0], theme.PALETTE[5], theme.PALETTE[1], theme.PALETTE[4], theme.PALETTE[3]]


def get_json(url: str):
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return r.json()


def load() -> tuple[pd.DataFrame, dict]:
    """Download annual means for four pollutants at community-district and citywide level."""
    periods = pd.DataFrame(get_json(f"{EHDP}/metadata/TimePeriods.json"))[["TimePeriodID", "TimePeriod", "TimeType"]]
    topo = get_json(TOPO)
    names = {g["properties"]["GEOCODE"]: g["properties"] for g in topo["objects"]["collection"]["geometries"]}

    frames = []
    for ind, measure, short, label, unit in POLLUTANTS:
        d = pd.DataFrame(get_json(f"{EHDP}/data/{ind}.json"))
        d = d[(d.MeasureID == measure) & d.GeoType.isin(["CD", "Citywide"])].merge(periods, on="TimePeriodID")
        d = d[d.TimeType == "year"].copy()
        d["year"] = d.TimePeriod.astype(int)
        d["pollutant"], d["unit"] = short, unit
        frames.append(d)
    d = pd.concat(frames)
    d = d[d.year.between(START, END)]
    d["geo"] = d.GeoID.where(d.GeoType == "CD", 0).astype(int)
    d["name"] = d.geo.map(lambda g: names[g]["GEONAME"] if g else "Citywide")
    d["borough"] = d.geo.map(lambda g: names[g]["BOROUGH"] if g else "Citywide")
    out = d[["pollutant", "unit", "geo", "name", "borough", "year", "Value"]].rename(columns={"Value": "value"})
    out = out.sort_values(["pollutant", "geo", "year"]).reset_index(drop=True)
    out.to_csv(HERE / "data.csv", index=False)
    (HERE / "CD.topo.json").write_text(json.dumps(topo, separators=(",", ":")))
    return out, topo


df, topo = load()
cds = df[df.geo > 0]
city = df[df.geo == 0]

pollutant = alt.param(
    name="pol", value="PM2.5",
    bind=alt.binding_select(options=[p[2] for p in POLLUTANTS], labels=[p[3] for p in POLLUTANTS], name="Pollutant  "),
)
year = alt.param(name="yr", value=END, bind=alt.binding_range(min=START + 1, max=END, step=1, name="Compare 2009 with  "))
pick = alt.selection_point(fields=["geo"], on="click", clear="dblclick", empty=False, value=[{"geo": 107}])

boro_color = alt.Color("borough:N", title="Borough", scale=alt.Scale(domain=BOROUGHS, range=BORO_COLORS),
                       legend=alt.Legend(orient="top", direction="horizontal", symbolType="circle", title=None))

# One row per district for the chosen pollutant: 2009 value ("start") and slider-year value ("end").
pairs = (
    alt.Chart(cds)
    .transform_filter("datum.pollutant == pol")
    .transform_filter(f"datum.year == {START} || datum.year == yr")
    .transform_calculate(kind=f"datum.year == {START} ? 'start' : 'end'")
    .transform_pivot("kind", value="value", groupby=["geo", "name", "borough", "unit"])
    .transform_calculate(drop="datum.start - datum.end", pct="datum.end / datum.start - 1")
)
tips = [
    alt.Tooltip("name:N", title="District"),
    alt.Tooltip("borough:N", title="Borough"),
    alt.Tooltip("start:Q", title="2009", format=".2f"),
    alt.Tooltip("end:Q", title="Selected year", format=".2f"),
    alt.Tooltip("unit:N", title="Unit"),
    alt.Tooltip("drop:Q", title="Drop (absolute)", format=".2f"),
    alt.Tooltip("pct:Q", title="Change", format="+.0%"),
]

# Left: dumbbells, sorted by how polluted each district was in 2009.
y_cd = alt.Y("name:N", title=None, sort=alt.EncodingSortField("start", op="max", order="descending"),
             axis=alt.Axis(labelFontSize=9.5, labelLimit=190, ticks=False, domain=False, grid=False))
x_val = alt.X("v:Q", title="Annual mean, unit as in the dropdown (hollow = 2009, solid = selected year)", scale=alt.Scale(zero=True))
bar = pairs.mark_rule(strokeWidth=2).encode(
    y=y_cd, x=alt.X("start:Q", title="Annual mean, unit as in the dropdown (hollow = 2009, solid = selected year)"), x2="end:Q",
    color=alt.condition(pick, alt.value(theme.TEXT), alt.value("#334155")),
)
dot_start = pairs.transform_calculate(v="datum.start").mark_point(filled=False, size=34, strokeWidth=1.4, color=theme.MUTED).encode(
    y=y_cd, x=x_val, tooltip=tips)
dot_end = pairs.transform_calculate(v="datum.end").mark_circle(size=60, stroke=theme.BG, strokeWidth=0.8).encode(
    y=y_cd, x=x_val, color=boro_color, tooltip=tips,
    size=alt.condition(pick, alt.value(150), alt.value(60)),
)
left = alt.layer(bar, dot_start, dot_end).add_params(pick).properties(
    width=330, height=59 * 12.5,
    title=alt.Title("Every district, 2009 → selected year (sorted by 2009 level)", fontSize=13, color=theme.MUTED, fontWeight=500),
)

# Top right: map of the % drop, with parks/airports drawn as background.
geo_lookup = alt.LookupData(
    data=alt.InlineData(values=topo, format=alt.DataFormat(type="topojson", feature="collection")),
    key="properties.GEOCODE",
)
background = alt.Chart(alt.InlineData(values=topo, format=alt.DataFormat(type="topojson", feature="collection"))).mark_geoshape(
    fill="#111827", stroke=theme.GRID, strokeWidth=0.5)
choro = pairs.transform_lookup(lookup="geo", from_=geo_lookup, as_="shape").mark_geoshape(strokeWidth=0.6).encode(
    shape="shape:G",
    color=alt.Color("pct:Q", title="Change since 2009",
                    scale=alt.Scale(scheme="tealblues", reverse=True, zero=False, nice=False),
                    legend=alt.Legend(format="+.0%", orient="right", gradientLength=160, direction="vertical",
                                      titleFontSize=11, offset=8)),
    stroke=alt.condition(pick, alt.value("#ffffff"), alt.value(theme.BG)),
    strokeWidth=alt.condition(pick, alt.value(2.5), alt.value(0.6)),
    tooltip=tips,
).add_params(pick)
map_panel = alt.layer(background, choro).project(type="mercator").properties(
    width=400, height=360,
    title=alt.Title("% change since 2009 (darker = bigger cut). Click a district.", fontSize=13, color=theme.MUTED, fontWeight=500),
)

# Bottom right: every district's yearly line, the picked one highlighted, citywide dashed.
lines_base = alt.Chart(cds).transform_filter("datum.pollutant == pol")
x_year = alt.X("year:Q", title=None, scale=alt.Scale(domain=[START, END], nice=False), axis=alt.Axis(format="d", tickCount=8))
y_line = alt.Y("value:Q", title="Annual mean", scale=alt.Scale(zero=True))
ghosts = lines_base.mark_line(strokeWidth=1, color="#26324a").encode(x=x_year, y=y_line, detail="geo:N")
picked = lines_base.transform_filter(pick).mark_line(strokeWidth=3, point=alt.OverlayMarkDef(size=30)).encode(
    x=x_year, y=y_line, color=alt.Color("borough:N", scale=alt.Scale(domain=BOROUGHS, range=BORO_COLORS), legend=None),
    tooltip=[alt.Tooltip("name:N", title="District"), alt.Tooltip("year:Q", title="Year"),
             alt.Tooltip("value:Q", title="Annual mean", format=".2f")])
citywide = alt.Chart(city).transform_filter("datum.pollutant == pol").mark_line(
    strokeWidth=2, strokeDash=[5, 4], color=theme.TEXT).encode(
    x=x_year, y=y_line, tooltip=[alt.Tooltip("year:Q", title="Citywide"), alt.Tooltip("value:Q", title="Annual mean", format=".2f")])
yr_rule = alt.Chart(pd.DataFrame({"a": [0]})).transform_calculate(year="yr").mark_rule(
    color=theme.PALETTE[4], strokeDash=[2, 3]).encode(x="year:Q")
pick_label = lines_base.transform_filter(pick).transform_filter(f"datum.year == {END}").mark_text(
    align="right", dx=-4, dy=-12, fontSize=11, fontWeight=600, color=theme.TEXT).encode(x=x_year, y=y_line, text="name:N")
trend = alt.layer(ghosts, citywide, yr_rule, picked, pick_label).properties(
    width=440, height=230,
    title=alt.Title("Trend for the clicked district (color) vs citywide (dashed white)", fontSize=13, color=theme.MUTED, fontWeight=500),
)

chart = (
    alt.hconcat(left, alt.vconcat(map_panel, trend, spacing=26), spacing=36)
    .add_params(pollutant, year)
    .properties(title=alt.Title(
        "NYC's Air Got Cleaner Everywhere. Did the Dirtiest Neighborhoods Catch Up?",
        subtitle=[
            "Street-level annual means for all 59 community districts, NYC Community Air Survey, 2009–2025.",
            "Pick a pollutant, drag the year slider, and click a district in any panel to follow it (double-click to clear).",
        ],
    ))
    .configure_view(stroke=None)
)


def facts(d: pd.DataFrame) -> dict:
    out = {}
    for p in d.pollutant.unique():
        x = d[(d.pollutant == p)]
        w = x[x.geo > 0].pivot_table(index=["geo", "name", "borough"], columns="year", values="value")
        c = x[x.geo == 0].set_index("year").value
        s, e = w[START], w[END]
        drop = s - e
        out[p] = {
            "city_start": c[START], "city_end": c[END], "city_pct": c[END] / c[START] - 1,
            "n_down": int((e < s).sum()),
            "range_start": (s.max() - s.min(), s.idxmax()[1], s.idxmin()[1]),
            "range_end": (e.max() - e.min(), e.idxmax()[1], e.idxmin()[1]),
            "ratio_start": s.max() / s.min(), "ratio_end": e.max() / e.min(),
            "sd_start": s.std(), "sd_end": e.std(),
            "r_level_drop": s.corr(drop),
            "top_drop": (drop.idxmax()[1], s[drop.idxmax()], drop.max(), drop[drop.idxmax()] / s[drop.idxmax()]),
            "pct_min": (((e / s - 1)).idxmax()[1], (e / s - 1).max()),
            "pct_max": (((e / s - 1)).idxmin()[1], (e / s - 1).min()),
            "dirtiest_end": (e.idxmax()[1], e.max()),
            "rank_corr": s.rank().corr(e.rank()),
            "top10_start_in_top10_end": len(set(s.nlargest(10).index) & set(e.nlargest(10).index)),
        }
    return out


F = facts(df)
pm, no2 = F["PM2.5"], F["NO2"]

meta = {
    "day": 10,
    "date": "2026-12-12",
    "title": "NYC's Air Got Cleaner Everywhere. Did the Dirtiest Neighborhoods Catch Up?",
    "summary": (
        f"Street-level PM2.5, NO2, black carbon and nitric oxide for NYC's 59 community districts, 2009–2025. "
        f"Every district improved on all four. Citywide PM2.5 fell {-pm['city_pct']:.0%}, and the gap between the dirtiest "
        f"and cleanest district shrank from {pm['range_start'][0]:.1f} to {pm['range_end'][0]:.1f} µg/m³, because the most "
        f"polluted districts had the biggest drops."
    ),
    "dataset": "NYC Community Air Survey via the NYC Environment & Health Data Portal (nychealth/EHDP-data) + NYC community district TopoJSON (nycehs/NYC_geography)",
    "chart_type": "Dumbbell chart + linked NYC choropleth + trend lines",
    "tracks": ["public", "geo", "bi"],
    "skills": ["dumbbell chart", "dropdown parameter", "range slider parameter", "transform_pivot",
               "geoshape lookup (inline TopoJSON)", "click selection across three views", "sort by computed field",
               "linked views"],
}

if __name__ == "__main__":
    for p, f in F.items():
        print(p, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in f.items()})
    save_day(chart, __file__, meta)
    print("Saved day 010")
