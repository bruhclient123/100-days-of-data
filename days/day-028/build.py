"""Day 028 — Who pays the health bill? A who-pays dashboard for 184 countries, 2000-2023.

DuckDB SQL reshapes the WHO spending files, joins population and region, rolls the
numbers up with GROUPING SETS and splits the change in households' bill into three
drivers. openpyxl writes summary.xlsx with working formulas, and chart.template.html
draws the dashboard with D3 and Observable Plot.

    python days/day-028/build.py            # full build
    python days/day-028/build.py --stats    # print the numbers only
"""
import json
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import duckdb
import numpy as np
import pandas as pd

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
RAW = "https://raw.githubusercontent.com"
SOURCES = {
    "health_spending.csv": f"{RAW}/rfordatascience/tidytuesday/main/data/2026/2026-04-21/health_spending.csv",
    "financing_schemes.csv": f"{RAW}/rfordatascience/tidytuesday/main/data/2026/2026-04-21/financing_schemes.csv",
    "owid-co2-data.csv": f"{RAW}/owid/co2-data/master/owid-co2-data.csv",      # used for population only
    "regions.csv": f"{RAW}/lukes/ISO-3166-Countries-with-Regional-Codes/master/all/all.csv",
}
Y0, Y1 = 2000, 2023
BASES = [2000, 2010, 2019]
TARGET = 20                 # percent of health spending paid out of pocket
TARGETS = [15, 20, 30, 40]
REGIONS = ["North America", "Europe", "East Asia & Pacific", "Latin America & Caribbean",
           "Middle East & North Africa", "Central & South Asia", "Sub-Saharan Africa"]

# ---------------------------------------------------------------- SQL
SQL_SPENDING = """
CREATE TABLE spending AS
WITH funding AS (          -- long to wide: one row per country and year
  SELECT iso3_code AS iso, any_value(country_name) AS name, year,
         max(value) FILTER (indicator_code = 'che_usd2023')   AS total,
         max(value) FILTER (indicator_code = 'gghed_usd2023') AS gov,
         max(value) FILTER (indicator_code = 'pvtd_usd2023')  AS private,
         max(value) FILTER (indicator_code = 'ext_usd2023')   AS external
  FROM read_csv('{d}/health_spending.csv', quote = '"') GROUP BY ALL
), household AS (
  SELECT iso3_code AS iso, year, value AS oop
  FROM read_csv('{d}/financing_schemes.csv', quote = '"') WHERE indicator_code = 'hf3_usd2023'
), people AS (
  SELECT iso_code AS iso, year, population AS pop
  FROM read_csv('{d}/owid-co2-data.csv') WHERE iso_code IS NOT NULL
), joined AS (
  SELECT f.*, h.oop, p.pop,
         CASE WHEN r."sub-region" = 'Northern America' THEN 'North America'
              WHEN r."sub-region" LIKE 'Latin America%' THEN 'Latin America & Caribbean'
              WHEN r."sub-region" IN ('Northern Africa', 'Western Asia') THEN 'Middle East & North Africa'
              WHEN r."sub-region" = 'Sub-Saharan Africa' THEN 'Sub-Saharan Africa'
              WHEN r."sub-region" IN ('Southern Asia', 'Central Asia') THEN 'Central & South Asia'
              WHEN r.region = 'Europe' THEN 'Europe'
              WHEN r.region IN ('Asia', 'Oceania') THEN 'East Asia & Pacific' END AS region
  FROM funding f LEFT JOIN household h USING (iso, year) LEFT JOIN people p USING (iso, year)
       LEFT JOIN read_csv('{d}/regions.csv') r ON r."alpha-3" = f.iso
)
SELECT *, count(total + oop + pop) OVER (PARTITION BY iso) = 24 AS complete   -- all of 2000-2023 present
FROM joined
"""

SQL_ROLLUP = """
SELECT coalesce(region, 'World') AS region, year, count(*) AS countries, sum(total) AS total, sum(oop) AS oop,
       sum(gov) AS gov, sum(pop) AS pop, 100 * sum(oop) / sum(total) AS oop_share,
       100 * sum(gov) / sum(total) AS gov_share, sum(oop) / sum(pop) AS oop_pp
FROM spending WHERE complete
GROUP BY GROUPING SETS ((year), (region, year)) ORDER BY region, year
"""

