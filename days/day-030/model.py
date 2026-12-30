"""Day 030 data and modeling: re-reading OSHA injury reports under one set of rules.

DuckDB SQL cleans the reports and maps two versions of the event codebook to the same
11 hazard groups. Two text classifiers (TF-IDF + logistic regression) then learn the
"old rules" (labels up to 2021) and the "new rules" (labels from 2024) and re-label
every report, so years on either side of the switch can be compared.
"""
import re
import tempfile
import urllib.request
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, log_loss

URL = "https://raw.githubusercontent.com/elliotherrera/osha-severe-injury-reports/main/January2015toNovember2025.csv"
HAZARDS = ["Running machinery", "Struck or pinned by objects", "Fall to a lower level", "Vehicles & mobile equipment",
           "Slip, trip or same-level fall", "Heat, cold & burns", "Electricity", "Fire & explosion",
           "Chemicals & toxic air", "Overexertion", "People & animals"]
SECTORS = ["All industrial", "Manufacturing", "Construction", "Transport & warehousing", "Mining, oil, gas & utilities"]
FOCUS = HAZARDS[0]

SQL_REPORTS = """
CREATE TABLE reports AS
WITH typed AS (
  SELECT UPA AS id, strptime(EventDate, '%m/%d/%Y')::DATE AS day, "Primary NAICS" AS naics, Event AS ev,
         regexp_replace(trim(EventTitle), '\\s{2,}', ', ', 'g') AS code_title,
         coalesce(Amputation::DOUBLE, 0) > 0 AS amputation, "Final Narrative" AS story
  FROM read_csv('{path}', all_varchar = true, strict_mode = false)
),
split AS (
  SELECT *, day >= DATE '2024-01-01' AS new_book,          -- the codes change meaning on this date
         left(ev, 1) AS d1, left(ev, 2) AS d2, left(ev, 3) AS d3,
         CASE WHEN left(naics, 2) IN ('31', '32', '33') THEN 'Manufacturing'
              WHEN left(naics, 2) = '23'                THEN 'Construction'
              WHEN left(naics, 2) IN ('48', '49')       THEN 'Transport & warehousing'
              WHEN left(naics, 2) IN ('21', '22')       THEN 'Mining, oil, gas & utilities' END AS sector
  FROM typed
)
SELECT id, day, year(day) AS yr, quarter(day) AS qtr, sector, ev, code_title, amputation, new_book, story,
  CASE
    WHEN ev IS NULL OR d1 = '9' OR d2 IN ('40', '49', '50', '57', '59', '60') THEN NULL   -- unspecified
    WHEN d1 = '1' OR (new_book AND d2 IN ('61', '62'))                    THEN 'People & animals'
    WHEN d1 = '2' OR d3 = CASE WHEN new_book THEN '655' ELSE '621' END    THEN 'Vehicles & mobile equipment'
    WHEN d1 = '3'                                                         THEN 'Fire & explosion'
    WHEN d1 = '7'                                                         THEN 'Overexertion'
    WHEN d2 = '51'                                                        THEN 'Electricity'
    WHEN d2 = '53'                                                        THEN 'Heat, cold & burns'
    WHEN d1 = '5'                                                         THEN 'Chemicals & toxic air'
    WHEN CASE WHEN new_book THEN d2 = '41' ELSE d2 IN ('43', '44', '45') END THEN 'Fall to a lower level'
    WHEN d1 = '4'                                                         THEN 'Slip, trip or same-level fall'
    WHEN CASE WHEN new_book THEN d2 = '65' ELSE d3 = '641' OR ev LIKE '6311%' END THEN 'Running machinery'
    WHEN d1 = '6'                                                         THEN 'Struck or pinned by objects'
  END AS hazard
FROM split WHERE sector IS NOT NULL
"""

SQL_YOY = """
WITH yearly AS (
  SELECT hazard, yr, count(*) AS n FROM reports WHERE hazard IS NOT NULL AND yr <= 2024 GROUP BY ALL
)
SELECT hazard, yr, n, n / lag(n) OVER (PARTITION BY hazard ORDER BY yr) - 1 AS change,
       rank() OVER (PARTITION BY yr ORDER BY n DESC) AS place
FROM yearly ORDER BY hazard, yr
"""

