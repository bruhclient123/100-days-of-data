"""Day 022 — Does an HbA1c test in hospital mean fewer readmissions?

JavaScript day (D3 + Observable Plot), statistics.
This script downloads the "Diabetes 130-US Hospitals" records, builds one row
per patient in DuckDB SQL, and compares 30-day readmission for patients who
did and did not get an HbA1c (average blood sugar) test during the stay:

  1. raw two-proportion comparison,
  2. inverse-probability-weighted (IPW) comparisons that balance the two groups
     on more and more patient characteristics, with bootstrap intervals,
  3. the same comparison inside each primary-diagnosis group (Holm-corrected),
  4. cross-checks: SQL direct standardisation and a logistic regression.

Only aggregated results are saved (data.json); no patient rows are published.
Run `python build.py --stats` to print the numbers without rebuilding the page.
The 1,000 bootstrap refits take about five minutes; add `--cached` to reuse them.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import json
import sys
import urllib.request
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import duckdb
import numpy as np
import pandas as pd
from scipy.stats import norm

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
CACHE = Path("/tmp/diabetes-130")
URL = "https://raw.githubusercontent.com/andrewwlong/diabetes_readmission/master/diabetic_data.csv"
SEED, REPS = 22, 1000

COHORT_SQL = """
CREATE TABLE cohort AS
WITH ordered AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY patient_nbr
                               ORDER BY encounter_id::BIGINT) AS stay_no
  FROM raw
), typed AS (
  SELECT *, TRY_CAST(diag_1 AS DOUBLE) AS icd FROM ordered
)
SELECT
  stay_no,
  (readmitted = '<30')::INT          AS readmit30,
  (A1Cresult <> 'None')::INT         AS tested,
  A1Cresult                          AS a1c,
  age                                AS age_band,
  regexp_extract(age, '([0-9]+)', 1)::INT + 5 AS age_mid,
  CASE WHEN diag_1 LIKE '250%' THEN 'Diabetes'
       WHEN icd BETWEEN 390 AND 459 OR icd = 785 THEN 'Circulatory'
       WHEN icd BETWEEN 460 AND 519 OR icd = 786 THEN 'Respiratory'
       WHEN icd BETWEEN 520 AND 579 OR icd = 787 THEN 'Digestive'
       WHEN icd BETWEEN 580 AND 629 OR icd = 788 THEN 'Genitourinary'
       WHEN icd BETWEEN 710 AND 739 THEN 'Musculoskeletal'
       WHEN icd BETWEEN 800 AND 999 THEN 'Injury'
       WHEN icd BETWEEN 140 AND 239 THEN 'Neoplasms'
       ELSE 'Other' END              AS diagnosis,
  number_inpatient::INT              AS prior_inpatient,
  number_emergency::INT              AS prior_er,
  number_outpatient::INT             AS prior_outpatient,
  CASE admission_type_id::INT WHEN 1 THEN 'Emergency' WHEN 7 THEN 'Emergency'
       WHEN 2 THEN 'Urgent' WHEN 3 THEN 'Elective' ELSE 'Not recorded' END AS admission,
  CASE WHEN admission_source_id::INT = 7 THEN 'Emergency room'
       WHEN admission_source_id::INT IN (1, 2, 3) THEN 'Referral'
       WHEN admission_source_id::INT IN (4, 5, 6, 10, 18, 22, 25, 26) THEN 'Transfer'
       ELSE 'Not recorded' END       AS source,
  COALESCE(medical_specialty, 'Missing') AS specialty,
  time_in_hospital::INT              AS days,
  number_diagnoses::INT              AS n_diagnoses,
  CASE WHEN discharge_disposition_id::INT = 1 THEN 'Home'
       WHEN discharge_disposition_id::INT IN (6, 8) THEN 'Home with care'
       WHEN discharge_disposition_id::INT IN (18, 25, 26) THEN 'Not recorded'
       WHEN discharge_disposition_id::INT = 7 THEN 'Left against advice'
       ELSE 'Another facility' END   AS discharge,
  COALESCE(race, 'Unknown')          AS race,
  gender
FROM typed
-- died or went to hospice: cannot be readmitted in the usual sense
WHERE discharge_disposition_id::INT NOT IN (11, 13, 14, 19, 20, 21)
"""

STANDARD_SQL = """
WITH strata AS (             -- one row per type of patient
  SELECT diagnosis, age_mid >= 60 AS older, LEAST(prior_inpatient, 2) AS prior,
         COUNT(*) AS n,
         AVG(readmit30) FILTER (tested = 1) AS rate_tested,
         AVG(readmit30) FILTER (tested = 0) AS rate_untested
  FROM cohort WHERE stay_no = 1
  GROUP BY ALL
)
SELECT SUM(n * rate_tested)   / SUM(n) AS std_tested,
       SUM(n * rate_untested) / SUM(n) AS std_untested,
       SUM(n * (rate_tested - rate_untested)) / SUM(n) AS std_gap,
       COUNT(*) AS strata, SUM(n) AS patients