# household bill = people x spending per person x household share, split with log-mean weights (LMDI)
SQL_DRIVERS = """
WITH pairs AS (
  SELECT a.iso, a.region, a.year AS base, b.year, a.oop AS oop0, b.oop AS oop1,
         CASE WHEN a.oop = b.oop THEN a.oop ELSE (b.oop - a.oop) / ln(b.oop / a.oop) END AS weight,
         ln(b.pop / a.pop)                                  AS d_people,
         ln((b.total / b.pop) / (a.total / a.pop))          AS d_per_person,
         ln((b.oop / b.total) / (a.oop / a.total))          AS d_share
  FROM spending a JOIN spending b USING (iso)
  WHERE a.complete AND a.year IN (2000, 2010, 2019) AND b.year >= a.year
)
SELECT coalesce(region, 'World') AS region, base, year, sum(oop0) AS bill_before,
       sum(weight * d_people) AS people, sum(weight * d_per_person) AS per_person,
       sum(weight * d_share) AS share, sum(oop1) AS bill_after
FROM pairs GROUP BY GROUPING SETS ((base, year), (region, base, year)) ORDER BY region, base, year
"""

SQL_GAP = """
WITH g AS (
  SELECT iso, name, region, pop, total, gov, oop, 100 * oop / total AS share,
         greatest(oop - {t} / 100 * total, 0) AS gap
  FROM spending WHERE complete AND year = {y}
)
SELECT *, gap / pop AS gap_pp, 100 * gap / gov AS gap_pct_gov, rank() OVER (ORDER BY gap DESC) AS rnk,
       100 * sum(gap) OVER (ORDER BY gap DESC, iso) / sum(gap) OVER () AS cum_pct
FROM g WHERE gap > 0 ORDER BY gap DESC
"""


def build():
    con = duckdb.connect()
    with tempfile.TemporaryDirectory() as d:
        for f, url in SOURCES.items():
            urllib.request.urlretrieve(url, f"{d}/{f}")
        con.sql(SQL_SPENDING.format(d=d))
        raw = {f: con.execute(f"SELECT count(*) n, count(*) - count(value) missing, count(*) - count(DISTINCT (iso3_code, year, indicator_code)) dupes FROM read_csv('{d}/{f}', quote='\"')").fetchall()[0]
               for f in ("health_spending.csv", "financing_schemes.csv")}
    roll, drivers = con.sql(SQL_ROLLUP).df(), con.sql(SQL_DRIVERS).df()
    # the three drivers must add up to the change, and the regions to the world
    assert np.allclose(drivers.bill_before + drivers.people + drivers.per_person + drivers.share, drivers.bill_after)
    w = roll[roll.region.eq("World")].set_index("year").oop
    assert np.allclose(roll[roll.region.ne("World")].groupby("year").oop.sum(), w)
    assert con.execute("SELECT count(*) FROM spending WHERE region IS NULL OR pop IS NULL").fetchall()[0][0] == 0
    return con, roll, drivers, raw


