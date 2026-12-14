"""Day 012 — Life expectancy since 1950: did the gap between countries close?

Ridgelines of 235 countries' life expectancy, one ridge per year from 1950 to
2021. A radio button switches the age the expectancy is measured from (at birth,
or for someone who has already reached 10, 25, 45, 65 or 80). A year slider
drives a strip plot of every country, and clicking a country marks it on every
ridge and draws its full history against the world.
"""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt
import numpy as np
import pandas as pd
import pycountry_convert as pc
import requests

import theme  # noqa: F401  (enables the shared dark theme)
from publish import save_day

HERE = Path(__file__).resolve().parent
URL = ("https://raw.githubusercontent.com/rfordatascience/tidytuesday/main/"
       "data/2023/2023-12-05/life_expectancy_different_ages.csv")
AGES = [0, 25, 45, 65, 80]
RIDGE_YEARS = [1950, 1960, 1970, 1980, 1990, 2000, 2010, 2019, 2021]
CONTINENTS = {"AF": "Africa", "AS": "Asia", "EU": "Europe", "NA": "North America",
              "SA": "South America", "OC": "Oceania"}
FIXES = {"TLS": "AS", "SXM": "NA", "ESH": "AF"}  # codes pycountry_convert can't place
CONT_ORDER = ["Africa", "Asia", "Europe", "North America", "South America", "Oceania"]
CONT_COLORS = [theme.PALETTE[4], theme.PALETTE[5], theme.PALETTE[6], theme.PALETTE[3], theme.PALETTE[7], theme.PALETTE[1]]


def continent(code: str) -> str:
    if code in FIXES:
        return CONTINENTS[FIXES[code]]
    return CONTINENTS[pc.country_alpha2_to_continent_code(pc.country_alpha3_to_country_alpha2(code))]


def load() -> pd.DataFrame:
    raw = pd.read_csv(io.StringIO(requests.get(URL, timeout=60).text))
    raw = raw.rename(columns={f"LifeExpectancy{a}": f"e{a}" for a in AGES})
    raw = raw[(raw.Year >= 1950) & raw.Code.notna()]
    countries = raw[~raw.Code.str.startswith("OWID")].copy()
    countries["cont"] = countries.Code.map(continent)
    world = raw[raw.Code == "OWID_WRL"].copy()
    world["cont"] = "World"
    df = pd.concat([countries, world], ignore_index=True)
    rng = np.random.default_rng(12)
    jitter = pd.Series(rng.uniform(-1, 1, df.Code.nunique()), index=df.Code.unique())
    df["jitter"] = df.Code.map(jitter).round(2)  # same offset every year, so a dot doesn't hop around
    df = df.rename(columns={"Entity": "country", "Code": "code", "Year": "year"})
    df[[f"e{a}" for a in AGES]] = df[[f"e{a}" for a in AGES]].round(1)
    df = df[["country", "code", "cont", "year", *[f"e{a}" for a in AGES], "jitter"]]
    df.drop_duplicates("code")[["code", "country", "cont"]].to_csv(HERE / "countries.csv", index=False)
    df[["code", "year", *[f"e{a}" for a in AGES]]].to_csv(HERE / "data.csv", index=False)
    return df


df = load()
# Keep the inline data small: yearly values carry only the code; names, continents
# and jitter live in a 236-row lookup table joined in the browser.
lookup = df.drop_duplicates("code")[["code", "country", "cont", "jitter"]]
values = df[["code", "year", *[f"e{a}" for a in AGES]]]
ridge_values = df[df.year.isin(RIDGE_YEARS) & (df.cont != "World")].drop(columns="jitter")  # small: names inline

# ---- parameters ------------------------------------------------------------
age = alt.param(
    name="age", value=0,
    bind=alt.binding_radio(options=AGES, labels=["at birth", "at 25", "at 45", "at 65", "at 80"],
                           name="Expected age at death, measured from  "),
)
year = alt.param(name="yr", value=2019, bind=alt.binding_range(min=1950, max=2021, step=1, name="Strip-plot year  "))
pick = alt.selection_point(fields=["code"], on="click", clear="dblclick", empty=False, value=[{"code": "KOR"}])

AGE_LABEL = "age == 0 ? 'at birth' : 'at age ' + age"
join = alt.LookupData(data=lookup, key="code", fields=["country", "cont", "jitter"])
base = alt.Chart(values).transform_lookup(lookup="code", from_=join).transform_calculate(v="datum['e' + age]")
countries = base.transform_filter("datum.cont != 'World'")
tips = [
    alt.Tooltip("country:N", title="Country"),
    alt.Tooltip("cont:N", title="Continent"),
    alt.Tooltip("year:O", title="Year"),
    alt.Tooltip("v:Q", title="Expected age at death", format=".1f"),
]

