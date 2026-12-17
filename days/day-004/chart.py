"""Day 004 — Who greened their grid? Renewable electricity around the world, 2000–2024.

A world choropleth of the renewable share of each country's electricity, driven
by a year slider. A linked bar chart ranks the biggest gainers and losers since
2000, and clicking a country (on the map or a bar) draws its full trend
against the world average.
"""
import io
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt
import pandas as pd
import pycountry

import theme  # noqa: F401  (enables the shared dark theme)
from publish import save_day

HERE = Path(__file__).resolve().parent
SRC = "https://raw.githubusercontent.com/owid/energy-data/master/owid-energy-data.csv"
START, END = 2000, 2024
BIG_TWH = 10  # countries generating at least this much electricity in END
ARSENAL_RED = "#EF0107"


def load() -> pd.DataFrame:
    cache = HERE / "data.csv"
    cols = ["country", "year", "iso_code", "renewables_share_elec", "electricity_generation"]
    if not cache.exists():
        with urllib.request.urlopen(SRC) as r:
            raw = pd.read_csv(io.BytesIO(r.read()), usecols=cols)
        world = raw[raw.country == "World"].copy()
        world["iso_code"] = "WLD"
        d = raw[raw.iso_code.notna() & ~raw.iso_code.astype(str).str.startswith("OWID")]
        d = pd.concat([d, world])
        d = d[d.year.between(START, END)].dropna(subset=["renewables_share_elec"])

        def numeric(iso3):
            c = pycountry.countries.get(alpha_3=iso3)
            return c.numeric if c else None

        d["id"] = d.iso_code.map(numeric)
        base = d[d.year == START].set_index("iso_code").renewables_share_elec
        gen_end = d[d.year == END].set_index("iso_code").electricity_generation
        d["change"] = d.renewables_share_elec - d.iso_code.map(base)
        d["big"] = d.iso_code.map(gen_end).fillna(0) >= BIG_TWH
        d = d.rename(columns={"renewables_share_elec": "share", "electricity_generation": "twh"})
        d = d[["country", "iso_code", "id", "year", "share", "change", "twh", "big"]]
        d["share"] = d.share.round(1)
        d["change"] = d.change.round(1)
        d.to_csv(cache, index=False)
    return pd.read_csv(cache, dtype={"id": str})


df = load()
topo = json.loads((HERE / "countries-110m.topo.json").read_text())
countries = alt.InlineData(values=topo, format=alt.DataFormat(type="topojson", feature="countries"))

year = alt.param(
    name="year", value=END,
    bind=alt.binding_range(min=START, max=END, step=1, name="Year  "),
)
pick = alt.selection_point(fields=["country"], value=[{"country": "United Kingdom"}], toggle="true", empty=False)

projection = "equalEarth"
share_scale = alt.Scale(domain=[0, 100], scheme="viridis")

background = (
    alt.Chart(countries)
    .mark_geoshape(fill="#1e293b", stroke="#0b0f17", strokeWidth=0.4)
    .project(type=projection)
)

choropleth = (
    alt.Chart(df)
    .transform_filter(alt.datum.year == year)
    .transform_lookup(lookup="id", from_=alt.LookupData(countries, key="id"), as_="geo")
    .transform_filter("isValid(datum.geo)")
    .mark_geoshape(stroke="#0b0f17", strokeWidth=0.4)
    .encode(
        shape="geo:G",
        color=alt.Color(
            "share:Q", title="Renewable share of electricity (%)", scale=share_scale,
            legend=alt.Legend(orient="bottom-left", direction="horizontal", gradientLength=220, titleLimit=300),
        ),
        stroke=alt.condition(pick, alt.value("#ffffff"), alt.value("#0b0f17")),
        strokeWidth=alt.condition(pick, alt.value(1.6), alt.value(0.4)),
        tooltip=[
            alt.Tooltip("country:N", title="Country"),
            alt.Tooltip("year:O", title="Year"),
            alt.Tooltip("share:Q", title="Renewables (% of electricity)", format=".1f"),
            alt.Tooltip("change:Q", title=f"Change since {START} (pts)", format="+.1f"),
            alt.Tooltip("twh:Q", title="Electricity generated (TWh)", format=",.1f"),
        ],
    )
    .add_params(pick)
    .project(type=projection)
)

world_map = (background + choropleth).properties(width=640, height=300)

movers = (
    alt.Chart(df)
    .transform_filter((alt.datum.year == year) & alt.datum.big & (alt.datum.iso_code != "WLD"))
    .transform_window(rank_up="rank()", sort=[alt.SortField("change", order="descending")])
    .transform_window(rank_down="rank()", sort=[alt.SortField("change", order="ascending")])
    .transform_filter((alt.datum.rank_up <= 8) | (alt.datum.rank_down <= 6))
    .mark_bar(height=11)
    .encode(
        x=alt.X("change:Q", title=f"Change in renewable share since {START} (pts)"),
        y=alt.Y("country:N", title=None, sort="-x"),
        color=alt.condition(alt.datum.change >= 0, alt.value(theme.PALETTE[3]), alt.value(theme.PALETTE[5])),
        opacity=alt.condition(pick, alt.value(1), alt.value(0.55)),
        tooltip=[
            alt.Tooltip("country:N", title="Country"),
            alt.Tooltip("share:Q", title="Renewables now (%)", format=".1f"),
            alt.Tooltip("change:Q", title=f"Change since {START} (pts)", format="+.1f"),
            alt.Tooltip("twh:Q", title="Electricity (TWh)", format=",.0f"),
        ],
    )
    .add_params(pick)
    .properties(width=300, height=330, title=alt.Title(
        "Biggest movers (≥10 TWh producers)", fontSize=13, color=theme.MUTED, fontWeight=500))
)