def save_excel(con):
    from openpyxl import Workbook
    from openpyxl.formatting.rule import DataBarRule
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter as L

    d = con.sql("SELECT name, region, year, total / 1e9 t, oop / 1e9 o, gov / 1e9 g, pop / 1e6 p FROM spending WHERE complete AND year IN (2000, 2010, 2019, 2022, 2023) ORDER BY year DESC, o DESC").df()
    n, wb = len(d) + 1, Workbook()
    kpi, piv, gap, data = wb.active, wb.create_sheet("Region pivot"), wb.create_sheet("Gap to target"), wb.create_sheet("Data")
    kpi.title = "KPIs"

    def header(ws, row, names, widths=None):
        for i, h in enumerate(names, 1):
            c = ws.cell(row, i, h)
            c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1E293B"), Alignment(wrap_text=True, vertical="center")
        for i, w in enumerate(widths or [], 1):
            ws.column_dimensions[L(i)].width = w

    header(data, 1, ["Country", "Region", "Year", "Total health spending ($B)", "Paid by households ($B)", "Paid by government ($B)", "Population (M)"], [34, 28, 8, 16, 16, 16, 14])
    for r in d.itertuples(index=False):
        data.append([v.item() if hasattr(v, "item") else v for v in r])
    data.freeze_panes, data.auto_filter.ref = "A2", f"A1:G{n}"
    R = {c: f"Data!${c}$2:${c}${n}" for c in "ABCDEFG"}

    kpi["A1"], kpi["A2"] = "Who pays the health bill? 184 countries", "Constant 2023 US$. Pick the years in B4 and C4 (2000, 2010, 2019, 2022 or 2023)."
    kpi["A1"].font = Font(bold=True, size=14)
    header(kpi, 4, ["Measure", 2023, 2000, "Change", "Change %"], [46, 14, 14, 14, 12])
    rows = [("Total health spending ($B)", "D", None, "#,##0"), ("Paid by households, out of pocket ($B)", "E", None, "#,##0"), ("Paid by government ($B)", "F", None, "#,##0"),
            ("Population (M)", "G", None, "#,##0"), ("Household share of health spending", None, "6/5", "0.0%"), ("Government share of health spending", None, "7/5", "0.0%"),
            ("Out-of-pocket spending per person ($)", None, "6*1000/8", "#,##0")]
    for i, (name, col, ratio, f) in enumerate(rows, 5):
        kpi.cell(i, 1, name)
        for c in "BC":
            if col:
                v = f"=SUMIFS({R[col]},{R['C']},{c}$4)"
            else:
                a, b = ratio.split("/")
                v = f"={c}{a}/{c}{b}"
            kpi[f"{c}{i}"] = v
            kpi[f"{c}{i}"].number_format = f
        kpi[f"D{i}"], kpi[f"E{i}"] = f"=B{i}-C{i}", f"=B{i}/C{i}-1"
        kpi[f"D{i}"].number_format = "+0.0%;-0.0%" if "%" in f else "+#,##0;-#,##0"
        kpi[f"E{i}"].number_format = "+0%;-0%"

    piv["A1"] = "Household share of health spending, and household bill, by region"
    piv["A1"].font = Font(bold=True, size=14)
    ys = [2000, 2010, 2019, 2022, 2023]
    header(piv, 3, ["Region", *[f"Share {y}" for y in ys], *[f"Bill {y} ($B)" for y in ys]], [30] + [12] * 10)
    for i, g in enumerate([*REGIONS, "World"], 4):
        piv.cell(i, 1, g)
        crit = "" if g == "World" else f",{R['B']},$A{i}"
        for j, y in enumerate(ys):
            piv.cell(i, 2 + j, f"=SUMIFS({R['E']},{R['C']},{y}{crit})/SUMIFS({R['D']},{R['C']},{y}{crit})").number_format = "0.0%"
            piv.cell(i, 7 + j, f"=SUMIFS({R['E']},{R['C']},{y}{crit})").number_format = "#,##0.0"
    for c in piv[11]:
        c.font = Font(bold=True)

    gap["A1"], gap["A2"], gap["B2"] = "What it would take to reach the target, 2023", "Target household share (edit me)", TARGET / 100
    gap["A1"].font, gap["B2"].number_format, gap["B2"].fill = Font(bold=True, size=14), "0%", PatternFill("solid", fgColor="FEF3C7")
    header(gap, 4, ["Country", "Region", "Household share", "Above target ($B)", "Per person ($)", "As % of government health spending"], [34, 28, 14, 14, 14, 20])
    first = d.index[d.year.eq(2023)]
    for i, k in enumerate(first, 5):
        s = k + 2
        for c, v, f in (("A", f"=Data!A{s}", "@"), ("B", f"=Data!B{s}", "@"), ("C", f"=Data!E{s}/Data!D{s}", "0.0%"), ("D", f"=MAX(Data!E{s}-$B$2*Data!D{s},0)", "#,##0.0"),
                        ("E", f"=D{i}*1000/Data!G{s}", "#,##0"), ("F", f"=D{i}/Data!F{s}", "0%")):
            gap[f"{c}{i}"] = v
            gap[f"{c}{i}"].number_format = "General" if f == "@" else f
    end = 4 + len(first)
    gap["C2"], gap["D2"] = "Total ($B)", f"=SUM(D5:D{end})"
    gap["D2"].number_format, gap["D2"].font = "#,##0", Font(bold=True)
    gap.conditional_formatting.add(f"D5:D{end}", DataBarRule(start_type="num", start_value=0, end_type="max", color="F472B6"))
    gap.freeze_panes = "A5"
    wb.save(HERE / "summary.xlsx")