# ---- left: ridgelines --------------------------------------------------------
STEP = 54
x_v = alt.X("v:Q", title="Expected age at death (years)", scale=alt.Scale(zero=False, nice=False), axis=alt.Axis(grid=False))
ridge_src = alt.Chart().transform_calculate(v="datum['e' + age]")

ridge = ridge_src.transform_density("v", groupby=["year"], as_=["v", "density"], steps=160).mark_area(
    interpolate="monotone", fillOpacity=0.75, stroke=theme.TEXT, strokeWidth=0.6, strokeOpacity=0.5,
).encode(
    x=x_v,
    y=alt.Y("density:Q", axis=None, scale=alt.Scale(range=[STEP, 6])),
    fill=alt.Fill("year:O", legend=None, scale=alt.Scale(scheme="purpleblue", reverse=False)),
)
quart = ridge_src.transform_aggregate(q1="q1(v)", med="median(v)", q3="q3(v)", groupby=["year"]).transform_calculate(
    iqr="datum.q3 - datum.q1", lab="'middle 50%: ' + format(datum.q3 - datum.q1, '.1f') + ' yrs'")
iqr_rule = quart.mark_rule(color=theme.TEXT, strokeWidth=2.5, opacity=0.85).encode(
    x="q1:Q", x2="q3:Q", y=alt.value(STEP - 2),
    tooltip=[alt.Tooltip("year:O", title="Year"), alt.Tooltip("q1:Q", title="25th percentile", format=".1f"),
             alt.Tooltip("med:Q", title="Median", format=".1f"), alt.Tooltip("q3:Q", title="75th percentile", format=".1f"),
             alt.Tooltip("iqr:Q", title="Middle-50% spread (yrs)", format=".1f")])
med_tick = quart.mark_tick(color=theme.BG, thickness=2, size=9).encode(x="med:Q", y=alt.value(STEP - 2))
iqr_text = quart.mark_text(align="left", baseline="middle", fontSize=11, color=theme.MUTED, dx=12).encode(
    x=alt.value(470), y=alt.value(STEP - 2), text="lab:N")
year_text = quart.mark_text(align="right", baseline="middle", fontSize=12, color=theme.TEXT, dx=-10).encode(
    x=alt.value(0), y=alt.value(STEP - 2), text="year:O")
picked_dot = ridge_src.transform_filter(pick).mark_point(
    shape="triangle-up", size=110, filled=True, color="#ffffff", stroke=theme.BG, strokeWidth=1).encode(
    x="v:Q", y=alt.value(STEP + 4), tooltip=tips)

ridgeline = alt.layer(ridge, iqr_rule, med_tick, iqr_text, year_text, picked_dot, data=ridge_values).properties(
    width=470, height=STEP,
).facet(
    row=alt.Row("year:O", title=None, header=alt.Header(labels=False)),
    spacing=0,
    title=alt.Title("How countries were spread out, year by year. White bar = middle 50% of countries; ▲ = selected country",
                    fontSize=13, color=theme.MUTED, fontWeight=500),
).properties(bounds="flush")

# ---- right top: strip plot for the slider year -------------------------------
cont_color = alt.Color("cont:N", title=None, scale=alt.Scale(domain=CONT_ORDER, range=CONT_COLORS),
                       legend=alt.Legend(orient="top", direction="horizontal", symbolType="circle", columns=6))
strip = countries.transform_filter("datum.year == yr").mark_circle(stroke=theme.BG, strokeWidth=0.6).encode(
    x=alt.X("v:Q", title="Expected age at death in the slider year", scale=alt.Scale(zero=False)),
    y=alt.Y("cont:N", title=None, sort=CONT_ORDER, axis=alt.Axis(labelFontSize=11, grid=False, ticks=False, domain=False)),
    yOffset=alt.YOffset("jitter:Q", scale=alt.Scale(domain=[-1.6, 1.6])),
    color=cont_color,
    size=alt.condition(pick, alt.value(170), alt.value(34)),
    opacity=alt.condition(pick, alt.value(1), alt.value(0.75)),
    stroke=alt.condition(pick, alt.value("#ffffff"), alt.value(theme.BG)),
    tooltip=tips,
).add_params(pick, age, year).properties(
    width=440, height=290,
    title=alt.Title(alt.expr("'Every country in ' + yr + ', ' + (" + AGE_LABEL + ") + '. Click a dot.'"),
                    fontSize=13, color=theme.MUTED, fontWeight=500),
)

