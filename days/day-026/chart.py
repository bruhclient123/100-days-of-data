"""Day 026 — New releases or old favorites: what do Netflix viewers actually watch?

A BI-style dashboard on four Netflix engagement reports (July 2023 to June 2025).
DuckDB SQL cleans the reports, groups viewing by how old each title is, follows the
same titles from one report to the next, and measures what happens to a show's
earlier seasons when a new season comes out. Altair draws it; openpyxl writes
summary.xlsx with working formulas.

    python days/day-026/chart.py
"""
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt
import duckdb
import numpy as np
import pandas as pd

import theme
from publish import save_day

HERE = Path(__file__).resolve().parent
BASE = "https://raw.githubusercontent.com/rfordatascience/tidytuesday/main/data/2025/2025-07-29"
REPORTS = ["Jul–Dec 2023", "Jan–Jun 2024", "Jul–Dec 2024", "Jan–Jun 2025"]
GROUPS = ["New this half", "Past 12 months", "Older Netflix titles", "No premiere date"]
COLORS = [theme.PALETTE[0], theme.PALETTE[1], theme.PALETTE[3], "#64748b"]
BINS = ["6–12 months", "12–18 months", "18–30 months", "Over 30 months"]
MIN_HOURS = 1e6          # hours are rounded to 100,000, so tiny shows would give noisy ratios
AMBER, SLATE = theme.PALETTE[4], "#64748b"

# ---------------------------------------------------------------- SQL
SQL_TITLES = """
CREATE TABLE titles AS
WITH stacked AS (
  SELECT 'TV' AS format, * FROM read_csv('{tv}',   all_varchar = true, nullstr = ['NA', ''])
  UNION ALL
  SELECT 'Film',         * FROM read_csv('{film}', all_varchar = true, nullstr = ['NA', ''])
),
clean AS (
  SELECT DISTINCT format, title, available_globally = 'Yes' AS global, release_date::DATE AS premiere,
         hours_viewed::DOUBLE AS hours, views::DOUBLE AS views,
         CASE report WHEN '2023Jul-Dec' THEN 0 WHEN '2024Jan-Jun' THEN 1
                     WHEN '2024Jul-Dec' THEN 2 WHEN '2025Jan-Jun' THEN 3 END AS half
  FROM stacked WHERE hours_viewed IS NOT NULL       -- drops repeated header and blank rows
),
aged AS (                                           -- age in half-years: 0 = premiered during this report
  SELECT *, (2 * 2023 + 1 + half) - (2 * year(premiere) + (month(premiere) > 6)::INT) AS age FROM clean
)
SELECT *, CASE WHEN age IS NULL THEN 'No premiere date' WHEN age = 0 THEN 'New this half'
               WHEN age <= 2 THEN 'Past 12 months' ELSE 'Older Netflix titles' END AS grp
FROM aged
"""

SQL_MIX = """
SELECT format, half, grp, count(*) AS titles, sum(hours) AS hours, sum(views) AS views
FROM titles GROUP BY ALL ORDER BY format, half, grp
"""

# hours a title keeps from one report to the next, by its age (0 hours if it left the report)
SQL_KEEP = """
WITH pairs AS (
  SELECT a.format, a.title, least(a.age, 6) AS age, a.age = 0 AND month(a.premiere) IN (1, 7) AS early,
         a.hours AS h0, coalesce(b.hours, 0) AS h1
  FROM titles a LEFT JOIN titles b
    ON b.format = a.format AND b.title = a.title AND b.premiere = a.premiere AND b.half = a.half + 1
  WHERE a.half < 3 AND a.age IS NOT NULL
)
SELECT format, age, {early} AS early, count(*) AS pairs, sum(h1) / sum(h0) AS kept FROM pairs
WHERE {where} GROUP BY ALL ORDER BY format, age
"""

SQL_SEASONS = r"""
CREATE TABLE seasons AS
WITH named AS (
  SELECT *, regexp_extract(title, '^(.*?): (?:Season|Part|Volume|Chapter|Book|Class|Series) (\d+)', ['series', 'n']) AS m
  FROM titles WHERE format = 'TV' AND premiere IS NOT NULL
)
SELECT m.series AS series, m.n::INT AS season, title, premiere, half, age, hours FROM named WHERE m.n <> ''
"""

