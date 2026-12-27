"""Day 027, step 1: rebuild what each hotel had on the books, then backtest the forecasts.

    python days/day-027/model.py      (about a minute on a laptop)

Writes backtest.csv, scores.csv, walk.csv, decision.csv, gain_vs_pickup.csv, importance.csv,
quality.csv and model_info.json, which chart.py and app.py read.
"""
import json
import urllib.request
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

HERE = Path(__file__).resolve().parent
URL = "https://raw.githubusercontent.com/rfordatascience/tidytuesday/main/data/2020/2020-02-11/hotels.csv"
HORIZONS = [7, 14, 28, 56]
VALID_START, TEST_START, END = "2016-07-01", "2017-01-01", "2017-08-31"
SEED = 27

# Clean bookings: one row per booking, with the day it was made and the day it left the books.
BOOKINGS_SQL = """
CREATE OR REPLACE TABLE bookings AS
WITH typed AS (
  SELECT *, strptime(arrival_date_year || ' ' || arrival_date_month || ' ' || arrival_date_day_of_month,
                     '%Y %B %-d')::DATE AS arrival,
         stays_in_weekend_nights + stays_in_week_nights AS nights,
         reservation_status_date::DATE AS status_date
  FROM raw)
SELECT hotel, arrival, nights, arrival - lead_time::INT AS booked_on, reservation_status AS status,
       CASE WHEN reservation_status <> 'Check-Out' THEN status_date END AS off_books_on,   -- canceled or no-show
       deposit_type = 'Non Refund' AS prepaid,
       customer_type IN ('Group', 'Transient-Party', 'Contract') AS party
FROM typed WHERE nights > 0
"""

# The key query: rooms on the books for every stay date, as seen h days before.
BOOKS_SQL = """
CREATE OR REPLACE TABLE books AS
WITH room_nights AS (              -- one row per booking per night
  SELECT b.*, d.stay_date::DATE AS stay_date
  FROM bookings b, generate_series(b.arrival, b.arrival + (b.nights - 1)::INT, INTERVAL 1 DAY) d(stay_date)
), snapshots AS (                  -- the same night seen from h days out
  SELECT *, stay_date - h AS seen_on,
         booked_on <= stay_date - h AND (off_books_on IS NULL OR off_books_on > stay_date - h) AS on_books
  FROM room_nights CROSS JOIN (SELECT unnest([7, 14, 21, 28, 35, 56, 63]) AS h)
)
SELECT hotel, stay_date, h,
       COUNT(*) FILTER (on_books)                                       AS on_books,
       COUNT(*) FILTER (on_books AND prepaid)                           AS on_books_prepaid,
       COUNT(*) FILTER (on_books AND party)                             AS on_books_party,
       COUNT(*) FILTER (on_books AND status = 'Canceled')               AS later_canceled,
       COUNT(*) FILTER (on_books AND status = 'No-Show')                AS no_shows,
       COUNT(*) FILTER (NOT on_books AND status = 'Check-Out')          AS booked_later,
       COUNT(*) FILTER (status = 'Check-Out')                           AS occupied
FROM snapshots
WHERE stay_date BETWEEN DATE '2015-07-01' AND DATE '2017-08-31'
GROUP BY ALL
"""

