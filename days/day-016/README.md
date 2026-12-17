# Day 016: Can a Neural Network Predict Premier League Results?

**[Open the interactive chart ↗](https://bruhclient123.github.io/100-days-of-data/days/day-016/chart.html)**

![Day 16 chart](chart.png)

## The question
If you give a neural network only what's known before kick-off (each team's strength and recent form), how well can it call Premier League results? And does it actually beat simpler models?

## Data
`build.py` downloads every Premier League result since 1992–93: [footballcsv/england](https://github.com/footballcsv/england) for 1992–93 to 2009–10 and [openfootball/football.json](https://github.com/openfootball/football.json) from 2010–11 (the 2026–27 file currently runs to September 20, 2026). That's 13,216 games.

For each game it builds 11 **pre-match features**, using only games played before that one:
- **Elo ratings** for both teams and the gap between them. Elo is computed from the results in date order, with home advantage, a goal-margin multiplier, and a pull back toward average between seasons.
- **Recent form:** points per game and goal difference per game over each team's last 5 matches, the home team's last 10 home games and the away team's last 10 away games.
- **Newly promoted** flags.

The split is by time, so the model never sees the future: **train** on 1993–94 to 2018–19 (9,990 games), **validate** on 2019–20 to 2021–22 (1,138), **test** on 2022–23 to 2025–26 (1,518). 1992–93 is skipped because there's no history to build features from. The weights after every epoch, the predictions and the evaluation results are saved to `data.json` (493 KB).

## How it works
The eighth **JavaScript day**, and the first **machine-learning day**: the model is trained in **PyTorch**, and the page is built with **D3** and **Observable Plot**.
- **The model:** a small multilayer perceptron, 11 inputs → 12 → 6 → 3 outputs (tanh hidden layers, softmax output), trained with Adam and weight decay for 60 epochs. Early stopping keeps the epoch with the lowest validation loss (epoch 41).
- **Training replay (D3):** the network is drawn neuron by neuron. Press Play and every line re-colors and re-sizes, epoch by epoch, as the weights change (cyan positive, coral negative, width = size). "Show signal" switches the lines to weight × input for the selected match, so you can see which paths actually push the prediction.
- **Forward pass in the browser:** clicking a match in the explorer runs that game's inputs through the network in JavaScript, with the same maths as PyTorch. The neurons light up with their activations, and the output bars show home / draw / away probabilities at the current epoch.
- **Learning curve (Plot):** training and validation loss with the best epoch marked; it draws in as the training replay plays.
- **Baselines:** a logistic regression on the Elo gap alone, a logistic regression on all 11 inputs, and "always pick the home team".
- **Permutation importance (Plot):** shuffle one input at a time on the test seasons and measure how much worse the log loss gets.
- **Calibration (Plot):** test games grouped by predicted chance, compared with how often that outcome actually happened, for the network and the Elo logistic regression.

## Takeaways
- **The network is better than guessing, but no better than a straight line.** On the 1,518 test games it picked the right result 52.8% of the time (log loss 0.988). Always picking the home team gets 44.5%. A logistic regression with just one input, the Elo gap, gets 53.9% (log loss 0.985), and a logistic regression on all 11 inputs gets 52.8% (log loss 0.984). With features this simple, the extra layers don't find anything a linear model misses.
- **Draws are almost unpredictable.** 24.1% of test games were draws, but the network never once made a draw its top pick. Its draw probability stayed between about 15% and 32% (average 25%).
- **Team strength is nearly everything.** Shuffling the Elo gap raises test log loss by 0.041, home Elo by 0.032 and away Elo by 0.021. The best form input (the away team's last 5 games) adds only 0.009, and shuffling the home team's home form actually helped slightly.
- **When it's confident, it's usually right.** In the 224 test games where it gave the home or away side at least 70%, it was right 71.4% of the time. It was right in 67.8% of Arsenal's 152 test-season games.
- **The biggest upsets it missed:** Liverpool 0–1 Crystal Palace (April 14, 2024), Arsenal 0–1 West Ham (February 22, 2025) and Manchester City 1–2 Brentford (November 12, 2022). The network gave the winner about 6% in each.

## Skills practiced
PyTorch neural network (MLP) · feature engineering with Elo ratings and rolling form · time-based train / validation / test split · early stopping · logistic-regression baselines (scikit-learn) · log loss, Brier score and accuracy · calibration plot · permutation importance · forward pass re-implemented in JavaScript · animated training replay with D3 · linked Observable Plot views
