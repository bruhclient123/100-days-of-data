"""Day 021 — Record autumn sales: are we keeping customers or just finding new ones?

A monthly performance dashboard for an online gift retailer, built from 541,909
raw invoice lines. DuckDB SQL cleans the lines, removes orders that were keyed in
and reversed the same day, labels every sale as new / returning / no customer ID,
builds monthly cohorts and puts each customer in a recency-frequency segment.
Plotly shows the result, summary.xlsx holds the Excel version with live formulas,
and app.py is the Dash version with global filters.
"""
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import duckdb
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

import plotly_theme  # noqa: F401  (registers and enables the "midnight" Plotly template)
from publish import save_plotly_day
from theme import BG, MUTED, PALETTE, TEXT

HERE = Path(__file__).resolve().parent
URL = ("https://raw.githubusercontent.com/databricks/Spark-The-Definitive-Guide/master/"
       "data/retail-data/all/online-retail-dataset.csv")

TYPES = ["Returning customer", "New customer", "No customer ID"]
TYPE_COLORS = dict(zip(TYPES, [PALETTE[0], PALETTE[1], "#64748b"]))
SEGMENTS = ["Champions", "Loyal", "Slipping", "New", "Occasional", "Lapsed"]
SEG_COLORS = dict(zip(SEGMENTS, [PALETTE[0], PALETTE[6], PALETTE[4], PALETTE[1], PALETTE[3], PALETTE[5]]))
SEG_RULES = {
    "Champions": "5+ orders, last one within 30 days",
    "Loyal": "3+ orders, last one within 90 days",
    "Slipping": "3+ orders, but silent for over 90 days",
    "New": "1-2 orders, first one within 90 days",
    "Occasional": "1-2 orders, joined earlier, active within 90 days",
    "Lapsed": "1-2 orders, silent for over 90 days",
}

# ---------------------------------------------------------------- SQL
SQL_CLEAN = """
CREATE TABLE clean AS
WITH typed AS (            -- DISTINCT drops exact duplicate lines
  SELECT DISTINCT InvoiceNo AS invoice, upper(StockCode) AS stock, Description AS item,
         CustomerID AS customer, Country AS country,
         strptime(InvoiceDate, '%m/%d/%Y %H:%M') AS ts,
         CAST(Quantity AS INT) AS qty, CAST(UnitPrice AS DOUBLE) AS price
  FROM raw
),
products AS (              -- products only: no postage, fees, manual entries, samples or vouchers
  SELECT * FROM typed
  WHERE price > 0
    AND (qty > 0 OR invoice LIKE 'C%')
    AND stock NOT IN ('AMAZONFEE','DOT','M','POST','B','CRUK','BANK CHARGES','C2','D','S')
    AND stock NOT LIKE 'GIFT_%'
),
numbered AS (              -- number identical lines so each cancellation offsets one order line
  SELECT *, ROW_NUMBER() OVER (
           PARTITION BY customer, stock, price, abs(qty), ts::DATE, qty < 0
           ORDER BY ts, invoice) AS k
  FROM products
),
manual_void AS (           -- whole orders reversed the same day through a manual adjustment
  SELECT i.invoice
  FROM (SELECT invoice, customer, ts::DATE AS d, sum(qty * price) AS v
        FROM products WHERE qty > 0 GROUP BY ALL) i
  JOIN (SELECT customer, ts::DATE AS d, qty * price AS v
        FROM typed WHERE stock = 'M' AND invoice LIKE 'C%') m
    ON m.customer = i.customer AND m.d = i.d AND abs(m.v + i.v) < 0.01
)
SELECT a.* EXCLUDE (k), a.qty * a.price AS value, date_trunc('month', a.ts)::DATE AS month,
       b.k IS NOT NULL AS voided_line, v.invoice IS NOT NULL AS voided_order
FROM numbered a
LEFT JOIN numbered b
  ON  b.customer = a.customer AND b.stock = a.stock AND b.price = a.price
  AND b.qty = -a.qty AND b.ts::DATE = a.ts::DATE AND b.k = a.k
LEFT JOIN (SELECT DISTINCT invoice FROM manual_void) v ON v.invoice = a.invoice
"""