# one row per show and pair of reports: the seasons already out, followed forward and back
SQL_LIFT = """
CREATE TABLE lift AS
WITH shows AS (                          -- shows whose latest season premiered before this report began
  SELECT series, half, max(season) AS last_season, min(age) AS age FROM seasons
  GROUP BY ALL HAVING min(age) >= 1
),
old AS (                                 -- hours for those same seasons, one report earlier and up to two later
  SELECT s.series, s.half, sum(a.hours) AS h0,
         sum(coalesce(p.hours, 0)) AS h_before, sum(coalesce(b.hours, 0)) AS h1, sum(coalesce(c.hours, 0)) AS h2
  FROM shows s
  JOIN seasons a ON a.series = s.series AND a.half = s.half
  LEFT JOIN seasons p ON p.title = a.title AND p.premiere = a.premiere AND p.half = a.half - 1
  LEFT JOIN seasons b ON b.title = a.title AND b.premiere = a.premiere AND b.half = a.half + 1
  LEFT JOIN seasons c ON c.title = a.title AND c.premiere = a.premiere AND c.half = a.half + 2
  GROUP BY ALL
),
launch AS (                              -- did anything for this show premiere in a given report?
  SELECT series, half, max(season) AS season, min(premiere) AS premiere, sum(hours) AS hours
  FROM seasons WHERE age = 0 GROUP BY ALL
)
SELECT s.series, s.half, s.age, s.last_season, o.h_before, o.h0, o.h1, o.h2,
       coalesce(n.season > s.last_season, false) AS new_season, n.premiere AS new_premiere, n.hours AS new_hours,
       n2.series IS NOT NULL AS launch_after,
       CASE WHEN s.age = 1 THEN '6–12 months' WHEN s.age = 2 THEN '12–18 months'
            WHEN s.age <= 4 THEN '18–30 months' ELSE 'Over 30 months' END AS gap
FROM shows s JOIN old o USING (series, half)
LEFT JOIN launch n  ON n.series  = s.series AND n.half  = s.half + 1
LEFT JOIN launch n2 ON n2.series = s.series AND n2.half = s.half + 2
WHERE s.half < 3 AND (n.series IS NULL OR n.season > s.last_season)   -- drop split seasons
"""


