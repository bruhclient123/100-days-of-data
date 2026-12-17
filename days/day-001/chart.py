"""Day 001 — Seattle Weather: is it really always raining?

Linked brushing: drag across the scatter plot to pick a stretch of the
year, and the bar chart below recounts the weather types for just those days.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt
from vega_datasets import data

import theme  # noqa: F401  (enables the shared dark theme)
from publish import save_day

df = data.seattle_weather()

weather_order = ["sun", "fog", "drizzle", "rain", "snow"]
weather_colors = ["#fbbf24", "#94a3b8", "#22d3ee", "#8b7cff", "#e5e7eb"]
color = alt.Color(
    "weather:N",
    title="Weather",
    scale=alt.Scale(domain=weather_order, range=weather_colors),
)

brush = alt.selection_interval(encodings=["x"])
legend_click = alt.selection_point(fields=["weather"], bind="legend")

scatter = (
    alt.Chart(df)
    .mark_point(size=40)
    .encode(
        x=alt.X("monthdate(date):T", title="Day of year", axis=alt.Axis(format="%b")),
        y=alt.Y("temp_max:Q", title="Daily high (°C)", scale=alt.Scale(domain=[-5, 40])),
        color=alt.condition(brush & legend_click, color, alt.value("#1e293b")),
        size=alt.Size("precipitation:Q", title="Precipitation (mm)", scale=alt.Scale(range=[15, 220]),
                      legend=alt.Legend(symbolFillColor="#94a3b8", symbolOpacity=0.8)),
        tooltip=[
            alt.Tooltip("date:T", title="Date", format="%b %d, %Y"),
            alt.Tooltip("weather:N", title="Weather"),
            alt.Tooltip("temp_max:Q", title="High (°C)"),
            alt.Tooltip("temp_min:Q", title="Low (°C)"),
            alt.Tooltip("precipitation:Q", title="Precip (mm)"),
        ],
    )
    .properties(width=640, height=300)
    .add_params(brush, legend_click)
)

bars = (
    alt.Chart(df)
    .mark_bar()
    .encode(
        x=alt.X("count():Q", title="Number of days"),
        y=alt.Y("weather:N", title=None, sort=weather_order),
        color=color,
        tooltip=[alt.Tooltip("weather:N", title="Weather"), alt.Tooltip("count():Q", title="Days")],
    )
    .transform_filter(brush)
    .properties(width=640, height=140)
)

chart = alt.vconcat(scatter, bars, spacing=24).properties(
    title=alt.Title(
        "Seattle Weather, 2012–2015: Is It Really Always Raining?",
        subtitle="Drag across the top chart to select part of the year. Click a legend item to isolate one weather type.",
    )
)

meta = {
    "day": 1,
    "date": "2026-12-03",
    "title": "Seattle Weather: Is It Really Always Raining?",
    "summary": "Four years of daily Seattle weather. Dragging across the year recounts the weather types for the selected days. Summer is about 3 in 4 days sunny, and winter flips to rain and fog.",
    "dataset": "Seattle weather 2012–2015 (vega_datasets)",
    "chart_type": "Linked scatter + bar (brushing)",
    "tracks": ["bi"],
    "skills": ["interval selection", "linked views", "legend binding", "vconcat", "size encoding"],
}

if __name__ == "__main__":
    save_day(chart, __file__, meta)
    print("Saved day 001")