# Hand-written baseline: the first rule that matches wins.
RULES = [
    ("People & animals", r"\b(assault|attacked|punched|stabbed|shot by|robber|bitten|bit by|stung|dog|snake|bees?|wasps?|spider|cow|bull|horse)\b"),
    ("Electricity", r"\b(electrocut\w*|electric shock|electrical shock|shocked|arc flash|energized|volts?)\b"),
    ("Fire & explosion", r"\b(explo\w+|fire|ignit\w+|flash fire)\b"),
    ("Heat, cold & burns", r"\b(heat|dehydrat\w*|burn\w*|scald\w*|hot|frostbite|hypothermia)\b"),
    ("Chemicals & toxic air", r"\b(chemical|inhal\w+|fumes?|acid|carbon monoxide|ammonia|chlorine|vapors?)\b"),
    ("Vehicles & mobile equipment", r"\b(forklift|truck|vehicle|car|tractor|atv|pallet jack|loader|excavator)\b.*\b(struck|ran over|collided|crash\w*|overturn\w*|tipped|rolled)\b|\b(struck by|run over by|hit by) (a|an|the) (\w+ )?(forklift|truck|vehicle|car|tractor|loader)\b"),
    ("Fall to a lower level", r"\bfell\b.*\b(feet|foot|ladder|roof|scaffold\w*|platform|stairs?|truck|trailer|dock|through|lift)\b|\b(ladder|roof|scaffold)\b.*\bfell\b"),
    ("Slip, trip or same-level fall", r"\b(slipped|tripped|fell)\b"),
    ("Running machinery", r"\b(saw|machine|conveyor|press|blade|rollers?|lathe|drill|belt|gears?|auger|grinder|mixer|chain|pulley|fan)\b"),
    ("Overexertion", r"\b(lifting|strain\w*|hernia|sprain\w*)\b"),
]
RULES = [(h, re.compile(p)) for h, p in RULES]


def keyword_rule(text: str) -> str:
    return next((h for h, p in RULES if p.search(text)), "Struck or pinned by objects")


def load() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    path = Path(tempfile.gettempdir()) / "osha_severe_injury.csv"
    if not path.exists():
        urllib.request.urlretrieve(URL, path)
    con = duckdb.connect()
    con.execute(SQL_REPORTS.replace("{path}", str(path)))
    q = lambda s: con.sql(s).df()
    raw = q(f"SELECT * FROM read_csv('{path}', all_varchar = true, strict_mode = false)")
    r = q("SELECT * FROM reports ORDER BY day, id")
    # letters only: drops dates, times and measurements, whose style could give the year away
    r["text"] = r.story.str.lower().str.replace(r"[^a-z]+", " ", regex=True).str.strip()
    month = q("""SELECT strftime(day, '%Y-%m') AS m, avg((left(ev, 2) = '65')::INT) AS s FROM reports
                 WHERE day BETWEEN '2023-10-01' AND '2024-03-31' GROUP BY 1 ORDER BY 1""")
    quality = {
        "rows in the file": len(raw), "reports in the four industrial sectors": len(r),
        "duplicate report keys (UPA)": int(raw.UPA.duplicated().sum()), "repeated ID values": int(raw.ID.duplicated().sum()),
        "no usable event code (unspecified, left out)": int(r.hazard.isna().sum()),
        "missing narratives (industrial)": int(r.story.isna().sum()), "narratives under 25 letters": int((r.text.str.len() < 25).sum()),
        "repeated narratives (industrial)": int(r.text.duplicated().sum()),
        "missing industry code": int(raw["Primary NAICS"].isna().sum()), "first date": str(r.day.min())[:10], "last date": str(r.day.max())[:10],
        "share coded 65x, Dec 2023": round(float(month.s[2]), 4), "share coded 65x, Jan 2024": round(float(month.s[3]), 4),
    }
    return r, q(SQL_YOY), quality


