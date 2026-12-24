"""Day 023, part 1: download, clean, engineer features in SQL, train and test the models.

    python days/day-023/chart.py --train     # runs this file (about 4 minutes on CPU), then draws the dashboard

Everything the dashboard needs is written to small CSV / JSON files in this folder.
"""
import json
import urllib.request
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
URL = "https://raw.githubusercontent.com/thomasXwang/UCI-Credit-card-defaults/master/UCI_Credit_Card.csv"
SEED = 23
MODELS = {"rule": "Status lookup", "lr": "Logistic regression", "gb": "Gradient boosting", "nn": "Neural network (GRU)"}

# ---------------------------------------------------------------- SQL
SQL_CLEAN = """
CREATE TABLE accounts AS
SELECT * EXCLUDE (rn) FROM (
  SELECT ID AS id, LIMIT_BAL AS credit_limit, SEX AS sex, AGE AS age, EDUCATION AS education, MARRIAGE AS marriage,
         COLUMNS('^(PAY|BILL)_.*'), "default.payment.next.month" AS defaulted,
         row_number() OVER (PARTITION BY COLUMNS(* EXCLUDE (ID)) ORDER BY ID) AS rn
  FROM raw)
WHERE rn = 1
"""

# One row per account per month. month 1 = April 2005 ... month 6 = September 2005.
SQL_MONTHLY = """
CREATE TABLE monthly AS
WITH long AS (
  {unions}
)
SELECT *,
       bill / credit_limit AS utilization,
       lag(bill) OVER w AS last_bill,
       -- a payment settles the statement from the month before
       CASE WHEN lag(bill) OVER w > 0 THEN least(paid / lag(bill) OVER w, 1.5) END AS share_paid
FROM long
WINDOW w AS (PARTITION BY id ORDER BY month)
"""

SQL_FEATURES = """
CREATE TABLE features AS
WITH agg AS (
  SELECT id,
         max(status)  FILTER (month = 6)            AS status_now,
         max(bill)    FILTER (month = 6)            AS balance_now,
         max(utilization) FILTER (month = 6)        AS util_now,
         avg(utilization)                           AS util_avg,
         regr_slope(utilization, month)             AS util_trend,
         max(greatest(status, 0))                   AS worst_delay,
         count(*) FILTER (status >= 1)              AS months_late,
         count(*) FILTER (month >= 4 AND status >= 1) AS late_last_3,
         coalesce(avg(share_paid), 1)               AS share_paid_avg,
         coalesce(max(share_paid) FILTER (month = 6), 1) AS share_paid_now,
         count(*) FILTER (paid = 0 AND last_bill > 0) AS missed_payments,
         sum(paid)                                  AS paid_total
  FROM monthly GROUP BY id
)
SELECT agg.*, a.credit_limit, a.defaulted, a.sex, a.age, a.education, a.marriage
FROM agg JOIN accounts a USING (id) ORDER BY id
"""


def build_tables(csv: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("CREATE TABLE raw AS SELECT * FROM read_csv(?, header = true)", [str(csv)])
    raw_cols = [c[0] for c in con.execute("DESCRIBE raw").fetchall() if c[0] != "ID"]
    con.execute(SQL_CLEAN.replace("COLUMNS(* EXCLUDE (ID))", ", ".join(f'"{c}"' for c in raw_cols)))
    status_cols = ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]  # September back to April; the source has no PAY_1
    con.execute(SQL_MONTHLY.format(unions=" UNION ALL ".join(
        f"SELECT id, {6 - i} AS month, {s} AS status, BILL_AMT{i + 1}::DOUBLE AS bill, PAY_AMT{i + 1}::DOUBLE AS paid, "
        "credit_limit FROM accounts" for i, s in enumerate(status_cols))))
    con.execute(SQL_FEATURES)
    return con