# ---------------------------------------------------------------- build
def lift_stats(L: pd.DataFrame, seed=26, reps=4000) -> dict:
    """Compare earlier seasons of renewed shows with shows of the same age, in the same pair of reports."""
    d = L[L.h0 >= MIN_HOURS].copy()
    d["ratio"] = d.h1 / d.h0
    ctl = d[~d.new_season].groupby(["half", "gap"]).ratio.median().rename("expected")
    d = d.merge(ctl, on=["half", "gap"])
    new, old = d[d.new_season].copy(), d[~d.new_season]
    new["extra"] = new.h1 - new.h0 * new.expected
    rng = np.random.default_rng(seed)

    def one(n, o):
        e = o.groupby(["half", "gap"]).ratio.median()
        x = pd.MultiIndex.from_frame(n[["half", "gap"]]).map(e).to_numpy(float)
        return (np.median(n.ratio), np.nanmedian(x), np.nanmedian(n.ratio / x), np.nansum(n.h1 - n.h0 * x) / n.new_hours.sum())

    shows_n, shows_o = [dict(list(g.groupby("series"))) for g in (new, old)]
    kn, ko = list(shows_n), list(shows_o)
    boot = []
    for _ in range(reps // 4):           # resample whole shows, since a show can appear more than once
        boot.append(one(pd.concat([shows_n[k] for k in rng.choice(kn, len(kn))]), pd.concat([shows_o[k] for k in rng.choice(ko, len(ko))])))
    lo, hi = np.percentile(boot, [2.5, 97.5], axis=0)
    est = one(new, old)
    return {"rows": d, "new": new, "old": old, "est": est, "lo": lo, "hi": hi,
            "n_events": len(new), "n_shows": len(kn), "n_ctl": len(old), "n_ctl_shows": len(ko)}


def event_path(d: pd.DataFrame) -> pd.DataFrame:
    """Median hours for earlier seasons, indexed to the report before the new season (=100)."""
    out = []
    rules = {-2: (d.half >= 1) & (d.age >= 2) & (d.h_before > 0), 0: d.h0 > 0, 1: (d.half <= 1) & ~d.launch_after}
    cols = {-2: "h_before", 0: "h1", 1: "h2"}
    for k, keep in rules.items():
        s = d[keep].assign(v=lambda x: 100 * x[cols[k]] / x.h0)
        n = s[s.new_season]
        w = n.groupby(["half", "gap"]).size().rename("w")
        o = s[~s.new_season].merge(w.reset_index(), on=["half", "gap"])
        o["w"] = o.w / o.groupby(["half", "gap"]).v.transform("size")      # same report and age mix as the renewed shows
        o = o.sort_values("v")
        med = o.v.iloc[np.searchsorted(o.w.cumsum(), o.w.sum() / 2)]
        out += [(k, "New season", n.v.median(), len(n)), (k, "No new season", med, len(o))]
    out += [(-1, "New season", 100.0, int(d.new_season.sum())), (-1, "No new season", 100.0, int((~d.new_season).sum()))]
    return pd.DataFrame(out, columns=["step", "who", "index", "n"]).sort_values(["who", "step"])


def build() -> dict:
    con = duckdb.connect()
    with tempfile.TemporaryDirectory() as tmp:
        files = {}
        for key, name in (("tv", "shows.csv"), ("film", "movies.csv")):
            files[key] = str(Path(tmp) / name)
            urllib.request.urlretrieve(f"{BASE}/{name}", files[key])
        raw = pd.concat([pd.read_csv(files["tv"]).assign(format="TV"), pd.read_csv(files["film"]).assign(format="Film")])
        con.execute(SQL_TITLES.format(**files))
    con.execute(SQL_SEASONS)
    con.execute(SQL_LIFT)
    q = lambda s: con.sql(s).df()
    good = raw[pd.to_numeric(raw.hours_viewed, errors="coerce").notna()]
    quality = {
        "rows_in_files": len(raw), "header_or_blank_rows": len(raw) - len(good), "exact_duplicates": int(good.duplicated().sum()),
        "title_rows": q("SELECT count(*) n FROM titles").n[0], "no_premiere_date": q("SELECT count(*) n FROM titles WHERE age IS NULL").n[0],
        "same_title_twice_in_report": q("SELECT count(*) n FROM (SELECT 1 FROM titles GROUP BY format, half, title HAVING count(*) > 1)").n[0],
        "titles_dated_in_some_reports_only": q("SELECT count(*) n FROM (SELECT 1 FROM titles GROUP BY format, title HAVING count(premiere) BETWEEN 1 AND count(*) - 1)").n[0],
        "no_runtime": int(good.runtime.isna().sum()), "premiere_after_report": q("SELECT count(*) n FROM titles WHERE age < 0").n[0],
    }
    mix = q(SQL_MIX)
    assert abs(mix.hours.sum() - good.drop_duplicates().hours_viewed.sum()) < 1
    keep = pd.concat([q(SQL_KEEP.format(early="false", where="true")), q(SQL_KEEP.format(early="true", where="early"))])
    L = q("SELECT * FROM lift ORDER BY half, series")
    S = lift_stats(L)
    top = q("""
      SELECT t.format, t.half, t.grp, t.title, t.premiere, t.hours, t.views, p.hours AS prev FROM titles t
      LEFT JOIN titles p ON p.format = t.format AND p.title = t.title AND p.premiere IS NOT DISTINCT FROM t.premiere AND p.half = t.half - 1
      QUALIFY row_number() OVER (PARTITION BY t.format, t.half, t.grp ORDER BY t.hours DESC) <= 12""")
    conc = q("""
      WITH r AS (SELECT half, hours, row_number() OVER (PARTITION BY half ORDER BY hours DESC) AS rk, count(*) OVER (PARTITION BY half) AS n,
                 sum(hours) OVER (PARTITION BY half) AS tot FROM titles)
      SELECT half, sum(hours) FILTER (rk <= 100) / any_value(tot) AS top100, sum(hours) FILTER (rk <= n * .1) / any_value(tot) AS top10pct FROM r GROUP BY half ORDER BY half""")
    xcheck = q("SELECT sum(hours) FILTER (premiere < DATE '2024-01-01') / sum(hours) AS s FROM titles WHERE half = 3 AND premiere IS NOT NULL").s[0]
    cover = q("SELECT (SELECT sum(hours) FROM seasons) / sum(hours) AS s FROM titles WHERE format = 'TV' AND premiere IS NOT NULL").s[0]
    return {"quality": quality, "mix": mix, "keep": keep, "S": S, "path": event_path(S["rows"]), "top": top, "conc": conc,
            "xcheck": xcheck, "cover": cover}


# ---------------------------------------------------------------- KPI table
def kpis(mix: pd.DataFrame) -> pd.DataFrame:
    """Numbers for the tiles, for each format filter and report."""
    out = []
    for f in ["All", "TV", "Film"]:
        p = mix[mix.format.eq(f) | (f == "All")].pivot_table(index="half", columns="grp", values="hours", aggfunc="sum")[GROUPS]
        tot = p.sum(axis=1)
        for h in range(4):
            out.append((f, h, 0, "Hours watched", tot[h] / 1e9, (tot[h] / tot[h - 1] - 1) * 100 if h else np.nan))
            for i, g in enumerate(GROUPS[:1] + GROUPS[2:], 1):
                s = 100 * p[g] / tot
                out.append((f, h, i, ["", "From titles new this half", "From older Netflix titles", "From titles with no premiere date"][i], s[h], s[h] - s[h - 1] if h else np.nan))
    k = pd.DataFrame(out, columns=["fmt", "half", "tile", "label", "value", "delta"])
    k["report"] = k.half.map(dict(enumerate(REPORTS)))
    k["big"] = np.where(k.tile == 0, k.value.map("{:.1f}bn".format), k.value.map("{:.0f}%".format))
    sign = k.delta.map(lambda d: "" if pd.isna(d) else ("+" if d >= 0 else "−") + f"{abs(d):.1f}")
    k["note"] = np.where(k.delta.isna(), "first report, nothing to compare", sign + np.where(k.tile == 0, "%", " points") + " vs previous half")
    return k


# ---------------------------------------------------------------- Excel
def save_excel(D: dict) -> None:
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    kpi, piv, lif, dat = wb.active, wb.create_sheet("Pivot"), wb.create_sheet("New season lift"), wb.create_sheet("Data")
    kpi.title = "KPI"

    def header(ws, row, names, width=19):
        for j, n in enumerate(names, 1):
            c = ws.cell(row, j, n)
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="4C3FBF")
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[get_column_letter(j)].width = width
        ws.row_dimensions[row].height = 34
        ws.freeze_panes = ws.cell(row + 1, 2)

    header(dat, 1, ["Report", "Format", "Title group", "Titles", "Hours viewed", "Views"])
    for r in D["mix"].itertuples(index=False):
        dat.append([REPORTS[r.half], r.format, r.grp, int(r.titles), r.hours, r.views])
        for j in (4, 5, 6):
            dat.cell(dat.max_row, j).number_format = "#,##0"
    n = dat.max_row
    dat.auto_filter.ref = f"A1:F{n}"
    R = {c: f"Data!${c}$2:${c}${n}" for c in "ABCDEF"}

    kpi["A1"], kpi["A2"], kpi["B2"] = "Viewing KPI scorecard", "Format (All, TV, Film):", "All"
    kpi["A1"].font, kpi["B2"].font, kpi["B2"].fill = Font(bold=True, size=14), Font(bold=True), PatternFill("solid", fgColor="FFF2CC")
    dv = DataValidation(type="list", formula1='"All,TV,Film"')
    kpi.add_data_validation(dv)
    dv.add("B2")
    header(kpi, 4, ["Report", "Hours viewed", "Change vs previous half", "Titles", *[f"{g}, % of hours" for g in GROUPS]])
    pick = 'IF($B$2="All","*",$B$2)'
    for i, rep in enumerate(REPORTS):
        r = 5 + i
        kpi.cell(r, 1, rep)
        kpi.cell(r, 2, f"=SUMIFS({R['E']},{R['A']},$A{r},{R['B']},{pick})").number_format = "#,##0"
        if i:
            kpi.cell(r, 3, f"=B{r}/B{r - 1}-1").number_format = "+0.0%;-0.0%"
        kpi.cell(r, 4, f"=SUMIFS({R['D']},{R['A']},$A{r},{R['B']},{pick})").number_format = "#,##0"
        for j, g in enumerate(GROUPS, 5):
            kpi.cell(r, j, f'=SUMIFS({R["E"]},{R["A"]},$A{r},{R["B"]},{pick},{R["C"]},"{g}")/$B{r}').number_format = "0.0%"

    piv["A1"] = "Hours viewed (millions) by title group, format and report"
    piv["A1"].font = Font(bold=True, size=14)
    header(piv, 3, ["Title group", "Format", *REPORTS, "Change, first to last"])
    r = 4
    for g in GROUPS:
        for f in ("TV", "Film"):
            piv.cell(r, 1, g), piv.cell(r, 2, f)
            for j in range(3, 7):
                L = get_column_letter(j)
                piv.cell(r, j, f"=SUMIFS({R['E']},{R['A']},{L}$3,{R['B']},$B{r},{R['C']},$A{r})/1000000").number_format = "#,##0"
            piv.cell(r, 7, f"=F{r}/C{r}-1").number_format = "+0.0%;-0.0%"
            r += 1
    piv.cell(r, 1, "Total").font = Font(bold=True)
    for j in range(3, 7):
        L = get_column_letter(j)
        c = piv.cell(r, j, f"=SUM({L}4:{L}{r - 1})")
        c.number_format, c.font = "#,##0", Font(bold=True)
    piv.cell(r, 7, f"=F{r}/C{r}-1").number_format = "+0.0%;-0.0%"
    total_row = r

    header(lif, 1, ["Show", "Report with new season", "Age of latest season at start of half", "Earlier seasons, hours before", "Earlier seasons, hours after",
                    "After ÷ before", "Typical ratio, no new season", "Extra hours", "New season, hours"])
    ev = D["S"]["new"].sort_values("extra", ascending=False)
    for i, e in enumerate(ev.itertuples(), 2):
        for j, (v, f) in enumerate([(e.series, "@"), (REPORTS[e.half + 1], "@"), (e.gap, "@"), (e.h0, "#,##0"), (e.h1, "#,##0"), (f"=E{i}/D{i}", "0.00"),
                                    (round(e.expected, 6), "0.00"), (f"=E{i}-D{i}*G{i}", "#,##0"), (e.new_hours, "#,##0")], 1):
            lif.cell(i, j, v).number_format = f
    m = len(ev) + 1
    lif.cell(m + 1, 1, "Total / median").font = Font(bold=True)
    for L, fn, f in (("D", "SUM", "#,##0"), ("E", "SUM", "#,##0"), ("F", "MEDIAN", "0.00"), ("G", "MEDIAN", "0.00"), ("H", "SUM", "#,##0"), ("I", "SUM", "#,##0")):
        c = lif[f"{L}{m + 1}"]
        c.value, c.number_format, c.font = f"={fn}({L}2:{L}{m})", f, Font(bold=True)
    lif.column_dimensions["A"].width = 38
    path = HERE / "summary.xlsx"
    wb.save(path)

    office = shutil.which("soffice")
    if not office:
        print("LibreOffice not found: formulas saved but not checked")
        return
    with tempfile.TemporaryDirectory() as tmp:       # recalculate, so values show in any previewer, then check against pandas
        subprocess.run([office, "--headless", "--convert-to", "xlsx", "--outdir", tmp, str(path)], check=True, capture_output=True)
        v = load_workbook(Path(tmp) / "summary.xlsx", data_only=True)
        shutil.copy(Path(tmp) / "summary.xlsx", path)
    k = kpis(D["mix"]).query("fmt == 'All'").pivot(index="half", columns="tile", values="value")
    for i in range(4):
        assert abs(v["KPI"].cell(5 + i, 2).value / 1e9 - k.loc[i, 0]) < 1e-6
        for col, tile in ((5, 1), (7, 2), (8, 3)):
            assert abs(v["KPI"].cell(5 + i, col).value * 100 - k.loc[i, tile]) < 1e-6
        assert abs(v["Pivot"].cell(total_row, 3 + i).value / 1e3 - k.loc[i, 0]) < 1e-6
    assert abs(v["New season lift"].cell(m + 1, 6).value - D["S"]["est"][0]) < 1e-6
    assert abs(v["New season lift"].cell(m + 1, 8).value - ev.extra.sum()) < 100
    print("summary.xlsx matches pandas")


