"""Day 017 — Can a model tell what a UN resolution is about from its text?

Every recorded roll-call vote in the UN General Assembly, 1946–2019, comes with
a short title and a one-line description. Erik Voeten's dataset tags each vote
with up to six issues (Palestinian conflict, nuclear weapons, arms control,
human rights, colonialism, economic development). This day trains a TF-IDF +
logistic-regression classifier on the older votes and tests it on 2012–2019,
against two baselines: "no issue" for every vote, and hand-written keyword rules.
"""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import altair as alt
import numpy as np
import pandas as pd
import requests
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, precision_score, recall_score

import theme  # noqa: F401  (enables the shared dark theme)
from publish import save_day

HERE = Path(__file__).resolve().parent
BASE = "https://raw.githubusercontent.com/rfordatascience/tidytuesday/main/data/2021/2021-03-23"

CODES = ["me", "nu", "di", "hr", "co", "ec"]
NAMES = {
    "me": "Palestinian conflict",
    "nu": "Nuclear weapons",
    "di": "Arms control & disarmament",
    "hr": "Human rights",
    "co": "Colonialism",
    "ec": "Economic development",
}
# Hand-written keyword rules: the "what would a person do in five minutes" baseline.
KEYWORDS = {
    "me": r"palestin|israel|occupied|middle east|gaza|jerusalem|arab",
    "nu": r"nuclear",
    "di": r"disarm|arms|weapon",
    "hr": r"human rights",
    "co": r"colonial|self-determination|non-self-governing|territor",
    "ec": r"economic|development",
}
C_GRID = [0.3, 1, 3, 10, 30, 100, 300, 1000]
TRAIN_END, VAL_END = 2004, 2011   # train 1946–2004, validate 2005–2011, test 2012–2019

OUTCOME_ORDER = ["Correct: about this issue", "Missed (false negative)",
                 "False alarm (false positive)", "Correct: not about it"]
OUTCOME_COLORS = ["#34d399", "#fbbf24", "#fb7185", "#334155"]
MODEL_ORDER = ["Majority (always 'no')", "Keyword rules", "TF-IDF + logistic regression"]
MODEL_COLORS = ["#94a3b8", "#22d3ee", "#8b7cff"]


def load() -> pd.DataFrame:
    rolls = pd.read_csv(io.StringIO(requests.get(f"{BASE}/roll_calls.csv", timeout=60).text))
    issues = pd.read_csv(io.StringIO(requests.get(f"{BASE}/issues.csv", timeout=60).text))
    rolls["year"] = rolls["date"].str[:4].astype(int)
    for col in ["short", "descr"]:
        rolls[col] = rolls[col].str.replace(r"[\x00-\x1f\x7f]", " ", regex=True).str.replace(r"\s+", " ", regex=True)
    rolls["text"] = (rolls["short"].fillna("") + ". " + rolls["descr"].fillna("")).str.strip(" .")
    labels = pd.crosstab(issues["rcid"], issues["short_name"]).reindex(columns=CODES).clip(upper=1)
    rolls = rolls.join(labels, on="rcid")
    rolls[CODES] = rolls[CODES].fillna(0).astype(int)
    return rolls


def fit(train: pd.DataFrame, C: float):
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True, stop_words="english")
    X = vec.fit_transform(train["text"])
    models = {c: LogisticRegression(C=C, max_iter=3000, class_weight="balanced").fit(X, train[c]) for c in CODES}
    return vec, models


df = load()
train = df[df.year <= TRAIN_END]
val = df[(df.year > TRAIN_END) & (df.year <= VAL_END)]
test = df[df.year > VAL_END].copy()

# 1. Pick the regularization strength C on the validation years.
val_scores = {}
for C in C_GRID:
    vec, models = fit(train, C)
    Xv = vec.transform(val["text"])
    val_scores[C] = np.mean([f1_score(val[c], models[c].predict(Xv)) for c in CODES])
best_C = max(val_scores, key=val_scores.get)