def quality(con) -> dict:
    q = lambda s: con.execute(s).fetchone()[0]  # noqa: E731
    return {
        "raw_rows": q("SELECT count(*) FROM raw"),
        "rows": q("SELECT count(*) FROM accounts"),
        "missing": sum(q(f'SELECT count(*) FROM raw WHERE "{c[0]}" IS NULL') for c in con.execute("DESCRIBE raw").fetchall()),
        "duplicate_ids": q("SELECT count(*) - count(DISTINCT ID) FROM raw"),
        "negative_bill_accounts": q("SELECT count(DISTINCT id) FROM monthly WHERE bill < 0"),
        "over_limit_now": q("SELECT count(*) FROM features WHERE balance_now > credit_limit"),
        "zero_bill_all_months": q("SELECT count(*) FROM (SELECT id FROM monthly GROUP BY id HAVING max(abs(bill)) = 0)"),
        "undocumented_status_months": q("SELECT count(*) FROM monthly WHERE status IN (0, -2)"),
        "status_months": q("SELECT count(*) FROM monthly"),
        "undocumented_edu_marriage": q("SELECT count(*) FROM accounts WHERE education IN (0, 5, 6) OR marriage = 0"),
        "status_1_by_month": dict(con.execute("SELECT month, count(*) FILTER (status = 1) FROM monthly GROUP BY 1 ORDER BY 1").fetchall()),
    }


# ---------------------------------------------------------------- features
TAB = ["status_now", "util_now", "util_avg", "util_trend", "worst_delay", "months_late", "late_last_3", "share_paid_avg",
       "share_paid_now", "missed_payments", "log_paid_total", "log_limit", "log_balance"]
SEQ = ["months_behind", "paid_in_full", "revolving", "no_use", "utilization", "log_bill", "log_paid", "share_paid"]


def slog(x):
    return np.sign(x) * np.log1p(np.abs(x))


def make_inputs(con):
    """Tabular features for the simple models, a 6-month sequence for the network. No sex, age, education or marital status."""
    f = con.execute("SELECT * FROM features ORDER BY id").df()
    f["log_paid_total"], f["log_limit"], f["log_balance"] = np.log1p(f.paid_total), np.log(f.credit_limit), slog(f.balance_now)
    m = con.execute("SELECT * FROM monthly ORDER BY id, month").df()
    tab = f[TAB].astype(float).copy()
    wide = m.pivot(index="id", columns="month", values=["status", "utilization", "share_paid", "paid"])
    for mo in range(1, 7):
        tab[f"status_m{mo}"] = wide["status"][mo].values.astype(float)
        tab[f"util_m{mo}"] = wide["utilization"][mo].values
        tab[f"log_paid_m{mo}"] = np.log1p(wide["paid"][mo].values)
    for s in (-2, -1, 0, 1, 2):  # let the linear model treat each current status as its own level
        tab[f"now_{s}"] = (f.status_now == s).astype(float) if s < 2 else (f.status_now >= 2).astype(float)
    seq = np.stack([m.status.clip(0), m.status.eq(-1), m.status.eq(0), m.status.eq(-2), m.utilization.clip(-1, 2),
                    slog(m.bill) / 10, np.log1p(m.paid) / 10, m.share_paid.fillna(1)], axis=1).astype("float32").reshape(len(f), 6, len(SEQ))
    return f, tab, seq


# ---------------------------------------------------------------- neural network
def make_net(kind: str, hidden: int, drop: float):
    import torch
    from torch import nn

    class Net(nn.Module):
        """Reads the six months in order (GRU), adds the credit limit, returns one score per account."""

        def __init__(self):
            super().__init__()
            self.kind = kind
            self.rnn = nn.GRU(len(SEQ), hidden, batch_first=True) if kind == "gru" else None
            width = hidden if kind == "gru" else 6 * len(SEQ)
            self.head = nn.Sequential(nn.Dropout(drop), nn.Linear(width + 1, 2 * hidden), nn.ReLU(), nn.Dropout(drop), nn.Linear(2 * hidden, 1))

        def forward(self, seq, limit):
            h = self.rnn(seq)[0][:, -1] if self.kind == "gru" else seq.flatten(1)
            return self.head(torch.cat([h, limit], 1)).squeeze(1)

    return Net()


def train_net(seq, limit, y, tr, va, kind="gru", hidden=32, drop=0.2, seed=SEED, epochs=60, patience=8, lr=2e-3):
    import torch
    from sklearn.metrics import roc_auc_score

    torch.manual_seed(seed)
    torch.set_num_threads(4)
    S, L, Y = torch.tensor(seq), torch.tensor(limit), torch.tensor(y.astype("float32"))
    net = make_net(kind, hidden, drop)
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=1e-3)
    loss_fn = torch.nn.BCEWithLogitsLoss()
    best, state, wait, hist = 9, None, 0, []
    tr_t, va_t = torch.tensor(tr), torch.tensor(va)
    for ep in range(1, epochs + 1):
        net.train()
        for b in tr_t[torch.randperm(len(tr_t))].split(256):
            opt.zero_grad()
            loss_fn(net(S[b], L[b]), Y[b]).backward()
            opt.step()
        net.eval()
        with torch.no_grad():
            tl, vz = loss_fn(net(S[tr_t], L[tr_t]), Y[tr_t]).item(), net(S[va_t], L[va_t])
            vl = loss_fn(vz, Y[va_t]).item()
        hist.append({"epoch": ep, "train_loss": tl, "val_loss": vl, "val_auc": float(roc_auc_score(y[va], vz.numpy()))})
        if vl < best - 1e-5:
            best, wait, state = vl, 0, {k: v.clone() for k, v in net.state_dict().items()}
        else:
            wait += 1
            if wait >= patience:
                break
    net.load_state_dict(state)
    net.eval()
    return net, hist, best