# Features and the simple forecasts. Every window looks only at nights already over on the snapshot day.
FEATURES_SQL = """
WITH base AS (
  SELECT b.*, b.occupied - b.on_books AS pickup, b.on_books - p.on_books AS pace_7d,
         isodow(b.stay_date) AS weekday
  FROM books b JOIN books p ON p.hotel = b.hotel AND p.stay_date = b.stay_date AND p.h = b.h + 7
  WHERE b.h IN (7, 14, 28, 56)
), daily AS (SELECT DISTINCT hotel, stay_date, occupied FROM books)
SELECT b.*,
       -- average pickup on the last 8 same weekdays whose stay is over by the snapshot day
       (SELECT AVG(x.pickup) FROM base x WHERE x.hotel = b.hotel AND x.h = b.h AND x.weekday = b.weekday
          AND x.stay_date <  b.stay_date - b.h AND x.stay_date >= b.stay_date - b.h - 56) AS avg_pickup,
       (SELECT AVG(x.occupied) FROM daily x WHERE x.hotel = b.hotel
          AND x.stay_date <  b.stay_date - b.h AND x.stay_date >= b.stay_date - b.h - 28) AS recent_occ,
       (SELECT MAX(x.occupied) FROM daily x WHERE x.hotel = b.hotel
          AND x.stay_date <  b.stay_date - b.h) AS peak_so_far,
       lw.occupied AS last_weekday,            -- latest same weekday already over
       ly.occupied AS last_year, ly.on_books AS last_year_books
FROM base b
LEFT JOIN daily lw ON lw.hotel = b.hotel AND lw.stay_date = b.stay_date - (b.h + 7)
LEFT JOIN base ly ON ly.hotel = b.hotel AND ly.h = b.h AND ly.stay_date = b.stay_date - 364
ORDER BY b.hotel, b.h, b.stay_date
"""
FEATURES = ["on_books", "on_books_prepaid", "on_books_party", "pace_7d", "avg_pickup", "recent_occ", "last_weekday",
            "last_year", "last_year_books", "is_city", "sin1", "cos1", "sin2", "cos2"] + [f"wd{i}" for i in range(1, 8)]
METHODS = {"last_weekday": "Same weekday, latest known", "last_year": "Same weekday last year",
           "books_only": "Bookings on the books", "pickup": "Books + average pickup",
           "ridge": "Ridge regression", "gbm": "Gradient boosting"}


def load(dedupe=False):
    path = HERE / "hotels_raw.csv"          # git-ignored cache; the file is 16 MB
    if not path.exists():
        urllib.request.urlretrieve(URL, path)
    con = duckdb.connect()
    con.execute("CREATE TABLE raw AS SELECT " + ("DISTINCT " if dedupe else "") +
                "* FROM read_csv(?, nullstr='NA', sample_size=-1)", [str(path)])
    con.execute(BOOKINGS_SQL)
    con.execute(BOOKS_SQL)
    df = con.sql(FEATURES_SQL).df()
    df["stay_date"] = pd.to_datetime(df.stay_date)
    return con, df


def features(df):
    df = df.copy()
    t = 2 * np.pi * df.stay_date.dt.dayofyear / 365.25
    df["sin1"], df["cos1"], df["sin2"], df["cos2"] = np.sin(t), np.cos(t), np.sin(2 * t), np.cos(2 * t)
    df["is_city"] = (df.hotel == "City Hotel").astype(float)
    for i in range(1, 8):
        df[f"wd{i}"] = (df.weekday == i).astype(float)
    return df


GROUPS = {"Rooms on the books": ["on_books", "on_books_prepaid", "on_books_party"], "Booking pace, last 7 days": ["pace_7d"],
          "Recent pickup and occupancy": ["avg_pickup", "recent_occ", "last_weekday"], "Same night last year": ["last_year", "last_year_books", "has_ly"],
          "Day of week and season": ["sin1", "cos1", "sin2", "cos2"] + [f"wd{i}" for i in range(1, 8)]}


def inputs(z):
    """Model inputs. Last year is unknown for the first year of nights: use recent occupancy and current books."""
    z = z[FEATURES].astype(float).copy()
    z["has_ly"] = z.last_year.notna().astype(float)
    z["last_year"] = z.last_year.fillna(z.recent_occ)
    z["last_year_books"] = z.last_year_books.fillna(z.on_books)
    return z


def gbm(loss="absolute_error", **kw):
    return HistGradientBoostingRegressor(loss=loss, learning_rate=0.05, max_iter=200, max_leaf_nodes=8, min_samples_leaf=20,
                                         l2_regularization=1, random_state=SEED, **kw)