lines_base = alt.Chart(df).encode(
    x=alt.X("year:Q", title=None, scale=alt.Scale(domain=[START, END]), axis=alt.Axis(format="d", values=list(range(START, END + 1, 4)))),
    y=alt.Y("share:Q", title="Renewables (% of electricity)", scale=alt.Scale(domain=[0, 100])),
)
world_line = (
    lines_base.transform_filter(alt.datum.iso_code == "WLD")
    .mark_line(strokeDash=[5, 4], color=theme.MUTED, strokeWidth=2)
)
world_label = (
    lines_base.transform_filter((alt.datum.iso_code == "WLD") & (alt.datum.year == END))
    .mark_text(align="left", dx=6, color=theme.MUTED, fontSize=11)
    .encode(text=alt.value("World"))
)
picked_lines = (
    lines_base.transform_filter(pick)
    .mark_line(point=alt.OverlayMarkDef(size=28), strokeWidth=2.5)
    .encode(
        color=alt.Color("country:N", title="Selected", scale=alt.Scale(range=theme.PALETTE[1:]),
                        legend=alt.Legend(orient="top-left", direction="horizontal")),
        tooltip=[
            alt.Tooltip("country:N", title="Country"),
            alt.Tooltip("year:O", title="Year"),
            alt.Tooltip("share:Q", title="Renewables (%)", format=".1f"),
        ],
    )
)
year_rule = (
    alt.Chart(df)
    .transform_filter((alt.datum.year == year) & (alt.datum.iso_code == "WLD"))
    .mark_rule(color=theme.TEXT, opacity=0.35)
    .encode(x=alt.X("year:Q", scale=alt.Scale(domain=[START, END])))
)
trend = (year_rule + world_line + world_label + picked_lines).properties(width=980, height=200)

chart = (
    alt.vconcat(alt.hconcat(world_map, movers, spacing=32), trend, spacing=28)
    .add_params(year)
    .resolve_scale(x="independent", y="independent", color="independent")
    .properties(
        title=alt.Title(
            f"Who Greened Their Grid? Renewable Electricity, {START}–{END}",
            subtitle=[
                "Drag the Year slider to replay the map and re-rank the movers. Click a country on the map or a bar to plot its trend",
                "against the world (shift-click to compare several). Renewables = hydro, wind, solar, bioenergy and other renewables.",
            ],
        )
    )
    .configure_view(stroke=None)
)

# Facts for the README / summary (all computed from data.csv).
if __name__ == "__main__":
    a = df[df.year == START].set_index("iso_code")
    b = df[df.year == END].set_index("iso_code")
    print("World", a.loc["WLD", "share"], "->", b.loc["WLD", "share"])
    big = df[(df.year == END) & df.big & (df.iso_code != "WLD")].sort_values("change")
    print(big[["country", "share", "change", "twh"]].tail(10).to_string())
    print(big[["country", "share", "change", "twh"]].head(8).to_string())
    print("big n", len(big), "gained", (big.change > 0).sum(), "lost", (big.change < 0).sum())
    for c in ["United Kingdom", "Germany", "China", "United States", "India", "Brazil", "Norway"]:
        r = df[(df.country == c) & df.year.isin([START, END])]
        print(c, r[["year", "share"]].values.tolist())
    over50 = lambda y: ((df.year == y) & (df.share >= 50) & df.big & (df.iso_code != "WLD")).sum()
    print("big >=50%", START, over50(START), END, over50(END))

meta = {
    "day": 4,
    "date": "2026-12-06",
    "title": "Who Greened Their Grid? Renewable Electricity, 2000–2024",
    "summary": "A year-by-year world map of renewable electricity, 2000–2024. The world went from 18.7% to 31.9%, and Denmark (+73.7 pts), Portugal and Germany gained the most. Ghana, the Philippines and Peru went the other way: their electricity generation roughly tripled while the renewable share fell.",
    "dataset": "Our World in Data energy dataset (owid/energy-data) + world-atlas TopoJSON",
    "chart_type": "World choropleth + linked movers bar + trend lines",
    "tracks": ["geo", "forecast"],
    "skills": ["geoshape choropleth", "TopoJSON lookup", "Equal Earth projection", "range slider parameter",
               "window rank transform", "point selection across views", "linked views"],
}

if __name__ == "__main__":
    save_day(chart, __file__, meta)
    print("Saved day 004")
