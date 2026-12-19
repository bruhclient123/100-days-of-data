"""Shared dark "midnight" theme for Plotly days in 100 Days of Data.

    import plotly_theme  # registers the "midnight" Plotly template and makes it the default

It mirrors theme.py (the Altair theme): same background, text, grid and palette,
so Plotly, Altair and D3 days look like one series.
"""
import plotly.graph_objects as go
import plotly.io as pio

from theme import BG, FONT, GRID, MUTED, PALETTE, TEXT

pio.templates["midnight"] = go.layout.Template(
    layout=dict(
        paper_bgcolor=BG,
        plot_bgcolor=BG,
        font=dict(family=FONT, color=TEXT, size=12),
        title=dict(font=dict(size=18, color=TEXT), x=0, xanchor="left", xref="paper"),
        colorway=PALETTE,
        xaxis=dict(gridcolor=GRID, linecolor=GRID, zerolinecolor=GRID, tickfont=dict(color=MUTED), title_font=dict(color=TEXT)),
        yaxis=dict(gridcolor=GRID, linecolor=GRID, zerolinecolor=GRID, tickfont=dict(color=MUTED), title_font=dict(color=TEXT)),
        legend=dict(font=dict(color=MUTED), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor="#111827", bordercolor="#334155", font=dict(family=FONT, color=TEXT)),
        geo=dict(bgcolor=BG, landcolor="#1f2937", lakecolor=BG, oceancolor=BG, coastlinecolor=GRID,
                 countrycolor=GRID, showocean=True, showframe=False),
        polar=dict(bgcolor=BG, angularaxis=dict(gridcolor=GRID, linecolor=GRID), radialaxis=dict(gridcolor=GRID, linecolor=GRID)),
        coloraxis=dict(colorbar=dict(tickfont=dict(color=MUTED), outlinewidth=0)),
        sliders=[dict(bgcolor="#111827", bordercolor=GRID, activebgcolor=PALETTE[4], font=dict(color=MUTED),
                      currentvalue=dict(font=dict(color=TEXT)))],
        updatemenudefaults=dict(bgcolor="#111827", bordercolor=GRID, font=dict(color=TEXT)),
        margin=dict(l=60, r=30, t=90, b=60),
    )
)
pio.templates.default = "plotly_dark+midnight"