def backtest(df, extras=True):
    """Refit every month. For an h-day forecast, training stops h days before the month starts,
    so every training night was already over on the first day a forecast for that month was made."""
    df = features(df)
    df = df[df.stay_date >= "2015-08-01"]
    rng = np.random.default_rng(SEED)
    out = []
    for month in pd.date_range(VALID_START, END, freq="MS"):
        for h in HORIZONS:
            d = df[df.h == h]
            tr = d[(d.stay_date < month - pd.Timedelta(days=h)) & d.avg_pickup.notna()]
            te = d[(d.stay_date >= month) & (d.stay_date < month + pd.offsets.MonthBegin(1))].copy()
            xtr, xte, y = inputs(tr), inputs(te), tr.occupied - tr.on_books     # learn the net pickup
            ridge = make_pipeline(StandardScaler(), RidgeCV(np.logspace(-1, 4, 21))).fit(xtr, y)
            model = gbm().fit(xtr, y)
            te["ridge"] = te.on_books + ridge.predict(xte)
            te["gbm"] = te.on_books + model.predict(xte)
            te["books_only"] = te.on_books
            te["pickup"] = te.on_books + te.avg_pickup
            for m in ["books_only", "pickup", "ridge", "gbm"]:
                te[m] = te[m].clip(0, te.peak_so_far)
            if extras:
                for q, name in [(0.1, "q10"), (0.9, "q90")]:
                    te[name] = te.on_books + gbm("quantile", quantile=q).fit(xtr, y).predict(xte)
                for g, cols in GROUPS.items():      # permutation importance: shuffle whole rows of a group
                    xp = xte.copy()
                    xp[cols] = xte[cols].to_numpy()[rng.permutation(len(xte))]
                    te["perm_" + g] = (te.on_books + model.predict(xp)).clip(0, te.peak_so_far)
            te["n_train"] = len(tr)
            out.append(te)
    return pd.concat(out)


def add_intervals(bt, level=0.8):
    """Conformalized quantile regression: widen the 10-90% band by how far past forecasts fell outside it."""
    parts = []
    for (hotel, h), g in bt.groupby(["hotel", "h"]):
        g = g.sort_values("stay_date").copy()
        miss = np.maximum(g.q10 - g.occupied, g.occupied - g.q90)
        for month, idx in g[g.stay_date >= TEST_START].groupby(g.stay_date.dt.to_period("M")).groups.items():
            past = miss[g.stay_date < month.start_time - pd.Timedelta(days=h)]
            k = np.quantile(past, min(1, level * (1 + 1 / len(past))))
            g.loc[idx, "lo"] = np.minimum(g.loc[idx, "q10"] - k, g.loc[idx, "gbm"]).clip(lower=0)
            g.loc[idx, "hi"] = np.minimum(np.maximum(g.loc[idx, "q90"] + k, g.loc[idx, "gbm"]), g.loc[idx, "peak_so_far"])
        parts.append(g)
    return pd.concat(parts)


def score(bt):
    rows = []
    for (hotel, h), g in bt.groupby(["hotel", "h"]):
        for m in METHODS:
            e = g[m] - g.occupied
            rows.append(dict(hotel=hotel, h=h, method=m, mae=e.abs().mean(), rmse=(e**2).mean() ** 0.5,
                             mape=(e.abs() / g.occupied).mean() * 100, bias=e.mean(), nights=len(g)))
    return pd.DataFrame(rows)