# ---------------------------------------------------------------- charts
def dashboard(D: dict) -> alt.ConcatChart:
    S, (med_new, med_old, mult, share) = D["S"], D["S"]["est"]
    fmt = alt.param("fmt", value="All", bind=alt.binding_select(options=["All", "TV", "Film"], name="Format  "))
    rep = alt.param("rep", value=REPORTS[-1], bind=alt.binding_select(options=REPORTS, name="Report  "))
    show = alt.param("find", value="", bind=alt.binding(input="search", placeholder="e.g. Bridgerton", name="Find a show  "))
    pick = alt.selection_point(name="grp_pick", fields=["grp"])
    in_fmt = "fmt == 'All' || datum.format == fmt"
    color = alt.Color("grp:N", scale=alt.Scale(domain=GROUPS, range=COLORS), sort=GROUPS,
                      legend=alt.Legend(title=None, orient="top", labelFontSize=12, symbolType="square", offset=6))

    # tiles
    k = kpis(D["mix"])
    tiles = alt.Chart(k).transform_filter("datum.fmt == fmt && datum.report == rep")
    tx = alt.X("tile:O", axis=None, scale=alt.Scale(paddingInner=0.04, paddingOuter=0))
    tile = alt.layer(
        tiles.mark_rect(cornerRadius=10, fill="#111827", stroke=theme.GRID).encode(x=tx, y=alt.value(0), y2=alt.value(104)),
        tiles.mark_text(align="center", fontSize=12.5, color=theme.MUTED).encode(x=tx, y=alt.value(20), text="label:N"),
        tiles.mark_text(align="center", fontSize=31, fontWeight=800, color=theme.TEXT).encode(x=tx, y=alt.value(53), text="big:N"),
        tiles.mark_text(align="center", fontSize=12, color=theme.MUTED).encode(x=tx, y=alt.value(86), text="note:N"),
    ).properties(width=1010, height=104)

    # where the hours go
    p = D["mix"].assign(report=lambda d: d.half.map(dict(enumerate(REPORTS))), order=lambda d: d.grp.map(GROUPS.index))
    a = k[(k.fmt == "All") & (k.half == 3)].set_index("tile").value
    stack = alt.Chart(p).transform_filter(in_fmt).transform_aggregate(
        hours="sum(hours)", titles="sum(titles)", groupby=["report", "grp", "order"]).transform_joinaggregate(
        total="sum(hours)", groupby=["report"]).transform_calculate(share="datum.hours / datum.total", bn="datum.hours / 1e9").transform_stack(
        stack="bn", as_=["y0", "y1"], groupby=["report"], sort=[alt.SortField("order")]).transform_calculate(mid="(datum.y0 + datum.y1) / 2")
    sx = alt.X("report:N", sort=REPORTS, title=None, axis=alt.Axis(labelAngle=0, labelFontSize=12), scale=alt.Scale(paddingInner=.22))
    bars = alt.layer(
        stack.mark_bar(cornerRadius=0, cursor="pointer", stroke=theme.BG, strokeWidth=1).encode(
            x=sx, y=alt.Y("y0:Q", title="Hours watched, billions"), y2="y1:Q", color=color,
            opacity=alt.condition(pick, alt.value(1), alt.value(.25)),
            tooltip=[alt.Tooltip("grp:N", title="Group"), alt.Tooltip("report:N", title="Report"), alt.Tooltip("bn:Q", title="Hours, billions", format=".1f"),
                     alt.Tooltip("share:Q", title="Share of hours", format=".1%"), alt.Tooltip("titles:Q", title="Titles", format=",")]).add_params(pick),
        stack.mark_text(fontSize=12, fontWeight=700, color=theme.BG).encode(x=sx, y=alt.Y("mid:Q"), text=alt.Text("share:Q", format=".0%")),
    ).properties(width=400, height=310, title=alt.Title("Where the hours go", fontSize=15, subtitle=[
        f"So what: in the latest report, titles new that half were {a[1]:.0f}% of",
        "hours. Most viewing goes to things that were already there."]))

    # top titles
    t = D["top"].assign(report=lambda d: d.half.map(dict(enumerate(REPORTS))), mil=lambda d: d.hours / 1e6,
                        short=lambda d: d.title.str.split(" // ").str[0], premiere=lambda d: d.premiere.astype(str).replace("NaT", "not given"),
                        change=lambda d: np.where(d.prev.isna(), "not in previous report", ((d.hours / d.prev - 1) * 100).map(lambda x: f"{x:+.0f}%".replace("-", "−"))))
    t["views_m"] = t.views / 1e6
    ranked = alt.Chart(t[["format", "report", "grp", "title", "short", "premiere", "mil", "views_m", "change"]]).transform_filter(in_fmt).transform_filter("datum.report == rep").transform_filter(pick).transform_window(
        rank="row_number()", sort=[alt.SortField("mil", order="descending")]).transform_filter("datum.rank <= 12")
    ty = alt.Y("rank:O", title=None, axis=None)
    tt = [alt.Tooltip("title:N", title="Title"), alt.Tooltip("grp:N", title="Group"), alt.Tooltip("premiere:N", title="Premiere"),
          alt.Tooltip("mil:Q", title="Hours, millions", format=",.1f"), alt.Tooltip("views_m:Q", title="Views, millions", format=",.1f"), alt.Tooltip("change:N", title="Hours vs previous half")]
    leaders = alt.layer(
        ranked.mark_bar(height=15).encode(x=alt.X("mil:Q", title="Hours watched, millions", axis=alt.Axis(tickCount=5)), y=ty, color=alt.Color("grp:N", scale=alt.Scale(domain=GROUPS, range=COLORS), legend=None), tooltip=tt),
        ranked.mark_text(align="right", dx=-7, fontSize=11.5, limit=225, color=theme.TEXT).encode(x=alt.value(0), y=ty, text="short:N", tooltip=tt),
        ranked.mark_text(align="left", dx=5, fontSize=11, color=theme.MUTED).encode(x="mil:Q", y=ty, text=alt.Text("mil:Q", format=",.0f")),
    ).properties(width=285, height=310, title=alt.Title(alt.expr("'Top 12, ' + rep + (fmt == 'All' ? '' : ', ' + fmt)"), fontSize=15, subtitle=[
        "Click a color in the bars on the left to list only that group.", "Double-click to clear. A season counts as one title."]))

    # hours kept
    kp = D["keep"].assign(lab=lambda d: d.age.map({0: "New", 6: "2½+ years"}).fillna(""))
    line = kp[~kp.early]
    names = "datum.value == 0 ? 'New' : datum.value == 6 ? '6+' : datum.value"
    dom = alt.Scale(domain=["TV", "Film"], range=[theme.PALETTE[6], theme.PALETTE[2]])
    kt = [alt.Tooltip("format:N", title="Format"), alt.Tooltip("age:Q", title="Age, half-years"), alt.Tooltip("kept:Q", title="Hours kept next half", format=".0%"), alt.Tooltip("pairs:Q", title="Title pairs", format=",")]
    kb = alt.Chart(line).encode(x=alt.X("age:Q", title="Age of the title, in half-years", axis=alt.Axis(labelExpr=names, values=list(range(7)), grid=False), scale=alt.Scale(domain=[-.25, 6.25])),
                                y=alt.Y("kept:Q", title="Hours in the next report ÷ this one", axis=alt.Axis(format=".0%", tickCount=6), scale=alt.Scale(domain=[0, 1.05])),
                                color=alt.Color("format:N", scale=dom, legend=alt.Legend(title=None, orient="bottom-right", labelFontSize=12)),
                                opacity=alt.condition("fmt == 'All' || datum.format == fmt", alt.value(1), alt.value(.15)))
    e = kp[kp.early].set_index("format").kept
    kept = alt.layer(
        alt.Chart(pd.DataFrame({"y": [1]})).mark_rule(color="#475569", strokeDash=[4, 4]).encode(y="y:Q"),
        kb.mark_line(strokeWidth=2.5), kb.mark_circle(size=70, opacity=1).encode(tooltip=kt),
        alt.Chart(kp[kp.early]).mark_point(shape="diamond", size=110, filled=False, strokeWidth=2).encode(x="age:Q", y="kept:Q", color=alt.Color("format:N", scale=dom), tooltip=kt),
    ).resolve_scale(color="shared").properties(width=400, height=270, title=alt.Title("How fast a title fades", fontSize=15, subtitle=[
        "So what: most of the drop comes right after launch, then it levels off.",
        f"Diamonds: January and July launches only, which keep about {100 * e.mean():.0f}%."]))

    # event path
    ep = D["path"]
    who = alt.Scale(domain=["New season", "No new season"], range=[AMBER, "#94a3b8"])
    en = "datum.value == -2 ? 'Two before' : datum.value == -1 ? 'Half before' : datum.value == 0 ? 'New season out' : 'Half after'"
    eb = alt.Chart(ep).encode(x=alt.X("step:Q", title=None, axis=alt.Axis(values=[-2, -1, 0, 1], labelExpr=en, grid=False, labelFontSize=11), scale=alt.Scale(domain=[-2.25, 1.25])),
                              y=alt.Y("index:Q", title="Earlier seasons' hours (half before = 100)", scale=alt.Scale(domain=[0, 260])),
                              color=alt.Color("who:N", scale=who, legend=alt.Legend(title=None, orient="top-left", labelFontSize=12)))
    after = ep[(ep.step == 1) & (ep.who == "New season")]["index"].iloc[0]
    path = alt.layer(eb.mark_line(strokeWidth=2.5), eb.mark_circle(size=80, opacity=1).encode(tooltip=[
        alt.Tooltip("who:N", title="Shows"), alt.Tooltip("index:Q", title="Median, half before = 100", format=".0f"), alt.Tooltip("n:Q", title="Shows compared", format=",")]),
        eb.transform_filter("datum.step >= 0 && datum.who == 'New season'").mark_text(dy=-13, fontSize=12, fontWeight=700).encode(text=alt.Text("index:Q", format=".0f")),
        eb.transform_filter("datum.step >= 0 && datum.who != 'New season'").mark_text(dy=15, fontSize=12, fontWeight=700).encode(text=alt.Text("index:Q", format=".0f")),
    ).properties(width=440, height=270, title=alt.Title("What a new season does to the old ones (TV)", fontSize=15, subtitle=[
        "So what: the lift is big but short. Both groups were on the same path before.",
        f"A half later the old seasons are below where they began ({after:.0f} vs 100)."]))

    # each show
    n, o = S["new"], S["old"]
    pts = n.assign(shown=lambda d: d.ratio.clip(.1, 12), report=lambda d: (d.half + 1).map(dict(enumerate(REPORTS))), b=lambda d: d.h0 / 1e6, a=lambda d: d.h1 / 1e6, nh=lambda d: d.new_hours / 1e6, j=np.random.default_rng(4).uniform(-.5, .5, len(n)))[
        ["series", "gap", "report", "b", "a", "nh", "ratio", "shown", "expected", "j"]]
    ctl = o.groupby("gap").ratio.quantile([.25, .5, .75]).unstack().reset_index().set_axis(["gap", "q1", "med", "q3"], axis=1)
    ctl["n"] = ctl.gap.map(o.gap.value_counts())
    nm = n.groupby("gap").ratio.agg(med="median", n="size").reset_index()
    gy = alt.Y("gap:N", sort=BINS, title="Age of the latest season when the half began", axis=alt.Axis(labelFontSize=12, titlePadding=14, grid=False))
    lx = alt.X("shown:Q", scale=alt.Scale(type="log", domain=[.1, 12], nice=False), title="Earlier seasons' hours after ÷ before (1 = no change, log scale; dots on the left edge fell to a tenth or less)",
               axis=alt.Axis(values=[.1, .25, .5, 1, 2, 4, 8], format="~g"))
    hit = "find != '' && indexof(lower(datum.series), lower(find)) >= 0"
    seasons = alt.layer(
        alt.Chart(pd.DataFrame({"v": [1]})).mark_rule(color="#475569", strokeDash=[4, 4]).encode(x=alt.X("v:Q")),
        alt.Chart(ctl).mark_bar(height=46, color="#334155", cornerRadius=4, opacity=.7).encode(y=gy, x="q1:Q", x2="q3:Q", tooltip=[
            alt.Tooltip("gap:N", title="No new season, age"), alt.Tooltip("med:Q", title="Median ratio", format=".2f"), alt.Tooltip("q1:Q", title="Lower quartile", format=".2f"), alt.Tooltip("q3:Q", title="Upper quartile", format=".2f"), alt.Tooltip("n:Q", title="Shows compared", format=",")]),
        alt.Chart(ctl).mark_tick(thickness=3, size=46, color="#94a3b8").encode(y=gy, x="med:Q"),
        alt.Chart(pts).mark_circle(stroke=theme.BG, strokeWidth=.6).encode(
            x=lx, y=gy, yOffset=alt.YOffset("j:Q", scale=alt.Scale(domain=[-.95, .95])), color=alt.condition(hit, alt.value(theme.PALETTE[2]), alt.value(AMBER)),
            size=alt.condition(hit, alt.value(260), alt.Size("b:Q", scale=alt.Scale(type="sqrt", range=[25, 420]), legend=None)),
            opacity=alt.condition("find == '' || (" + hit + ")", alt.value(.72), alt.value(.12)),
            tooltip=[alt.Tooltip("series:N", title="Show"), alt.Tooltip("report:N", title="New season in"), alt.Tooltip("b:Q", title="Earlier seasons before, m hours", format=",.1f"),
                     alt.Tooltip("a:Q", title="Earlier seasons after, m hours", format=",.1f"), alt.Tooltip("ratio:Q", title="After ÷ before", format=".2f"),
                     alt.Tooltip("expected:Q", title="Typical without a new season", format=".2f"), alt.Tooltip("nh:Q", title="New season itself, m hours", format=",.1f")]),
        alt.Chart(nm).mark_tick(thickness=3, size=46, color=theme.TEXT).encode(y=gy, x="med:Q"),
        alt.Chart(nm).mark_text(dy=-31, fontSize=12, fontWeight=700, color=theme.TEXT).encode(y=gy, x="med:Q", text=alt.Text("med:Q", format=".1f")),
    ).properties(width=880, height=330, title=alt.Title("The longer the wait, the bigger the comeback", fontSize=15, subtitle=[
        f"Each amber dot is a show that got a new season ({S['n_events']} launches); size = hours its earlier seasons had before. White line = median. Gray box = middle half of shows with no new season.",
        "So what: promote the earlier seasons hardest when a show returns after a long break. Type a name in the search box to find a show."]))

    return alt.concat(tile, alt.hconcat(bars, leaders, spacing=30).resolve_scale(color="independent"),
                       alt.hconcat(kept, path, spacing=55).resolve_scale(color="independent"), seasons, spacing=34, columns=1, align="none").add_params(fmt, rep, show).resolve_scale(
        color="independent", size="independent").properties(title=alt.Title(meta["title"], fontSize=20, subtitle=[
            "Four Netflix engagement reports, July 2023 to June 2025. Pick a format and a report in the dropdowns to update the tiles, bars and list.",
            "Click a color in the bars to see its top titles, and search for a show to find it in the last chart. Hover anything for the numbers."]))


