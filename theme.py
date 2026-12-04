"""Shared dark theme for every chart in 100 Days of Data.

Import it at the top of a day's chart.py:

    import theme  # registers and enables the "midnight" theme
"""
import altair as alt

BG = "#0b0f17"
TEXT = "#e5e7eb"
MUTED = "#94a3b8"
GRID = "#1e293b"
FONT = "Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif"

# Categorical palette, chosen to stay readable on a near-black background.
PALETTE = [
    "#8b7cff",  # violet
    "#22d3ee",  # cyan
    "#f472b6",  # pink
    "#34d399",  # green
    "#fbbf24",  # amber
    "#fb7185",  # coral
    "#60a5fa",  # blue
    "#a3e635",  # lime
]
ACCENT = PALETTE[0]


@alt.theme.register("midnight", enable=True)
def midnight() -> alt.theme.ThemeConfig:
    return {
        "background": BG,
        "padding": 16,
        "config": {
            "font": FONT,
            "view": {"stroke": "transparent"},
            "title": {
                "color": TEXT,
                "fontSize": 18,
                "fontWeight": 600,
                "subtitleColor": MUTED,
                "subtitleFontSize": 13,
                "anchor": "start",
                "offset": 14,
            },
            "axis": {
                "domainColor": GRID,
                "gridColor": GRID,
                "tickColor": GRID,
                "labelColor": MUTED,
                "titleColor": TEXT,
                "labelFontSize": 11,
                "titleFontSize": 12,
                "titleFontWeight": 500,
                "titlePadding": 10,
            },
            "legend": {
                "labelColor": MUTED,
                "titleColor": TEXT,
                "labelFontSize": 11,
                "titleFontSize": 12,
                "symbolStrokeWidth": 0,
            },
            "header": {"labelColor": MUTED, "titleColor": TEXT},
            "range": {"category": PALETTE},
            "mark": {"color": ACCENT},
            "bar": {"cornerRadiusEnd": 3},
            "point": {"filled": True},
        },
    }
