"""Day 016 — Can a neural network predict Premier League results?

Machine-learning day (PyTorch + D3 + Observable Plot). This script downloads every
Premier League result since 1992–93 (footballcsv/england to 2009–10, openfootball/
football.json from 2010–11), builds pre-match features for each game (Elo ratings
and recent form, using only matches played *before* kick-off), trains a small
PyTorch neural network to predict home win / draw / away win, compares it with
simple baselines, and saves the weights after every training epoch so the page
can replay training as an animation. It then writes data.json, injects it into
chart.template.html → chart.html, screenshots chart.png, writes meta.json and
rebuilds the project index.
"""
import json
import re
import sys
import urllib.request
from collections import defaultdict, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, log_loss

from publish import rebuild_index

HERE = Path(__file__).resolve().parent
CACHE = Path("/tmp/arsenal-h2h")
FC = "https://raw.githubusercontent.com/footballcsv/england/master/{dec}/{s}/eng.1.csv"
OF = "https://raw.githubusercontent.com/openfootball/football.json/master/{s}/en.1.json"
FIRST, LAST_FC, LAST = 1992, 2009, 2026
TRAIN_END, VAL_END, TEST_END = 2018, 2021, 2025   # train ≤2018–19, validate 2019–22, test 2022–23 to 2025–26
SEED = 7
CLASSES = ["H", "D", "A"]


def season_name(y: int) -> str:
    return f"{y}-{(y + 1) % 100:02d}"