FROM strata
WHERE rate_tested IS NOT NULL AND rate_untested IS NOT NULL
"""

STEPS = [
    {"key": "raw", "label": "No adjustment", "short": "Raw comparison"},
    {"key": "age", "label": "+ age", "short": "+ age"},
    {"key": "dx", "label": "+ main diagnosis", "short": "+ main diagnosis"},
    {"key": "prior", "label": "+ visits in the past year", "short": "+ past-year visits"},
    {"key": "adm", "label": "+ how they were admitted", "short": "+ how admitted"},
    {"key": "stay", "label": "+ the stay and discharge", "short": "+ stay and discharge"},
]
MAIN = 4       # everything known around admission; the last step adds things decided later in the stay

BALANCE = [
    ("Age", lambda d: d.age_mid),
    ("Main diagnosis: diabetes", lambda d: d.diagnosis == "Diabetes"),
    ("Main diagnosis: musculoskeletal", lambda d: d.diagnosis == "Musculoskeletal"),
    ("Hospital stays, past year", lambda d: d.prior_inpatient.clip(upper=5)),
    ("Outpatient visits, past year", lambda d: d.prior_outpatient.clip(upper=5)),
    ("Admitted through the ER", lambda d: d.source == "Emergency room"),
    ("Elective admission", lambda d: d.admission == "Elective"),
    ("Days in hospital", lambda d: d.days),
    ("Discharged to a facility", lambda d: d.discharge == "Another facility"),
]


def load():
    CACHE.mkdir(exist_ok=True)
    f = CACHE / "diabetic_data.csv"
    if not f.exists():
        urllib.request.urlretrieve(URL, f)
    con = duckdb.connect()
    con.execute(f"CREATE TABLE raw AS SELECT * FROM read_csv('{f}', nullstr='?', all_varchar=true)")
    con.execute(COHORT_SQL)
    quality = con.sql("""
        SELECT COUNT(*) AS stays, COUNT(DISTINCT patient_nbr) AS patients,
               COUNT(*) - COUNT(DISTINCT encounter_id) AS duplicate_ids,
               COUNT(*) FILTER (weight IS NULL) AS no_weight,
               COUNT(*) FILTER (payer_code IS NULL) AS no_payer,
               COUNT(*) FILTER (medical_specialty IS NULL) AS no_specialty,
               COUNT(*) FILTER (diag_1 IS NULL) AS no_diagnosis,
               COUNT(*) FILTER (race IS NULL) AS no_race,
               COUNT(*) FILTER (gender LIKE 'Unknown%') AS no_gender,
               COUNT(*) FILTER (discharge_disposition_id::INT IN (11,13,14,19,20,21)) AS died_or_hospice
        FROM raw""").df().iloc[0].astype(int).to_dict()
    d = con.sql("SELECT * FROM cohort WHERE stay_no = 1").df()
    quality["cohort"] = len(d)
    quality["first_stay_excluded"] = quality["patients"] - len(d)
    return con, d, quality


# ---------- inverse probability weighting ----------
def dummies(s, min_n=1):
    s = s.astype(str)
    keep = s.value_counts()
    s = s.where(s.map(keep) >= min_n, "Other/rare")
    return pd.get_dummies(s, drop_first=True).to_numpy(float)


def blocks(d):
    """Covariate columns added at each step."""
    return [
        np.ones((len(d), 1)),
        dummies(d.age_band.replace({"[0-10)": "young", "[10-20)": "young"})),
        dummies(d.diagnosis),
        np.column_stack([dummies(d.prior_inpatient.clip(upper=3)), dummies(d.prior_er.clip(upper=2)),
                         dummies(d.prior_outpatient.clip(upper=3))]),
        np.column_stack([dummies(d.admission), dummies(d.source), dummies(d.specialty, 1000)]),
        np.column_stack([dummies(d.days.clip(upper=10)), dummies(d.n_diagnoses.clip(3, 9)), dummies(d.discharge, 100)]),
    ]


def propensity(X, t, w, beta=None, tol=1e-6):
    """Weighted logistic regression by Newton's method (small ridge, capped steps for stability)."""
    beta = np.zeros(X.shape[1]) if beta is None else beta.copy()
    ridge = np.full(X.shape[1], 0.5)
    ridge[0] = 0                                           # never shrink the intercept
    for _ in range(25):
        p = 1 / (1 + np.exp(-X @ beta))
        H = (X * (w * p * (1 - p))[:, None]).T @ X + np.diag(ridge)
        step = np.clip(np.linalg.solve(H, X.T @ (w * (t - p)) - ridge * beta), -1, 1)
        beta += step
        if np.abs(step).max() < tol:
            break
    return beta, 1 / (1 + np.exp(-X @ beta))