meta = {
    "day": 26, "date": "2026-12-26",
    "title": "New Releases or Old Favorites: What Do Netflix Viewers Actually Watch?",
    "summary": "",
    "dataset": "Netflix engagement reports, July 2023 to June 2025 (Netflix via TidyTuesday 2025-07-29): hours viewed for every title in four half-year reports",
    "chart_type": "KPI dashboard: tiles + stacked bars with drill-down + title-decay curve + new-season event study + show-level lift plot",
    "tracks": ["bi", "sql", "stats"],
    "skills": ["KPI tiles", "dropdown parameters", "search-box parameter", "click selection across views", "drill-down", "transform_stack", "transform_window",
               "expression titles", "yOffset jitter", "DuckDB SQL", "CTEs", "self-joins", "window functions (ROW_NUMBER, QUALIFY)", "regular expressions",
               "conditional aggregation (FILTER)", "cohort decay", "matched comparison", "event study with pre-trend check", "cluster bootstrap",
               "data-quality checks", "Excel formulas (openpyxl)"],
}

# dropdowns above the chart, in the page's own colors
PAGE_CSS = """<style>
  body { margin:0; background:#0b0f17; color:#e5e7eb; font-family:Inter, ui-sans-serif, system-ui, sans-serif; }
  #vis.vega-embed { display:block; width:max-content; margin:0 auto; padding-right:0; }
  #vis .chart-wrapper { display:flex; flex-direction:column; }
  #vis .vega-bindings { order:-1; position:sticky; top:0; left:0; z-index:5; display:flex; flex-wrap:wrap; gap:8px 22px; padding:12px 16px; background:#0b0f17; border-bottom:1px solid #1e293b; font-size:14px; max-width:calc(100vw - 32px); }
  #vis .vega-bind-name { color:#94a3b8; margin-right:6px; }
  #vis select, #vis input { background:#111827; color:#e5e7eb; border:1px solid #334155; border-radius:8px; padding:7px 10px; font:600 13px Inter, sans-serif; }
</style>
</head>"""