# 2. Refit on train + validation with that C, then score the untouched test years once.
vec, models = fit(pd.concat([train, val]), best_C)
Xt = vec.transform(test["text"])
lower = test["text"].str.lower()
for c in CODES:
    test[f"p_{c}"] = models[c].predict_proba(Xt)[:, 1]
    test[f"m_{c}"] = (test[f"p_{c}"] >= 0.5).astype(int)
    test[f"k_{c}"] = lower.str.contains(KEYWORDS[c]).astype(int)

# 3. Metrics, per issue and overall.
rows = []
for c in CODES:
    for name, pred in [(MODEL_ORDER[0], np.zeros(len(test), int)), (MODEL_ORDER[1], test[f"k_{c}"]),
                       (MODEL_ORDER[2], test[f"m_{c}"])]:
        rows.append({"code": c, "issue": NAMES[c], "model": name,
                     "f1": f1_score(test[c], pred, zero_division=0),
                     "precision": precision_score(test[c], pred, zero_division=0),
                     "recall": recall_score(test[c], pred, zero_division=0),
                     "errors": int((test[c] != pred).sum()),
                     "positives": int(test[c].sum())})
metrics = pd.DataFrame(rows)

Ytrue = test[CODES].to_numpy()
preds = {MODEL_ORDER[0]: np.zeros_like(Ytrue),
         MODEL_ORDER[1]: test[[f"k_{c}" for c in CODES]].to_numpy(),
         MODEL_ORDER[2]: test[[f"m_{c}" for c in CODES]].to_numpy()}
# The 2018–2019 issue codes look shifted in the source (e.g. 2019 nuclear votes coded "colonialism"),
# so overall scores are also reported for 2012–2017 alone.
early = (test["year"] <= 2017).to_numpy()
overall = pd.DataFrame([{
    "period": period, "model": k,
    "micro_f1": f1_score(Ytrue[m], v[m], average="micro", zero_division=0),
    "macro_f1": f1_score(Ytrue[m], v[m], average="macro", zero_division=0),
    "exact_match": float((v[m] == Ytrue[m]).all(axis=1).mean()),
    "votes": int(m.sum()),
} for period, m in [("2012–2019", np.ones(len(test), bool)), ("2012–2017", early)] for k, v in preds.items()])

# 4. The words that push hardest toward each issue.
vocab = np.array(vec.get_feature_names_out())
terms = []
for c in CODES:
    coef = models[c].coef_[0]
    for rank, j in enumerate(np.argsort(coef)[::-1][:12], start=1):
        terms.append({"code": c, "issue": NAMES[c], "term": vocab[j], "weight": float(coef[j]), "rank": rank})
terms = pd.DataFrame(terms)

# 5. Long table of test-set predictions: one row per vote × issue.
def outcome(t, p):
    return OUTCOME_ORDER[0] if t and p else OUTCOME_ORDER[1] if t else OUTCOME_ORDER[2] if p else OUTCOME_ORDER[3]

texts = pd.DataFrame({
    "rcid": test["rcid"].astype(int), "date": test["date"], "resolution": test["unres"],
    "title": test["short"].fillna("(no title)").str.title(),
    "descr": test["descr"].fillna("").map(lambda t: t[:200] + ("…" if len(t) > 200 else "")),
})
long = []
for _, r in test.iterrows():
    for c in CODES:
        long.append({"code": c, "rcid": int(r["rcid"]), "date": r["date"], "prob": round(float(r[f"p_{c}"]), 3),
                     "truth": int(r[c]), "keyword": int(r[f"k_{c}"]), "outcome": outcome(r[c], r[f"m_{c}"])})
long = pd.DataFrame(long)

long.to_csv(HERE / "data.csv", index=False)
texts.to_csv(HERE / "texts.csv", index=False)
metrics.round(4).to_csv(HERE / "metrics.csv", index=False)
overall.round(4).to_csv(HERE / "overall.csv", index=False)
terms.round(4).to_csv(HERE / "terms.csv", index=False)

# ---------------------------------------------------------------- the chart
issue_pick = alt.selection_point(
    fields=["code"], value=[{"code": "co"}], name="issue",
    bind=alt.binding_select(options=CODES, labels=[NAMES[c] for c in CODES], name="Issue: "),
)
outcome_pick = alt.selection_point(fields=["outcome"], bind="legend")