def ipw(X, t, y, w, beta=None, tol=1e-6):
    beta, p = propensity(X, t, w, beta, tol)
    v = w * np.where(t == 1, 1 / p, 1 / (1 - p))
    a, b = t == 1, t == 0
    return (v[a] @ y[a]) / v[a].sum(), (v[b] @ y[b]) / v[b].sum(), beta, p, v


G = {}


def one_rep(seed):
    rng = np.random.default_rng(seed)
    w = rng.multinomial(len(G["t"]), np.full(len(G["t"]), 1 / len(G["t"]))).astype(float)
    out = [ipw(X, G["t"], G["y"], w, b, 1e-3)[:2] for X, b in zip(G["X"], G["beta"])]
    for idx, Xs, betas in G["groups"]:
        out += [ipw(X, G["t"][idx], G["y"][idx], w[idx], b, 1e-3)[:2] for X, b in zip(Xs, betas)]
    return out


def wilson(k, n, z=1.96):
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return c - h, c + h


def n_per_arm(p0, drop, power=0.8, alpha=0.05):
    p1 = p0 - drop
    z = norm.ppf(1 - alpha / 2) + norm.ppf(power)
    return int(np.ceil(z ** 2 * (p0 * (1 - p0) + p1 * (1 - p1)) / drop ** 2))