def bootstrap(te, a="gbm", b="pickup", reps=4000):
    """Resample whole weeks, because neighboring nights share guests and errors."""
    rng = np.random.default_rng(SEED)
    out = []
    for h, g in te.groupby("h"):
        gain = (g[b] - g.occupied).abs() - (g[a] - g.occupied).abs()
        wk = gain.groupby((g.stay_date - pd.Timestamp(TEST_START)).dt.days // 7).agg(["sum", "size"]).to_numpy()
        i = rng.integers(0, len(wk), (reps, len(wk)))
        draws = wk[i, 0].sum(1) / wk[i, 1].sum(1)
        out.append(dict(h=h, gain=gain.mean(), lo=np.quantile(draws, 0.025), hi=np.quantile(draws, 0.975)))
    return pd.DataFrame(out)


SOFT = 0.80   # a "soft" night ends below 80% of the hotel's busiest night so far


def soft_nights(te):
    rows = []
    for (hotel, h), g in te.groupby(["hotel", "h"]):
        soft = g.occupied < SOFT * g.peak_so_far
        for m in METHODS:
            flag = g[m] < SOFT * g.peak_so_far
            low = (g[m] / g.peak_so_far).rank(method="first") <= soft.sum()     # same number of nights for every method
            rows.append(dict(hotel=hotel, h=h, method=m, soft=soft.sum(), flagged=flag.sum(), caught=(flag & soft).sum(),
                             caught_same_count=(low & soft).sum(), nights=len(g)))
    return pd.DataFrame(rows)


def main():
    con, df = load()
    q = con.sql("""
      SELECT COUNT(*) AS bookings, COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM raw)) AS identical_rows,
             COUNT(*) FILTER (stays_in_weekend_nights + stays_in_week_nights = 0) AS zero_nights,
             COUNT(*) FILTER (adr < 0 OR adr > 1000) AS odd_prices, COUNT(*) FILTER (adults + COALESCE(children,0) + babies = 0) AS no_guests,
             COUNT(*) FILTER (reservation_status = 'Canceled') AS canceled, COUNT(*) FILTER (reservation_status = 'No-Show') AS no_shows,
             COUNT(*) FILTER (reservation_status = 'Check-Out' AND reservation_status_date::DATE - strptime(arrival_date_year || ' ' ||
               arrival_date_month || ' ' || arrival_date_day_of_month, '%Y %B %-d')::DATE <> stays_in_weekend_nights + stays_in_week_nights) AS checkout_mismatch,
             COUNT(*) FILTER (lead_time IS NULL OR reservation_status_date IS NULL OR arrival_date_year IS NULL) AS missing_key_fields
      FROM raw""").df()
    q.T.rename(columns={0: "rows"}).to_csv(HERE / "quality.csv", index_label="check")
    bt = add_intervals(backtest(df))
    va, te = bt[bt.stay_date < TEST_START], bt[bt.stay_date >= TEST_START]
    s = pd.concat([score(va).assign(split="validation"), score(te).assign(split="test")])
    s.round(3).to_csv(HERE / "scores.csv", index=False)
    te.groupby(["hotel", "h"])[["on_books", "later_canceled", "no_shows", "booked_later", "occupied"]].mean().round(3).to_csv(HERE / "walk.csv")
    boot = bootstrap(te)
    boot.round(3).to_csv(HERE / "gain_vs_pickup.csv", index=False)
    soft_nights(te).to_csv(HERE / "decision.csv", index=False)
    imp = [dict(h=h, group=g, mae_rise=(z["perm_" + g] - z.occupied).abs().mean() - (z.gbm - z.occupied).abs().mean()) for h, z in te.groupby("h") for g in GROUPS]
    pd.DataFrame(imp).round(3).to_csv(HERE / "importance.csv", index=False)
    inside = (te.occupied >= te.lo.round()) & (te.occupied <= te.hi.round())
    ded = backtest(load(dedupe=True)[1], extras=False)
    ded = score(ded[ded.stay_date >= TEST_START]).groupby("method").mae.mean()
    info = dict(valid_mae=score(va).groupby("method").mae.mean().round(2).to_dict(), test_mae=score(te).groupby("method").mae.mean().round(2).to_dict(),
                chosen=score(va).groupby("method").mae.mean().idxmin(), coverage=round(inside.mean(), 4),
                coverage_by={f"{a}|{b}": round(v, 4) for (a, b), v in inside.groupby([te.hotel, te.h]).mean().items()},
                width_by={f"{a}|{b}": round(v, 1) for (a, b), v in (te.hi - te.lo).groupby([te.hotel, te.h]).mean().items()},
                dedupe_test_mae=ded.round(2).to_dict(), n_train={int(h): [int(g.n_train.min()), int(g.n_train.max())] for h, g in te.groupby("h")},
                peak=te.groupby("hotel").occupied.max().to_dict())
    (HERE / "model_info.json").write_text(json.dumps(info, indent=2, default=float) + "\n")
    keep = ["hotel", "h", "stay_date", "occupied", "on_books", "last_weekday", "last_year", "pickup", "ridge", "gbm", "lo", "hi", "peak_so_far"]
    te[keep].round({c: 1 for c in keep[3:]}).to_csv(HERE / "backtest.csv", index=False)
    return bt


if __name__ == "__main__":
    main()
    print((HERE / "model_info.json").read_text())
    for f in ["scores", "quality", "gain_vs_pickup", "decision", "walk", "importance"]:
        d = pd.read_csv(HERE / f"{f}.csv")
        print(d.query("split=='test'").round(2).to_string() if f == "scores" else d.to_string())