def stats(con, roll, drivers, raw):
    pd.set_option("display.width", 230, "display.max_columns", 30, "display.max_rows", 200, "display.precision", 3)
    q = lambda s: con.sql(s).df()
    print(raw, q("SELECT count(DISTINCT iso) FROM spending"), q("SELECT name, min(year) a, max(year) b, count(total) n FROM spending WHERE NOT complete GROUP BY 1"))
    print(q("SELECT year, sum(pop) FILTER (NOT complete) / 1e6 pop_out_M, 100 * sum(total) FILTER (NOT complete) / sum(total) pct_spend_out, 100*sum(pop) FILTER (NOT complete)/sum(pop) pct_pop FROM spending WHERE year IN (2021, 2023) GROUP BY 1"))
    print(q("SELECT count(*) FILTER (private - oop < 0) neg_other, min((private - oop) / total) m, max(abs(gov + private + coalesce(external, 0) - total) / total) gap, count(*) FILTER (external IS NULL) no_ext FROM spending WHERE complete"))
    print(q("WITH j AS (SELECT name, year, 100*oop/total s, 100*oop/total - lag(100*oop/total) OVER (PARTITION BY iso ORDER BY year) d FROM spending WHERE complete) SELECT count(*) FILTER (abs(d) > 15) jumps, count(DISTINCT name) FILTER (abs(d)>15) ctr FROM j"))
    print(roll[roll.year.isin([2000, 2010, 2019, 2020, 2021, 2022, 2023])].to_string())
    print(drivers[drivers.year.eq(Y1)].assign(**{c: drivers[c] / 1e9 for c in ("bill_before", "people", "per_person", "share", "bill_after")}).to_string())
    for t in (15, 20, 30):
        g = con.sql(SQL_GAP.format(t=t, y=Y1)).df()
        print(t, len(g), "people", g["pop"].sum() / 1e9, "gap", g.gap.sum() / 1e9)
        print(g.head(12)[["name", "share", "gap", "gap_pp", "gap_pct_gov", "cum_pct"]])
    g = con.sql(SQL_GAP.format(t=TARGET, y=Y1)).df()
    g["tier"] = pd.cut(g.gap_pct_gov, [0, 25, 100, 1e9], labels=["<25", "25-100", ">100"])
    print(g.groupby("tier", observed=True).agg(n=("iso", "size"), pop=("pop", "sum"), gap=("gap", "sum"), names=("name", lambda s: ", ".join(s[:9]))).to_string())
    g0 = con.sql(SQL_GAP.format(t=TARGET, y=Y0)).df()
    print("2000: n, people, gap", len(g0), g0["pop"].sum() / 1e9, g0.gap.sum() / 1e9)
    print(q("""WITH s AS (SELECT name, region, 100*max(oop/total) FILTER (year=2000) s0, 100*max(oop/total) FILTER (year=2019) s19, 100*max(oop/total) FILTER (year=2023) s1,
                 max(gov/pop) FILTER (year=2000) g0, max(gov/pop) FILTER (year=2023) g1, max(pop) FILTER (year=2023) pop FROM spending WHERE complete GROUP BY ALL)
      SELECT count(*) n, count(*) FILTER (s1<s0) fell, count(*) FILTER (s1>s0 AND s1>20) worse_above, sum(pop) FILTER (s1>s0 AND s1>20)/1e6 pop_worse, count(*) FILTER (s0>20 AND s1<=20) crossed_down, count(*) FILTER (s0<=20 AND s1>20) crossed_up,
        count(*) FILTER (s1>s19) up_since_2019, count(*) FILTER (s1<s19) down_since_2019, median(s0), median(s1), avg(s0), avg(s1),
        count(*) FILTER (g1>=2*g0) doubled, count(*) FILTER (g1>=2*g0 AND s1<s0) doubled_fell, count(*) FILTER (g1<2*g0) notd, count(*) FILTER (g1<2*g0 AND s1<s0) notd_fell FROM s""").T)
    print(q("WITH s AS (SELECT name, any_value(region) r, 100*max(oop/total) FILTER (year=2000) s0, 100*max(oop/total) FILTER (year=2023) s1, max(pop) FILTER (year=2023)/1e6 pop FROM spending WHERE complete GROUP BY iso, name) SELECT *, s1-s0 d FROM s WHERE pop>20 ORDER BY d").to_string())
    print(q("SELECT year, 100*sum(oop) FILTER (iso<>'USA')/sum(total) FILTER (iso<>'USA') ex_us, 100*sum(oop) FILTER (iso<>'CHN')/sum(total) FILTER (iso<>'CHN') ex_chn FROM spending WHERE complete AND year IN (2000,2019,2020,2023) GROUP BY 1 ORDER BY 1"))