issue_axis = alt.Y("issue:N", title=None, sort=[NAMES[c] for c in CODES])
model_color = alt.Color("model:N", title="Model", scale=alt.Scale(domain=MODEL_ORDER, range=MODEL_COLORS),
                        legend=alt.Legend(orient="top", direction="horizontal", titleOrient="left"))

base_m = alt.Chart(metrics)
rule = base_m.transform_filter(alt.datum.model != MODEL_ORDER[0]).mark_rule(color="#334155", strokeWidth=2).encode(
    x=alt.X("min(f1):Q"), x2="max(f1):Q", y=issue_axis)
dots = base_m.mark_circle(size=170, opacity=1, stroke="#0b0f17", strokeWidth=1).encode(
    x=alt.X("f1:Q", title="F1 score on 2012–2019 votes (higher is better)", scale=alt.Scale(domain=[0, 1])),
    y=issue_axis,
    color=model_color,
    opacity=alt.condition(issue_pick, alt.value(1), alt.value(0.35)),
    tooltip=[alt.Tooltip("issue:N", title="Issue"), alt.Tooltip("model:N", title="Model"),
             alt.Tooltip("f1:Q", title="F1", format=".3f"), alt.Tooltip("precision:Q", title="Precision", format=".3f"),
             alt.Tooltip("recall:Q", title="Recall", format=".3f"), alt.Tooltip("errors:Q", title="Wrong calls"),
             alt.Tooltip("positives:Q", title="Votes on this issue")],
).add_params(issue_pick)
highlight = base_m.transform_filter(issue_pick).transform_filter(alt.datum.model == MODEL_ORDER[2]).mark_text(
    align="left", dx=12, color="#e5e7eb", fontSize=11, fontWeight=600).encode(
    x="f1:Q", y=issue_axis, text=alt.Text("f1:Q", format=".2f"))
scoreboard = (rule + dots + highlight).properties(
    width=430, height=250, title=alt.Title("1 · Model vs baselines, per issue", subtitle="Highlighted: the issue picked in the menu under the chart",
                                         fontSize=14))

bars = alt.Chart(terms).transform_filter(issue_pick).mark_bar(color="#8b7cff", cornerRadiusEnd=3).encode(
    x=alt.X("weight:Q", title="Logistic-regression weight"),
    y=alt.Y("term:N", title=None, sort=alt.EncodingSortField("weight", order="descending")),
    tooltip=[alt.Tooltip("term:N", title="Word or phrase"), alt.Tooltip("weight:Q", title="Weight", format=".2f"),
             alt.Tooltip("rank:Q", title="Rank")],
).properties(width=300, height=250, title=alt.Title("2 · Words that push toward the issue",
                                                     subtitle="Top 12 TF-IDF terms for the selected issue", fontSize=14))

timeline = alt.Chart(long).transform_filter(issue_pick).transform_lookup(
    lookup="rcid", from_=alt.LookupData(texts, "rcid", ["resolution", "title", "descr"]),
).transform_calculate(
    jitter="(datum.rcid * 9301 + 49297) % 233280 / 233280 * 0.03 - 0.015",
    y="datum.prob + datum.jitter",
).mark_circle(size=34).encode(
    x=alt.X("date:T", title=None, axis=alt.Axis(format="%Y", tickCount="year")),
    y=alt.Y("y:Q", title="Model's probability the vote is about this issue", scale=alt.Scale(domain=[-0.03, 1.03]),
            axis=alt.Axis(format=".0%")),
    color=alt.Color("outcome:N", title="Outcome (click to isolate)",
                    scale=alt.Scale(domain=OUTCOME_ORDER, range=OUTCOME_COLORS),
                    legend=alt.Legend(orient="top", direction="horizontal", columns=2, titleOrient="left")),
    opacity=alt.condition(outcome_pick, alt.value(0.9), alt.value(0.06)),
    tooltip=[alt.Tooltip("date:T", title="Date", format="%b %d, %Y"), alt.Tooltip("resolution:N", title="Resolution"),
             alt.Tooltip("title:N", title="Title"), alt.Tooltip("descr:N", title="Description"),
             alt.Tooltip("prob:Q", title="Probability", format=".1%"), alt.Tooltip("outcome:N", title="Outcome")],
).add_params(outcome_pick)
threshold = alt.Chart(pd.DataFrame({"y": [0.5]})).mark_rule(strokeDash=[4, 4], color="#94a3b8").encode(y="y:Q")
thr_label = alt.Chart(pd.DataFrame({"y": [0.5], "t": ["decision threshold 50%"]})).mark_text(
    align="left", dx=4, dy=-7, color="#94a3b8", fontSize=10).encode(
    y="y:Q", x=alt.value(0), text="t:N")