def fetch(url: str, name: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    local = CACHE / name
    if not local.exists():
        urllib.request.urlretrieve(url, local)
    return local


def clean(team: str) -> str:
    t = re.sub(r"\s+A?FC$", "", team.strip())
    return re.sub(r"^AFC\s+", "", t)


def load() -> pd.DataFrame:
    rows = []
    for y in range(FIRST, LAST + 1):
        s = season_name(y)
        if y <= LAST_FC:
            d = pd.read_csv(fetch(FC.format(dec=f"{y // 10 * 10}s", s=s), f"fc_{s}.csv"))
            for r in d.itertuples(index=False):
                if isinstance(r.FT, str) and "-" in r.FT:
                    g1, g2 = map(int, r.FT.split("-"))
                    rows.append((y, pd.to_datetime(r.Date, format="%a %b %d %Y"), clean(r[2]), clean(r[4]), g1, g2))
        else:
            for m in json.loads(fetch(OF.format(s=s), f"of_{s}.json").read_text())["matches"]:
                sc = m.get("score")
                ft = sc if isinstance(sc, list) else (sc or {}).get("ft")
                if ft:
                    rows.append((y, pd.to_datetime(m["date"]), clean(m["team1"]), clean(m["team2"]), ft[0], ft[1]))
    G = pd.DataFrame(rows, columns=["season", "date", "home", "away", "hg", "ag"])
    G["res"] = np.select([G.hg > G.ag, G.hg == G.ag], ["H", "D"], "A")
    return G.sort_values("date", kind="stable").reset_index(drop=True)


FEATURES = [
    ("elo_diff", "Elo gap (home − away)"),
    ("home_elo", "Home team Elo"),
    ("away_elo", "Away team Elo"),
    ("home_ppg5", "Home form: pts/game, last 5"),
    ("away_ppg5", "Away form: pts/game, last 5"),
    ("home_gd5", "Home form: goal diff/game, last 5"),
    ("away_gd5", "Away form: goal diff/game, last 5"),
    ("home_hppg", "Home team's home pts/game, last 10 at home"),
    ("away_appg", "Away team's away pts/game, last 10 away"),
    ("home_new", "Home team newly promoted"),
    ("away_new", "Away team newly promoted"),
]


def features(G: pd.DataFrame) -> pd.DataFrame:
    """Pre-match features: every value uses only games played before this one."""
    K, HFA, NEW_ELO = 20.0, 60.0, 1420.0
    elo = {}
    last5 = defaultdict(lambda: deque(maxlen=5))      # (pts, gd)
    home10 = defaultdict(lambda: deque(maxlen=10))
    away10 = defaultdict(lambda: deque(maxlen=10))
    prev_teams, cur_season, cur_teams = set(), None, set()
    out = []
    for r in G.itertuples():
        if r.season != cur_season:
            if cur_season is not None:
                prev_teams = cur_teams
                for t in elo:                       # regress a third of the way to the mean between seasons
                    elo[t] = 1500 + (elo[t] - 1500) * 2 / 3
            cur_season, cur_teams = r.season, set(G.loc[G.season == r.season, "home"])
        h, a = r.home, r.away
        eh, ea = elo.setdefault(h, NEW_ELO), elo.setdefault(a, NEW_ELO)
        f = lambda q, i: np.mean([x[i] for x in q]) if q else np.nan
        out.append({
            "elo_diff": eh - ea, "home_elo": eh, "away_elo": ea,
            "home_ppg5": f(last5[h], 0), "away_ppg5": f(last5[a], 0),
            "home_gd5": f(last5[h], 1), "away_gd5": f(last5[a], 1),
            "home_hppg": f(home10[h], 0), "away_appg": f(away10[a], 0),
            "home_new": float(cur_season > FIRST and h not in prev_teams),
            "away_new": float(cur_season > FIRST and a not in prev_teams),
        })
        # update after the match
        exp_h = 1 / (1 + 10 ** ((ea - eh - HFA) / 400))
        s_h = 1.0 if r.res == "H" else 0.5 if r.res == "D" else 0.0
        mult = np.log(abs(r.hg - r.ag) + 1) + 1 if r.hg != r.ag else 1.0
        elo[h] = eh + K * mult * (s_h - exp_h)
        elo[a] = ea - K * mult * (s_h - exp_h)
        ph, pa = {"H": (3, 0), "D": (1, 1), "A": (0, 3)}[r.res]
        last5[h].append((ph, r.hg - r.ag)); last5[a].append((pa, r.ag - r.hg))
        home10[h].append((ph,)); away10[a].append((pa,))
    F = pd.concat([G, pd.DataFrame(out)], axis=1)
    return F


class Net(torch.nn.Module):
    def __init__(self, n_in: int, h1: int = 12, h2: int = 6):
        super().__init__()
        self.l1, self.l2, self.l3 = torch.nn.Linear(n_in, h1), torch.nn.Linear(h1, h2), torch.nn.Linear(h2, 3)

    def forward(self, x):
        return self.l3(torch.tanh(self.l2(torch.tanh(self.l1(x)))))


def snapshot(net: Net) -> list:
    return [[np.round(l.weight.detach().numpy(), 3).tolist(), np.round(l.bias.detach().numpy(), 3).tolist()]
            for l in (net.l1, net.l2, net.l3)]


def train(F: pd.DataFrame):
    cols = [c for c, _ in FEATURES]
    D = F[F.season > FIRST].dropna(subset=cols).copy()     # skip 1992–93: no history to build features from
    y = D.res.map({c: i for i, c in enumerate(CLASSES)}).values
    tr, va = (D.season <= TRAIN_END).values, ((D.season > TRAIN_END) & (D.season <= VAL_END)).values
    te = ((D.season > VAL_END) & (D.season <= TEST_END)).values
    mu, sd = D.loc[tr, cols].mean(), D.loc[tr, cols].std()
    X = ((D[cols] - mu) / sd).values.astype("float32")
    torch.manual_seed(SEED); np.random.seed(SEED)
    net = Net(len(cols))
    opt = torch.optim.Adam(net.parameters(), lr=0.01, weight_decay=1e-3)
    lossf = torch.nn.CrossEntropyLoss()
    Xt, yt = torch.tensor(X[tr]), torch.tensor(y[tr])
    Xv, yv = torch.tensor(X[va]), torch.tensor(y[va])
    hist, snaps, best = [], [snapshot(net)], (1e9, 0, None)
    g = torch.Generator().manual_seed(SEED)
    for ep in range(1, 61):
        net.train()
        for idx in torch.randperm(len(Xt), generator=g).split(256):
            opt.zero_grad(); l = lossf(net(Xt[idx]), yt[idx]); l.backward(); opt.step()
        net.eval()
        with torch.no_grad():
            pt, pv = net(Xt), net(Xv)
            row = {"epoch": ep, "train": float(lossf(pt, yt)), "val": float(lossf(pv, yv)),
                   "trainAcc": float((pt.argmax(1) == yt).float().mean()), "valAcc": float((pv.argmax(1) == yv).float().mean())}
        hist.append({k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()})
        snaps.append(snapshot(net))
        if row["val"] < best[0]:
            best = (row["val"], ep, {k: v.clone() for k, v in net.state_dict().items()})
    net.load_state_dict(best[2]); net.eval()
    with torch.no_grad():
        P = torch.softmax(net(torch.tensor(X)), 1).numpy()
    # baselines
    lr = LogisticRegression(max_iter=1000).fit(X[tr][:, [0]], y[tr])          # Elo gap only
    lr_all = LogisticRegression(max_iter=1000).fit(X[tr], y[tr])              # all features, linear
    freq = np.bincount(y[tr], minlength=3) / tr.sum()
    res = {}
    for name, p in [("nn", P[te]), ("logit_elo", lr.predict_proba(X[te][:, [0]])), ("logit_all", lr_all.predict_proba(X[te])),
                    ("base_rates", np.tile(freq, (te.sum(), 1)))]:
        res[name] = {"acc": round(accuracy_score(y[te], p.argmax(1)), 4), "logloss": round(log_loss(y[te], p, labels=[0, 1, 2]), 4),
                     "brier": round(float(np.mean(np.sum((p - np.eye(3)[y[te]]) ** 2, axis=1))), 4),
                     "pred_draws": int((p.argmax(1) == 1).sum())}
    res["home_always"] = {"acc": round(float((y[te] == 0).mean()), 4)}
    D[["pH", "pD", "pA"]] = P
    D["pred"] = [CLASSES[i] for i in P.argmax(1)]
    return D, X, cols, mu, sd, hist, snaps, best[1], res, te, tr, va, freq


def permutation_importance(D, X, te, cols, snaps_best_net):
    """Increase in test log loss when one input column is shuffled (averaged over 5 shuffles)."""
    net = snaps_best_net
    y = D.res.map({c: i for i, c in enumerate(CLASSES)}).values[te]
    Xte = X[te].copy()
    with torch.no_grad():
        base = log_loss(y, torch.softmax(net(torch.tensor(Xte)), 1).numpy(), labels=[0, 1, 2])
    rng = np.random.default_rng(SEED)
    out = []
    for j, c in enumerate(cols):
        incs = []
        for _ in range(5):
            Xp = Xte.copy(); Xp[:, j] = rng.permutation(Xp[:, j])
            with torch.no_grad():
                incs.append(log_loss(y, torch.softmax(net(torch.tensor(Xp)), 1).numpy(), labels=[0, 1, 2]) - base)
        out.append({"feature": c, "inc": round(float(np.mean(incs)), 4)})
    return out


def net_from(snap) -> Net:
    net = Net(len(snap[0][0][0]), len(snap[0][0]), len(snap[1][0]))
    with torch.no_grad():
        for layer, (w, b) in zip((net.l1, net.l2, net.l3), snap):
            layer.weight.copy_(torch.tensor(w)); layer.bias.copy_(torch.tensor(b))
    net.eval()
    return net


def calibration(D, te, P_by_model):
    y = D.res.values[te]
    rows = []
    for model, P in P_by_model.items():
        for k, c in enumerate(CLASSES):
            p = P[:, k]
            bins = np.clip((p * 10).astype(int), 0, 9)
            for b_ in np.unique(bins):
                m = bins == b_
                if m.sum() >= 15:
                    rows.append({"model": model, "outcome": c, "pred": round(float(p[m].mean()), 4),
                                 "obs": round(float((y[m] == c).mean()), 4), "n": int(m.sum())})
    return rows


def main():
    G = load()
    F = features(G)
    D, X, cols, mu, sd, hist, snaps, best_ep, res, te, tr, va, freq = train(F)
    best = net_from(snaps[best_ep])
    imp = permutation_importance(D, X, te, cols, best)
    lr_elo = LogisticRegression(max_iter=1000).fit(X[tr][:, [0]], D.res.map({c: i for i, c in enumerate(CLASSES)}).values[tr])
    cal = calibration(D, te, {"Neural network": D.loc[te, ["pH", "pD", "pA"]].values,
                              "Logistic (Elo gap only)": lr_elo.predict_proba(X[te][:, [0]])})
    show = D[D.season > VAL_END].copy()
    teams = sorted(set(show.home) | set(show.away))
    tid = {t: i for i, t in enumerate(teams)}
    matches = [[int(r.season), r.date.strftime("%Y-%m-%d"), tid[r.home], tid[r.away], int(r.hg), int(r.ag),
                [round(float(v), 3) for v in X[i]], [round(float(r.pH), 3), round(float(r.pD), 3), round(float(r.pA), 3)]]
               for i, r in zip(np.where((D.season > VAL_END).values)[0], show.itertuples())]
    data = {
        "features": [{"id": c, "label": lab, "mean": round(float(mu[c]), 3), "sd": round(float(sd[c]), 3)} for c, lab in FEATURES],
        "teams": teams, "matches": matches, "snaps": snaps, "hist": hist, "best": best_ep,
        "results": res, "importance": imp, "calibration": cal,
        "split": {"train": [FIRST + 1, TRAIN_END], "val": [TRAIN_END + 1, VAL_END], "test": [VAL_END + 1, TEST_END],
                  "nTrain": int(tr.sum()), "nVal": int(va.sum()), "nTest": int(te.sum())},
        "latestDate": G.date.max().strftime("%Y-%m-%d"), "nGames": len(G),
    }
    st = stats(D, te, res, imp, hist, best_ep)
    if "--stats" in sys.argv:
        for k, v in st.items():
            print(f"{k}:", v)
        return
    r = res
    META["summary"] = (
        f"A small PyTorch neural network trained on {tr.sum():,} Premier League games picked the right result in "
        f"{r['nn']['acc']*100:.1f}% of the {te.sum():,} games from 2022–23 to 2025–26, well above always picking the home team "
        f"({r['home_always']['acc']*100:.1f}%) but no better than a one-input logistic regression on the Elo gap ({r['logit_elo']['acc']*100:.1f}%). "
        f"It never once predicted a draw."
    )
    html = (HERE / "chart.template.html").read_text()
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    (HERE / "chart.html").write_text(html.replace("/*__DATA__*/", blob))
    (HERE / "data.json").write_text(blob)
    if "--no-shot" not in sys.argv:
        screenshot()
    (HERE / "meta.json").write_text(json.dumps(META, indent=2, ensure_ascii=False) + "\n")
    rebuild_index()
    for k, v in st.items():
        print(f"{k}:", v)
    print("summary:", META["summary"])
    print("data.json KB:", round((HERE / "data.json").stat().st_size / 1024))


def stats(D, te, res, imp, hist, best_ep):
    T = D[te]
    out = {"results": res, "best_epoch": best_ep, "best_hist": hist[best_ep - 1], "last_hist": hist[-1],
           "test_outcomes": T.res.value_counts(normalize=True).round(4).to_dict(),
           "max_pD": round(float(T.pD.max()), 3), "mean_pD": round(float(T.pD.mean()), 3),
           "importance": sorted(imp, key=lambda d: -d["inc"])}
    conf = T[T[["pH", "pA"]].max(axis=1) >= 0.7]
    out["confident"] = {"n": len(conf), "acc": round(float((conf.pred == conf.res).mean()), 4)}
    T = T.assign(pres=[row[f"p{r}"] for row, r in zip(T.to_dict("records"), T.res)])
    up = T.sort_values("pres").head(3)
    out["upsets"] = up[["date", "home", "away", "hg", "ag", "pH", "pD", "pA"]].astype(str).values.tolist()
    A = T[(T.home == "Arsenal") | (T.away == "Arsenal")]
    out["arsenal_test_acc"] = {"n": len(A), "acc": round(float((A.pred == A.res).mean()), 4)}
    return out


def screenshot() -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1100, "height": 900}, device_scale_factor=2)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errors.append(m.text))
        page.goto((HERE / "chart.html").as_uri())
        page.wait_for_function("window.__ready === true")
        page.evaluate("window.__finalFrame()")
        page.wait_for_timeout(1500)
        page.locator("#wrap").screenshot(path=str(HERE / "chart.png"))
        browser.close()
        if errors:
            raise RuntimeError(f"console errors: {errors}")


META = {
    "day": 16,
    "date": "2026-12-17",
    "title": "Can a Neural Network Predict Premier League Results?",
    "summary": "",
    "dataset": "Every Premier League result, 1992–93 to September 2026: footballcsv/england (1992–93 to 2009–10) and openfootball/football.json (2010–11 on)",
    "chart_type": "Animated neural-network training replay + linked loss curves, match predictions and calibration (PyTorch + D3 + Plot)",
    "tracks": ["ml", "stats", "js", "sports"],
    "skills": ["JavaScript", "D3", "Observable Plot", "PyTorch", "neural network (MLP)", "feature engineering",
               "Elo ratings", "time-based train/validation/test split", "early stopping", "logistic regression baseline",
               "log loss + Brier score", "calibration plot", "permutation importance", "forward pass in JavaScript",
               "play/scrub controls", "linked views"],
}


if __name__ == "__main__":
    main()