def publish(con, roll, drivers):
    c = con.sql("SELECT iso, any_value(name) AS name, any_value(region) AS region, list(total / 1e6 ORDER BY year) t, list(oop / 1e6 ORDER BY year) o, list(gov / 1e6 ORDER BY year) g, list(coalesce(external, 0) / 1e6 ORDER BY year) e, list(pop / 1e6 ORDER BY year) p FROM spending WHERE complete GROUP BY iso ORDER BY iso").df()
    sig = lambda xs: [float(f"{x:.5g}") for x in xs]
    data = {"regions": REGIONS, "bases": BASES, "targets": TARGETS, "target": TARGET, "y0": Y0, "y1": Y1,
            "countries": [{"iso": r.iso, "n": SHORT.get(r.name, r.name), "r": REGIONS.index(r.region), "t": sig(r.t), "o": sig(r.o), "g": sig(r.g), "e": sig(r.e), "p": sig(r.p)} for r in c.itertuples(index=False)],
            "roll": {k: {m: sig(v[m]) for m in ("oop", "oop_pp", "oop_share", "gov_share", "total")} for k, v in roll.groupby("region")},
            "drivers": {f"{a}|{b}": [sig(x) for x in v[["bill_before", "people", "per_person", "share", "bill_after"]].values / 1e9] for (a, b), v in drivers.groupby(["region", "base"])}}
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    (HERE / "data.json").write_text(blob)
    con.sql(SQL_GAP.format(t=TARGET, y=Y1)).df().round(3).to_csv(HERE / "gap_to_target.csv", index=False)
    drivers.round(0).to_csv(HERE / "drivers.csv", index=False)
    (HERE / "chart.html").write_text((HERE / "chart.template.html").read_text().replace("/*__DATA__*/", blob.replace("</", "<\\/")))
    save_excel(con)
    screenshot()
    w = roll[roll.region.eq("World")].set_index("year")
    g = con.sql(SQL_GAP.format(t=TARGET, y=Y1)).df()
    META["summary"] = (f"Households' share of health spending in 184 countries slipped from {w.oop_share[Y0]:.1f}% in 2000 to {w.oop_share[Y1]:.1f}% in 2023, yet the amount they paid out of pocket nearly doubled "
                       f"to ${w.oop[Y1] / 1e12:.2f} trillion. {g['pop'].sum() / 1e9:.1f} billion people live in countries where the share is still above {TARGET}%.")
    (HERE / "meta.json").write_text(json.dumps(META, indent=2, ensure_ascii=False) + "\n")
    rebuild_index()
    print(META["summary"])


def screenshot():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1100, "height": 900}, device_scale_factor=2)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((HERE / "chart.html").as_uri())
        page.wait_for_function("window.__ready === true")
        page.evaluate("window.__finalFrame()")
        page.wait_for_timeout(1500)
        page.locator("#wrap").screenshot(path=str(HERE / "chart.png"))
        browser.close()
        if errors:
            raise RuntimeError(f"page errors: {errors}")


SHORT = {"United States of America": "United States", "Iran (Islamic Republic of)": "Iran", "Republic of Korea": "South Korea", "Russian Federation": "Russia", "Viet Nam": "Vietnam",
         "United Kingdom of Great Britain and Northern Ireland": "United Kingdom", "Democratic Republic of the Congo": "DR Congo", "United Republic of Tanzania": "Tanzania",
         "Bolivia (Plurinational State of)": "Bolivia", "Lao People's Democratic Republic": "Laos", "Syrian Arab Republic": "Syria", "Republic of Moldova": "Moldova",
         "occupied Palestinian territory, including east Jerusalem": "Palestinian territory", "Micronesia (Federated States of)": "Micronesia", "Netherlands (Kingdom of the)": "Netherlands",
         "Saint Vincent and the Grenadines": "St Vincent & Grenadines", "Central African Republic": "Central African Rep.", "Brunei Darussalam": "Brunei"}

META = {
    "day": 28,
    "date": "2026-12-28",
    "title": "Who Pays the Health Bill? Household Costs in 184 Countries",
    "summary": "",
    "dataset": "WHO Global Health Expenditure Database, 2000–2023 (via TidyTuesday 2026-04-21) + population (Our World in Data)",
    "chart_type": "KPI dashboard: tiles with sparklines + variance waterfall + animated then-vs-now bubble plot + gap-to-target Pareto bars + payer-mix drill-down (D3 + Plot)",
    "tracks": ["bi", "sql", "public", "js"],
    "skills": ["JavaScript", "D3", "Observable Plot", "KPI tiles", "sparklines", "variance waterfall", "Pareto analysis", "target tracking", "drill-down", "global filters", "transitions",
               "play/scrub controls", "linked views", "DuckDB SQL", "CTEs", "GROUPING SETS", "window functions (RANK, running SUM)", "conditional aggregation (FILTER)", "self-joins",
               "driver decomposition (LMDI)", "data-quality checks", "Excel formulas (openpyxl)"],
}


if __name__ == "__main__":
    con, roll, drivers, raw = build()
    stats(con, roll, drivers, raw)
    if "--stats" not in sys.argv:
        publish(con, roll, drivers)