# ---- right bottom: the selected country against the world ---------------------
x_year = alt.X("year:Q", title=None, scale=alt.Scale(domain=[1950, 2021], nice=False), axis=alt.Axis(format="d", tickCount=8))
y_line = alt.Y("v:Q", title="Expected age at death", scale=alt.Scale(zero=False))
band = countries.transform_aggregate(q1="q1(v)", q3="q3(v)", groupby=["year"]).mark_area(
    color="#334155", opacity=0.55).encode(x=x_year, y=alt.Y("q1:Q", title="Expected age at death", scale=alt.Scale(zero=False)), y2="q3:Q",
                                          tooltip=[alt.Tooltip("year:O", title="Year"),
                                                   alt.Tooltip("q1:Q", title="25th pct", format=".1f"),
                                                   alt.Tooltip("q3:Q", title="75th pct", format=".1f")])
world_line = base.transform_filter("datum.cont == 'World'").mark_line(
    strokeDash=[5, 3], color=theme.MUTED, strokeWidth=1.6).encode(x=x_year, y=y_line, tooltip=tips)
sel_line = countries.transform_filter(pick).mark_line(strokeWidth=3, color="#ffffff").encode(x=x_year, y=y_line, tooltip=tips)
sel_pts = countries.transform_filter(pick).transform_filter("datum.year == yr").mark_circle(
    size=90, color="#ffffff").encode(x=x_year, y=y_line, tooltip=tips)
sel_label = countries.transform_filter(pick).transform_filter("datum.year == 2021").mark_text(
    align="left", dx=6, fontSize=12, fontWeight=600, color="#ffffff").encode(x=x_year, y=y_line, text="country:N")
world_label = base.transform_filter("datum.cont == 'World' && datum.year == 2021").mark_text(
    align="left", dx=6, fontSize=11, color=theme.MUTED).encode(x=x_year, y=y_line, text=alt.value("World"))
yr_rule = alt.Chart(pd.DataFrame({"x": [0]})).transform_calculate(year="yr").mark_rule(
    color=theme.MUTED, strokeDash=[2, 3]).encode(x="year:Q")
history = alt.layer(band, world_line, yr_rule, sel_line, sel_pts, sel_label, world_label).properties(
    width=440, height=230,
    title=alt.Title("Selected country (white) vs the world (dashed); grey band = middle 50% of countries",
                    fontSize=13, color=theme.MUTED, fontWeight=500),
)

right = alt.vconcat(strip, history, spacing=28).resolve_scale(color="independent")
chart = alt.hconcat(ridgeline, right, spacing=150).properties(
    title=alt.Title(
        "Life Expectancy Since 1950: The Gap Between Countries Closed at Birth, but Widened at 65",
        subtitle=["Switch the age to measure from. Drag the year slider to move the strip plot. "
                  "Click a country to mark it on every ridge and trace its history (double-click to clear).",
                  "Data: 235 countries and territories, UN World Population Prospects via Our World in Data (TidyTuesday 2023-12-05)."],
    )
).configure_facet(spacing=0)

meta = {
    "day": 12,
    "date": "2026-12-14",
    "title": "Life Expectancy Since 1950: The Gap Closed at Birth, but Widened at 65",
    "summary": "",  # filled in below from the data
    "dataset": "Life expectancy at different ages, 235 countries and territories, 1950–2021 (UN WPP via Our World in Data, TidyTuesday 2023-12-05)",
    "chart_type": "Ridgeline (faceted density) + linked strip plot + country history",
    "skills": [
        "ridgeline plot",
        "transform_density",
        "faceted layers",
        "radio parameter in calculate",
        "range slider parameter",
        "jitter with yOffset",
        "aggregate quantiles (q1/q3)",
        "click selection across views",
        "expression titles",
    ],
}

if __name__ == "__main__":
    c = df[df.cont != "World"]

    def iqr(col, y):
        s = c.loc[c.year == y, col]
        return s.quantile(0.75) - s.quantile(0.25)

    meta["summary"] = (
        f"Life expectancy for {c.code.nunique()} countries and territories, 1950–2021, as ridgelines. "
        f"The middle half of countries went from {round(iqr('e0', 1950), 2):g} years apart at birth in 1950 to {round(iqr('e0', 2019), 2):g} in 2019, "
        f"but for people who reached 65 the spread grew from {round(iqr('e65', 1950), 2):g} to {round(iqr('e65', 2019), 2):g} years."
    )
    save_day(chart, __file__, meta)
    # shrink the thumbnail: a 256-colour palette is visually identical on this flat dark theme
    from PIL import Image
    png = HERE / "chart.png"
    Image.open(png).convert("RGB").quantize(256, method=Image.Quantize.MEDIANCUT).save(png, optimize=True)
    print(meta["summary"])
    print("Saved day 012")