class Reader:
    """TF-IDF + logistic regression that files a narrative under a hazard."""

    def __init__(self, train: pd.DataFrame, C: float):
        self.vec = TfidfVectorizer(ngram_range=(1, 2), min_df=5, sublinear_tf=True, max_features=60000)
        self.clf = LogisticRegression(C=C, max_iter=400).fit(self.vec.fit_transform(train.text), train.hazard)

    def proba(self, d: pd.DataFrame) -> np.ndarray:
        return self.clf.predict_proba(self.vec.transform(d.text))

    def read(self, d: pd.DataFrame) -> np.ndarray:
        return self.clf.classes_[self.proba(d).argmax(1)]


def tune(train, valid, grid=(1, 3, 8, 20)) -> tuple[float, dict]:
    scores = {C: f1_score(valid.hazard, Reader(train, C).read(valid), average="macro") for C in grid}
    return max(scores, key=scores.get), scores


def scores(name, truth, pred, proba=None, classes=None, seed=0) -> dict:
    hit = (np.asarray(truth) == np.asarray(pred)).astype(float)
    bs = np.random.default_rng(seed).choice(hit, (1000, len(hit))).mean(1)
    return {"who": name, "n": len(hit), "accuracy": accuracy_score(truth, pred), "lo": np.percentile(bs, 2.5), "hi": np.percentile(bs, 97.5),
            "macro_f1": f1_score(truth, pred, average="macro", zero_division=0),
            "log_loss": log_loss(truth, proba, labels=classes) if proba is not None else np.nan}


def count(s: pd.Series) -> pd.Series:
    return s.value_counts().reindex(HAZARDS, fill_value=0).astype(float)


def factor(rec: pd.Series, est: pd.Series, both_rec: pd.Series, both_est: pd.Series) -> pd.Series:
    """Recorded / read count where both are known. Falls back to the all-sector factor for thin cells."""
    return (rec / est).where(est >= 100, both_rec / both_est)


def restate(k: pd.DataFrame, n_boot=1000, seed=1) -> pd.DataFrame:
    """2023 -> 2024 change by sector and hazard: as recorded, under the old rules, under the new rules."""
    rng = np.random.default_rng(seed)
    code = {h: i for i, h in enumerate(HAZARDS)}
    k = k.assign(R=k.hazard.map(code), O=k.old.map(code), N=k.new.map(code))
    rows = []
    B = lambda x: np.bincount(x, minlength=len(HAZARDS)).astype(float)

    def one(yr, yr_all):
        fo = np.where(B(np.r_[yr[2022][1], yr[2023][1]]) >= 100, (B(yr[2022][0]) + B(yr[2023][0])) / np.maximum(B(yr[2022][1]) + B(yr[2023][1]), 1),
                      (B(yr_all[2022][0]) + B(yr_all[2023][0])) / (B(yr_all[2022][1]) + B(yr_all[2023][1])))
        fn = np.where(B(yr[2025][2]) >= 100, B(yr[2025][0]) / np.maximum(B(yr[2025][2]), 1), B(yr_all[2025][0]) / B(yr_all[2025][2]))
        r23, r24, o24, n23 = B(yr[2023][0]), B(yr[2024][0]), B(yr[2024][1]) * fo, B(yr[2023][2]) * fn
        with np.errstate(divide="ignore", invalid="ignore"):
            return r23, r24, o24, n23, r24 / r23 - 1, o24 / r23 - 1, r24 / n23 - 1

    full = {y: g[["R", "O", "N"]].to_numpy().T for y, g in k[k.yr >= 2022].groupby("yr")}
    for s in SECTORS:
        g = k if s == SECTORS[0] else k[k.sector == s]
        yr = {y: a[["R", "O", "N"]].to_numpy().T for y, a in g[g.yr >= 2022].groupby("yr")}
        est = one(yr, full)
        bs = []
        for _ in range(n_boot):
            b = {y: a[:, rng.integers(0, a.shape[1], a.shape[1])] for y, a in yr.items()}
            bs.append(one(b, b if s == SECTORS[0] else full)[4:])
        lo, hi = np.nanpercentile(np.array(bs), [2.5, 97.5], axis=0)
        for i, h in enumerate(HAZARDS):
            rows.append(dict(sector=s, hazard=h, rec23=est[0][i], rec24=est[1][i], old24=est[2][i], new23=est[3][i],
                             recorded=est[4][i], rec_lo=lo[0][i], rec_hi=hi[0][i], old_rules=est[5][i], old_lo=lo[1][i], old_hi=hi[1][i],
                             new_rules=est[6][i], new_lo=lo[2][i], new_hi=hi[2][i]))
    return pd.DataFrame(rows)