SQL_LINES = """
CREATE TABLE lines AS      -- 12 full months, each sale labelled new / returning / no ID
WITH kept AS (
  SELECT * FROM clean
  WHERE NOT voided_line AND NOT voided_order AND month < DATE '2011-12-01'
),
home AS (                  -- a few customers use two countries: keep the bigger one
  SELECT customer, arg_max(country, v) AS country
  FROM (SELECT customer, country, sum(value) AS v FROM kept
        WHERE customer IS NOT NULL GROUP BY ALL)
  GROUP BY customer
),
firsts AS (
  SELECT customer, min(month) AS cohort FROM kept
  WHERE qty > 0 AND customer IS NOT NULL GROUP BY customer
)
SELECT k.*, f.cohort,
       CASE WHEN coalesce(h.country, k.country) = 'United Kingdom' THEN 'UK' ELSE 'International' END AS market,
       CASE WHEN k.customer IS NULL THEN 'No customer ID'
            WHEN k.month = f.cohort THEN 'New customer'
            ELSE 'Returning customer' END AS customer_type
FROM kept k LEFT JOIN home h USING (customer) LEFT JOIN firsts f USING (customer)
"""

SQL_MONTHLY = """
SELECT month, market, customer_type,
       coalesce(sum(value) FILTER (qty > 0), 0)      AS gross_sales,
       coalesce(-sum(value) FILTER (qty < 0), 0)     AS returns,
       count(DISTINCT invoice) FILTER (qty > 0)      AS orders,
       count(DISTINCT customer) FILTER (qty > 0)     AS customers
FROM lines GROUP BY ALL ORDER BY month, market, customer_type
"""

SQL_COHORTS = """
SELECT market, cohort, date_diff('month', cohort, month) AS months_since,
       count(DISTINCT customer) AS customers, sum(value) AS sales
FROM lines WHERE qty > 0 AND customer IS NOT NULL
GROUP BY ALL ORDER BY market, cohort, months_since
"""

SQL_CUSTOMERS = """
WITH c AS (
  SELECT customer, any_value(market) AS market,
         count(DISTINCT invoice) FILTER (qty > 0) AS orders, sum(value) AS net_sales,
         date_diff('day', max(ts) FILTER (qty > 0), TIMESTAMP '2011-12-01') AS days_since_last,
         date_diff('day', min(ts) FILTER (qty > 0), TIMESTAMP '2011-12-01') AS days_since_first
  FROM lines WHERE customer IS NOT NULL GROUP BY customer HAVING orders > 0
),
december AS (              -- 1-9 Dec 2011, never used to build the segments
  SELECT DISTINCT customer FROM clean
  WHERE month = DATE '2011-12-01' AND qty > 0 AND NOT voided_line AND NOT voided_order
    AND customer IS NOT NULL
)
SELECT c.*,
       CASE WHEN days_since_last <= 30 AND orders >= 5 THEN 'Champions'
            WHEN days_since_last <= 90 AND orders >= 3 THEN 'Loyal'
            WHEN orders >= 3                           THEN 'Slipping'
            WHEN days_since_first <= 90                THEN 'New'
            WHEN days_since_last <= 90                 THEN 'Occasional'
            ELSE 'Lapsed' END AS segment,
       d.customer IS NOT NULL AS ordered_in_december
FROM c LEFT JOIN december d USING (customer)
ORDER BY net_sales DESC, customer
"""

SQL_QUALITY = """
SELECT (SELECT count(*) FROM raw) AS raw_lines,
       (SELECT count(*) FROM raw) - (SELECT count(*) FROM (SELECT DISTINCT * FROM raw)) AS duplicate_lines,
       (SELECT count(*) FROM raw WHERE CustomerID IS NULL) AS lines_without_customer,
       (SELECT count(*) FROM raw WHERE CAST(UnitPrice AS DOUBLE) <= 0) AS zero_or_negative_price,
       (SELECT count(*) FROM clean) AS product_lines,
       (SELECT count(*) FROM clean WHERE voided_line OR voided_order) AS same_day_voided_lines,
       (SELECT sum(value) FROM clean WHERE (voided_line OR voided_order) AND qty > 0) AS same_day_voided_value,
       (SELECT count(*) FROM lines) AS lines_used
"""


def build(csv: str) -> dict:
    """Run the whole SQL pipeline on the raw CSV and return the four result tables."""
    con = duckdb.connect()
    con.execute("CREATE TABLE raw AS SELECT * FROM read_csv(?, all_varchar = true)", [csv])
    con.execute(SQL_CLEAN)
    con.execute(SQL_LINES)
    return {"monthly": con.sql(SQL_MONTHLY).df(), "cohorts": con.sql(SQL_COHORTS).df(),
            "customers": con.sql(SQL_CUSTOMERS).df(), "quality": con.sql(SQL_QUALITY).df()}


def save_data(D: dict) -> None:
    for name, df in D.items():
        df.round({c: 2 for c in df.select_dtypes("float").columns}).to_csv(HERE / f"{name}.csv", index=False)


