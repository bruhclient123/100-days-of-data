"""Day 002 — Minnesota Barley: did Morris get its years backwards?

Small-multiple slopegraphs: one panel per farm, one line per barley variety,
running from 1931 to 1932. A dropdown highlights a single variety in every
panel, and hovering a line picks it out too.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt
from vega_datasets import data

import theme  # noqa: F401  (enables the shared dark theme)
from publish import save_day

df = data.barley()
df["year"] = df["year"].astype(str)

# Change from 1931 to 1932 for every site × variety pair, used to color each line.
wide = df.pivot_table(index=["site", "variety"], columns="year", values="yield").reset_index()
wide["change"] = wide["1932"] - wide["1931"]
df = df.merge(wide[["site", "variety", "change"]], on=["site", "variety"])
df["direction"] = df["change"].map(lambda c: "Rose in 1932" if c > 0 else "Fell in 1932")

site_order = (
    df[df.year == "1931"].groupby("site")["yield"].mean().sort_values(ascending=False).index.tolist()
)
varieties = sorted(df["variety"].unique())

pick = alt.param(
    name="variety_pick",
    value="All",
    bind=alt.binding_select(options=["All"] + varieties, name="Highlight variety: "),
)
hover = alt.selection_point(fields=["variety"], on="pointerover", clear="pointerout", empty=False)

is_picked = "variety_pick == 'All' || datum.variety == variety_pick"

dir_color = alt.Color(
    "direction:N",
    title="Yield change",
    scale=alt.Scale(domain=["Fell in 1932", "Rose in 1932"], range=["#60a5fa", "#fbbf24"]),
)

base = alt.Chart().encode(
    x=alt.X("year:O", title=None, axis=alt.Axis(labelAngle=0, labelPadding=6), scale=alt.Scale(padding=0.15)),
    y=alt.Y("yield:Q", title="Yield (bushels per acre)", scale=alt.Scale(domain=[10, 70])),
    detail="variety:N",
    tooltip=[
        alt.Tooltip("site:N", title="Site"),
        alt.Tooltip("variety:N", title="Variety"),
        alt.Tooltip("year:O", title="Year"),
        alt.Tooltip("yield:Q", title="Yield (bu/acre)", format=".1f"),
        alt.Tooltip("change:Q", title="Change 1931→32", format="+.1f"),
    ],
)

lines = base.mark_line(strokeWidth=2).encode(
    color=alt.condition(is_picked, dir_color, alt.value("#1e293b")),
    opacity=alt.condition(hover, alt.value(1), alt.value(0.75)),
    strokeWidth=alt.condition(hover, alt.value(4), alt.value(2)),
).add_params(hover)

points = base.mark_point(size=45).encode(
    color=alt.condition(is_picked, dir_color, alt.value("#1e293b")),
)

labels = (
    base.mark_text(align="left", dx=8, fontSize=11, color="#e5e7eb")
    .encode(text=alt.Text("yield:Q", format=".1f"))
    .transform_filter("variety_pick != 'All' && datum.variety == variety_pick && datum.year == '1932'")
)

panel = alt.layer(lines, points, labels, data=df).properties(width=150, height=240)

chart = (
    panel.facet(
        column=alt.Column(
            "site:N",
            sort=site_order,
            title=None,
            header=alt.Header(labelFontSize=12, labelColor="#e5e7eb", labelFontWeight=600),
        )
    )
    .add_params(pick)
    .resolve_scale(y="shared")
    .properties(
        title=alt.Title(
            "Minnesota Barley, 1931 → 1932: Did Morris Get Its Years Backwards?",
            subtitle=[
                "Each line is one barley variety at one farm. Pick a variety from the dropdown to follow it across all six farms,",
                "or hover a line to see its yields. Farms are sorted by their 1931 average yield.",
            ],
        )
    )
    .configure_legend(orient="top", direction="horizontal", titleOrient="left")
)

meta = {
    "day": 2,
    "date": "2026-12-04",
    "title": "Minnesota Barley: Did Morris Get Its Years Backwards?",
    "summary": "Slopegraphs of 10 barley varieties at 6 Minnesota farms. At five farms, 48 of 50 variety yields fell from 1931 to 1932, but at Morris all 10 rose, by 12.2 bushels per acre on average.",
    "dataset": "Barley yields, Minnesota 1931–1932 (vega_datasets)",
    "chart_type": "Faceted slopegraphs (small multiples)",
    "tracks": ["sql", "stats"],
    "skills": ["slopegraph", "faceting", "dropdown parameter", "hover selection", "pivot and merge"],
}

if __name__ == "__main__":
    save_day(chart, __file__, meta)
    print("Saved day 002")