def write_summary(D: dict) -> None:
    k = kpis(D["mix"]).query("fmt == 'All' and half == 3").set_index("tile").value
    p = D["path"].query("step == 0").set_index("who")["index"]
    meta["summary"] = (
        f"Titles that premiered in the first half of 2025 were only {k[1]:.0f}% of the {k[0]:.0f} billion hours watched on Netflix in that report. "
        f"When a show got a new season, the hours on its earlier seasons rose to a median {p["New season"] / 100:.1f} times the half before, "
        f"while similar shows without one slipped to {p["No new season"] / 100:.1f} times.")


def save_data(D: dict) -> None:
    D["mix"].assign(report=D["mix"].half.map(dict(enumerate(REPORTS)))).to_csv(HERE / "mix.csv", index=False)
    D["top"].to_csv(HERE / "top_titles.csv", index=False)
    D["keep"].to_csv(HERE / "hours_kept.csv", index=False)
    D["path"].to_csv(HERE / "event_path.csv", index=False)
    D["S"]["rows"].drop(columns="launch_after").to_csv(HERE / "season_lift.csv", index=False)
    pd.Series(D["quality"], name="value").rename_axis("check").to_csv(HERE / "quality.csv")


if __name__ == "__main__":
    D = build()
    save_data(D)
    save_excel(D)
    write_summary(D)
    save_day(dashboard(D), __file__, meta)
    page = HERE / "chart.html"
    page.write_text(page.read_text().replace("</head>", PAGE_CSS, 1))
    pd.set_option("display.width", 220, "display.max_columns", 30, "display.max_rows", 100)
    S = D["S"]
    print(json.dumps(D["quality"], default=int, indent=1), D["xcheck"], D["cover"])
    print(kpis(D["mix"])[["fmt", "report", "label", "value", "delta"]], D["mix"].groupby(["half", "grp"]).titles.sum().unstack(), D["keep"], D["conc"], D["path"], sep="\n")
    print({q: S[q] for q in ("est", "lo", "hi", "n_events", "n_shows", "n_ctl", "n_ctl_shows")})
    print((S["new"].ratio > 1).mean(), (S["old"].ratio > 1).mean(), S["new"][["h0", "h1", "extra", "new_hours"]].sum() / 1e9)
    print(S["new"].groupby("gap").ratio.agg(["median", "size"]), S["old"].groupby("gap").ratio.agg(["median", "size"]))
    print(S["new"].sort_values("extra", ascending=False).head(12)[["series", "half", "gap", "h0", "h1", "ratio", "expected", "new_hours"]])
    print(S["new"].groupby(S["new"].half).ratio.median(), S["new"].extra.nlargest(5).sum() / S["new"].extra.sum(), (S["new"].ratio > 12).sum(), (S["new"].ratio < .1).sum())
    late = S["rows"].query("half <= 1 and not launch_after")     # shows that can be followed a half further
    for who, g in late.groupby("new_season"):
        one = g.drop_duplicates("series")
        rng = np.random.default_rng(1)
        bs = [np.median(rng.choice(g.h2 / g.h0, len(g))) for _ in range(2000)]
        print(who, len(g), len(one), "same half", (g.h1 / g.h0).median(), "half after", (g.h2 / g.h0).median(), np.percentile(bs, [2.5, 97.5]))
    print(meta["summary"])