def load_saved() -> dict:
    """Read the small cleaned tables saved next to this file (what app.py and the figures use)."""
    return {"monthly": pd.read_csv(HERE / "monthly.csv", parse_dates=["month"]),
            "cohorts": pd.read_csv(HERE / "cohorts.csv", parse_dates=["cohort"]),
            "customers": pd.read_csv(HERE / "customers.csv", dtype={"customer": str}),
            "quality": pd.read_csv(HERE / "quality.csv")}


def in_market(df: pd.DataFrame, market: str) -> pd.DataFrame:
    return df if market == "All" else df[df.market == market]


# ---------------------------------------------------------------- measures
def kpi_table(monthly: pd.DataFrame, market: str = "All") -> pd.DataFrame:
    m = in_market(monthly, market)
    k = m.groupby("month")[["gross_sales", "returns", "orders", "customers"]].sum()
    k["net_sales"] = k.gross_sales - k.returns
    k["avg_order"] = k.gross_sales / k.orders
    k["return_rate"] = k.returns / k.gross_sales * 100
    named = m[m.customer_type != TYPES[2]].groupby("month").gross_sales.sum()
    back = m[m.customer_type == TYPES[0]].groupby("month").gross_sales.sum()
    k["returning_share"] = (back / named * 100).fillna(0)
    return k


def cohort_matrix(cohorts: pd.DataFrame, market: str = "All", measure: str = "customers") -> pd.DataFrame:
    """Rows = month of first order, columns = months since, values = % of the first month."""
    p = in_market(cohorts, market).pivot_table(index="cohort", columns="months_since", values=measure, aggfunc="sum")
    # a cohort nobody returned to in an observable month is a real 0, not a missing value
    last = pd.Timestamp("2011-11-01")
    for c in p.index:
        for k in p.columns:
            if pd.isna(p.loc[c, k]) and c + pd.DateOffset(months=int(k)) <= last:
                p.loc[c, k] = 0
    return p


def segment_table(customers: pd.DataFrame, market: str = "All") -> pd.DataFrame:
    c = in_market(customers, market)
    g = c.groupby("segment").agg(customers=("customer", "size"), net_sales=("net_sales", "sum"),
                                 median_days=("days_since_last", "median"),
                                 december_rate=("ordered_in_december", "mean")).reindex(SEGMENTS)
    g[["customers", "net_sales"]] = g[["customers", "net_sales"]].fillna(0)
    g["customer_share"] = g.customers / g.customers.sum() * 100
    g["sales_share"] = g.net_sales / g.net_sales.sum() * 100
    g["december_rate"] *= 100
    return g


def facts(D: dict) -> dict:
    """Every number quoted on the page, in the README and in meta.json."""
    m = D["monthly"].assign(net=lambda d: d.gross_sales - d.returns)
    k = kpi_table(D["monthly"])
    summer = m[m.month.between("2011-06-01", "2011-08-01")].groupby("customer_type").net.sum()
    autumn = m[m.month.between("2011-09-01", "2011-11-01")].groupby("customer_type").net.sum()
    growth = autumn - summer
    p = cohort_matrix(D["cohorts"])
    m1 = p[1] / p[0] * 100
    later = p.iloc[1:11]                       # Jan-Oct 2011 cohorts, which have a month 1
    s = segment_table(D["customers"])
    c = D["customers"].net_sales.sort_values(ascending=False)
    top = round(len(c) * 0.1)
    return {"net": k.net_sales, "summer": summer.sum(), "autumn": autumn.sum(), "growth": growth,
            "growth_pct": growth.sum() / summer.sum() * 100, "growth_share": growth / growth.sum() * 100,
            "m1": m1, "m1_new": later[1].sum() / later[0].sum() * 100, "acquired": p[0],
            "base_nov": p.iloc[0][11] / p.iloc[0][0] * 100, "segments": s,
            "top10": c.head(top).sum() / c.sum() * 100, "kpi": k,
            "one_order": (D["customers"].orders == 1).mean() * 100}


# ---------------------------------------------------------------- figures
def heading(title: str, *lines: str) -> dict:
    sub = "<br>".join(f"<span style='font-size:12px;color:{MUTED}'>{t}</span>" for t in lines)
    return dict(text=f"<b>{title}</b><br>{sub}", x=0, xref="container", xanchor="left", y=1, yanchor="top", pad=dict(t=22),
                yref="container", font=dict(size=17))


KPIS = [  # column, label, prefix, suffix, number format, lower is better
    ("net_sales", "Net sales", "£", "", ",.3s", False),
    ("orders", "Orders", "", "", ",.0f", False),
    ("customers", "Active customers", "", "", ",.0f", False),
    ("avg_order", "Average order", "£", "", ",.0f", False),
    ("return_rate", "Returned value", "", "%", ".1f", True),
    ("returning_share", "Returning share", "", "%", ".0f", False),
]