def series(k: pd.DataFrame) -> pd.DataFrame:
    """Quarterly counts: as recorded, plus each reader's version of the years it did not train on."""
    out = []
    allr = lambda g, c: count(g[c])
    for s in SECTORS:
        g = k if s == SECTORS[0] else k[k.sector == s]
        chk, chk_all = g[g.yr.between(2022, 2023)], k[k.yr.between(2022, 2023)]
        fo = factor(allr(chk, "hazard"), allr(chk, "old"), allr(chk_all, "hazard"), allr(chk_all, "old"))
        t, t_all = g[g.yr == 2025], k[k.yr == 2025]
        fn = factor(allr(t, "hazard"), allr(t, "new"), allr(t_all, "hazard"), allr(t_all, "new"))
        for (y, qtr), d in g[~((g.yr == 2025) & (g.qtr == 4))].groupby(["yr", "qtr"]):
            for h in HAZARDS:
                base = dict(sector=s, hazard=h, quarter=f"{y}-{3 * qtr - 2:02d}-01", label=f"Q{qtr} {y}")
                out.append({**base, "line": "As recorded", "n": int((d.hazard == h).sum())})
                if y >= 2022:
                    out.append({**base, "line": "Re-read under the old rules", "n": (d.old == h).sum() * fo[h]})
                if y <= 2023:
                    out.append({**base, "line": "Re-read under the new rules", "n": (d.new == h).sum() * fn[h]})
    return pd.DataFrame(out)


def placebo(k: pd.DataFrame, C: float) -> pd.DataFrame:
    """Same method in years with no codebook change: train to Y-2, scale on Y-1, estimate Y."""
    out = []
    for y in range(2018, 2025):
        rd = Reader(k[k.yr <= y - 2], C)
        prev, cur = k[k.yr == y - 1], k[k.yr == y]
        est = count(pd.Series(rd.read(cur))) * count(prev.hazard) / count(pd.Series(rd.read(prev)))
        for h in HAZARDS:
            out.append(dict(year=y, hazard=h, recorded=int((cur.hazard == h).sum()), estimated=est[h]))
    p = pd.DataFrame(out)
    p["gap"] = p.recorded / p.estimated - 1      # recorded count against what the previous rules imply
    return p