def analyse(con, d, quality):
    t, y = d.tested.to_numpy(float), d.readmit30.to_numpy(float)
    B = blocks(d)
    X = [np.column_stack(B[:i + 1]) for i in range(len(STEPS))]
    w1 = np.ones(len(d))
    fits = [ipw(x, t, y, w1) for x in X]

    dx_order = d.diagnosis.value_counts().index.tolist()
    groups, gfits = [], []
    for g in dx_order:
        idx = np.flatnonzero(d.diagnosis == g)
        sub = [np.column_stack([b[idx] for j, b in enumerate(B[:i + 1]) if j != 2]) for i in range(len(STEPS))]
        # inside a small group, fold categories with under 10 tested or untested patients into the reference
        tg = t[idx]
        ok = lambda x: (np.minimum(x[tg == 1].sum(0), x[tg == 0].sum(0)) >= 10) & ((x.std(0) > 0) | (np.arange(x.shape[1]) == 0))
        sub = [x[:, ok(x)] for x in sub]
        f = [ipw(x, t[idx], y[idx], w1[idx]) for x in sub]
        gfits.append(f)
        groups.append((idx, sub, [r[2] for r in f]))
    G.update(t=t, y=y, X=X, beta=[f[2] for f in fits], groups=groups)
    saved = CACHE / "bootstrap.npy"
    if "--cached" in sys.argv and saved.exists():          # reuse the last bootstrap while editing the page
        reps = np.load(saved)
    else:
        with Pool(os.cpu_count()) as pool:
            reps = np.array(pool.map(one_rep, [SEED * 100_000 + i for i in range(REPS)], chunksize=10))
        np.save(saved, reps)
    assert np.isfinite(reps).all()

    def summary(point, r):
        gap = point[0] - point[1]
        gaps = r[:, 0] - r[:, 1]
        lo, hi = np.percentile(gaps, [2.5, 97.5])
        se = gaps.std(ddof=1)
        return {"t": point[0], "u": point[1], "gap": gap, "lo": lo, "hi": hi, "se": se,
                "tlo": np.percentile(r[:, 0], 2.5), "thi": np.percentile(r[:, 0], 97.5),
                "ulo": np.percentile(r[:, 1], 2.5), "uhi": np.percentile(r[:, 1], 97.5),
                "p": 2 * norm.sf(abs(gap / se))}

    steps = [{**s, **summary(f[:2], reps[:, i])} for i, (s, f) in enumerate(zip(STEPS, fits))]
    k = len(STEPS)
    dx = []
    for j, g in enumerate(dx_order):
        idx = groups[j][0]
        dx.append({"g": g, "n": len(idx), "nt": int(t[idx].sum()),
                   "s": [summary(gfits[j][i][:2], reps[:, k + j * k + i]) for i in range(k)]})
    for i in range(k):                                     # Holm correction across the nine groups
        ps = sorted(range(len(dx)), key=lambda j: dx[j]["s"][i]["p"])
        run = 0
        for r, j in enumerate(ps):
            run = max(run, min(1, dx[j]["s"][i]["p"] * (len(dx) - r)))
            dx[j]["s"][i]["holm"] = run

    # covariate balance: standardised mean difference at every step
    bal = []
    for name, fn in BALANCE:
        x = fn(d).to_numpy(float)
        sd = np.sqrt((x[t == 1].var() + x[t == 0].var()) / 2)
        row = [(np.average(x[t == 1], weights=f[4][t == 1]) - np.average(x[t == 0], weights=f[4][t == 0])) / sd for f in fits]
        bal.append({"v": name, "s": row, "mt": x[t == 1].mean(), "mu": x[t == 0].mean()})

    # classic two-proportion z test for the raw gap
    n1, n0, k1, k0 = t.sum(), (1 - t).sum(), (t * y).sum(), ((1 - t) * y).sum()
    pool_p = (k1 + k0) / (n1 + n0)
    z = (k1 / n1 - k0 / n0) / np.sqrt(pool_p * (1 - pool_p) * (1 / n1 + 1 / n0))
    steps[0]["p"] = 2 * norm.sf(abs(z))                    # the raw row reports the classic test
    main = fits[MAIN]
    st = {"n": len(d), "n_tested": int(n1), "n_untested": int(n0), "k_tested": int(k1), "k_untested": int(k0),
          "overall": pool_p, "z_p": 2 * norm.sf(abs(z)), "min_expected": float(min(n1, n0) * pool_p),
          "ps_min": float(main[3].min()), "ps_max": float(main[3].max()),
          "max_weight": float((main[4] / main[4].mean()).max()),
          "ess_tested": float(main[4][t == 1].sum() ** 2 / (main[4][t == 1] ** 2).sum()),
          "mde80": float(steps[MAIN]["se"] * (norm.ppf(.975) + norm.ppf(.8))),
          "max_smd_main": float(max(abs(b["s"][MAIN]) for b in bal[:7]))}

    # who comes back: simple rates by factor
    def rates(col_sql, where="stay_no = 1"):
        q = con.sql(f"""SELECT {col_sql} AS g, COUNT(*) AS n, SUM(readmit30) AS k,
                               SUM(readmit30) * 1.0 / SUM(SUM(readmit30)) OVER () AS share_k,
                               COUNT(*) * 1.0 / SUM(COUNT(*)) OVER () AS share_n
                        FROM cohort WHERE {where} GROUP BY 1 ORDER BY 1""").df()
        q["rate"] = q.k / q.n
        q["lo"], q["hi"] = wilson(q.k, q.n)
        return q
    buck = lambda c: f"CASE WHEN {c} >= 3 THEN '3 or more' ELSE {c}::VARCHAR END"
    factors = {
        "Hospital stays in the past year": rates(buck("prior_inpatient")),
        "ER visits in the past year": rates(buck("prior_er")),
        "Age": rates("CASE WHEN age_mid < 40 THEN 'Under 40' WHEN age_mid < 60 THEN '40–59' WHEN age_mid < 80 THEN '60–79' ELSE '80 and over' END"),
        "Days in hospital": rates("CASE WHEN days <= 2 THEN '1–2' WHEN days <= 4 THEN '3–4' WHEN days <= 7 THEN '5–7' ELSE '8–14' END"),
    }
    order = {"Age": ["Under 40", "40–59", "60–79", "80 and over"]}
    fac = []
    for name, q in factors.items():
        if name in order:
            q = q.set_index("g").loc[order[name]].reset_index()
        fac.append({"name": name, "rows": q.to_dict("records")})
    allstays = rates(buck("prior_inpatient"), "TRUE")

    # cross-checks
    std = con.sql(STANDARD_SQL).df().iloc[0].to_dict()
    import statsmodels.api as sm
    checks = {}
    extra = np.column_stack([X[MAIN], dummies(d.race), dummies(d.gender, 10)])
    for nm, x in {"raw": X[0], "main": X[MAIN], "stay": X[5]}.items():
        r = sm.Logit(y, np.column_stack([t, x])).fit(disp=0, method="newton", maxiter=100)
        ci = r.conf_int()[0]
        checks[nm] = {"or": np.exp(r.params[0]), "lo": np.exp(ci[0]), "hi": np.exp(ci[1]), "p": r.pvalues[0],
                      "converged": bool(r.mle_retvals["converged"])}
    a, b = ipw(extra, t, y, w1)[:2]
    checks["ipw_plus_race_sex_gap"] = a - b
    # is the diagnosis pattern itself more than noise? Cochran's Q on the adjusted gaps
    from scipy.stats import chi2
    for i, nm in [(0, "raw"), (MAIN, "main"), (5, "stay")]:
        g_ = np.array([q["s"][i]["gap"] for q in dx]); v_ = 1 / np.array([q["s"][i]["se"] for q in dx]) ** 2
        Q = (v_ * (g_ - (v_ @ g_) / v_.sum()) ** 2).sum()
        checks[f"Q_{nm}"] = {"Q": Q, "p": chi2.sf(Q, len(dx) - 1)}
    p0 = st["overall"]
    trial = {f"{dr}pp_{pw}": n_per_arm(p0, dr / 100, pw) for dr in (0.5, 0.7, 1, 1.5, 2, 3) for pw in (.8, .9)}
    return {"steps": steps, "main": MAIN, "dx": dx, "balance": bal, "factors": fac, "st": st, "quality": quality}, \
        {"std": std, "checks": checks, "trial": trial, "allstays": allstays}