def fig_kpis(D: dict, market: str = "All", month: str = "2011-11-01", menus: bool = True) -> go.Figure:
    k = kpi_table(D["monthly"], market)
    months = list(k.index)
    cur = pd.Timestamp(month)
    fig = make_subplots(rows=3, cols=3, row_heights=[0.17, 0.17, 0.66], vertical_spacing=0.09,
                        specs=[[{"type": "indicator"}] * 3] * 2 + [[{"type": "xy", "colspan": 3}, None, None]])
    prev = months[max(months.index(cur) - 1, 0)]
    for i, (col, label, pre, suf, fmt, low) in enumerate(KPIS):
        good, bad = PALETTE[3], PALETTE[5]
        pct_points = suf == "%"
        fig.add_trace(go.Indicator(
            mode="number+delta", value=k.loc[cur, col],
            number=dict(prefix=pre, suffix=suf, valueformat=fmt, font=dict(size=28, color=TEXT)),
            delta=dict(reference=k.loc[prev, col], relative=not pct_points, valueformat=".1f" if pct_points else ".1%",
                       suffix=" pts" if pct_points else "", font=dict(size=13),
                       increasing=dict(color=bad if low else good), decreasing=dict(color=good if low else bad)),
            title=dict(text=label, font=dict(size=12, color=MUTED))), row=i // 3 + 1, col=i % 3 + 1)
    m = in_market(D["monthly"], market).assign(net=lambda d: d.gross_sales - d.returns)
    for t in TYPES:
        y = m[m.customer_type == t].groupby("month").net.sum().reindex(months, fill_value=0)
        fig.add_trace(go.Bar(x=months, y=y, name=t, marker=dict(color=TYPE_COLORS[t], opacity=[1.0 if x == cur else 0.5 for x in months]),
                             customdata=(y / k.net_sales * 100),
                             hovertemplate=f"<b>%{{x|%B %Y}}</b><br>{t}<br>£%{{y:,.0f}} net sales<br>%{{customdata:.0f}}% of the month<extra></extra>"), row=3, col=1)
    F = facts(D)
    g = F["growth_share"]
    fig.update_layout(
        height=760, barmode="stack", margin=dict(l=55, r=15, t=165, b=60),
        title=heading("Monthly scorecard",
                      f"So what: autumn (Sep-Nov) net sales beat summer by {F['growth_pct']:.0f}%.",
                      f"Returning customers drove {g[TYPES[0]]:.0f}% of it, new ones {g[TYPES[1]]:.0f}%.",
                      "Tiles compare the chosen month with the month before."),
        legend=dict(orientation="h", y=-0.07, x=0, yanchor="top", traceorder="normal"),
        yaxis=dict(title="Net product sales", tickprefix="£", tickformat="~s"),
        xaxis=dict(tickformat="%b<br>%Y", dtick="M2", tick0="2010-12-01"),
    )
    if menus:
        buttons = []
        for i, mo in enumerate(months[1:], start=1):
            p = months[i - 1]
            fade = [1.0 if x == mo else 0.5 for x in months]
            buttons.append(dict(label=f"{mo:%b %Y}", method="restyle", args=[{
                "value": [float(k.loc[mo, c[0]]) for c in KPIS] + [None] * 3,
                "delta.reference": [float(k.loc[p, c[0]]) for c in KPIS] + [None] * 3,
                "marker.opacity": [None] * 6 + [fade] * 3}, list(range(9))]))
        fig.update_layout(updatemenus=[
            dict(type="dropdown", x=0, xanchor="left", y=1.02, yanchor="bottom", buttons=buttons, active=months.index(cur) - 1),
            dict(type="buttons", direction="left", x=1, xanchor="right", y=1.02, yanchor="bottom", showactive=False,
                 buttons=[dict(label="Bars in £", method="relayout",
                               args=[{"barnorm": "", "yaxis.title.text": "Net product sales", "yaxis.tickprefix": "£",
                                      "yaxis.ticksuffix": "", "yaxis.autorange": True}]),
                          dict(label="Bars in %", method="relayout",
                               args=[{"barnorm": "percent", "yaxis.title.text": "Share of net sales", "yaxis.tickprefix": "",
                                      "yaxis.ticksuffix": "%", "yaxis.autorange": True}])])])
    return fig


VIEWS = {"Customers who came back": ("All", "customers"), "Sales kept, % of month 0": ("All", "sales"),
         "Customers: UK only": ("UK", "customers"), "Customers: international": ("International", "customers")}


def heat_args(D: dict, market: str, measure: str) -> dict:
    p = cohort_matrix(D["cohorts"], market, measure)
    size = p[0]
    pct = p.div(size, axis=0).mul(100)[list(range(1, 12))].iloc[:11]
    labels = [f"{c:%b %Y}" for c in pct.index]
    raw = p[list(range(1, 12))].iloc[:11]
    unit = "£" if measure == "sales" else ""
    noun = "month-0 sales" if measure == "sales" else "customers in month 0"
    hover = [["" if pd.isna(raw.iloc[i, j]) else
              f"<b>First order {labels[i]}</b> ({unit}{size.iloc[i]:,.0f} {noun})<br>{j + 1} month{'s' if j else ''} later: "
              f"{unit}{raw.iloc[i, j]:,.0f} ({pct.iloc[i, j]:.0f}%)" for j in range(11)] for i in range(11)]
    return dict(z=pct.astype(object).where(pct.notna(), None).values.tolist(), x=list(range(1, 12)), y=labels,
                text=[["" if pd.isna(v) else f"{v:.0f}" for v in r] for r in pct.values], hovertext=hover)


def fig_cohorts(D: dict, view: str = "Customers who came back", menus: bool = True) -> go.Figure:
    a = heat_args(D, *VIEWS[view])
    fig = go.Figure(go.Heatmap(**a, texttemplate="%{text}", textfont=dict(size=11), hovertemplate="%{hovertext}<extra></extra>",
                               colorscale=[[0, "#131a2b"], [0.35, "#3b3a86"], [0.7, PALETTE[0]], [1, "#d6d0ff"]],
                               xgap=2, ygap=2, hoverongaps=False, colorbar=dict(title="%", thickness=10, len=0.8, outlinewidth=0)))
    F = facts(D)
    fig.update_layout(
        height=600, margin=dict(l=75, r=15, t=150, b=55),
        title=heading("Do first-time buyers come back?",
                      f"So what: {F['m1_new']:.0f}% of customers who joined in Jan-Oct 2011",
                      "ordered again the very next month. Number in each cell = %.",
                      "The Dec 2010 row mixes long-standing and new customers."),
        yaxis=dict(autorange="reversed", showgrid=False, type="category", title=None),
        xaxis=dict(title="Months since first order", dtick=1, showgrid=False))
    if menus:
        buttons = []
        for name, args in VIEWS.items():
            h = heat_args(D, *args)
            buttons.append(dict(label=name, method="restyle", args=[{q: [h[q]] for q in ("z", "text", "hovertext")}]))
        fig.update_layout(updatemenus=[dict(type="dropdown", x=0, xanchor="left", y=1.02, yanchor="bottom",
                                            buttons=buttons, active=list(VIEWS).index(view))])
    return fig


def tree_nodes(customers: pd.DataFrame, top: int = 8) -> pd.DataFrame:
    """Segment -> market -> biggest customers, with the rest grouped so children add up to parents."""
    rows, total = [], customers.net_sales.sum()

    def add(id_, label, parent, d, color, note=""):
        rows.append((id_, label, parent, d.net_sales.sum(), color,
                     f"{len(d):,} customer{'s' if len(d) != 1 else ''} · £{d.net_sales.sum():,.0f} · {d.net_sales.sum() / total * 100:.1f}% of sales{note}"))

    add("all", "All customers", "", customers, "#1e293b")
    for s in SEGMENTS:
        S = customers[customers.segment == s]
        if S.net_sales.sum() <= 0:
            continue
        add(s, s, "all", S, SEG_COLORS[s], f"<br>{SEG_RULES[s]}")
        for mk in ["UK", "International"]:
            M = S[S.market == mk].sort_values("net_sales", ascending=False)
            if M.net_sales.sum() <= 0:
                continue
            add(f"{s}/{mk}", mk, s, M, SEG_COLORS[s])
            for r in M.head(top).itertuples():
                rows.append((f"{s}/{mk}/{r.customer}", f"#{r.customer}", f"{s}/{mk}", r.net_sales, SEG_COLORS[s],
                             f"£{r.net_sales:,.0f} · {r.orders} orders · last order {r.days_since_last} days before 1 Dec 2011"))
            rest = M.iloc[top:]
            if rest.net_sales.sum() > 0:
                add(f"{s}/{mk}/rest", f"{len(rest):,} more", f"{s}/{mk}", rest, SEG_COLORS[s])
    return pd.DataFrame(rows, columns=["id", "label", "parent", "value", "color", "note"])


def fig_segments(D: dict, market: str = "All") -> go.Figure:
    c = in_market(D["customers"], market)
    T, S = tree_nodes(c), segment_table(D["customers"], market)
    fig = make_subplots(rows=2, cols=3, row_heights=[0.56, 0.44], vertical_spacing=0.11, horizontal_spacing=0.05,
                        shared_yaxes=True,
                        specs=[[{"type": "domain", "colspan": 3}, None, None], [{"type": "xy"}] * 3],
                        subplot_titles=["", "% of customers", "% of net sales", "% ordering 1-9 Dec"])
    fig.add_trace(go.Treemap(ids=T.id, labels=T.label, parents=T.parent, values=T.value, branchvalues="total", maxdepth=2,
                             marker=dict(colors=T.color, line=dict(color=BG, width=2)), customdata=T.note,
                             texttemplate="<b>%{label}</b><br>%{percentRoot:.0%} of sales", textfont=dict(color=[TEXT] + ["#0b0f17"] * (len(T) - 1), size=13),
                             hovertemplate="<b>%{label}</b><br>%{customdata}<extra></extra>",
                             pathbar=dict(visible=True, thickness=22, textfont=dict(color=TEXT, size=12)), tiling=dict(pad=2)), row=1, col=1)
    for j, (col, what) in enumerate([("customer_share", "of customers"), ("sales_share", "of net sales"),
                                     ("december_rate", "ordered again in 1-9 Dec 2011")], start=1):
        fig.add_trace(go.Bar(y=S.index, x=S[col], orientation="h", marker_color=[SEG_COLORS[s] for s in S.index], showlegend=False,
                             text=["" if pd.isna(v) else f"{v:.0f}%" for v in S[col]], textposition="outside", cliponaxis=False,
                             textfont=dict(size=11, color=TEXT), customdata=[SEG_RULES[s] for s in S.index],
                             hovertemplate=f"<b>%{{y}}</b>: %{{x:.1f}}% {what}<br>%{{customdata}}<extra></extra>"), row=2, col=j)
        fig.update_xaxes(range=[0, max(S[col].max(), 1) * 1.35], showticklabels=False, showgrid=False, row=2, col=j)
    fig.update_yaxes(autorange="reversed", showgrid=False, row=2, col=1)
    for a in fig.layout.annotations:
        a.font = dict(size=11, color=MUTED)
    F = segment_table(D["customers"]).loc["Slipping"]
    fig.update_layout(height=800, margin=dict(l=80, r=15, t=135, b=25),
                      title=heading("Who should the retention budget go to?",
                                    f"So what: {F.customers:.0f} regulars have been silent for 90+ days.",
                                    f"They spent £{F.net_sales / 1000:,.0f}k. Click a block to drill down:",
                                    "segment, then market, then top customers."))
    return fig


# ---------------------------------------------------------------- Excel
def save_excel(D: dict) -> pd.DataFrame:
    """summary.xlsx: KPI sheet, pivot-style summary and segments, all formulas over the Data sheet."""
    from openpyxl import Workbook, load_workbook
    from openpyxl.formatting.rule import DataBarRule
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    kpi, piv, seg, dat = wb.active, wb.create_sheet("Pivot"), wb.create_sheet("Segments"), wb.create_sheet("Data")
    kpi.title = "KPI"
    head, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="4C3FBF")

    def header(ws, row, names):
        for j, n in enumerate(names, 1):
            c = ws.cell(row, j, n)
            c.font, c.fill, c.alignment = head, fill, Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[get_column_letter(j)].width = 18
        ws.row_dimensions[row].height = 32
        ws.freeze_panes = ws.cell(row + 1, 2)

    header(dat, 1, ["Month", "Market", "Customer type", "Gross sales", "Returns", "Orders", "Customers"])
    for r in D["monthly"].itertuples(index=False):
        dat.append([r.month.to_pydatetime(), r.market, r.customer_type, round(r.gross_sales, 2), round(r.returns, 2), int(r.orders), int(r.customers)])
    n = dat.max_row
    dat.auto_filter.ref = f"A1:G{n}"
    for r in range(2, n + 1):
        dat.cell(r, 1).number_format = "mmm yyyy"
        dat.cell(r, 4).number_format = dat.cell(r, 5).number_format = "£#,##0"

    def rng(col):
        return f"Data!${col}$2:${col}${n}"

    kpi["A1"] = "Monthly KPI scorecard"
    kpi["A1"].font = Font(bold=True, size=14)
    kpi["A2"] = "Market (All, UK or International):"
    kpi["D2"] = "All"
    kpi["D2"].font, kpi["D2"].fill = Font(bold=True), PatternFill("solid", fgColor="FFF2CC")
    from openpyxl.worksheet.datavalidation import DataValidation
    dv = DataValidation(type="list", formula1='"All,UK,International"')
    kpi.add_data_validation(dv)
    dv.add("D2")
    header(kpi, 4, ["Month", "Net sales", "Change vs prior month", "Orders", "Active customers", "Average order", "Returned value %", "Returning share of identified sales"])
    months = sorted(D["monthly"].month.unique())
    mk = 'IF($D$2="All","*",$D$2)'
    for i, mo in enumerate(months):
        r = 5 + i

        def tot(col, extra=""):
            return f"SUMIFS({rng(col)},{rng('A')},$A{r},{rng('B')},{mk}{extra})"

        kpi.cell(r, 1, pd.Timestamp(mo).to_pydatetime())
        kpi.cell(r, 2, f"={tot('D')}-{tot('E')}")
        kpi.cell(r, 3, f"=B{r}/B{r - 1}-1" if i else None)
        kpi.cell(r, 4, f"={tot('F')}")
        kpi.cell(r, 5, f"={tot('G')}")
        kpi.cell(r, 6, f"={tot('D')}/D{r}")
        kpi.cell(r, 7, f"={tot('E')}/{tot('D')}")
        back = tot("D", f',{rng("C")},"{TYPES[0]}"')
        new = tot("D", f',{rng("C")},"{TYPES[1]}"')
        kpi.cell(r, 8, f"={back}/({back}+{new})")
        for j, f in enumerate(["mmm yyyy", "£#,##0", "+0.0%;-0.0%", "#,##0", "#,##0", "£#,##0", "0.0%", "0%"], 1):
            kpi.cell(r, j).number_format = f
    kpi.conditional_formatting.add(f"B5:B{4 + len(months)}", DataBarRule("num", 0, "max", color="8B7CFF"))

    piv["A1"] = "Net sales by month and customer type"
    piv["A1"].font = Font(bold=True, size=14)
    header(piv, 3, ["Month", *TYPES, "Total", "Returning %"])
    for i, mo in enumerate(months):
        r = 4 + i
        piv.cell(r, 1, pd.Timestamp(mo).to_pydatetime()).number_format = "mmm yyyy"
        for j in range(2, 5):
            L = get_column_letter(j)
            crit = f"{rng('A')},$A{r},{rng('C')},{L}$3"
            piv.cell(r, j, f"=SUMIFS({rng('D')},{crit})-SUMIFS({rng('E')},{crit})").number_format = "£#,##0"
        piv.cell(r, 5, f"=SUM(B{r}:D{r})").number_format = "£#,##0"
        piv.cell(r, 6, f"=B{r}/E{r}").number_format = "0%"
    e = 3 + len(months)
    for label, a, b, off in [("Total", 4, e, 1), ("Summer (Jun-Aug)", e - 5, e - 3, 2), ("Autumn (Sep-Nov)", e - 2, e, 3)]:
        r = e + off
        piv.cell(r, 1, label).font = Font(bold=True)
        for j in range(2, 6):
            L = get_column_letter(j)
            c = piv.cell(r, j, f"=SUM({L}{a}:{L}{b})")
            c.number_format, c.font = "£#,##0", Font(bold=True)
        piv.cell(r, 6, f"=B{r}/E{r}").number_format = "0%"
    piv.cell(e + 4, 1, "Growth").font = Font(bold=True)
    piv.cell(e + 5, 1, "Share of growth").font = Font(bold=True)
    for j in range(2, 6):
        L = get_column_letter(j)
        piv.cell(e + 4, j, f"={L}{e + 3}-{L}{e + 2}").number_format = "£#,##0"
        piv.cell(e + 5, j, f"={L}{e + 4}/$E{e + 4}").number_format = "0%"
    piv.column_dimensions["A"].width = 20

    header(seg, 1, ["Segment", "Rule", "Customers", "Net sales", "% of customers", "% of sales", "Sales per customer", "Ordered 1-9 Dec", "Reorder rate"])
    c = D["customers"]
    for i, s in enumerate(SEGMENTS):
        r, S = i + 2, c[c.segment == s]
        vals = [s, SEG_RULES[s], len(S), round(S.net_sales.sum(), 2), f"=C{r}/SUM(C$2:C$7)", f"=D{r}/SUM(D$2:D$7)", f"=D{r}/C{r}",
                int(S.ordered_in_december.sum()), f"=H{r}/C{r}"]
        for j, (v, f) in enumerate(zip(vals, ["@", "@", "#,##0", "£#,##0", "0.0%", "0.0%", "£#,##0", "#,##0", "0.0%"]), 1):
            seg.cell(r, j, v).number_format = f
    seg.column_dimensions["B"].width = 48
    path = HERE / "summary.xlsx"
    wb.save(path)

    # recalculate with LibreOffice so values show in any previewer, then check them against pandas
    office = shutil.which("soffice")
    if not office:
        print("LibreOffice not found: formulas saved but not checked")
        return None
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([office, "--headless", "--convert-to", "xlsx", "--outdir", tmp, str(path)], check=True, capture_output=True)
        v = load_workbook(Path(tmp) / "summary.xlsx", data_only=True)
        shutil.copy(Path(tmp) / "summary.xlsx", path)
    k = kpi_table(D["monthly"])
    for i, mo in enumerate(months):
        got = [v["KPI"].cell(5 + i, j).value for j in (2, 4, 5, 6, 7, 8)]
        want = k.loc[mo, ["net_sales", "orders", "customers", "avg_order", "return_rate", "returning_share"]].tolist()
        want[4], want[5] = want[4] / 100, want[5] / 100
        assert all(abs(a - b) < 0.05 for a, b in zip(got, want)), (mo, got, want)
        assert abs(v["Pivot"].cell(4 + i, 5).value - k.loc[mo, "net_sales"]) < 0.05
    F = facts(D)
    for j, t in enumerate(TYPES, 2):
        assert abs(v["Pivot"].cell(e + 5, j).value * 100 - F["growth_share"][t]) < 0.01
    S = segment_table(c)
    for i, s in enumerate(SEGMENTS):
        assert abs(v["Segments"].cell(i + 2, 6).value * 100 - S.loc[s, "sales_share"]) < 0.01
        assert abs(v["Segments"].cell(i + 2, 9).value * 100 - S.loc[s, "december_rate"]) < 0.01
    print("summary.xlsx: formulas match pandas")