def net_proba(net, seq, limit):
    import torch

    with torch.no_grad():
        return torch.sigmoid(net(torch.tensor(seq), torch.tensor(limit))).numpy().astype(float)


# ---------------------------------------------------------------- metrics
def metric_fns():
    from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score

    return {"ROC AUC": roc_auc_score, "PR AUC": average_precision_score, "Log loss": log_loss, "Brier score": brier_score_loss}


def main():
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import log_loss, roc_auc_score
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        csv = Path(tmp) / "cards.csv"
        urllib.request.urlretrieve(URL, csv)
        con = build_tables(csv)
    dq = quality(con)
    f, tab, seq = make_inputs(con)
    y = f.defaulted.values.astype(int)
    limit = ((f[["log_limit"]] - f.log_limit.mean()) / f.log_limit.std()).values.astype("float32")

    # 60 / 20 / 20, same default rate in each part. The file is one snapshot, so a split by date isn't possible.
    idx = np.arange(len(y))
    dev, te = train_test_split(idx, test_size=0.2, stratify=y, random_state=SEED)
    tr, va = train_test_split(dev, test_size=0.25, stratify=y[dev], random_state=SEED)
    P, choice = {}, {}

    # 0. what a team can do without a model: the past default rate for each current repayment status
    rate = pd.Series(y[tr]).groupby(np.clip(f.status_now.values[tr], -2, 3)).mean()
    P["rule"] = pd.Series(np.clip(f.status_now.values, -2, 3)).map(rate).values
    # 1. logistic regression
    X = tab.values
    fits = {C: make_pipeline(StandardScaler(), LogisticRegression(C=C, max_iter=3000)).fit(X[tr], y[tr]) for C in (0.003, 0.01, 0.1, 1)}
    choice["lr"] = {str(C): log_loss(y[va], m.predict_proba(X[va])[:, 1]) for C, m in fits.items()}
    lr = fits[min(fits, key=lambda C: choice["lr"][str(C)])]
    P["lr"] = lr.predict_proba(X)[:, 1]
    # 2. gradient boosting
    fits = {}
    for leaves in (6, 12, 24):
        for rate_ in (0.03, 0.08):
            b = HistGradientBoostingClassifier(max_leaf_nodes=leaves, learning_rate=rate_, max_iter=600, min_samples_leaf=40, l2_regularization=2,
                                               early_stopping=True, validation_fraction=0.15, n_iter_no_change=25, random_state=SEED)
            fits[f"{leaves} leaves, rate {rate_}"] = b.fit(X[tr], y[tr])
    choice["gb"] = {k: log_loss(y[va], m.predict_proba(X[va])[:, 1]) for k, m in fits.items()}
    P["gb"] = fits[min(fits, key=choice["gb"].get)].predict_proba(X)[:, 1]
    # 3. neural networks: architecture picked on validation loss only
    fits = {}
    for kind in ("gru", "mlp"):
        for hidden, drop in ((16, 0.1), (32, 0.2), (64, 0.3)):
            fits[f"{kind}, {hidden} units, dropout {drop}"] = (kind, hidden, drop, *train_net(seq, limit, y, tr, va, kind, hidden, drop))
    choice["nn"] = {k: v[5] for k, v in fits.items()}
    key = min(fits, key=lambda k: fits[k][5])
    kind, hidden, drop, net, hist, _ = fits[key]
    P["nn"] = net_proba(net, seq, limit)
    seeds = []
    for s in range(1, 6):
        n2 = train_net(seq, limit, y, tr, va, kind, hidden, drop, seed=s)[0]
        seeds.append(float(roc_auc_score(y[te], net_proba(n2, seq[te], limit[te]))))
    for k, v in choice.items():
        print(k, {a: round(b, 5) for a, b in v.items()})

    # what would the four personal attributes add? (measured, not used)
    Xp = np.column_stack([X, f.sex, f.age, f.education, f.marriage])
    gb_best = min(choice["gb"], key=choice["gb"].get)
    b = HistGradientBoostingClassifier(max_leaf_nodes=int(gb_best.split()[0]), learning_rate=float(gb_best.split()[-1]), max_iter=600, min_samples_leaf=40,
                                       l2_regularization=2, early_stopping=True, validation_fraction=0.15, n_iter_no_change=25, random_state=SEED)
    personal_auc = float(roc_auc_score(y[te], b.fit(Xp[tr], y[tr]).predict_proba(Xp[te])[:, 1]))

    # ---- test metrics with bootstrap intervals (same resamples for every model, so differences are paired)
    fns, rng = metric_fns(), np.random.default_rng(SEED)
    yt = y[te]
    boot = {(m, k): [] for m in P for k in fns}
    for _ in range(1000):
        i = rng.integers(0, len(te), len(te))
        for m in P:
            pt = P[m][te][i]
            for k, fn in fns.items():
                boot[m, k].append(fn(yt[i], pt))
    rows = [{"model": m, "metric": k, "value": fn(yt, P[m][te]), "lo": np.quantile(boot[m, k], .025), "hi": np.quantile(boot[m, k], .975)}
            for m in P for k, fn in fns.items()]
    base = np.full(len(te), y[tr].mean())
    pd.DataFrame(rows).round(5).to_csv(HERE / "metrics.csv", index=False)
    diffs = {}
    for a, b_ in (("nn", "rule"), ("nn", "lr"), ("nn", "gb"), ("gb", "lr")):
        for k in ("ROC AUC", "PR AUC", "Log loss"):
            d = np.array(boot[a, k]) - np.array(boot[b_, k])
            diffs[f"{a}-{b_} {k}"] = [round(float(v), 4) for v in (fns[k](yt, P[a][te]) - fns[k](yt, P[b_][te]), np.quantile(d, .025), np.quantile(d, .975))]

    # ---- permutation importance for the network: shuffle one kind of information across accounts
    groups = {"Repayment status": [0, 1, 2, 3], "Balance owed": [5], "Credit used (% of limit)": [4], "Amount paid": [6], "Share of last bill paid": [7]}
    imp = []
    auc0 = roc_auc_score(yt, P["nn"][te])
    for g, cols in {**groups, "Credit limit": None}.items():
        drops = []
        for _ in range(20):
            s2, l2, j = seq[te].copy(), limit[te].copy(), rng.permutation(len(te))
            if cols is None:
                l2 = l2[j]
            else:
                s2[:, :, cols] = s2[j][:, :, cols]
            drops.append(auc0 - roc_auc_score(yt, net_proba(net, s2, l2)))
        imp.append({"group": g, "auc_drop": np.mean(drops), "sd": np.std(drops)})
    pd.DataFrame(imp).sort_values("auc_drop", ascending=False).round(5).to_csv(HERE / "importance.csv", index=False)

    # ---- files for the dashboard
    def save(ix, name):
        out = f.loc[ix, ["id", "credit_limit", "balance_now", "status_now", "months_late", "sex", "age", "defaulted"]].copy()
        for m in P:
            out[m] = P[m][ix].round(5)
        out["balance_now"] = out.balance_now.astype(int)
        out.sort_values("id").to_csv(HERE / name, index=False)

    save(te, "test_scores.csv")
    save(va, "validation_scores.csv")
    pd.DataFrame(hist).round(5).to_csv(HERE / "training_history.csv", index=False)
    info = {"quality": dq, "n": {"train": len(tr), "validation": len(va), "test": len(te)}, "default_rate": {"all": y.mean(), "train": y[tr].mean(), "test": yt.mean()},
            "network": key, "epochs_kept": int(np.argmin([h["val_loss"] for h in hist]) + 1), "parameters": sum(p.numel() for p in net.parameters()),
            "seed_test_auc": seeds, "validation_log_loss": choice, "diffs": diffs, "personal_attributes_gb_auc": personal_auc,
            "no_skill_log_loss": log_loss(yt, base)}
    (HERE / "model_info.json").write_text(json.dumps(info, indent=2, default=float) + "\n")
    return info


if __name__ == "__main__":
    print(json.dumps(main(), indent=1, default=float))
    print(pd.read_csv(HERE / "metrics.csv").pivot(index="model", columns="metric", values="value"))
    print(pd.read_csv(HERE / "importance.csv"))