def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return float(f"{float(o):.6g}")
    return o


def report(data, extra):
    pc = lambda v: f"{100 * v:.3f}"
    print("quality", data["quality"]); print("st", clean(data["st"]))
    for s in data["steps"]:
        print(s["short"], "| tested", pc(s["t"]), "untested", pc(s["u"]), "gap", pc(s["gap"]), "CI", pc(s["lo"]), pc(s["hi"]), "p", round(s["p"], 4))
    for g in data["dx"]:
        for i in (0, MAIN, 5):
            s = g["s"][i]
            print(g["g"], g["n"], g["nt"], STEPS[i]["key"], pc(s["t"]), pc(s["u"]), "gap", pc(s["gap"]), pc(s["lo"]), pc(s["hi"]), "p", round(s["p"], 4), "holm", round(s["holm"], 4))
    for b in data["balance"]:
        print(b["v"], round(b["mt"], 3), round(b["mu"], 3), [round(v, 3) for v in b["s"]])
    for f in data["factors"]:
        print(f["name"]); print(pd.DataFrame(f["rows"]).round(4).to_string())
    print("all stays\n", extra["allstays"].round(4).to_string())
    print(clean(extra["std"])); print(json.dumps(clean(extra["checks"]), indent=1)); print(extra["trial"])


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


META = {
    "day": 22,
    "date": "2026-12-23",
    "title": "Does a Blood-Sugar Test in Hospital Mean Fewer Readmissions?",
    "summary": "",
    "dataset": "Diabetes 130-US Hospitals, 1999–2008 (UCI, Strack et al. 2014): 101,766 hospital stays by 71,518 patients with diabetes",
    "chart_type": "Animated adjustment ladder + covariate balance plot + subgroup interval plot + trial-size planner (D3 + Plot)",
    "tracks": ["stats", "sql", "js"],
    "skills": ["JavaScript", "D3", "Observable Plot", "transitions", "hypothesis testing", "two-proportion z-test",
               "confounding adjustment", "propensity scores (inverse probability weighting)", "bootstrap confidence intervals",
               "covariate balance", "multiple-comparison correction (Holm)", "sample size and power", "logistic regression",
               "DuckDB SQL", "CTEs", "window functions (ROW_NUMBER)", "data-quality checks", "linked views"],
}


def main():
    con, d, quality = load()
    data, extra = analyse(con, d, quality)
    report(data, extra)
    if "--stats" in sys.argv:
        return
    r, m, s = data["steps"][0], data["steps"][MAIN], data["st"]
    META["summary"] = (
        f"In {s['n']:,} hospital patients with diabetes, those given an HbA1c test were readmitted within 30 days "
        f"{100 * r['t']:.1f}% of the time, against {100 * r['u']:.1f}% for the rest (p = {s['z_p']:.3f}). "
        f"After balancing the groups on age, diagnosis, past-year visits and how they were admitted, the gap shrinks to "
        f"{abs(100 * m['gap']):.1f} points and is not significant (p = {m['p']:.2f}).")
    blob = json.dumps(clean(data), separators=(",", ":"), ensure_ascii=False)
    (HERE / "data.json").write_text(blob)
    html = (HERE / "chart.template.html").read_text()
    (HERE / "chart.html").write_text(html.replace("/*__DATA__*/", blob))
    screenshot()
    (HERE / "meta.json").write_text(json.dumps(META, indent=2, ensure_ascii=False) + "\n")
    rebuild_index()
    print(META["summary"])


if __name__ == "__main__":
    main()