def build() -> dict:
    r, yoy, quality = load()
    k = r[r.hazard.notna()].reset_index(drop=True)
    first = k.drop_duplicates("text")            # train and score on distinct narratives only
    part = lambda a, b: first[first.yr.between(a, b)]

    # the old rules: train 2015-21, tune on 2022, test on 2023
    C, grid = tune(part(2015, 2021), part(2022, 2022))
    old = Reader(part(2015, 2021), C)
    # the new rules: tune on the last quarter of 2024, train on all of 2024, test on 2025
    d24 = part(2024, 2024)
    Cn, grid_n = tune(d24[d24.qtr <= 3], d24[d24.qtr == 4])
    new = Reader(d24, Cn)
    k["old"], k["new"], k["rule"] = old.read(k), new.read(k), k.text.map(keyword_rule)

    t23, t24, t25 = part(2023, 2023), d24, part(2025, 2025)
    major = part(2015, 2021).hazard.mode()[0]
    both = Reader(part(2015, 2024), C)
    table = pd.DataFrame([
        {"test": "2023 (old codebook)", **scores("Text model, old rules", t23.hazard, old.read(t23), old.proba(t23), old.clf.classes_)},
        {"test": "2023 (old codebook)", **scores("Keyword rules", t23.hazard, t23.text.map(keyword_rule))},
        {"test": "2023 (old codebook)", **scores("Most common hazard", t23.hazard, [major] * len(t23))},
        {"test": "2024 (new codebook)", **scores("Text model, old rules", t24.hazard, old.read(t24), old.proba(t24), old.clf.classes_)},
        {"test": "2025 (new codebook)", **scores("Text model, old rules", t25.hazard, old.read(t25), old.proba(t25), old.clf.classes_)},
        {"test": "2025 (new codebook)", **scores("Text model, new rules (2024 only)", t25.hazard, new.read(t25), new.proba(t25), new.clf.classes_)},
        {"test": "2025 (new codebook)", **scores("Text model, all years mixed", t25.hazard, both.read(t25), both.proba(t25), both.clf.classes_)},
        {"test": "2025 (new codebook)", **scores("Keyword rules", t25.hazard, t25.text.map(keyword_rule))},
        {"test": "2025 (new codebook)", **scores("Most common hazard", t25.hazard, [d24.hazard.mode()[0]] * len(t25))},
    ])
    f1 = []
    for who, pred in (("Text model", old.read(t23)), ("Keyword rules", t23.text.map(keyword_rule))):
        for h, v in zip(HAZARDS, f1_score(t23.hazard, pred, labels=HAZARDS, average=None, zero_division=0)):
            f1.append(dict(hazard=h, who=who, f1=v, n=int((t23.hazard == h).sum())))

    # which new codes the old rules would not have called running machinery
    m = k[(k.yr >= 2024) & (k.hazard == FOCUS)]
    moved = m.assign(filed=np.where(m.old.isin([FOCUS, "Struck or pinned by objects", "Vehicles & mobile equipment"]), m.old, "Other hazards"))
    moved = moved.groupby(["code_title", "filed"]).size().rename("n").reset_index()
    moved["total"] = moved.groupby("code_title").n.transform("sum")
    moved["share"] = moved.n / moved.total

    coef = pd.DataFrame(old.clf.coef_, index=old.clf.classes_, columns=old.vec.get_feature_names_out())
    terms = pd.DataFrame([dict(hazard=h, rank=i + 1, term=t, weight=w) for h in HAZARDS for i, (t, w) in enumerate(coef.loc[h].nlargest(8).items())])

    # robustness: a crosswalk that leaves "struck against moving part of machinery" (old code 6311) out of machinery
    m23, m24 = k[(k.yr == 2023) & (k.hazard == FOCUS)], k[(k.yr == 2024) & (k.hazard == FOCUS)]
    amp = r.groupby("yr").amputation.sum()
    extra = {"C_old": C, "grid_old": grid, "C_new": Cn, "grid_new": grid_n, "n_train_old": len(part(2015, 2021)), "n_train_new": len(d24), "n_valid": len(part(2022, 2022)),
             "terms_old": len(old.vec.vocabulary_), "narrow_2023": int((~m23.ev.str.startswith("6311")).sum()), "m23": len(m23), "m24": len(m24),
             "amputations": amp.to_dict(), "amp_in_machinery_23": int(m23.amputation.sum()), "total": r.groupby("yr").size().to_dict(),
             "unread_old": {y: float((old.vec.transform(first[first.yr == y].text).getnnz(1) / first[first.yr == y].text.str.split().str.len()).mean()) for y in (2022, 2023, 2024, 2025)},
             "hours": first.groupby("yr").text.apply(lambda s: s.str.split().str.len().median()).to_dict()}
    return {"k": k, "yoy": yoy, "quality": quality, "table": table, "f1": pd.DataFrame(f1), "change": restate(k), "series": series(k),
            "placebo": placebo(first, C), "moved": moved, "terms": terms, "extra": extra}


if __name__ == "__main__":
    import json
    import pickle
    D = build()
    pickle.dump(D, open(Path(tempfile.gettempdir()) / "day030.pkl", "wb"))
    pd.set_option("display.width", 250, "display.max_columns", 30, "display.max_rows", 200)
    print(json.dumps(D["quality"], indent=1), D["extra"], sep="\n")
    print(D["table"].round(4), D["f1"].pivot(index="hazard", columns="who", values="f1").round(3), D["change"].round(3), sep="\n")
    print(D["placebo"].pivot(index="hazard", columns="year", values="gap").round(3), sep="\n")
    print(D["moved"].pivot(index="code_title", columns="filed", values="share").round(2), D["moved"].groupby("code_title").total.first(), sep="\n")
    print(D["terms"].groupby("hazard").term.apply(", ".join).to_string())
    print(D["yoy"][D["yoy"].yr >= 2022])
