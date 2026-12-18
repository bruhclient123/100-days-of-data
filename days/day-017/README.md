# Day 017: Can a Model Tell What a UN Resolution Is About From One Sentence?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-017/chart.html)**

![Day 17 chart](chart.png)

## The question
Every recorded vote in the UN General Assembly comes with a short title and a one-line description. Political scientists have hand-coded each vote with the issues it covers. Can a text classifier recover those issue codes from the description alone? And does it beat a quick set of keyword rules?

## Data
The UN General Assembly roll-call dataset by Erik Voeten (Harvard Dataverse), as published for [TidyTuesday 2021-03-23](https://github.com/rfordatascience/tidytuesday/tree/main/data/2021/2021-03-23): `roll_calls.csv` has 6,202 recorded votes from 1946 to 2019 with their title (`short`) and description (`descr`). `issues.csv` tags votes with up to six issues: Palestinian conflict, nuclear weapons, arms control & disarmament, human rights, colonialism and economic development. A vote can have several issues, or none (24.4% of the test votes have none). That makes this a **multi-label** problem.

`chart.py` downloads both files, strips control characters from the text and joins title + description into one string per vote. It saves the test-set predictions (`data.csv`, `texts.csv`), per-issue metrics (`metrics.csv`), overall scores (`overall.csv`) and the top model terms (`terms.csv`).

## How it works
This is the first **NLP day**, built with Altair; the modeling is done in scikit-learn.
- **Split by time, so the model never reads the future:** train on 1946–2004 (4,789 votes), validate on 2005–2011 (674), test on 2012–2019 (739).
- **Features:** TF-IDF over words and two-word phrases (English stop words removed, terms in at least 2 votes, sublinear term frequency), which gives 13,005 terms.
- **Model:** one logistic regression per issue (one-vs-rest), with balanced class weights and a 50% decision threshold. The regularization strength C was picked on the validation years from 0.3 to 1,000. C = 100 had the best validation macro F1 (0.960). The model was then refit on 1946–2011 and scored once on the test years.
- **Baselines:** (1) *majority*: predict "no" for every issue, which is the most common answer for each one; (2) *keyword rules*: one hand-written regex per issue (for example `nuclear`, `human rights`, `disarm|arms|weapon`, `colonial|self-determination|non-self-governing|territor`).
- **Chart 1:** F1 on the test years for each issue and model. The issue chosen in the **Issue** menu under the chart is highlighted, and that choice drives charts 2 and 3.
- **Chart 2:** the 12 terms with the largest logistic-regression weights for the selected issue.
- **Chart 3:** every test vote, placed by the model's probability for that issue and colored by outcome (hit, miss, false alarm, correct "no"). Hover to read the text the model saw; click the legend to isolate one outcome.

## Takeaways
- **The model beats both baselines.** On the 739 test votes, the TF-IDF model's micro F1 is **0.940** (macro 0.927). The keyword rules get 0.857 (macro 0.845), and "always no" gets 0. The model gets all six issue tags right on 89.0% of votes, against 72.1% for the keyword rules and 24.4% for "always no".

| Issue | Keyword rules F1 | Model F1 |
|---|---|---|
| Palestinian conflict | 0.852 | 0.976 |
| Nuclear weapons | 1.000 | 0.997 |
| Arms control & disarmament | 0.845 | 0.952 |
| Human rights | 0.864 | 0.971 |
| Colonialism | 0.707 | 0.802 |
| Economic development | 0.802 | 0.861 |

- **"Nuclear" is a perfect rule.** The one-word keyword rule scores F1 1.000 on nuclear weapons, and the model (0.997, one miss) can't beat it. The model makes its biggest gains on issues that use many different phrasings: the Palestinian conflict (0.852 → 0.976) and arms control (0.845 → 0.952).
- **Most of the model's misses are label problems, not text problems.** 85 of the model's 100 wrong issue calls are on 2018–2019 votes, which are only 185 of the 739 test votes. In 2019, 15 of the 16 votes coded "colonialism" are about nuclear weapons, arms or weapons in space. Meanwhile none of the 4 votes with "colonial" or "non-self-governing" in their titles are coded colonialism. The codes for those years look shifted. On 2012–2017 alone (554 votes), the model's micro F1 is **0.988**, against 0.888 for the keyword rules.
- **The weights read like a glossary of each issue.** The top terms are *palestine* and *israel* for the Palestinian conflict, *disarmament* and *arms* for arms control, and *territories*, *determination* and *trusteeship* for colonialism. *budget* ranks third for economic development.

## Skills practiced
TF-IDF (unigrams + bigrams) · multi-label classification with one-vs-rest logistic regression (scikit-learn) · time-based train / validation / test split · hyperparameter tuning on a validation set · majority and keyword-rule baselines · F1, precision and recall · error analysis that found label noise · dropdown-bound and legend-bound selections · `transform_lookup` · linked views