timeline = (threshold + thr_label + timeline).properties(
    width=820, height=270, title=alt.Title("3 · Every 2012–2019 vote, scored for the selected issue",
                                           subtitle="Hover a dot to read the resolution text the model saw", fontSize=14))

ov = overall[overall.period == "2012–2019"].set_index("model")
chart = alt.vconcat(
    alt.hconcat(scoreboard, bars, spacing=40).resolve_scale(color="independent"),
    timeline,
    spacing=30,
).resolve_scale(color="independent").properties(
    title=alt.Title(
        "Can a Model Tell What a UN Resolution Is About From One Sentence?",
        subtitle=[
            f"Trained on {len(train) + len(val):,} General Assembly votes from 1946–2011, tested on {len(test)} from 2012–2019. "
            f"Micro F1: model {ov.loc[MODEL_ORDER[2], 'micro_f1']:.3f}, keyword rules {ov.loc[MODEL_ORDER[1], 'micro_f1']:.3f}, "
            f"always 'no' {ov.loc[MODEL_ORDER[0], 'micro_f1']:.3f}.",
            "Most of the model's misses are in 2018–2019, where the source's issue codes look shifted (try Colonialism).",
            "Pick an issue in the Issue menu under the chart; click an outcome in the legend to isolate misses or false alarms.",
        ],
    )
)

meta = {
    "day": 17,
    "date": "2026-12-18",
    "title": "Can a Model Tell What a UN Resolution Is About From One Sentence?",
    "summary": "",  # filled in from the computed numbers below
    "dataset": "UN General Assembly roll-call votes and issue codes, 1946–2019 (Erik Voeten's dataset via TidyTuesday 2021-03-23)",
    "chart_type": "Model-vs-baseline dot plot + linked top-terms bars + test-set probability timeline",
    "tracks": ["nlp", "ml", "public"],
    "skills": ["TF-IDF (unigrams + bigrams)", "multi-label classification (one-vs-rest logistic regression)",
               "time-based train / validation / test split", "keyword-rule and majority baselines",
               "F1, precision and recall", "hyperparameter tuning on a validation set",
               "dropdown-bound point selection", "legend-bound selection", "linked views"],
}
mf = metrics.set_index(["code", "model"])
ov17 = overall[overall.period == "2012–2017"].set_index("model")
yr = test["year"].to_numpy()
wrong = (preds[MODEL_ORDER[2]] != Ytrue).sum(axis=1)
meta["summary"] = (
    f"A TF-IDF + logistic-regression classifier reads each UN vote's one-line description and tags its issues. "
    f"On {len(test)} held-out 2012–2019 votes it scores micro F1 {ov.loc[MODEL_ORDER[2], 'micro_f1']:.3f}, against "
    f"{ov.loc[MODEL_ORDER[1], 'micro_f1']:.3f} for hand-written keyword rules. {int(wrong[yr >= 2018].sum())} of its "
    f"{int(wrong.sum())} wrong calls fall in 2018–2019, where the dataset's own issue codes look shifted; on 2012–2017 it scores "
    f"{ov17.loc[MODEL_ORDER[2], 'micro_f1']:.3f}."
)

if __name__ == "__main__":
    print("validation macro F1 by C:", {k: round(v, 4) for k, v in val_scores.items()}, "best", best_C)
    print(overall.round(4).to_string())
    print(metrics.round(3).to_string())
    save_day(chart, __file__, meta)
    print("Saved day 017")