meta = {
    "day": 21,
    "date": "2026-12-22",
    "title": "Record Autumn Sales: Are We Keeping Customers or Just Finding New Ones?",
    "summary": "",
    "dataset": "Online Retail (UCI, Chen 2015): 541,909 invoice lines from a UK online gift retailer, Dec 2010 to Dec 2011",
    "chart_type": "KPI scorecard + cohort-retention heatmap + customer-segment treemap with drill-down (Plotly)",
    "tracks": ["bi", "sql"],
    "skills": ["Plotly", "KPI tiles (go.Indicator)", "updatemenus", "make_subplots", "treemap drill-down", "Dash callbacks",
               "DuckDB SQL", "CTEs", "window functions (ROW_NUMBER)", "self-joins", "CASE segmentation", "cohort retention",
               "recency-frequency segmentation", "out-of-sample segment check", "data-quality checks", "Excel formulas (openpyxl)"],
}

SUBTITLE = ("A UK online gift retailer had its best sales months in autumn 2011. This dashboard asks who that growth came from and "
            "which customers to win back. <b>Pick a month</b> in the first dropdown to update the tiles, <b>switch the cohort view</b> "
            "in the second, and <b>click the treemap</b> to drill from segment to market to customer. Hover for exact numbers.")
FOOTER = ("Data: real transactions from <a href='https://archive.ics.uci.edu/dataset/352/online+retail'>Online Retail</a> "
          "(Chen, D., 2015, UCI Machine Learning Repository, CC BY 4.0), read from a GitHub copy. Products only, 12 full months "
          "(Dec 2010 to Nov 2011); postage, fees and orders reversed the same day are removed. 'New' means no earlier order since "
          "1 Dec 2010, when the data starts. Day 021 of <a href='https://github.com/bruhclient123/100-days-of-data'>100 Days of Data</a>.")

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        raw = str(Path(tmp) / "online-retail.csv")
        urllib.request.urlretrieve(URL, raw)
        save_data(build(raw))
    D = load_saved()
    save_excel(D)
    F = facts(D)
    g, s = F["growth_share"], F["segments"].loc["Slipping"]
    meta["summary"] = (
        f"Autumn 2011 net sales at a UK online gift retailer ran {F['growth_pct']:.0f}% above summer. Returning customers brought "
        f"{g[TYPES[0]]:.0f}% of the growth and new customers {g[TYPES[1]]:.0f}%, but only {F['m1_new']:.0f}% of customers who joined in "
        f"January to October 2011 ordered again the next month. The dashboard singles out {s.customers:.0f} regulars who went quiet as the first group to win back.")
    save_plotly_day([fig_kpis(D), fig_cohorts(D), fig_segments(D)], __file__, meta, subtitle=SUBTITLE, footer=FOOTER,
                    heights=[760, 600, 800])
    pd.set_option("display.width", 200)
    print(D["quality"].T, {q: v for q, v in F.items() if q not in ("segments", "kpi")}, F["segments"].T, F["kpi"], sep="\n")
