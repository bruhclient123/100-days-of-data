"""Day 030 — Did machine injuries really jump by a third, or did the codebook change?

model.py cleans OSHA's severe injury reports with DuckDB SQL and trains two text
classifiers that re-read every narrative under one set of coding rules. This file
saves the results and draws the Altair dashboard.

    python days/day-030/chart.py              # download, model (about 5 minutes) and draw
    python days/day-030/chart.py --chart-only # redraw from the saved CSV files
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import altair as alt
import numpy as np
import pandas as pd

import theme
from model import FOCUS, HAZARDS, SECTORS
from publish import save_day

HERE = Path(__file__).resolve().parent
TABLES = {"change": "change_2023_2024.csv", "series": "quarterly.csv", "placebo": "placebo.csv", "moved": "moved_codes.csv",
          "f1": "hazard_f1.csv", "table": "scores.csv", "terms": "terms.csv", "yoy": "yearly.csv"}
MIN_REPORTS = 30            # below this a yearly % change is mostly noise
WHITE, AMBER, CYAN, SLATE = "#e5e7eb", theme.PALETTE[4], theme.PALETTE[1], "#64748b"
LINES = ["As recorded", "Re-read under the old rules", "Re-read under the new rules"]

pct = lambda v: f"{100 * v:+.0f}%".replace("-", "−").replace("+0%", "0%").replace("−0%", "0%")


def tiles_data(D: dict) -> pd.DataFrame:
    c, f = D["change"], D["f1"].pivot(index="hazard", columns="who", values="f1")
    out = []
    for r in c.itertuples():
        ok = min(r.rec23, r.new23) >= MIN_REPORTS
        thin = f"under {MIN_REPORTS} reports in 2023"
        rng = lambda lo, hi: f"95% range {pct(lo)} to {pct(hi)}" if ok else thin
        row = [("As recorded, 2023 to 2024", pct(r.recorded) if ok else "–", f"{r.rec23:,.0f} to {r.rec24:,.0f} reports", WHITE),
               ("2024 re-read under the old rules", pct(r.old_rules) if ok else "–", rng(r.old_lo, r.old_hi), AMBER),
               ("Vs 2023 re-read under the new rules", pct(r.new_rules) if ok else "–", rng(r.new_lo, r.new_hi), CYAN),
               ("Reader score on unseen 2023 reports", f"{f.loc[r.hazard, 'Text model']:.2f}", f"F1 (1 = perfect); keyword rules get {f.loc[r.hazard, 'Keyword rules']:.2f}", WHITE)]
        out += [dict(sector=r.sector, hazard=r.hazard, tile=i, label=a, big=b, note=n, ink=k) for i, (a, b, n, k) in enumerate(row)]
    return pd.DataFrame(out)


def dashboard(D: dict) -> alt.VConcatChart:
    sec = alt.param("sec", value=SECTORS[0], bind=alt.binding_select(options=SECTORS, name="Industry  "))
    haz = alt.selection_point(name="haz", fields=["hazard"], value=FOCUS, on="click", clear=False, empty=False,
                              bind=alt.binding_select(options=HAZARDS, name="Hazard  "))
    in_sec = "datum.sector == sec"
    big = D["change"][D["change"].sector == SECTORS[0]].set_index("hazard")
    head = lambda t, *sub: alt.Title(t, fontSize=15, subtitle=list(sub))
    heading = "'{}: ' + (isArray(haz.hazard) ? haz.hazard[0] : 'pick a hazard')"

    # tiles
    t = alt.Chart(tiles_data(D)).transform_filter(in_sec).transform_filter(haz)
    tx = alt.X("tile:O", axis=None, scale=alt.Scale(paddingInner=0.04, paddingOuter=0, range=[-268, 800]))   # starts left of the plots, flush with the title
    tile = alt.layer(
        t.mark_rect(cornerRadius=10, fill="#111827", stroke=theme.GRID).encode(x=tx, y=alt.value(0), y2=alt.value(104)),
        t.mark_text(align="center", fontSize=12.5, color=theme.MUTED).encode(x=tx, y=alt.value(20), text="label:N"),
        t.mark_text(align="center", fontSize=31, fontWeight=800).encode(x=tx, y=alt.value(53), text="big:N", color=alt.Color("ink:N", scale=None)),
        t.mark_text(align="center", fontSize=12, color=theme.MUTED).encode(x=tx, y=alt.value(86), text="note:N"),
    ).properties(width=800, height=104)

    # change by hazard
    c = D["change"][D["change"].rec23 >= MIN_REPORTS]
    tt = [alt.Tooltip("hazard:N", title="Hazard"), alt.Tooltip("rec23:Q", title="2023, recorded", format=",.0f"), alt.Tooltip("rec24:Q", title="2024, recorded", format=",.0f"),
          alt.Tooltip("old24:Q", title="2024, old rules", format=",.0f"), alt.Tooltip("recorded:Q", title="Change, recorded", format="+.1%"),
          alt.Tooltip("old_rules:Q", title="Change, old rules", format="+.1%"), alt.Tooltip("old_lo:Q", title="95% range, low", format="+.1%"), alt.Tooltip("old_hi:Q", title="95% range, high", format="+.1%")]
    cb = alt.Chart(c).transform_filter(in_sec)
    y = alt.Y("hazard:N", sort=HAZARDS, title=None, axis=alt.Axis(labelLimit=220, labelFontSize=12, labelColor=theme.TEXT, grid=False, ticks=False, domain=False))
    x = lambda f: alt.X(f, title="Change in reports, 2023 to 2024", axis=alt.Axis(format="+.0%", values=[-.5, -.25, 0, .25, .5, .75, 1]), scale=alt.Scale(domain=[-.6, 1.2], clamp=True, nice=False))
    change = alt.layer(
        cb.mark_bar(height=22, cursor="pointer", cornerRadius=4, color="#1e293b").encode(y=y, x=alt.value(0), x2=alt.value(330), tooltip=tt,
            opacity=alt.condition(haz, alt.value(1), alt.value(0.001))).add_params(haz),
        alt.Chart(pd.DataFrame({"v": [0]})).mark_rule(color="#475569").encode(x=x("v:Q")),
        cb.mark_rule(strokeWidth=4, color=AMBER, opacity=.35).encode(y=y, x=x("old_lo:Q"), x2="old_hi:Q"),
        cb.mark_circle(size=95, color=AMBER, opacity=1, cursor="pointer").encode(y=y, x=x("old_rules:Q"), tooltip=tt),
        cb.mark_point(size=95, shape="diamond", filled=False, strokeWidth=2.2, color=WHITE, cursor="pointer", opacity=1).encode(y=y, x=x("recorded:Q"), tooltip=tt),
    ).properties(width=330, height=330, title=head("What changed, and what only moved",
        "White diamond = as recorded. Amber dot = 2024 re-read under the old",
        "rules, with its 95% range. Click a row to load it everywhere.",
        "Hazards with under 30 reports in 2023 are left out.",
        "So what: across all industries, machinery's +33% and struck-or-pinned's",
        "−22% both shrink to within a few points of zero."))

    # trend
    q = D["series"].copy()
    lx = alt.X("quarter:T", title=None, axis=alt.Axis(format="%Y", tickCount="year", grid=False, labelFlush=False))
    ly = alt.Y("n:Q", title="Reports per quarter", scale=alt.Scale(zero=True), axis=alt.Axis(tickCount=6))
    col = alt.Color("line:N", scale=alt.Scale(domain=LINES, range=[WHITE, AMBER, CYAN]), legend=alt.Legend(title=None, orient="top", labelFontSize=12, symbolType="stroke", symbolStrokeWidth=3, columns=3, offset=4, labelLimit=240))
    lb = alt.Chart(q).transform_filter(in_sec).transform_filter(haz).encode(x=lx, y=ly, color=col)
    switch = pd.DataFrame({"d": ["2024-01-01"], "t": ["New codebook"]})
    trend = alt.layer(
        alt.Chart(switch).mark_rule(color="#94a3b8", strokeDash=[4, 4]).encode(x="d:T"),
        alt.Chart(switch).mark_text(align="right", dx=-6, fontSize=11.5, color=theme.MUTED).encode(x="d:T", y=alt.value(9), text="t:N"),
        lb.mark_line(strokeWidth=2.4).encode(strokeDash=alt.StrokeDash("line:N", scale=alt.Scale(domain=LINES, range=[[1, 0], [1, 0], [5, 4]]), legend=None)),
        lb.mark_circle(size=55, opacity=0).encode(tooltip=[alt.Tooltip("label:N", title="Quarter"), alt.Tooltip("line:N", title="Count"), alt.Tooltip("n:Q", title="Reports", format=",.0f")]),
    ).properties(width=430, height=304, title=alt.Title(alt.expr(heading.format("One yardstick")), fontSize=15, subtitle=[
        "So what: when the white line steps in 2024 and the amber one doesn't, the",
        "codebook moved, not the injuries. Compare years on one colored line."]))

    # placebo
    pl = D["placebo"].assign(kind=lambda d: np.where(d.year == 2024, "New codebook", "Same codebook"))
    pb = alt.Chart(pl).transform_filter(haz).encode(x=alt.X("year:O", title=None, axis=alt.Axis(labelAngle=0)))
    py = alt.Y("gap:Q", title="Recorded vs expected", axis=alt.Axis(format="+.0%", tickCount=6), scale=alt.Scale(domain=[-.4, .4], clamp=True))
    lift = "datum.gap >= 0"
    check = alt.layer(
        pb.mark_bar(size=26).encode(y=py, color=alt.Color("kind:N", scale=alt.Scale(domain=["Same codebook", "New codebook"], range=[SLATE, theme.PALETTE[2]]), legend=alt.Legend(title=None, orient="top", labelFontSize=12, symbolType="square", offset=4)),
            tooltip=[alt.Tooltip("year:O", title="Year"), alt.Tooltip("recorded:Q", title="Recorded", format=","), alt.Tooltip("estimated:Q", title="Expected from the year before's rules", format=",.0f"), alt.Tooltip("gap:Q", title="Gap", format="+.1%")]),
        alt.Chart(pd.DataFrame({"v": [0]})).mark_rule(color="#475569").encode(y="v:Q"),
        pb.transform_filter(lift).mark_text(dy=-8, fontSize=11, fontWeight=600, color=theme.TEXT).encode(y=py, text=alt.Text("gap:Q", format="+.0%")),
        pb.transform_filter("!(" + lift + ")").mark_text(dy=9, fontSize=11, fontWeight=600, color=theme.TEXT).encode(y=py, text=alt.Text("gap:Q", format="+.0%")),
    ).properties(width=350, height=250, title=alt.Title(alt.expr(heading.format("Does the method raise false alarms")), fontSize=15, subtitle=[
        "Same test in years when the codebook stayed put.", "So what: for machinery it stayed quiet for six years, then", "2024 broke the pattern."]))

    # which codes moved
    filed = [FOCUS, "Struck or pinned by objects", "Vehicles & mobile equipment", "Other hazards"]
    short = {"Caught, entangled in running powered equipment, normal operation": "Caught in it, normal operation",
             "Compressed between running equipment and other object(s)": "Squeezed between it and an object",
             "Struck by running powered equipment, during maintenance, cleaning, testing": "Struck during maintenance or cleaning",
             "Struck by running powered equipment, irregular movement, kick back": "Struck by kickback",
             "Struck by running powered equipment, n.e.c.": "Struck, other", "Struck by running powered equipment, unspecified": "Struck, unspecified"}
    m = D["moved"].assign(ord=lambda d: d.filed.map(filed.index), lab=lambda d: d.code_title.map(short) + "  (" + d.total.map("{:,}".format) + ")")
    order = m[m.filed == FOCUS].sort_values("share", ascending=False).lab.tolist()
    mb = alt.Chart(m).encode(y=alt.Y("lab:N", sort=order, title=None, axis=alt.Axis(labelLimit=280, labelFontSize=12, labelColor=theme.TEXT, grid=False, ticks=False, domain=False)))
    m_tt = [alt.Tooltip("code_title:N", title="New code"), alt.Tooltip("filed:N", title="Old rules would say"), alt.Tooltip("n:Q", title="Reports", format=","), alt.Tooltip("share:Q", title="Share", format=".0%")]
    moved = alt.layer(
        mb.mark_bar(size=24, cornerRadius=0, stroke=theme.BG).encode(x=alt.X("share:Q", stack="zero", title="How the old rules would file these 2024–25 reports", axis=alt.Axis(format=".0%", tickCount=5), scale=alt.Scale(domain=[0, 1])),
            order="ord:Q", color=alt.Color("filed:N", scale=alt.Scale(domain=filed, range=[theme.PALETTE[0], theme.PALETTE[6], theme.PALETTE[3], SLATE]), legend=alt.Legend(title=None, orient="top", labelFontSize=12, symbolType="square", columns=2, offset=4, labelLimit=240)), tooltip=m_tt),
        mb.transform_filter(alt.datum.filed == FOCUS).mark_text(align="left", dx=6, fontSize=12, fontWeight=700, color=theme.BG).encode(x=alt.value(0), text=alt.Text("share:Q", format=".0%")),
    ).properties(width=330, height=220, title=head("Where the extra machinery reports came from",
        "The new book's six “running powered equipment” codes (reports in brackets).",
        "So what: kickback and squeeze injuries used to count as struck or pinned."))

    # reader quality
    f = D["f1"]
    fb = alt.Chart(f).encode(y=y, x=alt.X("f1:Q", title="F1 score on 2023 reports (1 = perfect)", scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(tickCount=6)))
    a = D["table"].set_index(["test", "who"]).accuracy["2023 (old codebook)"]
    quality = alt.layer(
        alt.Chart(f.pivot(index="hazard", columns="who", values="f1").reset_index().rename(columns={"Text model": "a", "Keyword rules": "b"})).mark_rule(strokeWidth=3, color="#334155").encode(y=y, x=alt.X("b:Q"), x2="a:Q"),
        fb.mark_circle(size=100, opacity=1).encode(color=alt.Color("who:N", scale=alt.Scale(domain=["Text model", "Keyword rules"], range=[AMBER, SLATE]), legend=alt.Legend(title=None, orient="top", labelFontSize=12, offset=4)),
            tooltip=[alt.Tooltip("hazard:N", title="Hazard"), alt.Tooltip("who:N", title="Reader"), alt.Tooltip("f1:Q", title="F1", format=".2f"), alt.Tooltip("n:Q", title="2023 reports", format=",")]),
    ).properties(width=330, height=290, title=head("Can the reader be trusted?",
        f"It files {100 * a['Text model, old rules']:.0f}% of unseen 2023 reports the way they were recorded.",
        f"Keyword rules manage {100 * a['Keyword rules']:.0f}%, always guessing the top hazard {100 * a['Most common hazard']:.0f}%."))

    w = alt.Chart(D["terms"]).transform_filter(haz).encode(y=alt.Y("rank:O", axis=None))
    words = alt.layer(
        w.mark_bar(height=20, color=theme.PALETTE[0]).encode(x=alt.X("weight:Q", title="Model weight", scale=alt.Scale(zero=True), axis=alt.Axis(tickCount=5)), tooltip=[alt.Tooltip("term:N", title="Word or phrase"), alt.Tooltip("weight:Q", title="Weight", format=".1f")]),
        w.mark_text(align="right", dx=-8, fontSize=12.5, color=theme.TEXT).encode(x=alt.value(0), text="term:N"),
    ).properties(width=300, height=290, title=alt.Title(alt.expr(heading.format("Words that point to it")), fontSize=15, subtitle=[
        "The strongest words and phrases in the old-rules reader.", "A quick sense check: they should describe the hazard itself."]))

    row = lambda a, b, s: alt.hconcat(a, b, spacing=s).resolve_scale(color="independent", strokeDash="independent")
    return alt.vconcat(tile, row(change, trend, 55), row(moved, check, 60), row(quality, words, 150), spacing=36).add_params(sec).resolve_scale(color="independent").properties(
        title=alt.Title(meta["title"], fontSize=20, subtitle=[
            "Severe injury reports to federal OSHA from manufacturing, construction, transport, mining and utilities, January 2015 to November 2025.",
            "Pick an industry (tiles and top row) and a hazard (everything except the code breakdown and the score chart), or click a hazard in the first chart. Hover for numbers."]))


meta = {
    "day": 30, "date": "2026-12-30",
    "title": "Did Machine Injuries Really Jump by a Third, or Did the Codebook Change?",
    "summary": "",
    "dataset": "OSHA Severe Injury Reports, January 2015 to November 2025 (US federal OSHA): 67,146 injury narratives from manufacturing, construction, transport, mining and utilities",
    "chart_type": "Text-model audit dashboard: KPI tiles + recorded-vs-restated change plot + quarterly trend on one yardstick + false-alarm check + code breakdown",
    "tracks": ["nlp", "ml", "sql", "stats"],
    "skills": ["text classification", "TF-IDF (unigrams + bigrams)", "logistic regression", "scikit-learn", "keyword-rule and majority baselines",
               "time-based train/validation/test split", "accuracy / macro F1 / log loss", "structural-break analysis", "back-casting a restated series", "placebo test",
               "bootstrap confidence intervals", "model monitoring under label change", "DuckDB SQL", "CTEs", "window functions (LAG, RANK)", "CASE crosswalk", "KPI tiles",
               "dropdown-bound point selection", "expression titles", "linked views", "data-quality checks"],
}

PAGE_CSS = """<style>
  body { margin:0; background:#0b0f17; color:#e5e7eb; font-family:Inter, ui-sans-serif, system-ui, sans-serif; }
  #vis.vega-embed { display:block; width:max-content; margin:0 auto; padding-right:0; }
  #vis .chart-wrapper { display:flex; flex-direction:column; }
  #vis .vega-bindings { order:-1; position:sticky; top:0; left:0; z-index:5; display:flex; flex-wrap:wrap; gap:8px 22px; padding:12px 16px; background:#0b0f17; border-bottom:1px solid #1e293b; font-size:14px; max-width:calc(100vw - 32px); }
  #vis .vega-bind-name { color:#94a3b8; margin-right:6px; }
  #vis.vega-embed details { width:max-content; margin-left:16px; }
  #vis select { background:#111827; color:#e5e7eb; border:1px solid #334155; border-radius:8px; padding:7px 10px; font:600 13px Inter, sans-serif; }
</style>
</head>"""


def write_summary(D: dict) -> None:
    r = D["change"].query("sector == @SECTORS[0] and hazard == @FOCUS").iloc[0]
    meta["summary"] = (
        f"US industrial employers' severe injury reports show running-machinery injuries up {100 * r.recorded:.0f}% in 2024, the year the event codes were rewritten. "
        f"A text model that re-reads the 2024 narratives under the old rules finds a change of {pct(r.old_rules)} (95% range {pct(r.old_lo)} to {pct(r.old_hi)}), so the jump is mostly a relabeling.")


if __name__ == "__main__":
    if "--chart-only" in sys.argv:
        D = {k: pd.read_csv(HERE / f) for k, f in TABLES.items()}
    else:
        from model import build
        D = build()
        for k, f in TABLES.items():
            D[k].round(5).to_csv(HERE / f, index=False)
        pd.Series(D["quality"], name="value").rename_axis("check").to_csv(HERE / "quality.csv")
        (HERE / "model_info.json").write_text(json.dumps(D["extra"], indent=1, default=float) + "\n")
    write_summary(D)
    save_day(dashboard(D), __file__, meta)
    page = HERE / "chart.html"
    page.write_text(page.read_text().replace("</head>", PAGE_CSS, 1))
    print(meta["summary"])
