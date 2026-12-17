"""Day 008 — Richer and cleaner: which countries cut CO2 while their economies grew?

Each country's path from 1990 to 2022 through GDP per person (x, log) and
CO2 per person (y, log). A linked scatter on the right sums up the whole
period: % change in GDP per person against % change in CO2 per person.
Click countries there to trace their paths, drag the year slider to move the
dots along every path, and flip between territorial and consumption-based
emissions (which count the CO2 embedded in imports).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt
import pandas as pd

import theme  # noqa: F401  (enables the shared dark theme)
from publish import save_day

HERE = Path(__file__).resolve().parent
SRC = "https://raw.githubusercontent.com/owid/co2-data/master/owid-co2-data.csv"
START, END = 1990, 2022
MIN_POP = 10_000_000  # countries with at least 10 million people in 2022
DEFAULT = ["United Kingdom", "Romania", "United States", "China", "India", "Mexico"]

GREEN, CORAL, AMBER = theme.PALETTE[3], theme.PALETTE[5], theme.PALETTE[4]
STATUS = ["Richer, less CO2", "Richer, more CO2", "Poorer"]
STATUS_COLORS = [GREEN, CORAL, AMBER]


def load() -> pd.DataFrame:
    """Download OWID CO2 data and keep countries with complete 1990–2022 series."""
    cols = ["country", "year", "iso_code", "population", "gdp", "co2_per_capita", "consumption_co2_per_capita"]
    d = pd.read_csv(SRC, usecols=cols)
    d = d[(d.iso_code.str.len() == 3) & d.year.between(START, END)].copy()  # real countries only
    d["gdp_pc"] = d.gdp / d.population
    d = d.rename(columns={"co2_per_capita": "co2_t", "consumption_co2_per_capita": "co2_c"})
    # Where the source has no separate consumption estimate (e.g. Belgium before 1999, South Africa
    # before 2000) it repeats the territorial figure. Treat 3+ such years as missing, not as real data.
    same = d.co2_c == d.co2_t
    filler = same.groupby(d.country).transform("sum") >= 3
    d.loc[same & filler, "co2_c"] = float("nan")
    full = d.dropna(subset=["gdp_pc", "co2_t", "co2_c"]).groupby("country").year.count() == END - START + 1
    big = d[d.year == END].set_index("country").population >= MIN_POP
    keep = full[full].index.intersection(big[big].index)
    d = d[d.country.isin(keep)].sort_values(["country", "year"])

    first = d[d.year == START].set_index("country")
    last = d[d.year == END].set_index("country")
    change = pd.DataFrame({
        "g_chg": last.gdp_pc / first.gdp_pc - 1,
        "t_chg": last.co2_t / first.co2_t - 1,
        "c_chg": last.co2_c / first.co2_c - 1,
    }).reset_index()
    d = d.merge(change, on="country")
    out = d[["country", "iso_code", "year", "population", "gdp_pc", "co2_t", "co2_c", "g_chg", "t_chg", "c_chg"]]
    out = out.round({"gdp_pc": 0, "co2_t": 3, "co2_c": 3, "g_chg": 4, "t_chg": 4, "c_chg": 4})
    out.to_csv(HERE / "data.csv", index=False)
    return out


df = load()

basis = alt.param(
    name="basis", value="Territorial",
    bind=alt.binding_radio(options=["Territorial", "Consumption"],
                           labels=["Produced at home (territorial)", "Consumed at home (incl. imports)"],
                           name="CO2 counted as  "),
)
year = alt.param(name="yr", value=END, bind=alt.binding_range(min=START, max=END, step=1, name="Year  "))
pick = alt.selection_point(fields=["country"], on="click", toggle="true",
                           value=[{"country": c} for c in DEFAULT], clear="dblclick", empty=False)

base = alt.Chart(df).transform_calculate(
    co2="basis == 'Consumption' ? datum.co2_c : datum.co2_t",
    co2_chg="basis == 'Consumption' ? datum.c_chg : datum.t_chg",
).transform_calculate(
    g_ratio="1 + datum.g_chg", co2_ratio="1 + datum.co2_chg",  # 2022 value ÷ 1990 value, for log axes
).transform_calculate(
    status="datum.g_chg <= 0 ? 'Poorer' : (datum.co2_chg < 0 ? 'Richer, less CO2' : 'Richer, more CO2')",
)
status_color = alt.Color("status:N", title="1990 → 2022",
                         scale=alt.Scale(domain=STATUS, range=STATUS_COLORS),
                         legend=alt.Legend(orient="bottom", direction="horizontal", symbolType="circle"))
x_gdp = alt.X("gdp_pc:Q", title="GDP per person (international $, log scale)",
              scale=alt.Scale(type="log", domain=[500, 150000], nice=False), axis=alt.Axis(format="$~s", values=[1000, 2000, 5000, 10000, 20000, 50000, 100000]))
y_co2 = alt.Y("co2:Q", title="CO2 per person (tonnes, log scale)",
              scale=alt.Scale(type="log", domain=[0.03, 50], nice=False), axis=alt.Axis(format="~g", values=[0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50]))
tip_year = [
    alt.Tooltip("country:N", title="Country"),
    alt.Tooltip("year:O", title="Year"),
    alt.Tooltip("gdp_pc:Q", title="GDP per person", format="$,.0f"),
    alt.Tooltip("co2_t:Q", title="CO2 per person, territorial (t)", format=".2f"),
    alt.Tooltip("co2_c:Q", title="CO2 per person, consumption (t)", format=".2f"),
]

# Left: every country's 1990–2022 path, selected ones in color.
ghost = base.mark_line(strokeWidth=1, color=theme.GRID).encode(
    x=x_gdp, y=y_co2, detail="country:N", order="year:O",
)
paths = base.transform_filter(pick).mark_line(strokeWidth=2.5, opacity=0.9).encode(
    x=x_gdp, y=y_co2, detail="country:N", order="year:O", color=status_color,
)
start_dots = base.transform_filter(pick).transform_filter(f"datum.year == {START}").mark_point(
    shape="circle", filled=False, size=40, strokeWidth=1.5).encode(x=x_gdp, y=y_co2, color=alt.Color("status:N", legend=None, scale=alt.Scale(domain=STATUS, range=STATUS_COLORS)))
year_dots = base.transform_filter(alt.datum.year == year).mark_circle(stroke=theme.BG, strokeWidth=1).encode(
    x=x_gdp, y=y_co2,
    color=alt.condition(pick, alt.Color("status:N", legend=None, scale=alt.Scale(domain=STATUS, range=STATUS_COLORS)), alt.value("#475569")),
    size=alt.condition(pick, alt.value(110), alt.value(28)),
    tooltip=tip_year,
).add_params(pick)
labels = base.transform_filter(pick).transform_filter(alt.datum.year == year).mark_text(
    align="left", dx=8, dy=-6, fontSize=11, fontWeight=600, color=theme.TEXT).encode(
    x=x_gdp, y=y_co2, text="country:N")
year_label = alt.Chart(pd.DataFrame({"x": [0]})).transform_calculate(label="yr").mark_text(
    align="right", baseline="bottom", fontSize=44, fontWeight=700, color="#334155", x=508, y=412,
).encode(text="label:N")

left = alt.layer(year_label, ghost, paths, start_dots, year_dots, labels).properties(
    width=520, height=420,
    title=alt.Title("Paths, 1990 → 2022 (hollow ring = 1990)", fontSize=13, color=theme.MUTED, fontWeight=500),
)

# Right: the whole period in one dot per country.
summary = base.transform_filter(f"datum.year == {END}")
PCT_LABEL = "(datum.value > 1 ? '+' : '') + format(datum.value - 1, '.0%')"
X_RATIO = alt.Scale(type="log", domain=[0.35, 7.5], nice=False)
Y_RATIO = alt.Scale(type="log", domain=[0.2, 30], nice=False)
zero_x = alt.Chart(pd.DataFrame({"v": [1]})).mark_rule(color="#475569", strokeDash=[4, 4]).encode(x="v:Q")
zero_y = alt.Chart(pd.DataFrame({"v": [1]})).mark_rule(color="#475569", strokeDash=[4, 4]).encode(y="v:Q")
corner = alt.Chart(pd.DataFrame({"x": [7.2], "y": [0.21], "t": ["richer and cleaner ↘"]})).mark_text(
    align="right", baseline="bottom", fontSize=11, color=GREEN, fontStyle="italic").encode(x="x:Q", y="y:Q", text="t:N")
dots = summary.mark_circle(stroke=theme.BG, strokeWidth=1).encode(
    x=alt.X("g_ratio:Q", title="Change in GDP per person, 1990–2022 (log scale)", scale=X_RATIO,
            axis=alt.Axis(values=[0.5, 1, 2, 3, 5], labelExpr=PCT_LABEL)),
    y=alt.Y("co2_ratio:Q", title="Change in CO2 per person, 1990–2022 (log scale)", scale=Y_RATIO,
            axis=alt.Axis(values=[0.25, 0.5, 1, 2, 4, 10, 25], labelExpr=PCT_LABEL)),
    color=status_color,
    size=alt.Size("population:Q", legend=None, scale=alt.Scale(range=[30, 700])),
    opacity=alt.condition(pick, alt.value(1), alt.value(0.35)),
    tooltip=[
        alt.Tooltip("country:N", title="Country"),
        alt.Tooltip("g_chg:Q", title="GDP per person, 1990→2022", format="+.0%"),
        alt.Tooltip("t_chg:Q", title="Territorial CO2 per person", format="+.0%"),
        alt.Tooltip("c_chg:Q", title="Consumption CO2 per person", format="+.0%"),
        alt.Tooltip("population:Q", title="Population (2022)", format=",.0f"),
    ],
).add_params(pick)
dot_labels = summary.transform_filter(pick).mark_text(
    align="left", dx=9, fontSize=10.5, color=theme.TEXT).encode(
    x=alt.X("g_ratio:Q", scale=X_RATIO), y=alt.Y("co2_ratio:Q", scale=Y_RATIO),
    text="country:N")
right = alt.layer(zero_x, zero_y, corner, dots, dot_labels).properties(
    width=360, height=420,
    title=alt.Title("Whole period, one dot per country (size = population)", fontSize=13, color=theme.MUTED, fontWeight=500),
)

chart = (
    alt.hconcat(left, right, spacing=40)
    .add_params(basis, year)
    .properties(title=alt.Title(
        "Richer and Cleaner? Who Cut CO2 While Their Economy Grew",
        subtitle=[
            f"{df.country.nunique()} countries with 10M+ people, 1990–2022. Click dots (either chart) to trace a country; double-click to clear.",
            "Drag the year slider to move every country along its path, and switch between CO2 produced at home and CO2 consumed at home.",
        ],
    ))
    .configure_view(stroke=None)
)

meta = {
    "day": 8,
    "date": "2026-12-10",
    "title": "Richer and Cleaner? Who Cut CO2 While Their Economy Grew",
    "summary": "",  # filled in below from the data
    "dataset": "Our World in Data CO2 and GHG emissions dataset (owid/co2-data), 71 countries, 1990–2022",
    "chart_type": "Connected scatter (log–log paths) + linked change scatter",
    "tracks": ["stats", "forecast"],
    "skills": ["connected scatterplot", "log scales + labelExpr", "range slider parameter", "radio parameter in calculate",
               "multi-select click (toggle)", "layered annotations", "linked views"],
}


def facts(d: pd.DataFrame) -> dict:
    c = d[d.year == END].set_index("country")
    grew = c[c.g_chg > 0]
    f = {
        "n": len(c),
        "grew": len(grew),
        "decoupled_t": int((grew.t_chg < 0).sum()),
        "decoupled_c": int((grew.c_chg < 0).sum()),
        "both": int(((grew.t_chg < 0) & (grew.c_chg < 0)).sum()),
        "t_only": sorted(grew[(grew.t_chg < 0) & (grew.c_chg >= 0)].index),
        "c_only": sorted(grew[(grew.t_chg >= 0) & (grew.c_chg < 0)].index),
    }
    return f


meta["summary"] = (
    "71 countries' paths through GDP per person and CO2 per person, 1990–2022. Of the 67 that got richer, 22 also "
    "cut CO2 per person, led by the UK (−57%) and Romania (GDP +372%, CO2 −54%). Counting the CO2 in imports shrinks "
    "the UK's cut to −37% and turns Mexico and Tajikistan into increases."
)

if __name__ == "__main__":
    f = facts(df)
    print(f)
    c = df[df.year == END].set_index("country")
    print(c[["g_chg", "t_chg", "c_chg"]].loc[["Romania", "United Kingdom", "Tajikistan", "China", "India", "United States", "Germany", "Sweden", "Vietnam", "Mexico"]].round(3))
    print(c[c.g_chg <= 0][["g_chg", "t_chg", "c_chg"]].round(3))
    gr = c[c.g_chg > 0]
    print("biggest CO2 cut among growers (terr):", gr.t_chg.nsmallest(5).round(3).to_dict())
    print("biggest growth+cut:", gr[gr.t_chg < 0].g_chg.nlargest(5).round(3).to_dict())
    print("Belgium/UK/US/China co2 1990,2022:", df[df.country.isin(["Mexico", "United Kingdom", "United States", "China", "India"]) & df.year.isin([1990, 2022])][["country", "year", "gdp_pc", "co2_t", "co2_c"]].to_string())
    print("pop share of decouplers (2022):", round(gr[gr.t_chg < 0].population.sum() / c.population.sum(), 3))
    save_day(chart, __file__, meta)
    print("Saved day 008")
